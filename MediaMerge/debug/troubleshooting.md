# Troubleshooting

## Windows launch

### "Unknown Publisher" security warning when opening `app.bat`

Files copied from a NAS/network share (or downloaded) carry a **Mark-of-the-Web** (`Zone.Identifier` stream) that triggers this prompt. Fixes:

1. Re-run `.\deploy.ps1` — it unblocks all project files automatically
2. Or manually: `Get-ChildItem -Recurse | Unblock-File` from the project root
3. Prefer launching via **`MediaMerge.lnk`** — it targets the local `pythonw.exe` directly and never triggers the prompt

### Double-clicking `app.bat` flashes a console and no GUI appears

The launcher found a problem and printed an error into a console that closed immediately. Most common cause: the checkout came from another OS, so `./venv` is a **Linux venv** (no `venv\Scripts\python.exe`) and/or `node_modules` holds a **Linux ffmpeg** (no `ffmpeg.exe`). Run `.\deploy.ps1` — it now detects both, recreates a Windows venv, and re-fetches Windows binaries. To read launcher errors, run `.\app.bat` from a PowerShell/cmd window instead of double-clicking; GUI-branch errors also `pause` so the window stays open.

### `app.bat` misbehaves with garbled `'etlocal' is not recognized` errors

The file has LF (Unix) line endings — cmd.exe requires **CRLF** for batch files and mis-parses without it (eaten characters, comments executed as commands). Convert back to CRLF (e.g. in an editor, or re-copy the file). Keep `.bat`/`.ps1` CRLF and `.sh` LF.

### Console windows flash during merges from the GUI

Old builds spawned `node.exe` without `CREATE_NO_WINDOW`, so each job opened a console when the GUI was started from `pythonw` / the shortcut. Current `python/app_window.py` sets the flag — update the project if you still see flashes.

### A terminal window stays open behind the GUI / after closing it

Launch via `MediaMerge.lnk` (no console at all) or the current `app.bat` (its console closes immediately after starting `pythonw`). The GUI process exits when the Tk window closes; if a merge is running you are prompted first and the worker is terminated.

## Deploy / environment

### `Node.js not found` / `npm not found`

