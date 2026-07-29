@echo off
setlocal
cd /d "%~dp0"

REM ---- preflight: project-local dependencies must exist ------------------
if not exist "venv\Scripts\pythonw.exe" (
  echo ERROR: Python venv is missing or incomplete. Run .\deploy.ps1 first. 1>&2
  exit /b 1
)
if not exist "node_modules\ffmpeg-static\" (
  echo ERROR: node_modules\ffmpeg-static is missing. Run .\deploy.ps1 first. 1>&2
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
if not exist "output\" mkdir "output"

REM ---- environment contract ----------------------------------------------
set "MEDIASHRINK_ROOT=%CD%"
set "MEDIASHRINK_ICON_ICO=%CD%\images\icon.ico"
set "MEDIASHRINK_ICON_PNG=%CD%\images\icon.png"
set "MEDIASHRINK_PLATFORM=windows"

REM ---- routing: no args / --gui -> GUI, anything else -> Python CLI -------
REM All branches forward arguments with %* (never %2..%9 - that caps at 8).
if "%~1"=="" goto GUI
if /I "%~1"=="--gui" goto GUI
goto CLI

:GUI
REM Launch pythonw with no console. Window/taskbar icons come from images\ via scripts\app.py.
set "VBS=%TEMP%\mediashrink_launch_%RANDOM%.vbs"
>"%VBS%" echo Set sh = CreateObject("WScript.Shell")
>>"%VBS%" echo sh.CurrentDirectory = "%~dp0"
>>"%VBS%" echo sh.Run """%~dp0venv\Scripts\pythonw.exe"" ""%~dp0scripts\app.py""", 0, False
wscript //nologo "%VBS%"
del "%VBS%" >nul 2>&1
exit /b 0

:CLI
"venv\Scripts\python.exe" "cli\index.py" %*
exit /b %ERRORLEVEL%
