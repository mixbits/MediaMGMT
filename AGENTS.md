# AGENTS.md — MediaMGMT Media Management Suite

Instructions for AI agents and automation working anywhere in `MediaMGMT/`.

This suite contains **five applications** that share one deliberate architecture. Every one of them ships a Tkinter desktop GUI **and** a headless CLI, on both Windows and Linux, all at **version 1.0**.

Read this file in order:

- **Part 1 — Identify the system.** Do this before running anything.
- **Part 2 — Pick the right application** for the task, then read *its* `AGENTS.md`.
- **Part 3 — Developing the suite.** The unified architecture every application must keep.

> This file is the **router**. It deliberately does not repeat any application's command surface — that lives in each app's own `AGENTS.md`, which is the authority for its flags, contracts and failure modes.

---

# PART 1 — IDENTIFY THE SYSTEM (do this first)

**Detect the host OS before running any deploy script, launcher, or command.** Do not guess. Do not try one and fall back to the other. Do not mix the two families in a single session — pick one at the start and stay in it.

## Detection

| Signal you can observe | OS | Deploy | Launcher |
|---|---|---|---|
| `$env:OS` is `Windows_NT` | Windows | `.\deploy.ps1` | `.\app.bat` |
| Shell is PowerShell / `cmd.exe`; paths use `\` and a drive letter (`C:\...`) | Windows | `.\deploy.ps1` | `.\app.bat` |
| `venv\Scripts\python.exe` exists in an app folder | Windows | `.\deploy.ps1` | `.\app.bat` |
| `<App>.lnk` exists in an app folder | Windows | `.\deploy.ps1` | `.\app.bat` |
| `uname -s` prints `Linux` | Linux | `./deploy.sh` | `./app.sh` |
| Shell is bash/sh; paths use `/` and start at `/` | Linux | `./deploy.sh` | `./app.sh` |
| `venv/bin/python` exists in an app folder | Linux | `./deploy.sh` | `./app.sh` |
| `<App>.desktop` exists in an app folder | Linux | `./deploy.sh` | `./app.sh` |

One-line probes:

```
Windows (PowerShell):  if ($env:OS -eq "Windows_NT") { "windows" }
Linux (bash):          uname -s        # prints: Linux
```

## Wrong-OS invocations — never attempt these

```
# WRONG on Windows - app.sh / deploy.sh need a POSIX shell
./app.sh probe "C:\Media\file.mkv"
bash deploy.sh

# WRONG on Linux - .bat is a Windows batch file, .ps1 uses Windows COM for the .lnk
./app.bat probe /home/user/media/file.mkv
pwsh ./deploy.ps1

# WRONG anywhere - bypasses the launcher preflight and environment contract
python scripts/app.py rename /home/user/media/ShowName
node cli/index.js split /home/user/media/file.mkv
```

## Confirm the target application is deployed

An application is ready when its venv, branding assets and entry point all exist.

```powershell
# Windows - from inside the app folder
Test-Path .\venv\Scripts\python.exe, .\images\icon.ico, .\images\icon.png
.\deploy.ps1        # if any returned False
```

```bash
# Linux - from inside the app folder
ls venv/bin/python images/icon.ico images/icon.png
chmod +x deploy.sh app.sh && ./deploy.sh        # if any are missing
```

To deploy **all five** at once, run the deploy script at the suite root instead. On Linux it elevates once to `chmod +x` the five per-app scripts.

> **If anything was moved, renamed or copied, re-run deploy first.** Shortcuts and virtualenvs store absolute paths; a move breaks both. Deploy is idempotent and repairs them.

---

# PART 2 — PICK THE RIGHT APPLICATION

## Route the task

Match the task to the application, `cd` into that folder, then **read that application's `AGENTS.md`** before issuing commands.

| The task is... | Application | Read this |
|---|---|---|
| Join / concatenate several videos into one | **MediaMerge** | [MediaMerge/AGENTS.md](MediaMerge/AGENTS.md) |
| Change container without re-encoding (FLV/WebM/AVI/MOV → MP4 or MKV); make a file play on more devices | **MediaRemux** | [MediaRemux/AGENTS.md](MediaRemux/AGENTS.md) |
| Rename TV episodes: inject `S##E##`, add a show-title prefix, or undo a previous rename | **MediaRename** | [MediaRename/AGENTS.md](MediaRename/AGENTS.md) |
| Reduce file size / re-encode to 1080p HEVC 10-bit 5.1 | **MediaShrink** | [MediaShrink/AGENTS.md](MediaShrink/AGENTS.md) |
| Cut one video into 2–5 segments | **MediaSplitter** | [MediaSplitter/AGENTS.md](MediaSplitter/AGENTS.md) |

