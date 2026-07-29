# AGENTS.md - MediaMerge

MediaMerge joins two or more video files into a single output, probing every input first and choosing ffmpeg **stream copy** when the inputs already match or a scale/pad **re-encode** when they do not.

This file has two halves:
- **Part 1 - Using the MediaMerge CLI** (top): how an agent invokes this app as a tool.
- **Part 2 - Developing MediaMerge** (bottom): how an agent changes this code.

MediaMerge is version **1.0**.

---

# PART 1 - USING THE MediaMerge CLI

## Step 0 - MANDATORY OS detection (before ANY command)

Detect the host OS **before** running anything. Do not guess, do not probe by trial and error.

| Signal | Observed value | OS | Deploy script | Launcher |
|--------|----------------|-----|---------------|----------|
| Agent / `user_info` platform | `win32`, `Windows` | Windows | `.\deploy.ps1` | `.\app.bat` |
| Agent / `user_info` platform | `linux`, `darwin` | Linux / macOS | `./deploy.sh` | `./app.sh` |
| Default shell | PowerShell / `cmd` | Windows | `.\deploy.ps1` | `.\app.bat` |
| Default shell | `bash` / `zsh` / `sh` | Linux / macOS | `./deploy.sh` | `./app.sh` |
| Path style in cwd | `C:\Users\you\...`, `\` | Windows | `.\deploy.ps1` | `.\app.bat` |
| Path style in cwd | `/home/user/...`, `/` | Linux / macOS | `./deploy.sh` | `./app.sh` |
| One-line probe | `echo %OS%` -> `Windows_NT` | Windows | `.\deploy.ps1` | `.\app.bat` |
| One-line probe | `uname -s` -> `Linux` / `Darwin` | Linux / macOS | `./deploy.sh` | `./app.sh` |

**Lock the family in for the whole session. Never mix `.ps1`/`.bat` with `.sh` in one session.**

Wrong-OS examples - do not do these:

```text
# WRONG on native Windows
./deploy.sh
./app.sh merge a.mkv b.mkv
bash app.sh help                 # may hit a broken WSL stub

# WRONG on Linux / macOS
.\deploy.ps1
.\app.bat merge a.mkv b.mkv
powershell -File deploy.ps1
```

Correct pairing:

```text
# Windows
.\deploy.ps1
.\app.bat merge "C:/Media/a.mkv" "C:/Media/b.mkv"

# Linux / macOS
./deploy.sh
./app.sh merge /home/user/media/a.mkv /home/user/media/b.mkv
```

## Preflight - is the app deployed?

The app is deployed when **all** of these exist in the project root:

| Path | Meaning | Missing means |
|------|---------|---------------|
| `node_modules/` | Node deps installed | run deploy |
| `node_modules/ffmpeg-static/` | bundled ffmpeg present | run deploy |
| `node_modules/ffprobe-static/` | bundled ffprobe present | run deploy |
| `venv/Scripts/python.exe` (Windows) or `venv/bin/python` (Linux) | Python venv for the GUI only | run deploy (headless CLI still works without it) |
| `images/icon.ico` **and** `images/icon.png` | both launchers hard-require both | restore assets; launcher exits 1 |
| `output/`, `batch/queue.txt` | created by deploy or by the launchers | auto-created on next launch |
| `MediaMerge.lnk` (Windows) / `packaging/mediamerge.desktop` (Linux) | branded double-click entry point | re-run deploy |

Check and deploy:

```text
# Windows
if (Test-Path .\node_modules\ffmpeg-static) { "deployed" } else { .\deploy.ps1 }

