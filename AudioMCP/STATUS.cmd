@echo off
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Missing venv. Run INSTALL.cmd
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -I "%~dp0scripts\status.py"
exit /b %errorlevel%
