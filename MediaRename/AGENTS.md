# AGENTS.md - MediaRename

MediaRename batch-renames TV media inside Season folders: it injects `S##E##` codes derived from the folder name plus a leading episode number, or prepends a show-title prefix. Every run is journalled and reversible.

This file has two halves:
- **Part 1 - Using the MediaRename CLI** (top): how an agent invokes this app as a tool.
- **Part 2 - Developing MediaRename** (bottom): how an agent changes this code.

MediaRename is version **1.0**.

> **This is the only app in the suite that moves the user's files.** The others read media and write new output. A mistake here renames a library in place. Treat `--dry-run`, the collision guard, and the undo journal as load-bearing safety equipment, not conveniences.

---

# PART 1 - USING THE MediaRename CLI

## Step 0 - MANDATORY OS detection (before ANY command)

**Detect the host OS first. Do not guess, do not try both, do not mix families in one session.** Pick `.ps1`/`.bat` **or** `.sh` at the start and stay in it.

| Signal you can observe | OS | Deploy script | Launcher |
|---|---|---|---|
| `$env:OS` is `Windows_NT` | Windows | `.\deploy.ps1` | `.\app.bat` |
| Shell is PowerShell / `cmd.exe`; paths use `\` and a drive letter (`C:\...`) | Windows | `.\deploy.ps1` | `.\app.bat` |
| `venv\Scripts\python.exe` exists | Windows | `.\deploy.ps1` | `.\app.bat` |
| `MediaRename.lnk` exists in the project root | Windows | `.\deploy.ps1` | `.\app.bat` |
| `uname -s` prints `Linux` | Linux | `./deploy.sh` | `./app.sh` |
| Shell is bash/sh; paths use `/` and start at `/` | Linux | `./deploy.sh` | `./app.sh` |
| `venv/bin/python` exists | Linux | `./deploy.sh` | `./app.sh` |
| `MediaRename.desktop` exists in the project root | Linux | `./deploy.sh` | `./app.sh` |

One-line probes:

```
Windows (PowerShell):  if ($env:OS -eq "Windows_NT") { "windows" }
Linux (bash):          uname -s        # prints: Linux
```

**Wrong-OS invocations - these always fail, never attempt them:**

```
# WRONG on Windows - app.sh needs a POSIX shell
./app.sh scan "C:\Media\ShowName"

# WRONG on Windows - deploy.sh is a bash script
bash deploy.sh

# WRONG on Linux - app.bat is a Windows batch file
./app.bat scan /home/user/media/ShowName

# WRONG on Linux - deploy.ps1 uses Windows COM to build the .lnk
pwsh ./deploy.ps1

# WRONG anywhere - bypasses the launcher's env contract and preflight
python scripts\app.py rename "C:\Media\ShowName"        # Windows
python scripts/app.py rename /home/user/media/ShowName  # Linux
```

## Preflight - is the app deployed?

Run the check for **your** OS. If anything is missing, run that same OS's deploy script and re-check.

| Must exist | Windows | Linux |
|---|---|---|
| Python venv | `venv\Scripts\python.exe` + `venv\Scripts\pythonw.exe` | `venv/bin/python` |
| Branding assets (launchers hard-fail without both) | `images\icon.ico`, `images\icon.png` | `images/icon.ico`, `images/icon.png` |
| Branded double-click entry | `MediaRename.lnk` | `MediaRename.desktop` |
| Undo journal directory | `data\operations\` | `data/operations/` |

```powershell
# Windows preflight
Test-Path .\venv\Scripts\python.exe, .\images\icon.ico, .\images\icon.png, .\MediaRename.lnk
.\deploy.ps1        # if any returned False
```

```bash
# Linux preflight
ls venv/bin/python images/icon.ico images/icon.png MediaRename.desktop
chmod +x deploy.sh app.sh && ./deploy.sh        # if any are missing
```

Fastest functional check:

```
Windows:  .\app.bat --help
Linux:    ./app.sh --help
```

## Command reference

Invoke as `app.bat <command>` (Windows) or `./app.sh <command>` (Linux). **Routing: no arguments or `--gui` opens the GUI; any other argument goes to the CLI.** An agent must therefore always pass a subcommand — a bare call opens a window and returns immediately.

| Command | Flags | Returns |
|---|---|---|
| `scan <path>` | `--preview-limit N` (default 40) | Read-only. Prints a scan summary, detected schemas, and a from/to preview table. **Changes nothing.** |
| `rename <path>` | `--yes`/`-y`, `--dry-run`, `--preview-limit N` | Injects `S##E##`. Without `--yes` it prompts interactively — **agents must always pass `--yes`**. `--dry-run` prints the plan and exits without touching disk. |
| `prefix <path>` | `--text`/`-t TEXT` (**required**), `--yes`/`-y`, `--dry-run`, `--preview-limit N` | Prepends `TEXT ` (one trailing space added automatically) to each filename. |
| `undo [OPERATION_ID]` | `--yes`/`-y` | Reverses an operation from its manifest. With no ID, uses the latest not-yet-undone operation. **Agents must pass `--yes`**. |
| `history` | - | Lists recorded operations: ID, UTC timestamp, file count, undone flag, root. |
| `--help` | - | Usage. Also `<command> --help`. |

