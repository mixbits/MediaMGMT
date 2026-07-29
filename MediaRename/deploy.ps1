# MediaRename one-shot Windows deployment.
# Everything installs INSIDE the project directory: Python deps -> .\venv\.
# Nothing is installed system-wide.
#
# Linux/macOS hosts: use ./deploy.sh instead.

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Assert-Command([string]$Name, [string]$Hint) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required command not found on PATH: $Name. $Hint"
    }
}

Write-Host "MediaRename deploy (Windows)" -ForegroundColor Green
Write-Host "Project: $Root"

Write-Step "Checking prerequisites (Python)"
Assert-Command "python" "Install Python 3.10+ from https://python.org with the tcl/tk option enabled."
Write-Host "  Python: $(& python --version 2>&1)"

# ---- venv hardening ---------------------------------------------------------
Write-Step "Creating / repairing Python venv at .\venv\"
# A venv carried over from Linux, or one whose pip no longer resolves (the
# project folder was moved - the Scripts\*.exe shims hard-code their creation
# path), is rebuilt instead of failing later inside pip.
$VenvPath   = Join-Path $Root "venv"
$VenvPython = Join-Path $VenvPath "Scripts\python.exe"
$VenvPythonw = Join-Path $VenvPath "Scripts\pythonw.exe"

