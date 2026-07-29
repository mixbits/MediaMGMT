# Changelog

All notable project changes are recorded here.

## [1.0] — 2026-07-28

Version **reset** from `1.4.1` to `1.0` so MediaMerge, MediaShrink, and MediaSplitter — the three
sibling apps under `MediaMGMT/` — ship as one aligned 1.0 family with one CLI shape. Entries below
this one keep their original pre-reset version numbers; the `[1.0.0] — 2026-07-13` entry at the tail
is the original initial release, not this one.

### Added

- **`probe <file> [--json]`** — media summary for one file, or the raw probe object as pure JSON on
  stdout (`path`, `format`, `duration`, `size`, `video{codec,width,height,fps,pixFmt}`,
  `audio{codec,sampleRate,channels}` or `null`). Added specifically so an agent can decide *before*
  merging whether the job will stream-copy or re-encode.
- **`paths [--json]`** — prints the resolved bundled `ffmpeg` / `ffprobe` paths, so callers can
  confirm the app is using `./node_modules/` (or the `noexec` cache) and never a system ffmpeg.
- `AGENTS.md` rewritten into two halves: **Part 1 — Using the MediaMerge CLI** (OS detection,
  preflight, command reference, output contracts, recipes, failure modes) and **Part 2 — Developing
  MediaMerge** (architecture map, platform rules, invariants, workflow, testing checklist).
- README gained a **CLI / headless use** section documenting the full command surface, the `--json`
  purity rule, exit-code behavior, and the `probe --json` response shape.

### Changed

- **Version reset 1.4 → 1.0**:
  - `package.json` `version` → `1.0.0`
  - CLI banner → `MediaMerge CLI v1.0`
  - Windows AppUserModelID → `mediamerge.app.1.0` (`python/icons.py`) — unpin and re-pin the taskbar
    shortcut if an old `mediamerge.app.1.4` pin lingers
- **Banner format**: the multi-line ASCII box was replaced by the plain one-line
  `MediaMerge CLI v1.0`, printed at most once per process and suppressed entirely in `--json` mode.
  This is now a shared contract across all three MediaMGMT apps.
- `--json` is documented as a **global** flag: it is filtered out of the positional list before
  subcommand parsing and currently changes output for `probe` and `paths`.

### Notes

- **MediaMerge emits no `PROGRESS <index> <percent>` lines.** ffmpeg is invoked synchronously via
  `spawnSync`, so a merge produces no incremental output — callers wait for process exit. The
  `PROGRESS` contract applies to MediaShrink and MediaSplitter, which stream ffmpeg output.
- **`queue` exits 0 even when jobs fail.** Per-job errors are caught, printed as `FAILED: <msg>`, and
  summarized in the closing `Batch finished: N ok, M failed` line. `queue` exits 1 only when
  `batch/queue.txt` itself is missing. Documented in `AGENTS.md` and `debug/troubleshooting.md`
  rather than changed, because the batch-continues-on-failure behavior is intentional.
- Bare `app.bat` / `app.sh` opens the **GUI**; the interactive terminal menu is reached with
  `--cli` and no subcommand. Documented in both README and `AGENTS.md`.
- No `.js`, `.py`, `.bat`, `.sh`, `.ps1`, or `.json` file was modified in this documentation pass —
  the code was already at 1.0.

## [1.4.1] — 2026-07-28

### Fixed

- **Deploy no longer fails after the project folder is moved or renamed.** `deploy.ps1` invoked
  `venv\Scripts\pip.exe` directly; that shim embeds the absolute path of the python that created
  it, so relocating the project made it exit 1 with no output and deploy died on `pip install failed`.
  Both deploy scripts now:
  - probe pip **functionally** via `python -m pip` instead of testing for `pip.exe` / `bin/pip`
  - recreate `./venv` when that probe fails (moved project, partial create)
  - run every install through `<venv>/python -m pip`, matching the convention MediaSplitter's
    `AGENTS.md` already documents ("deploy scripts drive pip via the venv's `python -m pip` only")
- Mirrored in `deploy.sh`: `venv_usable()` now probes `python -m pip`, and `pick_pip()` was replaced
  by `pick_venv_python()`. `./venv/bin/pip` has the identical absolute-shebang problem on Linux.

### Notes

- Found while re-deploying after `MediaMerge` was moved into a shared `MediaMGMT/` parent. The same
  move orphaned `MediaMerge.lnk` (shortcuts store absolute `TargetPath` + `IconLocation`), which
  Explorer renders as a generic icon — re-running deploy repoints it.
- Failure mode documented in `debug/troubleshooting.md`.

## [1.4.0] — 2026-07-28

### Changed