# Linux / macOS
[ -d ./node_modules/ffmpeg-static ] && echo deployed || ./deploy.sh
```

`app.bat` / `app.sh` refuse to run and print `ERROR: ...` when `node_modules`, `ffmpeg-static`, or either icon is missing. That error is the deploy signal - do not work around it.

`MediaMerge.lnk` and `packaging/mediamerge.desktop` store **absolute paths**. Moving the project folder orphans them (generic Explorer icon, dead dock entry). The fix is always: re-run the OS-appropriate deploy script.

## Command reference

Invoked as `.\app.bat <cmd>` (Windows) or `./app.sh <cmd>` (Linux/macOS). Both forward to `node cli/index.js`.

| Command | Flags | What it does | Returns |
|---------|-------|--------------|---------|
| `app.bat` / `app.sh` | (no args) | Launches the branded **GUI** (Tk shell) | exit 0 after spawning the GUI |
| `app.bat --gui` / `app.sh --gui` | - | Same as no args | exit 0 |
| `app.bat --cli` / `app.sh --cli` | (no subcommand) | **Interactive menu** in the terminal (merge / queue / show queue / help / exit) | exit 0 |
| `merge <f1> <f2> [...]` | - | Headless merge, argument order preserved, **>=2 inputs required** | writes to `./output/`; exit 0 / 1 |
| `queue` (alias `batch`) | - | Process every job in `./batch/queue.txt` | per-job log + `Batch finished: N ok, M failed`; exit 0 |
| `queue-show` (alias `show-queue`) | - | Print the parsed queue operations and the queue file path | exit 0 |
| `probe <file>` | `--json` | Media summary, or the raw probe object as JSON | exit 0 / 1 |
| `paths` | `--json` | Resolved `ffmpeg` / `ffprobe` binary paths | exit 0 |
| `help` (aliases `-h`, `--help`) | - | Usage text | exit 0 |

Additional behaviors present in `cli/index.js` (verified, safe to rely on):

| Form | Behavior |
|------|----------|
| `app.sh <f1> <f2> [...]` | If the first positional exists on disk and there are >=2 positionals, they are merged directly - same as `merge` |
| `--cli` / `--no-gui` | Stripped by `app.sh`, and stripped again at the top of `cli/index.js`, before subcommand parsing |
| `--json` | **Global** flag, filtered out of the positional list. It only changes output for `probe` and `paths`; other commands ignore it |
| unknown command | `Unknown command: <x>` on stderr, help on stdout, **exit 1** |

There is **no** `--out-dir`, `--output`, `--level`, or `--mode` flag on MediaMerge. Do not invent one. Output location is always `./output/`.

Merge strategy (decided in `cli/probe.js: planMerge`):

| Condition | Strategy | Container |
|-----------|----------|-----------|
| Same width+height, same video codec, same audio codec/sample rate/channels, and audio present on all or none | **copy** - concat demuxer, `-c copy` | extension of the **first** input (fallback `mkv`) |
| Anything mismatched | **re-encode** - `filter_complex` scale + pad to a common **even** canvas, `libx264` CRF 20 preset medium, AAC 192k, `fps=30`, `yuv420p`, `+faststart` | `mp4` |

Output filename: `merge_<firstInputStem>_<YYYY-MM-DDTHH-MM-SS>.<ext>` under `./output/`.

## Output contracts

| Contract | Rule |
|----------|------|
| Banner | One line, `MediaMerge CLI v1.0`, printed **at most once** per process. Suppressed entirely in `--json` mode and by `queue-show`. |
| JSON purity | `probe --json` and `paths --json` print **pure JSON on stdout and nothing else**. Every human-readable note goes to stderr. Safe to pipe straight into a parser. |
| Errors | Prefixed `ERROR: ` on **stderr**. |
| Exit codes | `0` = success, non-zero = failure. `merge` with <2 inputs, an unknown command, a missing file, or an ffprobe/ffmpeg failure all exit `1`. |
| `queue` exit code | **Exception:** `queue` catches per-job failures, prints `FAILED: <msg>` to stderr, and still exits `0`. Parse the trailing `Batch finished: N ok, M failed` line to detect partial failure. `queue` exits `1` only when `batch/queue.txt` itself is missing. |
| PROGRESS lines | **MediaMerge does not emit `PROGRESS <index> <percent>`.** ffmpeg is run synchronously via `spawnSync`, so a merge produces no incremental output - only `Probing inputs...`, one summary line per input, `Strategy: COPY\|REENCODE`, and `Done -> <path> (<N> MB)`. Do not poll for progress; wait for process exit. |

`probe --json` shape (from `cli/probe.js: probeFile`):

```json
{
  "path": "C:\\Media\\a.mkv",
  "format": "matroska,webm",
  "duration": 1423.104,
  "size": 734003200,
  "video": { "codec": "h264", "width": 1920, "height": 1080, "fps": 23.976, "pixFmt": "yuv420p" },
  "audio": { "codec": "aac", "sampleRate": 48000, "channels": 6 }
}
```

`audio` is `null` when the file has no audio stream. A file with no **video** stream is an error (`No video stream found`).

`paths --json` shape:

```json
{ "ffmpeg": "<abs path>", "ffprobe": "<abs path>" }
```

## Recipes

### 1. Inspect a file before deciding anything (JSON, parseable)

```text
# Windows
.\app.bat probe "C:/Media/part1.mkv" --json

