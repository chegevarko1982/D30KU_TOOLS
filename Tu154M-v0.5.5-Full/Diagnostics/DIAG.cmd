@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  py -3 "%~dp0diagnose.py" %*
) else (
  python "%~dp0diagnose.py" %*
)
set "RC=%ERRORLEVEL%"
echo Exit code: %RC%
pause
exit /b %RC%
