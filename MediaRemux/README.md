<h1 align="center">
  <img src="images/icon.png" alt="MediaRemux icon" width="64" height="64">
  MediaRemux
</h1>

<p align="center">Lossless container conversion - change a video's container without touching a single bit of its video or audio. Branded desktop GUI, or headless CLI.</p>

<p align="center"><strong>Version 1.0</strong> &middot; CLI banner <code>MediaRemux CLI v1.0</code></p>

---

## What it does

A **remux** is a container change with `ffmpeg -c copy`: the video and audio
bitstreams are copied **bit-for-bit** into a new wrapper. Nothing is decoded,
nothing is re-encoded, no quality is lost, and it runs at disk speed instead of
encode speed.

MediaRemux points that at one file or at a whole folder tree:

1. Find every supported media file under the path you give it (recursive by default).
2. Probe each file's streams with the bundled `ffprobe`.
3. Decide the best container that keeps **every** stream copyable.
4. Copy the streams into that container - beside the source file, or into `--out-dir`.
5. If no lossless path exists, **refuse the file and say why**. Never re-encode silently.

Everything is **local-first**: ffmpeg/ffprobe live in `./node_modules`, Python lives in
`./venv`, and nothing is installed system-wide. Works on Windows, Linux, macOS,
and on a NAS or headless Linux server over SSH (CLI mode).

MediaRemux is version 1.0 and is usable headlessly by scripts and AI agents.

## Container strategy: MP4, then MKV, and (reluctantly) AVI

`--to auto` is the default and it **never re-encodes**:

| Target | When it is used | Why |
| ------ | --------------- | --- |
| **MP4** | First choice under `auto`, whenever every video and audio stream can be copied into it | The best-supported container there is - phones, browsers, smart TVs, consoles. Gets `-movflags +faststart` so it can start playing before it finishes downloading. |
| **MKV** | The fallback under `auto`, whenever any stream would not fit in MP4 | Matroska accepts virtually every codec that exists, which makes it the **universal lossless fallback**. VP9, Vorbis, Opus, PCM, FLAC, and nearly every subtitle format copy in cleanly where MP4 rejects them. |
| **AVI** | Only when you explicitly pass `--to avi` | **Discouraged.** AVI is a 1992 container with no B-frame timestamp model, no H.265 support, and no subtitle support. H.264 and HEVC cannot be copied into it correctly, so asking for AVI usually means asking for a re-encode - which is no longer lossless. `auto` will never pick it. |

So the decision is simply: **the most compatible container that is still a pure
copy.** If both MP4 and MKV would work, MP4 wins on compatibility. If MP4 would
cost you a stream, MKV wins on fidelity.

### What "refused" means

If the container you asked for cannot hold your streams by copy, MediaRemux
**refuses the file** with a reason on stderr and exits `1`. It does not quietly
fall back to an encoder, because a silent re-encode is exactly the outcome a
remux tool exists to prevent.

To proceed anyway, pass `--allow-reencode`. The file is then encoded
(libx264 CRF 18 + AAC 192k), and every such file is reported with
`mode=reencode` and `lossless=False` so it is never a surprise.

Two examples:

- An FLV holding H.264 + AAC converts to **MP4** automatically, `lossless=true`.
- A WebM holding VP9 + Vorbis converts to **MKV**, because **Vorbis is not
  MP4-safe** - `auto` correctly rejects MP4 and still stays `lossless=true`.

Losslessness was verified by comparing bitstream hashes before and after
(`ffmpeg -i FILE -map 0:v:0 -c copy -f md5 -`): for both of the conversions
above, the video and audio stream MD5s were byte-identical across the remux.

### Supported inputs

22 extensions, matched case-insensitively:

```
.flv  .mp4  .m4v  .mkv  .mov  .avi  .wmv  .webm  .ts   .m2ts  .mts
.mpg  .mpeg .3gp  .ogv  .asf  .rm   .rmvb  .divx .vob   .f4v   .m2v
```

