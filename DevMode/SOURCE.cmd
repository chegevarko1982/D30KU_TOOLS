@echo off
cd /d "%~dp0.."
python -B tools\dev_project.py source
set "rc=%errorlevel%"
pause
exit /b %rc%
