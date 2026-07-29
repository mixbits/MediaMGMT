# MediaMGMT - one-shot suite deployment (Windows).
#
# Deploys all five applications by running each one's own deploy.ps1. Nothing is
# installed system-wide: every application provisions its own .\venv\ and, for the
# four that need FFmpeg, its own .\node_modules\.
#
# Linux/macOS hosts: use ./deploy.sh instead.
#
# Usage:
#   .\deploy.ps1                          deploy all five
#   .\deploy.ps1 MediaRemux MediaRename   deploy only the named applications

param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Apps
)

# NOTE: deliberately NOT $ErrorActionPreference = 'Stop'. One failing application
# must not abort the rest - failures are collected and reported at the end.

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$AllApps = @('MediaMerge', 'MediaRemux', 'MediaRename', 'MediaShrink', 'MediaSplitter')
$NodeApps = @('MediaMerge', 'MediaRemux', 'MediaShrink', 'MediaSplitter')

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}
function Write-Warn([string]$Message) {
    Write-Host "    WARNING: $Message" -ForegroundColor Yellow
}
function Die([string]$Message) {
    Write-Host "ERROR: $Message" -ForegroundColor Red
    exit 1
}

Write-Host "MediaMGMT - suite deploy (Windows)" -ForegroundColor Green
Write-Host "Suite root: $Root"

# ---------------------------------------------------------------------------
# Refuse to run on the wrong platform
# ---------------------------------------------------------------------------
if ($env:OS -ne 'Windows_NT') {
    Die "this is the Windows deployer. On Linux/macOS run:  ./deploy.sh"
}

# ---------------------------------------------------------------------------
# Which applications are we deploying?
# ---------------------------------------------------------------------------
$Selected = @()
if ($Apps -and $Apps.Count -gt 0) {
    foreach ($want in $Apps) {
        $match = $AllApps | Where-Object { $_ -ieq $want }
        if (-not $match) {
            Die "unknown application: $want`n  Valid names: $($AllApps -join ', ')"
        }
        $Selected += $match
    }
}
else {
    $Selected = $AllApps
}

$Missing = @($Selected | Where-Object { -not (Test-Path (Join-Path $Root "$_\deploy.ps1")) })
if ($Missing.Count -gt 0) {
    Die "these applications have no deploy.ps1: $($Missing -join ', ')`n  Is this the MediaMGMT suite root?"
}

# ---------------------------------------------------------------------------
# Prerequisites - fail fast with actionable guidance
# ---------------------------------------------------------------------------
Write-Step "Checking prerequisites"

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Die "python not found on PATH.`n  Install Python 3.10+ from https://www.python.org/downloads/`n  Tick 'Add python.exe to PATH' AND 'tcl/tk and IDLE' during setup."
}
Write-Host "    Python: $(& python --version 2>&1)"

# Tkinter is stdlib but the Windows installer makes tcl/tk optional. Every GUI in
# the suite needs it, and a venv inherits the base interpreter's Tk support.
& python -c "import tkinter" 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    Die "this Python cannot import tkinter - every GUI in this suite needs it.`n  Reinstall Python from python.org with the 'tcl/tk and IDLE' option ticked,`n  then re-run .\deploy.ps1"
}

$NeedNode = @($Selected | Where-Object { $NodeApps -contains $_ }).Count -gt 0
if ($NeedNode) {
    if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
        Die "node not found on PATH, and MediaMerge/MediaRemux/MediaShrink/MediaSplitter need it for FFmpeg.`n  Install Node.js 18+ LTS from https://nodejs.org/"
    }
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        Die "npm not found on PATH (ships with Node.js)."
    }
    Write-Host "    Node:   $(& node --version 2>&1)"
    Write-Host "    npm:    $(& npm --version 2>&1)"
}
else {
    Write-Host "    Node:   not required for the selected applications"
}

# ---------------------------------------------------------------------------
# Unblock the tree (Mark-of-the-Web)
# ---------------------------------------------------------------------------
# Files copied from a NAS, network share or download carry a Zone.Identifier
# stream that makes Windows show an "Unknown Publisher" prompt on .bat/.ps1.
# This is the Windows analogue of the chmod +x pass in deploy.sh.
Write-Step "Unblocking project files (removes the Unknown Publisher prompt)"
try {
    Get-ChildItem -Path $Root -File -ErrorAction SilentlyContinue |
        Unblock-File -ErrorAction SilentlyContinue
    foreach ($app in $Selected) {
        Get-ChildItem -Path (Join-Path $Root $app) -Recurse -File -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -notmatch '\\venv\\|\\node_modules\\|\\bin\\|\\vendor\\' } |
            Unblock-File -ErrorAction SilentlyContinue
    }
    Write-Host "    ok"
}
catch {
    Write-Warn "could not unblock some files (continuing)"
}

# ---------------------------------------------------------------------------
# Deploy each application
# ---------------------------------------------------------------------------
# One failing application must not block the rest - collect results and report
# everything at the end, then exit non-zero if anything failed.
$Results = @()

foreach ($app in $Selected) {
    Write-Step "Deploying $app"
    $script = Join-Path $Root "$app\deploy.ps1"

    # Child scope + a fresh PowerShell so an app's $ErrorActionPreference = 'Stop'
    # or a thrown exception cannot terminate this orchestrator.
    & powershell -NoProfile -ExecutionPolicy Bypass -File $script
    $code = $LASTEXITCODE
    if ($null -eq $code) { $code = 0 }

    $Results += [PSCustomObject]@{ App = $app; Exit = $code }
    if ($code -ne 0) {
        Write-Warn "$app deploy exited $code - continuing with the remaining applications"
    }
}

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
Write-Host ""
Write-Host "------------------------------------------------------" -ForegroundColor Green
Write-Host " MediaMGMT suite deploy summary" -ForegroundColor Green
Write-Host "------------------------------------------------------" -ForegroundColor Green

foreach ($r in $Results) {
    if ($r.Exit -eq 0) {
        Write-Host ("  OK    {0}" -f $r.App) -ForegroundColor Green
    }
    else {
        Write-Host ("  FAIL  {0,-14} (exit {1})" -f $r.App, $r.Exit) -ForegroundColor Red
    }
}

$Failed = @($Results | Where-Object { $_.Exit -ne 0 })
if ($Failed.Count -gt 0) {
    Write-Host ""
    Write-Host ("{0} of {1} application(s) failed to deploy." -f $Failed.Count, $Results.Count) -ForegroundColor Red
    Write-Host "Re-run a single one to see its full output, e.g.:"
    Write-Host ("  .\deploy.ps1 {0}" -f $Failed[0].App)
    Write-Host "Then check: debug\troubleshooting.md"
    Write-Host ""
    exit 1
}

Write-Host ""
Write-Host ("All {0} application(s) deployed successfully." -f $Results.Count) -ForegroundColor Green
Write-Host ""
Write-Host "Launch a GUI by double-clicking the branded shortcut in its folder:"
foreach ($app in $Selected) {
    Write-Host ("  {0}\{0}.lnk" -f $app)
}
Write-Host ""
Write-Host "Or headlessly from a shell:"
Write-Host "  .\MediaSplitter\app.bat help"
Write-Host "  .\MediaRemux\app.bat plan <file> --json"
Write-Host "  .\MediaRename\app.bat scan <library>"
Write-Host ""
Write-Host "Docs: README.md | AGENTS.md | logs\changelog.md | debug\troubleshooting.md"
Write-Host "Linux hosts: use ./deploy.sh instead."
Write-Host ""
