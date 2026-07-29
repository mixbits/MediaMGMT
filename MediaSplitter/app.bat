@echo off
setlocal
cd /d "%~dp0"

REM ---- preflight: project-local dependencies must exist ------------------
if not exist "node_modules\" (
  echo ERROR: node_modules\ is missing. Run .\deploy.ps1 first. 1>&2
  pause
  exit /b 1
)
if not exist "node_modules\ffmpeg-static\" (
  echo ERROR: node_modules\ffmpeg-static is missing. Run .\deploy.ps1 first. 1>&2
  pause
  exit /b 1
)
if not exist "images\icon.ico" (
  echo ERROR: images\icon.ico is missing - required branding asset. 1>&2
  pause
  exit /b 1
)
if not exist "images\icon.png" (
  echo ERROR: images\icon.png is missing - required branding asset. 1>&2
  pause
  exit /b 1
)
if not exist "output\" mkdir "output"

REM ---- environment contract ----------------------------------------------
set "MEDIASPLITTER_ROOT=%CD%"
set "MEDIASPLITTER_ICON_ICO=%CD%\images\icon.ico"
set "MEDIASPLITTER_ICON_PNG=%CD%\images\icon.png"
set "MEDIASPLITTER_PLATFORM=windows"

where node >nul 2>nul
if errorlevel 1 (
  echo ERROR: node was not found on PATH. Install Node.js 18+ from https://nodejs.org and re-run .\deploy.ps1. 1>&2
  pause
  exit /b 1
)

REM ---- routing: no args / --gui -> GUI, anything else -> Node CLI ---------
REM All branches forward arguments with %%* (never %%2..%%9 - that caps at 8).
if "%~1"=="" goto GUI
if /I "%~1"=="--gui" goto GUI
goto CLI

:GUI
if not exist "venv\Scripts\pythonw.exe" (
  echo ERROR: Python venv is missing or incomplete. Run .\deploy.ps1 first. 1>&2
  pause
  exit /b 1
)
REM Headless launch: pythonw has no console, "start" detaches it so this
REM window closes immediately. The app exits when the Tk window is closed.
REM To see GUI errors during debugging, run: venv\Scripts\python.exe python\app_window.py
start "MediaSplitter" "venv\Scripts\pythonw.exe" "python\app_window.py" %*
exit /b 0

:CLI
node "cli\index.js" %*
exit /b %ERRORLEVEL%
