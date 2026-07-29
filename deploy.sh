#!/usr/bin/env bash
# MediaMGMT — one-shot suite deployment (Linux).
#
# Deploys all five applications by running each one's own deploy.sh. Nothing is
# installed system-wide: every application provisions its own ./venv/ and, for the
# four that need FFmpeg, its own ./node_modules/.
#
# A tree copied from Windows or a network share arrives without the execute bit,
# so the per-app deploy.sh files are made executable first - escalating with sudo
# only when the plain chmod is not permitted.
#
# Windows hosts: use .\deploy.ps1 instead.
#
# Usage:
#   ./deploy.sh                          deploy all five
#   ./deploy.sh MediaRemux MediaRename   deploy only the named applications
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

APPS=(MediaMerge MediaRemux MediaRename MediaShrink MediaSplitter)

# ANSI only when stdout is a terminal, so piped/captured output stays clean.
if [[ -t 1 ]]; then
  B=$'\033[1m'; G=$'\033[32m'; Y=$'\033[33m'; R=$'\033[31m'; C=$'\033[36m'; N=$'\033[0m'
else
  B=""; G=""; Y=""; R=""; C=""; N=""
fi

step() { printf '\n%s==> %s%s\n' "$C" "$*" "$N"; }
warn() { printf '%s    WARNING: %s%s\n' "$Y" "$*" "$N"; }
die()  { printf '%sERROR: %s%s\n' "$R" "$*" "$N" >&2; exit 1; }

printf '%sMediaMGMT — suite deploy (Linux)%s\n' "$B" "$N"
printf 'Suite root: %s\n' "$ROOT"

# ---------------------------------------------------------------------------
# Refuse to run on the wrong platform
# ---------------------------------------------------------------------------
case "$(uname -s 2>/dev/null || echo unknown)" in
  Linux|Darwin) ;;
  *)
    die "this is the Linux/macOS deployer. On Windows run:  .\\deploy.ps1"
    ;;
esac

# A virtualenv cannot live under a path containing ':' - POSIX uses it as the
# PATH separator, so activating such a venv corrupts PATH. This bites on GVFS
# SMB mounts (/run/user/1000/gvfs/smb-share:server=NAS,share=media/...).
case "$ROOT" in
  *:*)
    die "suite path contains ':' and cannot host virtualenvs:
    $ROOT
  Move MediaMGMT to local disk (e.g. ~/apps/MediaMGMT) and re-run ./deploy.sh.
  Working on media that lives on an SMB share is unaffected - only the
  applications themselves must sit on a local filesystem."
    ;;
esac

