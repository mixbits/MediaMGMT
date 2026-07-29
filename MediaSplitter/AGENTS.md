# AGENTS.md - MediaSplitter

MediaSplitter splits ONE video file into 2-5 segments at 1-4 cut points, either from a branded Tk GUI with a scrubbing timeline or from a headless CLI.

This file has two halves:
- **Part 1 - Using the MediaSplitter CLI** (top): how an agent invokes this app as a tool.
- **Part 2 - Developing MediaSplitter** (bottom): how an agent changes this code.

MediaSplitter is version **1.0** (`MediaSplitter CLI v1.0`, `package.json` 1.0.0).

---

# PART 1 - USING THE MediaSplitter CLI

## Step 0 - MANDATORY OS detection (before ANY command)

Detect the host OS FIRST, then use only that platform's script family. **Never mix `.ps1`/`.bat` with `.sh` in one session.**

| Signal (any one is enough) | OS | Deploy script | Launcher |
| -------------------------- | -- | ------------- | -------- |
| `$env:OS` == `Windows_NT`; `echo %OS%` == `Windows_NT`; PowerShell/cmd prompt; paths like `C:\Users\you\...`; agent platform `win32` | **Windows** | `.\deploy.ps1` | `.\app.bat <args>` |
| `uname -s` == `Linux`; paths like `/home/user/...`, `/mnt/...`; agent platform `linux` | **Linux** | `./deploy.sh` | `./app.sh <args>` |
| `uname -s` == `Darwin`; agent platform `darwin` | **macOS** | `./deploy.sh` | `./app.sh <args>` |

Probe once if unsure - `uname -s` on a POSIX shell, `$env:OS` in PowerShell - and then stay in that family for the rest of the session.

Wrong-OS examples - never do these:

```
./deploy.sh                     # WRONG on native Windows
./app.sh split clip.mp4 --at 90 # WRONG on native Windows
.\deploy.ps1                    # WRONG on Linux
app.bat probe clip.mp4          # WRONG on Linux
venv\Scripts\pip.exe install .. # WRONG anywhere: deploy uses `python -m pip`
venv/bin/pip install ...        # WRONG anywhere: pip shims hard-code their creation path
node cli/index.js split ...     # AVOID: bypasses launcher preflight + env contract
```

Always go through the launcher (`app.bat` / `app.sh`). It validates dependencies, exports the `MEDIASPLITTER_*` environment contract, creates `output/`, and routes to the Node CLI.

## Preflight - is the app deployed?

The app is deployed when ALL of these exist in the project root:

| Path | Why it must exist |
| ---- | ----------------- |
| `node_modules/` | Node engine deps; launcher refuses to start without it |
| `node_modules/ffmpeg-static/` | Bundled ffmpeg; launcher checks this specific folder |
| `node_modules/ffprobe-static/` | Bundled ffprobe (resolved by `cli/probe.js`) |
| `venv/Scripts/pythonw.exe` (Windows) or `venv/bin/python` (Unix) | GUI only - CLI works without it |
| `images/icon.ico` AND `images/icon.png` | Required branding assets; BOTH launchers hard-fail if either is missing |

One-command health check (also proves the ffmpeg binaries execute on this host):

```
:: Windows
.\app.bat paths --json

# Linux / macOS
./app.sh paths --json
```

Expected: a single line of pure JSON with two absolute paths, exit 0.

If anything is missing, run the deploy script **for this OS** - `.\deploy.ps1` on Windows, `./deploy.sh` on Linux/macOS. Deploy is idempotent: `npm install`, create/repair `./venv` (it detects and recreates a wrong-platform venv), `pip install -r requirements.txt` via the venv's `python -m pip`, create `output/ logs/ debug/`, regenerate the branded shortcut (`MediaSplitter.lnk` / `MediaSplitter.desktop`), and verify binary resolution.

Prerequisites that deploy does NOT install: Node.js 18+ and Python 3.9+ (with Tk for the GUI) must already be on PATH.

Moving the project folder orphans `MediaSplitter.lnk` / `MediaSplitter.desktop` (both store absolute paths). Fix: re-run the OS-appropriate deploy script.

## Command reference

Every command below is routed by `app.bat` / `app.sh` to `node cli/index.js`. Anything that is not empty and not `--gui` goes to the CLI.

