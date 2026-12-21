@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  python -c "import sys; assert sys.version_info[:2]==(3,13), 'Install CPython 3.13 x64 first'" || goto fail
  python -m venv .venv || goto fail
)
set "PY=%CD%\.venv\Scripts\python.exe"
"%PY%" -I -c "import sys; assert sys.version_info[:2]==(3,13)" || goto fail
"%PY%" -I -m pip install --disable-pip-version-check -r requirements.txt || goto fail
"%PY%" -I -m pip check || goto fail
"%PY%" -I scripts\diag.py || goto fail
"%PY%" -I scripts\register.py add || goto fail
"%PY%" -I scripts\status.py || goto fail
popd
exit /b 0
:fail
echo Install failed. Check Python 3.13, pip access, project permissions and config above.
popd
exit /b 1