# ---------------------------------------------------------------------------
# Which applications are we deploying?
# ---------------------------------------------------------------------------
SELECTED=()
if [[ $# -gt 0 ]]; then
  for want in "$@"; do
    found=""
    for app in "${APPS[@]}"; do
      if [[ "${app,,}" == "${want,,}" ]]; then found="$app"; break; fi
    done
    [[ -n "$found" ]] || die "unknown application: $want
  Valid names: ${APPS[*]}"
    SELECTED+=("$found")
  done
else
  SELECTED=("${APPS[@]}")
fi

MISSING=()
for app in "${SELECTED[@]}"; do
  [[ -f "$ROOT/$app/deploy.sh" ]] || MISSING+=("$app")
done
if [[ ${#MISSING[@]} -gt 0 ]]; then
  die "these applications have no deploy.sh: ${MISSING[*]}
  Is this the MediaMGMT suite root?"
fi

# ---------------------------------------------------------------------------
# Prerequisites - fail fast with actionable guidance
# ---------------------------------------------------------------------------
step "Checking prerequisites"

command -v python3 >/dev/null 2>&1 \
  || die "python3 not found on PATH.
  Debian/Ubuntu:  sudo apt install python3 python3-venv python3-tk"
printf '    Python: %s\n' "$(python3 --version 2>&1)"

python3 -c "import venv" >/dev/null 2>&1 \
  || die "the Python venv module is missing.
  Debian/Ubuntu:  sudo apt install python3-venv"

# Tkinter is stdlib but ships as a separate OS package and CANNOT be pip installed.
python3 -c "import tkinter" >/dev/null 2>&1 \
  || die "Python cannot import tkinter - every GUI in this suite needs it.
  Debian/Ubuntu:  sudo apt install python3-tk
  Then re-run ./deploy.sh"

# Node is only needed by the four applications that source FFmpeg from npm.
NODE_APPS=(MediaMerge MediaRemux MediaShrink MediaSplitter)
NEED_NODE=0
for app in "${SELECTED[@]}"; do
  for n in "${NODE_APPS[@]}"; do
    [[ "$app" == "$n" ]] && NEED_NODE=1
  done
done
if [[ "$NEED_NODE" -eq 1 ]]; then
  command -v node >/dev/null 2>&1 \
    || die "node not found on PATH, and MediaMerge/MediaRemux/MediaShrink/MediaSplitter need it for FFmpeg.
  Debian/Ubuntu:  sudo apt install nodejs npm"
  command -v npm >/dev/null 2>&1 || die "npm not found on PATH (ships with Node.js)."
  printf '    Node:   %s\n' "$(node --version 2>&1)"
  printf '    npm:    %s\n' "$(npm --version 2>&1)"
else
  printf '    Node:   not required for the selected applications\n'
fi

# ---------------------------------------------------------------------------
# Make the per-app launchers executable
# ---------------------------------------------------------------------------
step "Making per-application scripts executable"

TARGETS=()
for app in "${SELECTED[@]}"; do
  for f in deploy.sh app.sh; do
    [[ -f "$ROOT/$app/$f" ]] && TARGETS+=("$ROOT/$app/$f")
  done
done

# Try without elevation first - if the files are already owned by this user a
# plain chmod is enough and there is no reason to ask for a password.
NEEDS_SUDO=()
for f in "${TARGETS[@]}"; do
  if [[ -x "$f" ]]; then
    continue
  fi
  if ! chmod +x "$f" 2>/dev/null; then
    NEEDS_SUDO+=("$f")
  fi
done

if [[ ${#NEEDS_SUDO[@]} -gt 0 ]]; then
  printf '    %d file(s) could not be made executable as %s.\n' "${#NEEDS_SUDO[@]}" "$(id -un)"
  printf '    %sElevating with sudo - you will be prompted for your password.%s\n' "$B" "$N"
  if ! command -v sudo >/dev/null 2>&1; then
    die "sudo is not available and these files are not executable:
    $(printf '%s\n    ' "${NEEDS_SUDO[@]}")
  Fix the permissions manually, then re-run ./deploy.sh"
  fi
  if ! sudo chmod +x "${NEEDS_SUDO[@]}"; then
    die "could not make the per-application scripts executable even with sudo.
  If the suite is on a filesystem mounted 'noexec' or a mount without Unix
  permissions (NTFS/exFAT/SMB), move it to a local Linux filesystem."
  fi
fi

for app in "${SELECTED[@]}"; do
  if [[ -x "$ROOT/$app/deploy.sh" ]]; then
    printf '    ok  %s/deploy.sh\n' "$app"
  else
    warn "$app/deploy.sh is still not executable - it will be run via bash"
  fi
done

# ---------------------------------------------------------------------------
# Deploy each application
# ---------------------------------------------------------------------------
# One failing application must not block the rest - collect results and report
# everything at the end, then exit non-zero if anything failed.
declare -a RESULT_NAME RESULT_CODE
FAILED=0

for app in "${SELECTED[@]}"; do
  step "Deploying $app"
  if ( cd "$ROOT/$app" && bash ./deploy.sh ); then
    code=0
  else
    code=$?
    FAILED=$((FAILED + 1))
  fi
  RESULT_NAME+=("$app")
  RESULT_CODE+=("$code")
  if [[ "$code" -ne 0 ]]; then
    warn "$app deploy exited $code - continuing with the remaining applications"
  fi
done

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
printf '\n%s------------------------------------------------------%s\n' "$B" "$N"
printf '%s MediaMGMT suite deploy summary%s\n' "$B" "$N"
printf '%s------------------------------------------------------%s\n' "$B" "$N"

for i in "${!RESULT_NAME[@]}"; do
  app="${RESULT_NAME[$i]}"
  code="${RESULT_CODE[$i]}"
  if [[ "$code" -eq 0 ]]; then
    printf '  %sOK    %s%s\n' "$G" "$app" "$N"
  else
    printf '  %sFAIL  %-14s (exit %s)%s\n' "$R" "$app" "$code" "$N"
  fi
done

if [[ "$FAILED" -gt 0 ]]; then
  printf '\n%s%d of %d application(s) failed to deploy.%s\n' \
    "$R" "$FAILED" "${#RESULT_NAME[@]}" "$N"
  printf 'Re-run a single one to see its full output, e.g.:\n'
  printf '  ./deploy.sh %s\n' "${RESULT_NAME[0]}"
  printf 'Then check: debug/troubleshooting.md\n\n'
  exit 1
fi

printf '\n%sAll %d application(s) deployed successfully.%s\n\n' "$G" "${#RESULT_NAME[@]}" "$N"
printf 'Launch a GUI by double-clicking the branded entry in its folder:\n'
for app in "${SELECTED[@]}"; do
  printf '  %s/%s.desktop\n' "$app" "$app"
done
printf '\nOr headlessly from a shell:\n'
printf '  ./MediaSplitter/app.sh help\n'
printf '  ./MediaRemux/app.sh plan <file> --json\n'
printf '  ./MediaRename/app.sh scan <library>\n'
printf '\nDocs: README.md | AGENTS.md | logs/changelog.md | debug/troubleshooting.md\n'
printf 'Windows hosts: use .\\deploy.ps1 instead.\n\n'