### Disambiguating similar-sounding requests

- *"Convert this video"* — if the codecs can stay as they are, it is **MediaRemux** (lossless, seconds). If the user wants it **smaller**, it is **MediaShrink** (re-encode, slow).
- *"Make this smaller"* — **MediaShrink**. Remuxing does not reduce size meaningfully.
- *"Fix these filenames"* — **MediaRename**. No other application touches filenames.
- *"Trim / extract part of a video"* — **MediaSplitter**.
- *"Combine"* / *"stitch"* — **MediaMerge**.

Each application's `AGENTS.md` is the authority for its exact commands, flags, JSON shapes, exit codes and failure modes. This file never duplicates them, so they cannot drift.

## How to invoke any application

**Routing is identical in all five: no arguments or `--gui` opens the GUI; any other argument runs headless.** An agent must always pass a subcommand — a bare call opens a window and returns immediately.

```powershell
cd C:\path\to\MediaMGMT\MediaSplitter
.\app.bat <command> [...]
```

```bash
cd /path/to/MediaMGMT/MediaSplitter
./app.sh <command> [...]
```

Never call `python scripts/app.py`, `node cli/index.js`, or the venv interpreter directly. The launcher performs the dependency preflight and exports the `<APP>_ROOT` / `_ICON_ICO` / `_ICON_PNG` / `_PLATFORM` environment contract the application relies on.

## Shared output contracts

| Contract | Detail |
|---|---|
| **Banner** | One line, printed at most once: `<App> CLI v1.0` |
| **JSON purity** | `--json` modes print **only** JSON on stdout; every human-readable note goes to stderr |
| **Progress** | Streaming commands emit `PROGRESS <index> <percent>` on stdout — stable format |
| **Exit codes** | `0` success, non-zero failure. Errors are `ERROR: <msg>` on **stderr** |
| **Flags stripped** | `--cli` and `--no-gui` are removed from argv before subcommand parsing |

### Two exceptions you must know

- **MediaRename** is a Typer + Rich CLI. It emits **no banner, no `--json`, no `PROGRESS`**, and its stdout is colour and box-drawing intended for humans. Parse defensively or import its engine directly.
- **MediaMerge** emits **no `PROGRESS`** — it drives FFmpeg with `spawnSync`. Never poll it for incremental output.

## Rules that apply to every application

1. **Pass absolute paths.** Every launcher `cd`s to its own project directory before dispatching, so relative paths resolve against the app folder, not your working directory.
2. **Read stdout and stderr separately.** JSON is on stdout; diagnostics on stderr. Merging them corrupts parsing.
3. **Never block on stdin.** MediaRename's `rename`, `prefix` and `undo` prompt for confirmation unless `--yes` is passed — always pass it. The other four never prompt.
4. **Preview before mutating.** Use `scan` (MediaRename), `plan` (MediaRemux), `--dry-run`, or `probe` before any destructive command.
5. **Outputs go to `./output/`** by default, inside the application folder — except MediaRename, which renames in place.

