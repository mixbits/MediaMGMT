# Troubleshooting

Diagnostics for MediaShrink on **Windows** and **Linux**.

## Deploy

### Windows: `deploy.ps1` cannot run (execution policy)

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\deploy.ps1
```

Or:

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy.ps1
```

### Linux: `Permission denied` on `./deploy.sh` / `./app.sh`

```bash
chmod +x deploy.sh app.sh
./deploy.sh
```

### `python` / `python3` / `node` / `npm` not found

**Windows:** install Python 3.10+ from [python.org](https://www.python.org/downloads/) (enable **tcl/tk** + PATH) and Node.js LTS from [nodejs.org](https://nodejs.org/).

**Linux (Debian/Ubuntu example):**

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-tk nodejs npm
```

Then re-run `./deploy.sh` or `.\deploy.ps1`.

### Tkinter / `pythonw.exe` missing

- **Windows:** Repair/reinstall Python with Tcl/Tk; delete `venv\` and re-run `deploy.ps1` (needs `venv\Scripts\pythonw.exe`).
- **Linux:** Install `python3-tk`, delete `venv/`, re-run `./deploy.sh`.

### npm install fails or FFmpeg binaries missing

```bash
rm -rf node_modules package-lock.json   # Linux / Git Bash
npm install
node ./scripts/resolve_bins.js
```

On Windows PowerShell:

```powershell
Remove-Item -Recurse -Force .\node_modules -ErrorAction SilentlyContinue
Remove-Item -Force .\package-lock.json -ErrorAction SilentlyContinue
npm install
node .\scripts\resolve_bins.js
```

You should see two absolute paths (ffmpeg, then ffprobe). On Linux, deploy also `chmod +x` those binaries when needed.

### `media/` or `output/` missing

Both `deploy.ps1` and `deploy.sh` create **`media/`**, **`output/`**, `logs/`, and `debug/` (plus `.gitkeep` placeholders). Re-run deploy if folders were deleted.

### `Missing scripts/compressor.py`

Encode logic must live at `scripts/compressor.py`. `scripts/app.py` sits in the same folder and adds it to `sys.path`; `cli/index.py` adds `scripts/` to `sys.path` from the project root. Both import `compressor` from there.

## Launch

### Windows: custom icon (window / taskbar)

Icons live in **`images/icon.ico`** and **`images/icon.png`**. The running app applies them via Tkinter + AppUserModelID.

Double-click **`MediaShrink.lnk`** (no console). `app.bat` with **no arguments** (or `--gui`) runs the same GUI; with any other argument it runs the headless CLI instead. There is no `app.exe` in the current build.

If the window/taskbar icon is wrong:

1. Confirm `images/icon.ico` exists
2. Restart via `MediaShrink.lnk` or `app.bat` (not `python scripts\app.py`)
3. Pin the running MediaShrink window, not `scripts\app.py`

### `app.bat` shows a generic icon in Explorer

**This is expected and cannot be fixed on the `.bat` itself.** Windows draws *every* batch file from one global association:

```powershell
(Get-ItemProperty 'HKLM:\SOFTWARE\Classes\batfile\DefaultIcon').'(default)'
# C:\WINDOWS\System32\imageres.dll,-68
```

Batch files have no per-file icon metadata. Use **`MediaShrink.lnk`** — created by `deploy.ps1` — as the double-click entry point. The same applies to `app.sh` in Linux file managers; use `MediaShrink.desktop` there.

### Launcher icon disappeared after moving or renaming the project folder

`.lnk` and `.desktop` files store **absolute** paths. Relocating the project orphans the target *and* the icon path, so Explorer falls back to a generic icon and double-clicking fails.

Confirm the shortcut is stale:

```powershell
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$PWD\MediaShrink.lnk")
$s.TargetPath; $s.IconLocation
Test-Path $s.TargetPath          # False => stale
```

Fix — re-run deploy for your OS; it rewrites the shortcut from the script's own location:

```powershell
.\deploy.ps1        # Windows
```

```bash
./deploy.sh         # Linux
```

Do not hand-edit the shortcut; deploy owns it. If Explorer still shows the old icon after the paths are correct, flush the icon cache with `ie4uinit.exe -show`.

### Moved project: `pip` or console scripts fail from `venv/`

A relocated `venv/` keeps the creation path baked into `pyvenv.cfg` and the `Scripts/*.exe` shims. `pythonw.exe` still self-locates (so the GUI launches), but pip and entry-point scripts can break.

```powershell
Get-Content .\venv\pyvenv.cfg     # 'command = ... -m venv <old path>' => relocated
```

Re-run the deploy script; it rebuilds or repairs the venv and reinstalls `requirements.txt`.

### Linux: no icon / launcher

Run `./deploy.sh` to (re)render **`MediaShrink.desktop`** from `packaging/mediashrink.desktop.in` with `Icon=` pointing at `images/icon.png`. Mark it trusted/executable in your file manager if required (right-click → **Allow Launching**), or copy it to `~/.local/share/applications/`.

### Progress stuck at "Starting..." / encode never finishes

Older builds could deadlock when FFmpeg filled the stderr pipe. Current builds drain stderr on a side thread.

**Validated (2026-07-27):** progress % and the progress bar advance during a live encode after this fix.

If you still see a hang:

1. Close MediaShrink (confirm cancel if prompted)
2. End leftover `ffmpeg` / `python` / `pythonw` processes for this project
3. Relaunch via `app.bat` (Windows) or `./app.sh` (Linux)

### A console window flashes or stays open

**Windows:** use `MediaShrink.lnk` or bare `app.bat` (not `python scripts\app.py`) for normal GUI use. CLI subcommands run in your console on purpose — that is not a bug.

**Linux:** `./app.sh` detaches from a TTY via `setsid`/`nohup` when appropriate. `MediaShrink.desktop` sets `Terminal=false`.

## CLI (headless use)

The CLI is `cli/index.py` (Python). Reach it through the launchers — `app.bat <command>` on
Windows, `./app.sh <command>` on Linux. **No arguments or `--gui` opens the GUI instead**, so an
empty command line is not a CLI failure, it is a GUI launch.

### `ERROR: images\icon.ico is missing - required branding asset.` when running a CLI command

`app.bat` preflights the venv, `node_modules\ffmpeg-static\`, and **both** icons before it routes
anywhere — CLI invocations included. Restore `images/icon.ico` and `images/icon.png`, then re-run
`.\deploy.ps1`. Do not work around it by calling `venv\Scripts\python.exe cli\index.py` directly;
the launcher also sets the `MEDIASHRINK_*` environment contract.

### `ERROR: File not found: <path>` for a file that clearly exists

Both launchers `cd` to the project root before running, so **relative paths resolve against the
project folder, not your shell's current directory**. Always pass absolute paths:

```powershell
.\app.bat probe "C:\Media\Movie.mkv" --json
```

```bash
./app.sh probe "/home/user/media/Movie.mkv" --json
```

### `ERROR: No video files found at: <path>`

Either the folder holds no videos, or the extension is not recognized. Supported extensions:

```
.mkv .mp4 .m4v .mov .avi .wmv .webm .ts .m2ts
```

The message prints this list too. Remux or rename to a supported container.

### `ERROR: unknown command "..."`

Only these exist: `shrink`, `estimate`, `probe`, `paths`, `help`. The usage text is printed with
the error; exit code is 1.

### `ERROR: --level must be between 0 and 100 (got N)`

`--level` is the **compression slider**, not a CRF value. `0` = least compressed (CRF 16),
`100` = most compressed (CRF 32), default `50`. It is validated before any probing or encoding.

### `usage: estimate [--level LEVEL] [--json] file` with no `ERROR: ` prefix

Argument-parser errors (missing positional, unknown flag) are reported by argparse itself, so they
are **not** prefixed `ERROR: `. They still exit **1** — check the exit code, not just the prefix.

### `ERROR: Failed to resolve FFmpeg binaries via Node.js`

Binary resolution shells out to `node scripts/resolve_bins.js`. This means `node` is missing from
PATH or `node_modules/` is incomplete. Install Node LTS, re-run deploy, then confirm:

```powershell
.\app.bat paths --json
```

```bash
./app.sh paths --json
```

You should get one JSON object with two absolute paths inside `node_modules`.

### `--json` output will not parse

Only `paths`, `probe`, and `estimate` accept `--json`, and in those modes stdout is **pure JSON** —
every note goes to stderr. **`shrink` has no `--json`**; parse its stdout lines instead
(`PROGRESS <fileIndex> <percent>`, `OK <path>  (<size>)`, `Finished: <n> ok, <n> failed`). If JSON
is polluted, you are capturing stderr as well — redirect the two streams separately.

### `shrink` exited 1 but some files encoded

That is the contract: a batch continues past a failing file and returns **1 if any file failed**.
Reconcile the `OK ` lines on stdout against `FAILED <name>: ...` lines on stderr:

```powershell
.\app.bat shrink "C:\Media" --level 50 > shrink.log 2> shrink.err
Select-String -Path shrink.log -Pattern '^(OK |Finished:)'
Select-String -Path shrink.err -Pattern '^FAILED '
```

```bash
./app.sh shrink "/home/user/media" --level 50 > shrink.log 2> shrink.err
grep -E '^(OK |Finished:)' shrink.log
grep '^FAILED ' shrink.err
```

### No `PROGRESS` lines appear during `shrink`

- Very short sources can finish before the first tick.
- If the encode hangs with no progress at all, suspect a regression of the stderr-drain fix in
  `scripts/compressor.py` (see "Progress stuck at 'Starting...'" above) — the fix belongs in the
  engine, not in the CLI.
- Buffering is already handled: `cli/index.py` forces line-buffered stdout. If your harness still
  batches output, it is buffering on its own side.

## Encoding

### Progress stuck at 0%

- Very short files may finish before the first progress tick.
- Huge sources (multi‑GB) can spend time on the first keyframe pass — check the Activity log.
- Confirm antivirus / indexer is not locking files in `media/` or `output/`.

### "FFmpeg failed" in the activity log

Common causes:

- Source file is corrupt or has no video stream
- Disk full on the output drive
- Path too long / invalid characters (try a shorter output folder)

### Output is larger than expected

Move the slider toward **Most** (higher CRF). Estimates are heuristics — final size varies with film grain, FPS, and scene complexity. The encode always stays **1080P H.265 10-bit 5.1**.

After the 2026-07-27 calibrations against sample h264 and HEVC sources, mid-slider estimates should be much closer than early builds. Treat the number as approximate.

### Estimate was way higher than the final file

Common on **already-HEVC / x265** sources (files that were themselves encoded at a high-efficiency preset): an absolute CRF bitrate model overshoots because the file is already efficient.

Current estimator (2026-07-27 v3):

1. Scales by fitted frame size inside 1920x1080
2. For **HEVC sources**, anchors near ~40% of source size with a mild CRF slope
3. For other codecs (e.g. h264), uses source "fatness" + CRF blend

Refresh the estimate (or restart the app) after updating. Expect approximate numbers — grainy titles still vary.

### Audio is not surround on playback

The encode forces **6-channel AC3**. Players must support AC3 5.1. Try VLC or MPC-HC. If the source had fewer than 6 channels, FFmpeg upmixes/layouts to 5.1 as configured (`-ac 6`).

### App does not exit when the window closes

`scripts/app.py` calls `sys.exit(0)` after `mainloop()`. If a hung encode was cancelled mid-flight, wait a second for FFmpeg to terminate; use Task Manager / `kill` only if the process remains stuck.

## Getting more diagnostics

1. Confirm binaries: `.\app.bat paths --json` (Windows) / `./app.sh paths --json` (Linux), or `node ./scripts/resolve_bins.js`
2. Probe a file: `.\app.bat probe "<abs path>" --json` / `./app.sh probe "<abs path>" --json`
3. Compare expectation vs reality: `.\app.bat estimate "<abs path>" --level 50 --json` / `./app.sh estimate ... --json`
4. Optional estimate check: `venv` Python + `scripts/check_estimates.py` (from project root)
5. Note errors from the in-app Activity log into `debug/debug.txt` when asking for help
