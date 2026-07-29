# AGENTS.md - MediaRemux

MediaRemux converts video files into a different container **losslessly** - the video and audio bitstreams are stream-copied bit-for-bit (`ffmpeg -c copy`), never re-encoded - from a branded Tk GUI or a headless CLI.

This file has two halves:
- **Part 1 - Using the MediaRemux CLI** (top): how an agent invokes this app as a tool.
- **Part 2 - Developing MediaRemux** (bottom): how an agent changes this code.

MediaRemux is version **1.0** (CLI banner `MediaRemux CLI v1.0`, `gui/remux_engine.py` `VERSION = "1.0"`).

Its engine and CLI are **Python**, while FFmpeg comes from the npm packages `ffmpeg-static` + `ffprobe-static` - `scripts/resolve_bins.js` bridges the two.

---

# PART 1 - USING THE MediaRemux CLI

## Step 0 - MANDATORY OS detection (before ANY command)

Detect the host OS FIRST, then use only that platform's script family. **Never mix `.ps1`/`.bat` with `.sh` in one session.**

| Signal (any one is enough) | OS | Deploy script | Launcher |
| -------------------------- | -- | ------------- | -------- |
| `$env:OS` == `Windows_NT`; `echo %OS%` == `Windows_NT`; PowerShell/cmd prompt; paths like `C:\Media\...`; agent platform `win32` | **Windows** | `.\deploy.ps1` | `.\app.bat <args>` |
| `uname -s` == `Linux` (including headless use over SSH); paths like `/home/user/...`; agent platform `linux` | **Linux** | `./deploy.sh` | `./app.sh <args>` |
| `uname -s` == `Darwin`; agent platform `darwin` | **macOS** | `./deploy.sh` | `./app.sh <args>` |

Probe once if unsure - `uname -s` in a POSIX shell, `$env:OS` in PowerShell - then stay in that family for the rest of the session.

Wrong-OS examples - never do these:

```
./deploy.sh                          # WRONG on native Windows
./app.sh remux "C:\Media"            # WRONG on native Windows
.\deploy.ps1                         # WRONG on Linux
app.bat plan /home/user/media/a.mkv  # WRONG on Linux
python cli/index.py remux ...        # AVOID: bypasses launcher preflight + env contract
venv\Scripts\pip.exe install ...     # WRONG anywhere: deploy uses `python -m pip`
venv/bin/pip install ...             # WRONG anywhere: pip shims hard-code their creation path
```

Always go through the launcher (`app.bat` / `app.sh`). It validates the bundled binaries, the venv and both icons, exports the `MEDIAREMUX_*` environment contract, creates `logs/`, and routes to `cli/index.py` inside `./venv`.

## Preflight - is the app deployed?

The app is deployed when ALL of these exist in the project root:

| Path | Why it must exist |
| ---- | ----------------- |
| `node_modules/ffmpeg-static/` | The remux engine (npm); the launcher hard-fails without it |
| `node_modules/ffprobe-static/` | Probing and planning (npm), resolved via `scripts/resolve_bins.js` |
| `venv/Scripts/python.exe` (Windows) or `venv/bin/python` (Unix) | The CLI itself runs in this venv - **required even for headless use** |
| `venv/Scripts/pythonw.exe` (Windows) | GUI only - console-less launch |
| `images/icon.ico` AND `images/icon.png` | Required branding assets; BOTH launchers refuse to start if either is missing |
| `MediaRemux.lnk` (Windows) or `MediaRemux.desktop` (Linux) | Branded double-click entry created by deploy; optional for CLI work |

One-command health check (this also proves the bundled binaries execute on this host):

```
:: Windows
.\app.bat paths --json

# Linux / macOS
./app.sh paths --json
```

Expected: a single line of pure JSON with two absolute paths, exit 0.

```
{"ffmpeg": "C:\\Users\\you\\AppData\\Local\\mediaremux\\ffmpeg.exe", "ffprobe": "..."}
```

If anything is missing, run the deploy script **for this OS** - `.\deploy.ps1` on Windows, `./deploy.sh` on Linux/macOS. Deploy is idempotent: create `logs/ debug/`, run `npm install` to fetch ffmpeg + ffprobe into `./node_modules`, create/repair `./venv` and `pip install -r requirements.txt` through the venv's `python -m pip`, verify `cli/index.py help` runs, and regenerate the branded shortcut (`MediaRemux.lnk` / `MediaRemux.desktop`).

