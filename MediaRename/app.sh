#!/usr/bin/env bash
# MediaRename Linux launcher.
# Routing: no arguments or --gui -> branded Tk GUI (detached from the TTY).
#          any other argument -> headless Typer CLI (scripts/app.py).
# Every diagnostic goes to stderr so machine-readable stdout stays clean.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

VENV_PY="$ROOT/venv/bin/python"
GUI_PY="$ROOT/gui/app_window.py"
CLI_PY="$ROOT/scripts/app.py"

# ---- preflight --------------------------------------------------------------
if [[ ! -x "$VENV_PY" ]]; then
  echo "ERROR: Python venv is missing or incomplete ($VENV_PY). Run ./deploy.sh first." >&2
  exit 1
fi
if [[ ! -f "$ROOT/images/icon.ico" ]]; then
  echo "ERROR: images/icon.ico is missing - required branding asset." >&2
  exit 1
fi
if [[ ! -f "$ROOT/images/icon.png" ]]; then
  echo "ERROR: images/icon.png is missing - required branding asset." >&2
  exit 1
fi
mkdir -p "$ROOT/logs" "$ROOT/data/operations"

# ---- environment contract ---------------------------------------------------
export MEDIARENAME_ROOT="$ROOT"
export MEDIARENAME_ICON_ICO="$ROOT/images/icon.ico"
export MEDIARENAME_ICON_PNG="$ROOT/images/icon.png"
export MEDIARENAME_PLATFORM="linux"

# ---- routing: any argument other than --gui goes to the CLI -----------------
if [[ $# -gt 0 && "${1:-}" != "--gui" ]]; then
  exec "$VENV_PY" "$CLI_PY" "$@"
fi

# ---- GUI --------------------------------------------------------------------
if [[ ! -f "$GUI_PY" ]]; then
  echo "ERROR: missing gui/app_window.py at $GUI_PY" >&2
  exit 1
fi
if ! "$VENV_PY" -c "import tkinter" >/dev/null 2>&1; then
  echo "ERROR: ./venv cannot import tkinter. Install python3-tk and re-run ./deploy.sh." >&2
  exit 1
fi

# Detach the GUI so closing the launching shell does not kill it.
if [[ -z "${MEDIARENAME_DETACHED:-}" ]]; then
  if [[ -t 1 ]] || [[ -n "${TERM:-}" ]]; then
    export MEDIARENAME_DETACHED=1
    if command -v setsid >/dev/null 2>&1; then
      setsid "$VENV_PY" "$GUI_PY" >/dev/null 2>&1 &
    else
      nohup "$VENV_PY" "$GUI_PY" >/dev/null 2>&1 &
    fi
    disown >/dev/null 2>&1 || true
    exit 0
  fi
fi

exec "$VENV_PY" "$GUI_PY"
