"""
YouTube playlist -> MP3 downloader with a live progress feed.

Flow:
  1. POST /api/info      -> list the videos in a playlist (id/title/thumb).
  2. POST /api/download  -> start a background job, returns {job_id}.
  3. GET  /api/progress/{job_id}  -> Server-Sent Events stream mirroring the
                                     server log (downloading %, converting, …).
  4. GET  /api/result/{job_id}    -> the finished ZIP (or single MP3).

Local-first FastAPI app; heavy lifting by yt-dlp + ffmpeg. Binds to 0.0.0.0
so you can open it from your phone on the same Wi-Fi.
"""

from __future__ import annotations

import json
import os
import queue
import re
import shutil
import socket
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask
from yt_dlp import YoutubeDL

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #

BASE_DIR = Path(__file__).resolve().parent
STATIC_INDEX = BASE_DIR / "index.html"

ALLOWED_BITRATES = {"128", "192", "256", "320"}
DEFAULT_BITRATE = "192"
# Video: "best" or a max height. Anything else falls back to DEFAULT_RES.
ALLOWED_RES = {"best", "2160", "1440", "1080", "720", "480", "360"}
DEFAULT_RES = "best"
MAX_SELECTION = 200

# Extension -> Content-Type for single-file downloads.
MEDIA_TYPES = {
    ".mp3": "audio/mpeg",
    ".mp4": "video/mp4",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
}

# Player clients to try, in order. 'default' + 'android' both download reliably;
# giving yt-dlp several candidates helps it route around 403s.
PLAYER_CLIENTS = ["default", "android"]

# Optional cookies so content *your* logged-in account can legitimately view
# (age-restricted, members-only, your own private uploads, some region cases)
# can be downloaded — the same mechanism third-party downloaders rely on.
#   YT2MP3_COOKIES_BROWSER=chrome   -> pull cookies live from that browser
#       (optionally "chrome:Profile 1" to pick a profile)
#   YT2MP3_COOKIES_FILE=cookies.txt -> use an exported Netscape cookies file
# This does NOT grant access to anything your account can't already see.
COOKIES_BROWSER = os.environ.get("YT2MP3_COOKIES_BROWSER", "").strip()
COOKIES_FILE = os.environ.get("YT2MP3_COOKIES_FILE", "").strip()


def _apply_auth_opts(opts: dict) -> dict:
    """Add geo-bypass and, if configured, cookie-based auth to yt-dlp opts."""
    opts["geo_bypass"] = True  # route around region locks where possible
    if COOKIES_BROWSER:
        name, _, profile = COOKIES_BROWSER.partition(":")
        opts["cookiesfrombrowser"] = (name, profile or None, None, None)
    elif COOKIES_FILE:
        opts["cookiefile"] = COOKIES_FILE
    return opts


def _find_ffmpeg() -> str | None:
    on_path = shutil.which("ffmpeg")
    if on_path:
        return str(Path(on_path).parent)
    root = (
        Path.home()
        / "AppData/Local/Microsoft/WinGet/Packages"
        / "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
    )
    if root.exists():
        for exe in root.rglob("ffmpeg.exe"):
            return str(exe.parent)
    return None


FFMPEG_DIR = _find_ffmpeg()

app = FastAPI(title="YouTube Playlist -> MP3")

# job_id -> job dict. Kept in memory; this is a single-user local app.
JOBS: dict[str, dict] = {}

# --------------------------------------------------------------------------- #
# Temp-file hygiene
#
# Working files live in the OS temp dir under this prefix. They are normally
# deleted the moment the browser finishes fetching the result, but a crash, an
# error, or a closed tab could otherwise leave them behind — so we also sweep
# stale ones at startup and reap unfetched jobs in the background.
# --------------------------------------------------------------------------- #

TEMP_ROOT = Path(tempfile.gettempdir())
TEMP_PREFIX = "yt2mp3_"
STALE_AGE = 600      # seconds: a dir untouched this long is considered abandoned
REAP_AFTER = 900     # seconds: a finished-but-unfetched job is cleaned up