| Command | Flags | What it does / returns |
| ------- | ----- | ---------------------- |
| `app.bat` / `./app.sh` | (none) | Launches the **GUI**. On Windows it detaches via `start` and returns immediately. Agents: do not call with zero args. |
| `app.bat --gui` / `./app.sh --gui` | - | Same as above, explicit. |
| `... split <file> --at <t1,t2[,t3,t4]>` | `--mode precise\|copy`, `--out-dir DIR` | Splits `<file>` at 1-4 cut points into 2-5 segments. Prints input/media/mode/plan lines, per-segment `PROGRESS`, per-segment OK/FAILED with size, then `Summary: N ok, M failed`. Exit 0 only if every segment succeeded. |
| `... probe <file>` | `--json` | Human-readable media summary (`File`, `Media`, `Size`). With `--json`: one line of pure JSON - `{path, container, sizeBytes, duration, video{codec,width,height,fps}, audio{codec,sampleRate,channels}\|null}`. |
| `... paths` | `--json` | Resolved absolute ffmpeg/ffprobe paths (possibly noexec-staged). With `--json`: `{"ffmpeg":"...","ffprobe":"..."}` and nothing else on stdout. |
| `... help` | - | Banner + usage text, exit 0. Same output when no command is given to the CLI. |

Flag notes (verified against `cli/index.js`):

- `--json` is a **global** flag, parsed for any command; it is meaningful for `probe` and `paths` only. Do not pass it to `split` - split has no JSON mode.
- `--cli` and `--no-gui` are accepted and stripped before parsing (they only steer the launcher away from the GUI).
- Value-taking flags are exactly `--at`, `--mode`, `--out-dir`. Everything else is a boolean flag.
- `--mode` defaults to `precise`. Any value other than `precise` or `copy` is a hard error before ffmpeg runs.
- Cut times: plain seconds (`93.5`) or `HH:MM:SS(.mmm)` (`00:01:33.500`). Comma-separated, no spaces needed. They are sorted and deduplicated (millisecond resolution) automatically, and each must land strictly inside `(0, duration)`.
- Output naming: `<out-dir or ./output>/<inputBasename>_<YYYY-MM-DDTHH-MM-SS>/part_<i>_of_<N><ext>` - `.mp4` in precise mode, the source extension in copy mode. A collision appends `-2`, `-3`, ...

Split modes:

| Mode | Encode | Trade-off |
| ---- | ------ | --------- |
| `precise` (default) | `libx264 -preset medium -crf 20`, `aac 192k`, `format=yuv420p`, `+faststart`, `.mp4` | Frame-accurate cuts; real encode, so slower |
| `copy` | `-c copy -map 0 -avoid_negative_ts make_zero`, source extension | Fast and lossless, but **cut points snap to the nearest keyframe** - the CLI always prints that warning |

## Output contracts

Treat these as a machine interface. `PROGRESS` is emitted only by the
**streaming** `split` command.

| Contract | Rule |
| -------- | ---- |
| Banner | Exactly one line, printed at most once per run: `MediaSplitter CLI v1.0`. Suppressed on stdout in `--json` mode. |
| JSON purity | In `--json` mode stdout carries **only** the JSON document. Every human-readable note (binary staging notes, warnings, errors) goes to stderr. Parse stdout, log stderr. |
| Progress | `PROGRESS <segIndex> <percent>` on stdout, one token-separated line. `segIndex` is 1-based; `percent` is an integer 0-100, emitted only when it changes, and forced to 100 when a segment closes cleanly. This format is a GUI + agent contract - never change it. |
| Errors | Prefixed `ERROR: ` on stderr, one line, naming the offending value (bad time, out-of-range cut, missing file, unknown mode/command). |
| Exit codes | `0` = success. `1` = any failure: validation error, unknown command, or at least one failed segment. |
| Ordering | Segments run sequentially, part 1 first; `PROGRESS 1 ...` always completes before `PROGRESS 2 ...` starts. |

## Recipes

### 1. Machine-readable probe (get duration before choosing cuts)

```
:: Windows
.\app.bat probe "C:\Media\movie.mkv" --json

# Linux / macOS
./app.sh probe "/home/user/media/movie.mkv" --json
```

stdout is a single JSON object; read `.duration` (seconds, float) and `.video.fps` to plan cuts. Every cut you pass must be `> 0` and `< duration`.

### 2. End-to-end: probe, then split into 3 precise segments