Prerequisites deploy does NOT install: a base **Python 3** that can already `import tkinter`. `tkinter` is stdlib and is not pip-installable; the base interpreter must ship Tcl/Tk (Windows: official python.org installer; Debian/Ubuntu: the `python3-tk` OS package).

Moving the project folder orphans `MediaRemux.lnk` / `MediaRemux.desktop` (both store absolute paths). Fix: re-run the OS-appropriate deploy script.

## Command reference

Everything below is routed by `app.bat` / `app.sh`. **No arguments or `--gui` launches the GUI; any other argument goes to `cli/index.py`.**

| Command | Flags | What it does / returns |
| ------- | ----- | ---------------------- |
| `app.bat` / `./app.sh` | (none) | Launches the **GUI**. Windows detaches through a throwaway VBS shim + `pythonw.exe`; Linux detaches with `setsid`/`nohup`. Agents: never call with zero args. |
| `app.bat --gui` / `./app.sh --gui` | - | Same as above, explicit. |
| `... remux <file\|dir>` | `--to auto\|mp4\|mkv\|avi`, `--out-dir DIR`, `--no-recursive`, `--allow-reencode`, `--overwrite`, `--dry-run` | Remuxes one file, or every supported media file found under a directory. Prints a header block, then per file `[i/N] name`, `PROGRESS`, and an `OK`/`SKIP` line, then a `Finished:` tally. **No `--json` mode** - parse stdout. |
| `... plan <file>` | `--to auto\|mp4\|mkv\|avi`, `--json` | Decides the target container and whether it stays lossless, without touching the file. The cheapest way to ask "what would happen?". |
| `... probe <file>` | `--json` | Container, duration, size and the full stream list. |
| `... paths` | `--json` | Resolved absolute ffmpeg/ffprobe paths (possibly cache-mirrored - see noexec below). |
| `... help` (also `-h`, `--help`) | - | Banner + usage text, exit 0. Same output when the CLI gets no command. |

Flag notes (verified against `cli/index.py`):

- **`--json` is PER-SUBCOMMAND, not global.** It is defined on `plan`, `probe` and `paths` only. Passing it to `remux` is an argparse error (exit 1).
- `--cli` and `--no-gui` are accepted and stripped from argv before parsing. They only steer the launcher away from the GUI.
- `--to` accepts exactly `auto`, `mp4`, `mkv`, `avi`. Default is `auto`. Any other value is an argparse error before ffmpeg runs.
- `remux` recurses by default. Pass `--no-recursive` for top-level only. Passing a single file ignores recursion entirely.
- **Outputs land BESIDE each source file** unless `--out-dir DIR` is given. With `--out-dir`, a name collision is suffixed `.2`, `.3`, ...
- An existing destination is skipped unless `--overwrite` is passed. A source that is already the target container (same file) is also skipped.
- `--dry-run` probes and plans every file and prints `COPY -> <dest>`, `REENCODE -> <dest>` or `REFUSE -> <dest>` without writing anything. A `REFUSE` still counts as a failure, so a dry run of a refused file exits 1.

### The container strategy (this is the product)

A remux is a **container change with `-c copy`**: no decode, no re-encode, bit-identical elementary streams, runs at disk speed.

| `--to` | When it is chosen | Lossless? |
| ------ | ----------------- | --------- |
| `auto` (default) | Tries **MP4** first; falls back to **MKV** | Always - `auto` never re-encodes |
| `mp4` | Forced | Only if every video/audio stream is MP4-compatible. Gets `-movflags +faststart`. Subtitles MP4 cannot hold are **dropped** (reported in `droppedStreams`) |
| `mkv` | Forced | Effectively always - Matroska accepts virtually any codec, which is why it is the universal lossless fallback (VP9, Opus, Vorbis, PCM, most subtitle formats) |
| `avi` | Only on explicit request | Rarely. AVI has no B-frame timestamp model, no H.265 support and no subtitle support, so H.264/HEVC sources cannot be copied into it |

**If a target cannot be reached losslessly, MediaRemux REFUSES the file. It never silently re-encodes.** `--allow-reencode` overrides that, and every re-encoded file is reported (`mode=reencode`, `lossless=false`, plus a warning).

Supported input extensions (22, matched case-insensitively by `find_media_files`):

