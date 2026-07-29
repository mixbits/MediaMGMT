#!/usr/bin/env bash
# MediaSplitter launcher (Linux / macOS / headless servers).
# No args or --gui -> branded Tk GUI; --cli/--no-gui or any subcommand -> Node CLI.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

err() { echo "ERROR: $*" >&2; exit 1; }

# ---- preflight: project-local dependencies must exist ----------------------
[ -d "$ROOT/node_modules" ] || err "node_modules/ is missing. Run ./deploy.sh first."
[ -d "$ROOT/node_modules/ffmpeg-static" ] || err "node_modules/ffmpeg-static is missing. Run ./deploy.sh first."
[ -f "$ROOT/images/icon.ico" ] || err "images/icon.ico is missing - required branding asset."
[ -f "$ROOT/images/icon.png" ] || err "images/icon.png is missing - required branding asset."
command -v node >/dev/null 2>&1 || err "node was not found on PATH. Install Node.js 18+ and re-run ./deploy.sh."

mkdir -p "$ROOT/output"

# ---- environment contract ---------------------------------------------------
export MEDIASPLITTER_ROOT="$ROOT"
export MEDIASPLITTER_ICON_ICO="$ROOT/images/icon.ico"
export MEDIASPLITTER_ICON_PNG="$ROOT/images/icon.png"
case "$(uname -s)" in
  Darwin) export MEDIASPLITTER_PLATFORM="macos" ;;
  Linux)  export MEDIASPLITTER_PLATFORM="linux" ;;
  *)      export MEDIASPLITTER_PLATFORM="unix" ;;
esac

# ---- routing ---------------------------------------------------------------
MODE="gui"
if [ "$#" -gt 0 ]; then
  case "$1" in
    --gui) MODE="gui" ;;
    *)     MODE="cli" ;;
  esac
fi

if [ "$MODE" = "gui" ]; then
  VENV_PY="$ROOT/venv/bin/python"
  [ -x "$VENV_PY" ] || err "Python venv is missing or incomplete ($VENV_PY). Run ./deploy.sh first."
  # Refresh the desktop entries with absolute paths for this checkout.
  if [ -f "$ROOT/packaging/mediasplitter.desktop.in" ]; then
    sed "s|@ROOT@|$ROOT|g" "$ROOT/packaging/mediasplitter.desktop.in" \
      > "$ROOT/packaging/mediasplitter.desktop"
    cp "$ROOT/packaging/mediasplitter.desktop" "$ROOT/MediaSplitter.desktop"
    chmod +x "$ROOT/MediaSplitter.desktop" 2>/dev/null || true
  fi
  exec "$VENV_PY" "$ROOT/python/app_window.py" "$@"
else
  exec node "$ROOT/cli/index.js" "$@"
fi
