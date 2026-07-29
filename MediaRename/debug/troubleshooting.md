# MediaRename troubleshooting

## Deploy / virtualenv

### `python3: command not found`
Install Python 3.10+ for your distro, then re-run `bash deploy.sh`.

### `ensurepip is not available` / venv creation fails
On Debian/Ubuntu: `sudo apt install python3-venv`. Then re-run `bash deploy.sh`.

### `ERROR: Python venv is missing or incomplete`
The launcher refuses to start until the app is deployed. Deploy first from the project directory:

```bash
# Linux
cd MediaRename
bash deploy.sh
```

```powershell
# Windows
cd MediaRename
.\deploy.ps1
```

The launchers look for `./venv/bin/python` (Linux) or `venv\Scripts\python.exe` (Windows). If a
venv built for the *other* OS is present, the deploy script detects it and rebuilds it.

### `project path contains ':' and cannot host a virtualenv`
POSIX uses `:` as the `PATH` separator, so a venv underneath such a path corrupts `PATH`. This
bites on GVFS SMB mounts:

```text
/run/user/<uid>/gvfs/smb-share:server=server,share=share/...
```

`deploy.sh` stops with this error rather than putting the venv somewhere surprising. Move the app
itself to local disk (e.g. `~/apps/MediaRename`) and re-run `./deploy.sh`. Renaming media that
lives *on* the SMB share still works — only the app has to live locally.

### Missing `data/operations/` after a git clone
Empty directories are not stored in git. That is expected. `deploy.sh` must be run after clone; it creates and verifies:

```
data/
data/operations/
logs/
debug/
```

If rename/undo fails with “No such file or directory” under `data/operations`, re-run `bash deploy.sh` (or `mkdir -p data/operations`).

### `chmod: Operation not supported` on scripts
Some SMB/GVFS mounts do not support Unix execute bits. Use `bash deploy.sh` / `bash app.sh …` instead of `./deploy.sh` / `./app.sh`.

## Path resolution

### Library path not found
Pass the show root that contains `Season #` folders. Quote paths with spaces:

```bash
./app.sh rename "/home/user/media/ShowName"
./app.sh prefix "/home/user/media/ShowName" --text "ShowName"
```

`smb://` and `file://` URIs are also accepted when the host can resolve them to a real filesystem path.

### Spaces / `%20` in paths
Encoded and decoded forms are accepted. Always quote the argument in the shell.

## Scan / rename behavior (`rename` → `S##E##`)

### No Season directories detected
Folders must match patterns such as `Season 1`, `Season 01`, `Series 2`, or `S3`. Only immediate children of the library root are scanned.

### Files skipped: “no recognized episode prefix”
The filename must start with a supported number schema (`1. Title`, `01 - Title`, etc.). If your pattern is different, extend `EPISODE_PREFIX_PATTERNS` in `scripts/app.py`.

### Files skipped: “already has SxxExx code”
Intentional for `rename`. Already-coded names are left alone so re-runs are safe (validated by re-scanning a fully renamed library).

### Collision / target already exists
Two sources mapped to the same target name, or the destination file is already present. Fix duplicates manually, or undo a partial run, then retry.

### Wrong episode numbers
Episode comes from the **leading number in the filename**, not filesystem order. Season comes from the **folder name**. Preview carefully before confirming.

## Show-title prefix behavior (`prefix`)

### When to use `prefix` instead of `rename`
Use `prefix` when files already have usable `SxEy` (or other) codes but the show name is missing from the filename, e.g. `S10E2.avi` → `ShowName S10E2.avi`.

`rename` will not help in that case: it skips anything that already starts with `SxxExx`.

### Nothing to rename / already has prefix
Idempotent. Files whose basename already starts with the chosen title (case-insensitive) are skipped. Validated by re-running a prefix injection over an already-prefixed library.

### Trailing space in `--text`
`--text "ShowName"` and `--text "ShowName "` both become the prefix `ShowName ` (single trailing space). Empty text is rejected.

### Example commands

```bash
bash deploy.sh
./app.sh prefix "/home/user/media/ShowName" --text "ShowName" --dry-run
./app.sh prefix "/home/user/media/ShowName" --text "ShowName" --yes
./app.sh history
# if needed:
./app.sh undo 20260728_051044
```

## Undo

### Undo cannot find the current file
Someone moved/renamed files after the operation. Manifests still list intended paths under `data/operations/`. Restore manually using that JSON if needed.

### Undo target occupied
The original filename already exists again. Move/remove the blocker, then re-run `./app.sh undo <ID>`.

### Find the operation id
```bash
./app.sh history
```
Ids also appear in `logs/changelog.md` and in the success panel after a rename/prefix run. Both modes share the same undo path.

## Logging

| Artifact | Purpose |
| --- | --- |
| `logs/mediarename_*.log` | Detailed DEBUG/INFO rename trace |
| `logs/changelog.md` | Human summary of each operation |
| `data/operations/op_*.json` | Exact src→dst pairs for undo (`mode`: `rename` or `prefix`) |

## Validated runs

### 21-season library — `rename` (2026-07-27)

| Check | Result |
| --- | --- |
| Seasons detected | 21 (`Season 1` … `Season 21`) |
| Schema | `N. title` (155 matches) |
| Renamed | 155 / 155 (0 errors) |
| Spot-check | `Season 1/S01E01 ShowName - Episode Title.mp4` |
| Idempotent re-scan | All files skipped as already `SxxExx` |
| Undo id | `20260727_154853` |

```bash
bash deploy.sh
./app.sh rename "/home/user/media/ShowName" --dry-run
./app.sh rename "/home/user/media/ShowName" --yes
./app.sh undo 20260727_154853   # if needed
```

### 25-season library — `prefix` (2026-07-28)

| Check | Result |
| --- | --- |
| Seasons detected | 25 (`Season 1` … `Season 25`) |
| Mode | show-title prefix (`ShowName `) |
| Renamed | 741 / 741 (0 errors) |
| Spot-check | `Season 1/ShowName s01E13.mp4` |
| Idempotent re-run | All files skipped as already having the `ShowName` prefix |
| Undo id | `20260728_051044` |
| Deploy note | App deployed on local disk; the media itself lived on an SMB mount |

```bash
bash deploy.sh
./app.sh prefix "/home/user/media/ShowName" --text "ShowName" --dry-run
./app.sh prefix "/home/user/media/ShowName" --text "ShowName" --yes
./app.sh undo 20260728_051044   # if needed
```
