#!/usr/bin/env bash
# deploy.sh — one-shot local dependency + directory bootstrap for MediaMerge (Linux/macOS)
# Installs Python deps into ./venv and Node deps into ./node_modules.
# Does not install packages into system Python/npm global locations.
# Windows: use .\deploy.ps1 instead.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

echo "=== MediaMerge deploy ==="
echo "Project root: $ROOT"
echo

# --- helpers ---------------------------------------------------------------

die() {
  echo "ERROR: $*" >&2
  exit 1
}

have() {
  command -v "$1" >/dev/null 2>&1
}

pick_python() {
  if have python3; then
    echo "python3"
  elif have python; then
    echo "python"
  else
    die "Python not found on PATH. Install Python 3, then re-run ./deploy.sh"
  fi
}

# Path to the venv's python, or empty when absent.
venv_python() {
  if [[ -x "$ROOT/venv/bin/python" ]]; then
    echo "$ROOT/venv/bin/python"
  elif [[ -x "$ROOT/venv/bin/python3" ]]; then
    echo "$ROOT/venv/bin/python3"
  fi
}

# True when ./venv has a working pip reachable via its own python.
# Probed functionally, not by file existence: bin/pip carries an absolute
# shebang that breaks as soon as the project folder is moved or renamed.
venv_usable() {
  local vpy
  vpy="$(venv_python)"
  [[ -n "$vpy" ]] && "$vpy" -m pip --version >/dev/null 2>&1
}

# True when ./venv looks like a Windows venv (Scripts/*.exe) on a Unix host.
venv_is_wrong_platform() {
  if [[ ! -d "$ROOT/venv" ]]; then
    return 1
  fi
  # On Linux/macOS we need venv/bin/python. A Windows-created venv only has Scripts/.
  if [[ -d "$ROOT/venv/Scripts" && ! -x "$ROOT/venv/bin/python" && ! -x "$ROOT/venv/bin/python3" ]]; then
    return 0
  fi
  # pyvenv.cfg pointing at a Windows drive-letter Python home
  if [[ -f "$ROOT/venv/pyvenv.cfg" ]] && grep -qE '^home = [A-Za-z]:' "$ROOT/venv/pyvenv.cfg" 2>/dev/null; then
    return 0
  fi
  return 1
}

pick_venv_python() {
  # Linux/macOS: only use the Unix venv python (never Windows Scripts/*.exe here).
  local vpy
  vpy="$(venv_python)"
  if [[ -z "$vpy" ]]; then
    die "venv python not found after creation (expected ./venv/bin/python). Remove ./venv and re-run ./deploy.sh"
  fi
  echo "$vpy"
}

# --- Node / npm ------------------------------------------------------------

echo "[1/4] Node.js dependencies → ./node_modules/"
have node || die "Node.js not found on PATH. Install Node.js, then re-run ./deploy.sh"
have npm || die "npm not found on PATH. Install Node.js (includes npm), then re-run ./deploy.sh"
echo "  node $(node -v) | npm $(npm -v)"
npm install --no-fund --no-audit
echo "  OK"
echo

# --- Python venv -----------------------------------------------------------

echo "[2/4] Python virtualenv → ./venv/"
PY="$(pick_python)"
echo "  using: $PY ($("$PY" --version 2>&1))"

# Drop unusable venvs: Windows leftovers, empty/partial creates, missing pip.
if [[ -d "$ROOT/venv" ]]; then
  if venv_is_wrong_platform; then
    echo "  existing ./venv is a Windows venv — removing so a Linux venv can be created"
    rm -rf "$ROOT/venv"
  elif ! venv_usable; then
    echo "  existing ./venv has no usable pip (moved project or partial create) — removing and recreating"
    rm -rf "$ROOT/venv"
  fi
fi

if [[ ! -d "$ROOT/venv" ]]; then
  "$PY" -m venv "$ROOT/venv" || die "Failed to create ./venv (is the venv module available?)"
  echo "  created ./venv"
else
  echo "  ./venv already exists — reusing"
fi

# Some minimal Python builds create a venv without pip — bootstrap it.
if ! venv_usable; then
  echo "  pip missing inside venv — trying ensurepip"
  VENV_PY="$(venv_python)"
  if [[ -z "$VENV_PY" ]]; then
    die "venv has no python binary under ./venv/bin/. Remove ./venv and re-run ./deploy.sh"
  fi
  "$VENV_PY" -m ensurepip --upgrade || die "ensurepip failed. On Debian/Ubuntu install python3-venv / ensurepip support, then re-run."
fi

# Always drive pip through the venv's python — never ./venv/bin/pip. That shim
# hard-codes its creation path and breaks when the project folder moves.
VENV_PY="$(pick_venv_python)"
"$VENV_PY" -m pip install --upgrade pip >/dev/null
"$VENV_PY" -m pip install -r "$ROOT/requirements.txt"
echo "  OK"
echo

# --- Project directories + Linux desktop entry -------------------------------

echo "[3/4] Project directories + desktop icon metadata"
mkdir -p "$ROOT/output"
mkdir -p "$ROOT/batch"
mkdir -p "$ROOT/packaging"
if [[ ! -f "$ROOT/batch/queue.txt" ]]; then
  : > "$ROOT/batch/queue.txt"
  echo "  created ./batch/queue.txt (empty)"
else
  echo "  ./batch/queue.txt already exists — left unchanged"
fi
echo "  ./output/ ready"
echo "  ./batch/ ready"

# Local .desktop so Linux docks/launchers can use images/icon.png
DESKTOP_OUT="$ROOT/packaging/mediamerge.desktop"
APP_EXEC="$ROOT/app.sh --gui"
ICON_PATH="$ROOT/images/icon.png"
cat > "$DESKTOP_OUT" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=MediaMerge
Comment=Validate and merge video files
Exec=$APP_EXEC
Icon=$ICON_PATH
Terminal=false
Categories=AudioVideo;Video;Utility;
StartupNotify=true
StartupWMClass=Mediamerge
EOF
# Root-level branded entry point.
# .sh files cannot carry a custom icon in file managers - this .desktop is the
# double-click entry point. Absolute paths inside, so re-run deploy after a move.
cp "$DESKTOP_OUT" "$ROOT/MediaMerge.desktop"
chmod +x "$ROOT/MediaMerge.desktop" 2>/dev/null || true
chmod +x "$ROOT/app.sh" "$ROOT/deploy.sh" 2>/dev/null || true
echo "  wrote $DESKTOP_OUT (Icon → images/icon.png)"
echo "  wrote MediaMerge.desktop (re-run deploy if you move the project folder)"
echo "  optional: cp MediaMerge.desktop ~/.local/share/applications/"
# File managers and menus cache .desktop icons. Refresh best-effort so the
# branded icon appears now instead of after the next login. Mirrors the
# Explorer icon-cache nudge in deploy.ps1.
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "$HOME/.local/share/icons" >/dev/null 2>&1 || true
fi
echo

# --- Summary ---------------------------------------------------------------

echo "[4/4] Deploy complete"
echo
echo "Next steps (Linux/macOS):"
echo "  ./app.sh              # branded GUI window (icon.png on window/dock)"
echo "  ./app.sh --gui        # same"
echo "  ./app.sh queue        # headless Node CLI"
echo "  ./app.sh help         # usage"
echo
echo "Windows equivalents: .\\deploy.ps1  then  .\\app.bat"
echo
echo "All Python packages live in ./venv/"
echo "All Node packages live in ./node_modules/"
echo "Merged media is written to ./output/"
echo "App icons live in ./images/ (icon.png + icon.ico)"
