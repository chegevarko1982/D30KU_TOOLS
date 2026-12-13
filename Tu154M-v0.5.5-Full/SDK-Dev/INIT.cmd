@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
  py -3 "%~dp0dev_project.py" init %*
) else (
  python "%~dp0dev_project.py" init %*
)
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo Import failed. See the error above.
pause
exit /b %RC%
