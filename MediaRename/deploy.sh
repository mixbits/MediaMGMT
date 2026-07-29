#!/usr/bin/env bash
# MediaRename one-shot Linux deployment.
# Everything installs INSIDE the project directory: Python deps -> ./venv/.
# Nothing is installed system-wide.
#
# Windows hosts: use .\deploy.ps1 instead.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

step() { printf '\n==> %s\n' "$*"; }
die()  { echo "ERROR: $*" >&2; exit 1; }

echo "MediaRename deploy (Linux)"
echo "Project: $ROOT"

# A venv cannot live under a path containing ':' - POSIX uses it as the PATH
# separator, so activating such a venv corrupts PATH. This bites on GVFS SMB
# mounts (/run/user/<uid>/gvfs/smb-share:server=server,share=share/...). Fail loudly
# with the fix rather than silently relocating the venv somewhere surprising.
case "$ROOT" in
  *:*)
    die "project path contains ':' and cannot host a virtualenv:
    $ROOT
  Move MediaRename to local disk (e.g. ~/apps/MediaRename) and re-run ./deploy.sh.
  Renaming media ON an SMB share still works - only the app itself must live locally."
    ;;
esac

step "Checking prerequisites (Python 3 + Tk)"
PYTHON_BIN="${PYTHON_BIN:-python3}"
command -v "$PYTHON_BIN" >/dev/null 2>&1 \
  || die "$PYTHON_BIN not found on PATH. Install Python 3.10+ and retry."
"$PYTHON_BIN" -c "import venv" >/dev/null 2>&1 \
  || die "Python venv module missing. Install python3-venv (Debian/Ubuntu) or equivalent."
"$PYTHON_BIN" -c "import tkinter" >/dev/null 2>&1 \
  || die "Tkinter missing. Install python3-tk (Debian/Ubuntu) or equivalent, then re-run."
echo "  Python: $("$PYTHON_BIN" --version 2>&1)"

# ---- venv hardening ---------------------------------------------------------
step "Creating / repairing Python venv at ./venv/"
VENV="$ROOT/venv"
VENV_PY="$VENV/bin/python"
if [[ -d "$VENV" ]]; then
  RECREATE=0
  if [[ -d "$VENV/Scripts" && ! -x "$VENV_PY" ]]; then
    echo "  Wrong-platform venv detected (venv/Scripts/ from Windows) - recreating."
    RECREATE=1
  elif [[ -f "$VENV/pyvenv.cfg" ]] && grep -qiE '^home *= *[a-z]:[\\/]' "$VENV/pyvenv.cfg"; then
    echo "  Wrong-platform venv detected (pyvenv.cfg points at a Windows Python) - recreating."
    RECREATE=1
  elif [[ ! -x "$VENV_PY" ]]; then
    echo "  Incomplete venv detected (no bin/python) - recreating."
    RECREATE=1
  fi
  [[ "$RECREATE" = "1" ]] && rm -rf "$VENV"
fi

if [[ ! -x "$VENV_PY" ]]; then
  "$PYTHON_BIN" -m venv "$VENV"
fi
[[ -x "$VENV_PY" ]] || die "venv was created but $VENV_PY is missing."

# Minimal Python builds create venvs without pip - bootstrap it.
if ! "$VENV_PY" -m pip --version >/dev/null 2>&1; then
  echo "  venv has no pip - bootstrapping via ensurepip."
  "$VENV_PY" -m ensurepip --upgrade || true
fi
"$VENV_PY" -m pip --version >/dev/null 2>&1 \
  || die "Could not provision pip inside ./venv - install python3-venv / python3-pip and re-run."

# Always drive pip through the venv's python - never ./venv/bin/pip. That shim
# hard-codes its creation path and breaks when the project folder moves.
step "Installing Python dependencies from requirements.txt into ./venv/"
"$VENV_PY" -m pip install --upgrade pip
"$VENV_PY" -m pip install -r "$ROOT/requirements.txt"

step "Ensuring runtime directories"
for d in data data/operations logs debug images packaging scripts gui; do
  mkdir -p "$ROOT/$d"
  echo "  ok  $d"
done

step "Verifying the venv can build a Tk window"
# `import tkinter` alone is not enough - some venvs import it fine but die at
# Tk(). The check skips cleanly on a headless host.
"$VENV_PY" "$ROOT/scripts/verify_tk.py" \
  || die "The venv cannot create a Tk window - the GUI would fail to start."

step "Verifying the headless CLI"
[[ -f "$ROOT/scripts/app.py" ]] \
  || die "Missing scripts/app.py - the CLI engine app.sh routes to."
"$VENV_PY" "$ROOT/scripts/app.py" --help >/dev/null \
  || die "scripts/app.py --help failed - the venv or its dependencies are broken."
echo "  scripts/app.py --help OK"

step "Marking launchers executable"
chmod +x "$ROOT/app.sh" "$ROOT/deploy.sh" 2>/dev/null || true

# ---- branding + desktop entry -----------------------------------------------
HAVE_ICONS=1
if [[ ! -f "$ROOT/images/icon.png" || ! -f "$ROOT/images/icon.ico" ]]; then
  HAVE_ICONS=0
  echo ""
  echo "  WARNING: images/icon.png and/or images/icon.ico are missing."
  echo "           app.sh refuses to start without both, and MediaRename.desktop"
  echo "           cannot be created. Add them, then re-run ./deploy.sh."
fi

if [[ "$HAVE_ICONS" = "1" ]]; then
  step "Creating branded MediaRename.desktop (file-manager icon for the launcher)"
  # .sh files cannot carry a custom icon in file managers - the .desktop entry
  # is the double-click/menu entry point. Rendered with absolute paths, so
  # re-run deploy.sh after moving the project folder.
  DESKTOP_IN="$ROOT/packaging/mediarename.desktop.in"
  DESKTOP_OUT="$ROOT/MediaRename.desktop"
  [[ -f "$DESKTOP_IN" ]] || die "missing $DESKTOP_IN - cannot render the desktop entry."
  sed "s|@ROOT@|$ROOT|g" "$DESKTOP_IN" > "$DESKTOP_OUT"
  cp "$DESKTOP_OUT" "$ROOT/packaging/mediarename.desktop"
  chmod +x "$DESKTOP_OUT" 2>/dev/null || true
  echo "  Created MediaRename.desktop (re-run deploy if you move the project folder)"

  # File managers and menus cache .desktop icons. Refresh best-effort so the
  # branded icon appears now instead of after the next login. Mirrors the
  # Explorer icon-cache nudge in deploy.ps1.
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
    echo "  Refreshed the desktop database"
  fi
  if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "$HOME/.local/share/icons" >/dev/null 2>&1 || true
  fi
fi

echo
echo "------------------------------------------------------"
echo " Deployment complete - MediaRename is ready to run! "
echo "------------------------------------------------------"
echo
echo " Next steps:"
if [[ "$HAVE_ICONS" = "1" ]]; then
  echo "   MediaRename.desktop            # double-click: branded GUI, no terminal"
fi
echo "   ./app.sh                       # same GUI via the launcher"
echo "   ./app.sh --help                # headless CLI usage"
echo "   ./app.sh scan <library>        # preview the rename plan, change nothing"
echo "   ./app.sh rename <library>      # apply S##E## codes"
echo "   ./app.sh history               # list operations you can undo"
echo "   ./app.sh undo <id>             # reverse an operation"
echo
echo " Docs: README.md | logs/changelog.md | debug/troubleshooting.md"
echo " Windows hosts: use .\\deploy.ps1 and .\\app.bat instead."
echo
