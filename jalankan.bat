@echo off
cd /d "%~dp0"
if not exist .venv py -m venv .venv
.venv\Scripts\python -m pip install -q faster-whisper python-telegram-bot pillow
.venv\Scripts\python bot.py
pause