`<path>` accepts a local path, a `file://` URI, a percent-encoded path, or (**Linux only**) an `smb://` URI resolved through a mounted GVFS share. On Windows pass a UNC path (`\\server\share\...`) instead — `smb://` raises a clear error there.

### What it recognises

- **Season number comes only from the folder name**: `Season 1`, `Series 02`, `S 3`, or a bare numeric folder.
- **Episode number comes only from a leading number in the filename**, first match wins: `1. Title`, `2 - Title`, `3x Title`, `Ep4 Title`, `E5 - Title`, `6_Title`.
- Files already starting with `S##E##` are **skipped**. There is no `--force` to re-code them.
- Only these extensions are considered: `.mp4 .mkv .avi .mov .m4v .wmv .flv .webm .ts .m2ts`.
- Traversal is exactly **two levels** — `<root>/<Season N>/<file>`. Files in the root itself, and any deeper nesting, are ignored.

## Output contracts

| Contract | Detail |
|---|---|
| Exit 0 | Success, or `--dry-run` completed |
| Exit 1 | Nothing to do: path missing, no Season folders, no matching filenames, no operations to undo |
| Exit 2 | **Collisions detected — nothing was renamed.** Also Typer's usage error for an unknown command |
| Journal | Every applied run writes `data/operations/op_<ID>.json`, flushed **after each file**, so an interrupted batch is still fully undoable. `"complete": false` marks a batch that died mid-run |
| Run history | Appended to `logs/operations.md`. **`logs/changelog.md` is the curated human changelog and is never machine-written** |
| Per-run log | `logs/mediarename_<ID>.log` |
| stdout | Rich-formatted tables and panels. **Not JSON.** See the divergence note below |

> **Know this before scripting against it.** MediaRename emits no `<App> CLI v1.0` banner, no `--json` mode, and no `PROGRESS <index> <percent>` stream. Its stdout is Rich-rendered boxes and colour intended for humans. Parse it only defensively, or drive the engine directly by importing `scripts/app.py` (see Part 2).

## Recipes

**Preview before touching anything (always do this first).**

```powershell
# Windows
.\app.bat scan "C:\Media\ShowName"
```

```bash
# Linux
./app.sh scan "/home/user/media/ShowName"
```

**Dry-run the exact rename that would be applied.**

```powershell
.\app.bat rename "C:\Media\ShowName" --dry-run
```

```bash
./app.sh rename "/home/user/media/ShowName" --dry-run
```

**Apply non-interactively (the agent form - `--yes` is required or it blocks on a prompt).**

```powershell
.\app.bat rename "C:\Media\ShowName" --yes
```

```bash
./app.sh rename "/home/user/media/ShowName" --yes
```

**Add a show-title prefix.**

```powershell
.\app.bat prefix "C:\Media\ShowName" --text "ShowName" --yes
```

