#!/usr/bin/env bash
# MediaShrink one-shot Linux deployment
# Creates ./venv, installs Python + Node dependencies, ensures media/output, confirms readiness.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

step() {
  echo ""
  echo "==> $*"
}

need_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Required command not found on PATH: $1" >&2
    exit 1
  fi
}

echo "MediaShrink deploy (Linux)"
echo "Project: $ROOT"

step "Checking prerequisites (Python 3 + Node.js)"
need_cmd python3
need_cmd node
need_cmd npm

# Prefer python3; ensure venv + tkinter are available
if ! python3 -c "import venv" >/dev/null 2>&1; then
  echo "Python venv module missing. Install python3-venv (Debian/Ubuntu) or equivalent." >&2
  exit 1
fi
if ! python3 -c "import tkinter" >/dev/null 2>&1; then
  echo "Tkinter missing. Install python3-tk (Debian/Ubuntu) or equivalent, then re-run." >&2
  exit 1
fi

echo "  Python: $(python3 --version 2>&1)"
echo "  Node:   $(node --version 2>&1)"
echo "  npm:    $(npm --version 2>&1)"

VENV="$ROOT/venv"
VENV_PY="$VENV/bin/python"

# ---- venv hardening ---------------------------------------------------------
step "Creating / repairing virtual environment at ./venv/"
# A checkout copied from Windows leaves a venv/Scripts/ tree that cannot run
# here. Rebuild it instead of failing later
# inside pip. Always drive pip via the venv's python - never venv/Scripts/pip.exe.
if [[ -d "$VENV" ]]; then
  RECREATE=0
  if [[ -d "$VENV/Scripts" && ! -x "$VENV_PY" ]]; then
    echo "  Wrong-platform venv detected (venv/Scripts/ from Windows, no bin/python) - recreating."
    RECREATE=1
  elif [[ -f "$VENV/pyvenv.cfg" ]] && grep -qiE '^home *= *[a-z]:[\\/]' "$VENV/pyvenv.cfg"; then
    echo "  Wrong-platform venv detected (pyvenv.cfg points at a Windows Python) - recreating."
    RECREATE=1
  elif [[ ! -x "$VENV_PY" ]]; then
    echo "  Incomplete venv detected (no bin/python) - recreating."
    RECREATE=1
  fi
  if [[ "$RECREATE" = "1" ]]; then
    rm -rf "$VENV"
  fi
fi

if [[ ! -x "$VENV_PY" ]]; then
  python3 -m venv "$VENV"
fi
if [[ ! -x "$VENV_PY" ]]; then
  echo "venv was created but $VENV_PY is missing." >&2
  exit 1
fi

# Minimal Python builds create venvs without pip - bootstrap it.
if ! "$VENV_PY" -m pip --version >/dev/null 2>&1; then
  echo "  venv has no pip - bootstrapping via ensurepip."
  "$VENV_PY" -m ensurepip --upgrade || true
fi
if ! "$VENV_PY" -m pip --version >/dev/null 2>&1; then
  echo "Could not provision pip inside ./venv - install python3-venv / python3-pip and re-run ./deploy.sh" >&2
  exit 1
fi
echo "  Using $VENV_PY"

step "Installing Python dependencies from requirements.txt"
"$VENV_PY" -m pip install --upgrade pip
"$VENV_PY" -m pip install -r "$ROOT/requirements.txt"

step "Installing Node.js modules into ./node_modules/ (FFmpeg binaries)"
if [[ ! -f "$ROOT/package.json" ]]; then
  echo "package.json is missing." >&2
  exit 1
fi
npm install --prefix "$ROOT"

