<p align="center">
  <img src="images/icon.png" alt="MediaMerge app icon" width="128" height="128">
</p>

<h1 align="center">MediaMerge</h1>

<p align="center"><strong>Version 1.0</strong></p>

Cross-platform tool for merging multiple video files into one seamless output. It probes each input, validates compatibility (resolution, codecs, audio), then chooses **stream copy** when safe or **re-encode** when inputs differ.

MediaMerge is version 1.0 and exposes a headless CLI for scripted and agentic use — see [CLI / headless use](#cli--headless-use).

Launching with no arguments opens a **branded Tk window** so the OS window/taskbar/dock shows the project icon (`images/icon.ico` on Windows, `images/icon.png` on Linux). Scripted commands still run as a headless Node CLI.

Dependencies stay **inside the project** (with one runtime exception for NAS `noexec` volumes — see below):

| Runtime | Location |
|---------|----------|
| Node.js packages + bundled ffmpeg/ffprobe | `./node_modules/` |
| Runnable ffmpeg/ffprobe on `noexec` mounts | `${XDG_CACHE_HOME:-~/.cache}/mediamerge/bin/` (auto-staged) |
| Python packages (Tk shell, Pillow, ffmpeg-python) | `./venv/` |
| App icons | `./images/icon.png`, `./images/icon.ico` |
| Merged media | `./output/` |
| Batch merge queue | `./batch/queue.txt` |

## Requirements

- **Node.js** + **npm** on PATH
- **Python 3** with **Tkinter** on PATH (deploy creates `./venv/`; GUI needs Tk)
- System-wide ffmpeg is **not** required — `ffmpeg-static` / `ffprobe-static` ship inside `node_modules`
- On some NAS or network shares, the volume may be **`noexec`**. The CLI automatically copies `ffmpeg` / `ffprobe` into `~/.cache/mediamerge/bin` and runs them from there.

## Quick start

### Windows

```powershell
.\deploy.ps1
```

Then double-click **`MediaMerge.lnk`** (created by deploy — shows `icon.ico` in Explorer, opens the GUI with **no console window**) or run `.\app.bat`.

The GUI shows `images/icon.ico` on the window and taskbar (via AppUserModelID + `iconbitmap`). Closing the window fully exits the app — no background terminal remains.

`deploy.ps1` also **unblocks** project files (removes the "Unknown Publisher" security prompt that appears on files copied from a NAS/network share), replaces a Linux `venv`/ffmpeg leftover with Windows builds, and writes the shortcut.

### Linux / macOS (including a NAS or headless Linux server over SSH)

```bash
chmod +x deploy.sh app.sh
./deploy.sh
./app.sh
```

Opens the GUI with `images/icon.png` via Tk `iconphoto`. Optional dock/launcher entry:

```bash
cp packaging/mediamerge.desktop ~/.local/share/applications/
update-desktop-database ~/.local/share/applications/ 2>/dev/null || true
```

`deploy.sh` will:

1. Run `npm install` → `./node_modules/` (platform-native ffmpeg/ffprobe)
2. Create or repair `./venv/` and install `requirements.txt` (includes Pillow)
   - Removes a **Windows** `venv` leftover when run on Linux
   - Recreates an incomplete `venv` missing `./venv/bin/pip`
   - Falls back to `ensurepip` when needed (some minimal Python builds)
3. Create `./output/` and `./batch/queue.txt` if missing
4. Write `packaging/mediamerge.desktop` pointing at `images/icon.png`

Prefer running deploy and merges on the **host that owns the media filesystem** (e.g. over SSH on a NAS or headless Linux server, under `/home/user/media/...`). GVFS/`smb-share:…` paths contain `:` and can break ffmpeg concat when driven from a desktop client.

## Usage

| Action | Windows | Linux / macOS |
|--------|---------|---------------|
| Branded GUI (default) | `MediaMerge.lnk` (double-click), `.\app.bat`, or `.\app.bat --gui` | `./app.sh` or `./app.sh --gui` |
| Interactive terminal menu | `.\app.bat --cli` | `./app.sh --cli` |
| Merge specific files (headless) | `.\app.bat merge a.mkv b.mkv` | `./app.sh merge a.mkv b.mkv` |
| Run batch queue (headless) | `.\app.bat queue` | `./app.sh queue` |
| Show parsed queue | `.\app.bat queue-show` | `./app.sh queue-show` |
| Inspect a file | `.\app.bat probe a.mkv` | `./app.sh probe a.mkv` |
| Show bundled ffmpeg paths | `.\app.bat paths` | `./app.sh paths` |
| Help | `.\app.bat help` | `./app.sh help` |
| Force headless | `.\app.bat --cli …` | `./app.sh --cli …` |

### GUI window

- **Merge files…** — multi-select dialog, then Node merge pipeline
- **Process queue** / **Show queue** / **Help** — same as CLI subcommands
- Log pane streams stdout from the Node worker
- Optional CLI-args entry for power users

### Merge strategy

1. **Probe** each file (resolution, video codec, fps, audio codec/rate/channels)
2. If geometry + codecs + audio params all match → **concat demuxer + stream copy**
3. Otherwise → **re-encode** to a common even canvas (scale + pad), H.264 + AAC in `.mp4`

### Batch queue (`batch/queue.txt`)

- One media filepath per line; order is merge order
- A **blank line** starts a new merge operation
- Lines starting with `#` are comments
- Each operation needs **at least two** files
- Prefer **host-native absolute paths** (e.g. `/home/user/media/...` on Linux, `C:/Media/...` on Windows)

```text
# First job
C:/Media/part1.mkv
C:/Media/part2.mkv

# Second job
/home/user/media/ShowName/Season 1/ShowName S01E14a.avi
/home/user/media/ShowName/Season 1/ShowName S01E14b.avi
```

Validate before merging:

```bash
./app.sh queue-show
./app.sh queue
```

### Validated batch (2026-07-28)

On a NAS over SSH, five two-part episode jobs (`a`/`b` and `Pt 1`/`Pt 2` naming) were queued and merged via stream copy: **5 ok, 0 failed**. Outputs written under `./output/` (e.g. `merge_<firstInputStem>_….avi`).

## CLI / headless use

Every command below is the same Node CLI (`cli/index.js`, banner `MediaMerge CLI v1.0`) reached through the OS launcher. **Bare `app.bat` / `app.sh` opens the GUI** — pass a subcommand for headless work.

| Command | Flags | Result |
|---------|-------|--------|
| `app.bat` / `app.sh` | *(none)* | Branded GUI |
| `--gui` | — | Branded GUI |
| `--cli` | *(no subcommand)* | Interactive terminal menu |
| `merge <f1> <f2> [...]` | — | Headless merge, order preserved, **at least 2 inputs** |
| `queue` | — | Process every job in `./batch/queue.txt` |
| `queue-show` | — | Print the parsed queue operations (dry run) |
| `probe <file>` | `--json` | Media summary, or the raw probe object as JSON |
| `paths` | `--json` | Resolved bundled `ffmpeg` / `ffprobe` paths |
| `help` | — | Usage text |

`--json` is a **global** flag; `--cli` / `--no-gui` are stripped before the subcommand is parsed. There is no `--out-dir` — merged files always land in `./output/`.

### Output contracts

- `--json` modes print **pure JSON on stdout**; every human-readable note goes to stderr, so the output can be piped straight into a parser.
- Errors are prefixed `ERROR: ` on **stderr**.
- Exit `0` on success, non-zero on failure. **Exception:** `queue` keeps going after a failed job and still exits `0` — read the closing `Batch finished: N ok, M failed` line to detect partial failure.
- The banner is one line, `MediaMerge CLI v1.0`, printed at most once and never in `--json` mode.
- MediaMerge runs ffmpeg synchronously and does **not** emit incremental progress lines; a merge prints a probing header, one summary line per input, `Strategy: COPY` or `Strategy: REENCODE`, then a final `Done` line with the output path and size.

### Examples

```powershell
# Windows
.\app.bat probe "C:/Media/part1.mkv" --json
.\app.bat merge "C:/Media/part1.mkv" "C:/Media/part2.mkv"
.\app.bat queue-show
.\app.bat queue
.\app.bat paths --json
```

```bash
# Linux / macOS
./app.sh probe /home/user/media/part1.mkv --json
./app.sh merge /home/user/media/part1.mkv /home/user/media/part2.mkv
./app.sh queue-show
./app.sh queue
./app.sh paths --json
```

`probe --json` returns:

```json
{
  "path": "/home/user/media/part1.mkv",
  "format": "matroska,webm",
  "duration": 1423.104,
  "size": 734003200,
  "video": { "codec": "h264", "width": 1920, "height": 1080, "fps": 23.976, "pixFmt": "yuv420p" },
  "audio": { "codec": "aac", "sampleRate": 48000, "channels": 6 }
}
```

`audio` is `null` for silent files. Comparing two probes tells you in advance whether the merge will stream-copy (all of `video.width`, `video.height`, `video.codec` and the whole `audio` object match) or re-encode.

Agent-oriented conventions, failure modes, and development rules live in [`AGENTS.md`](AGENTS.md).

## Icons

| Asset | Role |
|-------|------|
| `images/icon.png` | README header; Linux window/`iconphoto`; `.desktop` `Icon=` |
| `images/icon.ico` | Windows Tk `iconbitmap` + taskbar grouping |

`app.bat` and `app.sh` **require** both icon files, export absolute paths as `MEDIAMERGE_ICON_ICO` / `MEDIAMERGE_ICON_PNG`, and (on Linux GUI launch) refresh `packaging/mediamerge.desktop`. The Tk shell (`python/icons.py`) reads those env vars when applying the window/taskbar icon, and falls back to `./images/` when launched directly (e.g. via the shortcut).

**File-explorer icons**: script files (`.bat`, `.sh`) cannot embed icons on either OS. The per-platform answer:

| OS | Explorer/launcher icon | Created by |
|----|------------------------|-----------|
| Windows | `MediaMerge.lnk` → `pythonw.exe` + `IconLocation=images\icon.ico` (consoleless GUI) | `deploy.ps1` |
| Linux | `packaging/mediamerge.desktop` → `Icon=images/icon.png` (copy to `~/.local/share/applications/`) | `deploy.sh` / `app.sh` |

## Project layout

```text
MediaMerge/
  images/icon.png, icon.ico
  screenshots/desktopGUI.png
  python/app_window.py, icons.py
  packaging/mediamerge.desktop(.in)
  deploy.ps1 / deploy.sh
  app.bat / app.sh          # validate + export icon paths, then GUI or CLI
  MediaMerge.lnk            # generated by deploy.ps1 — Explorer icon + consoleless GUI
  cli/index.js              # menu + argv routing, banner, --json handling
  cli/probe.js              # ffprobe wrapper, noexec bin staging, merge plan
  cli/merge.js              # ffmpeg concat copy or filter_complex re-encode
  cli/queue.js              # batch/queue.txt parser
  scripts/merge.js          # legacy one-shot three-clip merge
  batch/queue.txt
  output/
  node_modules/
  venv/
  requirements.txt
  package.json
  README.md
  AGENTS.md
  logs/changelog.md
  debug/troubleshooting.md
```

## Documentation

- Changelog: [`logs/changelog.md`](logs/changelog.md)
- Troubleshooting: [`debug/troubleshooting.md`](debug/troubleshooting.md)
- Agent / contributor notes: [`AGENTS.md`](AGENTS.md)

## Screenshots

### Desktop GUI

<p align="center">
  <img src="screenshots/desktopGUI.png" alt="MediaMerge desktop GUI — branded window with merge, queue, and log controls" width="720">
</p>
