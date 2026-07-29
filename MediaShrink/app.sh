#!/usr/bin/env bash
# MediaShrink Linux launcher — GUI with no args, headless CLI with any argument.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

VENV_PY="$ROOT/venv/bin/python"
APP_PY="$ROOT/scripts/app.py"
CLI_PY="$ROOT/cli/index.py"

# ---- preflight: same hard requirements as app.bat, on every invocation ------
# Parity matters: a missing asset must fail identically on both platforms, and
# every diagnostic goes to stderr so `--json` stdout stays parseable.
if [[ ! -x "$VENV_PY" ]]; then
  if command -v zenity >/dev/null 2>&1; then
    zenity --error --title="MediaShrink" --text="Run ./deploy.sh first to create the virtual environment." || true
  fi
  echo "ERROR: Python venv is missing or incomplete. Run ./deploy.sh first." >&2
  exit 1
fi
if [[ ! -d "$ROOT/node_modules/ffmpeg-static" ]]; then
  echo "ERROR: node_modules/ffmpeg-static is missing. Run ./deploy.sh first." >&2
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
mkdir -p "$ROOT/output"

# ---- environment contract ---------------------------------------------------
export MEDIASHRINK_ROOT="$ROOT"
export MEDIASHRINK_ICON_ICO="$ROOT/images/icon.ico"
export MEDIASHRINK_ICON_PNG="$ROOT/images/icon.png"
export MEDIASHRINK_PLATFORM="linux"

# ---- routing: no args / --gui -> GUI, anything else -> Python CLI ------------
if [[ $# -gt 0 && "${1:-}" != "--gui" ]]; then
  if [[ ! -f "$CLI_PY" ]]; then
    echo "Missing cli/index.py at $CLI_PY" >&2
    exit 1
  fi
  exec "$VENV_PY" "$CLI_PY" "$@"
fi

# ---- GUI --------------------------------------------------------------------
if [[ ! -f "$APP_PY" ]]; then
  echo "Missing scripts/app.py at $APP_PY" >&2
  exit 1
fi

# If launched from a terminal and not already detached, re-exec in background
# so closing the shell does not kill the GUI (mirrors Windows app.bat / pythonw UX).
if [[ -z "${MS_DETACHED:-}" ]]; then
  if [[ -t 1 ]] || [[ -n "${TERM:-}" ]]; then
    export MS_DETACHED=1
    if command -v setsid >/dev/null 2>&1; then
      setsid "$VENV_PY" "$APP_PY" >/dev/null 2>&1 &
    else
      nohup "$VENV_PY" "$APP_PY" >/dev/null 2>&1 &
    fi
    disown >/dev/null 2>&1 || true
    exit 0
  fi
fi

exec "$VENV_PY" "$APP_PY"