def _newest_mtime(d: Path) -> float:
    times = [d.stat().st_mtime]
    for f in d.rglob("*"):
        try:
            times.append(f.stat().st_mtime)
        except OSError:
            pass
    return max(times)


def _sweep_stale_temp() -> None:
    """Delete leftover yt2mp3_ dirs that haven't been touched recently."""
    now = time.time()
    for d in TEMP_ROOT.glob(TEMP_PREFIX + "*"):
        if not d.is_dir():
            continue
        try:
            if now - _newest_mtime(d) > STALE_AGE:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


def _reaper() -> None:
    """Periodically remove finished jobs whose file was never fetched."""
    while True:
        time.sleep(120)
        now = time.time()
        for jid, job in list(JOBS.items()):
            done_at = job.get("done_at")
            if done_at and now - done_at > REAP_AFTER:
                td = job.get("tmpdir")
                if td:
                    shutil.rmtree(td, ignore_errors=True)
                JOBS.pop(jid, None)


_sweep_stale_temp()
threading.Thread(target=_reaper, daemon=True).start()


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _safe_filename(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    name = name.strip(". ")
    return name[:180] or "audio"


def _thumb_for(video_id: str | None) -> str | None:
    return f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg" if video_id else None


def _common_opts() -> dict:
    """yt-dlp options shared by audio and video downloads."""
    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "ignoreerrors": True,
        "retries": 5,
        "fragment_retries": 5,
        "extractor_args": {"youtube": {"player_client": PLAYER_CLIENTS}},
    }
    if FFMPEG_DIR:
        opts["ffmpeg_location"] = FFMPEG_DIR
    return _apply_auth_opts(opts)


