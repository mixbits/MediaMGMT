# Troubleshooting

Real failure modes and their fixes. When you hit something new, add it here.

## Startup / deploy

### "node is not recognized" / "node not found on PATH"

Install Node.js 18+ from <https://nodejs.org> (Windows installer, or your
distribution's Node.js package). Then re-run the deploy script for your OS.

### "python is not recognized" / "python3 not found"

Windows: install Python 3.9+ from <https://python.org> — check **"Add python.exe
to PATH"** and keep the **tcl/tk** feature enabled.
Debian/Ubuntu: `sudo apt install python3 python3-venv python3-pip python3-tk`.

### GUI exits immediately with a Tkinter ImportError

Your Python build has no Tk support.

- Windows: reinstall Python from python.org with the tcl/tk option.
- Debian/Ubuntu: `sudo apt install python3-tk`.
- NAS / headless hosts: use CLI mode instead — `./app.sh split <file> --at …`
  works without Tk.

### deploy.ps1: "running scripts is disabled on this system"

PowerShell execution policy. Run once:

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy.ps1
```

### "Run .\deploy.ps1 first" / "Run ./deploy.sh first"

The launcher found no `node_modules/` (or no venv). Run the deploy script
**for the OS you are on** — never mix `.ps1`/`.bat` with `.sh`.

### Wrong-platform venv (checkout copied between Windows and Linux)

Symptom: `venv/Scripts/` exists on Linux (or `venv/bin/` on Windows), pip
errors, or `pyvenv.cfg` pointing at a `C:\…` Python on a Linux host.
Fix: just re-run the deploy script — both `deploy.ps1` and `deploy.sh` detect
wrong-platform and incomplete venvs and recreate them automatically. Manual
fix: delete `venv/` and re-run deploy.

### Fresh venv has no pip (minimal Python builds)

`deploy.sh` falls back to `python -m ensurepip --upgrade` automatically and
recreates the venv once if that fails. If it still dies, install
`python3-pip` / `python3-venv` and re-run `./deploy.sh`.

### GUI won't appear on Windows and there's no error (headless launch)

`app.bat` starts the GUI with `pythonw.exe` (no console), so a crash during
startup is invisible. To see the traceback, run the GUI attached to a
terminal:

```powershell
venv\Scripts\python.exe python\app_window.py
```

### app.bat / app.sh show a generic icon in Explorer / the file manager

That's a Windows/desktop limitation — `.bat` and `.sh` files cannot carry
custom icons. Use the branded entries instead, created by deploy:

- Windows: `MediaSplitter.lnk` (custom icon, launches with no console).
- Linux: `MediaSplitter.desktop` (custom icon; some desktops need a one-time
  right-click → "Allow Launching", or copy it to
  `~/.local/share/applications/`).

Both embed absolute paths — re-run the deploy script after moving the
project folder to regenerate them.

### Taskbar shows the Python icon instead of the MediaSplitter icon

The AppUserModelID must be set before the Tk window is created —
`app_window.main()` does this via `icons.set_app_user_model_id()`. If you see
the Python icon after modifying startup code, make sure nothing constructs a
Tk window before that call. A stale taskbar cache can also linger after icon
changes; sign out/in or restart Explorer to flush it.

## Binaries

### "unknown error" exit / ffmpeg won't run from node_modules (noexec mount)

Network shares and NAS volumes are often mounted `noexec`, so binaries under
the project's `node_modules/` cannot execute in place. The CLI detects this,
copies ffmpeg/ffprobe to `~/.cache/mediasplitter/bin/` (or
`$XDG_CACHE_HOME/mediasplitter/bin/`), chmods 755, and re-tests — you'll see a
`NOTE: … staging …` line. Check whether your mount is the culprit with:

```bash
mount | grep noexec
```

If staging itself fails, the error message shows both the original and the
staged path with the exact reason for each.

### Wrong-OS binaries in node_modules (checkout copied between machines)

`ffmpeg-static` downloads the binary for the OS that ran `npm install`. If you
copy the whole folder from Windows to Linux (or vice versa), the bundled
`ffmpeg`/`ffmpeg.exe` is for the wrong platform and every probe/split fails.
Fix: re-run the deploy script on the target machine — `npm install` fetches
the correct binaries. Verify with:

```bash
./app.sh paths --json    # or .\app.bat paths --json
```

## CLI usage (agents and scripts)

### "ERROR: Cut point … is outside the video"

Every cut must fall **strictly** inside `(0, duration)` — `0` and the exact
duration are both rejected. Probe first and read `.duration` (seconds, float):

```powershell
.\app.bat probe "C:\Media\movie.mkv" --json
```

```bash
./app.sh probe "/home/user/media/movie.mkv" --json
```

### "ERROR: Too many cut points: N (maximum is 4, producing 5 segments)"

By design: 1–4 cuts → 2–5 segments. To get more pieces, split again on one of
the output parts.

### "ERROR: Invalid cut time …" / "ERROR: split needs cut points"

`--at` is mandatory for `split` and consumes the next argument, so
`--at` alone (or `--at --mode copy`) fails. Values are plain seconds (`93.5`)
or `HH:MM:SS(.mmm)` (`00:01:33.500`) — `MM:SS` and negative values are not
accepted. Duplicates are silently deduplicated at millisecond resolution.

### "ERROR: Unknown --mode …" / "ERROR: unknown command …"

Modes are exactly `precise` and `copy`; commands are exactly `split`, `probe`,
`paths`, `help`. A flag used in the command position (e.g. `app.bat --json`)
lands in the unknown-command branch and exits 1.

### JSON parsing fails even though the command succeeded

`--json` keeps stdout pure, but only stdout — binary-staging notes
(`NOTE: … staging …`) and errors go to **stderr**. If your parser chokes, you
are merging the two streams (`2>&1`, or a shell pipeline that redirects
stderr). Parse stdout alone and log stderr separately. `--json` applies to
`probe` and `paths`; `split` has no JSON mode.

### "ERROR: Input file not found" for a path that clearly exists

- The launchers `cd` into the project directory first, so **relative paths
  resolve against the project root**, not your shell's working directory. Use
  absolute paths.
- On Git Bash / MSYS for Windows, a leading-slash path is rewritten before
  Node ever sees it (`/media/x.mp4` → `C:/Program Files/Git/media/x.mp4`). Use
  a drive-letter path such as `C:/Media/x.mp4`.

### A GUI window opened instead of the command running

`app.bat` / `app.sh` with **no arguments** (or with `--gui`) launch the GUI;
on Windows the `.bat` detaches it with `start` and returns 0 immediately.
Always pass a subcommand in a script or agent session. `--cli` / `--no-gui`
force CLI routing and are stripped before parsing.

### Exit code 1 but some parts were written

Segments run sequentially and a failure does not stop the job: the summary
line reports `N ok, M failed`, and the exit code is 1 if `M > 0`. Check the
`FAILED part_<i>_of_<N>` lines and the ffmpeg tail printed under them.

## GUI

### Preview pane stays black

- The console pane shows why. Most common: the initial probe failed (bad
  path, unreadable file) or the file has **no video stream** — the CLI
  rejects those by design.
- "ERROR: ffmpeg/ffprobe resolution failed" at startup: `paths --json`
  failed — run the deploy script, and check the noexec section above.
- "Pillow is not installed": run the deploy script; the GUI needs Pillow for
  frame display.

### No audio during Play (video moves, silence)

Audio preview is **optional by design**. If `sounddevice`/PortAudio can't
load or no output device exists, the GUI logs
"Audio preview unavailable — continuing silently" once and keeps previewing
video. Common causes: no audio device (headless boxes, RDP sessions without
audio redirection), PortAudio missing on minimal Linux. Splitting is
unaffected — audio streams are still cut into the outputs.

### Copy-mode cuts don't land where I put them

Expected. Copy mode (`-c copy`) can only start segments on keyframes, and
long-GOP sources may have keyframes several seconds apart (our own test clip
drifted up to ~3.4 s). Use **precise** mode when the exact frame matters.

## Paths

### Paths with spaces

Always quote: `app.bat split "C:\Media\My Videos\clip.mp4" --at 90`. The launchers,
CLI, and GUI all pass paths as single arguments — the quoting only has to
survive your shell.

### Forward slashes on Windows

`C:/Media/clip.mp4` works fine in the CLI and the GUI path box — Node,
Python, and ffmpeg all accept it. You only need backslashes in `cmd.exe`
tab-completion.

## Headless / NAS platform notes

| Item | Note |
| ---- | ---- |
| Node.js | Install Node 18+ from your distribution's package manager or your NAS vendor's package catalogue; `node` must be on the SSH PATH |
| Python | Minimal Python builds lack pip inside venvs — `deploy.sh` bootstraps it via ensurepip |
| noexec volumes | Binaries auto-stage to `~/.cache/mediasplitter/bin` (see above) |
| GUI | No X server on a headless host — use CLI mode over SSH; run the GUI on a desktop OS |
| Slow first split | First run may stage binaries and prime caches; subsequent runs are faster |