```
.flv .mp4 .m4v .mkv .mov .avi .wmv .webm .ts .m2ts .mts .mpg
.mpeg .3gp .ogv .asf .rm .rmvb .divx .vob .f4v .m2v
```

## Output contracts

Treat these as a machine interface.

| Contract | Rule |
| -------- | ---- |
| Banner | Exactly one line, printed at most once per run: `MediaRemux CLI v1.0`. Suppressed on stdout in `--json` mode. |
| JSON purity | With `--json`, stdout carries **only** the JSON document, on one line. Every human-readable note, warning and error goes to stderr. Parse stdout, log stderr. |
| Progress | `PROGRESS <fileIndex> <percent>` on stdout, space-separated. `fileIndex` is 1-based; `remux` emits `0` when a file starts and `100` when it finishes (there is no intra-file percentage). Never change this format - the GUI and agents both parse it. |
| Errors | `ERROR: <msg>` on stderr, exit 1. **Exception:** argparse-level errors (unknown flag, bad `--to` value, missing positional) print a bare `usage:` / `error:` block with **no** `ERROR: ` prefix. Exit code is still 1. |
| Exit codes | `0` = success. `1` = any failure **or refusal**. Skips are not failures. |
| Ordering | Files are processed sequentially in sorted, case-insensitive path order. `PROGRESS 1 100` always precedes `PROGRESS 2 0`. |

Per-command shapes:

```
paths --json
{"ffmpeg": "<abs path>", "ffprobe": "<abs path>"}

probe --json
{"path": "...", "container": "matroska,webm", "durationSec": 30.02, "sizeBytes": 123456,
 "streams": [{"index": 0, "kind": "video", "codec": "vp9", "language": null, "title": null}]}

plan --json
{"source": "...", "targetContainer": "mkv", "mode": "copy", "lossless": true,
 "reasons": ["All 2 essential stream(s) copy cleanly into MKV"],
 "droppedStreams": [], "warnings": []}
```

`kind` is `video` / `audio` / `subtitle` / `data` / `attachment`. `mode` is `copy` (lossless) or `reencode`.

`remux` stdout, in order:

```
MediaRemux CLI v1.0
Target    : auto
Output    : (beside each source file)
Files     : 2
Lossless  : copy only

[1/2] episode.flv
PROGRESS 1 0
PROGRESS 1 100
OK C:\Media\episode.mp4  (mp4, copy, lossless=True, 148213760 bytes)

[2/2] clip.webm
PROGRESS 2 0
PROGRESS 2 100
OK C:\Media\clip.mkv  (mkv, copy, lossless=True, 1048576 bytes)

Finished: 2 ok, 0 skipped, 0 failed/refused
```

`SKIP <path>` replaces the `OK` line when the destination already exists (and `--overwrite` was not passed) or the source is already the target. **`REFUSED <name>: <reason>` and `FAILED <name>: <reason>` go to STDERR**, not stdout - a stdout-only parser sees the `Finished:` counts but not the reason. Engine notes and warnings also go to stderr, indented two spaces (`  WARN: ...`).

Note the case difference: the `remux` `OK` line prints Python booleans (`lossless=True`), while `--json` output prints JSON booleans (`"lossless": true`).

## Recipes

### 1. Verify the engine after a move or a fresh checkout

```
:: Windows
.\deploy.ps1
.\app.bat paths --json
.\app.bat help

# Linux / macOS
chmod +x deploy.sh app.sh
./deploy.sh
./app.sh paths --json
./app.sh help
```

### 2. Ask what would happen, without writing anything (`plan --json`)

```
:: Windows
.\app.bat plan "C:\Media\clip.webm" --json

# Linux / macOS
./app.sh plan "/home/user/media/clip.webm" --json
```

Read `.lossless` and `.targetContainer`. A VP9 + Vorbis WebM returns `"targetContainer": "mkv"` because **vorbis is not MP4-safe** - `auto` correctly rejects MP4 and falls back to Matroska, still `"lossless": true`.

Ask the same question against a forced target to see the refusal in advance:

```
:: Windows
.\app.bat plan "C:\Media\episode.flv" --to avi --json

# Linux / macOS
./app.sh plan "/home/user/media/episode.flv" --to avi --json
```

An H.264 + AAC source returns `"lossless": false` with a warning that forcing AVI requires a re-encode. `plan` itself always exits 0 - it reports, it does not refuse.

### 3. Dry-run a whole folder before committing to it