step "Verifying FFmpeg / FFprobe resolution"
RESOLVE="$ROOT/scripts/resolve_bins.js"
mapfile -t BIN_LINES < <(node "$RESOLVE" | sed '/^[[:space:]]*$/d')
if [[ ${#BIN_LINES[@]} -lt 2 ]]; then
  echo "Could not resolve ffmpeg/ffprobe paths via scripts/resolve_bins.js" >&2
  exit 1
fi
FFMPEG="${BIN_LINES[0]}"
FFPROBE="${BIN_LINES[1]}"
if [[ ! -x "$FFMPEG" && ! -f "$FFMPEG" ]]; then
  echo "ffmpeg binary missing: $FFMPEG" >&2
  exit 1
fi
if [[ ! -x "$FFPROBE" && ! -f "$FFPROBE" ]]; then
  echo "ffprobe binary missing: $FFPROBE" >&2
  exit 1
fi
# Ensure execute bit on static binaries when needed
chmod +x "$FFMPEG" "$FFPROBE" 2>/dev/null || true
echo "  ffmpeg:  $FFMPEG"
echo "  ffprobe: $FFPROBE"

if [[ ! -f "$ROOT/scripts/compressor.py" ]]; then
  echo "Missing scripts/compressor.py - encode core must live under scripts/" >&2
  exit 1
fi
if [[ ! -f "$ROOT/cli/index.py" ]]; then
  echo "Missing cli/index.py - the headless CLI entry point app.sh routes to" >&2
  exit 1
fi

step "Verifying the headless CLI"
if ! "$VENV_PY" "$ROOT/cli/index.py" help >/dev/null; then
  echo "cli/index.py help failed - venv or compressor import is broken" >&2
  exit 1
fi
echo "  cli/index.py help OK"

step "Ensuring project folders (media, output, logs, debug, images, packaging)"
for d in media output logs debug scripts cli images packaging; do
  if [[ ! -d "$ROOT/$d" ]]; then
    mkdir -p "$ROOT/$d"
    echo "  Created $ROOT/$d"
  else
    echo "  OK $ROOT/$d"
  fi
done
touch "$ROOT/media/.gitkeep" "$ROOT/output/.gitkeep"
if [[ ! -f "$ROOT/images/icon.ico" || ! -f "$ROOT/images/icon.png" ]]; then
  echo "  WARNING: Expected images/icon.ico and images/icon.png"
fi

step "Marking launchers executable"
chmod +x "$ROOT/app.sh" "$ROOT/deploy.sh" 2>/dev/null || true

step "Creating branded MediaShrink.desktop (file-manager icon for the launcher)"
# .sh files cannot carry a custom icon in file managers - the .desktop entry is
# the double-click/menu entry point. Rendered from packaging/*.desktop.in with
# absolute paths, so re-run deploy.sh after moving the project folder. Some file
# managers require a one-time right-click -> "Allow Launching" (or copy it to
# ~/.local/share/applications/).
DESKTOP_FILE="$ROOT/MediaShrink.desktop"
DESKTOP_IN="$ROOT/packaging/mediashrink.desktop.in"
if [[ ! -f "$ROOT/images/icon.png" ]]; then
  echo "Missing images/icon.png for the desktop entry." >&2
  exit 1
fi
if [[ ! -f "$DESKTOP_IN" ]]; then
  echo "Missing $DESKTOP_IN - cannot render the desktop entry." >&2
  exit 1
fi
mkdir -p "$ROOT/packaging"
sed "s|@ROOT@|$ROOT|g" "$DESKTOP_IN" > "$DESKTOP_FILE"
cp "$DESKTOP_FILE" "$ROOT/packaging/mediashrink.desktop"
chmod +x "$DESKTOP_FILE" 2>/dev/null || true
echo "  Created MediaShrink.desktop (re-run deploy if you move the project folder)"
echo "  optional: cp MediaShrink.desktop ~/.local/share/applications/"
  # File managers and menus cache .desktop icons. Refresh best-effort so the
  # branded icon appears now instead of after the next login. Mirrors the
  # Explorer icon-cache nudge in deploy.ps1.
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
  fi
  if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "$HOME/.local/share/icons" >/dev/null 2>&1 || true
  fi

echo ""
echo "-----------------------------------------------------"
echo " Deployment complete - MediaShrink is ready to run!"
echo "-----------------------------------------------------"
echo ""
echo " Next steps:"
echo "   1. Open  MediaShrink.desktop  - branded file-manager icon, no terminal"
echo "      (or ./app.sh - same GUI; detaches from the TTY so the shell can close)"
echo "   2. Place source movies in ./media/  (folder created by deploy)"
echo "   3. Adjust the compression slider, review the GB estimate, then Start"
echo "   4. Finished files land in ./output/  (folder created by deploy)"
echo ""
echo " Docs: README.md  |  logs/changelog.md  |  debug/troubleshooting.md"
echo " Windows: use .\\deploy.ps1 and app.bat on Windows hosts"
echo ""