Install Node.js LTS from [nodejs.org](https://nodejs.org/) so both `node` and `npm` are on PATH. Then re-run:

- Windows: `.\deploy.ps1`
- Linux/macOS: `./deploy.sh`

### `Python not found`

Install Python 3 and ensure it is on PATH (`python`, `py`, or `python3`). Deploy creates `./venv/`. The branded GUI needs that venv; headless `merge` / `queue` only need Node (+ staged ffmpeg/ffprobe).

### `.\venv missing` when opening the GUI

Run deploy first. Interactive `app.bat` / `app.sh` (no args) launches `python/app_window.py` from the venv.

### `venv pip not found` / wrong-platform venv reused

A venv only works on the OS that created it: Windows venvs have `Scripts\pip.exe`, Unix venvs have `bin/pip`. Copying a checkout between machines (e.g. a Linux server ↔ a Windows desktop) leaves the other platform's venv behind.

**Both** deploy scripts now auto-remove wrong-platform or incomplete venvs and recreate a native one (`deploy.sh` since 1.3.0, `deploy.ps1` since 1.3.1). If you still hit the error:

```bash
cd /path/to/MediaMerge
rm -rf ./venv
./deploy.sh
```

### `pip install failed` after moving or renaming the project folder

A venv records its creation path. `venv\Scripts\pip.exe` (and `./venv/bin/pip`) embed the absolute path of the python that created them, so once the project directory moves they **fail silently with exit code 1 and no output**, while `python -m pip` from the same venv still works:

```powershell
.\venv\Scripts\pip.exe --version        # exit 1, prints nothing  => relocated venv
.\venv\Scripts\python.exe -m pip --version   # works
```

Both deploy scripts now probe pip **functionally** via `python -m pip` (never by file existence), recreate the venv when that probe fails, and drive every install through `python -m pip`. Re-running deploy is the fix:

```powershell
.\deploy.ps1        # Windows
```

```bash
./deploy.sh         # Linux/macOS
```

`pyvenv.cfg` shows whether a venv has been relocated — its `command = … -m venv <path>` line still names the original directory.

The same move also orphans `MediaMerge.lnk` (absolute `TargetPath` + `IconLocation`), which is why Explorer falls back to a generic icon. Deploy rewrites the shortcut from its own location.

### Incomplete empty `./venv` (only `bin/`, no pip)

Can happen after a partial delete or failed create. `deploy.sh` now detects “no `./venv/bin/pip`” and recreates. Manual fix: `rm -rf ./venv && ./deploy.sh`.

### `ensurepip failed` on some minimal Python builds

Install/enable venv support for your Python build, then re-run deploy. Headless merges do not require the Python venv — only the GUI does — but deploy still tries to finish the venv step.

### Tkinter / `_tkinter` missing

The GUI requires Tk. On Windows, reinstall Python with the **tcl/tk** option enabled. On Debian/Ubuntu: `sudo apt install python3-tk`. Then recreate `./venv` via deploy.

### `.\node_modules missing` when running the app

Deploy was not run (or failed). Run `deploy.ps1` / `deploy.sh` from the project root.

### PowerShell blocks `deploy.ps1`

If you see an execution-policy error:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Or run once:

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy.ps1
```

### Deploy script errors mentioning `empty` as a command

An older `deploy.ps1` draft could trip PowerShell parsing on strings like `(empty)`. Use the current script (single-quoted status messages) and re-run `.\deploy.ps1`.

### WSL `bash` opens but fails on Windows

A broken WSL install can make `bash` resolve to a non-working binary. Prefer:

- Windows: `.\deploy.ps1` and `.\app.bat`
- Real Linux: native `./deploy.sh` / `./app.sh`
- Git Bash (optional): `./deploy.sh` can work if Git Bash’s `bash` is first on PATH

### `npm install` fails downloading ffmpeg-static / ffprobe-static

These packages download platform binaries. Check network/proxy/firewall, then retry `npm install` from the project root. Do not install ffmpeg globally unless you want a separate system tool — the app uses the binaries under `node_modules` (and may stage copies under `~/.cache/mediamerge/bin`).

### Wrong-OS binaries in `node_modules` (e.g. Linux `ffmpeg` on Windows)

Re-run deploy **on the target OS** so the matching static build is fetched. Note `npm install` alone reports "up to date" and keeps the wrong binary — `deploy.ps1` detects a missing `ffmpeg.exe` and runs `npm rebuild ffmpeg-static ffprobe-static` to force the download. On Linux, delete `node_modules` and re-run `./deploy.sh` if the reverse happens.

### Python `pip install` fails inside venv

Delete `./venv` and re-run deploy so a clean venv is created. On Windows the interpreter must be `.\venv\Scripts\python.exe`; on Linux `./venv/bin/python`. Confirm `Pillow` installs (needed for PNG icons).

## Icons / window / taskbar

### `images/icon.ico` or `images/icon.png` missing

Both launchers refuse to start until both assets exist under `./images/`. Restore the files, then re-run `app.bat` / `app.sh`.

### Wrong icon in the taskbar (generic Python icon)

- Launch via `MediaMerge.lnk` or `.\app.bat` / `./app.sh` with **no args** (or `--gui`), not raw `python.exe` / `node`.
- Confirm the launcher exported icons: on failure you would see a missing-icon ERROR before the GUI opens.
- Windows uses AppUserModelID plus `iconbitmap` with `MEDIAMERGE_ICON_ICO`; unpin/re-pin the taskbar shortcut if an old pin cached the Python icon.
- For a fully frozen `.exe` with embedded icon (optional), package later with PyInstaller — not required for normal project use.

### Linux dock still shows a generic icon

1. Use the GUI launch (`./app.sh` / `--gui`) so the shell exports `MEDIAMERGE_ICON_PNG` and Tk sets `iconphoto`.
2. `app.sh` rewrites `packaging/mediamerge.desktop` on GUI start. Install it:

```bash
cp packaging/mediamerge.desktop ~/.local/share/applications/
update-desktop-database ~/.local/share/applications/ 2>/dev/null || true
```

3. Linux expects **PNG/SVG** for launchers — do not point `Icon=` at the `.ico` file.

### README does not show the icon

GitHub/GitLab render `images/icon.png` from the repo-relative path in `README.md`. Ensure the file is committed and the path is `images/icon.png`.

### `npm run legacy-merge` / scripts path errors

The legacy one-shot script lives at `scripts/merge.js` (not project root). Use `npm run legacy-merge` or `node scripts/merge.js`.

## CLI / merge

### `ffprobe failed … unknown error` on a NAS / network volume

Often the volume is mounted **`noexec`**, so binaries under `./node_modules` cannot run. Confirm:

```bash
./node_modules/ffprobe-static/bin/linux/x64/ffprobe -version; echo exit:$?
```

If that fails but Node itself works, current `cli/probe.js` stages copies to:

```text
${XDG_CACHE_HOME:-$HOME/.cache}/mediamerge/bin/{ffmpeg,ffprobe}
```

and executes from there. Re-run `./app.sh queue` after updating the project. Ensure `$HOME` is on an executable filesystem.

### `Need at least 2 input videos`

A merge operation requires two or more paths. Batch jobs with a single file are skipped when parsing `queue.txt`.

### `File not found` / `Missing input`

Use absolute paths, or paths relative to the **project root**. On Windows, prefer forward slashes in `queue.txt` (e.g. `C:/Videos/a.mkv`) or escaped backslashes.

On a NAS prefer host-native paths like `/mnt/media/...` — not GVFS desktop mounts like `/run/user/…/gvfs/smb-share:server=…` (colons break ffmpeg concat lists).

### `ffprobe failed` / `No video stream found`

The file may be corrupt, not a video, or an unsupported container. Confirm it plays in a normal player, then retry. Also check the `noexec` section above when stderr is empty (“unknown error”).

### Output looks stretched or letterboxed after re-encode

Mismatched resolutions trigger re-encode with **scale + pad** to a common even canvas. Pillarbox/letterbox is expected so aspect ratio is preserved. Identical resolutions usually allow stream copy instead.

### Audio missing on some clips

If some files have audio and others do not, the tool re-encodes. Mixed presence of audio is treated as a mismatch. Prefer sources that all include audio (or all omit it).

### Stream copy fails unexpectedly

Rare container/timestamp quirks can break concat+copy even when codecs match. Re-run after forcing a re-encode path by using inputs with a mild intentional mismatch, or open an issue with `ffprobe` JSON for each file.

### Batch queue does nothing

- Ensure `batch/queue.txt` exists (deploy creates it)
- Separate jobs with a **blank line**
- Each job needs ≥2 file lines
- `#` starts a comment line

Check parsing with:

- `.\app.bat queue-show`
- `./app.sh queue-show`

### Merged file not where expected

Outputs go to `./output/` unless you pass an absolute output name through the API. Interactive and queue modes always write under `output/`.

## Headless / agent CLI (v1.0)

### The GUI opens when a headless run was intended

Bare `app.bat` / `app.sh` (and `--gui`) launches the branded Tk window — that is the designed default for humans. For scripted or agentic use **always pass a subcommand**:

```text
.\app.bat merge a.mkv b.mkv        REM Windows
./app.sh merge a.mkv b.mkv         # Linux/macOS
```

The interactive **terminal** menu (not the GUI) is reached with `--cli` and no subcommand: `.\app.bat --cli` / `./app.sh --cli`.

### `merge requires at least 2 file paths` then exit 1

Fewer than two positional arguments reached the `merge` subcommand. Common causes: an unquoted path containing spaces got split, or a glob expanded to nothing. Quote every path and re-check:

```text
.\app.bat merge "C:/Media/part 1.mkv" "C:/Media/part 2.mkv"
./app.sh merge "/home/user/media/part 1.mkv" "/home/user/media/part 2.mkv"
```

Note the CLI-level message (`merge requires at least 2 file paths`, exit 1) is distinct from the engine-level `Need at least 2 input videos to merge` raised by `mergeVideos()`.

### `Unknown command: <x>` then exit 1

The subcommand is not one of `merge`, `queue` (alias `batch`), `queue-show` (alias `show-queue`), `probe`, `paths`, `help`. Usage is printed to stdout and the process exits 1. MediaMerge has **no** `--out-dir`, `--output`, `--level`, or `--mode` flag.

### `queue` printed failures but the exit code was 0

By design. `queue` catches per-job errors, prints `FAILED: <message>` to stderr, continues with the remaining jobs, and exits 0. Detect partial failure by parsing the closing summary line instead of the exit code:

```text
Batch finished: 3 ok, 2 failed
```

`queue` exits 1 only when `batch/queue.txt` itself cannot be read (`ERROR: Queue file not found`).

### A script is waiting for `PROGRESS` lines that never arrive

**MediaMerge does not emit `PROGRESS <index> <percent>`.** ffmpeg runs synchronously (`spawnSync` in `cli/probe.js` / `cli/merge.js`), so a merge produces no incremental output — only the probing header, one summary line per input, the `Strategy:` line, and a final `Done` line. Wait for process exit rather than polling stdout.

### `--json` produced no JSON / stdout was polluted by the banner

`--json` is a global flag but it only changes output for **`probe`** and **`paths`**; other subcommands ignore it and keep printing human-readable text. When it does apply, stdout is pure JSON and the banner is suppressed:

```text
.\app.bat probe "C:/Media/a.mkv" --json
.\app.bat paths --json

./app.sh probe /home/user/media/a.mkv --json
./app.sh paths --json
```

If a banner or note appears on stdout in `--json` mode, that is a regression — human-readable notes must go to stderr.

### `paths` reports an ffmpeg outside the project

Both entries from `paths --json` must resolve under `./node_modules/` or, on a `noexec` NAS mount, under `${XDG_CACHE_HOME:-$HOME/.cache}/mediamerge/bin/`. A path such as `/usr/bin/ffmpeg` or `C:\ffmpeg\bin\ffmpeg.exe` means the bundled binaries are missing or shadowed — MediaMerge never uses a system ffmpeg. Re-run deploy on the target OS.

### `probe <file> --json` exits 1 with `ERROR: File not found`

Relative paths are resolved against the **project root**, not the caller's working directory. Pass absolute paths, and prefer forward slashes on Windows. The error text goes to stderr, so stdout stays empty and safe to parse.

## Validated NAS run (2026-07-28)

| Check | Result |
| --- | --- |
| Host | A NAS over SSH, project checked out beside the media |
| Deploy | Linux `venv` + native `ffmpeg-static` after removing Windows leftover |
| Probe | Succeeded after noexec cache staging |
| Queue | 5 two-part jobs (`a`/`b`, `Pt 1`/`Pt 2`) |
| Strategy | Stream copy (matching mpeg4 + mp3) |
| Result | **5 ok, 0 failed** → `./output/merge_*.avi` |

```bash
cd /path/to/MediaMerge
./app.sh queue-show
./app.sh queue
```

## Platform notes

| Topic | Windows | Linux / macOS / NAS |
|-------|---------|--------------------------|
| Deploy | `deploy.ps1` | `deploy.sh` |
| GUI (icon) | `app.bat` exports `MEDIAMERGE_ICON_ICO` → Tk | `app.sh` exports `MEDIAMERGE_ICON_PNG` → Tk + `.desktop` |
| Headless CLI | `app.bat merge\|queue\|…` | `app.sh merge\|queue\|…` |
| Legacy merge | `npm run legacy-merge` → `scripts/merge.js` | same |
| venv scripts | `venv\Scripts\` | `venv/bin/` |
| noexec volumes | N/A (usually) | Auto-stage bins → `~/.cache/mediamerge/bin` |
| Launcher metadata | AppUserModelID + `.ico` + `MediaMerge.lnk` | `packaging/mediamerge.desktop` |
| Explorer/file-manager icon | `MediaMerge.lnk` (deploy.ps1) | `.desktop` entry in `~/.local/share/applications/` |
| GUI console behavior | `pythonw` via `start` — no console; window close = full exit | `Terminal=false` in `.desktop`; window close = full exit |
| Line endings in `queue.txt` | CRLF or LF both OK | LF preferred |
| Preferred media paths | `C:/Media/…` | `/home/user/media/…` or `/mnt/media/…` (not GVFS `smb-share:…`) |

Keep `node_modules` and `venv` machine-local — recreate them with deploy after cloning on another OS (native binaries differ).
