@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
  py -3 "%~dp0setup_full.py" %*
) else (
  python "%~dp0setup_full.py" %*
)
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo Setup failed. See the error above.
pause
exit /b %RC%
