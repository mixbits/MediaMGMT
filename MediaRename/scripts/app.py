#!/usr/bin/env python3
"""
MediaRename — batch TV-series episode renamer driven by Season subdirectories.

Modes:
  - rename: inject S##E## from folder season + leading episode-number prefixes
  - prefix: inject a show-title prefix (e.g. "ShowName ") onto media filenames

Both modes support interactive confirmation, dry-run, logging, and undo.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import urllib.parse
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.table import Table

# This file lives in scripts/, so the project root is TWO levels up. OPS_DIR in
# particular must resolve to the project root - it holds the undo manifests, and
# a wrong anchor would silently orphan every existing one under scripts/.
SCRIPTS_DIR = Path(__file__).resolve().parent
APP_DIR = SCRIPTS_DIR.parent
LOGS_DIR = APP_DIR / "logs"
OPS_DIR = APP_DIR / "data" / "operations"
MEDIA_EXTENSIONS = {
    ".mp4",
    ".mkv",
    ".avi",
    ".mov",
    ".m4v",
    ".wmv",
    ".flv",
    ".webm",
    ".ts",
    ".m2ts",
}

# Season folder patterns (directory name)
SEASON_DIR_PATTERNS = [
    re.compile(r"^Season\s*0*(\d+)$", re.IGNORECASE),
    re.compile(r"^Series\s*0*(\d+)$", re.IGNORECASE),
    re.compile(r"^S(?:eason)?\s*0*(\d+)$", re.IGNORECASE),
    re.compile(r"^(\d+)$"),
]

# Leading episode-number schemas in filenames (ordered: most specific first)
EPISODE_PREFIX_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("N. title", re.compile(r"^(?P<ep>\d+)\.\s*(?P<rest>.+)$")),
    ("N - title", re.compile(r"^(?P<ep>\d+)\s*[-–—]\s*(?P<rest>.+)$")),
    ("Nx title", re.compile(r"^(?P<ep>\d+)x\s*(?P<rest>.+)$", re.IGNORECASE)),
    ("EpN title", re.compile(r"^[Ee][Pp](?:isode)?\s*(?P<ep>\d+)[\s._-]*(?P<rest>.+)$")),
    ("EN title", re.compile(r"^[Ee](?P<ep>\d+)[\s._-]+(?P<rest>.+)$")),
    ("N_title", re.compile(r"^(?P<ep>\d+)[_\s]+(?P<rest>.+)$")),
]

# Already has SxxExx — leave alone unless forced
ALREADY_CODED = re.compile(
    r"^[Ss](?P<season>\d{1,2})[Ee](?P<ep>\d{1,3})\b"
)

console = Console()
app = typer.Typer(
    name="MediaRename",
    help="Batch-rename TV media: inject S##E## codes and/or show-title prefixes.",
    add_completion=False,
    no_args_is_help=False,
)


@dataclass
class RenamePlanItem:
    src: str
    dst: str
    season: int
    episode: int
    schema: str
    season_dir: str


@dataclass
class ScanResult:
    root: str
    season_dirs: list[str] = field(default_factory=list)
    schema_counts: dict[str, int] = field(default_factory=dict)
    items: list[RenamePlanItem] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class OperationRecord:
    id: str
    created_at: str
    root: str
    mode: str
    items: list[dict]
    undone: bool = False
    # False while a batch is still running. A manifest left with complete=False
    # means the process died mid-apply - the renames it lists DID happen and are
    # still undoable. Defaults True so manifests written before this field
    # existed still load.
    complete: bool = True


def setup_logging(session_id: str) -> logging.Logger:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    OPS_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOGS_DIR / f"mediarename_{session_id}.log"
    logger = logging.getLogger("mediarename")
    logger.handlers.clear()
    logger.setLevel(logging.DEBUG)
    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    )
    sh = logging.StreamHandler(sys.stderr)
    sh.setLevel(logging.WARNING)
    sh.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    logger.addHandler(fh)
    logger.addHandler(sh)
    logger.debug("Log file: %s", log_path)
    return logger


def resolve_media_path(raw: str) -> Path:
    """Accept local paths, file://, smb://, or percent-encoded URLs."""
    text = raw.strip().strip('"').strip("'")
    if not text:
        raise ValueError("Empty path")

    # file:// URI
    if text.lower().startswith("file://"):
        text = urllib.parse.unquote(text[7:])
        return Path(text).expanduser().resolve()

    # smb://server/share/path → GVFS smb-share mount when available
    if text.lower().startswith("smb://"):
        return _smb_uri_to_path(text)

    # Percent-encoded local-looking path
    if "%" in text and not text.startswith("/"):
        text = urllib.parse.unquote(text)

    path = Path(text).expanduser()
    if path.exists():
        return path.resolve()

    # Retry with unquote
    unquoted = urllib.parse.unquote(text)
    path2 = Path(unquoted).expanduser()
    if path2.exists():
        return path2.resolve()

    raise FileNotFoundError(
        f"Path not found: {raw}\n"
        "Tip: for SMB shares use the GVFS mount path, e.g.\n"
        "  /run/user/<uid>/gvfs/smb-share:server=server,share=share/path\n"
        "or an smb:// URI if the share is already mounted via GVFS."
    )


