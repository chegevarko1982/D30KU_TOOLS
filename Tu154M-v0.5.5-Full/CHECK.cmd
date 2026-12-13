@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
  py -3 "%~dp0build.py" --check %*
) else (
  python "%~dp0build.py" --check %*
)
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo Build failed. See the error above.
pause
exit /b %RC%
