@echo off
"%~dp0.venv\Scripts\python.exe" -I "%~dp0scripts\register.py" remove
exit /b %errorlevel%
