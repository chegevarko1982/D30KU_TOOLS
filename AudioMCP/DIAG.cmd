@echo off
call "%~dp0STATUS.cmd"
if errorlevel 1 exit /b 1
"%~dp0.venv\Scripts\python.exe" -I "%~dp0scripts\diag.py"
exit /b %errorlevel%