# Linux / macOS
./app.sh probe /home/user/media/part1.mkv --json
```

Stdout is pure JSON. Compare `video.width`, `video.height`, `video.codec`, and the whole `audio` object across your inputs: if they all match, the merge will stream-copy (fast, lossless); if not, it will re-encode (slow, lossy).

### 2. Merge two or more files, order preserved (end-to-end)

```text
# Windows
.\deploy.ps1
.\app.bat probe "C:/Media/part1.avi" --json
.\app.bat probe "C:/Media/part2.avi" --json
.\app.bat merge "C:/Media/part1.avi" "C:/Media/part2.avi"
dir .\output

# Linux / macOS
./deploy.sh
./app.sh probe "/home/user/media/part1.avi" --json
./app.sh probe "/home/user/media/part2.avi" --json
./app.sh merge "/home/user/media/part1.avi" "/home/user/media/part2.avi"
ls -l ./output
```

The merged file is the newest entry in `./output/` named `merge_part1_<stamp>.avi`. Exit code 0 means it was written.

### 3. Batch-merge many jobs from a queue file

Write `batch/queue.txt` (one media path per line, blank line between jobs, `#` comments, jobs with <2 paths are ignored), verify the parse, then run it:

```text
# Windows
.\app.bat queue-show
.\app.bat queue

# Linux / macOS
./app.sh queue-show
./app.sh queue
```

`queue-show` is a dry run - always call it first. `queue` always exits 0, so read the final `Batch finished: N ok, M failed` line to confirm.

Example `batch/queue.txt` (forward slashes on Windows too):

```text
# Job 1
C:/Media/part1.mkv
C:/Media/part2.mkv

# Job 2
/home/user/media/ShowName/S01E14a.avi
/home/user/media/ShowName/S01E14b.avi
```

### 4. Confirm which ffmpeg the app will actually use

```text
# Windows
.\app.bat paths --json

# Linux / macOS
./app.sh paths --json
```

Both paths must sit under `./node_modules/` (or, on a `noexec` NAS mount, under `~/.cache/mediamerge/bin/`). A path pointing at `/usr/bin/ffmpeg` or `C:\ffmpeg\...` means something is misconfigured - MediaMerge never uses a system ffmpeg.

## CLI failure modes

| Symptom | Cause | Fix |
|---------|-------|-----|
| `ERROR: ./node_modules missing. Run ./deploy.sh first.` (or the `.\deploy.ps1` wording) | Never deployed, or deployed on the other OS | Run the OS-appropriate deploy script from Step 0 |
| `merge requires at least 2 file paths` then exit 1 | Fewer than two positional inputs reached `merge` | Pass >=2 existing paths; quote paths containing spaces |
| `ERROR: File not found: <abs path>` / `Missing input` | Relative path resolved against the project root, not your cwd; or wrong path separators | Use absolute paths, or forward slashes on Windows |
| `ERROR: ffprobe failed ... unknown error` on a NAS / network volume | Volume mounted `noexec`, so `node_modules` binaries cannot execute | `cli/probe.js` auto-stages copies to `~/.cache/mediamerge/bin/` and runs them there. Ensure `$HOME` is on an executable filesystem, then retry |
| `ERROR: No video stream found in: <file>` | Audio-only file, corrupt file, or unsupported container | Confirm the file plays; drop it from the job |
| `ERROR: Queue file not found: .../batch/queue.txt` (exit 1) | Deploy never ran, or the file was deleted | Re-run deploy, or create `batch/queue.txt` |
| `queue-show` prints `Queue is empty` although the file has content | Every job has <2 paths, or lines are `#` comments, or jobs were not separated by a **blank** line | Fix the separators; jobs need >=2 non-comment lines |
| `Batch finished: 3 ok, 2 failed` but exit code is 0 | By design - `queue` never propagates per-job failure to the exit code | Parse the summary line; do not rely on the exit code for `queue` |
| Merge is slow and the output is `.mp4`, not the input container | Inputs mismatched, so re-encode was selected | Check `Strategy: REENCODE` and the `Mismatch (...)` reason line; pre-normalize inputs if you need stream copy |
| Nothing on stdout when `--json` was expected | `--json` only affects `probe` and `paths` | Use `probe`/`paths` for machine-readable output |
| Launcher opens a GUI when a headless run was intended | Bare `app.bat` / `app.sh` means GUI | Always pass a subcommand for headless use |

---

# PART 2 - DEVELOPING MediaMerge

## Project purpose and scope

MediaMerge is a **local-first**, **cross-platform** video merge CLI + GUI. It must never rely on system-global npm/pip installs or a system ffmpeg for runtime deps. Node packages live in `./node_modules/`; Python packages live in `./venv/`. The merge engine is **Node**; Python exists only for the branded Tk GUI shell.

## Architecture map

