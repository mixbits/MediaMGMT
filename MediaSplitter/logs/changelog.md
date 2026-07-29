# Changelog

All notable changes to MediaSplitter are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/); versions follow SemVer.

## [1.0] - 2026-07-28 — documentation alignment across the MediaMGMT family

Documentation-only change set. **No `.js`, `.py`, `.bat`, `.sh`, `.ps1` or
`.json` file was touched** — MediaSplitter is the reference implementation of
the shared CLI format and its command surface already matched the target, so
the engine is unchanged.

### Changed

- **`AGENTS.md` restructured to the shared two-part skeleton** used by
  MediaMerge, MediaShrink and MediaSplitter, so all three files are
  interchangeable in shape:
  - **Part 1 — Using the MediaSplitter CLI**: mandatory OS detection table
    (signal → OS → deploy script → launcher) with explicit wrong-OS examples,
    deployment preflight, a full command/flag reference, the universal output
    contracts (banner, JSON purity, `PROGRESS <segIndex> <percent>`, exit
    codes, `ERROR: ` on stderr), copy-pasteable Windows **and** Linux recipes
    (JSON probe, end-to-end probe→split, copy-mode split to `--out-dir`,
    PROGRESS consumption, post-move verification), and a failure-mode table.
  - **Part 2 — Developing MediaSplitter**: project purpose and scope,
    file→one-line architecture map (now including the `cli/` files,
    `package.json` and `requirements.txt`), platform rules (LF + executable
    `.sh`, mandatory `.sh`/`.ps1`+`.bat` parity, project-local deps only,
    pip via the venv's `python -m pip`), the existing invariants, agent
    workflow, documentation discipline, testing checklist and out-of-scope
    list. All previous invariants, checklist items and out-of-scope entries
    were preserved and reorganised, not dropped.
- **`README.md`**: states **version 1.0** under the title, notes the three
  sibling apps, and gains a **CLI / headless use** section with Windows and
  Linux command blocks, a flag table, the stable output contracts and a sample
  split tail. The existing structure, screenshots and layout tables are intact;
  the usage table now shows `paths` as `paths` / `paths --json`.
- **`debug/troubleshooting.md`**: new **CLI usage (agents and scripts)**
  section covering cut-validation errors, `--at`/`--mode` misuse, unknown
  commands, JSON-parse failures caused by staging notes, relative-path and
  Git-Bash path rewriting, and the zero-argument GUI trap.

### Notes

- The shipped version string is **1.0** everywhere in code
  (`MediaSplitter CLI v1.0` in `cli/index.js`, `"version": "1.0.0"` in
  `package.json`). The earlier `[1.1.0]` heading below numbered a same-day
  rename in this file only and was never a released version; documentation now
  consistently says 1.0.
- `paths` runs **with or without** `--json` (without it: banner plus two
  readable lines). Earlier docs and the built-in usage text show only
  `paths --json`; the code has always accepted both and the docs now say
  `paths [--json]`.
- Verified while writing these docs (Windows 11, this checkout): `help`,
  `paths`, `paths --json` (pure JSON, exit 0), `probe <missing> --json`
  (empty stdout, `ERROR:` on stderr, exit 1), `split` without `--at`
  (exit 1), unknown command (exit 1). No split job was re-run.

## [1.1.0] - 2026-07-28

### Changed

- **Application renamed to MediaSplitter** (previously videosplitter /
  VideoSplitter) across the entire codebase: window title and Tk
  `className`/`StartupWMClass`, CLI banner, npm package name
  (`mediasplitter`), env-var prefix (`MEDIASPLITTER_*`), AppUserModelID
  (`mediasplitter.app.1.0`), noexec staging cache dir
  (`~/.cache/mediasplitter/bin`), desktop template
  (`packaging/mediasplitter.desktop.in` → `MediaSplitter.desktop`), Windows
  shortcut (`MediaSplitter.lnk`), and all documentation.
- README header now shows `images/icon.png` inline next to the MediaSplitter
  name, and a Screenshots section at the bottom embeds
  `screenshots/desktopGUI.png`.

### Verified

- The branded launcher entry created by deploy is **confirmed showing its icon
  correctly in the OS file manager** — 2026-07-28.
- Post-rename: `py_compile` clean, GUI runtime smoke test all-pass, CLI
  banner/probe/split regression re-run OK, `bash -n` clean on both shell
  scripts, `deploy.ps1` re-run created `MediaSplitter.lnk`.

## [1.0.2] - 2026-07-28

### Changed

- User-facing branding is now spelt **MediaSplitter**: Tk window title,
  messagebox titles, CLI banner, and the Linux desktop entry (`Name=` and
  `StartupWMClass=`, with the Tk `className` set to match). Technical
  identifiers (package name, env-var prefix, cache dir, AppUserModelID) stay
  lowercase `mediasplitter`.

### Added

- Branded launcher entries with the app icon, since `.bat`/`.sh` files cannot
  carry custom icons in Explorer/file managers:
  - Windows: `deploy.ps1` creates `MediaSplitter.lnk` (targets
    `venv\Scripts\pythonw.exe` directly — icon + zero console).
  - Linux: `deploy.sh` and `app.sh --gui` generate `MediaSplitter.desktop` at
    the project root (plus the `packaging/` copy) with absolute paths.
  - Both are regenerated by re-running deploy after moving the project folder,
    and both are gitignored.

## [1.0.1] - 2026-07-28

### Fixed

- **app.bat GUI launch is now headless**: the GUI branch starts
  `venv\Scripts\pythonw.exe` detached (`start`), so no console window stays
  open; the app terminates when the Tk window is closed. Preflight errors now
  `pause` so double-click users can read them. GUI subprocess calls pass
  `stdin=DEVNULL` for consoleless (pythonw) operation. Unix `app.sh` needs no
  equivalent change — it `exec`s the venv Python and desktop launches carry
  no terminal.
- **Windows taskbar/window icons**: the AppUserModelID is now set BEFORE the
  Tk root window is created (previously it was set after, so Explorer kept
  grouping the window under python.exe and showed the Python icon), branding
  is re-asserted once after the window maps, and the window now registers a
  full multi-size icon set (16–256 px rendered from images/icon.png) instead
  of a single image, alongside `iconbitmap` with images/icon.ico.
- **Initial window no longer overflows the screen**: the fixed UI rows are
  measured at startup and the preview pane is granted only the height that
  fits within the (DPI-virtualized) screen budget, so the console pane is
  visible on first launch even on scaled 1080p displays. Maximizing grows
  only the preview pane, keeping the full-size layout as before.

## [1.0.0] - 2026-07-28

### Added

- **Node CLI engine** (`cli/`): `split`, `probe [--json]`, `paths --json`, `help`.
  - Cut times accept seconds or `HH:MM:SS(.mmm)`; sorted, deduplicated, and
    validated (strictly inside the duration, 1–4 cuts → 2–5 segments) with
    specific error messages before any ffmpeg run.
  - **precise** mode: per-segment re-encode (`libx264 -preset medium -crf 20`,
    AAC 192k, `yuv420p`, `+faststart`, `.mp4`) using input-seek + re-encode for
    frame-accurate cuts.
  - **copy** mode: per-segment stream copy keeping the source extension, with a
    keyframe-snapping warning printed by both CLI and GUI.
  - Sequential segment execution with per-segment `PROGRESS <seg> <pct>` lines
    (parsed from `-progress pipe:1`), per-segment size/duration report, final
    `N ok, M failed` summary, non-zero exit on any failure.
  - Outputs: `output/<inputBasename>_<YYYY-MM-DDTHH-MM-SS>/part_<i>_of_<N>`.
  - noexec staging: binaries that cannot execute in place (noexec mounts,
    common on NAS and network shares) are copied to
    `~/.cache/mediasplitter/bin`, chmod 755, re-tested;
    same-size staged copies are reused. All spawn failures surface the real
    error message, never a bare "unknown error".
- **Tk GUI** (`python/`): dark-themed branded window with file row + probe
  info, ffmpeg frame-server preview (debounced scrubbing, latest-wins worker),
  transport controls with keyboard bindings, play/pause with sounddevice audio
  (graceful silent fallback), canvas timeline with draggable playhead and
  selectable cut markers, editable playhead/cut time entries, live segment
  table, mode selector with copy-mode caveat, split runner with per-segment +
  overall progress bar driven by `PROGRESS` lines, streaming console pane with
  `Clear log`, busy guard, and close protection during running jobs. All
  worker output flows through a queue drained by Tk `after()` polling.
- **Launchers**: `app.bat` / `app.sh` — validate `node_modules/` +
  `ffmpeg-static`, require both icon files, create `output/`, export
  `MEDIASPLITTER_ROOT` / `MEDIASPLITTER_ICON_ICO` / `MEDIASPLITTER_ICON_PNG` /
  `MEDIASPLITTER_PLATFORM`, route no-args/`--gui` to the venv GUI and
  everything else to the Node CLI. `app.bat` forwards with `%*` in every
  branch; `app.sh` regenerates `packaging/mediasplitter.desktop` with absolute
  paths on GUI launch.
- **Deploy scripts**: `deploy.ps1` / `deploy.sh` with feature parity — check
  node/npm/python, `npm install --no-fund --no-audit`, create/repair `./venv`
  (wrong-platform and incomplete-venv detection on BOTH platforms, Unix
  `ensurepip` fallback for minimal Python builds), install `requirements.txt`,
  create project folders, verify binary resolution, print next steps.
- **Docs**: README, this changelog, `debug/troubleshooting.md`, `AGENTS.md`.

### Verified (2026-07-28, Windows 11, Node 24.16.0, Python 3.12.4)

- `deploy.ps1` end-to-end: project-local `node_modules/` + `venv/` (Pillow
  12.3.0, sounddevice 0.5.5, numpy 2.5.1), binary resolution OK.
- `help`, `probe`, `probe --json`, `paths --json` run cleanly after install.
- Generated two lavfi test clips (`testsrc2`+`sine` 30s/640x360/30fps with
  audio; 12s/320x240/25fps without audio) with the bundled ffmpeg:
  - precise split at 10,20 → 3 files, ffprobe durations exactly
    10.000 / 10.000 / 10.000 s.
  - copy split at 10,20 → 3 files, durations 10.200 / 11.834 / 13.421 s —
    the documented keyframe snapping.
  - precise split of the audio-less clip at 6.5 → 2 files, 6.52 / 5.52 s.
- Validation errors verified: out-of-range cut, unparseable time, 5 cuts,
  duplicate cuts (deduplicated to one), missing input, unknown mode.
- `PROGRESS <seg> <pct>` lines confirmed on stdout during splits.
- GUI: `py_compile` clean; runtime smoke test (real Tk instance) confirmed
  engine resolution, probe-driven media info, preview frame rendering via the
  scrub worker, cut placement, and segment table — no errors logged.
- Launcher routing verified for `help`, `paths --json`, and error exit codes;
  `app.sh`/`deploy.sh` pass `bash -n`, are LF-only, and marked executable.