def _smb_uri_to_path(uri: str) -> Path:
    parsed = urllib.parse.urlparse(uri)
    server = parsed.hostname or ""
    # path like /share/Some%20Folder/Show%20Name
    parts = [urllib.parse.unquote(p) for p in parsed.path.split("/") if p]
    if not server or not parts:
        raise ValueError(f"Invalid smb URI: {uri}")

    share = parts[0]
    rest = Path(*parts[1:]) if len(parts) > 1 else Path()

    # GVFS mounts are a Linux concept and os.getuid() does not exist on Windows.
    # On Windows the equivalent is a UNC path (\\server\share\...), which the OS
    # resolves natively - so point the user at that instead of crashing.
    if not hasattr(os, "getuid"):
        raise FileNotFoundError(
            f"smb:// URIs are resolved via GVFS, which is Linux-only.\n"
            f"  {uri}\n"
            "On Windows, pass the UNC path instead, e.g. "
            r"\\server\share\path"
        )

    uid = os.getuid()
    candidates = [
        Path(f"/run/user/{uid}/gvfs/smb-share:server={server},share={share}") / rest,
        Path(f"/run/user/{uid}/gvfs/smb-share:server={server}.local,share={share}") / rest,
        Path(f"/run/user/{uid}/gvfs/smb-share:server={server},share={share.lower()}") / rest,
    ]
    # Also try without .local suffix variants already covered
    for c in candidates:
        if c.exists():
            return c.resolve()

    # Broader search under gvfs for matching share+rest
    gvfs = Path(f"/run/user/{uid}/gvfs")
    if gvfs.is_dir():
        for mount in gvfs.iterdir():
            name = mount.name
            if "smb-share" not in name:
                continue
            if f"share={share}" not in name and f"share={share.lower()}" not in name:
                continue
            candidate = mount / rest
            if candidate.exists():
                return candidate.resolve()

    tried = "\n  ".join(str(c) for c in candidates)
    raise FileNotFoundError(
        f"Could not resolve SMB URI to a mounted GVFS path:\n  {uri}\n"
        f"Tried:\n  {tried}\n"
        "Mount the share in your file manager first, then retry."
    )


def parse_season_dir(name: str) -> Optional[int]:
    for pat in SEASON_DIR_PATTERNS:
        m = pat.match(name.strip())
        if m:
            return int(m.group(1))
    return None


def parse_episode_prefix(filename: str) -> Optional[tuple[int, str, str]]:
    """
    Return (episode_number, remainder_with_extension_stripped_name, schema_label)
    for the stem, or None if no schema matches / already coded.
    """
    stem = Path(filename).stem
    suffix = Path(filename).suffix

    if ALREADY_CODED.match(stem):
        return None

    for label, pat in EPISODE_PREFIX_PATTERNS:
        m = pat.match(stem)
        if not m:
            continue
        ep = int(m.group("ep"))
        rest = m.group("rest").strip()
        # Avoid treating years like 1999. something at start of weird names —
        # episode numbers above 999 are rejected
        if ep < 1 or ep > 999:
            continue
        # Require non-empty rest
        if not rest:
            continue
        return ep, rest + suffix, label
    return None


