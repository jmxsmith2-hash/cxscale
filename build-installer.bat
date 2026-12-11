@echo off
rem Double-click to build CXscale's Windows installer (build\windows\CXscale-Setup-VERSION.exe), with its own Python.
rem It needs the internet (python.org, PyPI and NSIS's download) and this folder's .venv from setup.bat, or uv.
rem What it does: packaging\windows\build_installer.py.
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
  where uv >nul 2>nul && (set "PY=uv run --no-project --python 3.13 python") || (
    echo Run setup.bat first: building the installer uses the .venv it makes.
    pause
    exit /b 1
  )
)
%PY% packaging\windows\build_installer.py %*
if errorlevel 1 (
  echo.
  echo The installer wasn't made: see the message above.
  pause
  exit /b 1
)
echo.
echo Done. Opening the folder with the installer...
start "" explorer "%~dp0build\windows"
pause
