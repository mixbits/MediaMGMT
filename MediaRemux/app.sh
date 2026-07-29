#!/usr/bin/env bash
# MediaRemux Linux launcher.
# Routing: no args or --gui -> branded Tk GUI (detached from the TTY).
#          any other argument -> headless Python CLI (cli/index.py).
# Every diagnostic goes to stderr so `--json` stdout stays parseable.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

VENV_PY="$ROOT/venv/bin/python"
GUI_PY="$ROOT/gui/app.py"
CLI_PY="$ROOT/cli/index.py"

# ---- preflight: project-local tools must exist ------------------------------
if [[ ! -d "$ROOT/node_modules" ]]; then
  echo "ERROR: node_modules/ is missing. Run ./deploy.sh first." >&2
  exit 1
fi
if [[ ! -d "$ROOT/node_modules/ffmpeg-static" ]]; then
  echo "ERROR: node_modules/ffmpeg-static is missing. Run ./deploy.sh first." >&2
  exit 1
fi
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
mkdir -p "$ROOT/logs"

# ---- environment contract ---------------------------------------------------
export MEDIAREMUX_ROOT="$ROOT"
export MEDIAREMUX_ICON_ICO="$ROOT/images/icon.ico"
export MEDIAREMUX_ICON_PNG="$ROOT/images/icon.png"
export MEDIAREMUX_PLATFORM="linux"

# ---- routing: any argument other than --gui goes to the CLI -----------------
if [[ $# -gt 0 && "${1:-}" != "--gui" ]]; then
  if [[ ! -f "$CLI_PY" ]]; then
    echo "ERROR: missing cli/index.py at $CLI_PY" >&2
    exit 1
  fi
  exec "$VENV_PY" "$CLI_PY" "$@"
fi

# ---- GUI --------------------------------------------------------------------
if [[ ! -f "$GUI_PY" ]]; then
  echo "ERROR: missing gui/app.py at $GUI_PY" >&2
  exit 1
fi
if ! "$VENV_PY" -c "import tkinter" >/dev/null 2>&1; then
  echo "ERROR: ./venv cannot import tkinter. Re-run ./deploy.sh with a Tk-enabled Python." >&2
  exit 1
fi

# Detach the GUI so closing the launching shell does not kill it.
if [[ -z "${MEDIAREMUX_DETACHED:-}" ]]; then
  if [[ -t 1 ]] || [[ -n "${TERM:-}" ]]; then
    export MEDIAREMUX_DETACHED=1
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