def format_new_name(
    season: int,
    episode: int,
    rest_filename: str,
    template: str = "S{season:02d}E{episode:02d} {rest}",
) -> str:
    # rest_filename includes extension
    path = Path(rest_filename)
    rest_stem = path.stem
    # Collapse leftover leading separators/spaces
    rest_stem = re.sub(r"^[\s._\-–—]+", "", rest_stem).strip()
    # Normalize multiple spaces
    rest_stem = re.sub(r"\s{2,}", " ", rest_stem)
    body = template.format(season=season, episode=episode, rest=rest_stem)
    body = re.sub(r"\s{2,}", " ", body).strip()
    return body + path.suffix


def iter_media_files(directory: Path) -> Iterable[Path]:
    for entry in sorted(directory.iterdir(), key=lambda p: p.name.lower()):
        if entry.is_file() and entry.suffix.lower() in MEDIA_EXTENSIONS:
            yield entry


def discover_season_dirs(root: Path) -> list[tuple[Path, int]]:
    season_dirs: list[tuple[Path, int]] = []
    for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir():
            continue
        season_num = parse_season_dir(child.name)
        if season_num is None:
            continue
        season_dirs.append((child, season_num))
    return season_dirs


def normalize_show_prefix(text: str) -> str:
    """Return a display prefix that always ends with a single space (e.g. 'ShowName ')."""
    cleaned = re.sub(r"\s+", " ", text.strip())
    if not cleaned:
        raise ValueError("Show prefix text must not be empty")
    return cleaned + " "


def scan_library(root: Path, recursive_seasons_only: bool = True) -> ScanResult:
    result = ScanResult(root=str(root))
    season_dirs = discover_season_dirs(root)
    result.season_dirs = [p.name for p, _ in season_dirs]

    if not season_dirs:
        # Fallback: treat root itself as a flat season if files look numbered
        # (season unknown → user must supply). For now mark as scan with no seasons.
        return result

    for season_path, season_num in season_dirs:
        for media in iter_media_files(season_path):
            parsed = parse_episode_prefix(media.name)
            if parsed is None:
                if ALREADY_CODED.match(media.stem):
                    result.skipped.append((str(media), "already has SxxExx code"))
                else:
                    result.skipped.append((str(media), "no recognized episode prefix"))
                continue
            ep, rest_name, schema = parsed
            result.schema_counts[schema] = result.schema_counts.get(schema, 0) + 1
            new_name = format_new_name(season_num, ep, rest_name)
            dst = media.with_name(new_name)
            result.items.append(
                RenamePlanItem(
                    src=str(media),
                    dst=str(dst),
                    season=season_num,
                    episode=ep,
                    schema=schema,
                    season_dir=season_path.name,
                )
            )

    # Sort plan by season then episode
    result.items.sort(key=lambda i: (i.season, i.episode, i.src))
    return result


def scan_show_prefix(root: Path, prefix_text: str) -> ScanResult:
    """
    Plan renames that inject a show-title prefix (e.g. 'ShowName ') in front of each
    media filename under Season folders. Skips files that already start with it.
    """
    prefix = normalize_show_prefix(prefix_text)
    result = ScanResult(root=str(root))
    season_dirs = discover_season_dirs(root)
    result.season_dirs = [p.name for p, _ in season_dirs]
    result.schema_counts["show-prefix"] = 0

    if not season_dirs:
        return result

    prefix_re = re.compile(r"^" + re.escape(prefix.rstrip()) + r"(\s+|$)", re.IGNORECASE)

    for season_path, season_num in season_dirs:
        for media in iter_media_files(season_path):
            stem = media.stem
            if prefix_re.match(stem):
                result.skipped.append((str(media), f"already has '{prefix.rstrip()}' prefix"))
                continue

            coded = ALREADY_CODED.match(stem)
            episode = int(coded.group("ep")) if coded else 0
            new_name = prefix + media.name
            dst = media.with_name(new_name)
            result.schema_counts["show-prefix"] += 1
            result.items.append(
                RenamePlanItem(
                    src=str(media),
                    dst=str(dst),
                    season=season_num,
                    episode=episode,
                    schema="show-prefix",
                    season_dir=season_path.name,
                )
            )

    result.items.sort(key=lambda i: (i.season, i.episode, i.src))
    return result