```bash
./app.sh prefix "/home/user/media/ShowName" --text "ShowName" --yes
```

**Reverse the last run.**

```powershell
.\app.bat history
.\app.bat undo 20260729_060234 --yes
```

```bash
./app.sh history
./app.sh undo 20260729_060234 --yes
```

## CLI failure modes

| Symptom | Cause | Fix |
|---|---|---|
| `ERROR: images\icon.ico is missing` and exit 1 | Launchers hard-require both branding assets | Put `icon.ico` + `icon.png` in `images/`, re-run deploy |
| `ERROR: Python venv is missing or incomplete` | Not deployed, or deployed for the other OS | Run the deploy script for **this** OS |
| A GUI window opens instead of running headless | You passed no arguments, or only `--gui` | Always pass a subcommand |
| The command hangs with no output | `rename`/`prefix`/`undo` without `--yes` is waiting on an interactive confirm | Pass `--yes` |
| Exit 2 and nothing renamed | Collisions: two files map to one target, or the target already exists | Resolve the conflicts; there is no partial-apply or auto-suffix |
| Exit 1, "No Season/Series subdirectories detected" | Layout is not `<root>/<Season N>/<file>` | Point at the show root, not the library root or a season folder |
| Exit 1, "Nothing to rename" | Filenames lack a recognised leading episode number, or already have `S##E##` | Check `scan` output; already-coded files are skipped by design |
| `smb://` fails on Windows | GVFS resolution is Linux-only | Use a UNC path `\\server\share\...` |
| Subtitles left behind with old names | Only the 10 video extensions are renamed | Known gap - rename sidecars manually for now |

---

# PART 2 - DEVELOPING MediaRename

## Project purpose and scope

100% offline, metadata-free bulk renamer. **No network calls, no online metadata lookups, no API keys, no cache.** `urllib.parse` is imported purely as a string decoder for `file://` / `smb://` / percent-encoded paths. Episode titles are whatever text already existed in the filename. Keep it that way unless the user explicitly asks for a metadata provider.

## Architecture map

| File | One line |
|---|---|
| `scripts/app.py` | The engine **and** the Typer CLI. Parsing rules, scan, collision detection, `apply_renames`, `undo_operation`, journal I/O. Imported by the GUI as `engine` |
| `gui/app_window.py` | Tk GUI: preview `Treeview` with per-row opt-out, mode selector, progress, activity log, undo dialog |
| `app.bat` / `app.sh` | OS launchers: preflight, env contract, route no-args/`--gui` to the GUI and anything else to the CLI |
| `deploy.ps1` / `deploy.sh` | One-shot setup: venv, requirements, runtime dirs, Tk verification, CLI verification, branded `.lnk` / `.desktop`, icon-cache refresh |
| `scripts/verify_tk.py` | Deploy-time proof the venv can build a real Tk window (importing tkinter is not enough) |
| `packaging/mediarename.desktop.in` | `@ROOT@` template `deploy.sh` renders into `MediaRename.desktop` |
| `data/operations/op_*.json` | Undo manifests - the only thing standing between a bad run and a lost library |
| `logs/operations.md` | Machine-appended run history |
| `logs/changelog.md` | **Curated human changelog. Never machine-written.** |

## Platform rules

- All runtime dependencies live in `./venv`. **Never** system-global, never a user-site install.
- Deploy drives pip through the venv's **`python -m pip`** only — never `venv/bin/pip` or `venv\Scripts\pip.exe`. Those shims hard-code their creation path and fail silently once the project folder moves.
- `.sh` files stay **LF** and executable. `.bat`/`.ps1` may be CRLF.
- **Parity is mandatory**: any change to a launcher or deploy script lands in **both** the `.sh` and the `.ps1`/`.bat` counterpart in the same change set.
- `app.bat` forwards arguments with `%*` in every branch — never `%1..%9`, which silently caps at 9.
- Launcher diagnostics go to **stderr** (`echo ERROR: ... 1>&2`), never stdout.
- A venv cannot live under a path containing `:` on Linux (POSIX PATH separator). `deploy.sh` fails loudly with the fix rather than relocating the venv. There is no `.venv_path` indirection - it was removed deliberately.
- The GUI calls an `_ensure_tcl_env()` guard before constructing `Tk()`. Python 3.13 venvs on Windows do not inherit `TCL_LIBRARY`/`TK_LIBRARY`, so `import tkinter` succeeds but `Tk()` dies with "Can't find a usable init.tcl".
- `SetCurrentProcessExplicitAppUserModelID` runs at **module import**, before the first Tk window exists. Called later it has no effect and the taskbar shows the generic Python icon.

