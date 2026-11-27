@echo off
REM Launch the YouTube -> MP3 web app, then open it in the browser.
cd /d "%~dp0"

REM First run (or missing deps): install everything from requirements.txt.
python -c "import fastapi, uvicorn, yt_dlp" 2>nul || python -m pip install -r requirements.txt

REM Keep yt-dlp current -- YouTube changes often break older versions and cause
REM "unable to download video data" errors. This upgrade keeps downloads working.
python -m pip install --upgrade --quiet yt-dlp

REM Open the browser, then start the server (serves on http://127.0.0.1:8765).
start "" http://127.0.0.1:8765
python app.py