## Where dependencies live

**Everything installs inside the project directory.** No system-global packages,
no system ffmpeg, nothing resolved from PATH.

| Dependency | Location | Installed by |
| ---------- | -------- | ------------ |
| ffmpeg / ffprobe binaries | `./node_modules/` (npm `ffmpeg-static` + `ffprobe-static`) | `deploy.ps1` / `deploy.sh` |
| Python environment for the GUI and CLI | `./venv/` | `deploy.ps1` / `deploy.sh` |
| Python packages | `./venv/` only, from `requirements.txt` | `deploy.ps1` / `deploy.sh` |

FFmpeg comes from the npm packages `ffmpeg-static` and `ffprobe-static`. The CLI
is Python, because the engine is Python - `scripts/resolve_bins.js` is a tiny Node
helper that prints where npm put the binaries.

## Requirements

- **Python 3** with Tcl/Tk on PATH, used only as the *base* interpreter that
  creates `./venv`. `tkinter` is stdlib and is **not** pip-installable
  (Windows: the official python.org installer includes it; Debian/Ubuntu: the
  `python3-tk` OS package).
- **Node.js 18+** with npm, used by deploy to fetch the FFmpeg binaries into
  `./node_modules/`. Node is not needed at runtime beyond resolving those paths.
- The branding assets `images/icon.ico` and `images/icon.png` - both required;
  the launchers refuse to start without them.
- Write access to the destination folders and to the local temp/cache directory.

## Quick start

**Windows**

```powershell
.\deploy.ps1                 # one-shot: node_modules/ + venv/ + folders + shortcut
.\app.bat                    # GUI (headless launch, no console window)
.\app.bat help               # CLI usage
```

If PowerShell blocks the script, run:
`powershell -ExecutionPolicy Bypass -File .\deploy.ps1`

Deploy also creates **`MediaRemux.lnk`** - a branded shortcut carrying the app
icon, because `.bat` files cannot show a custom icon in Explorer. Double-click
it for the nicest launch. Re-run `deploy.ps1` if you move the project folder
(shortcuts store absolute paths).

**Linux / macOS / NAS (SSH)**

```bash
chmod +x deploy.sh app.sh    # only needed after a zip/SMB copy strips the bit
./deploy.sh                  # one-shot: node_modules/ + venv/ + folders + desktop entry
./app.sh                     # GUI (desktop hosts)
./app.sh help                # CLI usage (works headless, e.g. over SSH)
```

Deploy also renders **`MediaRemux.desktop`** from
`packaging/mediaremux.desktop.in` with absolute paths. Some desktops need a
one-time right-click -> *Allow Launching*; you can also copy it into
`~/.local/share/applications/` for the app menu.

### What deploy does

1. Create `logs/` and `debug/`.
2. Run `npm install` to fetch ffmpeg + ffprobe into `./node_modules/`, then
   verify them through `scripts/resolve_bins.js` and `-version`. A checkout
   copied from the other OS keeps the wrong-platform binary (npm reports
   "up to date"), so deploy detects that and runs `npm rebuild`.
3. Create or repair `./venv` and run `python -m pip install -r requirements.txt`
   **into that venv only**.
4. Verify the venv can build a real Tk window (`scripts/verify_tk.py`) and that
   the headless CLI actually runs (`cli/index.py help`).
5. Create the branded shortcut / desktop entry for this OS and refresh the icon cache.

## Launchers

`app.bat` and `app.sh` are the only entry points you should use. They validate
the bundled binaries, the venv and both icons, export the `MEDIAREMUX_*`
environment contract, create `logs/`, and then route:

| Arguments | Goes to |
| --------- | ------- |
| *(none)* | GUI |
| `--gui` | GUI |
| anything else | headless CLI (`cli/index.py`, inside `./venv`) |

## The GUI

```bash
./app.sh        # Linux / macOS
```

```bat
app.bat         REM Windows (console stays hidden)
```