| File | Role |
|------|------|
| `app.bat` | Windows entry: validate deps + icons, create `output/`/`batch/`, export `MEDIAMERGE_ICON_*`, then GUI (`pythonw` via `start`) or headless `node cli/index.js %*` |
| `app.sh` | Linux/macOS entry: same validations/exports, refreshes `packaging/mediamerge.desktop` on GUI launch, else `exec node cli/index.js "$@"` |
| `deploy.ps1` | Windows bootstrap: unblock Mark-of-the-Web, `npm install` (+ `npm rebuild` when a Linux ffmpeg leftover is found), recreate a Windows `venv`, create dirs, write `MediaMerge.lnk` |
| `deploy.sh` | Linux/macOS bootstrap: `npm install`, recreate a Unix `venv` (with `ensurepip` fallback), create dirs, write `packaging/mediamerge.desktop`, `chmod +x` the shell scripts |
| `MediaMerge.lnk` | Generated by `deploy.ps1`: Explorer icon (`images/icon.ico`) + consoleless GUI via `pythonw.exe` |
| `packaging/mediamerge.desktop` | Generated by `deploy.sh` / `app.sh`: `Icon=images/icon.png`, `Exec=<root>/app.sh --gui`; copy to `~/.local/share/applications/` |
| `cli/index.js` | Interactive menu + argv routing; strips `--cli`/`--no-gui`; global `--json`; banner `MediaMerge CLI v1.0` |
| `cli/probe.js` | ffprobe wrapper, `noexec` staging to `~/.cache/mediamerge/bin`, `probeFile`, `summarizeProbe`, `planMerge` (copy vs re-encode) |
| `cli/merge.js` | ffmpeg execution: concat-demuxer stream copy, or `filter_complex` scale/pad re-encode to H.264/AAC |
| `cli/queue.js` | Parse `batch/queue.txt` into operations; `describeQueue` for `queue-show` |
| `scripts/merge.js` | **LEGACY** one-shot three-clip merge, kept for reference (`npm run legacy-merge`) |
| `python/app_window.py` | Tk GUI shell; spawns Node workers with `CREATE_NO_WINDOW` on Windows |
| `python/icons.py` | Reads `MEDIAMERGE_ICON_ICO` / `MEDIAMERGE_ICON_PNG`; sets AppUserModelID `mediamerge.app.1.0` |
| `images/icon.png`, `images/icon.ico` | Branding assets - both launchers hard-require both |
| `batch/queue.txt` | Batch job list (see contract below) |
| `output/` | All merged media |

Bundled binaries: `ffmpeg-static`, `ffprobe-static` from `node_modules` - **never** PATH.

## Platform rules

- **`.sh` files stay LF and executable.** `app.sh` / `deploy.sh` must keep Unix line endings and the executable bit (`deploy.sh` re-applies `chmod +x`). CRLF in a shell script breaks the shebang.
- **`.bat` / `.ps1` stay CRLF.** LF-ended batch files mis-parse in cmd.exe (`'etlocal' is not recognized`).
- **Parity is mandatory.** Any launcher or deploy change lands in **both** families in the **same** change: `app.sh` <-> `app.bat`, `deploy.sh` <-> `deploy.ps1`. A one-sided change is a bug.
- **Project-local deps only.** Node -> `./node_modules/`, Python -> `./venv/`. Never system-global npm/pip, never a system ffmpeg.
- **Deploy drives pip via the venv's `python -m pip` ONLY.** Never `venv/Scripts/pip.exe` or `venv/bin/pip` - those shims hard-code their creation path and fail silently once the project folder moves. Probe pip **functionally**, not by file existence.
- After a clone or an OS change, re-run the **OS-appropriate** deploy: ffmpeg/ffprobe static builds and the venv are platform-specific. Both deploy scripts auto-replace wrong-platform leftovers.
- `.bat`/`.sh` **cannot** carry a per-file icon - that is why `MediaMerge.lnk` and `packaging/mediamerge.desktop` exist. Both store absolute paths, so moving the project orphans them; re-run deploy to repoint them.
- Create `./output/` and `./batch/queue.txt` via deploy (the launchers also create them if missing).

## Invariants - do not break

**Merge engine**

1. Probe **every** input before merging.
2. Matching resolution + video codec + audio codec/sample rate/channels (and audio present on all or none) -> stream **copy** via the concat demuxer.
3. Otherwise -> **re-encode** to a common **even** canvas with `scale` + `pad`, H.264 (`libx264`, CRF 20, preset medium) + AAC 192k, `fps=30`, `yuv420p`, `+faststart`.
4. Results are written under `./output/` by default.
5. Require **>=2** inputs per merge.
6. Copy mode keeps the first input's container extension; re-encode always produces `.mp4`.

