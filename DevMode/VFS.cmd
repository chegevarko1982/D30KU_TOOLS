@echo off
cd /d "%~dp0.."
python -B tools\dev_project.py vfs
set "rc=%errorlevel%"
pause
exit /b %rc%
