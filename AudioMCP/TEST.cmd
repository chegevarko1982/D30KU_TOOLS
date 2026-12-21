@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "MPLBACKEND=Agg"
set "MPLCONFIGDIR=%CD%\logs\mpl"
set "TU154_AUDIO_NETWORK=0"
set "OPENBLAS_NUM_THREADS=1"
if not exist reports mkdir reports
".venv\Scripts\python.exe" -I scripts\fixtures.py || exit /b 1
".venv\Scripts\python.exe" -I -m pytest -q --tb=short tests > reports\pytest.txt 2>&1
set "RESULT=%errorlevel%"
type reports\pytest.txt
popd
exit /b %RESULT%
