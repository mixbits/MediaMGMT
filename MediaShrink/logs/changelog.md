# Changelog

All notable completed work for MediaShrink is recorded here.

> Entries dated before 2026-07-29 refer to `app.py` at the project root. It now lives at
> `scripts/app.py`; those entries are kept verbatim as a record of what was true at the time.

## 2026-07-29 — `app.py` moved into `scripts/` (suite Task #1)

Housekeeping for layout parity with the other four applications in the suite. **No behaviour,
flag, or output-contract change — the version stays 1.0.**

- **`app.py` → `scripts/app.py`**, joining `compressor.py`, `resolve_bins.js` and
  `check_estimates.py`. The GUI entry point and the encode core now sit in one directory, and
  both the GUI and `cli/index.py` import `compressor` from there.
- **`ROOT` anchor corrected.** The file now derives
  `SCRIPTS_DIR = Path(__file__).resolve().parent` and `ROOT = SCRIPTS_DIR.parent`. Everything
  hangs off `ROOT` — `ICON_ICO`, `ICON_PNG`, `DEFAULT_MEDIA`, `DEFAULT_OUTPUT`, `LOG_DIR` — so a
  missed anchor would have sent icon, media, output and log lookups into `scripts/`. Verified all
  six resolve to the project root after the move.
- **Launchers and deploy updated**: the `app.bat` VBS shim now runs `%~dp0scripts\app.py`,
  `app.sh` uses `$ROOT/scripts/app.py`, and `deploy.ps1` writes the `MediaShrink.lnk`
  `Arguments` as `scripts\app.py`.

**Verified.** Deploy exits 0, the branded launcher entry regenerated and pointing at
`scripts/app.py`, the CLI `help` command exits 0, `paths --json` is still pure JSON on stdout,
and the GUI constructs with its icon loaded.

## 2026-07-28 — MediaShrink 1.0: headless CLI + GUI/CLI launcher routing

MediaShrink reaches **version 1.0** and gains a headless command surface so agents and scripts
can drive it without the GUI. Matches the shape MediaMerge and MediaSplitter already expose
(same banner format, same JSON purity rule, same `PROGRESS` contract, same exit codes) — but the
CLI here is **Python**, not Node, because the encode engine is `scripts/compressor.py`.

- **NEW `cli/index.py`** — the CLI. Banner `MediaShrink CLI v1.0`, printed at most once.
  Commands:
  - `shrink <file|dir> [--level 0-100] [--out-dir DIR] [--preset P]` — headless encode; a directory
    queues every video inside it; emits `PROGRESS <fileIndex> <percent>` on stdout, `OK <path> (<size>)`
    per success, `FAILED <name>: ...` on stderr; exit 0 when all files succeed, 1 if any failed
    (the batch still continues).
  - `estimate <file> [--level 0-100] [--json]` — approximate output size (`path`, `level`, `crf`,
    `quality`, `sourceBytes`, `estimatedBytes`, `estimatedRatio`, `approximate`).
  - `probe <file> [--json]` — media summary / raw JSON.
  - `paths [--json]` — resolved absolute ffmpeg / ffprobe paths.
  - `help` (`-h`, `--help`) — usage text, exit 0.
  `--level` is the compression slider only (0 = CRF 16 least compressed, 100 = CRF 32 most
  compressed, default 50); out-of-range values are rejected before any work. `--cli` / `--no-gui`
  are stripped from argv for parity with the sibling apps. stdout is forced to line buffering so
  redirected `PROGRESS` output stays live and ordered.
- **`app.bat` / `app.sh` now route** — no arguments or `--gui` launches the GUI; **any other
  argument** is forwarded to `cli/index.py` (`%*` on Windows, `"$@"` on Linux). Both launchers
  still `cd` to the project root first, so callers should pass absolute paths.
- **`deploy.ps1` creates `MediaShrink.lnk`** — the old rule forbidding the shortcut is gone for
  good; the branded `.lnk` (target `venv\Scripts\pythonw.exe` + `app.py`, `IconLocation`
  `images\icon.ico,0`) is the Windows double-click entry point.
- **`MediaShrink.desktop` renders from `packaging/mediashrink.desktop.in`** (`@ROOT@` substitution
  by `deploy.sh`), with a copy written to `packaging/mediashrink.desktop`.
- **AppUserModelID is now `mediashrink.app.1.0`** (`app.py`), so taskbar grouping/pinning tracks
  the 1.0 identity.
- **`AGENTS.md` rewritten** into the shared two-part structure used by all three apps:
  *Part 1 — Using the MediaShrink CLI* (mandatory OS detection table, deploy preflight, full
  command reference, output contracts, copy-pasteable Windows + Linux recipes, CLI failure modes)
  and *Part 2 — Developing MediaShrink* (purpose, architecture map, platform rules, invariants,
  agent workflow, documentation discipline, testing checklist, out of scope). All previous
  invariants — encode target, stderr-drain fix, branded entry points, icons-only-in-`images/`,
  no `app.exe`, project-local deps, parity, LF `.sh` — are preserved.
