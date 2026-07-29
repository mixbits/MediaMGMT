<h1 align="center">
  <img src="images/icon.png" alt="MediaSplitter icon" width="64" height="64">
  MediaSplitter
</h1>

<p align="center">Split one video into 2–5 segments with frame-accurate cuts — desktop GUI with visual timeline scrubbing, or headless CLI.</p>

<p align="center"><strong>Version 1.0</strong> · CLI banner <code>MediaSplitter CLI v1.0</code></p>

---

## What it does

MediaSplitter takes **one** video file and splits it into **2–5 output files**
(1–4 cut points). Pick the cut points visually on a scrubbing timeline with a
live ffmpeg-rendered preview, or pass them on the command line. Everything is
**local-first** and cross-platform: Windows, Linux, macOS, and a NAS or
headless Linux server over SSH (CLI mode).

Outputs land in `./output/<inputName>_<timestamp>/part_1_of_N`, `part_2_of_N`, …

MediaSplitter is version 1.0 and is usable headlessly by scripts and AI agents.

## Where dependencies live

**Everything installs inside the project directory.** No system-global
packages, no system ffmpeg.

| Dependency                | Location                     | Installed by            |
| ------------------------- | ---------------------------- | ----------------------- |
| ffmpeg / ffprobe binaries | `./node_modules/` (`ffmpeg-static`, `ffprobe-static`) | `deploy.ps1` / `deploy.sh` |
| Node engine deps          | `./node_modules/`            | `deploy.ps1` / `deploy.sh` |
| Python GUI deps (Pillow, sounddevice, numpy) | `./venv/` | `deploy.ps1` / `deploy.sh` |

The only things you need pre-installed on the machine are **Node.js 18+** and
**Python 3.9+** (with Tkinter for the GUI).

## Requirements

- Node.js 18+ (`node` and `npm` on PATH)
- Python 3.9+ (`python` on Windows / `python3` on Linux+macOS; Tk support
  required for the GUI — CLI mode works without it)
- The branding assets `images/icon.ico` and `images/icon.png` (both required;
  the launchers refuse to start without them)

## Quick start

**Windows**

```powershell
.\deploy.ps1        # one-shot: node_modules + venv + folders
.\app.bat           # GUI (headless launch, no console window)
.\app.bat help      # CLI usage
```

Deploy also creates **`MediaSplitter.lnk`** — a branded shortcut with the app
icon (`.bat` files cannot show custom icons in Explorer; the shortcut icon is
confirmed working on Windows 11). Double-click it for the nicest launch.
Re-run `deploy.ps1` if you move the project folder.

If PowerShell blocks the script, run:
`powershell -ExecutionPolicy Bypass -File .\deploy.ps1`

**Linux / macOS / NAS or headless server (SSH)**

```bash
chmod +x deploy.sh app.sh   # only needed after a zip/SMB copy strips the bit
./deploy.sh                 # one-shot: node_modules + venv + folders
./app.sh                    # GUI (desktop hosts)
./app.sh help               # CLI usage (works headless, e.g. over SSH)
```

Deploy also creates **`MediaSplitter.desktop`** — a branded launcher entry
with the app icon (`.sh` files cannot show custom icons in file managers).
Some desktops need a one-time right-click → *Allow Launching*; you can also
copy it to `~/.local/share/applications/` for the app menu.

## Usage

| Command | What it does |
| ------- | ------------ |
| `app.bat` / `./app.sh` | Launch the branded GUI |
| `app.bat --gui` / `./app.sh --gui` | Same |
| `… split <file> --at <t1,t2[,t3,t4]>` | Split at 1–4 cut points (2–5 segments) |
| `… split <file> --at 90,180 --mode copy` | Fast keyframe-aligned stream copy |
| `… split <file> --at 90 --out-dir C:\Media\out` | Override the output base folder |
| `… probe <file>` | Human-readable media summary |
| `… probe <file> --json` | Machine-readable probe (used by the GUI) |
| `… paths` / `… paths --json` | Resolved ffmpeg/ffprobe paths (possibly noexec-staged) |
| `… help` | Usage text |

Cut times accept plain **seconds** (`93.5`) or **`HH:MM:SS(.mmm)`**
(`00:01:33.500`). Cuts are sorted and deduplicated automatically; every cut
must fall strictly inside the video's duration.

## CLI / headless use

Everything the GUI does is available headlessly through the same engine — the
GUI itself shells out to `cli/index.js`. This makes MediaSplitter usable from
scripts, over SSH, and by AI agents. Use the launcher for
your OS; never call `node` directly, or you skip the dependency preflight and
the environment contract.

**Windows**

```powershell
.\app.bat help
.\app.bat probe "C:\Media\movie.mkv" --json
.\app.bat split "C:\Media\movie.mkv" --at 00:10:00,00:20:00
.\app.bat split "C:\Media\movie.mkv" --at 90,180,270 --mode copy --out-dir "C:\Media\out"
.\app.bat paths --json
```

**Linux / macOS / NAS or headless server (SSH)**

```bash
./app.sh help
./app.sh probe "/home/user/media/movie.mkv" --json
./app.sh split "/home/user/media/movie.mkv" --at 00:10:00,00:20:00
./app.sh split "/home/user/media/movie.mkv" --at 90,180,270 --mode copy --out-dir "/home/user/media/clips"
./app.sh paths --json
```

### Flags

| Flag | Applies to | Meaning |
| ---- | ---------- | ------- |
| `--at <t1[,t2,t3,t4]>` | `split` (required) | 1–4 cut points, seconds or `HH:MM:SS(.mmm)`, sorted + deduplicated |
| `--mode precise\|copy` | `split` | `precise` (default) re-encodes for frame-accurate cuts; `copy` stream-copies and snaps to keyframes |
| `--out-dir DIR` | `split` | Base folder for the job subfolder (default `./output/`) |
| `--json` | `probe`, `paths` | Print pure JSON on stdout; notes and errors go to stderr |
| `--gui` | launcher | Force the GUI (also the default when no arguments are given) |
| `--cli` / `--no-gui` | launcher | Force CLI routing; stripped before the command is parsed |