def detect_collisions(items: list[RenamePlanItem]) -> list[str]:
    issues: list[str] = []
    seen_dst: dict[str, str] = {}
    for item in items:
        if item.src == item.dst:
            issues.append(f"No-op (same name): {item.src}")
            continue
        dst_l = item.dst.lower()
        if dst_l in seen_dst:
            issues.append(
                f"Collision: two sources map to same target\n"
                f"  {seen_dst[dst_l]}\n  {item.src}\n  -> {item.dst}"
            )
        else:
            seen_dst[dst_l] = item.src
        dst_path = Path(item.dst)
        if dst_path.exists() and dst_path.resolve() != Path(item.src).resolve():
            issues.append(f"Target already exists: {item.dst}")
    return issues


def render_scan_summary(scan: ScanResult) -> None:
    console.print(
        Panel.fit(
            f"[bold]Root[/bold]: {scan.root}\n"
            f"[bold]Season dirs[/bold]: {len(scan.season_dirs)}\n"
            f"[bold]Planned renames[/bold]: {len(scan.items)}\n"
            f"[bold]Skipped[/bold]: {len(scan.skipped)}",
            title="Scan summary",
            border_style="cyan",
        )
    )
    if scan.schema_counts:
        table = Table(title="Detected episode-number schemas")
        table.add_column("Schema", style="green")
        table.add_column("Count", justify="right")
        for schema, count in sorted(scan.schema_counts.items(), key=lambda x: -x[1]):
            table.add_row(schema, str(count))
        console.print(table)

    if scan.season_dirs:
        console.print(
            "[dim]Seasons:[/dim] "
            + ", ".join(sorted(scan.season_dirs, key=lambda s: parse_season_dir(s) or 0))
        )


def render_plan_preview(items: list[RenamePlanItem], limit: int = 40) -> None:
    table = Table(title=f"Rename preview ({min(limit, len(items))} of {len(items)})")
    table.add_column("Season", justify="right", style="cyan")
    table.add_column("Ep", justify="right", style="cyan")
    table.add_column("From", style="yellow", overflow="fold")
    table.add_column("To", style="green", overflow="fold")
    for item in items[:limit]:
        table.add_row(
            f"{item.season:02d}",
            f"{item.episode:02d}",
            Path(item.src).name,
            Path(item.dst).name,
        )
    console.print(table)
    if len(items) > limit:
        console.print(f"[dim]…and {len(items) - limit} more[/dim]")