- Tk `className="MediaMerge"` (Tk normalizes `WM_CLASS` to `Mediamerge`, and the desktop entries' `StartupWMClass` match that)
- README: centered **MediaMerge** title under the icon header; new **Screenshots** section embedding `screenshots/desktopGUI.png`

## [1.3.1] — 2026-07-28

### Added

- **Windows Explorer icon + consoleless GUI**: `deploy.ps1` writes `MediaMerge.lnk` (project root) targeting `venv\Scripts\pythonw.exe python\app_window.py` with `IconLocation=images\icon.ico` — double-click opens the branded GUI with no terminal window and no publisher warning
- `deploy.ps1` **unblocks project files** (removes the NAS/download Mark-of-the-Web that caused the "Unknown Publisher" prompt on `app.bat`)
- `deploy.ps1` **venv hardening** (parity with `deploy.sh`): detects and recreates Linux or incomplete `./venv` leftovers on Windows
- `deploy.ps1` re-fetches Windows ffmpeg via `npm rebuild ffmpeg-static ffprobe-static` when `node_modules` holds a Linux/NAS install (npm otherwise reports "up to date" and leaves the ELF binary)
- GUI worker processes spawn with `CREATE_NO_WINDOW` so Node/ffmpeg jobs never flash console windows when launched from the shortcut (`pythonw`)
- GUI creates `output/` + `batch/queue.txt` at startup (shortcut launches bypass `app.bat`'s directory bootstrap)

### Fixed

- `app.bat` GUI branch launches via `start` + `pythonw.exe` — the cmd console closes immediately and closing the Tk window fully exits the app (no orphan terminal)
- `app.bat` forwarded at most 8 arguments in `--cli` mode (`%2 %3 … %9`); all branches now forward `%*` and `cli/index.js` strips leading `--cli` / `--no-gui`
- Removed accidental duplicate 1.2.0 / 1.1.0 / 1.0.0 sections at the changelog tail

### Validated

- On Windows 11: deploy replaced the Linux venv/ffmpeg from a Linux checkout, `app.bat help` / `--cli queue-show` route correctly, GUI opens via shortcut and launcher, `resolveBinary` returns `ffmpeg.exe` / `ffprobe.exe`

## [1.3.0] — 2026-07-28

### Added

- **`noexec` binary staging** in `cli/probe.js`: when `ffmpeg` / `ffprobe` under `./node_modules` cannot run (common on `noexec` NAS volumes), they are copied to `${XDG_CACHE_HOME:-~/.cache}/mediamerge/bin/` and executed from there
- Clearer spawn failure messages (`result.error`) for probe / concat copy / re-encode paths
- `deploy.sh` Linux venv hardening:
  - Detect and remove **Windows** `./venv` leftovers (`Scripts/`, `home = C:\…`)
  - Recreate incomplete venvs missing `./venv/bin/pip`
  - `ensurepip` fallback when a fresh venv has no pip
  - Prefer `./venv/bin/pip` only (never `Scripts/pip.exe` on Linux)

### Validated

- On a NAS over SSH: a 5-job batch of two-part episode merges (`a`/`b` and `Pt 1`/`Pt 2` naming) via `./app.sh queue` — **5 ok, 0 failed**, stream copy → `./output/`

### Changed

- Core docs (`README.md`, `logs/changelog.md`, `debug/troubleshooting.md`) updated for NAS deploy, queue path guidance (host-native paths vs GVFS), and noexec behavior

## [1.2.1] — 2026-07-28

### Added

- `app.bat` / `app.sh` now **own icon wiring**:
  - Require `images/icon.ico` and `images/icon.png` before launch
  - Export `MEDIAMERGE_ICON_ICO`, `MEDIAMERGE_ICON_PNG`, `MEDIAMERGE_ROOT`, `MEDIAMERGE_PLATFORM`
  - Linux GUI launch refreshes `packaging/mediamerge.desktop` with `Icon=` → PNG
- `python/icons.py` prefers launcher-provided `MEDIAMERGE_ICON_*` env paths

### Changed

- Moved legacy `merge.js` → `scripts/merge.js` (`npm run legacy-merge` updated)
- README / troubleshooting / AGENTS updated for launcher icon contract and OS detection

## [1.2.0] — 2026-07-28

### Added

- App branding assets in `images/`:
  - `icon.png` — README header, Linux window/dock, `.desktop` Icon
  - `icon.ico` — Windows window/taskbar
- Python Tk GUI shell (`python/app_window.py` + `python/icons.py`):
  - Windows: `SetCurrentProcessExplicitAppUserModelID` + `iconbitmap(.ico)` + `iconphoto`
  - Linux: `iconphoto(.png)`; deploy writes `packaging/mediamerge.desktop`
- Launchers open the branded GUI when run with no args (`app.bat` / `app.sh`); `--gui` forces GUI; scripted subcommands stay headless; `--cli` / `--no-gui` force headless
- `Pillow` added to `requirements.txt` for reliable PNG load/resize in Tk

### Changed

- README header displays `images/icon.png` as the app icon
- Deploy summaries document icon paths and GUI vs headless usage

## [1.1.0] — 2026-07-28

### Added

- Cross-platform deploy launchers:
  - Windows: `deploy.ps1`
  - Linux/macOS: `deploy.sh`
- Cross-platform app launchers:
  - Windows: `app.bat`
  - Linux/macOS: `app.sh`
- Project-local installs only:
  - Node deps → `./node_modules/` (`ffmpeg-static`, `ffprobe-static`)
  - Python deps → `./venv/` (`ffmpeg-python` via `requirements.txt`)
- `./output/` for merged media
- `./batch/queue.txt` for multi-operation batch merges (blank-line separated jobs)
- Versatile Node CLI (`cli/`):
  - Interactive menu (manual paths or directory picker)
  - Direct `merge` / `queue` / `queue-show` / `help` commands
  - Probe + validation before merge
  - Auto strategy: stream **copy** when compatible, **re-encode** (scale/pad → H.264/AAC) when not
- Core docs: `README.md`, `logs/changelog.md`, `debug/troubleshooting.md`, `AGENTS.md`

### Changed

- `package.json` bumped to `1.1.0`; main entry is `cli/index.js`
- Legacy `merge.js` now delegates to the shared CLI merge helper (fixed three-clip input list)

### Notes

- First successful one-shot merge of three clips into a single MKV used stream copy (identical msmpeg4v2 / mp3 / 320×240). That workflow is superseded by the general CLI but remains available via `npm run legacy-merge` when the three source files are present in the project root.

## [1.0.0] — 2026-07-13

### Added

- Initial Node project with `ffmpeg-static`
- Hardcoded merge script for three `.mkv` clips via ffmpeg concat demuxer (`-c copy`)
