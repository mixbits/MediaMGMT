# AGENTS.md - MediaShrink

MediaShrink compresses movie / media files to **1080P H.265 (HEVC) 10-bit + AC3 5.1**, shrinking disk footprint while preserving most perceived quality.

This file has two halves:
- **Part 1 - Using the MediaShrink CLI** (top): how an agent invokes this app as a tool.
- **Part 2 - Developing MediaShrink** (bottom): how an agent changes this code.

MediaShrink is version **1.0**.

---

# PART 1 - USING THE MediaShrink CLI

## Step 0 - MANDATORY OS detection (before ANY command)

Detect the OS **first**. Never guess, never try both families, never mix them in one session.

| Signal you can observe | OS | Deploy script | Launcher to call |
|---|---|---|---|
| `$env:OS` is `Windows_NT` | Windows | `.\deploy.ps1` | `app.bat` |
| Shell is PowerShell / `cmd.exe`; paths use `\` and drive letters (`C:\...`) | Windows | `.\deploy.ps1` | `app.bat` |
| `venv\Scripts\python.exe` exists | Windows | `.\deploy.ps1` | `app.bat` |
| `MediaShrink.lnk` exists in the project root | Windows | `.\deploy.ps1` | `app.bat` |
| `uname -s` prints `Linux` | Linux | `./deploy.sh` | `./app.sh` |
| Shell is bash/sh; paths use `/` and start at `/` | Linux | `./deploy.sh` | `./app.sh` |
| `venv/bin/python` exists | Linux | `./deploy.sh` | `./app.sh` |
| `MediaShrink.desktop` exists in the project root | Linux | `./deploy.sh` | `./app.sh` |

One-liner probes:

```
Windows (PowerShell):  if ($env:OS -eq "Windows_NT") { "windows" }
Linux (bash):          uname -s      # prints: Linux
```

**Wrong-OS examples - these always fail, do not try them:**

```
# WRONG on Windows - there is no ./app.sh interpreter on cmd/PowerShell
./app.sh probe "C:\Media\Movie.mkv"

# WRONG on Windows - deploy.sh is a bash script
bash deploy.sh

# WRONG on Linux - app.bat is a Windows batch file
./app.bat probe /media/movie.mkv

# WRONG on Linux - deploy.ps1 is PowerShell / Windows-only COM shortcut code
pwsh ./deploy.ps1

