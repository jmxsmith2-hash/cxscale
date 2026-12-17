@echo off
rem Double-click to open CXscale.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo CXscale is not set up yet: double-click setup.bat first.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m cxscale
