# MediaRemux troubleshooting

Overview: [README.md](../README.md). Agents: [AGENTS.md](../AGENTS.md). History: [logs/changelog.md](../logs/changelog.md).

## Deploy / binaries

### First step after clone
```bash
# Linux
cd MediaRemux && bash deploy.sh
```

```powershell
# Windows
cd MediaRemux
powershell -ExecutionPolicy Bypass -File .\deploy.ps1
```

This creates `logs/`, `debug/`, `./node_modules` (npm ffmpeg-static + ffprobe-static) and `./venv` (from `requirements.txt`). It also verifies that `cli/index.py help` runs, and creates the branded double-click entry for the OS: `MediaRemux.lnk` (Windows) or `MediaRemux.desktop` (Linux, rendered from `packaging/mediaremux.desktop.in`).

### `app.sh` / `app.bat`: bundled ffmpeg missing
```bash
bash deploy.sh
```
```powershell
powershell -ExecutionPolicy Bypass -File .\deploy.ps1
```

### `./venv` missing / GUI will not start
Re-run deploy. GUI launchers use **only** `./venv` (not system Python).

### `import tkinter` failed during deploy
`tkinter` is **not** pip-installable. Base Python must already include Tcl/Tk (Windows: official installer with Tcl/Tk; Debian/Ubuntu: `python3-tk` for the base interpreter). Pip packages still install only into `./venv`.

### Download failed / curl required
Place archives manually if needed:

FFmpeg comes from the `ffmpeg-static` / `ffprobe-static` npm packages in `./node_modules`.

Then re-run deploy.

### Host has no system ffmpeg — OK?
Yes. Only the `./node_modules` tools are used.

### Are Python packages system-wide?
No. Only `./venv` via deploy + `requirements.txt`.

## GUI / icons

### Double-click `app.bat` — window flashes and closes
Usually the GUI started and the console exited on purpose (headless). Check the taskbar for **MediaRemux**. If nothing appears, run deploy, confirm `venv\Scripts\pythonw.exe` and `images\icon.*` exist, then retry.

### No custom icon in File Explorer on `app.bat` / `app.sh`
Expected. Windows/Linux do not let a raw `.bat`/`.sh` carry a custom file icon. That is exactly why deploy creates **`MediaRemux.lnk`** / **`MediaRemux.desktop`** — use those as the double-click entry point. Branding on the **running GUI** (title bar + taskbar) comes from `images/icon.ico` / `images/icon.png` loaded by `gui/app.py`.

### GUI window has no icon
Confirm `images/icon.png` and (on Windows) `images/icon.ico` exist. Launchers refuse to start the GUI if they are missing.

## Discovery / remux

### `FAIL verify` / `FAIL copy-to-dest`
Check disk/share permissions and `logs/remux_*.log`. Delete `*.partial` next to the destination and retry.

### Re-run skipped everything
Existing destinations are skipped on purpose (and a source that is already the target container is skipped too). Pass `--overwrite` to rewrite, or delete the specific outputs to regenerate.

## CLI (agents and automation)

The CLI is `cli/index.py`, reached through `app.bat` / `app.sh` with any argument other than `--gui`. Never call `python cli/index.py` directly — that skips the launcher preflight and the `MEDIAREMUX_*` environment contract.

### Refusal vs failure — both exit 1, different markers
MediaRemux is lossless by default. When the requested container cannot hold the streams by stream copy, the file is **refused**, not re-encoded.

| Outcome | Where it prints | Marker | Exit |
| --- | --- | --- | --- |
| Success | stdout | `OK <path>  (<container>, <mode>, lossless=<bool>, <n> bytes)` | contributes 0 |
| Skipped | stdout | `SKIP <path>` | contributes 0 |
| Refused (not lossless) | **stderr** | `REFUSED <name>: <reason>` | **1** |
| Failed (ffmpeg / IO error) | **stderr** | `FAILED <name>: <reason>` | **1** |

Both refusals and failures are counted in the final stdout line, `Finished: <n> ok, <n> skipped, <n> failed/refused`, and both make the process exit `1`. **A stdout-only parser sees the counts but not the reason** — always capture stderr too.

