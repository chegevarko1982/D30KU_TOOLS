@echo off
cd /d "%~dp0.."
python -B tools\dev_project.py check
set "rc=%errorlevel%"
pause
exit /b %rc%