```
:: Windows (PowerShell)
$info = .\app.bat probe "C:\Media\movie.mkv" --json | ConvertFrom-Json
$dur  = $info.duration
.\app.bat split "C:\Media\movie.mkv" --at "00:10:00,00:20:00"
dir .\output
```

```
# Linux / macOS
DUR=$(./app.sh probe "/home/user/media/movie.mkv" --json | python3 -c 'import json,sys;print(json.load(sys.stdin)["duration"])')
echo "duration: $DUR"
./app.sh split "/home/user/media/movie.mkv" --at "00:10:00,00:20:00"
ls -l ./output
```

Result: `output/movie_<stamp>/part_1_of_3.mp4`, `part_2_of_3.mp4`, `part_3_of_3.mp4`. Exit 0 means all three were written.

### 3. Fast keyframe split into a chosen folder (accept the drift)

```
:: Windows
.\app.bat split "C:\Media\movie.mkv" --at 90,180,270 --mode copy --out-dir "C:\Media\out"

# Linux / macOS
./app.sh split "/home/user/media/movie.mkv" --at 90,180,270 --mode copy --out-dir "/home/user/media/clips"
```

4 segments, source container extension, seconds-fast. The keyframe-snapping warning on the `Mode :` line is expected - use `precise` when the exact frame matters.

### 4. Consume PROGRESS while splitting

```
:: Windows (PowerShell)
.\app.bat split "C:\Media\movie.mkv" --at 00:05:00 | Select-String '^PROGRESS '

# Linux / macOS
./app.sh split "/home/user/media/movie.mkv" --at 00:05:00 | grep '^PROGRESS '
```

Each line is `PROGRESS <segIndex> <percent>`. Overall progress = `((segIndex - 1) + percent/100) / totalSegments`, where `totalSegments` comes from the `Plan  :` line or from `cuts + 1`.

### 5. Verify the engine after a move or a fresh checkout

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

## CLI failure modes

| Symptom (stderr / console) | Cause | Fix |
| -------------------------- | ----- | --- |
| `ERROR: node_modules\ is missing. Run .\deploy.ps1 first.` / `node_modules/ffmpeg-static is missing. Run ./deploy.sh first.` | Not deployed, or deployed on the other OS | Run the deploy script for THIS OS. Never copy `node_modules/` between platforms - `ffmpeg-static` is per-platform. |
| `ERROR: images\icon.ico is missing - required branding asset.` | Branding assets deleted | Restore `images/icon.ico` and `images/icon.png`; the launcher refuses to start without both. |
| `ERROR: Input file not found: <path>` | Relative path resolved against the project root (the launchers `cd` to their own directory), typo, or a POSIX shell rewriting the path | Pass **absolute** paths, quoted. On Git Bash for Windows, `/foo/x.mp4` is rewritten to `C:/Program Files/Git/foo/x.mp4` - use `C:/Media/x.mp4`. |
| `ERROR: Cut point 00:12:00.000 (720.000s) is outside the video - cuts must fall strictly between 0 and the duration ...` | Cut at/beyond the end, or `0` | `probe --json` first and keep every cut inside `(0, duration)`. |
| `ERROR: Too many cut points: 5 (maximum is 4, producing 5 segments).` | More than 4 cuts | Split at most 4 points; run a second pass on an output part if you need more pieces. |
| `ERROR: Invalid cut time "1:2:3x" - use seconds (e.g. 93.5) or HH:MM:SS(.mmm) ...` | Unparseable `--at` value | Use plain seconds or `HH:MM:SS(.mmm)`. Negative values and `MM:SS` are not accepted. |
| `ERROR: split needs cut points: --at <t1,t2[,t3,t4]>` | `--at` missing or given with no value | `--at` is mandatory for `split` and consumes the next argument. |
| `ERROR: Unknown --mode "fast" - expected "precise" or "copy".` | Bad mode | Only `precise` and `copy` exist. |
| `ERROR: No video stream found in "<file>" - MediaSplitter only splits files with video.` | Audio-only or non-media input | Out of scope by design. |
| `ERROR: Cannot execute ffmpeg ... Hint: the project may live on a noexec mount` | The project lives on a `noexec` mount and the staging copy also failed | Check `mount \| grep noexec`; make `~/.cache` (or `$XDG_CACHE_HOME`) writable and executable. Normal noexec hosts auto-stage to `~/.cache/mediasplitter/bin` and print a `NOTE:` line to stderr. |
| `ERROR: unknown command "..."` then usage text | Typo, or a flag used as a command | Commands are exactly `split`, `probe`, `paths`, `help`. |
| Command "hangs" / a window appears | Invoked with no args or `--gui`, so the GUI launched | Always pass a subcommand in an agent session. |

