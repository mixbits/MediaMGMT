# deploy.ps1 — one-shot local dependency + directory bootstrap for MediaMerge (Windows)
# Installs Python deps into .\venv and Node deps into .\node_modules.
# Does not install packages into system Python/npm global locations.
# Linux/macOS: use ./deploy.sh instead.

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host '=== MediaMerge deploy (Windows) ==='
Write-Host "Project root: $Root"
Write-Host ''

function Die([string]$Message) {
  Write-Host "ERROR: $Message" -ForegroundColor Red
  exit 1
}

function Have-Command([string]$Name) {
  return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}

function Pick-Python {
  if (Have-Command 'python') { return 'python' }
  if (Have-Command 'py') { return 'py' }
  if (Have-Command 'python3') { return 'python3' }
  Die 'Python not found on PATH. Install Python 3, then re-run .\deploy.ps1'
}

# --- Unblock project files (Mark-of-the-Web) --------------------------------
# Files copied from a NAS/network share carry a Zone.Identifier stream that
# makes Explorer show an "Unknown Publisher" warning on app.bat / deploy.ps1.

Write-Host '[0/5] Unblocking project files (removes Unknown Publisher prompt)'
try {
  Get-ChildItem -Path $Root -File | Unblock-File -ErrorAction SilentlyContinue
  foreach ($d in @('cli', 'python', 'scripts', 'packaging', 'images', 'logs', 'debug', 'batch')) {
    $p = Join-Path $Root $d
    if (Test-Path $p) {
      Get-ChildItem -Path $p -Recurse -File | Unblock-File -ErrorAction SilentlyContinue
    }
  }
  Write-Host '  OK'
} catch {
  Write-Host '  WARNING: could not unblock some files (continuing)'
}
Write-Host ''

# --- Node / npm ------------------------------------------------------------

Write-Host '[1/5] Node.js dependencies -> .\node_modules\'
if (-not (Have-Command 'node')) { Die 'Node.js not found on PATH. Install Node.js, then re-run .\deploy.ps1' }
if (-not (Have-Command 'npm')) { Die 'npm not found on PATH. Install Node.js (includes npm), then re-run .\deploy.ps1' }
$nodeV = node -v
$npmV = npm -v
Write-Host "  node $nodeV | npm $npmV"
npm install --no-fund --no-audit
if ($LASTEXITCODE -ne 0) { Die 'npm install failed' }

# A checkout copied from Linux/NAS leaves a Linux ffmpeg binary that npm
# considers "up to date". Re-run the install scripts to fetch the .exe builds.
if (-not (Test-Path (Join-Path $Root 'node_modules\ffmpeg-static\ffmpeg.exe'))) {
  Write-Host '  ffmpeg.exe missing (Linux/NAS install leftover) - fetching Windows binaries'
  npm rebuild ffmpeg-static ffprobe-static
  if ($LASTEXITCODE -ne 0) { Die 'npm rebuild ffmpeg-static/ffprobe-static failed' }
  if (-not (Test-Path (Join-Path $Root 'node_modules\ffmpeg-static\ffmpeg.exe'))) {
    Die 'ffmpeg.exe still missing after rebuild. Delete .\node_modules and re-run .\deploy.ps1'
  }
}
Write-Host '  OK'
Write-Host ''

# --- Python venv -----------------------------------------------------------

Write-Host '[2/5] Python virtualenv -> .\venv\'
$Py = Pick-Python
$pyVer = & $Py --version 2>&1
Write-Host "  using: $Py - $pyVer"

$VenvDir = Join-Path $Root 'venv'
$VenvPy = Join-Path $Root 'venv\Scripts\python.exe'

