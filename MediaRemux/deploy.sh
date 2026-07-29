#!/usr/bin/env bash
# One-shot deployment for MediaRemux:
#   - install project-local ffmpeg + ffprobe into ./node_modules via npm
#     (ffmpeg-static / ffprobe-static)
#   - create project-local ./venv and pip install -r requirements.txt into it
#   - create runtime directories (logs/, debug/)
# Does NOT install ffmpeg or pip packages to the host system.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

LOG_DIR="$SCRIPT_DIR/logs"
DEBUG_DIR="$SCRIPT_DIR/debug"

echo "==> MediaRemux deploy"
echo "    Project: $SCRIPT_DIR"

echo "==> Ensuring project directories"
RUNTIME_DIRS=("$LOG_DIR" "$DEBUG_DIR")
for dir in "${RUNTIME_DIRS[@]}"; do
  mkdir -p "$dir"
  if [[ ! -d "$dir" ]]; then
    echo "ERROR: failed to create required directory: $dir" >&2
    exit 1
  fi
  echo "    ok  ${dir#"$SCRIPT_DIR"/}"
done

# ---------------------------------------------------------------------------
# Project-local FFmpeg via npm (ffmpeg-static + ffprobe-static -> ./node_modules)
# ---------------------------------------------------------------------------
echo "==> Installing Node modules into ./node_modules/ (ffmpeg-static + ffprobe-static)"
command -v node >/dev/null 2>&1   || { echo "ERROR: node not found on PATH. Install Node.js 18+ (nodejs.org, or your package manager)." >&2; exit 1; }
command -v npm  >/dev/null 2>&1   || { echo "ERROR: npm not found on PATH (ships with Node.js 18+)." >&2; exit 1; }
echo "    Node: $(node --version)  npm: $(npm --version)"

npm install --no-fund --no-audit

# A checkout copied from Windows keeps the .exe builds, which npm considers
# "up to date". Force a rebuild so the Linux binaries are fetched.
if [[ ! -f "$SCRIPT_DIR/node_modules/ffmpeg-static/ffmpeg" ]]; then
  echo "    Linux ffmpeg binary missing (wrong-platform install) - rebuilding"
  npm rebuild ffmpeg-static ffprobe-static
fi