- **`README.md`**: states version 1.0, adds a **CLI / headless use** section (command table,
  Windows + Linux examples, output contract), notes the launcher routing, and lists `cli/index.py`
  in the project layout.
- **`debug/troubleshooting.md`**: new **CLI** section covering the branding-asset preflight abort,
  relative-path resolution against the project root, unknown commands, `--level` range, the
  unsupported-extension / empty-folder case, argparse errors that lack the `ERROR: ` prefix,
  missing-Node binary resolution, and reading batch exit codes.

**Corrections to earlier docs:** the previous `AGENTS.md` claimed `app.bat` "runs the same GUI for
CLI/scripted use" (it now routes to the CLI when given arguments) and that neither branded entry
point targets `app.bat`/`app.sh` (the Linux `.desktop` has always used `Exec=@ROOT@/app.sh`; only
the Windows `.lnk` targets the venv Python directly).

## 2026-07-28 — Branded launcher icons restored (parity with MediaMerge / MediaSplitter)

Reverses the earlier "drop `MediaShrink.lnk`" decision. `.bat` and `.sh` files cannot
carry a per-file icon — Windows draws every batch file from the global `batfile`
association (`imageres.dll,-68`), and Linux file managers do the same for shell
scripts. A generated shortcut is the only launcher that can display the app icon,
which is exactly how MediaMerge and MediaSplitter already work.

- **`deploy.ps1`** now creates **`MediaShrink.lnk`** → `venv\Scripts\pythonw.exe` + `app.py`,
  `WorkingDirectory` = project root, `IconLocation` = `images\icon.ico,0`. Warns instead of
  failing when the icon or COM object is unavailable. Removed `MediaShrink.lnk` from the
  legacy-artifact deletion list (`app.exe` is still removed).
- **`deploy.sh`** now renders **`MediaShrink.desktop`** from the new
  **`packaging/mediashrink.desktop.in`** template (`@ROOT@` substitution), mirroring
  MediaSplitter, and copies it to `packaging/mediashrink.desktop`. Replaces the inline heredoc.
- **venv hardening** added to both deploy scripts for parity with the other two apps:
  a venv carried over from the other OS (`venv/Scripts/` on Linux, `venv/bin/` on Windows),
  one whose `pyvenv.cfg` points at a Windows Python, or one missing pip is now rebuilt
  instead of failing later inside pip. Linux side bootstraps pip via `ensurepip`.
- Both deploy scripts now ensure `./packaging/` exists and print the branded launcher
  as step 1 of "Next steps".
- **`AGENTS.md`**: rule 1 no longer forbids `MediaShrink.lnk`; added rule 2 documenting the
  branded-entry-point design and the absolute-path caveat, added an explicit launcher/deploy
  parity rule and the LF-for-`.sh` convention. Renumbered the icon and encode-target rules.
- **`README.md`**: Windows quick start points at `MediaShrink.lnk`, added a "Why a `.lnk` /
  `.desktop`" section, updated the status table, deploy step list, and project layout.
- **`debug/troubleshooting.md`**: corrected the stale "there is no `MediaShrink.lnk`" claim and
  added a section for shortcuts losing their icon after the project folder is moved.

**Known caveat:** shortcuts store absolute paths. Moving or renaming the project folder
orphans both the `.lnk` and the `.desktop` — re-run the OS-appropriate deploy script to
repoint them. This is the same behavior as MediaMerge and MediaSplitter.

## 2026-07-28 — Icons only under images/; remove assets/

- Deleted duplicate **`assets/`** tree (`icon.ico` / `icon.png`).
- Code and deploy scripts reference **`images/`** exclusively (`app.py`, `deploy.ps1`, `deploy.sh`).
- Docs / `AGENTS.md` updated: no `assets/` fallback.

## 2026-07-28 — Remove app.exe; docs match current launch path

- Removed **`app.exe`** and the Windows EXE launcher build (`scripts/launcher.cs`, `scripts/build_launcher.ps1`).
- **`app.bat`** again launches `venv\Scripts\pythonw.exe` + `app.py` with no console.
- Window/taskbar branding continues via **`images/`** icons inside the Tkinter app.
- Core docs (`README.md`, `logs/changelog.md`, `debug/troubleshooting.md`) updated to the current build state.

## 2026-07-28 — README header icon + screenshots

- README title now shows the app icon from `images/icon.png` beside **MediaShrink**.
- Added **Screenshots** section embedding `screenshots/desktopGUI.png`.

## 2026-07-28 — Drop MediaShrink.lnk; brand app.bat via images/ + app.exe