---

# PART 2 - DEVELOPING MediaSplitter

## Project purpose and scope

- **Local-first, cross-platform** (Windows, Linux, macOS, and a NAS or headless Linux server over SSH in CLI mode) tool that splits **one** video into **2-5** segments at **1-4** cut points.
- Two front ends over one engine: a Tk GUI (`python/`) and a headless Node CLI (`cli/`). The GUI shells out to the same CLI - there is no second code path for splitting.
- Everything runtime lives in the project directory: `./node_modules/` (Node + ffmpeg/ffprobe) and `./venv/` (Python). No system-global installs, no system ffmpeg.
- Version 1.0. Keep the CLI output contracts in Part 1 stable when touching banner/JSON/PROGRESS/exit-code behaviour - agents depend on them.

## Architecture map

| File | One line |
| ---- | -------- |
| `cli/index.js` | CLI entry: banner, argv parsing (`--at`/`--mode`/`--out-dir` take values), routing `split`/`probe`/`paths`/`help`, strips `--cli`/`--no-gui`, sets exit code |
| `cli/probe.js` | Resolves ffmpeg/ffprobe from node_modules, noexec staging to `~/.cache/mediasplitter/bin` (chmod 755 + re-test), ffprobe JSON, one-line summary, timestamp formatting |
| `cli/split.js` | Cut parsing/validation, segment planning, job dir creation, ffmpeg arg building per mode, sequential runs, `PROGRESS <seg> <pct>` emission, summary + ok flag |
| `python/app_window.py` | Tk GUI: file row, preview, transport, timeline, cut management, split runner, progress bar, console; calls `cli/index.js` via `subprocess` |
| `python/preview.py` | FrameServer (single-frame PNG pipe), ScrubWorker (latest-wins), PlaybackStreamer (rawvideo), AudioPreview (sounddevice, optional) |
| `python/icons.py` | Icon/AppUserModelID branding via `MEDIASPLITTER_ICON_*` env vars; all failures silent |
| `app.bat` / `app.sh` | Validate deps + icons, export `MEDIASPLITTER_*`, create `output/`, route GUI (venv Python) vs CLI (node) |
| `deploy.ps1` / `deploy.sh` | npm install, venv create/repair (both OSes harden), `python -m pip install -r requirements.txt`, folders, branded shortcut, binary check |
| `packaging/mediasplitter.desktop.in` | Linux desktop-entry template; `deploy.sh` and `app.sh --gui` render it with absolute paths |
| `package.json` | `mediasplitter` 1.0.0; deps `ffmpeg-static`, `ffprobe-static` |
| `requirements.txt` | GUI deps: Pillow, sounddevice, numpy |
| `README.md`, `logs/changelog.md`, `debug/troubleshooting.md`, `AGENTS.md` | User docs, shipped history, failure modes, this file |

## Platform rules

- **Project-local dependencies only.** `./node_modules/` and `./venv/`. Never install system-global packages; never require a system ffmpeg.
- **`.sh` files stay LF and executable.** `app.sh` and `deploy.sh` must keep the exec bit and Unix line endings; CRLF is fine for `.bat`/`.ps1`.
- **Parity is mandatory.** Any change to a launcher or a deploy script lands in BOTH the `.sh` and the `.ps1`/`.bat` counterpart in the same change set - fixing only one side is a recurring source of platform-specific breakage.
- **Deploy drives pip via the venv's `python -m pip` only** - never `venv/Scripts/pip.exe` or `venv/bin/pip`; those shims hard-code their creation path and break when the project moves.
- A checkout copied between OSes needs the target OS's deploy re-run: wrong-platform venvs and wrong-OS ffmpeg binaries are both repaired by deploy.
- Branded double-click entries (`MediaSplitter.lnk`, `MediaSplitter.desktop`) exist because `.bat`/`.sh` cannot carry a per-file icon. They store absolute paths; moving the folder means re-running deploy.

## Invariants - do not break