A refusal is a correct, deliberate result: it means "I cannot do this without losing quality." A failure means something broke. Check the marker before assuming a bug.

### Forcing AVI
`--to avi` is almost always refused. AVI has no B-frame timestamp model, no H.265 support and no subtitle support, so H.264/HEVC sources cannot be copied into it:

```
:: Windows
.\app.bat remux "C:\Media\episode.flv" --to avi
REM -> REFUSED on stderr, exit 1

.\app.bat remux "C:\Media\episode.flv" --to avi --allow-reencode
REM -> takes the re-encode path (libx264 -crf 18 + aac 192k), reports lossless=False
```

```bash
# Linux / macOS
./app.sh remux "/home/user/media/episode.flv" --to avi
# -> REFUSED on stderr, exit 1

./app.sh remux "/home/user/media/episode.flv" --to avi --allow-reencode
# -> takes the re-encode path (libx264 -crf 18 + aac 192k), reports lossless=False
```

`--to auto` will never pick AVI. Only force it when a legacy player genuinely requires it, and accept that the output is no longer lossless.

### Subtitles disappeared after converting to MP4
Expected, and reported in advance. MP4 can only carry `mov_text` subtitles; SRT/ASS/PGS/VobSub and friends cannot be copied into it, so they are **dropped**. Ask first:

```
:: Windows
.\app.bat plan "C:\Media\movie.mkv" --json
```

```bash
# Linux / macOS
./app.sh plan "/home/user/media/movie.mkv" --json
```

A non-empty `droppedStreams` array (with a matching entry in `warnings`) is the warning. Fix: target Matroska instead, which keeps every track:

```
:: Windows
.\app.bat remux "C:\Media\movie.mkv" --to mkv --out-dir "C:\Media\out"
```

```bash
# Linux / macOS
./app.sh remux "/home/user/media/movie.mkv" --to mkv --out-dir "/home/user/media/out"
```

Note that `--to auto` only falls back to MKV when a **video or audio** stream would not fit; subtitles alone do not trigger the fallback, they are dropped with a warning.

### `ERROR: No convertible media found at: <path>`
The directory contains no file with a supported extension. The error prints the full supported list. Common causes:

- `--no-recursive` was passed and the media sits in subfolders — drop the flag.
- The files use an extension outside the 22 supported ones (`.flv .mp4 .m4v .mkv .mov .avi .wmv .webm .ts .m2ts .mts .mpg .mpeg .3gp .ogv .asf .rm .rmvb .divx .vob .f4v .m2v`).
- The path pointed at the wrong directory — see relative paths below.

A single file with an unsupported extension produces the same message.

### `ERROR: File not found:` / `ERROR: Path not found:` — always pass ABSOLUTE paths
**Both launchers `cd` to the project root before running Python** (`cd /d "%~dp0"` in `app.bat`, `cd "$ROOT"` in `app.sh`). A relative path is therefore resolved against `MediaRemux/`, not against the shell's working directory — so `remux ./media` looks inside the app folder and almost never finds what you meant.

```
:: Windows - wrong, then right
.\app.bat remux ".\ShowName"
.\app.bat remux "C:\Media\ShowName"
```

```bash
# Linux / macOS - wrong, then right
./app.sh remux "./ShowName"
./app.sh remux "/home/user/media/ShowName"
```

Agents should pass absolute, quoted paths for every `remux`, `plan`, `probe` and `--out-dir` argument. On Git Bash for Windows, a leading `/` is rewritten (`/foo/x.mkv` becomes `C:/Program Files/Git/foo/x.mkv`) — use `C:/Media/x.mkv` instead.

### `app.bat --cli` just prints the usage text
That is current behaviour. `--cli` and `--no-gui` only steer the launcher away from the GUI; they are stripped from argv before parsing, so `--cli` on its own leaves no command and the CLI prints the banner plus usage (exit 0). Pass a real subcommand: `app.bat remux <dir>`, `app.bat plan <file>`, and so on.

