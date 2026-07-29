# One-shot deployment for MediaRemux (Windows):
#   - install project-local ffmpeg + ffprobe into .\node_modules via npm
#     (ffmpeg-static / ffprobe-static)
#   - create project-local .\venv and pip install -r requirements.txt into it
#   - create runtime directories (logs/, debug/)
# Does NOT install ffmpeg or pip packages to the host system.
#
# Linux/macOS hosts: use ./deploy.sh instead.

$ErrorActionPreference = 'Stop'

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $ScriptDir

$LogDir = Join-Path $ScriptDir 'logs'
$DebugDir = Join-Path $ScriptDir 'debug'

function Write-Err([string]$Message) {
    [Console]::Error.WriteLine($Message)
}

function Test-BinResponds([string]$Path) {
    try {
        $null = & $Path -version 2>&1
        return ($LASTEXITCODE -eq 0)
    }
    catch {
        return $false
    }
}

Write-Host '==> MediaRemux deploy (Windows)'
Write-Host ("    Project: {0}" -f $ScriptDir)

Write-Host '==> Ensuring project directories'
$RuntimeDirs = @($LogDir, $DebugDir)
foreach ($dir in $RuntimeDirs) {
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    if (-not (Test-Path -LiteralPath $dir -PathType Container)) {
        Write-Err ("ERROR: failed to create required directory: {0}" -f $dir)
        exit 1
    }
    $rel = $dir.Substring($ScriptDir.Length).TrimStart([char[]]@([char]92, [char]47))
    Write-Host ("    ok  {0}" -f $rel)
}

# ---------------------------------------------------------------------------
# Project-local FFmpeg via npm (ffmpeg-static + ffprobe-static -> .\node_modules)
# ---------------------------------------------------------------------------
Write-Host '==> Installing Node modules into .\node_modules\ (ffmpeg-static + ffprobe-static)'
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    Write-Err 'ERROR: node not found on PATH. Install Node.js 18+ from https://nodejs.org'
    exit 1
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Write-Err 'ERROR: npm not found on PATH (ships with Node.js 18+).'
    exit 1
}
Write-Host ("    Node: {0}  npm: {1}" -f (& node --version), (& npm --version))

npm install --no-fund --no-audit
if ($LASTEXITCODE -ne 0) { Write-Err 'ERROR: npm install failed.'; exit 1 }

# A checkout copied from Linux keeps the extensionless binaries, which npm
# considers "up to date". Force a rebuild so the .exe builds are fetched.
if (-not (Test-Path -LiteralPath (Join-Path $ScriptDir 'node_modules\ffmpeg-static\ffmpeg.exe'))) {
    Write-Host '    ffmpeg.exe missing (wrong-platform install) - rebuilding'
    npm rebuild ffmpeg-static ffprobe-static
    if ($LASTEXITCODE -ne 0) { Write-Err 'ERROR: npm rebuild failed.'; exit 1 }
}

Write-Host '==> Verifying FFmpeg / FFprobe resolution (project-local binaries)'
$binOut = & node (Join-Path $ScriptDir 'scripts\resolve_bins.js')
if ($LASTEXITCODE -ne 0) { Write-Err 'ERROR: scripts\resolve_bins.js failed - node_modules incomplete?'; exit 1 }
$binLines = @($binOut -split "`r?`n" | Where-Object { $_.Trim() -ne '' })
if ($binLines.Count -lt 2) { Write-Err 'ERROR: resolve_bins.js did not return ffmpeg/ffprobe paths'; exit 1 }
$Ffmpeg = $binLines[0].Trim()
$Ffprobe = $binLines[1].Trim()
if (-not (Test-Path -LiteralPath $Ffmpeg))  { Write-Err "ERROR: ffmpeg binary missing: $Ffmpeg"; exit 1 }
if (-not (Test-Path -LiteralPath $Ffprobe)) { Write-Err "ERROR: ffprobe binary missing: $Ffprobe"; exit 1 }
Write-Host "    ffmpeg:  $Ffmpeg"
Write-Host "    ffprobe: $Ffprobe"
& $Ffmpeg -version | Select-Object -First 1

# ---------------------------------------------------------------------------
# Project-local Python venv (GUI). Pip packages from requirements.txt only.
# tkinter is stdlib — must be provided by the base interpreter used to create venv.
# ---------------------------------------------------------------------------
Write-Host '==> Ensuring project-local Python venv (./venv)'
$VenvDir = Join-Path $ScriptDir 'venv'
$ReqFile = Join-Path $ScriptDir 'requirements.txt'
if (-not (Test-Path -LiteralPath $ReqFile)) {
    Write-Err ("ERROR: missing {0}" -f $ReqFile)
    exit 1
}

function Get-PythonWithTk {
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        & py -3 -c "import tkinter" 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) {
            return , @('py', '-3')
        }
    }
    foreach ($name in @('python', 'python3')) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        & $name -c "import tkinter" 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) {
            return , @($name)
        }
    }
    return $null
}