# Drop unusable venvs (parity with deploy.sh): a venv created on Linux/NAS
# only has venv/bin (no Scripts\python.exe); a partial create may lack pip.
if (Test-Path $VenvDir) {
  if (-not (Test-Path $VenvPy)) {
    Write-Host '  existing .\venv is a Linux/incomplete venv - removing so a Windows venv can be created'
    Remove-Item -Recurse -Force $VenvDir
  } else {
    # A moved/renamed project keeps the creation-time python path baked into
    # venv\Scripts\*.exe, so pip.exe fails silently. Probe pip functionally
    # (not by file existence) and rebuild when it is broken.
    cmd /c "`"$VenvPy`" -m pip --version >nul 2>&1"
    if ($LASTEXITCODE -ne 0) {
      Write-Host '  existing .\venv has no usable pip (moved project or partial create) - removing and recreating'
      Remove-Item -Recurse -Force $VenvDir
    }
  }
}

if (-not (Test-Path $VenvDir)) {
  & $Py -m venv $VenvDir
  if ($LASTEXITCODE -ne 0) { Die 'Failed to create .\venv' }
  Write-Host '  created .\venv'
} else {
  Write-Host '  .\venv already exists - reusing'
}

cmd /c "`"$VenvPy`" -m pip --version >nul 2>&1"
if ($LASTEXITCODE -ne 0) { Die "venv pip not usable after creation: $VenvPy -m pip" }

# Always drive pip through the venv's python - never venv\Scripts\pip.exe.
# The .exe shim hard-codes its creation path and breaks when the project moves.
& $VenvPy -m pip install --upgrade pip | Out-Null
& $VenvPy -m pip install -r (Join-Path $Root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { Die 'pip install failed' }
Write-Host '  OK'
Write-Host ''

# --- Project directories ----------------------------------------------------

Write-Host '[3/5] Project directories + icon assets'
New-Item -ItemType Directory -Force -Path (Join-Path $Root 'output') | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Root 'batch') | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Root 'packaging') | Out-Null
$Queue = Join-Path $Root 'batch\queue.txt'
if (-not (Test-Path $Queue)) {
  New-Item -ItemType File -Path $Queue | Out-Null
  Write-Host '  created .\batch\queue.txt - empty'
} else {
  Write-Host '  .\batch\queue.txt already exists - left unchanged'
}
Write-Host '  .\output\ ready'
Write-Host '  .\batch\ ready'
$Ico = Join-Path $Root 'images\icon.ico'
$Png = Join-Path $Root 'images\icon.png'
if (Test-Path $Ico) { Write-Host '  .\images\icon.ico ready - Windows window/taskbar' }
if (Test-Path $Png) { Write-Host '  .\images\icon.png ready - README + Linux window/dock' }
Write-Host ''

# --- Windows shortcut (Explorer icon + consoleless GUI) ---------------------
# .bat files cannot embed an icon; the .lnk carries images\icon.ico in Explorer
# and launches the GUI through pythonw.exe so no terminal window appears.

Write-Host '[4/5] MediaMerge.lnk (Explorer icon, consoleless GUI launch)'
$LnkPath = Join-Path $Root 'MediaMerge.lnk'
$PywExe = Join-Path $Root 'venv\Scripts\pythonw.exe'
$TargetExe = if (Test-Path $PywExe) { $PywExe } else { $VenvPy }
try {
  $Shell = New-Object -ComObject WScript.Shell
  $Lnk = $Shell.CreateShortcut($LnkPath)
  $Lnk.TargetPath = $TargetExe
  $Lnk.Arguments = '"' + (Join-Path $Root 'python\app_window.py') + '"'
  $Lnk.WorkingDirectory = $Root
  $Lnk.IconLocation = ((Join-Path $Root 'images\icon.ico') + ',0')
  $Lnk.Description = 'MediaMerge - validate and merge video files'
  $Lnk.Save()
  Write-Host '  wrote .\MediaMerge.lnk - double-click for the branded GUI'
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
} catch {
  Write-Host "  WARNING: could not create MediaMerge.lnk: $($_.Exception.Message)"
}
Write-Host ''

# --- Summary ---------------------------------------------------------------

Write-Host '[5/5] Deploy complete'
Write-Host ''
Write-Host 'Next steps:'
Write-Host '  MediaMerge.lnk         # double-click: branded GUI, no console window'
Write-Host '  .\app.bat              # same GUI via launcher (validates icons/deps first)'
Write-Host '  .\app.bat queue        # headless Node CLI'
Write-Host '  .\app.bat help         # usage'
Write-Host ''
Write-Host 'Linux/macOS equivalents: ./deploy.sh  then  ./app.sh'
Write-Host ''
Write-Host 'All Python packages live in .\venv\'
Write-Host 'All Node packages live in .\node_modules\'
Write-Host 'Merged media is written to .\output\'
Write-Host 'App icons live in .\images\ - icon.png + icon.ico'