- Deleted **`MediaShrink.lnk`** (no longer created by deploy).
- Added **`images/icon.ico`** and **`images/icon.png`** as the launcher icon source.
- Windows: `scripts/build_launcher.ps1` compiles branded **`app.exe`** (`/win32icon:images\icon.ico`). **`app.bat`** builds/refreshes and launches that EXE with no console (Explorer shows the custom icon on `app.exe`; `.bat` files cannot embed Explorer icons).
- GUI icon paths prefer `images/`, falling back to `assets/`.
- Updated deploy scripts, `AGENTS.md`, README, and troubleshooting accordingly.

## 2026-07-27 — Cross-platform layout + Linux deploy/launch

- Moved encode core to **`scripts/compressor.py`**; `app.py` imports it via `scripts/` on `sys.path` (project `ROOT` corrected for the new location).
- **`deploy.ps1`** now explicitly ensures **`media/`**, **`output/`**, `logs/`, and `debug/` (with `.gitkeep`), and verifies `scripts/compressor.py`.
- Added **`deploy.sh`** and **`app.sh`** for Linux with parity to Windows deploy (venv, requirements, npm/FFmpeg verify, folders, branded `MediaShrink.desktop` launcher, ready message).
- Updated **`AGENTS.md`**, **`README.md`**, and **`debug/troubleshooting.md`** for Windows + Linux cross-compatibility and current build state.

## 2026-07-27 — Estimate v3 (HEVC-aware) after an already-HEVC source

Sample C was already **x265/HEVC** (~4.10 GB → **1.60 GB** @ CRF 21.1). Old absolute-CRF estimate said ~3.29 GB (+105%).

Estimator now:
- Detects HEVC sources and anchors near ~40% of source size (mild CRF slope)
- Keeps fatness blend for non-HEVC (e.g. an h264 source)
- Recheck vs known outputs: sample A ~−6%, sample B ~−7%, sample C ~+27% (was ~+105%)

**Outputs (CRF ~24, libx265 medium, Main10 + AC3 5.1):**

| Source | Estimate (old) | Actual | Notes |
|--------|----------------|--------|-------|
| Sample A (h264 source) | ~2.84 GB | **1.27 GB** (~1.26 GB in Explorer) | HEVC Main10 1920x800, AC3 6ch |
| Sample B (HEVC source) | ~3.43 GB | **2.05 GB** | HEVC Main10 1920x816, AC3 6ch |

**Estimator update:** lowered full-frame CRF-23 reference bitrate and scaled by fitted 1080p frame area (cinematic sources are not full 1920x1080). Recalibrated estimates land near ~1.5 GB (sample A) and ~1.9 GB (sample B) vs the old ~2.8 / ~3.4 GB overshoots. UI marks estimates as approximate.

## 2026-07-27 — User validation (in progress)

**Confirmed working on Windows:**

- Deploy / launch path is usable; Tkinter-only window (no lingering console).
- Encode **progress bar and % status advance** during compression (deadlock fix validated).
- **Custom icon** appears on the taskbar and for the branded launcher / `.bat` flow (`MediaShrink.lnk` + `assets\icon.ico`).
- Compression slider + GB estimate UI populated for a sample source while encoding.

**Still pending (post-processing):** *(completed in entry above)*

- Full encode completion for both sample sources
- Output playback checks (1080P HEVC 10-bit 5.1)
- Final size vs estimate comparison and any quality notes

## 2026-07-26 — Encode hang + icon fixes

- Fixed FFmpeg deadlock: stderr is drained on a background thread so progress/`pipe:1` can advance (encode no longer sticks at "Starting...").
- Window/taskbar branding: set Windows AppUserModelID, re-apply `assets\icon.ico`, and create `MediaShrink.lnk` (also via `deploy.ps1` / `app.bat`) so the launcher uses the project icon instead of the Python script icon.

## 2026-07-26 — Initial Windows application

- Added agent instruction set in `AGENTS.md` (Windows-only, deploy/run rules, docs discipline, encode target).
- Built Python Tkinter GUI (`app.py`) with browse + path entry, compression slider, GB size estimate, progress bar, cancel, activity log, and output folder helpers.
- Added encode core (`compressor.py`): ffprobe metadata, heuristic size estimates, libx265 Main10 1080p + AC3 5.1 FFmpeg pipeline.
- Wired Node helpers (`package.json`, `scripts/resolve_bins.js`) using `ffmpeg-static` / `ffprobe-static`.
- Added one-shot `deploy.ps1` (creates `venv\`, installs `requirements.txt` + `node_modules\`, verifies binaries, prints ready message).
- Added `app.bat` that relaunches hidden and runs `pythonw.exe` so only the Tkinter window is visible; closing the window ends the process.
- Wrote core docs: `README.md`, `logs/changelog.md`, `debug/troubleshooting.md`.
- Sample sources ready under `media\`; outputs default to `output\`.
- Window/taskbar icon: `assets\icon.ico`; README brand image: `assets\icon.png`.