def apply_renames(
    items: list[RenamePlanItem],
    logger: logging.Logger,
    root: str,
    mode: str = "rename",
    emit: Optional[Callable[[str], None]] = None,
    progress: Optional[Callable[[int, int], None]] = None,
) -> OperationRecord:
    """Apply a rename plan and journal it.

    `emit` and `progress` let the Tk GUI reuse this exact code path. This is the
    only function in the project that moves user files, so the CLI and the GUI
    MUST share it - a second implementation is how a renamer eats a library.
    When `emit` is None the original Rich console output is used unchanged.
    """
    session_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    applied: list[dict] = []
    errors: list[str] = []

    def say(plain: str, rich: object = None) -> None:
        """Plain text to the GUI, Rich renderable to the terminal."""
        if emit is not None:
            emit(plain)
        else:
            console.print(rich if rich is not None else plain)

    # The undo journal is flushed after EVERY successful rename, not once at the
    # end. If this process dies mid-batch - GUI closed, crash, power loss - the
    # files are already moved, so a journal written only at the end would leave
    # them unrecoverable. Flushing per file costs microseconds and bounds the
    # loss to zero renames.
    OPS_DIR.mkdir(parents=True, exist_ok=True)
    op_path = OPS_DIR / f"op_{session_id}.json"

    def flush_journal(complete: bool) -> "OperationRecord":
        record = OperationRecord(
            id=session_id,
            created_at=datetime.now(timezone.utc).isoformat(),
            root=root,
            mode=mode,
            items=applied,
            undone=False,
            complete=complete,
        )
        tmp = op_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(asdict(record), indent=2), encoding="utf-8")
        tmp.replace(op_path)  # atomic: never leave a half-written manifest
        return record

    total = len(items)
    for index, item in enumerate(items, start=1):
        if progress is not None:
            progress(index, total)
        src = Path(item.src)
        dst = Path(item.dst)
        try:
            if not src.exists():
                errors.append(f"Missing source: {src}")
                logger.error("Missing source: %s", src)
                continue
            if dst.exists() and dst.resolve() != src.resolve():
                errors.append(f"Target exists, skipped: {dst}")
                logger.error("Target exists: %s", dst)
                continue
            src.rename(dst)
            applied.append(
                {
                    "src": str(src),
                    "dst": str(dst),
                    "season": item.season,
                    "episode": item.episode,
                    "schema": item.schema,
                }
            )
            flush_journal(complete=False)  # persist BEFORE reporting success
            logger.info("RENAMED: %s  ->  %s", src, dst)
            say(
                f"OK  {src.name}  ->  {dst.name}",
                f"[green]✓[/green] {src.name}  →  {dst.name}",
            )
        except OSError as exc:
            msg = f"Failed {src} → {dst}: {exc}"
            errors.append(msg)
            logger.exception(msg)

    op = flush_journal(complete=True)
    logger.info("Operation saved: %s (%d files)", op_path, len(applied))

    # Append the run journal. NOT logs/changelog.md - that file is the curated
    # human changelog every app in the suite keeps, and machine dumps do not
    # belong in it.
    changelog = LOGS_DIR / "operations.md"
    with changelog.open("a", encoding="utf-8") as fh:
        fh.write(f"\n## Operation `{session_id}`\n\n")
        fh.write(f"- Root: `{root}`\n")
        fh.write(f"- Mode: `{mode}`\n")
        fh.write(f"- Renamed: **{len(applied)}** file(s)\n")
        fh.write(f"- Errors: **{len(errors)}**\n")
        fh.write(f"- Manifest: `data/operations/op_{session_id}.json`\n")
        fh.write(f"- Log: `logs/mediarename_{session_id}.log`\n\n")
        if applied:
            fh.write("| From | To |\n| --- | --- |\n")
            for row in applied[:50]:
                fh.write(
                    f"| `{Path(row['src']).name}` | `{Path(row['dst']).name}` |\n"
                )
            if len(applied) > 50:
                fh.write(f"| … | ({len(applied) - 50} more in manifest) |\n")
            fh.write("\n")

    if errors:
        if emit is not None:
            for line in errors[:20]:
                emit(f"ERROR  {line}")
        else:
            console.print(Panel("\n".join(errors[:20]), title="Errors", border_style="red"))
    say(
        f"Done: {len(applied)} renamed, {len(errors)} errors. Undo id: {session_id}",
        Panel.fit(
            f"[bold green]Done[/bold green]: {len(applied)} renamed, {len(errors)} errors\n"
            f"Undo with: [cyan]app.sh undo {session_id}[/cyan]  "
            f"([cyan]app.bat undo {session_id}[/cyan] on Windows)",
            border_style="green",
        ),
    )
    return op


def load_operation(op_id: str) -> OperationRecord:
    path = OPS_DIR / f"op_{op_id}.json"
    if not path.exists():
        # allow partial id match (latest prefix)
        matches = sorted(OPS_DIR.glob(f"op_{op_id}*.json"))
        if not matches:
            raise FileNotFoundError(f"No operation found for id: {op_id}")
        path = matches[-1]
    data = json.loads(path.read_text(encoding="utf-8"))
    return OperationRecord(**data)


def list_operations() -> list[OperationRecord]:
    ops: list[OperationRecord] = []
    if not OPS_DIR.exists():
        return ops
    for path in sorted(OPS_DIR.glob("op_*.json"), reverse=True):
        try:
            ops.append(OperationRecord(**json.loads(path.read_text(encoding="utf-8"))))
        except (json.JSONDecodeError, TypeError) as exc:
            console.print(f"[yellow]Skipping corrupt op file {path.name}: {exc}[/yellow]")
    return ops