def _audio_opts(bitrate: str) -> dict:
    """Best audio, extracted to an MP3 at the given bitrate."""
    opts = _common_opts()
    opts["format"] = "bestaudio/best"
    opts["postprocessors"] = [
        {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": bitrate}
    ]
    return opts


def _video_opts(resolution: str) -> dict:
    """Best video+audio merged into an MP4, capped at `resolution` height.

    Prefers H.264/AAC (ext=mp4/m4a) so the result plays everywhere; falls back
    to whatever's available and lets ffmpeg merge into an .mp4 container.
    """
    opts = _common_opts()
    if resolution == "best":
        opts["format"] = (
            "bestvideo[vcodec^=avc1]+bestaudio[acodec^=mp4a]/"  # H.264 + AAC: plays everywhere
            "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"            # any mp4 streams
            "best[ext=mp4]/bestvideo+bestaudio/best"            # progressive / last resort
        )
    else:
        r = resolution
        opts["format"] = (
            f"bestvideo[height<={r}][vcodec^=avc1]+bestaudio[acodec^=mp4a]/"
            f"bestvideo[height<={r}][ext=mp4]+bestaudio[ext=m4a]/"
            f"best[height<={r}][ext=mp4]/best[height<={r}]/best"
        )
    opts["merge_output_format"] = "mp4"
    return opts


# --------------------------------------------------------------------------- #
# Request models
# --------------------------------------------------------------------------- #

class InfoRequest(BaseModel):
    url: str


class DownloadRequest(BaseModel):
    urls: list[str]
    fmt: str = "mp3"     # "mp3" (audio) or "mp4" (video)
    quality: str = ""    # audio: bitrate in kbps; video: max height or "best"
    name: str = ""       # playlist title, used to name the ZIP


# --------------------------------------------------------------------------- #
# The background download worker
# --------------------------------------------------------------------------- #

class _Logger:
    """Forwards yt-dlp's own messages into the job's event queue."""

    def __init__(self, emit):
        self._emit = emit

    def debug(self, msg):
        # yt-dlp routes most info through debug; keep the useful "[…]" lines.
        if msg.startswith("[") and "Deleting" not in msg:
            self._emit("log", msg)

    def info(self, msg):
        self._emit("log", msg)

    def warning(self, msg):
        self._emit("log", "WARNING: " + msg)

    def error(self, msg):
        self._emit("log", "ERROR: " + msg)


def _run_job(job_id: str, urls: list[str], fmt: str, quality: str, name: str = "") -> None:
    job = JOBS[job_id]
    q: queue.Queue = job["queue"]

    def emit(kind: str, msg=None, **extra):
        q.put({"type": kind, "msg": msg, **extra})

    # Resolve format-specific settings up front.
    is_video = fmt == "mp4"
    if is_video:
        resolution = quality if quality in ALLOWED_RES else DEFAULT_RES
        label = "video · " + ("best quality" if resolution == "best" else resolution + "p")
        media_exts = {".mp4", ".mkv", ".webm"}
        default_stem = "videos"
        finish_msg = "Merging video + audio…"
    else:
        bitrate = quality if quality in ALLOWED_BITRATES else DEFAULT_BITRATE
        label = f"audio · {bitrate} kbps MP3"
        media_exts = {".mp3"}
        default_stem = "playlist_mp3"
        finish_msg = "Converting to MP3…"

    tmp = Path(tempfile.mkdtemp(prefix="yt2mp3_"))
    job["tmpdir"] = tmp
    total = len(urls)
    failed = 0

    emit("log", f"Starting {total} download(s): {label}.")

    for i, url in enumerate(urls, 1):
        emit("log", f"[{i}/{total}] Fetching…")
        state = {"last_pct": -1, "title": url}

        def progress_hook(d, i=i, state=state):
            st = d.get("status")
            if st == "downloading":
                info = d.get("info_dict") or {}
                state["title"] = info.get("title") or state["title"]
                total_b = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                got_b = d.get("downloaded_bytes") or 0
                pct = int(got_b / total_b * 100) if total_b else -1
                if pct != state["last_pct"]:
                    state["last_pct"] = pct
                    q.put({
                        "type": "progress", "index": i, "total": total,
                        "percent": pct, "title": state["title"],
                    })
            elif st == "finished":
                emit("log", f"[{i}/{total}] {finish_msg}")

        opts = _video_opts(resolution) if is_video else _audio_opts(bitrate)
        opts["outtmpl"] = str(tmp / f"{i:03d} - %(title)s.%(ext)s")
        opts["progress_hooks"] = [progress_hook]
        opts["logger"] = _Logger(emit)

        try:
            with YoutubeDL(opts) as ydl:
                result = ydl.extract_info(url, download=True)
            if result is None:
                failed += 1
                emit("log", f"[{i}/{total}] Skipped (unavailable).")
            else:
                emit("log", f"[{i}/{total}] Done: {result.get('title', '')}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            emit("log", f"[{i}/{total}] Failed: {exc}")

    media_files = sorted(
        p for p in tmp.iterdir() if p.is_file() and p.suffix.lower() in media_exts
    )
    if not media_files:
        # Nothing to serve — clean up immediately, don't leave temp files.
        shutil.rmtree(tmp, ignore_errors=True)
        job["tmpdir"] = None
        job["done"] = True
        job["done_at"] = time.time()
        emit("error", "Nothing could be downloaded from the selection.")
        return

    if len(media_files) == 1:
        src = media_files[0]
        stem = re.sub(r"^\d{3} - ", "", src.stem)
        suffix = src.suffix.lower()
        filename = _safe_filename(stem) + suffix
        job["file_path"] = src
        job["filename"] = filename
        job["media_type"] = MEDIA_TYPES.get(suffix, "application/octet-stream")
    else:
        emit("log", f"Zipping {len(media_files)} file(s)…")
        zip_stem = _safe_filename(name) if name.strip() else default_stem
        zip_path = tmp / (zip_stem + ".zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as zf:
            for f in media_files:
                zf.write(f, arcname=f.name)
        job["file_path"] = zip_path
        job["filename"] = zip_stem + ".zip"
        job["media_type"] = "application/zip"

    job["done"] = True
    job["done_at"] = time.time()
    emit("done", f"Ready: {job['filename']}",
         filename=job["filename"], failed=failed, count=len(media_files))


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #

@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return STATIC_INDEX.read_text(encoding="utf-8")


@app.get("/api/health")
def health() -> dict:
    return {"ffmpeg": bool(FFMPEG_DIR), "ffmpeg_dir": FFMPEG_DIR}


@app.post("/api/info")
def info(req: InfoRequest) -> dict:
    url = req.url.strip()
    if not url:
        raise HTTPException(400, "No URL provided.")

    opts = _apply_auth_opts({
        "quiet": True,
        "no_warnings": True,
        "extract_flat": "in_playlist",
        "skip_download": True,
    })
    try:
        with YoutubeDL(opts) as ydl:
            data = ydl.extract_info(url, download=False)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"Could not read that URL: {exc}") from exc

    if not data:
        raise HTTPException(400, "Could not read that URL.")

    if data.get("_type") == "playlist" or "entries" in data:
        videos = []
        for e in data.get("entries") or []:
            if not e:
                continue
            vid = e.get("id")
            u = e.get("url") or (f"https://www.youtube.com/watch?v={vid}" if vid else None)
            if not u:
                continue
            # Flat extraction leaves private/deleted/blocked items with a null
            # title. Give them a readable label and flag availability so the UI
            # can gray them out instead of rendering a literal "null".
            title = e.get("title")
            available = title is not None
            videos.append({
                "id": vid, "url": u,
                "title": title or "[Unavailable — private, deleted, or blocked]",
                "available": available,
                "duration": e.get("duration"),
                "thumbnail": e.get("thumbnail") or _thumb_for(vid),
            })
        return {"type": "playlist", "title": data.get("title", "Playlist"),
                "count": len(videos), "videos": videos}

    vid = data.get("id")
    return {
        "type": "video", "title": data.get("title", "Unknown"), "count": 1,
        "videos": [{
            "id": vid, "url": url, "title": data.get("title", "Unknown"),
            "duration": data.get("duration"),
            "thumbnail": data.get("thumbnail") or _thumb_for(vid),
        }],
    }


@app.post("/api/download")
def download(req: DownloadRequest) -> dict:
    urls = [u.strip() for u in req.urls if u and u.strip()]
    if not urls:
        raise HTTPException(400, "No videos selected.")
    if len(urls) > MAX_SELECTION:
        raise HTTPException(400, f"Too many videos selected (max {MAX_SELECTION}).")
    if not FFMPEG_DIR and shutil.which("ffmpeg") is None:
        raise HTTPException(500, "ffmpeg was not found. Install it, then restart the app.")

    fmt = req.fmt if req.fmt in ("mp3", "mp4") else "mp3"

    job_id = uuid.uuid4().hex
    JOBS[job_id] = {
        "queue": queue.Queue(), "done": False,
        "file_path": None, "filename": None, "media_type": None, "tmpdir": None,
    }
    threading.Thread(
        target=_run_job, args=(job_id, urls, fmt, req.quality, req.name), daemon=True
    ).start()
    return {"job_id": job_id}


@app.get("/api/progress/{job_id}")
def progress(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job.")

    def event_stream():
        q: queue.Queue = job["queue"]
        while True:
            try:
                evt = q.get(timeout=20)
            except queue.Empty:
                yield ": keepalive\n\n"  # keep the connection open
                if job["done"]:
                    break
                continue
            yield f"data: {json.dumps(evt)}\n\n"
            if evt.get("type") in ("done", "error"):
                break

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/result/{job_id}")
def result(job_id: str):
    job = JOBS.get(job_id)
    if not job or not job.get("file_path"):
        raise HTTPException(404, "Result not ready or job unknown.")

    path = job["file_path"]
    tmpdir = job.get("tmpdir")

    def cleanup():
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)
        JOBS.pop(job_id, None)

    return FileResponse(
        path, media_type=job["media_type"], filename=job["filename"],
        background=BackgroundTask(cleanup),
    )


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #

def _lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:  # noqa: BLE001
        return "127.0.0.1"


if __name__ == "__main__":
    import uvicorn

    port = 8765
    print("\n  YouTube Playlist -> MP3")
    print(f"  On this PC:   http://127.0.0.1:{port}")
    print(f"  On your phone (same Wi-Fi):  http://{_lan_ip()}:{port}\n")
    uvicorn.run(app, host="0.0.0.0", port=port)
