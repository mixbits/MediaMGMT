# MediaSplitter one-shot Windows deployment.
# Everything installs INSIDE the project directory: Node deps -> .\node_modules\
# (including the ffmpeg/ffprobe binaries), Python deps -> .\venv\. Nothing is
# installed system-wide.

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

Write-Host "MediaSplitter deploy (Windows)" -ForegroundColor Green
Write-Host "Project: $Root"

Write-Step "Checking prerequisites (Node.js + Python)"
Assert-Command "node" "Install Node.js 18+ from https://nodejs.org (includes npm)."
Assert-Command "npm"  "Install Node.js 18+ from https://nodejs.org (includes npm)."
Assert-Command "python" "Install Python 3.9+ from https://python.org with the tcl/tk option enabled."
Write-Host "  Node:   $(& node --version)"
Write-Host "  npm:    $(& npm --version)"
Write-Host "  Python: $(& python --version 2>&1)"

Write-Step "Installing Node modules into .\node_modules\ (ffmpeg-static + ffprobe-static)"
npm install --no-fund --no-audit
if ($LASTEXITCODE -ne 0) { throw "npm install failed (exit code $LASTEXITCODE)." }

# ---- venv hardening ---------------------------------------------------------
Write-Step "Creating / repairing Python venv at .\venv\"
$VenvPath   = Join-Path $Root "venv"
$VenvPython = Join-Path $VenvPath "Scripts\python.exe"

if (Test-Path $VenvPath) {
    $recreate = $false
    if ((Test-Path (Join-Path $VenvPath "bin")) -and -not (Test-Path $VenvPython)) {
        Write-Host "  Wrong-platform venv detected (venv\bin\ from Unix, no Scripts\python.exe) - recreating." -ForegroundColor Yellow
        $recreate = $true
    }
    elseif (-not (Test-Path $VenvPython)) {
        Write-Host "  Incomplete venv detected (no Scripts\python.exe) - recreating." -ForegroundColor Yellow
        $recreate = $true
    }
    else {
        # Probe pip FUNCTIONALLY, never by file existence: a moved project keeps a
        # stale Scripts\pip.exe whose embedded python path no longer resolves.
        cmd /c "`"$VenvPython`" -m pip --version >nul 2>&1"
        if ($LASTEXITCODE -ne 0) {
            Write-Host "  Incomplete venv detected (pip missing or moved project) - recreating." -ForegroundColor Yellow
            $recreate = $true
        }
    }
    if ($recreate) {
        Remove-Item -Recurse -Force $VenvPath
    }
}

if (-not (Test-Path $VenvPython)) {
    python -m venv $VenvPath
    if (-not (Test-Path $VenvPython)) {
        throw "venv creation failed - Scripts\python.exe missing. Reinstall Python from python.org."
    }
}

# Always drive pip through the venv's python.exe - never venv\bin\pip here.
Write-Step "Installing Python dependencies from requirements.txt into .\venv\"
& $VenvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip self-upgrade failed (exit code $LASTEXITCODE)." }
& $VenvPython -m pip install -r (Join-Path $Root "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "pip install -r requirements.txt failed (exit code $LASTEXITCODE)." }

Write-Step "Ensuring project folders"
foreach ($dir in @("output", "logs", "debug")) {
    $p = Join-Path $Root $dir
    if (-not (Test-Path $p)) {
        New-Item -ItemType Directory -Path $p | Out-Null
        Write-Host "  Created $dir\"
    } else {
        Write-Host "  OK $dir\"
    }
}

Write-Step "Creating branded MediaSplitter.lnk shortcut (Explorer icon for the launcher)"
# .bat files cannot carry a custom icon in Explorer - the branded .lnk is the
# double-click entry point. It targets pythonw directly: no console at all.
$LnkPath = Join-Path $Root "MediaSplitter.lnk"
$WScriptShell = New-Object -ComObject WScript.Shell
$Shortcut = $WScriptShell.CreateShortcut($LnkPath)
$Shortcut.TargetPath = Join-Path $Root "venv\Scripts\pythonw.exe"
$Shortcut.Arguments = "`"$(Join-Path $Root 'python\app_window.py')`""
$Shortcut.WorkingDirectory = $Root
$Shortcut.IconLocation = "$(Join-Path $Root 'images\icon.ico'),0"
$Shortcut.Description = "MediaSplitter - split one video into 2-5 segments"
$Shortcut.Save()
Write-Host "  Created MediaSplitter.lnk (re-run deploy if you move the project folder)"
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

Write-Step "Verifying ffmpeg / ffprobe resolution (project-local binaries)"
$pathsJson = & node (Join-Path $Root "cli\index.js") paths --json
if ($LASTEXITCODE -ne 0) { throw "cli\index.js paths --json failed - node_modules incomplete?" }
Write-Host "  $pathsJson"

Write-Host ""
Write-Host "------------------------------------------------------" -ForegroundColor Green
Write-Host " Deployment complete - MediaSplitter is ready to run! " -ForegroundColor Green
Write-Host "------------------------------------------------------" -ForegroundColor Green
Write-Host ""
Write-Host " Next steps:" -ForegroundColor Yellow
Write-Host "   .\app.bat                 launch the GUI"
Write-Host "   .\app.bat help            CLI usage"
Write-Host "   .\app.bat split <file> --at 00:01:30,00:03:00"
Write-Host ""
Write-Host " Outputs land in .\output\ - docs: README.md | logs\changelog.md | debug\troubleshooting.md"
Write-Host " Linux/macOS/NAS hosts: use ./deploy.sh and ./app.sh instead."
Write-Host ""