def undo_operation(
    op_id: str,
    logger: logging.Logger,
    yes: bool = False,
    emit: Optional[Callable[[str], None]] = None,
    progress: Optional[Callable[[int, int], None]] = None,
) -> None:
    """Reverse a recorded operation.

    `emit`/`progress` let the GUI reuse this path. The GUI always passes
    yes=True because it runs its own confirmation dialog on the main thread -
    a Rich prompt inside a worker thread would deadlock.
    """

    def say(plain: str, rich: object = None) -> None:
        if emit is not None:
            emit(plain)
        else:
            console.print(rich if rich is not None else plain)

    op = load_operation(op_id)
    if op.undone:
        say(f"Operation {op.id} was already marked undone.",
            f"[yellow]Operation {op.id} was already marked undone.[/yellow]")
        if not yes and not Confirm.ask("Attempt reverse rename anyway?", default=False):
            raise typer.Abort()

    # Reverse: dst → src
    pairs = list(reversed(op.items))
    if emit is None:
        table = Table(title=f"Undo preview for {op.id}")
        table.add_column("Current (revert from)", style="yellow")
        table.add_column("Restore to", style="green")
        for row in pairs[:30]:
            table.add_row(Path(row["dst"]).name, Path(row["src"]).name)
        console.print(table)
        if len(pairs) > 30:
            console.print(f"[dim]…and {len(pairs) - 30} more[/dim]")

    if not yes and not Confirm.ask(
        f"Revert {len(pairs)} rename(s) from operation {op.id}?", default=True
    ):
        console.print("[yellow]Cancelled.[/yellow]")
        raise typer.Abort()

    restored = 0
    errors: list[str] = []
    total = len(pairs)
    for index, row in enumerate(pairs, start=1):
        if progress is not None:
            progress(index, total)
        cur = Path(row["dst"])
        old = Path(row["src"])
        try:
            if not cur.exists():
                errors.append(f"Missing current file: {cur}")
                logger.error("Undo missing: %s", cur)
                continue
            if old.exists() and old.resolve() != cur.resolve():
                errors.append(f"Original path occupied: {old}")
                logger.error("Undo target occupied: %s", old)
                continue
            cur.rename(old)
            restored += 1
            logger.info("UNDO: %s  ->  %s", cur, old)
            say(
                f"OK  {cur.name}  ->  {old.name}",
                f"[green]✓[/green] {cur.name}  →  {old.name}",
            )
        except OSError as exc:
            errors.append(f"{cur} → {old}: {exc}")
            logger.exception("Undo failed")

    op.undone = True
    op_path = OPS_DIR / f"op_{op.id}.json"
    op_path.write_text(json.dumps(asdict(op), indent=2), encoding="utf-8")

    with (LOGS_DIR / "operations.md").open("a", encoding="utf-8") as fh:
        fh.write(f"\n### Undo of `{op.id}`\n\n")
        fh.write(f"- Restored: **{restored}**\n")
        fh.write(f"- Errors: **{len(errors)}**\n")
        fh.write(f"- At: {datetime.now(timezone.utc).isoformat()}\n\n")

    say(
        f"Undo complete: {restored} restored, {len(errors)} errors",
        Panel.fit(
            f"Undo complete: {restored} restored, {len(errors)} errors",
            border_style="green" if not errors else "yellow",
        ),
    )
    if errors:
        if emit is not None:
            for line in errors[:20]:
                emit(f"ERROR  {line}")
        else:
            console.print(Panel("\n".join(errors[:20]), title="Undo errors", border_style="red"))


def interactive_menu() -> None:
    console.print(
        Panel.fit(
            "[bold]MediaRename[/bold]\n"
            "Season-folder aware S##E## / show-title batch renamer\n\n"
            "[cyan]1[/cyan] Rename (scan + confirm)\n"
            "[cyan]2[/cyan] Inject show-title prefix\n"
            "[cyan]3[/cyan] Undo last / choose operation\n"
            "[cyan]4[/cyan] Show operation history\n"
            "[cyan]5[/cyan] Scan only\n"
            "[cyan]q[/cyan] Quit",
            border_style="magenta",
        )
    )
    choice = Prompt.ask("Select", choices=["1", "2", "3", "4", "5", "q"], default="1")
    if choice == "q":
        raise typer.Exit()
    if choice == "1":
        path = Prompt.ask("Media library path (local or smb://)")
        rename_cmd(path=path, yes=False, dry_run=False, preview_limit=40)
    elif choice == "2":
        path = Prompt.ask("Media library path (local or smb://)")
        text = Prompt.ask("Show title to inject", default="ShowName")
        prefix_cmd(path=path, text=text, yes=False, dry_run=False, preview_limit=40)
    elif choice == "3":
        ops = list_operations()
        if not ops:
            console.print("[yellow]No operations recorded yet.[/yellow]")
            return
        latest = next((o for o in ops if not o.undone), ops[0])
        op_id = Prompt.ask("Operation id to undo", default=latest.id)
        undo_cmd(operation_id=op_id, yes=False)
    elif choice == "4":
        history_cmd()
    elif choice == "5":
        path = Prompt.ask("Media library path (local or smb://)")
        scan_cmd(path=path, preview_limit=40)


