# MediaMGMT — Suite Troubleshooting

Failure modes that affect **more than one application**, or the suite deploy itself.
Symptoms specific to a single app live in that app's own `debug/troubleshooting.md`:

| App | Its troubleshooting |
|---|---|
| MediaMerge | [MediaMerge/debug/troubleshooting.md](../MediaMerge/debug/troubleshooting.md) |
| MediaRemux | [MediaRemux/debug/troubleshooting.md](../MediaRemux/debug/troubleshooting.md) |
| MediaRename | [MediaRename/debug/troubleshooting.md](../MediaRename/debug/troubleshooting.md) |
| MediaShrink | [MediaShrink/debug/troubleshooting.md](../MediaShrink/debug/troubleshooting.md) |
| MediaSplitter | [MediaSplitter/debug/troubleshooting.md](../MediaSplitter/debug/troubleshooting.md) |

---

## First rule: after moving anything, re-run deploy

Shortcuts (`.lnk` / `.desktop`) and virtualenvs both store **absolute paths**. Moving, renaming,
or copying a folder breaks both at once — a generic shortcut icon and a mysteriously broken
`pip` usually have the same root cause. Re-running the deploy script for your OS repairs both
and is safe to run any number of times.

```powershell
.\deploy.ps1        # Windows - suite root, or any single app folder
```

```bash
./deploy.sh         # Linux
```

---

## Installation and deploy

### Linux: `Permission denied` running `./deploy.sh` or `./app.sh`

A tree copied from Windows or a network share arrives without the execute bit.

```bash
chmod +x deploy.sh
./deploy.sh          # the suite script chmod +x's the five per-app scripts for you
```

To fix a single app by hand:

```bash
chmod +x MediaSplitter/deploy.sh MediaSplitter/app.sh
```

### Windows: PowerShell refuses to run `deploy.ps1`

Execution policy. Either allow it for your user:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

or bypass it for one run:

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy.ps1
```

### `python` / `node` / `npm` not found

They must be on `PATH`.

- **Windows** — reinstall Python from [python.org](https://www.python.org/downloads/) with
  **"Add python.exe to PATH"** *and* **"tcl/tk and IDLE"** ticked; Node LTS from
  [nodejs.org](https://nodejs.org/).
- **Debian/Ubuntu** — `sudo apt install python3 python3-venv python3-tk nodejs npm`

Node is only needed by MediaMerge, MediaRemux, MediaShrink and MediaSplitter — the four that
source FFmpeg from npm. MediaRename needs no FFmpeg at all.

### `pip install failed`, or pip exits 1 with no output at all

**This is the folder-move symptom.** `venv\Scripts\pip.exe` and `venv/bin/pip` embed the
absolute path of the interpreter that created them. Once the project moves, they fail silently:

```powershell
.\venv\Scripts\pip.exe --version              # exit 1, prints nothing  => relocated venv
.\venv\Scripts\python.exe -m pip --version    # works fine
```

Deploy now probes pip functionally and rebuilds the venv when it fails, so re-running deploy is
the fix. To confirm a venv has been relocated:

```powershell
Get-Content .\venv\pyvenv.cfg     # 'command = ... -m venv <old path>' names the original folder
```

### `venv` exists but is for the wrong OS

A checkout shared between machines carries the other platform's venv — Windows venvs have
`Scripts\`, Unix venvs have `bin/`. Every deploy script detects this and recreates the venv.
If you want to force it:

```powershell
Remove-Item -Recurse -Force .\venv ; .\deploy.ps1
```

```bash
rm -rf ./venv && ./deploy.sh
```

### Linux: deploy refuses with "project path contains ':'"

A virtualenv cannot live under a path containing a colon — POSIX uses `:` as the `PATH`
separator, so activating it corrupts `PATH`. This happens on GVFS SMB mounts:

```
/run/user/1000/gvfs/smb-share:server=NAS,share=media/MediaMGMT
```

Move the suite to local disk (e.g. `~/apps/MediaMGMT`) and re-run deploy. **Working on media
that lives on an SMB share is unaffected** — only the applications themselves must sit locally.

---

## GUI will not start

### A console flashes and no window appears

The launcher hit a preflight failure and printed to a console that closed immediately. Run it
from an open terminal to read the error:

```powershell
.\app.bat
```

```bash
./app.sh
```

Most common causes: the venv is missing or wrong-platform, or `images/icon.ico` /
`images/icon.png` is absent — every launcher hard-fails without both.

### `Can't find a usable init.tcl` / GUI dies instantly with no message

Python **3.13** venvs on Windows do not inherit `TCL_LIBRARY` / `TK_LIBRARY`, so `import tkinter`
succeeds but `Tk()` fails. Tcl searches a Unix-style path (`<base>/lib/tcl8.6`) instead of the
Windows layout (`<base>/tcl/tcl8.6`).

Every GUI now repairs this before creating its window, and every deploy verifies by building a
real Tk window rather than merely importing the module. If you still hit it:

1. Re-run the app's deploy script — the Tk check will fail loudly and name the problem.
2. Confirm the base interpreter itself is fine:
   `python -c "import tkinter; tkinter.Tk()"`
3. If that fails too, reinstall Python with the **tcl/tk** option, delete `venv/`, re-deploy.

### Linux: `./venv cannot import tkinter`

Tkinter is stdlib but ships as a separate OS package and **cannot be `pip install`ed**:

```bash
sudo apt install python3-tk
rm -rf ./venv && ./deploy.sh
```

---

## Icons and shortcuts

### `app.bat` shows a generic icon in Explorer

**Expected, and unfixable on the `.bat` itself.** Windows draws every batch file from one global
association:

```powershell
(Get-ItemProperty 'HKLM:\SOFTWARE\Classes\batfile\DefaultIcon').'(default)'
# C:\WINDOWS\System32\imageres.dll,-68
```

Batch files have no per-file icon metadata. Use the generated **`<App>.lnk`** as the
double-click entry point. The same applies to `app.sh` in Linux file managers — use
`<App>.desktop`.

### The shortcut lost its icon after moving the folder

`.lnk` and `.desktop` files store absolute paths, so a move orphans both the target and the
icon path and the OS falls back to a generic icon. Check it:

```powershell
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$PWD\MediaShrink.lnk")
$s.TargetPath; $s.IconLocation
Test-Path $s.TargetPath          # False => stale
```

Re-run that app's deploy script — it rewrites the shortcut from its own location. Never
hand-edit it; deploy owns it.

### The shortcut still shows a blank icon even though the path is right

The OS cached the icon from when the shortcut was created *before* `images/` was populated.
Deploy now refreshes the cache automatically, but you can force it:

```powershell
ie4uinit.exe -show
```

```bash
update-desktop-database ~/.local/share/applications
gtk-update-icon-cache -f -t ~/.local/share/icons
```

### The taskbar shows the generic Python icon

The window's own icon is set, but the taskbar groups by **AppUserModelID**, which must be
assigned *before* the first Tk window exists. All five GUIs now do this at import time. If a
stale pin persists, unpin and re-pin the running window.

### Linux: `.desktop` file will not launch

Many file managers require a one-time trust step: right-click → **Allow Launching**. Or install
it to the menu:

```bash
cp MediaShrink.desktop ~/.local/share/applications/
update-desktop-database ~/.local/share/applications
```

---

## CLI and automation

### The app opens a GUI instead of running headlessly

**Routing in all five apps: no arguments or `--gui` opens the GUI; any other argument runs the
CLI.** An automated caller must always pass a subcommand.

```powershell
.\app.bat probe "C:\Media\file.mkv" --json     # headless
.\app.bat                                       # opens the GUI
```

### `--json` output will not parse

Two historical causes, both fixed — re-check you are on current code:

1. **Launcher errors on stdout.** Every `app.bat` used to `echo ERROR: ...` to stdout, so a
   preflight failure landed in the middle of your JSON. They now redirect with `1>&2`.
2. **Reading the wrong stream.** JSON is on **stdout**; notes, warnings and errors are on
   **stderr**. Capture them separately:

```powershell
$json = & cmd /c '.\app.bat paths --json 2>nul'
$obj  = $json | ConvertFrom-Json
```

```bash
json=$(./app.sh paths --json 2>/dev/null)
```

Note **MediaRename does not emit JSON at all** — it is a Typer + Rich CLI whose stdout is
formatted for humans. See [MediaRename/AGENTS.md](../MediaRename/AGENTS.md).

### Waiting on `PROGRESS` lines that never arrive

Only **streaming** commands emit `PROGRESS <index> <percent>` — MediaShrink `shrink`,
MediaSplitter `split`, MediaRemux `remux`. **MediaMerge emits none** (it drives FFmpeg with
`spawnSync`), and MediaRename emits none. Do not poll those two.

### A relative path is not found, or resolves somewhere unexpected

**Every launcher `cd`s to its own project directory before dispatching**, so relative paths
resolve against the app folder, not your shell's working directory. Always pass absolute paths
from scripts and agents.

### The command hangs with no output

MediaRename's `rename`, `prefix` and `undo` prompt for confirmation when `--yes` is absent.
Agents must always pass `--yes`. The other four applications never block on stdin.

---

## FFmpeg

### `npm install` fails fetching `ffmpeg-static` / `ffprobe-static`

These download platform binaries at install time. Check network, proxy and firewall, then retry
`npm install` from that app's folder. Do **not** install FFmpeg system-wide as a workaround —
the applications deliberately use their own copies.

### Wrong-OS FFmpeg binary in `node_modules`

A tree copied between platforms keeps the other OS's binary, and plain `npm install` reports
"up to date" without replacing it. Deploy detects a missing `ffmpeg.exe` on Windows and runs
`npm rebuild ffmpeg-static ffprobe-static`. On Linux, delete `node_modules/` and re-deploy.

### Linux: FFmpeg exists but will not execute

NAS and network mounts are frequently mounted `noexec`. The applications mirror the binaries to
a per-user cache and run them from there. If it still fails, confirm the mount:

```bash
mount | grep noexec
```

All four FFmpeg applications behave the same way here. Ask any of them where its binaries
actually resolved to with `app.sh paths --json` — a path under `~/.cache/<app>/` rather than
`./node_modules` means the mirror is in use, which is normal on a `noexec` mount.

---

## Getting more detail

1. Run the launcher from an open terminal so preflight errors stay on screen.
2. Ask the app where its binaries resolved to: `app.bat paths --json` (all except MediaRename).
3. Check that app's `logs/` folder — each writes a per-run log.
4. Re-run deploy; it verifies the venv, Tk, and the CLI, and reports the first thing that fails.
