# MediaShrink one-shot Windows deployment
# Creates ./venv, installs Python + Node dependencies, ensures media/output, confirms readiness.

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Assert-Command([string]$Name) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required command not found on PATH: $Name"
    }
}

Write-Host "MediaShrink deploy (Windows)" -ForegroundColor Green
Write-Host "Project: $Root"

Write-Step "Checking prerequisites (Python + Node.js)"
Assert-Command "python"
Assert-Command "node"
Assert-Command "npm"

$pyVersion = & python --version 2>&1
$nodeVersion = & node --version 2>&1
$npmVersion = & npm --version 2>&1
Write-Host "  Python: $pyVersion"
Write-Host "  Node:   $nodeVersion"
Write-Host "  npm:    $npmVersion"

$venvPath = Join-Path $Root "venv"
$pythonw = Join-Path $venvPath "Scripts\pythonw.exe"

# ---- venv hardening ---------------------------------------------------------
Write-Step "Creating / repairing virtual environment at .\venv\"
# A checkout copied from Linux leaves a venv/bin/ tree that cannot run here.
# Rebuild it instead of failing later
# inside pip. Always drive pip via the venv's python - never venv\Scripts\pip.exe.
if (Test-Path $venvPath) {
    $recreate = $false
    if ((Test-Path (Join-Path $venvPath "bin")) -and -not (Test-Path $pythonw)) {
        Write-Host "  Wrong-platform venv detected (venv\bin\ from Unix, no Scripts\pythonw.exe) - recreating." -ForegroundColor Yellow
        $recreate = $true
    }
    elseif (-not (Test-Path $pythonw)) {
        Write-Host "  Incomplete venv detected (no Scripts\pythonw.exe) - recreating." -ForegroundColor Yellow
        $recreate = $true
    }
    else {
        # Probe pip functionally (parity with deploy.sh): a moved project keeps a
        # stale Scripts\pip.exe whose embedded python path no longer resolves.
        cmd /c "`"$(Join-Path $venvPath 'Scripts\python.exe')`" -m pip --version >nul 2>&1"
        if ($LASTEXITCODE -ne 0) {
            Write-Host "  venv has no usable pip (moved project or partial create) - recreating." -ForegroundColor Yellow
            $recreate = $true
        }
    }
    if ($recreate) {
        Remove-Item -Recurse -Force $venvPath
    }
    else {
        Write-Host "  Existing venv found - reusing."
    }
}
if (-not (Test-Path $pythonw)) {
    python -m venv $venvPath
    if (-not (Test-Path $pythonw)) {
        throw "venv was created but pythonw.exe is missing. Reinstall Python with Tcl/Tk support."
    }
}

Write-Step "Installing Python dependencies from requirements.txt"
$venvPython = Join-Path $venvPath "Scripts\python.exe"
& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -r (Join-Path $Root "requirements.txt")

Write-Step "Installing Node.js modules into .\node_modules\ (FFmpeg binaries)"
if (-not (Test-Path (Join-Path $Root "package.json"))) {
    throw "package.json is missing."
}
npm install --prefix $Root

Write-Step "Verifying FFmpeg / FFprobe resolution"
$resolveScript = Join-Path $Root "scripts\resolve_bins.js"
$binOut = & node $resolveScript
$lines = @($binOut -split "`r?`n" | Where-Object { $_.Trim() -ne "" })
if ($lines.Count -lt 2) {
    throw "Could not resolve ffmpeg/ffprobe paths via scripts/resolve_bins.js"
}
$ffmpeg = $lines[0].Trim()
$ffprobe = $lines[1].Trim()
if (-not (Test-Path $ffmpeg)) { throw "ffmpeg binary missing: $ffmpeg" }
if (-not (Test-Path $ffprobe)) { throw "ffprobe binary missing: $ffprobe" }
Write-Host "  ffmpeg:  $ffmpeg"
Write-Host "  ffprobe: $ffprobe"

if (-not (Test-Path (Join-Path $Root "scripts\compressor.py"))) {
    throw "Missing scripts\compressor.py - encode core must live under scripts\"
}
if (-not (Test-Path (Join-Path $Root "cli\index.py"))) {
    throw "Missing cli\index.py - the headless CLI entry point app.bat routes to"
}

Write-Step "Verifying the headless CLI"
& $venvPython (Join-Path $Root "cli\index.py") help | Out-Null
if ($LASTEXITCODE -ne 0) { throw "cli\index.py help failed - venv or compressor import is broken" }
Write-Host "  cli\index.py help OK"

Write-Step "Ensuring project folders (media, output, logs, debug, images, packaging)"
@(
    (Join-Path $Root "media"),
    (Join-Path $Root "output"),
    (Join-Path $Root "logs"),
    (Join-Path $Root "debug"),
    (Join-Path $Root "scripts"),
    (Join-Path $Root "cli"),
    (Join-Path $Root "images"),
    (Join-Path $Root "packaging")
) | ForEach-Object {
    if (-not (Test-Path $_)) {
        New-Item -ItemType Directory -Path $_ | Out-Null
        Write-Host "  Created $_"
    }
    else {
        Write-Host "  OK $_"
    }
}
# Keep empty dirs trackable in git
foreach ($keep in @("media\.gitkeep", "output\.gitkeep")) {
    $keepPath = Join-Path $Root $keep
    if (-not (Test-Path $keepPath)) {
        New-Item -ItemType File -Path $keepPath | Out-Null
    }
}
if (-not (Test-Path (Join-Path $Root "images\icon.ico")) -or -not (Test-Path (Join-Path $Root "images\icon.png"))) {
    Write-Host "  WARNING: Expected images\icon.ico and images\icon.png" -ForegroundColor Yellow
}

Write-Step "Creating branded MediaShrink.lnk shortcut (Explorer icon for the launcher)"
# .bat files cannot carry a custom icon in Explorer - Windows draws every .bat
# from the global batfile association (imageres.dll,-68). The branded .lnk is
# the double-click entry point; it targets pythonw.exe directly so no console
# window appears. Shortcuts store absolute paths, so moving or renaming the
# project folder orphans this file - re-run deploy.ps1 to repoint it.
$LnkPath = Join-Path $Root "MediaShrink.lnk"
$IcoPath = Join-Path $Root "images\icon.ico"
if (-not (Test-Path $IcoPath)) {
    Write-Host "  WARNING: images\icon.ico missing - skipping MediaShrink.lnk" -ForegroundColor Yellow
}
else {
    try {
        $WScriptShell = New-Object -ComObject WScript.Shell
        $Shortcut = $WScriptShell.CreateShortcut($LnkPath)
        $Shortcut.TargetPath = $pythonw
        $Shortcut.Arguments = "`"$(Join-Path $Root 'scripts\app.py')`""
        $Shortcut.WorkingDirectory = $Root
        $Shortcut.IconLocation = "$IcoPath,0"
        $Shortcut.Description = "MediaShrink - compress movies to 1080P H.265 10-bit 5.1"
        $Shortcut.Save()
        Write-Host "  Created MediaShrink.lnk (re-run deploy if you move the project folder)"
        # Explorer caches shortcut icons aggressively and keyed by path. If this
        # .lnk was ever rendered while images\icon.ico was missing, the blank
        # result sticks until the cache is refreshed - so nudge it every deploy.
        try {
            & ie4uinit.exe -show
            Write-Host "  Refreshed the Explorer icon cache"
        }
        catch {
            Write-Host "  NOTE: if the shortcut shows a blank icon, run:  ie4uinit.exe -show"
        }
    }
    catch {
        Write-Host "  WARNING: could not create MediaShrink.lnk: $($_.Exception.Message)" -ForegroundColor Yellow
    }
}

# Remove legacy artifacts if present
foreach ($legacy in @("app.exe")) {
    $legacyPath = Join-Path $Root $legacy
    if (Test-Path $legacyPath) {
        Remove-Item -Force $legacyPath
        Write-Host "  Removed legacy $legacy"
    }
}

Write-Host ""
Write-Host "-----------------------------------------------------" -ForegroundColor Green
Write-Host " Deployment complete - MediaShrink is ready to run!" -ForegroundColor Green
Write-Host "-----------------------------------------------------" -ForegroundColor Green
Write-Host ""
Write-Host " Next steps:" -ForegroundColor Yellow
Write-Host "   1. Double-click  MediaShrink.lnk  - branded Explorer icon, no console"
Write-Host "      (or .\app.bat - same GUI, but Explorer shows the generic .bat icon)"
Write-Host "   2. Place source movies in .\media\  (folder created by deploy)"
Write-Host "   3. Adjust the compression slider, review the GB estimate, then Start"
Write-Host "   4. Finished files land in .\output\  (folder created by deploy)"
Write-Host ""
Write-Host " Docs: README.md  |  logs\changelog.md  |  debug\troubleshooting.md"
Write-Host " Linux: use ./deploy.sh and ./app.sh on Linux hosts"
Write-Host ""
