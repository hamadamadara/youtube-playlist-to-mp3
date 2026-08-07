@echo off
REM Launch the YouTube -> MP3 web app, then open it in the browser.
cd /d "%~dp0"
start "" http://127.0.0.1:8765
python app.py
