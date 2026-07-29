@echo off
REM app.bat — launch MediaMerge on Windows
REM   no args / --gui  → branded Tk window (images\icon.ico on taskbar), no console
REM   other args       → headless Node CLI in this console
REM Linux/macOS: use ./app.sh
REM
REM Icon contract (this launcher owns the paths):
REM   MEDIAMERGE_ICON_ICO = images\icon.ico  (Windows window/taskbar)
REM   MEDIAMERGE_ICON_PNG = images\icon.png  (branding / cross-platform fallback)
REM Explorer icon: .bat files cannot embed icons — double-click MediaMerge.lnk
REM (created by deploy.ps1) for the branded, consoleless GUI launch.

setlocal EnableExtensions
cd /d "%~dp0"

if not exist "node_modules\" (
  echo ERROR: .\node_modules missing. Run .\deploy.ps1 first. 1>&2
  exit /b 1
)

if not exist "node_modules\ffmpeg-static\" (
  echo ERROR: ffmpeg-static not installed. Run .\deploy.ps1 first. 1>&2
  exit /b 1
)

if not exist "images\icon.ico" (
  echo ERROR: .\images\icon.ico missing. Place the Windows app icon there. 1>&2
  exit /b 1
)
if not exist "images\icon.png" (
  echo ERROR: .\images\icon.png missing. Place the PNG app icon there. 1>&2
  exit /b 1
)

if not exist "output\" mkdir "output"
if not exist "batch\" mkdir "batch"
if not exist "batch\queue.txt" type nul > "batch\queue.txt"

REM Absolute icon paths for the Python GUI / any child process
set "MEDIAMERGE_ROOT=%~dp0"
set "MEDIAMERGE_ICON_ICO=%~dp0images\icon.ico"
set "MEDIAMERGE_ICON_PNG=%~dp0images\icon.png"
set "MEDIAMERGE_PLATFORM=windows"

set "VENV_PY=%~dp0venv\Scripts\python.exe"
set "VENV_PYW=%~dp0venv\Scripts\pythonw.exe"

if "%~1"=="" goto :gui
if /I "%~1"=="--gui" goto :gui

REM Everything else stays headless in this console.
REM cli/index.js strips leading --cli / --no-gui, so %* is safe for all branches.
node "cli\index.js" %*
exit /b %ERRORLEVEL%

:gui
if not exist "%VENV_PY%" (
  echo ERROR: .\venv missing or not a Windows venv. Run .\deploy.ps1 first. 1>&2
  pause
  exit /b 1
)
REM pythonw = no console window; start = this cmd window closes immediately.
REM Closing the Tk window ends the GUI process — no orphan terminal remains.
if exist "%VENV_PYW%" (
  start "" "%VENV_PYW%" "%~dp0python\app_window.py"
) else (
  start "" "%VENV_PY%" "%~dp0python\app_window.py"
)
exit /b 0