> **MediaRename is the only application that modifies the user's existing files.** The other four read media and write new output; a mistake wastes CPU. MediaRename renames a library in place. Its dry-run, collision guard and per-file undo journal are safety equipment, not conveniences — never bypass them, and never add a code path that renames without journalling.

---

# PART 3 — DEVELOPING THE SUITE

The five applications are intentionally near-identical in structure. That uniformity is the product: learn one and you can operate, deploy and modify all five. **Preserve it.** A change that makes one application special is a regression unless the user explicitly asked for it.

## Unified layout

Every application has the same shape:

```
<App>/
├── app.bat / app.sh              OS launchers: preflight, env contract, GUI-vs-CLI routing
├── deploy.ps1 / deploy.sh        one-shot setup for that OS
├── <App>.lnk / <App>.desktop     branded double-click entry (generated by deploy)
├── images/icon.ico + icon.png    the only branding assets
├── packaging/*.desktop.in        @ROOT@ template rendered by deploy.sh
├── cli/ (or scripts/app.py)      headless engine
├── GUI module                    Tkinter, shared theme
├── venv/                         project-local Python
├── node_modules/                 project-local FFmpeg (4 of 5 apps)
├── AGENTS.md  README.md
├── logs/changelog.md
└── debug/troubleshooting.md
```

## Where they legitimately differ

| App | Engine | FFmpeg source | CLI entry | GUI module |
|---|---|---|---|---|
| MediaMerge | Node | npm `ffmpeg-static` | `cli/index.js` | `python/app_window.py` |
| MediaRemux | Python | npm `ffmpeg-static` | `cli/index.py` | `gui/app.py` |
| MediaRename | Python | none — it only renames | `scripts/app.py` (Typer) | `gui/app_window.py` |
| MediaShrink | Python | npm `ffmpeg-static` | `cli/index.py` | `scripts/app.py` |
| MediaSplitter | Node | npm `ffmpeg-static` | `cli/index.js` | `python/app_window.py` |

The CLI language follows the engine — an application whose domain logic is Python gets a Python CLI. **MediaSplitter is the reference implementation**: cleanest probe layer, error handling and process hygiene. Copy from it when in doubt.

## Invariants — do not break