- **Probe before split**: no ffmpeg run until the input is validated (exists, has a video stream, parseable duration).
- **Cut validation**: times parsed (seconds or `HH:MM:SS(.mmm)`), deduplicated at millisecond resolution, sorted, strictly inside `(0, duration)`, 1-4 cuts -> **2-5 segments**. Errors must name the offending value.
- **Outputs only** under `./output/<inputBasename>_<stamp>/part_<i>_of_<N><ext>` (or `--out-dir`); one subfolder per job, collisions suffixed.
- **`precise` stays the default mode**; copy mode must keep printing the keyframe-snapping warning in both CLI and GUI.
- **`PROGRESS <segIndex> <percent>`** lines on stdout are a GUI + agent contract - keep the exact format, 1-based index, integer percent.
- **`paths --json` and `probe --json` print pure JSON on stdout**; every note goes to stderr. Banner is one line, at most once, `MediaSplitter CLI v1.0`.
- **Exit 0 on success, 1 on any failure**; errors prefixed `ERROR: ` on stderr.
- **`app.bat` forwards arguments with `%*` in every branch** - never `%2 %3 ... %9`.
- **GUI threading**: workers never touch Tk; everything flows through the event queue drained by `after()` polling.
- **Launchers refuse to start** when `node_modules/`, `node_modules/ffmpeg-static`, or either icon file is missing, naming the correct deploy script for the OS.
- The GUI must keep splitting through the CLI (`node cli/index.js`), not a private ffmpeg path.

## Agent workflow

1. **Read the docs first** - README, this file, `debug/troubleshooting.md`, `logs/changelog.md` - before editing anything.
2. **Detect the OS** (Part 1, Step 0) and stay in one script family.
3. **Deploy before run**: after dependency or engine changes, run this OS's deploy script, then test through the launcher, never `node cli/index.js` directly.
4. Make **small, focused diffs** - do not reformat unrelated code.
5. **Parity**: launcher/deploy changes land in both families in the same change.
6. **Log your changes**: user-facing changes -> `logs/changelog.md`; new failure modes and fixes -> `debug/troubleshooting.md`. Record only what you actually ran - never invent "validated on hardware X".
7. **Never commit, push, or tag** unless the user explicitly asks.

## Documentation discipline

| File | Role |
| ---- | ---- |
| `README.md` | User-facing overview: what it does, deploy, GUI, CLI/headless use, layout, screenshots |
| `AGENTS.md` | This file - Part 1 CLI usage contract, Part 2 development rules |
| `logs/changelog.md` | Shipped history, newest entry at the TOP, Keep a Changelog headings. Never delete history. |
| `debug/troubleshooting.md` | Real failure modes and their fixes; append new ones, keep existing entries |

Rules: any change to the CLI surface updates Part 1 of this file AND the README CLI section in the same change set. Documented commands must exist in the code - do not invent flags. Show both the Windows and the Linux form of every command. Keep code blocks ASCII so `cmd.exe` renders them.

## Testing checklist (after engine/launcher changes)

1. `app.bat help` (or `./app.sh help`) - banner + usage, exit 0.
2. `... paths --json` - pure JSON, real absolute paths; `... paths` - banner + two readable lines.
3. Generate a lavfi test clip with the bundled ffmpeg (`testsrc2` + `sine`), then:
   - `... probe <clip>` - sane summary; `... probe <clip> --json` - stdout parses as JSON.
   - `... split <clip> --at 10,20` - 3 files, ffprobe durations match the plan.
   - `... split <clip> --at 10,20 --mode copy` - 3 files, keyframe drift OK, warning printed.
   - a no-audio clip splits without error (video-only note printed).
   - `--out-dir` writes the job folder outside `./output/`.
4. Validation: bad time, out-of-range cut, >4 cuts, duplicate cuts, missing file, unknown mode, unknown command - each fails with a specific message and exit 1.
5. `PROGRESS <seg> <pct>` lines appear on stdout during a split, 1-based and monotonic per segment.
6. `python -m py_compile python/*.py` with the venv Python; launch the GUI and load a clip if a display is available.
7. `bash -n app.sh deploy.sh`; confirm both are LF and executable.

## Out of scope

- Merging/joining videos (that is MediaMerge's job), trimming without splitting, audio-only workflows, transcoding presets (that is MediaShrink's job).
- Batch/multi-file splitting; more than 5 output segments.
- GPU/hardware encoders, codec/quality knobs beyond the two fixed modes.
- Installing anything system-wide; requiring a system ffmpeg; Qt/OS media players for preview.
- Auto-committing, pushing, or tagging releases.