- **Source folder** with a `Browse...` button - point it at any folder; the file
  count updates as you change options.
- **Convert to** dropdown: `auto` / `mp4` / `mkv` / `avi`.
- **Search subfolders** checkbox - on by default.
- **Allow re-encode (NOT lossless)** checkbox - off by default, and labelled
  that way on purpose.
- Progress bar plus a live console showing every engine line, and an
  **Open logs** button.
- `Start remux` / `Cancel`; closing the window mid-run asks for confirmation.

The GUI runs the same `gui/remux_engine.py` the CLI does, so the two can never
disagree about what is lossless.

## CLI / headless use

Use the launcher for your OS; never call `python cli/index.py` directly, or you
skip the dependency preflight and the environment contract.

**Windows**

```powershell
.\app.bat help
.\app.bat paths --json
.\app.bat probe "C:\Media\episode.flv" --json
.\app.bat plan  "C:\Media\episode.flv" --json
.\app.bat remux "C:\Media\ShowName" --dry-run
.\app.bat remux "C:\Media\ShowName" --to auto --out-dir "C:\Media\remuxed"
```

**Linux / macOS / NAS (SSH)**

```bash
./app.sh help
./app.sh paths --json
./app.sh probe "/home/user/media/episode.flv" --json
./app.sh plan  "/home/user/media/episode.flv" --json
./app.sh remux "/home/user/media/ShowName" --dry-run
./app.sh remux "/home/user/media/ShowName" --to auto --out-dir "/home/user/media/remuxed"
```

### Commands

| Command | What it does |
| ------- | ------------ |
| `app.bat` / `./app.sh` | Launch the branded GUI |
| `app.bat --gui` / `./app.sh --gui` | Same |
| `... remux <file\|dir>` | Remux one file, or every supported file under a directory |
| `... plan <file>` | Report the chosen container and whether it stays lossless - writes nothing |
| `... probe <file>` | Container, duration, size, and the full stream list |
| `... paths` | Resolved absolute ffmpeg/ffprobe paths |
| `... help` (also `-h`, `--help`) | Usage text |

### Flags

| Flag | Applies to | Meaning |
| ---- | ---------- | ------- |
| `--to auto\|mp4\|mkv\|avi` | `remux`, `plan` | Target container. Default `auto` (MP4 if everything fits, otherwise MKV) |
| `--out-dir DIR` | `remux` | Write outputs here instead of beside each source; collisions get `.2`, `.3`, ... |
| `--no-recursive` | `remux` | Only scan the top level of the directory |
| `--allow-reencode` | `remux` | Permit a non-lossless encode instead of refusing. Always reported |
| `--overwrite` | `remux` | Replace an existing destination instead of skipping it |
| `--dry-run` | `remux` | Probe and plan every file, print `COPY` / `REENCODE` / `REFUSE`, write nothing |
| `--json` | `plan`, `probe`, `paths` | Print pure JSON on stdout; notes go to stderr. **Not available on `remux`** |
| `--gui` | launcher | Force the GUI (also the default with no arguments) |
| `--cli` / `--no-gui` | launcher | Force CLI routing; stripped before the command is parsed |

Paths are resolved against the project root, because both launchers `cd` to
their own directory first. **Always pass absolute paths.**

### Output contracts (stable - safe to parse)

- **Banner**: one line, at most once per run - `MediaRemux CLI v1.0`. Suppressed
  in `--json` mode.
- **JSON purity**: with `--json`, stdout carries only the JSON document; every
  human-readable note goes to stderr.
- **Progress**: `PROGRESS <fileIndex> <percent>` lines on stdout during a remux
  (`fileIndex` 1-based; `percent` is `0` at the start of a file and `100` at the
  end).
- **Per-file result**: `OK <path>  (<container>, <mode>, lossless=<bool>, <n> bytes)`
  or `SKIP <path>` on stdout; `REFUSED <name>: <reason>` and
  `FAILED <name>: <reason>` on **stderr**.
