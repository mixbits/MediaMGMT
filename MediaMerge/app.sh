#!/usr/bin/env bash
# app.sh — launch MediaMerge on Linux/macOS
#   no args / --gui  → branded Tk window (images/icon.png on window/dock)
#   other args       → headless Node CLI
# Windows: use app.bat (after deploy.ps1).
#
# Icon contract (this launcher owns the paths):
#   MEDIAMERGE_ICON_PNG = images/icon.png  (Linux window/dock + branding)
#   MEDIAMERGE_ICON_ICO = images/icon.ico  (kept for parity / wine / docs)
# Also refreshes packaging/mediamerge.desktop Icon= on GUI launch.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if [[ ! -d "$ROOT/node_modules" ]]; then
  echo "ERROR: ./node_modules missing. Run ./deploy.sh first (Windows: .\\deploy.ps1)." >&2
  exit 1
fi

if [[ ! -f "$ROOT/node_modules/ffmpeg-static/package.json" ]] && \
   [[ ! -d "$ROOT/node_modules/ffmpeg-static" ]]; then
  echo "ERROR: ffmpeg-static not installed. Run ./deploy.sh first (Windows: .\\deploy.ps1)." >&2
  exit 1
fi

ICON_PNG="$ROOT/images/icon.png"
ICON_ICO="$ROOT/images/icon.ico"

if [[ ! -f "$ICON_PNG" ]]; then
  echo "ERROR: ./images/icon.png missing. Place the Linux/PNG app icon there." >&2
  exit 1
fi
if [[ ! -f "$ICON_ICO" ]]; then
  echo "ERROR: ./images/icon.ico missing. Place the Windows .ico companion there." >&2
  exit 1
fi

mkdir -p "$ROOT/output"
mkdir -p "$ROOT/batch"
mkdir -p "$ROOT/packaging"
if [[ ! -f "$ROOT/batch/queue.txt" ]]; then
  : > "$ROOT/batch/queue.txt"
fi

# Export icon paths for python/icons.py and child processes
export MEDIAMERGE_ROOT="$ROOT"
export MEDIAMERGE_ICON_PNG="$ICON_PNG"
export MEDIAMERGE_ICON_ICO="$ICON_ICO"
export MEDIAMERGE_PLATFORM="linux"

# Keep .desktop Icon= in sync so docks/launchers resolve the PNG
write_desktop_entry() {
  local desktop_out="$ROOT/packaging/mediamerge.desktop"
  cat > "$desktop_out" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=MediaMerge
Comment=Validate and merge video files
Exec=$ROOT/app.sh --gui
Icon=$ICON_PNG
Terminal=false
Categories=AudioVideo;Video;Utility;
StartupNotify=true
StartupWMClass=Mediamerge
EOF
}

pick_venv_python() {
  if [[ -x "$ROOT/venv/bin/python" ]]; then
    echo "$ROOT/venv/bin/python"
  elif [[ -x "$ROOT/venv/Scripts/python.exe" ]]; then
    echo "$ROOT/venv/Scripts/python.exe"
  else
    echo ""
  fi
}

# Force headless Node CLI
if [[ "${1:-}" == "--cli" || "${1:-}" == "--no-gui" ]]; then
  shift
  exec node "$ROOT/cli/index.js" "$@"
fi

# Interactive / explicit GUI
if [[ $# -eq 0 || "${1:-}" == "--gui" ]]; then
  VENV_PY="$(pick_venv_python)"
  if [[ -z "$VENV_PY" ]]; then
    echo "ERROR: ./venv missing. Run ./deploy.sh first." >&2
    exit 1
  fi
  if [[ "${1:-}" == "--gui" ]]; then
    shift
  fi
  write_desktop_entry
  # GUI applies icon.png via python/icons.py using MEDIAMERGE_ICON_* from this shell
  exec "$VENV_PY" "$ROOT/python/app_window.py" "$@"
fi

# Scripted commands stay headless
exec node "$ROOT/cli/index.js" "$@"
