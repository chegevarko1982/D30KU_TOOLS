@echo off
cd /d "%~dp0.."
python -B tools\dev_project.py verify
set "rc=%errorlevel%"
pause
exit /b %rc%