if (Test-Path $VenvPath) {
    $recreate = $false
    if ((Test-Path (Join-Path $VenvPath "bin")) -and -not (Test-Path $VenvPython)) {
        Write-Host "  Wrong-platform venv detected (venv\bin\ from Unix) - recreating." -ForegroundColor Yellow
        $recreate = $true
    }
    elseif (-not (Test-Path $VenvPython)) {
        Write-Host "  Incomplete venv detected (no Scripts\python.exe) - recreating." -ForegroundColor Yellow
        $recreate = $true
    }
    else {
        # Probe pip FUNCTIONALLY, never by file existence.
        cmd /c "`"$VenvPython`" -m pip --version >nul 2>&1"
        if ($LASTEXITCODE -ne 0) {
            Write-Host "  venv has no usable pip (moved project or partial create) - recreating." -ForegroundColor Yellow
            $recreate = $true
        }
    }
    if ($recreate) { Remove-Item -Recurse -Force $VenvPath }
    else { Write-Host "  Existing venv found - reusing." }
}

if (-not (Test-Path $VenvPython)) {
    python -m venv $VenvPath
    if (-not (Test-Path $VenvPython)) {
        throw "venv was created but Scripts\python.exe is missing."
    }
    Write-Host "  Created .\venv"
}
if (-not (Test-Path $VenvPythonw)) {
    throw "venv\Scripts\pythonw.exe is missing - reinstall Python with Tcl/Tk support (needed for the consoleless GUI)."
}

# Always drive pip through the venv's python - never venv\Scripts\pip.exe.
Write-Step "Installing Python dependencies from requirements.txt"
& $VenvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip self-upgrade failed." }
& $VenvPython -m pip install -r (Join-Path $Root "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "pip install -r requirements.txt failed." }

Write-Step "Ensuring runtime directories"
@(
    (Join-Path $Root "data"),
    (Join-Path $Root "data\operations"),
    (Join-Path $Root "logs"),
    (Join-Path $Root "debug"),
    (Join-Path $Root "images"),
    (Join-Path $Root "packaging"),
    (Join-Path $Root "scripts"),
    (Join-Path $Root "gui")
) | ForEach-Object {
    if (-not (Test-Path $_)) {
        New-Item -ItemType Directory -Path $_ | Out-Null
        Write-Host "  Created $_"
    }
    else {
        Write-Host "  OK $_"
    }
}

# ---- Tk verification --------------------------------------------------------
# `import tkinter` alone is NOT enough: Python 3.13 venvs on Windows import it
# fine but die at Tk() with "Can't find a usable init.tcl". Build a real window.
Write-Step "Verifying the venv can build a Tk window"
& $VenvPython (Join-Path $Root "scripts\verify_tk.py")
if ($LASTEXITCODE -ne 0) {
    throw "The venv cannot create a Tk window - the GUI would fail to start. Reinstall Python with the tcl/tk option, delete .\venv, and re-run .\deploy.ps1."
}

Write-Step "Verifying the headless CLI"
$CliPy = Join-Path $Root "scripts\app.py"
if (-not (Test-Path $CliPy)) {
    throw "Missing scripts\app.py - the CLI engine app.bat routes to."
}
& $VenvPython $CliPy --help | Out-Null
if ($LASTEXITCODE -ne 0) { throw "scripts\app.py --help failed - the venv or its dependencies are broken." }
Write-Host "  scripts\app.py --help OK"

# ---- Branding assets --------------------------------------------------------
$IcoPath = Join-Path $Root "images\icon.ico"
$PngPath = Join-Path $Root "images\icon.png"
$HaveIcons = (Test-Path $IcoPath) -and (Test-Path $PngPath)
if (-not $HaveIcons) {
    Write-Host ""
    Write-Host "  WARNING: images\icon.ico and/or images\icon.png are missing." -ForegroundColor Yellow
    Write-Host "           app.bat refuses to start without both, and MediaRename.lnk" -ForegroundColor Yellow
    Write-Host "           cannot be created. Add them, then re-run .\deploy.ps1." -ForegroundColor Yellow
}

# ---- Branded Explorer shortcut ----------------------------------------------
# .bat files cannot carry a custom icon in Explorer - Windows draws every .bat
# from the global batfile association (imageres.dll,-68). The branded .lnk is
# the double-click entry point; it targets pythonw.exe so no console appears.
# Shortcuts store absolute paths, so re-run deploy.ps1 after moving the folder.
if ($HaveIcons) {
    Write-Step "Creating branded MediaRename.lnk shortcut (Explorer icon for the launcher)"
    $LnkPath = Join-Path $Root "MediaRename.lnk"
    try {
        $WScriptShell = New-Object -ComObject WScript.Shell
        $Shortcut = $WScriptShell.CreateShortcut($LnkPath)
        $Shortcut.TargetPath = $VenvPythonw
        $Shortcut.Arguments = '"' + (Join-Path $Root 'gui\app_window.py') + '"'
        $Shortcut.WorkingDirectory = $Root
        $Shortcut.IconLocation = "$IcoPath,0"
        $Shortcut.Description = "MediaRename - batch TV episode renamer with preview and undo"
        $Shortcut.Save()
        Write-Host "  Created MediaRename.lnk (re-run deploy if you move the project folder)"
    }
    catch {
        Write-Host ("  WARNING: could not create MediaRename.lnk: {0}" -f $_.Exception.Message) -ForegroundColor Yellow
    }

    # Explorer caches shortcut icons aggressively and keyed by path. If this
    # .lnk was ever rendered while images\icon.ico was missing (a fresh deploy
    # before the branding assets landed), the blank result sticks until the
    # cache is refreshed - so nudge it on every deploy.
    try {
        & ie4uinit.exe -show
        Write-Host "  Refreshed the Explorer icon cache"
    }
    catch {
        Write-Host "  NOTE: could not refresh the icon cache. If MediaRename.lnk shows a" -ForegroundColor Yellow
        Write-Host "        blank or generic icon, run:  ie4uinit.exe -show" -ForegroundColor Yellow
    }
}

Write-Host ""
Write-Host "-----------------------------------------------------" -ForegroundColor Green
Write-Host " Deployment complete - MediaRename is ready to run!" -ForegroundColor Green
Write-Host "-----------------------------------------------------" -ForegroundColor Green
Write-Host ""
Write-Host " Next steps:" -ForegroundColor Yellow
if ($HaveIcons) {
    Write-Host "   MediaRename.lnk                 # double-click: branded GUI, no console"
}
Write-Host "   .\app.bat                       # same GUI via the launcher"
Write-Host "   .\app.bat --help                # headless CLI usage"
Write-Host "   .\app.bat scan <library>        # preview the rename plan, change nothing"
Write-Host "   .\app.bat rename <library>      # apply S##E## codes"
Write-Host "   .\app.bat history               # list operations you can undo"
Write-Host "   .\app.bat undo <id>             # reverse an operation"
Write-Host ""
Write-Host " Docs: README.md  |  logs\changelog.md  |  debug\troubleshooting.md"
Write-Host " Linux: use ./deploy.sh and ./app.sh on Linux hosts"
Write-Host ""