## Invariants - do not break

1. **One file-moving implementation.** The GUI must call `apply_renames()` / `undo_operation()` with `emit`/`progress` callbacks — never reimplement renaming. A second code path is how a renamer eats a library.
2. **The journal is flushed after every successful rename**, atomically (`.tmp` then `replace`). Never move it back to a single write at the end: a crash mid-batch would leave files renamed with no undo record.
3. **`complete: false`** marks an interrupted batch. Keep the field and keep it defaulted to `True` so older manifests still load.
4. **Collisions abort the whole batch** (exit 2). No partial apply, no auto-suffix, no overwrite. A second per-file guard re-checks at apply time.
5. **Files already carrying `S##E##` are skipped.** There is no force flag.
6. Nothing is renamed until the user confirms — CLI via `--yes` or a prompt, GUI via the Apply dialog.
7. **`logs/changelog.md` is never machine-appended.** Run history goes to `logs/operations.md`.
8. GUI threading: worker threads never touch Tk. Everything flows through a `queue.Queue` drained by an `after()` poll. Closing the window **joins** the worker rather than killing it.
9. Launchers refuse to start when the venv or either icon is missing.

## Agent workflow

1. **Detect the OS** (Part 1, Step 0) and lock in one launcher family for the session.
2. **Read the docs first**: this file, `README.md`, `logs/changelog.md`, `debug/troubleshooting.md`.
3. **Deploy before running** after any dependency or launcher change.
4. **Small, focused diffs.** Match the surrounding style; no drive-by refactors.
5. **Test against a throwaway library**, never real media. Build one with `touch`/`New-Item` under `Season 1/`.
6. **Log user-facing changes** to `logs/changelog.md`; add new failure modes to `debug/troubleshooting.md`.
7. **Never commit or push** unless the user explicitly asks.

## Documentation discipline

| File | Role |
|---|---|
| `README.md` | User-facing overview, deploy, GUI + CLI usage, both OSes |
| `logs/changelog.md` | Curated history of what shipped |
| `debug/troubleshooting.md` | Failure modes and fixes |
| `AGENTS.md` | This file |

## Testing checklist

After any engine, launcher or deploy change:

1. `.\deploy.ps1` (or `./deploy.sh`) completes with exit 0.
2. `app.bat --help` / `./app.sh --help` prints usage, exit 0.
3. Build a throwaway library with one file per recognised schema (`1. x`, `2 - x`, `3x x`, `Ep4 x`, `E5 - x`, `6_x`) plus one already-coded file and one non-media file.
4. `scan` lists exactly the expected renames, skips the coded file, ignores the non-media file.
5. `rename --dry-run` changes nothing on disk.
6. `rename --yes` applies, then `undo --yes` restores the original names exactly.
7. `prefix --text X --yes` applies, then `undo --yes` restores.
8. Interrupt a batch mid-run and confirm `data/operations/op_*.json` exists, has `complete: false`, lists exactly the renames that happened, and undoes cleanly.
9. Exit codes: missing path → 1, collision → 2, unknown command → 2.
10. Launch the GUI, scan, untick a row, apply, and confirm the unticked file was left alone.

## Out of scope

- Online metadata lookup, artwork, or NFO generation.
- Renaming anything but the 10 video extensions (subtitle sidecars are a known gap, not a feature to bolt on casually).
- Moving files between directories, or reorganising a library layout — this tool renames in place only.
- Recursive traversal deeper than `<root>/<Season N>/<file>`.
- Installing anything system-wide.
- Auto-committing, pushing, or tagging releases.
