@echo off
setlocal
cd /d "%~dp0"
start "" pythonw.exe -B live_mixer.py