```
:: Windows
.\app.bat remux "C:\Media\ShowName" --dry-run

# Linux / macOS
./app.sh remux "/home/user/media/ShowName" --dry-run
```

Every file prints `COPY -> <dest>`, `REENCODE -> <dest>` or `REFUSE -> <dest>`. Nothing is written. Exit 1 means at least one file would be refused - inspect stderr, then decide between `--to mkv` and `--allow-reencode`.

### 4. End-to-end lossless batch into a separate output folder

```
:: Windows (PowerShell)
.\app.bat remux "C:\Media\ShowName" --to auto --out-dir "C:\Media\remuxed"
if ($LASTEXITCODE -eq 0) { Get-ChildItem "C:\Media\remuxed" }

# Linux / macOS
./app.sh remux "/home/user/media/ShowName" --to auto --out-dir "/home/user/media/remuxed"
[ $? -eq 0 ] && ls -l /home/user/media/remuxed
```

Recursive by default; add `--no-recursive` for the top level only. Exit 0 means zero failures and zero refusals. Every written file is reported on stdout as `OK <path>  (<container>, copy, lossless=True, <n> bytes)`.

### 5. Keep every subtitle track - force MKV

```
:: Windows
.\app.bat remux "C:\Media\movie.mkv" --to mkv --out-dir "C:\Media\out"

# Linux / macOS
./app.sh remux "/home/user/media/movie.mkv" --to mkv --out-dir "/home/user/media/out"
```

Use this whenever `plan --json` reports a non-empty `droppedStreams` for MP4. MKV keeps subtitle streams that MP4 cannot hold; MP4 only accepts `mov_text`.

### 6. Force AVI (and understand why it is refused)

```
:: Windows
.\app.bat remux "C:\Media\episode.flv" --to avi
.\app.bat remux "C:\Media\episode.flv" --to avi --allow-reencode

# Linux / macOS
./app.sh remux "/home/user/media/episode.flv" --to avi
./app.sh remux "/home/user/media/episode.flv" --to avi --allow-reencode
```

The first command **REFUSES** an H.264 + AAC source and exits 1 - AVI cannot hold those streams by copy. The second takes the re-encode path instead (`libx264 -crf 18` + `aac 192k`) and reports `lossless=False` for every file it touches. Only take the second path when a legacy player genuinely requires AVI; prefer `--to auto` or `--to mkv` in every other case.

### 7. Consume PROGRESS while a batch runs

```
:: Windows (PowerShell)
.\app.bat remux "C:\Media\ShowName" | Select-String '^PROGRESS '

# Linux / macOS
./app.sh remux "/home/user/media/ShowName" | grep '^PROGRESS '
```

Each line is `PROGRESS <fileIndex> <percent>` with percent only ever `0` or `100`. Overall progress = `fileIndex / totalFiles`, where `totalFiles` comes from the `Files     :` header line.

## CLI failure modes