### Output contracts (stable — safe to parse)

- **Banner**: one line, at most once per run — `MediaSplitter CLI v1.0`.
- **JSON purity**: with `--json`, stdout carries only the JSON document; every
  human-readable note goes to stderr.
- **Progress**: `PROGRESS <segIndex> <percent>` lines on stdout during a split
  (`segIndex` 1-based, `percent` an integer 0–100). This is what drives the GUI
  progress bar.
- **Errors**: single line prefixed `ERROR: ` on stderr, naming the offending
  value.
- **Exit codes**: `0` when every segment succeeded, `1` on any validation error
  or failed segment.

Example split tail:

```
Plan  : 3 segments from 2 cut point(s)
--- segment 1/3 -> part_1_of_3.mp4
PROGRESS 1 100
  OK part_1_of_3.mp4 (12.4 MB, 600.000s)
Summary: 3 ok, 0 failed
```

Agent-oriented details — OS detection, preflight, recipes and failure modes —
live in [AGENTS.md](AGENTS.md).

## The GUI

1. **File row** — type a path or `Browse…`. The file is probed through the
   Node CLI and its resolution / codec / fps / audio / duration appear under
   the row.
2. **Preview pane** — shows the exact frame at the playhead, rendered by the
   bundled ffmpeg (single-frame extraction over a pipe). No OS media players
   are involved, so old AVI/mpeg4 sources preview exactly as well as they
   split. Scrubbing is debounced: only the latest position renders.
3. **Transport** — `⏮ −1s`, `◀ frame`, `▶ Play`/`⏸ Pause`, `frame ▶`, `+1s ⏭`.
   Frame step size is `1/fps` from the probe. Playback streams frames
   sequentially at a best-effort 10–15 fps with audio via `sounddevice`
   (approximate A/V sync; audio degrades gracefully to silent preview if
   PortAudio is unavailable).
   Keys: `←`/`→` frame step, `Shift+←`/`→` 1-second step, `Space` play/pause.
4. **Timeline** — click to seek, drag the playhead, click a cut marker to
   select it. Beside it: a live time readout plus an editable
   `HH:MM:SS.mmm` entry that seeks on Enter.
5. **Cuts** — `Add cut at playhead`, `Remove selected cut`, and a per-cut
   editable time entry (Enter applies). The segment table live-updates with
   each segment's start / end / duration. Hard limit: 4 cuts → 5 segments;
   duplicates and out-of-range cuts are rejected with a console message.
6. **Split row** — choose *Precise re-encode* or *Fast copy* (the keyframe
   caveat is shown for copy), then `Split video`. The button is disabled
   while a job runs. The progress bar tracks overall progress and the label
   shows per-segment progress ("Segment 2/4 — 63%"), driven by the CLI's
   `PROGRESS` lines.
7. **Console** — every line of subprocess stdout/stderr plus GUI diagnostics,
   with a `Clear log` button. Closing the window during a job asks for
   confirmation and terminates the worker.

The window sizes itself on first launch so every control fits on screen
(including scaled/high-DPI displays); maximizing grows the preview pane.

## Split modes

| Mode | What happens | Trade-off |
| ---- | ------------ | --------- |
| **precise** (default) | Each segment is re-encoded: `libx264 -preset medium -crf 20`, `aac 192k`, `yuv420p`, `+faststart`, `.mp4` output | Frame-accurate cuts; slower (real encode) |
| **copy** | Each segment is stream-copied (`-c copy`), keeping the source container extension | Very fast and lossless, **but cut points snap to the nearest keyframe** — on long-GOP sources a cut can land several seconds away from where you asked |

## Output naming

```
output/
  <inputBasename>_<YYYY-MM-DDTHH-MM-SS>/
    part_1_of_3.mp4
    part_2_of_3.mp4
    part_3_of_3.mp4
```

One subfolder per job (local timestamp). Copy mode keeps the source
extension (e.g. `part_1_of_3.mkv`).

## Project layout

```
MediaSplitter/
  images/               icon.png + icon.ico (user-supplied branding, required)
  cli/index.js          CLI entry: banner, argv routing, help
  cli/probe.js          binary resolution + noexec staging + ffprobe JSON
  cli/split.js          cut parsing, segment planning, ffmpeg execution, PROGRESS
  python/app_window.py  Tk GUI: preview, timeline, cuts, progress, console
  python/preview.py     ffmpeg frame-server + playback + audio preview helpers
  python/icons.py       window/taskbar icon helpers (env-var contract)
  packaging/            mediasplitter.desktop.in template (Linux)
  deploy.ps1|deploy.sh  one-shot bootstrap per OS
  app.bat|app.sh        entry launchers: validate, export env, route GUI/CLI
  MediaSplitter.lnk     branded Windows shortcut (created by deploy.ps1)
  output/               split results (created by deploy/launchers)
```

## More docs

- [logs/changelog.md](logs/changelog.md) — release history
- [debug/troubleshooting.md](debug/troubleshooting.md) — real failure modes and fixes
- [AGENTS.md](AGENTS.md) — two parts: **using** the MediaSplitter CLI as a tool
  (OS detection, command reference, output contracts, recipes, failure modes)
  and **developing** MediaSplitter (architecture, invariants, testing)

## Screenshots

<p align="center">
  <img src="screenshots/desktopGUI.png" alt="MediaSplitter desktop GUI" width="900">
</p>
