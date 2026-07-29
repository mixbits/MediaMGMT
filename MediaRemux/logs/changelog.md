# MediaRemux changelog

Human-readable project and run history. Machine detail lives in `logs/remux_*.log` and `logs/summary_*.txt`.

Agent guide: [AGENTS.md](../AGENTS.md). Overview: [README.md](../README.md). Troubleshooting: [debug/troubleshooting.md](../debug/troubleshooting.md).

---

## 2026-07-29 - GUI restyled to the shared MediaMGMT theme

The GUI used a colour-tinted background with saturated component fills, which made
it the visual odd-one-out next to MediaMerge, MediaShrink and MediaSplitter. It now
uses MediaShrink's palette and component treatment verbatim - MediaShrink is the
closest sibling (Python-native Tk with a form, progress bar and activity log).

**Palette** (constants at the top of `gui/app.py`, previously inline literals):

| Role | Was | Now |
|---|---|---|
| Window background | `#0f1720` (blue-tinted) | `#1a1d23` (neutral slate) |
| Card / section | - | `#232833` |
| Title text | `#7dd3fc` (vibrant sky) | `#e8eaed` (near-white) |
| Primary button | `#16a34a` filled green | **no fill** - semibold weight only |
| Progress bar | `#38bdf8` (bright cyan) | `#3d8bfd` (muted blue) |
| Activity log | `#111827` / `#e5e7eb` | `#12151a` / `#d7dde8` |
| Input / dropdown | Tk default (white) | `#2b3140` |

**Rules the family follows, now documented in `_build_style()`:**

- neutral dark background, never a colour-tinted one
- near-white title, muted grey secondary text
- buttons stay neutral; the primary action is weighted with a semibold font,
  not a coloured fill
- exactly one accent hue (`#3d8bfd`), and only on the progress bar

**Layout** now mirrors MediaShrink's card structure: plain header, then
`Source folder` / `Conversion` / `Progress` / `Activity` `LabelFrame` sections.

**Combobox fix.** `style.configure("TCombobox", ...)` alone does not darken the
widget - the readonly state overrides the field colours, and the drop-down popup
is a classic Tk `Listbox` that only responds to the option database. Both halves
are now handled: every colour is also mapped for `("readonly",)`, and
`*TCombobox*Listbox.*` options are registered before the popup is built.
Checkbutton indicators were darkened the same way (`indicatorbackground`).

Verified by resolving the live widget values rather than by eye:

```
TCombobox fieldbackground  default=#2b3140  readonly=#2b3140
popdown .f.l -background   = #2b3140   -selectbackground = #3d8bfd
Accent.TButton background  = #1a1d23   (no fill)
Horizontal.TProgressbar    = #3d8bfd
```

`screenshots/desktopGUI.png` still shows the pre-restyle build and should be
recaptured on an interactive desktop session.

---

## 2026-07-29 — MediaRemux 1.0: generalized, lossless-first, CLI added

