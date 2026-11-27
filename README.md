# 🎵 YouTube Playlist → MP3

A small self-hosted web app that turns a YouTube playlist into MP3s **or MP4
videos**. Paste a playlist URL, pick the videos you want from a thumbnail grid,
and download them as a single ZIP. Works from your phone on the same Wi-Fi.

![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)
![Powered by](https://img.shields.io/badge/yt--dlp%20%2B%20ffmpeg-red)
![License](https://img.shields.io/badge/license-MIT-green)

> **Note:** For content you own or that's licensed for reuse. Downloading
> copyrighted material may violate YouTube's Terms of Service.

## Features

- Paste a playlist → see every video with its thumbnail, title, and duration
- Check/uncheck the ones you want (all selected by default)
- **Audio (MP3)** at 128–320 kbps, or **Video (MP4)** at Best / 1080p / 720p / 480p / 360p
- MP4s use H.264 + AAC so they play on any phone or player
- Multiple videos → one ZIP named after the playlist; single video → a single file
- Live progress panel while it downloads and converts
- Mobile-friendly and reachable from your phone over local Wi-Fi

## Setup

```bash
pip install -r requirements.txt
winget install --id Gyan.FFmpeg -e   # Windows; or: brew install ffmpeg / apt install ffmpeg
```

## Run

Double-click **`run.bat`**, or:

```bash
python app.py
```

It prints two URLs — one for this PC and one for your phone (same Wi-Fi):

```
On this PC:  http://127.0.0.1:8765
On your phone:  http://192.168.x.x:8765
```

Paste a playlist URL, pick your tracks, and hit **Download selected**.

## Restricted videos

Region-locked videos are retried automatically (geo-bypass). For **age-restricted,
members-only, or your own private uploads**, point the app at a logged-in browser
session so it downloads only what that account can already watch:

```bash
# Windows (PowerShell)
$env:YT2MP3_COOKIES_BROWSER="chrome"   # or edge / firefox / brave
python app.py
```

Or use an exported cookies.txt: `YT2MP3_COOKIES_FILE=cookies.txt`. Truly private
or deleted videos (ones your account can't view) stay greyed out and can't be
selected — that's a YouTube access control, not a bug.

## Notes

- Built with FastAPI + [yt-dlp](https://github.com/yt-dlp/yt-dlp) + [ffmpeg](https://ffmpeg.org/).
- Temp files are cleaned up automatically — only your finished downloads are kept.
- If **IDM** hijacks the download, add `127.0.0.1` to its "do not download from these sites" list, or pause its browser extension.
- If a phone can't connect, allow Python through Windows Firewall for *Private networks*.

## License

[MIT](LICENSE) © 2026 Amine Ahmadi