| Symptom (stderr / console) | Cause | Fix |
| -------------------------- | ----- | --- |
| `ERROR: node_modules\ffmpeg-static is missing. Run .\deploy.ps1 first.` / `ERROR: node_modules/ffmpeg-static is missing. Run ./deploy.sh first.` | Not deployed, or deployed on the other OS | Run the deploy script for THIS OS. A tree copied between platforms keeps the wrong-platform binary and `npm install` reports "up to date"; deploy detects this and runs `npm rebuild`. |
| `ERROR: Python venv is missing or incomplete. Run .\deploy.ps1 first.` | No `./venv` | Re-run deploy. The venv is required for the **CLI**, not only the GUI - `cli/index.py` runs inside it. |
| `ERROR: images\icon.ico is missing - required branding asset.` | Branding assets deleted | Restore `images/icon.ico` AND `images/icon.png`; both launchers refuse to start without both. |
| `ERROR: npm reported FFmpeg paths that are not on disk - run deploy for this OS.` / `ERROR: resolve_bins.js did not return ffmpeg/ffprobe paths` / `ERROR: ffmpeg-static is not installed. Run deploy.ps1 / deploy.sh first.` | The launcher's `node_modules/ffmpeg-static` check passed, but `resolve_tools()` could not resolve the pair through `scripts/resolve_bins.js` - a partial or wrong-platform `node_modules` | Re-run deploy for this OS; it runs `npm rebuild ffmpeg-static ffprobe-static` when the binaries do not match the platform. Confirm both resolve with `... paths --json` and respond to `-version`. |
| `ERROR: File not found: <abs path>` (`plan`/`probe`) or `ERROR: Path not found: <abs path>` (`remux`) | Relative path resolved against the **project root** - both launchers `cd` to their own directory before running Python - or a typo | Always pass **absolute** paths, quoted. On Git Bash for Windows, `/foo/x.mkv` is rewritten to `C:/Program Files/Git/foo/x.mkv` - use `C:/Media/x.mkv`. |
| `ERROR: No convertible media found at: <dir>` followed by `Supported extensions: ...` | The directory holds no file with a supported extension, or `--no-recursive` hid them in subfolders | Drop `--no-recursive`, check the extension list, or point at a single file. |
| `REFUSED <name>: <reason>` on stderr, exit 1 | The requested container cannot be reached by stream copy (e.g. `--to avi` on H.264 + AAC, `--to mp4` on Vorbis audio) | This is by design - MediaRemux never re-encodes silently. Use `--to auto` / `--to mkv` to stay lossless, or accept quality loss with `--allow-reencode`. |
| `FAILED <name>: <reason>` on stderr, exit 1 | ffmpeg returned non-zero, the staged output was empty, or the publish/move failed | Read the reason line; check free disk space and destination write permissions; delete any leftover `*.partial` next to the destination and retry. |
| `ERROR: ffprobe failed for <name>: ...` | Corrupt, truncated, or non-media file with a media extension | Verify the source plays; exclude the file from the batch. |
| `ERROR: unknown command "..."` followed by usage, exit 1 | Typo, or a flag used as a command | Commands are exactly `remux`, `plan`, `probe`, `paths`, `help`. |
| Bare `usage:` / `error: unrecognized arguments: --json` block, **no** `ERROR: ` prefix, exit 1 | Argparse rejected the argv - most often `--json` passed to `remux`, or an invalid `--to` value | `--json` is valid on `plan`/`probe`/`paths` only. `--to` accepts `auto`, `mp4`, `mkv`, `avi`. |
| Command "hangs" / a window appears / it returns instantly with no output | Invoked with no args or `--gui`, so the GUI launched and detached | Always pass a subcommand in an agent session. |
| `ERROR: ./venv cannot import tkinter. Re-run ./deploy.sh with a Tk-enabled Python.` | GUI branch on a host whose base Python has no Tcl/Tk | Install Tk for the base interpreter (`python3-tk` on Debian/Ubuntu) and re-run `./deploy.sh`. CLI subcommands are unaffected. |
| ffmpeg cannot be executed from `./node_modules` (NAS / `noexec` mount) | The volume forbids execution in place | `resolve_tools()` mirrors both binaries into `%LOCALAPPDATA%\mediaremux\` / `~/.cache/mediaremux/` and runs them from there automatically. If that also fails, make the cache directory writable and executable. `paths --json` shows which copy is in use. |

---

# PART 2 - DEVELOPING MediaRemux

## Project purpose and scope

- **Local-first, cross-platform** (Windows, Linux, macOS, and headless hosts over SSH in CLI mode) tool that changes a media file's **container** without touching its bitstreams.
- **Lossless by default is the product identity.** A remux is `ffmpeg -c copy`. Re-encoding is a different product (that is MediaShrink). When lossless is impossible, MediaRemux refuses the file rather than degrading it quietly; `--allow-reencode` is an explicit, always-reported opt-in.
- Two front ends over **one** engine (`gui/remux_engine.py`): a Tk GUI (`gui/app.py`) and a headless CLI (`cli/index.py`). There is no second remux code path.
- Everything runtime lives in the project directory: `./node_modules/` (ffmpeg + ffprobe) and `./venv/` (Python). No system-global installs, no system ffmpeg, nothing resolved from PATH.
- **Python CLI, npm-supplied FFmpeg.** The CLI is Python because the engine is Python. ffmpeg/ffprobe come from the npm packages `ffmpeg-static` + `ffprobe-static`, declared in the shipped `package.json` and installed into `./node_modules/` by deploy. `scripts/resolve_bins.js` is the bridge that prints those paths to the Python side. There is no vendored `bin/` or `vendor/` directory; do not introduce one.
- Version 1.0. Keep the banner / JSON purity / `PROGRESS` / exit-code contracts in Part 1 stable - agents depend on them.

## Architecture map

| File | One line |
| ---- | -------- |
| `cli/index.py` | CLI entry: banner, `--cli`/`--no-gui` stripping, argparse subcommands `remux`/`plan`/`probe`/`paths`, per-file `PROGRESS`, `OK`/`SKIP` on stdout and `REFUSED`/`FAILED` on stderr, exit code |
| `gui/remux_engine.py` | The whole engine: container capability matrices, `find_media_files()` (22 extensions), `probe_media()`, `plan_remux()`, `build_ffmpeg_args()`, `destination_for()`, `remux_one()` (staging + `.partial` publish), `run_batch()` (logging + summary), `resolve_tools()` (noexec cache mirroring), `cache_dir()` |
| `gui/app.py` | Tk GUI: source-folder Browse, "Convert to" dropdown (auto/mp4/mkv/avi), "Search subfolders", "Allow re-encode (NOT lossless)", scan counts, progress bar, console, Open logs. Calls `run_batch()` on a worker thread |
| `gui/__init__.py` | Makes `gui` importable as a package so `cli/index.py` can `from gui import remux_engine` |
| `app.bat` / `app.sh` | Preflight (`node_modules/ffmpeg-static`, venv, both icons), export `MEDIAREMUX_ROOT` / `_ICON_ICO` / `_ICON_PNG` / `_PLATFORM`, create `logs/`, route: no args or `--gui` -> GUI, anything else -> `cli/index.py` |
| `deploy.ps1` / `deploy.sh` | Create `logs/ debug/`, `npm install` ffmpeg/ffprobe into `./node_modules`, create/repair `./venv` and `python -m pip install -r requirements.txt`, verify Tk + `cli/index.py help`, render the branded shortcut |
| `packaging/mediaremux.desktop.in` | Linux desktop-entry template; `deploy.sh` renders it to `MediaRemux.desktop` with absolute paths |
| `requirements.txt` | Currently no pip packages - the GUI uses stdlib tkinter only. The file documents why `tkinter` cannot be pip-installed |
| `images/icon.png`, `images/icon.ico` | Required branding assets; both launchers hard-fail without them |
| `node_modules/` | npm-installed ffmpeg-static + ffprobe-static |
| `scripts/resolve_bins.js` | Node helper that prints the resolved ffmpeg/ffprobe paths |
| `scripts/verify_tk.py` | Deploy check that builds a real Tk window |
| `README.md`, `logs/changelog.md`, `debug/troubleshooting.md`, `AGENTS.md` | User docs, shipped history, failure modes, this file |

## Platform rules

- **Project-local tools only.** ffmpeg and ffprobe come from `./node_modules` (npm); Python comes from `./venv`. Never call a system ffmpeg, never resolve either binary from PATH, never `apt install ffmpeg` / `winget install ffmpeg` / Homebrew / chocolatey for this app, and never `pip install` its dependencies system-wide or with `--user`.
- **FFmpeg comes from npm.** `ffmpeg-static` and `ffprobe-static` install into `./node_modules`; their licences ship with those packages. Never vendor a second copy into the tree.
- **npm installs the host platform's build only.** A tree copied between platforms keeps the wrong binary and `npm install` reports "up to date"; both deploy scripts detect the mismatch and run `npm rebuild ffmpeg-static ffprobe-static`.
- **noexec cache mirroring is mandatory.** `resolve_tools()` copies each binary into `cache_dir()` (`%LOCALAPPDATA%\mediaremux\` on Windows, `$XDG_CACHE_HOME/mediaremux` or `~/.cache/mediaremux` elsewhere), chmods it executable on POSIX, and tests `-version` on both the original and the copy. NAS and network-share mounts are frequently `noexec`; do not remove this path. The cache directory name is `mediaremux` - keep it in sync with `deploy.ps1` and `deploy.sh`, which both use it in their verification step.
- **`.sh` files stay LF and executable.** `app.sh` and `deploy.sh` must keep the exec bit and Unix line endings; CRLF is fine for `.bat` / `.ps1`.
- **Parity is mandatory.** Any change to a launcher or a deploy script lands in BOTH the `.sh` and the `.ps1`/`.bat` counterpart in the same change set - preflight checks, environment contract, routing, shortcut creation, CLI verification.
- **Deploy drives pip through the venv's `python -m pip` only** - never `venv/Scripts/pip.exe` or `venv/bin/pip`; those shims hard-code their creation path and break when the project moves.
- A checkout copied between OSes needs the target OS's deploy re-run: wrong-platform venvs and missing platform binaries are both repaired by deploy.
- Branded double-click entries (`MediaRemux.lnk`, `MediaRemux.desktop`) exist because `.bat`/`.sh` cannot carry a per-file icon. They store absolute paths; moving the folder means re-running deploy. Both are gitignored.

## Invariants - do not break

- **Lossless by default.** `--to auto` must never produce a re-encode. Selection order is MP4 (if every essential stream copies) then MKV. A target that cannot be reached by `-c copy` is **REFUSED** with a reason - never silently re-encoded. `--allow-reencode` is the only override and every re-encoded file must be reported (`mode`, `lossless=false`, warning).
- **AVI stays opt-in and warned.** It is never chosen by `auto`. `plan_remux()` must keep emitting its B-frame / subtitle warning.
- **`find_media_files(root, recursive=)` accepts any file or directory.** The hardcoded `Season */*.flv` walk is gone and must not come back. Extension changes go in `VIDEO_EXTENSIONS` and must be mirrored into the README and Part 1 of this file.
- **Outputs land beside the source** unless `--out-dir` is given; `--out-dir` collisions are suffixed `.2`, `.3`, ... Existing destinations are skipped unless `--overwrite`.
- **Write through staging, publish atomically**: ffmpeg writes into a temp staging directory, the result is copied to `<dest>.partial`, then `replace()`d onto the destination. Never let ffmpeg write the final path directly.
- **`PROGRESS <fileIndex> <percent>`** lines on stdout are a GUI + agent contract - exact format, 1-based index, integer percent, `0` at start and `100` at completion of each file.
- **`paths --json`, `probe --json` and `plan --json` print pure JSON on stdout**; every note goes to stderr. The banner is one line, at most once, `MediaRemux CLI v1.0`, and is suppressed in JSON mode. The JSON key sets (`ffmpeg`/`ffprobe`; `path`/`container`/`durationSec`/`sizeBytes`/`streams[]`; `source`/`targetContainer`/`mode`/`lossless`/`reasons`/`droppedStreams`/`warnings`) are the published shape.
- **`remux` has no `--json`.** `--json` is declared per-subcommand, not globally. Do not "helpfully" promote it.
- **Exit 0 on success, 1 on any failure or refusal**; errors prefixed `ERROR: ` on stderr.
- **`app.bat` forwards arguments with `%*` in every branch** - never `%1 %2 ... %9`, which silently truncates at nine arguments.
- **Launcher routing**: empty argv or `--gui` -> GUI; anything else -> `cli/index.py`. `--cli` / `--no-gui` are stripped inside the CLI, not by the launcher.
- **Launchers refuse to start** when `node_modules/ffmpeg-static`, the venv Python, or either icon is missing, naming the correct deploy script for the OS.
- **GUI threading**: the worker thread never touches Tk directly; every UI update goes through `self.after(0, ...)`.
- **The GUI must keep remuxing through `gui/remux_engine.run_batch()`**, not a private ffmpeg path, so GUI and CLI can never diverge.
- **Naming**: the app is `MediaRemux` everywhere - directory, cache dir `mediaremux`, env vars `MEDIAREMUX_*`, AppUserModelID `MediaRemux.App`, `MediaRemux.lnk` / `MediaRemux.desktop`. Keep it consistent across code, launchers, packaging and docs.

## Agent workflow

1. **Read the docs first** - README, this file, `debug/troubleshooting.md`, `logs/changelog.md` - before editing anything.
2. **Detect the OS** (Part 1, Step 0) and stay in one script family.
3. **Deploy before run**: after dependency or engine changes, run this OS's deploy script, then test through the launcher, never `python cli/index.py` directly.
4. Make **small, focused diffs** - do not reformat unrelated code.
5. **Parity**: launcher/deploy changes land in both families in the same change.
6. **Log your changes**: user-facing changes -> `logs/changelog.md` (newest entry at the top, never delete history); new failure modes and fixes -> `debug/troubleshooting.md`. Record only what you actually ran - never invent "validated on hardware X".
7. **Never commit, push, or tag** unless the user explicitly asks.

## Documentation discipline

| File | Role |
| ---- | ---- |
| `README.md` | User-facing overview: what it does, the container strategy, deploy, GUI, CLI/headless use, project layout |
| `AGENTS.md` | This file - Part 1 CLI usage contract, Part 2 development rules |
| `logs/changelog.md` | Shipped history, newest entry at the TOP. Never delete history. |
| `debug/troubleshooting.md` | Real failure modes and their fixes; append new ones, keep existing entries |

Rules: any change to the CLI surface updates Part 1 of this file AND the README CLI section in the same change set. Documented commands and flags must exist in the code - do not invent them, and do not document a validation claim you did not run. Show both the Windows and the Linux form of every command. Keep code blocks ASCII so `cmd.exe` renders them.

## Testing checklist

Run these after any engine, CLI, launcher, or deploy change.

1. `.\app.bat help` / `./app.sh help` - banner + usage, exit 0.
2. `... paths --json` - pure JSON, real absolute paths; `... paths` - banner + two readable lines.
3. Generate a test clip with the bundled ffmpeg (`testsrc2` + `sine`), then:
   - `... probe <clip>` and `... probe <clip> --json` - stdout parses as JSON, `streams[]` matches ffprobe.
   - `... plan <clip> --json` - `targetContainer` / `lossless` agree with the codec set.
   - `... remux <clip>` - output written beside the source, `OK` line, `Finished: 1 ok`.
   - `... remux <dir> --dry-run` - nothing written; `COPY`/`REENCODE`/`REFUSE` lines only.
   - `... remux <clip> --out-dir <dir>` - output in the chosen folder; re-run collides to `.2`.
   - `... remux <clip>` twice - the second run reports `SKIP`; `--overwrite` rewrites.
4. **Container selection**: an H.264 + AAC source picks MP4 with `lossless=true`; a VP9 + Vorbis WebM must fall back to MKV (Vorbis is not MP4-safe) with `lossless=true`.
5. **Refusal**: `... remux <h264+aac file> --to avi` prints `REFUSED` on stderr and exits 1; adding `--allow-reencode` succeeds and reports `lossless=False`.
6. **Losslessness proof** - compare bitstream hashes before and after. There is no
   `bin/`: resolve ffmpeg the way the app does, through `scripts/resolve_bins.js`
   (`... paths --json` reports the same location, under `node_modules/ffmpeg-static/`).
   ```
   :: Windows (PowerShell)
   $ffmpeg = @(node scripts\resolve_bins.js)[0]
   & $ffmpeg -i SOURCE -map 0:v:0 -c copy -f md5 -
   & $ffmpeg -i OUTPUT -map 0:v:0 -c copy -f md5 -
   & $ffmpeg -i SOURCE -map 0:a:0 -c copy -f md5 -
   & $ffmpeg -i OUTPUT -map 0:a:0 -c copy -f md5 -

   # Linux / macOS
   FFMPEG="$(node scripts/resolve_bins.js | head -1)"
   "$FFMPEG" -i SOURCE -map 0:v:0 -c copy -f md5 -
   "$FFMPEG" -i OUTPUT -map 0:v:0 -c copy -f md5 -
   "$FFMPEG" -i SOURCE -map 0:a:0 -c copy -f md5 -
   "$FFMPEG" -i OUTPUT -map 0:a:0 -c copy -f md5 -
   ```
   The video and audio MD5s must be byte-identical across the remux. This is the check behind the FLV -> MP4 and WebM -> MKV conversions recorded in the 2026-07-29 changelog entry.
7. Validation: missing file, missing directory, empty directory, unknown command, `--json` on `remux`, bad `--to` value - each fails with a specific message and exit 1.
8. `PROGRESS <fileIndex> <pct>` lines appear on stdout during a batch, 1-based and in order.
9. `python -m py_compile cli/index.py gui/app.py gui/remux_engine.py` with the venv Python; launch the GUI and run a scan if a display is available.
10. `bash -n app.sh deploy.sh`; confirm both are LF and executable.

## Out of scope

- Re-encoding as a feature: quality presets, bitrate/CRF knobs, resolution or audio-layout changes. That is **MediaShrink**. The only encoder path here is the `--allow-reencode` escape hatch.
- Joining videos (**MediaMerge**), splitting or trimming (**MediaSplitter**).
- Editing streams: adding, retiming, transcoding or burning in subtitles; audio track selection; chapter or metadata editing beyond what `-c copy` preserves.
- Containers beyond `mp4` / `mkv` / `avi`; reintroducing a format-specific batch path.
- GPU/hardware encoders, media playback or preview UI.
- Installing anything system-wide; requiring a system ffmpeg; adding npm / `node_modules/`.
- Auto-committing, pushing, or tagging releases.
