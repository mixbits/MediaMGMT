@echo off
setlocal
cd /d "%~dp0"

REM MediaRemux Windows launcher.
REM Routing: no args or --gui -> branded Tk GUI (no console).
REM          any other argument -> headless Python CLI (cli\index.py).
REM Every diagnostic goes to stderr (1>&2) so `--json` stdout stays parseable.

REM ---- preflight: project-local tools must exist --------------------------
if not exist "node_modules\" (
  echo ERROR: node_modules\ is missing. Run .\deploy.ps1 first. 1>&2
  exit /b 1
)
if not exist "node_modules\ffmpeg-static\" (
  echo ERROR: node_modules\ffmpeg-static is missing. Run .\deploy.ps1 first. 1>&2
  exit /b 1
)
if not exist "venv\Scripts\python.exe" (
  echo ERROR: Python venv is missing or incomplete. Run .\deploy.ps1 first. 1>&2
  exit /b 1
)
if not exist "images\icon.ico" (
  echo ERROR: images\icon.ico is missing - required branding asset. 1>&2
  exit /b 1
)
if not exist "images\icon.png" (
  echo ERROR: images\icon.png is missing - required branding asset. 1>&2
  exit /b 1
)
if not exist "logs\" mkdir "logs"

REM ---- environment contract ----------------------------------------------
set "MEDIAREMUX_ROOT=%CD%"
set "MEDIAREMUX_ICON_ICO=%CD%\images\icon.ico"
set "MEDIAREMUX_ICON_PNG=%CD%\images\icon.png"
set "MEDIAREMUX_PLATFORM=windows"

REM ---- routing -------------------------------------------------------------
REM All branches forward arguments with %* (never %1..%9 - that caps at 9).
if "%~1"=="" goto GUI
if /I "%~1"=="--gui" goto GUI
goto CLI

:GUI
if not exist "venv\Scripts\pythonw.exe" (
  echo ERROR: venv\Scripts\pythonw.exe missing - run .\deploy.ps1 first. 1>&2
  exit /b 1
)
REM Launch pythonw with no console via a throwaway VBS shim.
set "VBS=%TEMP%\mediaremux_launch_%RANDOM%.vbs"
>"%VBS%" echo Set sh = CreateObject("WScript.Shell")
>>"%VBS%" echo sh.CurrentDirectory = "%~dp0"
>>"%VBS%" echo sh.Run """%~dp0venv\Scripts\pythonw.exe"" ""%~dp0gui\app.py""", 0, False
wscript //nologo "%VBS%"
del "%VBS%" >nul 2>&1
exit /b 0

:CLI
"venv\Scripts\python.exe" "cli\index.py" %*
exit /b %ERRORLEVEL%