@app.callback(invoke_without_command=True)
def main(ctx: typer.Context) -> None:
    """MediaRename — interactive menu when no subcommand is given."""
    if ctx.invoked_subcommand is None:
        interactive_menu()


@app.command("scan")
def scan_cmd(
    path: str = typer.Argument(..., help="Library root (local path or smb:// URI)"),
    preview_limit: int = typer.Option(40, "--preview-limit", help="Rows to show"),
) -> None:
    """Scan a library and show the proposed S##E## rename plan (no changes)."""
    session_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    logger = setup_logging(session_id)
    root = resolve_media_path(path)
    logger.info("Scanning %s", root)
    scan = scan_library(root)
    render_scan_summary(scan)
    if not scan.items:
        console.print("[yellow]No renames proposed. Check season folders and filename schemas.[/yellow]")
        for src, reason in scan.skipped[:15]:
            console.print(f"  [dim]skip[/dim] {Path(src).name}: {reason}")
        raise typer.Exit(code=1)
    render_plan_preview(scan.items, limit=preview_limit)
    collisions = detect_collisions(scan.items)
    if collisions:
        console.print(Panel("\n".join(collisions[:20]), title="Collisions", border_style="red"))


@app.command("rename")
def rename_cmd(
    path: str = typer.Argument(..., help="Library root (local path or smb:// URI)"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Apply without interactive confirm"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Show plan only; do not rename"),
    preview_limit: int = typer.Option(40, "--preview-limit", help="Preview rows"),
) -> None:
    """Detect Season folders + episode prefixes and batch-inject S##E## codes."""
    session_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    logger = setup_logging(session_id)
    root = resolve_media_path(path)
    console.print(f"[bold]Resolved path:[/bold] {root}")
    logger.info("Rename scan root=%s", root)

    scan = scan_library(root)
    render_scan_summary(scan)

    if not scan.season_dirs:
        console.print(
            "[red]No Season/Series subdirectories detected under this path.[/red]\n"
            "Expected folders like [cyan]Season 1[/cyan], [cyan]Season 02[/cyan], etc."
        )
        raise typer.Exit(code=1)

    if not scan.items:
        console.print("[yellow]Nothing to rename (no matching number schemas).[/yellow]")
        for src, reason in scan.skipped[:20]:
            console.print(f"  [dim]skip[/dim] {Path(src).name}: {reason}")
        raise typer.Exit(code=1)

    render_plan_preview(scan.items, limit=preview_limit)
    collisions = detect_collisions(scan.items)
    if collisions:
        console.print(Panel("\n".join(collisions[:30]), title="Collisions / blockers", border_style="red"))
        console.print("[red]Resolve collisions before applying.[/red]")
        raise typer.Exit(code=2)

    # Dominant schema hint
    if scan.schema_counts:
        dominant = max(scan.schema_counts.items(), key=lambda x: x[1])[0]
        console.print(
            f"Detected dominant schema [bold green]{dominant}[/bold green] "
            f"→ will become [bold]S##E## <title>[/bold]"
        )
        console.print(
            "Example: [yellow]1. ShowName - Episode Title.mp4[/yellow] in "
            "[cyan]Season 1[/cyan] → [green]S01E01 ShowName - Episode Title.mp4[/green]"
        )

    if dry_run:
        console.print("[cyan]Dry-run only — no files changed.[/cyan]")
        return

    if not yes:
        if not Confirm.ask(
            f"Apply {len(scan.items)} rename(s)?",
            default=True,
        ):
            console.print("[yellow]Cancelled — no changes made.[/yellow]")
            raise typer.Abort()

    apply_renames(scan.items, logger=logger, root=str(root), mode="rename")