# WRONG anywhere - never call the engine directly; the launcher sets the env contract
python cli/index.py shrink movie.mkv
```

**Rule:** pick ONE family (`.ps1` + `.bat`, or `.sh`) at the start of the session and stay in it. Mixing families produces launchers pointed at the wrong Python tree and a venv that deploy will rebuild.

## Preflight - is the app deployed?

Run the check for your OS. If any line is missing, run the deploy script for **that same OS** and re-check.

| Must exist | Windows path | Linux path |
|---|---|---|
| Python venv | `venv\Scripts\python.exe` and `venv\Scripts\pythonw.exe` | `venv/bin/python` |
| Node modules (ffmpeg/ffprobe statics) | `node_modules\ffmpeg-static\` | `node_modules/ffmpeg-static/` |
| Branding assets (`app.bat` hard-requires both) | `images\icon.ico`, `images\icon.png` | `images/icon.png` (+ `icon.ico`) |
| Branded double-click entry | `MediaShrink.lnk` | `MediaShrink.desktop` |
| Output folder | `output\` | `output/` |

```powershell
# Windows preflight
Test-Path .\venv\Scripts\python.exe, .\node_modules\ffmpeg-static, .\images\icon.ico, .\MediaShrink.lnk
.\deploy.ps1        # if any returned False
```

```bash
# Linux preflight
ls venv/bin/python node_modules/ffmpeg-static images/icon.png MediaShrink.desktop
chmod +x deploy.sh app.sh && ./deploy.sh        # if any are missing
```

Fastest functional check (also proves ffmpeg/ffprobe resolve):

```
Windows:  .\app.bat paths --json
Linux:    ./app.sh paths --json
```

## Command reference

Invoke as `app.bat <command>` (Windows) or `./app.sh <command>` (Linux). Routing: **no args** or `--gui` launches the GUI; **any other argument** routes to the Python CLI (`cli/index.py`).

| Command | Flags | Returns |
|---|---|---|
| `app.bat` / `./app.sh` | (none) | Launches the GUI. Windows uses a hidden `wscript` shim + `pythonw.exe` (no console); Linux detaches from the TTY via `setsid`/`nohup`. |
| `app.bat --gui` / `./app.sh --gui` | - | Same GUI. Explicit form. |
| `shrink <file\|dir>` | `--level 0-100` (default 50), `--out-dir DIR`, `--preset P` (default `medium`) | Headless encode. Prints target/level/output/file-count, then per file `[i/N] name`, `PROGRESS <i> <pct>` lines, and `OK <abs-output-path>  (<size>)`. A **directory queues every video inside it** (sorted). Exit 0 if all succeeded, 1 if any failed. |
| `estimate <file>` | `--level 0-100` (default 50), `--json` | Approximate output size for that level. Human form prints file / level / CRF / source size / estimate. `--json` prints one object: `path, level, crf, quality, sourceBytes, estimatedBytes, estimatedRatio, approximate`. |
| `probe <file>` | `--json` | Media summary (resolution, video codec, fps, audio codec + channels, duration, size). `--json` prints one object: `path, durationSec, width, height, fps, sizeBytes, audioChannels, videoCodec, audioCodec`. |
| `paths` | `--json` | Resolved absolute `ffmpeg` and `ffprobe` paths from `node_modules`. `--json` prints `{"ffmpeg": "...", "ffprobe": "..."}`. |
| `help` (also `-h`, `--help`) | - | Banner + usage text. Exit 0. |

Notes on flags:

- `--json` is **per-subcommand** here (valid on `estimate`, `probe`, `paths`). **`shrink` has no `--json`** - parse its stdout lines instead.
- `--level` is the compression slider only: `0` = least compressed (CRF 16), `100` = most compressed (CRF 32), default `50` (CRF 24). **Resolution, codec, bit depth, and 5.1 audio never change - only CRF moves.**
- `--level` outside `0..100` is rejected before any work: `ERROR: --level must be between 0 and 100 (got N)`, exit 1.
- `--preset P` is the x265 speed preset passed straight to FFmpeg (`ultrafast`..`placebo`); it does not change the encode target.
- `--cli` and `--no-gui` are stripped from argv before parsing. Passing only `--cli` therefore prints the help text.
- Encoding always targets **1080P HEVC 10-bit + AC3 5.1 640k 6ch**, fitted inside 1920x1080 with **no upscale**.
- Output naming: `<stem>.1080p.hevc10.ac3.mkv` into `./output/` (or `--out-dir`). Collisions get `.2`, `.3`, ... before `.mkv`.
- Accepted source extensions: `.mkv .mp4 .m4v .mov .avi .wmv .webm .ts .m2ts`.
- **Both launchers `cd` to the project root first**, so relative paths resolve against the project root, not your shell's cwd. **Always pass absolute paths.**

## Output contracts

Do not depend on anything outside these. `PROGRESS` is emitted only by the
**streaming** `shrink` command.

| Contract | Detail |
|---|---|
| Banner | Exactly one line, `MediaShrink CLI v1.0`, printed **at most once** on stdout. Suppressed in `--json` modes and on errors raised before the command body (e.g. a missing file, an out-of-range `--level`). It **is** printed on the unknown-command path, before the `ERROR:` line goes to stderr. Never parse stdout assuming the banner is absent - skip a leading `MediaShrink CLI ` line if present. |
| JSON purity | `paths --json`, `probe --json`, `estimate --json` print **pure JSON on stdout and nothing else**. Every human-readable note goes to stderr. Safe to pipe straight into a parser. |
| PROGRESS | `shrink` emits `PROGRESS <fileIndex> <percent>` on **stdout**, one line per whole percent. `fileIndex` is 1-based within the batch; `percent` is `0`..`100`. Format is a GUI + agent contract - never reformat it. |
| Per-file result | stdout `OK <absolute-output-path>  (<human size>)` on success; stderr `FAILED <name>: <reason>` on failure. Batch summary on stdout: `Finished: <n> ok, <n> failed`. |
| ffmpeg chatter | Encode log lines are written to **stderr** (indented), never stdout. |
| Exit codes | `0` = success. Non-zero = failure. `shrink` returns `1` if **any** file failed, but the batch still continues through the remaining files. |
| Errors | Prefixed `ERROR: ` on stderr. **Exception:** argparse-level mistakes (missing positional, unknown flag) print a bare `usage: ...` / `error: ...` block on stderr with no `ERROR: ` prefix - still exit 1. |
| stdout buffering | `cli/index.py` forces line buffering so redirected stdout stays ordered and PROGRESS arrives live. |

## Recipes

### 1. Verify the toolchain (JSON)

```powershell
# Windows
cd C:\Users\you\MediaShrink
.\app.bat paths --json
```

```bash
# Linux
cd /path/to/MediaShrink
./app.sh paths --json
```

Expected: one JSON object with absolute `ffmpeg` / `ffprobe` paths inside `node_modules`. Anything else means deploy has not run for this OS.

### 2. Inspect a source and size it before committing to an encode (JSON)

```powershell
# Windows
.\app.bat probe "C:\Media\Movie.mkv" --json
.\app.bat estimate "C:\Media\Movie.mkv" --level 60 --json
```

```bash
# Linux
./app.sh probe "/home/user/media/Movie.mkv" --json
./app.sh estimate "/home/user/media/Movie.mkv" --level 60 --json
```

Read `estimatedBytes` / `estimatedRatio` from the estimate object. `approximate` is always `true` - it is a heuristic, not a guarantee.

### 3. End-to-end: probe, estimate, encode one file, confirm the output

```powershell
# Windows
$src = "C:\Media\Movie.mkv"
$out = "C:\Media\out"
.\app.bat probe $src --json
.\app.bat estimate $src --level 55 --json
.\app.bat shrink $src --level 55 --out-dir $out
if ($LASTEXITCODE -eq 0) { Get-ChildItem $out -Filter "*.1080p.hevc10.ac3.mkv" | Select-Object Name,Length }
```

```bash
# Linux
src="/home/user/media/Movie.mkv"
out="/home/user/media/out"
./app.sh probe "$src" --json
./app.sh estimate "$src" --level 55 --json
./app.sh shrink "$src" --level 55 --out-dir "$out"
if [ $? -eq 0 ]; then ls -l "$out"/*.1080p.hevc10.ac3.mkv; fi
```

Track progress by reading stdout lines matching `PROGRESS 1 <pct>`; the final path is on the `OK ` line.

### 4. Batch a whole folder and detect partial failure

```powershell
# Windows
.\app.bat shrink "C:\Media" --level 50 --out-dir "C:\Media\out" > shrink.log 2> shrink.err
Write-Output "exit=$LASTEXITCODE"
Select-String -Path shrink.log -Pattern '^(OK |Finished:)'
Select-String -Path shrink.err -Pattern '^FAILED '
```

```bash
# Linux
./app.sh shrink "/home/user/media" --level 50 --out-dir "/home/user/media/out" > shrink.log 2> shrink.err
echo "exit=$?"
grep -E '^(OK |Finished:)' shrink.log
grep '^FAILED ' shrink.err
```

Exit `1` means at least one file failed - the rest still encoded. Reconcile `OK` lines against the input count.

### 5. Quality sweep without encoding anything

```powershell
# Windows
foreach ($lvl in 0,25,50,75,100) { .\app.bat estimate "C:\Media\Movie.mkv" --level $lvl --json }
```

```bash
# Linux
for lvl in 0 25 50 75 100; do ./app.sh estimate "/home/user/media/Movie.mkv" --level $lvl --json; done
```

## CLI failure modes

| Symptom (verbatim) | Cause | Fix |
|---|---|---|
| `ERROR: Python venv is missing or incomplete. Run .\deploy.ps1 first.` (Windows) / `MediaShrink: Run ./deploy.sh first to create the virtual environment.` (Linux) | App not deployed for this OS, or a venv carried over from the other OS. | Run the deploy script for the **current** OS. It rebuilds a wrong-platform venv automatically. |
| `ERROR: images\icon.ico is missing - required branding asset.` (exit 1, before any command runs) | `app.bat` preflights branding assets for **every** invocation, CLI included. | Restore `images/icon.ico` + `images/icon.png`, then re-run `.\deploy.ps1`. Do not bypass by calling `cli/index.py` directly. |
| `ERROR: unknown command "..."` + usage text, exit 1 | Typo, or an invented command. | Only `shrink`, `estimate`, `probe`, `paths`, `help` exist. |
| `ERROR: File not found: <absolute path>` | Relative path resolved against the **project root** (the launchers `cd` there), or the file really is missing. | Always pass an absolute path. |
| `ERROR: No video files found at: <path>` + supported-extension list | Directory contains no videos, or the extension is not in `.mkv .mp4 .m4v .mov .avi .wmv .webm .ts .m2ts`. | Point at a real video file or a folder that contains one. |
| `ERROR: --level must be between 0 and 100 (got N)` | `--level` out of range. | Clamp to `0..100`. It is a slider, not a CRF value. |
| `usage: estimate [--level LEVEL] [--json] file` / `error: the following arguments are required: file` (no `ERROR: ` prefix) | argparse rejected the arguments. | Supply the missing positional; still exit 1, so check the code, not just the prefix. |
| `ERROR: Failed to resolve FFmpeg binaries via Node.js` or `FFmpeg binaries reported by Node were not found on disk` | `node` is not on PATH, or `node_modules/` is missing/partial. `paths` resolution shells out to `node scripts/resolve_bins.js`. | Install Node LTS, re-run deploy, then confirm with `paths --json`. |
| `FAILED <name>: FFmpeg failed:` + last stderr lines | Corrupt source, no video stream, disk full, or an invalid output path. | Read the appended FFmpeg lines; verify with `probe`. Batch continues; overall exit is 1. |
| No `PROGRESS` lines and the encode never finishes | Regression of the fixed stderr-drain deadlock in `scripts/compressor.py`. | Do not work around it in the CLI - restore the stderr drain thread. See `debug/troubleshooting.md`. |

---

# PART 2 - DEVELOPING MediaShrink

## Project purpose and scope

- **Purpose:** compress movie / media files to **1080P H.265 (HEVC) 10-bit 5.1**, shrinking disk footprint while preserving most perceived quality.
- **Platforms:** **Windows** and **Linux**, cross-compatible. Portable paths, dual launchers (`deploy.ps1` / `app.bat`; `deploy.sh` / `app.sh`). Do **not** add macOS packaging unless explicitly requested.
- **Stack:** Python (Tkinter GUI, orchestration, CLI, encode engine) + Node.js (FFmpeg/FFprobe static binaries resolved from npm). One-shot deploy per OS.
- **Surfaces:** a branded desktop GUI and a headless CLI for agents. Both drive the same engine (`scripts/compressor.py`).
- Product features to keep: compression slider (least -> most), pre-encode GB size estimate, progress bar and activity log, single-file or whole-folder queue, cancel, open-output-folder.

## Architecture map

| File / folder | Role |
|---|---|
| `cli/index.py` | The CLI (Python). Banner, argparse surface, JSON emitters, `PROGRESS` lines, exit codes. Adds `scripts/` to `sys.path` and imports `compressor`. |
| `scripts/app.py` | GUI entry point: Tkinter GUI + job orchestration; sets AppUserModelID `mediashrink.app.1.0`, loads icons from `images/`. `SCRIPTS_DIR` is its own folder and `ROOT` is `SCRIPTS_DIR.parent`, so `output/`, `logs/`, `images/` and `node_modules/` still resolve at the project root. Imports `compressor` from its own directory. |
| `scripts/compressor.py` | Encode engine: `BinaryResolver`, `probe_media`, `slider_to_crf`, `estimate_output_bytes`, `default_output_path`, `EncodeJob` (the FFmpeg pipeline + stderr drain thread). The GUI (`scripts/app.py`, same directory) and the CLI (`cli/index.py`, via `sys.path`) both import this one module - there is no second engine. |
| `scripts/resolve_bins.js` | Node helper; prints the ffmpeg path then the ffprobe path, one per line. |
| `scripts/check_estimates.py` | Offline spot-check of the size estimator against known encodes. |
| `app.bat` | Windows launcher. Preflights venv/node_modules/icons, exports `MEDIASHRINK_*` env, routes no-args/`--gui` to the hidden GUI and everything else to `venv\Scripts\python.exe cli\index.py %*`. |
| `app.sh` | Linux launcher. Same routing to `venv/bin/python cli/index.py "$@"`; GUI path detaches from the TTY. |
| `deploy.ps1` | Windows one-shot deploy; creates/repairs `venv\`, installs `requirements.txt` + `node_modules\`, verifies binaries, ensures folders, writes `MediaShrink.lnk`. |
| `deploy.sh` | Linux one-shot deploy; same steps, plus `chmod +x` on launchers and renders `MediaShrink.desktop`. |
| `packaging/mediashrink.desktop.in` | Desktop-entry template; `deploy.sh` substitutes `@ROOT@` and also copies the result to `packaging/mediashrink.desktop`. |
| `MediaShrink.lnk` | Generated Windows double-click entry -> `venv\Scripts\pythonw.exe scripts\app.py`, icon `images\icon.ico`. |
| `MediaShrink.desktop` | Generated Linux double-click entry -> `app.sh`, icon `images/icon.png`, `Terminal=false`. |
| `images/` | The **only** icon location: `icon.ico`, `icon.png` (window, taskbar, README, shortcuts). |
| `media/` | Local source media for testing (created by deploy). |
| `output/` | Default encode destination (created by deploy). |
| `screenshots/` | README GUI screenshots. |
| `README.md` | User-facing overview, deploy, GUI use, CLI use, layout. |
| `AGENTS.md` | This file. |
| `logs/changelog.md` | Dated history of completed work. |
| `debug/troubleshooting.md` | Known issues, diagnostics, fixes. |
| `requirements.txt` / `package.json` | Python and Node dependency manifests (project-local installs only). |

## Platform rules

1. **Parity is mandatory.** Any change to a launcher or deploy script lands in **both** the `.sh` and the `.ps1`/`.bat` counterpart **in the same change set**. Never fix one side only.
2. **Line endings / permissions.** `.sh` files stay **LF**-ended and **executable** (`deploy.sh` re-applies `chmod +x` to `app.sh` and `deploy.sh`). `.ps1` / `.bat` may be CRLF.
3. **Project-local dependencies only.** Python from `./venv/`, Node + FFmpeg/FFprobe from `./node_modules/`. Never a system-global package, never a system `ffmpeg`.
4. **Drive pip via the venv's `python -m pip` only.** Never `venv/Scripts/pip.exe` or `venv/bin/pip` - those shims hard-code their creation path and break when the project moves.
5. **Deploy repairs wrong-platform venvs.** A `venv/bin/` tree on Windows, a `venv/Scripts/` tree on Linux, a `pyvenv.cfg` pointing at a Windows Python, or a venv without pip must all be detected and rebuilt (Linux bootstraps pip via `ensurepip`).
6. **Both branded entry points store absolute paths.** Moving or renaming the project folder orphans them; the fix is always "re-run the OS-appropriate deploy script", never hand-editing the shortcut.
7. Show **both** the Windows and Linux form whenever documenting a command. ASCII only inside code blocks so `cmd.exe` renders them.

## Invariants - do not break

1. **Encode target is non-negotiable: 1080P + H.265 (HEVC) + 10-bit + AC3 5.1.** libx265 Main10, `yuv420p10le`, fitted inside 1920x1080 with **no upscale** (`force_original_aspect_ratio=decrease`, `force_divisible_by=2`), AC3 640 kbps 6ch. Only **CRF** varies (slider 0 -> CRF 16, slider 100 -> CRF 32). Resolution, codec family, bit depth, and the 5.1 layout must never be abandoned by default.
2. **Drain FFmpeg stderr on a side thread.** `EncodeJob.run()` reads progress from `pipe:1` while a daemon thread consumes stderr. Removing that thread refills the OS pipe buffer and deadlocks the encode at "Starting...". This is a **fixed bug - do not regress it.**
3. **CLI output contracts are frozen** (see Part 1, "Output contracts"): pure JSON on stdout in `--json` modes, `PROGRESS <index> <percent>` on stdout, `ERROR: ` on stderr, exit 0/non-zero, one-line banner `MediaShrink CLI v1.0` at most once.
4. **Launchers must not leave a lingering terminal as the primary UI.** Windows GUI goes through the hidden `wscript` shim + `pythonw.exe`; Linux `app.sh` re-execs detached via `setsid`/`nohup` when started from a TTY. Closing the Tkinter window must shut `scripts/app.py` and its backend down cleanly. CLI subcommands are the deliberate exception - they run in the caller's console.
5. **Launcher routing:** no args or `--gui` -> GUI; **any other argument** -> `cli/index.py`. Keep both launchers forwarding the *full* argv (`%*` on Windows - never `%2..%9`, which caps at 8; `"$@"` on Linux).
6. **Branded double-click entry points.** `.bat` files cannot carry a per-file Explorer icon (Windows draws every batch file from the global `batfile` association, `imageres.dll,-68`); `.sh` files have the same limitation in Linux file managers. That is **why** deploy generates `MediaShrink.lnk` (`IconLocation` -> `images\icon.ico`) and `MediaShrink.desktop` (`Icon=` -> `images/icon.png`, rendered from `packaging/mediashrink.desktop.in`). Deploy owns both files.
7. **Icons live only in `./images/`** (`icon.ico`, `icon.png`) for window / taskbar / README / shortcut / desktop entry. Do **not** recreate `./assets/` or duplicate icon trees.
8. **Do not recreate `app.exe`** or any EXE-launcher build script (`scripts/launcher.cs`, `scripts/build_launcher.ps1`). The branded `.lnk` replaced that approach and `deploy.ps1` still deletes a stray `app.exe`.
9. **Encode core stays at `scripts/compressor.py`.** `scripts/app.py` (its own directory) and `cli/index.py` both import it by putting `scripts/` on `sys.path`; deploy fails hard if the file is absent. There must be exactly one engine - the CLI must never grow its own FFmpeg command line.
10. **AppUserModelID is `mediashrink.app.1.0`.** Changing it breaks taskbar icon grouping and pinning.
11. Outputs default to `./output/`; the naming pattern is `<stem>.1080p.hevc10.ac3.mkv` with `.2`, `.3`, ... collision suffixes.

## Agent workflow

1. **Read the docs first:** this file, then `README.md`, `logs/changelog.md`, `debug/troubleshooting.md`. Do not re-derive behavior that is already written down.
2. **Detect the OS** (Part 1, Step 0) before running anything.
3. **Deploy before you run.** Run the OS-appropriate deploy script after pulling changes, after moving the project folder, or whenever the preflight table shows a gap. Verify with `paths --json`.
4. **Small, focused diffs.** Edit existing files instead of inventing parallel systems. No drive-by refactors unrelated to the request.
5. **Honor parity** on every launcher/deploy change (both families, same change set).
6. **Log the change:** append a dated entry to `logs/changelog.md`. Update `README.md` and `debug/troubleshooting.md` in the same change set whenever deploy or runtime behavior moves.
7. **Never commit unless the user asks.** Ask before any destructive git operation. Do not commit secrets, large media, or regenerated `venv/` / `node_modules/`.

## Documentation discipline

| File | Role |
|---|---|
| `README.md` | User-facing overview: deploy, GUI use, CLI / headless use, features, layout, screenshots |
| `AGENTS.md` | Agent contract: CLI usage (Part 1) + development rules (Part 2) |
| `logs/changelog.md` | Completed work history, newest entry at the top, `## YYYY-MM-DD - <title>` |
| `debug/troubleshooting.md` | Known issues, diagnostics, fix steps - append, never delete history |

A change to the CLI surface must update: `cli/index.py` usage text, the Part 1 command reference here, the README CLI section, and `logs/changelog.md`.

## Testing checklist

Run the checks for the OS you are on. Never claim a result you did not actually observe, and never claim validation on hardware you did not run on.

**Deploy**
- [ ] `.\deploy.ps1` (Windows) / `./deploy.sh` (Linux) completes and prints the ready message
- [ ] `venv/` created or repaired; pip driven via the venv's `python -m pip`
- [ ] `node_modules/` installed; `node scripts/resolve_bins.js` prints two existing absolute paths
- [ ] `media/`, `output/`, `logs/`, `debug/`, `images/`, `packaging/` all exist
- [ ] `MediaShrink.lnk` (Windows) / `MediaShrink.desktop` (Linux) regenerated and pointing at the current absolute path

**GUI**
- [ ] Branded double-click entry launches with the app icon and **no** console/terminal window
- [ ] Window + taskbar icons come from `images/`
- [ ] Compression slider moves the CRF and refreshes the GB estimate
- [ ] Progress bar and % advance during a real encode (stderr-drain regression check)
- [ ] Cancel stops FFmpeg and removes the partial output
- [ ] Closing the window exits `scripts/app.py` cleanly

**CLI**
- [ ] `help` prints the banner + usage, exit 0
- [ ] `paths --json` prints pure JSON, exit 0
- [ ] `probe <file> --json` and `estimate <file> --level N --json` print pure JSON, exit 0
- [ ] Unknown command prints `ERROR: ...` on stderr, exit 1
- [ ] `--level 150` is rejected with `ERROR: --level must be between 0 and 100`, exit 1
- [ ] `shrink <file>` emits `PROGRESS <1> <pct>` lines and an `OK <path>` line; output is `<stem>.1080p.hevc10.ac3.mkv`
- [ ] `shrink <dir>` queues every video in the folder and continues past a failure; exit 1 when any file failed
- [ ] No args / `--gui` still opens the GUI on both launchers

**Output quality**
- [ ] Result plays back as 1080p-or-smaller HEVC Main10 with AC3 5.1
- [ ] Final size is in the neighborhood of the pre-encode estimate (estimates are approximate)

## Out of scope

- macOS packaging or launchers, unless explicitly requested.
- Rebuilding `app.exe` or any EXE/launcher compilation step.
- An `assets/` icon tree, or icons anywhere other than `images/`.
- Changing the encode target away from 1080P / HEVC / 10-bit / 5.1 by default (hardware-encode paths stay a backlog item and must preserve 10-bit + 5.1 where supported).
- System-global Python, Node, or FFmpeg installs; anything outside `./venv/` and `./node_modules/`.
- A second encode implementation inside `cli/index.py` or `scripts/app.py`.
- Committing secrets, large media binaries, or regenerated `venv/` / `node_modules/`.
- Git commits, pushes, or destructive git operations that the user did not ask for.