1. **Project-local dependencies only.** Everything installs into that app's `./venv/` and `./node_modules/`. Never system-global, never a system FFmpeg.
2. **`pip` runs through the venv's `python -m pip`, always.** Never `venv/bin/pip` or `venv\Scripts\pip.exe` — those shims embed the interpreter path from creation time and fail **silently with exit 1 and no output** once a folder moves. Probe pip *functionally*, never by file existence.
3. **Parity is mandatory.** Any change to a launcher or deploy script lands in **both** the `.sh` and the `.ps1`/`.bat` counterpart in the same change set.
4. **`app.bat` forwards arguments with `%*` in every branch** — never `%1..%9`, which silently caps at nine.
5. **Launcher diagnostics go to stderr** (`echo ERROR: ... 1>&2`). Anything on stdout corrupts `--json` output.
6. **Branded entry points.** `.bat`/`.sh` cannot carry a per-file icon — Windows draws every batch file from `imageres.dll,-68` and Linux file managers treat `.sh` the same. Deploy generates the `.lnk`/`.desktop` that can, and refreshes the OS icon cache afterwards.
7. **Absolute paths in shortcuts and venvs** mean a folder move breaks them. The fix is always "re-run deploy for this OS", never hand-editing a shortcut.
8. **`ensure_tcl_env()` before the first `Tk()`.** Python 3.13 venvs on Windows do not inherit `TCL_LIBRARY`/`TK_LIBRARY`, so `import tkinter` succeeds but `Tk()` dies with *"Can't find a usable init.tcl"*.
9. **`SetCurrentProcessExplicitAppUserModelID` at module import**, before any Tk window exists. Called later it has no effect and the taskbar shows the generic Python icon.
10. **Deploy verifies by doing, not by importing.** Build a real Tk window and run the CLI's help. An `import tkinter` check passes on a venv whose GUI cannot start.
11. **GUI threading.** Worker threads never touch Tk. Everything flows through a `queue.Queue` drained by an `after()` poll. Closing the window terminates the process and any child it spawned — join workers rather than killing them mid-write.
12. **`.sh` files stay LF and executable.** `.bat`/`.ps1` may be CRLF.
13. **`logs/changelog.md` is a curated human document** in every application. Machine run-history goes elsewhere (e.g. MediaRename's `logs/operations.md`). Never append to a changelog programmatically.

## Shared GUI theme

All five GUIs use one palette so the suite reads as a single product:

| Role | Value |
|---|---|
| Window background | `#1a1d23` |
| Card / section | `#232833` |
| Button hover | `#2a3140` |
| Input / dropdown | `#2b3140` |
| Primary text | `#e8eaed` |
| Secondary text | `#9aa3b2` |
| Accent — progress bar only | `#3d8bfd` |
| Progress trough | `#2e3440` |
| Activity log | `#d7dde8` on `#12151a` |

Four rules keep them consistent:

- Neutral dark background — **never colour-tinted**.
- Near-white title, muted grey secondary text.
- **Buttons stay neutral.** The primary action is weighted with a semibold font, **not** a coloured fill.
- **Exactly one accent hue**, used only on the progress bar.

Layout is `LabelFrame` cards with a `ScrolledText` activity log in Consolas 9. Two widgets need explicit work on the `clam` theme: a `Combobox` must have every colour **also mapped for `("readonly",)`**, and its drop-down popup is a classic Tk `Listbox` that only responds to the option database (`*TCombobox*Listbox.*`), set before the popup is first built.

## Agent workflow

1. **Identify the OS** (Part 1) and lock in one launcher family for the session.
2. **Route the task** to an application (Part 2) and read that app's `AGENTS.md`.
3. **Read before editing**: that app's `README.md`, `logs/changelog.md`, `debug/troubleshooting.md`.
4. **Deploy before running** after any dependency, launcher or engine change.
5. **Small, focused diffs.** Match the surrounding style; no drive-by refactors.
6. **Test against throwaway media**, never the user's library. Generate clips with the app's own bundled FFmpeg (`testsrc2` + `sine`), or `touch` empty files for filename work.
7. **Log user-facing changes** in that app's `logs/changelog.md`; add new failure modes to its `debug/troubleshooting.md`. Suite-wide changes go in the root `logs/changelog.md` and `debug/troubleshooting.md`.
8. **Record only what you actually ran.** Never invent "validated on hardware X" claims.
9. **Never commit or push** unless the user explicitly asks.

## Cross-cutting changes

When a change affects more than one application:

1. Apply it to **all five**, or state plainly why an application is exempt.
2. Land the `.sh` and `.ps1`/`.bat` sides together.
3. Update each affected app's `AGENTS.md` and docs.
4. Add one entry to the **root** `logs/changelog.md` describing the suite-wide change, rather than five near-identical per-app entries.
5. Re-deploy all five and confirm each exits 0.

## Testing checklist

After any suite-wide change:

1. All five deploy scripts complete with exit 0.
2. Each application's `help` (or `--help`) prints usage and exits 0.
3. `paths --json` parses as pure JSON with stderr discarded — for the four that support it.
4. Each branded shortcut resolves: target exists, icon exists.
5. Each GUI opens and closes cleanly, and the process exits when the window closes.
6. Line endings intact: `.sh` still LF, still executable.

## Out of scope

- Cloud deployment, Docker, or Electron wrappers.
- Metadata providers (TVDB/TMDB/OMDb), artwork or NFO generation.
- Installing anything system-wide, or depending on a system FFmpeg.
- Merging the five applications into one binary, or extracting a shared library across them — the duplication is deliberate and keeps each application independently deployable.
- Auto-committing, pushing, or tagging releases.
