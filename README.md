<div align="center">

# 🎵 YouTube Playlist → MP3

**A clean, self-hosted web app that turns any YouTube playlist into MP3s — pick the videos you want, watch live progress, and download them as a single ZIP.**

Runs on your own machine, works from your phone on the same Wi-Fi.

![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?logo=fastapi&logoColor=white)
![yt-dlp](https://img.shields.io/badge/powered%20by-yt--dlp%20%2B%20ffmpeg-red)
![Platform](https://img.shields.io/badge/platform-Windows-0078D6?logo=windows&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)

</div>

---

## Overview

**YouTube Playlist → MP3** is a lightweight local web application. Paste a
playlist (or single-video) URL and it fetches every video with its thumbnail
into a selectable grid. Tick the tracks you want, choose an audio quality, and
hit download — the app grabs the audio with [yt-dlp](https://github.com/yt-dlp/yt-dlp),
converts it to MP3 with [ffmpeg](https://ffmpeg.org/), and hands you a ZIP named
after the playlist. A live progress panel mirrors the server console so you can
watch each download and conversion happen in real time.

It's built **local-first** and mobile-friendly: start it on your PC and open it
from your phone's browser on the same network.

> [!IMPORTANT]
> This tool is intended for content you own or that is licensed for reuse
> (Creative Commons, public domain). Downloading copyrighted material may
> violate YouTube's Terms of Service and copyright law. See [Legal](#-legal--disclaimer).

---

## Table of Contents

- [Features](#-features)
- [How It Works](#-how-it-works)
- [Requirements](#-requirements)
- [Installation](#-installation)
- [Usage](#-usage)
  - [Running the app](#running-the-app)
  - [Using it on your phone](#using-it-on-your-phone)
  - [Selecting & downloading](#selecting--downloading)
- [Configuration](#-configuration)
- [Project Structure](#-project-structure)
- [Privacy & Data](#-privacy--data)
- [Troubleshooting](#-troubleshooting)
- [Legal / Disclaimer](#-legal--disclaimer)
- [Contributing](#-contributing)
- [License](#-license)
- [Acknowledgements](#-acknowledgements)

---

## ✨ Features

- **📃 Playlist-first** — paste a playlist URL and see every video as a card with its thumbnail, title, and duration.
- **☑️ Pick what you want** — check/uncheck individual videos; "Select all" / "Clear" shortcuts; everything is selected by default.
- **🎚️ Quality control** — choose 128, 192, 256, or 320 kbps.
- **📦 Smart output** — multiple videos come back as a single ZIP named after the playlist; a single video comes back as a plainly-named MP3.
- **📊 Live progress** — a panel mirrors the server console (per-video download %, conversion, warnings/errors) via Server-Sent Events.
- **📱 Phone-friendly** — responsive, touch-first UI; binds to your local network so you can use it from your phone.
- **⬇️ Reliable downloads** — files are delivered as plain in-browser downloads, with a manual **Save** button as a fallback (handy on mobile).
- **🛡️ Resilient fetching** — automatic retries and player-client fallback (`default` → `android`) resolve almost all `HTTP 403` errors.
- **🧹 Clean by design** — working files live in a temp folder and are deleted after each download; stale leftovers are swept on startup and reaped in the background. Nothing but your finished files stays on disk.

---

## 🔧 How It Works

The app is a thin, well-structured wrapper around two powerful tools:

```
Browser  ──►  FastAPI (app.py)  ──►  yt-dlp  ──►  ffmpeg  ──►  MP3 / ZIP
   ▲                │
   └──── SSE ◄───────┘   (live progress: download %, conversion, logs)
```

1. **Metadata** — the browser posts a URL; the server uses yt-dlp's *flat* extraction (fast, no full resolution) to list the playlist's videos.
2. **Download job** — the selected video URLs start a background job on the server, which returns a `job_id` immediately.
3. **Progress** — the browser opens a Server-Sent Events stream; yt-dlp's progress hooks and logger are piped straight to it.
4. **Delivery** — when the job finishes, the file is fetched into the browser and saved locally; the server's temp copy is deleted right after.

### API endpoints

| Method | Endpoint                 | Purpose                                                        |
| ------ | ------------------------ | -------------------------------------------------------------- |
| `GET`  | `/`                      | Serves the single-page UI                                      |
| `GET`  | `/api/health`            | Reports whether ffmpeg was found                               |
| `POST` | `/api/info`              | Lists the videos in a playlist (id, title, duration, thumbnail)|
| `POST` | `/api/download`          | Starts a background download job → `{ job_id }`                |
| `GET`  | `/api/progress/{job_id}` | Server-Sent Events stream of progress + log lines              |
| `GET`  | `/api/result/{job_id}`   | Downloads the finished ZIP or MP3 (then cleans up)             |

---

## 📋 Requirements

- **Python 3.9+**
- **ffmpeg** on your `PATH` (the app also auto-detects a
  [winget](https://learn.microsoft.com/windows/package-manager/winget/)
  install of `Gyan.FFmpeg`)
- Python packages in [`requirements.txt`](requirements.txt): `fastapi`, `uvicorn`, `yt-dlp`, `python-multipart`

---

## 🚀 Installation

```bash
# 1. Clone the repo
git clone https://github.com/hamadamadara/youtube-playlist-to-mp3.git
cd youtube-playlist-to-mp3

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Install ffmpeg (Windows, via winget)
winget install --id Gyan.FFmpeg -e
```

> On macOS use `brew install ffmpeg`; on Debian/Ubuntu use `sudo apt install ffmpeg`.
> The app looks for ffmpeg on your `PATH` first, so any install method works.

---

## 💻 Usage

### Running the app

Double-click **`run.bat`** (Windows), or run:

```bash
python app.py
```

On startup it prints where to reach it:

```
  YouTube Playlist -> MP3
  On this PC:   http://127.0.0.1:8765
  On your phone (same Wi-Fi):  http://192.168.x.x:8765
```

### Using it on your phone

1. Keep the app running on your PC.
2. Connect your phone to the **same Wi-Fi network**.
3. Open the `http://192.168.x.x:8765` URL shown at startup.
4. If it won't connect, allow Python through **Windows Firewall** for
   *Private networks* (Windows usually prompts on first launch).

### Selecting & downloading

1. Paste a playlist URL and press **Load**.
2. Tap cards to include/exclude videos (all selected by default).
3. Pick a quality (128–320 kbps).
4. Press **Download selected** and watch the live progress panel.
5. The ZIP (or MP3) downloads automatically — or tap **Save** if your browser blocks the auto-download.

---

## ⚙️ Configuration

A few constants at the top of [`app.py`](app.py) control behavior:

| Setting          | Default              | Description                                                        |
| ---------------- | -------------------- | ------------------------------------------------------------------ |
| `port`           | `8765`               | Port the server listens on (`__main__` block)                      |
| `DEFAULT_BITRATE`| `192`                | Fallback MP3 bitrate (kbps)                                        |
| `ALLOWED_BITRATES`| `128/192/256/320`   | Bitrates the UI may request                                        |
| `MAX_SELECTION`  | `200`                | Max videos per download request (safety cap)                       |
| `PLAYER_CLIENTS` | `["default","android"]` | yt-dlp player clients to try, in order (403 mitigation)         |
| `STALE_AGE`      | `600` s              | Temp dirs untouched this long are swept on startup                 |
| `REAP_AFTER`     | `900` s              | Finished-but-unfetched jobs are cleaned up after this              |

---

## 📁 Project Structure

```
youtube-playlist-to-mp3/
├── app.py            # FastAPI backend: info, background jobs, SSE progress, delivery, cleanup
├── index.html        # Single-page mobile-first UI (grid, selection, live log, Save button)
├── requirements.txt  # Python dependencies
├── run.bat           # Windows launcher (starts server + opens browser)
├── README.md         # You are here
└── LICENSE           # MIT
```

---

## 🔒 Privacy & Data

This app is designed to leave nothing behind but the files you asked for:

- **Your downloads** are saved wherever your browser puts them.
- **Working files** (the source audio, the converted MP3s, the ZIP) live only in
  the OS temp folder during a job and are **deleted immediately after** the file
  is delivered — plus a startup sweep and a background reaper clean up anything
  left by a crash, an error, or a closed tab.
- **No logs, no database, no history** are written by the app.
- Everything runs **locally**; nothing is sent anywhere except to YouTube (by
  yt-dlp) to fetch the audio you requested.

---

## 🩹 Troubleshooting

<details>
<summary><b>“HTTP Error 403: Forbidden” during download</b></summary>

YouTube occasionally blocks a request. The app already retries and falls back
between player clients (`default` → `android`), which fixes almost all cases.
If it persists, update yt-dlp:

```bash
pip install --upgrade yt-dlp
```
</details>

<details>
<summary><b>Internet Download Manager (IDM) hijacks or freezes the download</b></summary>

IDM's browser extension can intercept downloads. To stop it:

- In **IDM → Options → File Types → “Do not start downloading from the following
  sites”**, add `127.0.0.1` and your phone URL's IP (e.g. `192.168.x.x`), **or**
- Temporarily disable/pause the IDM browser extension.

The app delivers files as plain in-browser downloads, so once IDM ignores the
site, downloads go straight to your browser.
</details>

<details>
<summary><b>Can't reach the app from my phone</b></summary>

- Confirm both devices are on the **same Wi-Fi**.
- Allow Python through **Windows Firewall** for *Private networks*.
- Use the exact `http://192.168.x.x:8765` address printed at startup.
</details>

<details>
<summary><b>“ffmpeg was not found”</b></summary>

Install ffmpeg and restart the app. On Windows: `winget install --id Gyan.FFmpeg -e`.
The app detects ffmpeg on your `PATH` or a standard winget install location.
</details>

---

## ⚖️ Legal / Disclaimer

This project is provided for **personal use with content you are authorized to
download** — your own uploads, or material under a permissive license (Creative
Commons, public domain). Downloading copyrighted content without permission may
violate [YouTube's Terms of Service](https://www.youtube.com/t/terms) and
applicable copyright law. **You are solely responsible for how you use this
software.** The authors accept no liability for misuse.

---

## 🤝 Contributing

Issues and pull requests are welcome. If you're planning a larger change, open an
issue first to discuss it. Please keep changes focused and match the existing
code style.

---

## 📄 License

Released under the [MIT License](LICENSE). © 2026 Amine Ahmadi.

---

## 🙏 Acknowledgements

- [**yt-dlp**](https://github.com/yt-dlp/yt-dlp) — the download/extraction engine
- [**ffmpeg**](https://ffmpeg.org/) — audio conversion
- [**FastAPI**](https://fastapi.tiangolo.com/) — the web framework

<div align="center">
<sub>Built for personal, responsible use. ⭐ the repo if you find it useful.</sub>
</div>
