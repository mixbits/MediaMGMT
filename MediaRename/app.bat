@echo off
setlocal
cd /d "%~dp0"

REM MediaRename Windows launcher.
REM Routing: no arguments or --gui -> branded Tk GUI (no console).
REM          any other argument -> headless Typer CLI (scripts\app.py).
REM Every diagnostic goes to stderr (1>&2) so machine-readable stdout stays clean.

REM ---- preflight: project-local dependencies must exist ------------------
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
if not exist "data\operations\" mkdir "data\operations"

REM ---- environment contract ----------------------------------------------
set "MEDIARENAME_ROOT=%CD%"
set "MEDIARENAME_ICON_ICO=%CD%\images\icon.ico"
set "MEDIARENAME_ICON_PNG=%CD%\images\icon.png"
set "MEDIARENAME_PLATFORM=windows"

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
set "VBS=%TEMP%\mediarename_launch_%RANDOM%.vbs"
>"%VBS%" echo Set sh = CreateObject("WScript.Shell")
>>"%VBS%" echo sh.CurrentDirectory = "%~dp0"
>>"%VBS%" echo sh.Run """%~dp0venv\Scripts\pythonw.exe"" ""%~dp0gui\app_window.py""", 0, False
wscript //nologo "%VBS%"
del "%VBS%" >nul 2>&1
exit /b 0

:CLI
"venv\Scripts\python.exe" "scripts\app.py" %*
exit /b %ERRORLEVEL%
