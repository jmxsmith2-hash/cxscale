@echo off
rem Double-click to set up CXscale on Windows (one .venv here). From a terminal, setup.bat -Yes answers yes to every question.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup_windows.ps1" %*
pause