@app.command("prefix")
def prefix_cmd(
    path: str = typer.Argument(..., help="Library root (local path or smb:// URI)"),
    text: str = typer.Option(
        ...,
        "--text",
        "-t",
        help="Show title to inject (a trailing space is added automatically, e.g. ShowName → 'ShowName ')",
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Apply without interactive confirm"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Show plan only; do not rename"),
    preview_limit: int = typer.Option(40, "--preview-limit", help="Preview rows"),
) -> None:
    """Inject a show-title prefix (e.g. 'ShowName ') onto media under Season folders."""
    session_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    logger = setup_logging(session_id)
    root = resolve_media_path(path)
    prefix = normalize_show_prefix(text)
    console.print(f"[bold]Resolved path:[/bold] {root}")
    console.print(f"[bold]Prefix:[/bold] [green]{prefix!r}[/green]")
    logger.info("Prefix scan root=%s prefix=%r", root, prefix)

    scan = scan_show_prefix(root, text)
    render_scan_summary(scan)

    if not scan.season_dirs:
        console.print(
            "[red]No Season/Series subdirectories detected under this path.[/red]\n"
            "Expected folders like [cyan]Season 1[/cyan], [cyan]Season 02[/cyan], etc."
        )
        raise typer.Exit(code=1)

    if not scan.items:
        console.print(
            f"[yellow]Nothing to rename — all media already start with {prefix!r} "
            "or no media was found.[/yellow]"
        )
        for src, reason in scan.skipped[:20]:
            console.print(f"  [dim]skip[/dim] {Path(src).name}: {reason}")
        raise typer.Exit(code=1)

    render_plan_preview(scan.items, limit=preview_limit)
    collisions = detect_collisions(scan.items)
    if collisions:
        console.print(Panel("\n".join(collisions[:30]), title="Collisions / blockers", border_style="red"))
        console.print("[red]Resolve collisions before applying.[/red]")
        raise typer.Exit(code=2)

    console.print(
        f"Will inject [bold green]{prefix!r}[/bold green] in front of each filename.\n"
        f"Example: [yellow]S01E13.mp4[/yellow] → [green]{prefix}S01E13.mp4[/green]"
    )

    if dry_run:
        console.print("[cyan]Dry-run only — no files changed.[/cyan]")
        return

    if not yes:
        if not Confirm.ask(
            f"Apply {len(scan.items)} prefix rename(s)?",
            default=True,
        ):
            console.print("[yellow]Cancelled — no changes made.[/yellow]")
            raise typer.Abort()

    apply_renames(scan.items, logger=logger, root=str(root), mode="prefix")


@app.command("undo")
def undo_cmd(
    operation_id: Optional[str] = typer.Argument(
        None, help="Operation id (from history). Defaults to latest not-yet-undone."
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Undo without confirm"),
) -> None:
    """Revert a previous rename operation using its saved manifest."""
    session_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    logger = setup_logging(f"undo_{session_id}")
    if not operation_id:
        ops = [o for o in list_operations() if not o.undone]
        if not ops:
            ops = list_operations()
        if not ops:
            console.print("[yellow]No operations to undo.[/yellow]")
            raise typer.Exit(code=1)
        operation_id = ops[0].id
        console.print(f"Using latest operation: [cyan]{operation_id}[/cyan]")
    undo_operation(operation_id, logger=logger, yes=yes)


@app.command("history")
def history_cmd() -> None:
    """List recorded rename operations (for undo)."""
    ops = list_operations()
    if not ops:
        console.print("[yellow]No operations recorded yet.[/yellow]")
        return
    table = Table(title="Rename operations")
    table.add_column("ID", style="cyan")
    table.add_column("When (UTC)")
    table.add_column("Files", justify="right")
    table.add_column("Undone")
    table.add_column("Root", overflow="fold")
    for op in ops:
        table.add_row(
            op.id,
            op.created_at,
            str(len(op.items)),
            "yes" if op.undone else "no",
            op.root,
        )
    console.print(table)
    console.print(
        "Undo: [cyan]./app.sh undo <ID>[/cyan]  "
        "([cyan]app.bat undo <ID>[/cyan] on Windows)"
    )


if __name__ == "__main__":
    app()