MediaRemux became a general, lossless container converter with a headless CLI. Cache directory `mediaremux` (`%LOCALAPPDATA%\mediaremux\` / `~/.cache/mediaremux`); environment contract `MEDIAREMUX_ROOT`, `MEDIAREMUX_ICON_ICO`, `MEDIAREMUX_ICON_PNG`, `MEDIAREMUX_PLATFORM`; Windows AppUserModelID `MediaRemux.App`.

**Generalized to any container**

- **2026-07-29** — Replaced the hardcoded `Season */*.flv` walk of the parent directory with `find_media_files(root, recursive=)`, which accepts **any directory or a single file** and matches 22 extensions: `.flv .mp4 .m4v .mkv .mov .avi .wmv .webm .ts .m2ts .mts .mpg .mpeg .3gp .ogv .asf .rm .rmvb .divx .vob .f4v .m2v`. Recursion is on by default (`--no-recursive` to disable). `find_flv_files()` remains as a backwards-compatible alias.
- **2026-07-29** — Outputs land **beside each source file** unless `--out-dir DIR` is given; `--out-dir` collisions are suffixed `.2`, `.3`, …

**Lossless-first design (the product identity)**

- **2026-07-29** — A remux is now defined as `ffmpeg -c copy`: bitstreams are copied bit-for-bit, nothing is decoded, and the job runs at disk speed.
- **2026-07-29** — `--to auto` (the default) picks **MP4** when every stream is MP4-compatible (plus `-movflags +faststart`), otherwise **MKV** — Matroska accepts virtually any codec, so it is the universal lossless fallback. `auto` never re-encodes.
- **2026-07-29** — **AVI** is only used when explicitly requested. It cannot hold H.264 B-frames or H.265 correctly and has no subtitle support, so forcing it usually forces a re-encode; `auto` will never choose it, and `plan_remux()` warns every time.
- **2026-07-29** — If a target cannot be reached losslessly the file is **REFUSED** with a reason, not silently re-encoded. `--allow-reencode` is the only override, and every re-encoded file is reported (`mode=reencode`, `lossless=false`, plus a warning).

**New headless CLI (`cli/index.py`)**

- **2026-07-29** — Added `cli/index.py` — Python, because the engine (`gui/remux_engine.py`) is Python; the same arrangement MediaShrink uses. Banner `MediaRemux CLI v1.0`, printed at most once.
- **2026-07-29** — Command surface: `remux <file|dir> [--to auto|mp4|mkv|avi] [--out-dir DIR] [--no-recursive] [--allow-reencode] [--overwrite] [--dry-run]`, `plan <file> [--to ...] [--json]`, `probe <file> [--json]`, `paths [--json]`, `help` (also `-h`, `--help`).
- **2026-07-29** — `--json` is **per-subcommand** (`plan`, `probe`, `paths`); `remux` has no JSON mode and is parsed from stdout. `--cli` / `--no-gui` are stripped from argv before parsing.
- **2026-07-29** — Output contracts: `paths --json` → `{ffmpeg, ffprobe}`; `probe --json` → `path, container, durationSec, sizeBytes, streams[{index, kind, codec, language, title}]`; `plan --json` → `source, targetContainer, mode, lossless, reasons[], droppedStreams[], warnings[]`. `remux` emits `PROGRESS <fileIndex> <percent>` (0 then 100 per file), `OK <path>  (<container>, <mode>, lossless=<bool>, <n> bytes)` or `SKIP <path>` on stdout, `REFUSED`/`FAILED` on stderr, and a final `Finished: <n> ok, <n> skipped, <n> failed/refused`. Exit `0` on success, `1` on any failure **or refusal**. Errors are `ERROR: <msg>` on stderr, except argparse-level errors which print a bare `usage:`/`error:` block (still exit 1).

**Launchers and deploy**

- **2026-07-29** — `app.bat` / `app.sh` now route: no arguments or `--gui` → GUI; **any other argument → the CLI**. `app.bat` forwards arguments with `%*` in every branch — the old launcher forwarded `%1 %2 … %9` and silently truncated at nine arguments.
- **2026-07-29** — Both launchers preflight `node_modules/` and `node_modules/ffmpeg-static`, the venv Python and **both** icons, export the `MEDIAREMUX_*` contract, create `logs/`, and send every diagnostic to stderr so `--json` stdout stays parseable.
- **2026-07-29** — `deploy.ps1` creates the branded **`MediaRemux.lnk`** Explorer shortcut; `deploy.sh` renders **`MediaRemux.desktop`** from the new `packaging/mediaremux.desktop.in`. Both deploy scripts now verify that `cli/index.py help` actually runs before reporting success.

**GUI**

- **2026-07-29** — `gui/app.py` gained a source-folder `Browse...` button, a **Convert to** dropdown (`auto` / `mp4` / `mkv` / `avi`), a **Search subfolders** checkbox, and an **Allow re-encode (NOT lossless)** checkbox. The GUI keeps running through `gui/remux_engine.run_batch()`, so GUI and CLI can never disagree about what is lossless.

**Verification**

- **2026-07-29** — FLV (h264 + aac) → **MP4** chosen automatically, `lossless=true`.
- **2026-07-29** — WebM (vp9 + vorbis) → **MKV**; MP4 correctly rejected because **vorbis** is not MP4-safe, still `lossless=true`.
- **2026-07-29** — `--to avi` on an h264 + aac source without `--allow-reencode`: **REFUSED**, exit 1.
- **2026-07-29** — **Losslessness verified by bitstream MD5**: for both conversions above, the video and audio stream MD5s were byte-identical before and after (`ffmpeg -i FILE -map 0:v:0 -c copy -f md5 -`).
**Documentation**

- **2026-07-29** — Rewrote `AGENTS.md` into the shared two-part shape (Part 1 — using the CLI as a tool; Part 2 — developing the app), rewrote `README.md` around lossless container conversion and the MP4 → MKV → (AVI) strategy, and added a CLI section to `debug/troubleshooting.md`.

## Project history

- **2026-07-27** — Built as a self-contained FLV→MP4 batch remuxer with bundled static ffmpeg/ffprobe (johnvansickle 7.0.2), stream-copy when possible, H.264/AAC re-encode fallback for FLV1/MP3, local staging, skip-if-complete, and logging under `logs/`.
- **2026-07-27** — Validated on a large FLV batch: **153 / 153** files converted (115 copy, 38 re-encode), **0** failures.
- **2026-07-27** — Added core documentation: `README.md`, `logs/changelog.md`, `debug/troubleshooting.md`.
- **2026-07-27** — Added `deploy.sh` one-shot installer: creates `bin/`, `vendor/`, `logs/`, `debug/`; installs project-local static ffmpeg/ffprobe from `vendor/ffmpeg-static.tar.xz` or downloads a johnvansickle build when the tarball is absent.
- **2026-07-28** — Added `deploy.ps1` Windows twin: `bin/ffmpeg.exe` + `bin/ffprobe.exe` from `vendor/ffmpeg-windows.zip` (or gyan.dev / BtbN download). Linux and Windows vendor archives coexist.
- **2026-07-28** — Added the `app.sh` / `app.bat` launcher pair and `AGENTS.md`. Cache prefix `mediaremux`.
- **2026-07-28** — Tkinter GUI (`gui/`), headless launch via `app.sh` / `app.bat`, icons in `images/`. `requirements.txt` + project `./venv` created by deploy (pip only into venv).
- **2026-07-28** — Removed `.desktop` / `.lnk` launchers. Icons are applied through **`app.sh` / `app.bat` → GUI** (`images/icon.png`, `images/icon.ico` on window title bar and taskbar). Core docs updated for current build.

## Operation `20260727_094853` (first large batch)

- Root: a single media tree scanned with the pre-1.0 `Season */*.flv` walk
- Total FLV: **153**
- Succeeded: **153**
- Skipped: **0**
- Failed: **0**
- Modes: 115× stream-copy (`h264+aac`), 38× re-encode (`flv1+mp3` → H.264 + AAC)
- Finished: 2026-07-27
- Summary: `logs/summary_20260727_094853.txt`
- Detail log: `logs/remux_20260727_094853.log`

After this run the source FLVs were deleted; the MP4 (and pre-existing AVI) outputs remained for downstream renaming by a separate tool.