- **Errors**: single line prefixed `ERROR: ` on stderr.
- **Exit codes**: `0` when nothing failed, `1` on any failure **or refusal**.

Example remux tail:

```
[1/2] episode.flv
PROGRESS 1 0
PROGRESS 1 100
OK C:\Media\episode.mp4  (mp4, copy, lossless=True, 148213760 bytes)

Finished: 2 ok, 0 skipped, 0 failed/refused
```

Agent-oriented details - OS detection, deploy preflight, JSON shapes, recipes
and failure modes - live in [AGENTS.md](AGENTS.md).

## Icons

| Surface | Asset | Applied by |
| ------- | ----- | ---------- |
| README title | `images/icon.png` | markdown |
| Tk window title bar | `icon.ico` (Windows) / `icon.png` | `gui/app.py` |
| Taskbar / dock | same | `gui/app.py` (`iconphoto` / `iconbitmap` + AppUserModelID `MediaRemux.App`) |
| In-window header | `images/icon.png` | `gui/app.py` |
| Explorer / file manager | `icon.ico` / `icon.png` | `MediaRemux.lnk` (deploy.ps1) / `MediaRemux.desktop` (deploy.sh) |

A raw `.bat` or `.sh` file cannot carry a custom icon, which is why deploy
generates the branded shortcut and desktop entry. Both store absolute paths -
re-run deploy after moving the folder.

## Project layout

| Path | Role |
| ---- | ---- |
| `app.bat` / `app.sh` | Entry launchers: preflight, env contract, route GUI vs CLI |
| `deploy.ps1` / `deploy.sh` | One-shot bootstrap per OS |
| `cli/index.py` | Headless CLI: banner, argv routing, `remux` / `plan` / `probe` / `paths` / `help` |
| `gui/remux_engine.py` | The engine: discovery, probing, container planning, copy execution, logging |
| `gui/app.py` | Tk GUI over the same engine |
| `packaging/mediaremux.desktop.in` | Linux desktop-entry template rendered by `deploy.sh` |
| `images/` | `icon.png` + `icon.ico` (both required) |
| `node_modules/` | Project-local `ffmpeg` / `ffprobe` from npm (created by deploy) |
| `scripts/resolve_bins.js` | Node helper printing the npm ffmpeg/ffprobe paths |
| `venv/` | Project-local Python environment (created by deploy; gitignored) |
| `logs/` | `remux_<ts>.log`, `summary_<ts>.txt`, `changelog.md` |
| `debug/` | `troubleshooting.md` |
| `screenshots/` | GUI screenshots |
| `scripts/` | `resolve_bins.js` (ffmpeg path resolver) and `verify_tk.py` (deploy Tk check) |
| `MediaRemux.lnk` / `MediaRemux.desktop` | Branded double-click entries (created by deploy; gitignored) |

After a fresh clone, run `deploy.ps1` or `deploy.sh` so that `node_modules/`,
`logs/`, `debug/` and `venv/` exist.

## Logging

| Artifact | Purpose |
| -------- | ------- |
| `logs/remux_<ts>.log` | Per-file trace (GUI batches) |
| `logs/summary_<ts>.txt` | Totals for a GUI batch |
| `logs/changelog.md` | Project history |

The CLI reports to stdout/stderr rather than writing a log file, so agents can
capture the run directly.

## More docs

- [AGENTS.md](AGENTS.md) - two parts: **using** the MediaRemux CLI as a tool
  (OS detection, preflight, command reference, output contracts, recipes,
  failure modes) and **developing** MediaRemux (architecture, invariants,
  testing)
- [logs/changelog.md](logs/changelog.md) - release and run history
- [debug/troubleshooting.md](debug/troubleshooting.md) - real failure modes and fixes

## License

FFmpeg is supplied by the `ffmpeg-static` / `ffprobe-static` npm packages; see
those packages for their build and licence details.
