#!/usr/bin/env bash
# MediaSplitter one-shot deployment (Linux / macOS / headless servers).
# Everything installs INSIDE the project directory: Node deps -> ./node_modules/
# (including the ffmpeg/ffprobe binaries), Python deps -> ./venv/. Nothing is
# installed system-wide.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

step() { printf '\n==> %s\n' "$*"; }
die()  { echo "ERROR: $*" >&2; exit 1; }

echo "MediaSplitter deploy (Linux/macOS)"
echo "Project: $ROOT"

step "Checking prerequisites (Node.js + Python)"
command -v node >/dev/null 2>&1 || die "node not found on PATH. Install Node.js 18+ (https://nodejs.org, or your distribution's Node.js package)."
command -v npm  >/dev/null 2>&1 || die "npm not found on PATH. It ships with Node.js 18+."
PYTHON_BIN=""
if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="python"
else
  die "python3 not found on PATH. Install Python 3.9+ (Debian/Ubuntu: sudo apt install python3 python3-venv python3-tk)."
fi
echo "  Node:   $(node --version)"
echo "  npm:    $(npm --version)"
echo "  Python: $("$PYTHON_BIN" --version 2>&1)"

step "Installing Node modules into ./node_modules/ (ffmpeg-static + ffprobe-static)"
npm install --no-fund --no-audit

# ---- venv hardening ---------------------------------------------------------
step "Creating / repairing Python venv at ./venv/"
VENV="$ROOT/venv"
if [ -d "$VENV" ]; then
  RECREATE=0
  if [ -d "$VENV/Scripts" ] && [ ! -x "$VENV/bin/python" ]; then
    echo "  Wrong-platform venv detected (venv/Scripts/ from Windows, no bin/python) - recreating."
    RECREATE=1
  elif [ -f "$VENV/pyvenv.cfg" ] && grep -qiE '^home *= *[a-z]:[\\/]' "$VENV/pyvenv.cfg"; then
    echo "  Wrong-platform venv detected (pyvenv.cfg points at a Windows Python) - recreating."
    RECREATE=1
  elif [ ! -x "$VENV/bin/python" ]; then
    echo "  Incomplete venv detected (no bin/python) - recreating."
    RECREATE=1
  fi
  if [ "$RECREATE" = "1" ]; then
    rm -rf "$VENV"
  fi
fi

if [ ! -x "$VENV/bin/python" ]; then
  "$PYTHON_BIN" -m venv "$VENV"
fi

# Minimal Python builds create venvs without pip.
if ! "$VENV/bin/python" -m pip --version >/dev/null 2>&1; then
  echo "  venv has no pip - bootstrapping via ensurepip."
  "$VENV/bin/python" -m ensurepip --upgrade || true
fi
if ! "$VENV/bin/python" -m pip --version >/dev/null 2>&1; then
  echo "  ensurepip did not help - recreating the venv once."
  rm -rf "$VENV"
  "$PYTHON_BIN" -m venv "$VENV"
  if ! "$VENV/bin/python" -m pip --version >/dev/null 2>&1; then
    "$VENV/bin/python" -m ensurepip --upgrade || true
  fi
fi
"$VENV/bin/python" -m pip --version >/dev/null 2>&1 \
  || die "Could not provision pip inside ./venv - install python3-venv / python3-pip and re-run ./deploy.sh."

# Always drive pip through the venv's python - never venv/Scripts/pip.exe here.
step "Installing Python dependencies from requirements.txt into ./venv/"
"$VENV/bin/python" -m pip install --upgrade pip
"$VENV/bin/python" -m pip install -r "$ROOT/requirements.txt"

step "Ensuring project folders"
mkdir -p "$ROOT/output" "$ROOT/logs" "$ROOT/debug"

step "Marking launchers executable"
chmod +x "$ROOT/app.sh" "$ROOT/deploy.sh" 2>/dev/null || true

step "Creating branded MediaSplitter.desktop (file-manager icon for the launcher)"
# .sh files cannot carry a custom icon in file managers - the .desktop entry
# is the double-click/menu entry point. Some file managers require a one-time
# right-click -> "Allow Launching" (or copy it to ~/.local/share/applications).
if [ -f "$ROOT/packaging/mediasplitter.desktop.in" ]; then
  sed "s|@ROOT@|$ROOT|g" "$ROOT/packaging/mediasplitter.desktop.in" \
    > "$ROOT/MediaSplitter.desktop"
  cp "$ROOT/MediaSplitter.desktop" "$ROOT/packaging/mediasplitter.desktop"
  chmod +x "$ROOT/MediaSplitter.desktop" 2>/dev/null || true
  echo "  Created MediaSplitter.desktop (re-run deploy if you move the project folder)"
  # File managers and menus cache .desktop icons. Refresh best-effort so the
  # branded icon appears now instead of after the next login. Mirrors the
  # Explorer icon-cache nudge in deploy.ps1.
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
  fi
  if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "$HOME/.local/share/icons" >/dev/null 2>&1 || true
  fi
fi

step "Verifying ffmpeg / ffprobe resolution (project-local binaries)"
node "$ROOT/cli/index.js" paths --json

echo ""
echo "------------------------------------------------------"
echo " Deployment complete - MediaSplitter is ready to run! "
echo "------------------------------------------------------"
echo ""
echo " Next steps:"
echo "   ./app.sh                  launch the GUI"
echo "   ./app.sh help             CLI usage"
echo "   ./app.sh split <file> --at 00:01:30,00:03:00"
echo ""
echo " Outputs land in ./output/ - docs: README.md | logs/changelog.md | debug/troubleshooting.md"
echo " Windows hosts: use .\\deploy.ps1 and .\\app.bat instead."
echo ""