**CLI contract**

7. Banner is exactly one line, `MediaMerge CLI v1.0`, printed at most once, and never in `--json` mode.
8. `--json` output on stdout is pure JSON; all human-readable notes go to stderr.
9. Errors are prefixed `ERROR: ` on stderr; exit non-zero.
10. `--cli` / `--no-gui` are stripped before subcommand parsing (`app.bat` forwards `%*`, so `cli/index.js` must keep stripping them).
11. `probe` and `paths` exist for agent use - do not remove or rename them.
12. `queue` continues past a failed job and reports `Batch finished: N ok, M failed`.

**Queue file contract (`batch/queue.txt`)**

13. One media path per line; line order = merge order within a job.
14. A **blank line** separates jobs.
15. `#` starts a comment line.
16. Jobs with fewer than 2 paths are silently ignored.
17. Prefer forward slashes on Windows; prefer host-native absolute paths on a NAS (`/mnt/media/...`, not GVFS `smb-share:...` - colons break ffmpeg concat lists).

**Environment**

18. Launchers own the icon contract: they require both icons and export `MEDIAMERGE_ROOT`, `MEDIAMERGE_ICON_ICO`, `MEDIAMERGE_ICON_PNG`, `MEDIAMERGE_PLATFORM`.
19. `cli/probe.js` keeps the `noexec` staging fallback to `${XDG_CACHE_HOME:-~/.cache}/mediamerge/bin/`.

## Agent workflow

1. **Detect OS first** (Part 1, Step 0); lock in `.ps1`/`.bat` **or** `.sh` for the whole session.
2. **Read docs before editing**: `README.md`, this file, `logs/changelog.md`, `debug/troubleshooting.md`.
3. **Deploy before run**: if `node_modules` or `venv` is missing or incomplete, run the OS-appropriate deploy script.
4. **Small, focused diffs**: match the existing style; no drive-by refactors or reformatting.
5. **Preserve cross-platform parity**: a launcher/deploy change lands in both families in the same change.
6. **Log changes**: append `logs/changelog.md`; add new failure modes to `debug/troubleshooting.md`.
7. **Never commit unless explicitly asked.** No secrets, no large media, no force-push.

## Documentation discipline

| File | Role | Update when |
|------|------|-------------|
| `README.md` | User-facing setup, GUI, CLI, layout, screenshots | Any user-visible behavior, flag, or path changes |
| `AGENTS.md` | This file - CLI-as-a-tool contract + development rules | Any command, flag, invariant, or output contract changes |
| `logs/changelog.md` | Dated version history, newest at top | Every user-facing change; never delete history |
| `debug/troubleshooting.md` | Symptom -> cause -> fix | Every new failure mode discovered |

Rules: keep the Windows **and** Linux form for every command shown; keep code blocks ASCII-only so cmd.exe renders them; state only what was actually run - never claim validation on hardware that was not exercised.

## Testing checklist

- [ ] OS detected; only the matching launcher family was used
- [ ] `deploy.ps1` **or** `deploy.sh` completes without error
- [ ] `app.bat help` **or** `app.sh help` prints usage and the one-line banner
- [ ] `app.bat paths --json` **or** `app.sh paths --json` emits pure JSON and both paths sit under `node_modules/` (or the noexec cache)
- [ ] `app.bat probe <file> --json` **or** `app.sh probe <file> --json` emits pure JSON; a missing file gives `ERROR: File not found` on stderr and exit 1
- [ ] `merge` with a single input exits 1 with `merge requires at least 2 file paths`
- [ ] Missing icon files cause a clear launcher `ERROR` before anything else runs
- [ ] Two same-codec, same-resolution clips merge via **copy** (`Strategy: COPY`)
- [ ] Two different-resolution clips merge via **re-encode** into `output/` as `.mp4`
- [ ] `queue.txt` with two blank-separated jobs produces two outputs and a `Batch finished: 2 ok, 0 failed` line
- [ ] `queue-show` lists the same jobs without running them
- [ ] Bare `app.bat` / `app.sh` opens the GUI; `--cli` with no subcommand opens the interactive menu
- [ ] Docs still show both the Windows and Linux form of every command

## Out of scope

- Cloud deploy, Docker, or CI images (unless the user asks)
- Electron or any other GUI framework swap
- System-global installs, or using a system ffmpeg/ffprobe
- Trimming, splitting, or transcoding features - those belong to **MediaSplitter** and **MediaShrink**
- Uploading or redistributing copyrighted media
- Force-push or other destructive git operations
- Committing without an explicit request
