# MediaMGMT — Media Management Suite

Five desktop media tools for **Windows and Linux**, built to one deliberate, shared architecture. Each app does one job well, ships a branded Tkinter GUI for humans and a headless CLI for scripts and agents, and installs every dependency inside its own folder.

| App | Job | One-line summary |
|---|---|---|
| **MediaMerge** | Join | Concatenates 2+ videos, stream-copying when the inputs match and re-encoding only when they don't |
| **MediaRemux** | Convert container | Lossless container conversion (`ffmpeg -c copy`) — MP4 when every stream fits, otherwise MKV |
| **MediaRename** | Rename | Season-folder aware batch renamer: injects `S##E##` codes or a show-title prefix, with preview and undo |
| **MediaShrink** | Compress | Re-encodes to 1080p H.265 (HEVC) 10-bit + AC3 5.1 with a size estimate before you start |
| **MediaSplitter** | Split | Cuts one video into 2–5 segments, frame-accurate or keyframe-fast |

All five are **version 1.0**.

---

## Installation

### Prerequisites

Install these once, system-wide. Everything else is handled per-app by the deploy scripts.

| | Windows | Linux (Debian/Ubuntu) |
|---|---|---|
| **Python 3.10+** | [python.org](https://www.python.org/downloads/) — **tick "tcl/tk and IDLE"** and "Add to PATH" | `sudo apt install python3 python3-venv python3-tk` |
| **Node.js 18+** | [nodejs.org](https://nodejs.org/) LTS (includes npm) | `sudo apt install nodejs npm` |

Node is required by **MediaMerge**, **MediaRemux**, **MediaShrink** and **MediaSplitter** — all four source FFmpeg from the same npm packages (`ffmpeg-static` + `ffprobe-static`). Only **MediaRename** needs no FFmpeg at all, since it only renames files.

> **Tcl/Tk is not optional.** Every GUI is Tkinter. On Windows, a Python installed without the tcl/tk component produces an interpreter where `import tkinter` succeeds but opening a window fails. Each app's deploy catches this by building a real Tk window, not just importing the module.

### Windows

```powershell
cd C:\path\to\MediaMGMT
.\deploy.ps1
```

### Linux

```bash
cd /path/to/MediaMGMT
chmod +x deploy.sh
./deploy.sh
```

Files copied from Windows or a network share arrive without the execute bit, so the Linux script makes the five per-app `deploy.sh` scripts executable first. It tries as your own user and **only prompts for your password if that is not permitted** — so on a normal local checkout it runs straight through.

Both scripts also accept a subset, which is handy when you only want one application:

```powershell
.\deploy.ps1 MediaRemux MediaRename
```

```bash
./deploy.sh MediaRemux MediaRename
```

A failing application does not stop the others — each result is reported in a summary at the end, and the script exits non-zero if anything failed.

### What deploy does

For each of the five apps, it runs that app's own one-shot deploy script, which:

1. Creates a project-local **`./venv/`** and installs its `requirements.txt` through the venv's `python -m pip`
2. Runs **`npm install`** into `./node_modules/` for the four apps that use FFmpeg
3. Creates the runtime folders (`output/`, `logs/`, `debug/`, …)
4. Verifies the venv can build a **real Tk window** and that the **headless CLI answers**
5. Generates the branded double-click entry point — **`<App>.lnk`** on Windows, **`<App>.desktop`** on Linux — and refreshes the OS icon cache

Nothing is installed system-wide. Deleting an app's folder removes it completely.

### Re-run deploy after moving anything

Shortcuts and virtualenvs both store **absolute paths**. Moving or renaming a folder orphans the `.lnk`/`.desktop` (icon reverts to generic, double-click stops working) and can break `pip` inside the venv. Re-running deploy repairs both — it is idempotent and safe to run any time.

---

## Usage — for people

Double-click the branded shortcut in the app's folder:

| App | Windows | Linux |
|---|---|---|
| MediaMerge | `MediaMerge.lnk` | `MediaMerge.desktop` |
| MediaRemux | `MediaRemux.lnk` | `MediaRemux.desktop` |
| MediaRename | `MediaRename.lnk` | `MediaRename.desktop` |
| MediaShrink | `MediaShrink.lnk` | `MediaShrink.desktop` |
| MediaSplitter | `MediaSplitter.lnk` | `MediaSplitter.desktop` |

Or from a shell, with no arguments:

```powershell
.\app.bat            # Windows
```

```bash
./app.sh             # Linux
```

> **Why a shortcut and not the `.bat`/`.sh`?** Windows draws *every* `.bat` file from one global association (`imageres.dll,-68`) — a batch file cannot carry its own icon, and Linux file managers treat `.sh` the same way. The generated shortcut is the only launcher that can display the app's icon, and it starts the GUI with no console window at all.

---

## Usage — for scripts and agents (CLI)

**Routing is identical in all five apps: no arguments or `--gui` opens the GUI; any other argument runs headless.** An automated caller must always pass a subcommand.

```powershell
.\app.bat <command> [...]     # Windows
```

```bash
./app.sh <command> [...]      # Linux
```

### Step 0 — detect the OS first

Never guess, never try both families, never mix them in one session.

```powershell
if ($env:OS -eq "Windows_NT") { "windows" }   # -> use .\deploy.ps1 and .\app.bat
```

```bash
uname -s                                       # prints Linux -> use ./deploy.sh and ./app.sh
```

### Command surface

| App | Commands |
|---|---|
| **MediaMerge** | `merge <f1> <f2> [...]` · `queue` · `queue-show` · `probe <file> [--json]` · `paths [--json]` · `help` |
| **MediaRemux** | `remux <file\|dir> [--to auto\|mp4\|mkv\|avi] [--out-dir D] [--dry-run] [--allow-reencode]` · `plan <file> [--json]` · `probe <file> [--json]` · `paths [--json]` · `help` |
| **MediaRename** | `scan <path>` · `rename <path> --yes [--dry-run]` · `prefix <path> -t TEXT --yes` · `undo [ID] --yes` · `history` · `--help` |
| **MediaShrink** | `shrink <file\|dir> [--level 0-100] [--out-dir D]` · `estimate <file> [--json]` · `probe <file> [--json]` · `paths [--json]` · `help` |
| **MediaSplitter** | `split <file> --at <t1,t2> [--mode precise\|copy] [--out-dir D]` · `probe <file> [--json]` · `paths [--json]` · `help` |

### Output contracts

Four of the five honour a common machine contract:

| Contract | Detail |
|---|---|
| **Banner** | One line, at most once: `<App> CLI v1.0` |
| **JSON purity** | `--json` modes print **only** JSON on stdout; every human-readable note goes to stderr. Safe to pipe straight into a parser |
| **Progress** | Streaming commands emit `PROGRESS <index> <percent>` on stdout — stable format, safe to poll |
| **Exit codes** | `0` success, non-zero failure. Errors are `ERROR: <msg>` on **stderr** |

> **MediaRename is the exception.** It is a Typer + Rich CLI: no banner, no `--json`, no `PROGRESS`, and its stdout is colour and box-drawing meant for humans. Parse it defensively or import its engine directly. This is documented in [MediaRename/AGENTS.md](MediaRename/AGENTS.md).
>
> **MediaMerge emits no `PROGRESS`** — it drives FFmpeg with `spawnSync`, so never poll it for incremental output.

### Examples

```powershell
# Windows
.\MediaSplitter\app.bat probe "C:\Media\show.mkv" --json
.\MediaRemux\app.bat plan "C:\Media\clip.flv" --json
.\MediaRename\app.bat scan "C:\Media\ShowName"
.\MediaShrink\app.bat shrink "C:\Media\movie.mkv" --level 60
```

```bash
# Linux
./MediaSplitter/app.sh probe "/home/user/media/show.mkv" --json
./MediaRemux/app.sh plan "/home/user/media/clip.flv" --json
./MediaRename/app.sh scan "/home/user/media/ShowName"
./MediaShrink/app.sh shrink "/home/user/media/movie.mkv" --level 60
```

Each app carries an **`AGENTS.md`** with a full tool-calling reference: OS detection, preflight, every command and flag, output contracts, copy-pasteable recipes, and failure modes — followed by development guidance.

---

## Architecture — one design, five apps

The similarity across these apps is deliberate. Learn one and you can operate, deploy, and modify all five.

### Every app has the same shape

```
<App>/
├── app.bat / app.sh              OS launchers: preflight, env contract, GUI-vs-CLI routing
├── deploy.ps1 / deploy.sh        one-shot setup for that OS
├── <App>.lnk / <App>.desktop     branded double-click entry (generated by deploy)
├── images/icon.ico + icon.png    the only branding assets
├── packaging/*.desktop.in        @ROOT@ template rendered by deploy.sh
├── venv/                         project-local Python
├── node_modules/                 project-local FFmpeg (4 of 5 apps)
├── AGENTS.md  README.md
├── logs/changelog.md
└── debug/troubleshooting.md
```

### Shared conventions

- **Project-local dependencies only.** Every app installs into its own `./venv/` and `./node_modules/`. No system-global packages, and no reliance on a system FFmpeg.
- **Launcher routing.** No arguments or `--gui` → GUI; anything else → CLI. `app.bat` forwards with `%*` in every branch, never `%1..%9`.
- **Diagnostics on stderr.** Launcher errors are `echo ERROR: ... 1>&2` so `--json` stdout stays parseable.
- **Branded entry points.** `.bat`/`.sh` cannot carry an icon, so deploy generates a `.lnk`/`.desktop` that can — and refreshes the OS icon cache so it appears immediately.
- **`pip` via `python -m pip`, always.** Never `venv/bin/pip` or `venv\Scripts\pip.exe`; those shims hard-code their creation path and fail silently once a folder moves.
- **Cross-OS venv repair.** A venv carried over from the other OS, or one whose pip no longer resolves, is detected and rebuilt rather than failing later.
- **Real Tk verification.** Deploy builds an actual Tk window. `import tkinter` succeeding is not sufficient — Python 3.13 venvs on Windows import it fine but fail at `Tk()`.
- **Parity is mandatory.** Any launcher or deploy change lands in both the `.sh` and the `.ps1`/`.bat` side in the same change.

### Shared GUI theme

Every GUI is Tkinter on one palette, so the suite reads as one product:

| Role | Value |
|---|---|
| Window background | `#1a1d23` |
| Card / section | `#232833` |
| Input / dropdown | `#2b3140` |
| Primary text | `#e8eaed` |
| Secondary text | `#9aa3b2` |
| Accent (progress bar only) | `#3d8bfd` |
| Activity log | `#d7dde8` on `#12151a` |

Four rules keep them consistent: a neutral dark background, never colour-tinted; a near-white title; **buttons stay neutral — the primary action is weighted with a semibold font, not a coloured fill**; and exactly one accent hue, used only on the progress bar. Layout is `LabelFrame` cards with a `ScrolledText` activity log in Consolas 9.

### Where they intentionally differ

| App | Engine | FFmpeg source | CLI entry |
|---|---|---|---|
| MediaMerge | Node | npm `ffmpeg-static` | `cli/index.js` |
| MediaRemux | Python | npm `ffmpeg-static` | `cli/index.py` |
| MediaRename | Python | none — it only renames | `scripts/app.py` (Typer) |
| MediaShrink | Python | npm `ffmpeg-static` | `cli/index.py` |
| MediaSplitter | Node | npm `ffmpeg-static` | `cli/index.js` |

The CLI language follows the engine: an app whose domain logic is Python gets a Python CLI. **MediaSplitter is the reference implementation** — the cleanest probe layer, error handling, and process hygiene. **MediaRename is the one outlier**, both in CLI style (Typer/Rich) and in risk profile.

> **MediaRename moves the user's files.** The other four read media and write new output; a bug there wastes CPU. MediaRename renames a library in place. Its dry-run, collision guard, and per-file undo journal are load-bearing safety equipment — it flushes an undo manifest after **every** rename so an interrupted batch stays fully reversible.

---

## Documentation map

| Scope | Files |
|---|---|
| **Suite** | `README.md` (this file) · `AGENTS.md` · `LICENSE` · `logs/changelog.md` · `debug/troubleshooting.md` |
| **Per app** | `<App>/README.md` · `<App>/AGENTS.md` · `<App>/logs/changelog.md` · `<App>/debug/troubleshooting.md` |

Each `AGENTS.md` follows the same two-part structure: **Part 1 — Using the CLI** (mandatory OS detection, preflight, commands, contracts, recipes, failure modes) and **Part 2 — Developing** (architecture, platform rules, invariants, workflow, testing checklist).

---

## License

Released under the **MIT License** — see [LICENSE](LICENSE) for the full text.

**FFmpeg is not bundled here.** The four applications that need it fetch static `ffmpeg` /
`ffprobe` builds at deploy time through the npm packages `ffmpeg-static` and `ffprobe-static`,
into each application's own `node_modules/`. Those binaries carry their own licenses (FFmpeg is
LGPL or GPL depending on build configuration) and are invoked as separate processes through
FFmpeg's documented command-line interface. Python dependencies are likewise installed at deploy
time from PyPI into each application's own `venv/`. If you redistribute an *already-deployed*
copy — one with `node_modules/` populated — you are redistributing those binaries and are
responsible for their license terms.

---

## Screenshots

### MediaMerge

Validate inputs, pick a strategy, merge. Stream-copies when the clips match; re-encodes to a common canvas when they don't.

![MediaMerge desktop GUI](MediaMerge/screenshots/desktopGUI.png)

### MediaRemux

Lossless container conversion. Picks MP4 when every stream fits, MKV otherwise, and refuses rather than silently re-encoding.

![MediaRemux desktop GUI](MediaRemux/screenshots/desktopGUI.png)

### MediaRename

Season-folder aware batch renamer with a full preview table — untick any row to leave that file alone. Every run is journalled and reversible.

![MediaRename desktop GUI](MediaRename/screenshots/desktopGUI.png)

### MediaShrink

Compress to 1080p HEVC 10-bit 5.1. Compression slider with a size estimate before the encode starts.

![MediaShrink desktop GUI](MediaShrink/screenshots/desktopGUI.png)

### MediaSplitter

Split one video into 2–5 segments with a scrubbing preview, draggable timeline, and frame-accurate or keyframe-fast cuts.

![MediaSplitter desktop GUI](MediaSplitter/screenshots/desktopGUI.png)