$basePy = Get-PythonWithTk
if (-not $basePy) {
    Write-Err 'ERROR: Python 3 with tkinter is required to create ./venv for the GUI.'
    Write-Err "The base interpreter must support:  python -c `"import tkinter`""
    Write-Err 'Install an official Python 3 build that includes Tcl/Tk, then re-run deploy.ps1.'
    Write-Err 'CLI remux without GUI still works after ffmpeg deploy: app.bat --cli'
    exit 1
}

$baseLabel = ($basePy -join ' ')
Write-Host ("    Base Python: {0}" -f $baseLabel)

$venvPython = Join-Path $VenvDir 'Scripts\python.exe'
$venvPythonw = Join-Path $VenvDir 'Scripts\pythonw.exe'
$needVenv = $false
if (-not (Test-Path -LiteralPath $venvPython)) {
    $needVenv = $true
}
else {
    & $venvPython -c "import tkinter" 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host '    Existing ./venv cannot import tkinter; recreating'
        $needVenv = $true
        Remove-Item -LiteralPath $VenvDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}

if ($needVenv) {
    Write-Host ("    Creating {0}" -f $VenvDir)
    $venvArgs = @($basePy) + @('-m', 'venv', $VenvDir)
    & $venvArgs[0] $venvArgs[1..($venvArgs.Length - 1)]
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $venvPython)) {
        Write-Err 'ERROR: failed to create ./venv'
        exit 1
    }
}

Write-Host '    Installing requirements.txt into ./venv (not system-wide)'
& $venvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { exit 1 }
& $venvPython -m pip install -r $ReqFile
if ($LASTEXITCODE -ne 0) { exit 1 }

# `import tkinter` alone is NOT enough: Python 3.13 venvs on Windows import it
# fine but die at Tk() with "Can't find a usable init.tcl". Build a real window.
& $venvPython (Join-Path $ScriptDir 'scripts\verify_tk.py')
if ($LASTEXITCODE -ne 0) {
    Write-Err 'ERROR: ./venv cannot create a Tk window - the GUI would fail to start.'
    Write-Err '       Recreate the venv from a Tk-enabled Python, then re-run .\deploy.ps1.'
    exit 1
}
if (-not (Test-Path -LiteralPath $venvPythonw)) {
    Write-Err 'ERROR: ./venv/Scripts/pythonw.exe missing (needed for headless GUI).'
    exit 1
}
Write-Host '    ok  venv python + pythonw + tkinter'
Write-Host ("    {0}" -f $venvPython)

# ---------------------------------------------------------------------------
# Headless CLI verification
# ---------------------------------------------------------------------------
Write-Host '==> Verifying the headless CLI'
$CliPy = Join-Path $ScriptDir 'cli\index.py'
if (-not (Test-Path -LiteralPath $CliPy)) {
    Write-Err 'ERROR: cli\index.py is missing - app.bat routes CLI arguments to it.'
    exit 1
}
& $venvPython $CliPy help | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Err 'ERROR: cli\index.py help failed - venv or engine import is broken.'
    exit 1
}
Write-Host '    ok  cli\index.py help'

# ---------------------------------------------------------------------------
# Branded Explorer shortcut
# ---------------------------------------------------------------------------
# .bat files cannot carry a custom icon in Explorer - Windows draws every .bat
# from the global batfile association (imageres.dll,-68). The branded .lnk is
# the double-click entry point; it targets pythonw.exe so no console appears.
# Shortcuts store absolute paths, so re-run deploy.ps1 after moving the folder.
Write-Host '==> Creating branded MediaRemux.lnk shortcut (Explorer icon for the launcher)'
$LnkPath = Join-Path $ScriptDir 'MediaRemux.lnk'
$IcoPath = Join-Path $ScriptDir 'images\icon.ico'
if (-not (Test-Path -LiteralPath $IcoPath)) {
    Write-Host '    WARNING: images\icon.ico missing - skipping MediaRemux.lnk'
}
else {
    try {
        $WScriptShell = New-Object -ComObject WScript.Shell
        $Shortcut = $WScriptShell.CreateShortcut($LnkPath)
        $Shortcut.TargetPath = $venvPythonw
        $Shortcut.Arguments = '"' + (Join-Path $ScriptDir 'gui\app.py') + '"'
        $Shortcut.WorkingDirectory = $ScriptDir
        $Shortcut.IconLocation = "$IcoPath,0"
        $Shortcut.Description = 'MediaRemux - lossless container conversion (remux to MP4/MKV)'
        $Shortcut.Save()
        Write-Host '    Created MediaRemux.lnk (re-run deploy if you move the project folder)'
        # Explorer caches shortcut icons aggressively and keyed by path. If this
        # .lnk was ever rendered while images\icon.ico was missing, the blank
        # result sticks until the cache is refreshed - so nudge it every deploy.
        try {
            & ie4uinit.exe -show
            Write-Host '    Refreshed the Explorer icon cache'
        }
        catch {
            Write-Host '    NOTE: if the shortcut shows a blank icon, run:  ie4uinit.exe -show'
        }
    }
    catch {
        Write-Host ("    WARNING: could not create MediaRemux.lnk: {0}" -f $_.Exception.Message)
    }
}
Write-Host ''
Write-Host 'Deploy complete.'
Write-Host 'FFmpeg/FFprobe:    .\node_modules (ffmpeg-static + ffprobe-static)'
Write-Host 'Python env:        .\venv (from requirements.txt)'
Write-Host ''
Write-Host 'Next steps:'
Write-Host '  MediaRemux.lnk            # double-click: branded GUI, no console window'
Write-Host '  .\app.bat                 # same GUI via the launcher'
Write-Host '  .\app.bat help            # headless CLI usage'
Write-Host '  .\app.bat plan <file>     # what container would it pick, and is it lossless?'
Write-Host '  .\app.bat remux <dir>     # lossless batch remux'
Write-Host ''
Write-Host 'Linux equivalents: ./deploy.sh  then  ./app.sh'
