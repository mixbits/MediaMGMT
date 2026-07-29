# MediaRename changelog

Curated, human-written history of what shipped. **Never machine-appended.**

Run history goes to `logs/operations.md`; machine-readable undo manifests live in
`data/operations/op_*.json`; per-run detail logs in `logs/mediarename_*.log`.

> Paths and filenames in the historical entries below have been replaced with
> placeholders for publication.

---

## 2026-07-29 — `app.py` moved into `scripts/` (suite Task #1)

Housekeeping for layout parity with the other four applications in the suite. **No behaviour,
flag, or output-contract change — the version stays 1.0.**

- **`app.py` → `scripts/app.py`.** This file is both the Typer CLI and the engine the GUI
  imports, so the move touched every entry point.
- **`APP_DIR` anchor corrected** to `Path(__file__).resolve().parent.parent`. This was the
  dangerous part: `OPS_DIR` derives from it and holds the **undo manifests**. A missed anchor
  would have silently pointed the journal at `scripts/data/operations` and orphaned every
  existing undo record. Verified after the move that all 8 manifests still resolve.
- **`gui/app_window.py`** now puts `scripts/` on `sys.path` so `import app as engine` still
  resolves — the highest-risk edit, since a silent failure would leave the GUI without an engine.
  Verified the GUI and CLI load the *same* module object.
- **Launchers and deploy updated**: `app.bat` → `scripts\app.py`, `app.sh` → `$ROOT/scripts/app.py`,
  and both deploy scripts now check for and verify `scripts/app.py --help`.
- **`run.sh` deleted.** `app.sh` has replaced it entirely.
- `README.md` layout tree rewritten to match the current structure.

**Verified.** Deploy exits 0, the branded launcher entry regenerated, `--help` and
`history` exit 0, a `rename` → `undo` round-trip restored the original filenames exactly, the GUI
constructs with its icon, and nothing leaked into `scripts/logs` or `scripts/data`.

---

## Project bootstrap

- **2026-07-27** — Initial version created for season-folder `S##E##` injection (`N. Title` → `S##E## Title`), with deploy-local `./venv`, confirmation prompts, logging, and undo.
- **2026-07-27** — Validated end-to-end against a 21-season test library (**155** files renamed, **0** errors). Operation id `20260727_154853`. Re-scan confirmed already-coded `SxxExx` files are skipped.
- **2026-07-27** — Simplified deploy to always use an in-project `./venv` only. Docs updated to match.
- **2026-07-27** — `deploy.sh` explicitly creates and verifies `data/`, `data/operations/`, `logs/`, and `debug/` so fresh git clones (which omit empty directories) are operation-ready after deploy.
- **2026-07-28** — Added **`prefix`** mode: inject a show-title prefix (normalized with a trailing space, e.g. `ShowName` → `ShowName `) onto media under `Season *` folders, with the same dry-run / confirm / logging / undo path as `rename`. Original `rename` (`S##E##` injection) retained unchanged.
- **2026-07-28** — Interactive menu updated to include show-title prefix.
- **2026-07-28** — Validated `prefix` against a 25-season test library (**741** AVI/MP4 files, **0** errors). Operation id `20260728_051044`. Idempotent re-run skips files that already start with the injected title. Core docs (`README.md`, `debug/troubleshooting.md`, `logs/changelog.md`) updated for dual-mode versatility.

<!-- HISTORICAL: the operation sections below were appended by the engine when it still
     wrote run history here. It no longer does - run history goes to logs/operations.md,
     and this changelog is curated by hand. The per-file from/to tables the engine wrote
     were replaced with placeholder examples for publication. The technical result of each
     run is kept. -->

## Operation `20260727_154853`

- Mode: `rename` (`S##E##` injection)
- Source: a season-foldered library on an SMB share mounted through GVFS
  (`/run/user/<uid>/gvfs/smb-share:server=server,share=share/...`)
- Seasons detected: **21**
- Renamed: **155** file(s)
- Errors: **0**
- Dominant schema: `N. title`
- Manifest: `data/operations/op_20260727_154853.json`
- Log: `logs/mediarename_20260727_154852.log`

What the run exercised: season-folder discovery across 21 directories, the `N. title`
episode-prefix schema, collision detection over the whole batch, per-file journal flush,
and an idempotent re-scan that skipped every already-coded file.

| From | To |
| --- | --- |
| `1. ShowName - Episode Title.mp4` | `S01E01 ShowName - Episode Title.mp4` |
| `2. ShowName - Episode Title.mp4` | `S01E02 ShowName - Episode Title.mp4` |
| `5. ShowName - Episode Title.avi` | `S03E05 ShowName - Episode Title.avi` |

## Operation `20260728_051044`

- Mode: `prefix` (show-title injection)
- Source: a season-foldered library on an SMB share mounted through GVFS
  (`/run/user/<uid>/gvfs/smb-share:server=server,share=share/...`)
- Seasons detected: **25**
- Renamed: **741** file(s) (mixed `.avi` / `.mp4`)
- Errors: **0**
- Manifest: `data/operations/op_20260728_051044.json`
- Log: `logs/mediarename_20260728_051044.log`

What the run exercised: prefix normalization to a single trailing space, case-insensitive
skip of files that already carried the title, mixed-extension traversal, and a 741-entry
undo manifest written incrementally.

| From | To |
| --- | --- |
| `s01E13.mp4` | `ShowName s01E13.mp4` |
| `S10E2.avi` | `ShowName S10E2.avi` |
| `S25E01.mp4` | `ShowName S25E01.mp4` |