### The command returned instantly with no output, or a window appeared
The launcher was invoked with no arguments or with `--gui`, so the GUI was started and detached (Windows: a throwaway VBS shim + `pythonw.exe`; Linux: `setsid`/`nohup`). Always pass a subcommand in a headless or agent session.

### `MediaRemux.lnk` / `MediaRemux.desktop` stopped working after moving the folder
Both store **absolute paths** — the shortcut points at `venv\Scripts\pythonw.exe` and `gui\app.py`, and the desktop entry is rendered from `packaging/mediaremux.desktop.in` with `@ROOT@` substituted. Moving or renaming the project folder orphans them (the shortcut may also still carry a stale icon).

Fix: re-run deploy for this OS.

```powershell
# Windows
.\deploy.ps1
```

```bash
# Linux
./deploy.sh
```

Both entries are gitignored, so a fresh clone will not have them until deploy runs. The same applies after restoring the folder from a backup to a different path.

### `ERROR: node_modules/ffmpeg-static is missing`
The launcher refuses to start without the npm FFmpeg packages. Either deploy never ran, or the checkout was copied from the other OS — `npm install` then reports "up to date" while keeping the wrong-platform binary. Deploy detects that and runs `npm rebuild ffmpeg-static ffprobe-static`; you can also delete `node_modules/` and re-deploy.

```powershell
# Windows
.\deploy.ps1
```

```bash
# Linux
./deploy.sh
```

If `npm install` cannot reach the registry, check network/proxy/firewall and retry. Do not install a system ffmpeg as a workaround — the app deliberately uses its own copy.

The related `ERROR: npm reported FFmpeg paths that are not on disk - run deploy for this OS.` (and `resolve_bins.js did not return ffmpeg/ffprobe paths`) come from `resolve_tools()` inside the engine and mean the same thing. Confirm what is actually being used with:

```
:: Windows
.\app.bat paths --json
```

```bash
# Linux / macOS
./app.sh paths --json
```

If those paths point into `%LOCALAPPDATA%\mediaremux\` or `~/.cache/mediaremux/` rather than `./node_modules`, the project lives on a `noexec` mount and the binaries were mirrored into the cache automatically — that is normal and nothing needs fixing. If the mirror also fails, make the cache directory writable and executable.

### Argparse error with no `ERROR: ` prefix
Most CLI errors are one line, `ERROR: <msg>` on stderr. Argument-parsing errors are the exception: they print a bare `usage:` / `error:` block with no prefix, and still exit 1. The two common causes:

- `--json` passed to `remux` — `--json` is per-subcommand and exists on `plan`, `probe` and `paths` only. Parse `remux` stdout instead.
- An invalid `--to` value — the choices are exactly `auto`, `mp4`, `mkv`, `avi`.

## Logging

| File | Use |
| --- | --- |
| `logs/remux_<ts>.log` | Per-file detail |
| `logs/summary_<ts>.txt` | Totals |
| `logs/changelog.md` | Project history |

`remux_*.log` and `summary_*.txt` are written by GUI batches (`run_batch()`). The **CLI reports to stdout/stderr instead of writing a log file**, so capture both streams when running it from an agent.

## Large-batch smoke test

Use this to confirm a deployment survives a real batch rather than a single file. It works on any folder of supported media; nothing is restricted to a particular layout or extension.

1. Point at a directory holding a large number of media files (hundreds is a useful scale — a single directory, or a tree with `--no-recursive` omitted).
2. Deploy for your OS.
3. Run the GUI (`./app.sh` / `app.bat`), or `app.bat remux "<absolute folder>"` / `./app.sh remux "<absolute folder>"` for headless.
4. Check the discovered count against what you expect the folder to contain — the CLI prints it as `Files     : <n>`, the GUI as `Media found: <n>`.
5. Confirm `Failed: 0` in `logs/summary_*.txt` (GUI batches), or `Finished: … 0 failed/refused` from the CLI. Exit code `0` means zero failures **and** zero refusals.

A mixed batch is the useful case: sources that copy losslessly and sources that would need a re-encode exercise both the copy path and the refusal path in one run. Run it once without `--allow-reencode` (expect refusals to be counted as failures) and once with it (expect `lossless=False` on the affected files and `Failed: 0`).