echo "==> Verifying FFmpeg / FFprobe resolution (project-local binaries)"
mapfile -t BIN_LINES < <(node "$SCRIPT_DIR/scripts/resolve_bins.js" | sed '/^[[:space:]]*$/d')
if [[ ${#BIN_LINES[@]} -lt 2 ]]; then
  echo "ERROR: scripts/resolve_bins.js did not return ffmpeg/ffprobe paths" >&2
  exit 1
fi
FFMPEG="${BIN_LINES[0]}"
FFPROBE="${BIN_LINES[1]}"
[[ -f "$FFMPEG"  ]] || { echo "ERROR: ffmpeg binary missing: $FFMPEG" >&2; exit 1; }
[[ -f "$FFPROBE" ]] || { echo "ERROR: ffprobe binary missing: $FFPROBE" >&2; exit 1; }
chmod +x "$FFMPEG" "$FFPROBE" 2>/dev/null || true
echo "    ffmpeg:  $FFMPEG"
echo "    ffprobe: $FFPROBE"
"$FFMPEG" -version | head -n 1

# ---------------------------------------------------------------------------
# Project-local Python venv (GUI). Pip packages from requirements.txt only.
# tkinter is stdlib — must be provided by the base interpreter used to create venv.
# ---------------------------------------------------------------------------
echo "==> Ensuring project-local Python venv (./venv)"
VENV_DIR="$SCRIPT_DIR/venv"
REQ_FILE="$SCRIPT_DIR/requirements.txt"

if [[ ! -f "$REQ_FILE" ]]; then
  echo "ERROR: missing $REQ_FILE" >&2
  exit 1
fi

find_python_with_tk() {
  local c
  for c in python3 python; do
    if command -v "$c" >/dev/null 2>&1; then
      if "$c" -c "import tkinter" >/dev/null 2>&1; then
        printf '%s' "$c"
        return 0
      fi
    fi
  done
  return 1
}

BASE_PY="$(find_python_with_tk || true)"
if [[ -z "$BASE_PY" ]]; then
  echo "ERROR: Python 3 with tkinter is required to create ./venv for the GUI." >&2
  echo "The base interpreter must support:  python3 -c 'import tkinter'" >&2
  echo "On Debian/Ubuntu that often means the OS package python3-tk is installed" >&2
  echo "(that is the only host package needed for Tk bindings; all pip deps go into ./venv)." >&2
  echo "CLI remux without GUI still works after ffmpeg deploy: bash app.sh --cli" >&2
  exit 1
fi
echo "    Base Python: $BASE_PY ($("$BASE_PY" -c 'import sys; print(sys.version.split()[0])'))"

need_venv=0
if [[ ! -x "$VENV_DIR/bin/python" ]]; then
  need_venv=1
elif ! "$VENV_DIR/bin/python" -c "import tkinter" >/dev/null 2>&1; then
  echo "    Existing ./venv cannot import tkinter; recreating"
  need_venv=1
  rm -rf "$VENV_DIR"
fi

if [[ "$need_venv" -eq 1 ]]; then
  echo "    Creating $VENV_DIR"
  "$BASE_PY" -m venv "$VENV_DIR"
fi

echo "    Installing requirements.txt into ./venv (not system-wide)"
"$VENV_DIR/bin/python" -m pip install --upgrade pip
"$VENV_DIR/bin/python" -m pip install -r "$REQ_FILE"
# `import tkinter` alone is NOT enough: some venvs import it fine but die at
# Tk(). Build a real window (the check skips cleanly on headless hosts).
if ! "$VENV_DIR/bin/python" "$SCRIPT_DIR/scripts/verify_tk.py"; then
  echo "ERROR: ./venv cannot create a Tk window - the GUI would fail to start." >&2
  echo "       Recreate the venv from a Tk-enabled Python, then re-run ./deploy.sh." >&2
  exit 1
fi
echo "    ok  venv python + tkinter"
"$VENV_DIR/bin/python" -c "import sys; print('    ', sys.executable)"

# ---------------------------------------------------------------------------
# Headless CLI verification
# ---------------------------------------------------------------------------
echo "==> Verifying the headless CLI"
CLI_PY="$SCRIPT_DIR/cli/index.py"
if [[ ! -f "$CLI_PY" ]]; then
  echo "ERROR: cli/index.py is missing - app.sh routes CLI arguments to it." >&2
  exit 1
fi
if ! "$VENV_DIR/bin/python" "$CLI_PY" help >/dev/null; then
  echo "ERROR: cli/index.py help failed - venv or engine import is broken." >&2
  exit 1
fi
echo "    ok  cli/index.py help"

# ---------------------------------------------------------------------------
# Branded file-manager entry point
# ---------------------------------------------------------------------------
# .sh files cannot carry a custom icon in file managers - the .desktop entry is
# the double-click/menu entry point. Rendered from packaging/*.desktop.in with
# absolute paths, so re-run deploy.sh after moving the project folder.
echo "==> Creating branded MediaRemux.desktop (file-manager icon for the launcher)"
mkdir -p "$SCRIPT_DIR/packaging"
DESKTOP_IN="$SCRIPT_DIR/packaging/mediaremux.desktop.in"
DESKTOP_OUT="$SCRIPT_DIR/MediaRemux.desktop"
if [[ ! -f "$SCRIPT_DIR/images/icon.png" ]]; then
  echo "ERROR: images/icon.png is missing - required for the desktop entry." >&2
  exit 1
fi
if [[ ! -f "$DESKTOP_IN" ]]; then
  echo "ERROR: missing $DESKTOP_IN - cannot render the desktop entry." >&2
  exit 1
fi
sed "s|@ROOT@|$SCRIPT_DIR|g" "$DESKTOP_IN" > "$DESKTOP_OUT"
cp "$DESKTOP_OUT" "$SCRIPT_DIR/packaging/mediaremux.desktop"
chmod +x "$DESKTOP_OUT" 2>/dev/null || true
echo "    Created MediaRemux.desktop (re-run deploy if you move the project folder)"
  # File managers and menus cache .desktop icons. Refresh best-effort so the
  # branded icon appears now instead of after the next login. Mirrors the
  # Explorer icon-cache nudge in deploy.ps1.
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
  fi
  if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "$HOME/.local/share/icons" >/dev/null 2>&1 || true
  fi

chmod +x "$SCRIPT_DIR/app.sh" "$SCRIPT_DIR/deploy.sh" 2>/dev/null || true

echo
echo "Deploy complete."
echo "FFmpeg/FFprobe:        ./node_modules (ffmpeg-static + ffprobe-static)"
echo "Python env:            ./venv (from requirements.txt)"
echo "App icon assets:       images/icon.png (window/taskbar via GUI)"
echo
echo "Next steps:"
echo "  MediaRemux.desktop         # double-click: branded GUI, no terminal"
echo "  ./app.sh                   # same GUI via the launcher"
echo "  ./app.sh help              # headless CLI usage"
echo "  ./app.sh plan <file>       # what container would it pick, and is it lossless?"
echo "  ./app.sh remux <dir>       # lossless batch remux"
echo
echo "Windows equivalents: .\\deploy.ps1  then  .\\app.bat"
