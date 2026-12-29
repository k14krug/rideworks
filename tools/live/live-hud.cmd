@echo off
rem RideWorks Live HUD launcher for Windows.
rem
rem Requirements:
rem   * Windows 10/11 with a Python 3.10+ install (python.org build includes tkinter)
rem   * Sauce for Zwift running locally on its default port (1080)
rem   * A layout file exported from RideWorks Settings (or the built-in default)
rem
rem Usage:
rem   live-hud.cmd                       use .\rideworks-live-layout.json
rem   live-hud.cmd --layout C:\path\rideworks-live-layout.json
rem   live-hud.cmd --hidden              start hidden (reveal with Ctrl+Alt+H)
rem   live-hud.cmd --watch               reload the layout when the file changes
rem
rem This script does not require the RideWorks Linux server to be running.

setlocal
set "PYTHONEXE=python"
where "%PYTHONEXE%" >nul 2>nul
if errorlevel 1 (
  echo RideWorks Live: Python was not found on PATH.
  echo Install Python 3.10 or newer from https://www.python.org/downloads/windows/
  echo and tick "Add python.exe to PATH" during setup.
  exit /b 1
)

rem Locate the RideWorks checkout that contains the rideworks package.
set "RIDEWORKS_ROOT=%~dp0..\.."
if not exist "%RIDEWORKS_ROOT%\rideworks\live\cli.py" (
  echo RideWorks Live: could not find the rideworks package next to this script.
  echo Run this launcher from the repository's tools\live folder, or pass the
  echo checkout on PYTHONPATH.
  exit /b 1
)

set "PYTHONPATH=%RIDEWORKS_ROOT%;%PYTHONPATH%"
"%PYTHONEXE%" -m rideworks.live %*
endlocal
