"""MediaRemux engine - versatile LOSSLESS container conversion.

Design principle: a remux is a **container change with `-c copy`**. No decode, no
re-encode, bit-identical elementary streams, and it runs at I/O speed. The moment
we would have to re-encode, quality is no longer lossless - so that never happens
silently. It requires an explicit opt-in and is always reported.

Container selection (`--to auto`, the default):

  1. **MP4** if every stream can be copied into MP4. Best compatibility with
     players, browsers, and TVs. Gets `+faststart` for progressive playback.
  2. **MKV** otherwise. Matroska accepts essentially every codec, so this is the
     universal lossless fallback - VP9/Opus/Vorbis/PCM/subtitle formats that MP4
     rejects all copy in cleanly.
  3. **AVI** only on explicit request. AVI is a 1992 container with no B-frame
     timestamp model, no modern codec support, and no subtitle support. Copying
     H.264/H.265 into it produces broken or unplayable output. We refuse to claim
     that is lossless, and warn every time.

Everything is project-local: ffmpeg/ffprobe come from ./node_modules via the
ffmpeg-static / ffprobe-static npm packages, never from PATH.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

LogFn = Callable[[str], None]
ProgressFn = Callable[[int, int, str], None]

APP_NAME = "MediaRemux"
VERSION = "1.0"

# ---------------------------------------------------------------------------
# Container capability matrices
# ---------------------------------------------------------------------------
# Codecs each container can hold via a straight stream copy. Conservative on
# purpose: if a codec is not listed we fall back to MKV rather than emit a file
# that some players silently refuse.

MP4_VIDEO = {
    "h264", "hevc", "h265", "mpeg4", "mpeg2video", "mpeg1video",
    "mjpeg", "av1", "vp9", "h263",
}
MP4_AUDIO = {
    "aac", "mp3", "mp2", "ac3", "eac3", "alac", "flac", "opus", "dts",
}
MP4_SUBTITLE = {"mov_text"}

# Matroska is effectively universal for copy. Listed explicitly so the rule is
# auditable rather than "assume yes".
MKV_EXCLUDED: set[str] = set()

AVI_VIDEO = {"mpeg4", "mjpeg", "msmpeg4v3", "mpeg1video", "mpeg2video", "rawvideo"}
AVI_AUDIO = {"mp3", "mp2", "pcm_s16le", "ac3"}

VIDEO_EXTENSIONS = {
    ".flv", ".mp4", ".m4v", ".mkv", ".mov", ".avi", ".wmv", ".webm", ".ts",
    ".m2ts", ".mts", ".mpg", ".mpeg", ".3gp", ".ogv", ".asf", ".rm", ".rmvb",
    ".divx", ".vob", ".f4v", ".m2v",
}

CONTAINER_EXT = {"mp4": ".mp4", "mkv": ".mkv", "avi": ".avi"}
CONTAINERS = ("auto", "mp4", "mkv", "avi")


@dataclass
class StreamInfo:
    index: int
    kind: str          # video | audio | subtitle | data | attachment
    codec: str
    language: Optional[str] = None
    title: Optional[str] = None

    def describe(self) -> str:
        bits = f"#{self.index} {self.kind}:{self.codec}"
        if self.language:
            bits += f" [{self.language}]"
        return bits


@dataclass
class MediaInfo:
    path: Path
    container: str
    duration_sec: float
    size_bytes: int
    streams: list[StreamInfo] = field(default_factory=list)

    def of_kind(self, kind: str) -> list[StreamInfo]:
        return [s for s in self.streams if s.kind == kind]


@dataclass
class RemuxPlan:
    source: Path
    target_container: str        # mp4 | mkv | avi
    lossless: bool               # True => pure -c copy
    reasons: list[str] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def mode(self) -> str:
        return "copy" if self.lossless else "reencode"


@dataclass
class RemuxSummary:
    total: int = 0
    ok: int = 0
    skip: int = 0
    fail: int = 0
    log_file: Optional[Path] = None
    summary_file: Optional[Path] = None
    results: list[dict] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Paths and tool resolution
# ---------------------------------------------------------------------------

def app_dir() -> Path:
    return Path(__file__).resolve().parent.parent


def library_root(app: Optional[Path] = None) -> Path:
    """Default scan root - the directory the app folder sits in.

    Kept so the historical 'library beside the app' layout still works, but every
    entry point now lets the caller override it.
    """
    return (app or app_dir()).parent


def node_modules_dir(app: Optional[Path] = None) -> Path:
    return (app or app_dir()) / "node_modules"


def logs_dir(app: Optional[Path] = None) -> Path:
    return (app or app_dir()) / "logs"


def images_dir(app: Optional[Path] = None) -> Path:
    return (app or app_dir()) / "images"


def output_dir(app: Optional[Path] = None) -> Path:
    return (app or app_dir()) / "output"


def icon_path(app: Optional[Path] = None) -> Path:
    base = images_dir(app)
    ico = base / "icon.ico"
    png = base / "icon.png"
    if sys.platform.startswith("win") and ico.is_file():
        return ico
    if png.is_file():
        return png
    return ico if ico.is_file() else png


def cache_dir() -> Path:
    if sys.platform.startswith("win"):
        root = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".cache")
        return Path(root) / "mediaremux"
    xdg = os.environ.get("XDG_CACHE_HOME")
    return Path(xdg) / "mediaremux" if xdg else Path.home() / ".cache" / "mediaremux"


def ffmpeg_names() -> tuple[str, str]:
    if sys.platform.startswith("win"):
        return "ffmpeg.exe", "ffprobe.exe"
    return "ffmpeg", "ffprobe"


def _no_window_flags() -> int:
    if os.name == "nt":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return 0


def ensure_tcl_env() -> None:
    """Repair Tcl/Tk discovery for venvs that do not inherit it.

    Python 3.13 venvs on Windows do not propagate TCL_LIBRARY / TK_LIBRARY, so
    `import tkinter` succeeds but constructing `Tk()` dies with
    "Can't find a usable init.tcl" - Tcl falls back to a Unix-style search
    (<base>/lib/tcl8.6) instead of the Windows layout (<base>/tcl/tcl8.6).

    Point the variables at the BASE interpreter's tcl tree. No-op when they are
    already set, or when the tree is not where we expect (e.g. Linux, where the
    distro packages handle this).
    """
    base = Path(getattr(sys, "base_prefix", sys.prefix))
    tcl_root = base / "tcl"
    if not tcl_root.is_dir():
        return
    for var, stem in (("TCL_LIBRARY", "tcl"), ("TK_LIBRARY", "tk")):
        if os.environ.get(var):
            continue
        matches = sorted(d for d in tcl_root.glob(f"{stem}8.*") if d.is_dir())
        if matches:
            os.environ[var] = str(matches[-1])


def _resolve_from_npm(app: Path) -> tuple[Path, Path]:
    """Ask the Node helper where npm put ffmpeg/ffprobe.

    The binaries come from the ffmpeg-static / ffprobe-static packages in
    ./node_modules, and a tiny Node script prints their absolute paths.
    """
    script = app / "scripts" / "resolve_bins.js"
    if not script.is_file():
        raise FileNotFoundError(f"Missing helper: {script}")

    proc = subprocess.run(
        ["node", str(script)],
        cwd=str(app), capture_output=True, text=True, timeout=60,
        creationflags=_no_window_flags(),
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(
            detail or "Failed to resolve FFmpeg binaries via scripts/resolve_bins.js"
        )

    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if len(lines) < 2:
        raise RuntimeError("resolve_bins.js did not return ffmpeg/ffprobe paths")

    ffmpeg, ffprobe = Path(lines[0]), Path(lines[1])
    if not ffmpeg.is_file() or not ffprobe.is_file():
        raise FileNotFoundError(
            "npm reported FFmpeg paths that are not on disk - run deploy for this OS."
        )
    return ffmpeg, ffprobe


def resolve_tools(app: Optional[Path] = None) -> tuple[Path, Path]:
    """Return runnable ffmpeg/ffprobe paths (cache-mirrored when needed).

    Binaries come from ./node_modules via the Node resolver. Some volumes (NAS
    mounts, noexec partitions) refuse to execute binaries in place, so we still
    mirror into a per-user cache and run from there when needed.
    """
    app = app or app_dir()
    src_ff, src_fp = _resolve_from_npm(app)
    ff_name, fp_name = ffmpeg_names()

    cdir = cache_dir()
    cdir.mkdir(parents=True, exist_ok=True)

    def ensure(src: Path, dst: Path) -> Path:
        if not dst.is_file() or dst.stat().st_size != src.stat().st_size:
            shutil.copy2(src, dst)
            if not sys.platform.startswith("win"):
                dst.chmod(dst.stat().st_mode | 0o111)
        for candidate in (src, dst):
            try:
                r = subprocess.run(
                    [str(candidate), "-version"],
                    capture_output=True, text=True, timeout=30,
                    creationflags=_no_window_flags(),
                )
                if r.returncode == 0:
                    return candidate
            except OSError:
                continue
        return dst

    return ensure(src_ff, cdir / ff_name), ensure(src_fp, cdir / fp_name)


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------

def find_media_files(
    root: Path,
    *,
    recursive: bool = True,
    extensions: Optional[set[str]] = None,
) -> list[Path]:
    """Find convertible media under `root`.

    Replaces the old hardcoded `Season */*.flv` walk: any supported container,
    any directory layout, file or directory.
    """
    exts = {e.lower() for e in (extensions or VIDEO_EXTENSIONS)}
    root = Path(root)
    if root.is_file():
        return [root.resolve()] if root.suffix.lower() in exts else []
    if not root.is_dir():
        return []
    it = root.rglob("*") if recursive else root.glob("*")
    return sorted(
        (p.resolve() for p in it if p.is_file() and p.suffix.lower() in exts),
        key=lambda p: str(p).lower(),
    )


def find_flv_files(root: Path) -> list[Path]:
    """Backwards-compatible alias for the pre-1.0 FLV-only helper."""
    return find_media_files(root, recursive=True, extensions={".flv"})


# ---------------------------------------------------------------------------
# Probing
# ---------------------------------------------------------------------------

def probe_media(ffprobe: Path, src: Path) -> MediaInfo:
    r = subprocess.run(
        [
            str(ffprobe), "-v", "error",
            "-print_format", "json",
            "-show_format", "-show_streams",
            str(src),
        ],
        capture_output=True, text=True, timeout=180,
        creationflags=_no_window_flags(),
    )
    if r.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {src.name}: {(r.stderr or '').strip()}")

    data = json.loads(r.stdout or "{}")
    fmt = data.get("format") or {}
    streams: list[StreamInfo] = []
    for s in data.get("streams") or []:
        tags = s.get("tags") or {}
        streams.append(
            StreamInfo(
                index=int(s.get("index", 0)),
                kind=str(s.get("codec_type") or "data"),
                codec=str(s.get("codec_name") or "unknown"),
                language=tags.get("language"),
                title=tags.get("title"),
            )
        )

    try:
        duration = float(fmt.get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
    try:
        size = int(fmt.get("size") or src.stat().st_size)
    except (TypeError, ValueError, OSError):
        size = 0

    return MediaInfo(
        path=src,
        container=str(fmt.get("format_name") or "unknown"),
        duration_sec=duration,
        size_bytes=size,
        streams=streams,
    )


# ---------------------------------------------------------------------------
# Planning - the heart of "versatile but still lossless"
# ---------------------------------------------------------------------------

def _mp4_can_copy(s: StreamInfo) -> bool:
    if s.kind == "video":
        return s.codec in MP4_VIDEO
    if s.kind == "audio":
        return s.codec in MP4_AUDIO
    if s.kind == "subtitle":
        return s.codec in MP4_SUBTITLE
    return False  # data/attachment: not copyable into mp4


def _mkv_can_copy(s: StreamInfo) -> bool:
    if s.kind in ("video", "audio", "subtitle"):
        return s.codec not in MKV_EXCLUDED and s.codec != "unknown"
    return False


def _avi_can_copy(s: StreamInfo) -> bool:
    if s.kind == "video":
        return s.codec in AVI_VIDEO
    if s.kind == "audio":
        return s.codec in AVI_AUDIO
    return False


_CHECKERS = {"mp4": _mp4_can_copy, "mkv": _mkv_can_copy, "avi": _avi_can_copy}


def plan_remux(info: MediaInfo, *, prefer: str = "auto") -> RemuxPlan:
    """Choose the best container that keeps every essential stream losslessly.

    `prefer` is `auto` (mp4 then mkv), or a forced `mp4` / `mkv` / `avi`.
    """
    video = info.of_kind("video")
    audio = info.of_kind("audio")
    subs = info.of_kind("subtitle")
    essential = video + audio

    if not essential:
        return RemuxPlan(
            source=info.path, target_container="mkv", lossless=False,
            reasons=["No video or audio stream found - nothing to remux"],
            warnings=["Input may be corrupt or not a media file"],
        )

    def evaluate(container: str) -> tuple[bool, list[str], list[str]]:
        checker = _CHECKERS[container]
        bad = [s.describe() for s in essential if not checker(s)]
        dropped = [s.describe() for s in subs if not checker(s)]
        return (not bad), bad, dropped

    order = ["mp4", "mkv"] if prefer == "auto" else [prefer]

    for container in order:
        ok, _bad, dropped = evaluate(container)
        if ok:
            plan = RemuxPlan(source=info.path, target_container=container, lossless=True)
            plan.reasons.append(
                f"All {len(essential)} essential stream(s) copy cleanly into {container.upper()}"
            )
            if dropped:
                plan.dropped = dropped
                plan.warnings.append(
                    f"{len(dropped)} subtitle stream(s) cannot live in {container.upper()} "
                    f"and will be dropped - use --to mkv to keep them"
                )
            if container == "avi":
                plan.warnings.append(
                    "AVI has no B-frame timestamp model and no subtitle support; "
                    "playback may stutter even though the copy itself is lossless"
                )
            return plan

    if prefer == "auto":
        # Effectively unreachable - MKV takes everything ffprobe can name - but
        # stay honest rather than emit a false "lossless".
        _ok, bad, _dropped = evaluate("mkv")
        return RemuxPlan(
            source=info.path, target_container="mkv", lossless=False,
            reasons=[f"No container can copy: {', '.join(bad)}"],
            warnings=["Re-encoding required - output will NOT be lossless"],
        )

    _ok, bad, dropped = evaluate(prefer)
    plan = RemuxPlan(
        source=info.path, target_container=prefer, lossless=False,
        reasons=[f"{prefer.upper()} cannot copy: {', '.join(bad)}"],
        dropped=dropped,
    )
    plan.warnings.append(
        f"Forcing {prefer.upper()} requires a re-encode - output will NOT be lossless. "
        f"Use --to auto (or --to mkv) to stay lossless."
    )
    return plan


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def build_ffmpeg_args(plan: RemuxPlan, dest: Path) -> list[str]:
    args = ["-hide_banner", "-loglevel", "error", "-stats", "-y", "-i", str(plan.source)]

    if plan.lossless:
        # Map every stream the container accepts, then copy bit-for-bit.
        args += ["-map", "0:v?", "-map", "0:a?"]
        if plan.target_container == "mkv" or not plan.dropped:
            args += ["-map", "0:s?"]
        args += ["-c", "copy"]
        if plan.target_container == "mp4":
            args += ["-movflags", "+faststart"]
    else:
        args += ["-map", "0:v:0", "-map", "0:a:0?"]
        args += [
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
        ]
        if plan.target_container == "mp4":
            args += ["-movflags", "+faststart"]

    args.append(str(dest))
    return args


def _run_ffmpeg(
    ffmpeg: Path,
    args: list[str],
    log_file: Optional[Path],
    cancel_event: Optional[threading.Event] = None,
) -> bool:
    """Run ffmpeg, terminating it promptly if `cancel_event` is set.

    Uses Popen + a poll loop rather than subprocess.run so that closing the GUI
    mid-encode actually kills the child instead of orphaning it - a long remux
    would otherwise keep running after the window is gone.
    """
    sink = None
    try:
        if log_file is not None:
            sink = log_file.open("a", encoding="utf-8", errors="replace")
            stdout, stderr = sink, subprocess.STDOUT
        else:
            stdout, stderr = subprocess.DEVNULL, subprocess.DEVNULL

        try:
            proc = subprocess.Popen(
                [str(ffmpeg), *args], stdout=stdout, stderr=stderr,
                creationflags=_no_window_flags(),
            )
        except OSError as e:
            if sink:
                sink.write(f"ffmpeg OSError: {e}\n")
            return False

        while True:
            try:
                return proc.wait(timeout=0.25) == 0
            except subprocess.TimeoutExpired:
                if cancel_event is not None and cancel_event.is_set():
                    try:
                        proc.terminate()
                        proc.wait(timeout=5)
                    except (OSError, subprocess.TimeoutExpired):
                        try:
                            proc.kill()
                        except OSError:
                            pass
                    return False
    finally:
        if sink:
            sink.close()


def destination_for(plan: RemuxPlan, out_dir: Optional[Path]) -> Path:
    """Where the finished file lands.

    `out_dir=None` writes beside the source (the historical in-place behavior).
    """
    ext = CONTAINER_EXT[plan.target_container]
    if out_dir is None:
        return plan.source.with_suffix(ext)
    out_dir.mkdir(parents=True, exist_ok=True)
    candidate = out_dir / f"{plan.source.stem}{ext}"
    if not candidate.exists():
        return candidate
    i = 2
    while True:
        alt = out_dir / f"{plan.source.stem}.{i}{ext}"
        if not alt.exists():
            return alt
        i += 1


def remux_one(
    ffmpeg: Path,
    ffprobe: Path,
    src: Path,
    *,
    staging_dir: Path,
    out_dir: Optional[Path] = None,
    prefer: str = "auto",
    allow_reencode: bool = False,
    overwrite: bool = False,
    log_fn: Optional[LogFn] = None,
    log_file: Optional[Path] = None,
    cancel_event: Optional[threading.Event] = None,
) -> dict:
    """Remux one file. Returns a result dict for the caller/CLI to report."""
    log_fn = log_fn or (lambda m: None)

    info = probe_media(ffprobe, src)
    plan = plan_remux(info, prefer=prefer)
    dest = destination_for(plan, out_dir)

    result = {
        "source": str(src),
        "target": str(dest),
        "container": plan.target_container,
        "mode": plan.mode,
        "lossless": plan.lossless,
        "warnings": list(plan.warnings),
        "dropped": list(plan.dropped),
    }

    if dest.exists() and dest.samefile(src):
        log_fn(f"SKIP (already {plan.target_container}): {src}")
        result["status"] = "skip"
        return result

    if dest.exists() and not overwrite:
        log_fn(f"SKIP (exists): {dest}")
        result["status"] = "skip"
        return result

    if not plan.lossless and not allow_reencode:
        msg = "; ".join(plan.reasons + plan.warnings)
        log_fn(f"REFUSED (would not be lossless): {src} -- {msg}")
        result["status"] = "refused"
        result["error"] = msg
        return result

    for w in plan.warnings:
        log_fn(f"WARN: {w}")

    staging = staging_dir / f"{src.stem}{CONTAINER_EXT[plan.target_container]}"
    if staging.exists():
        staging.unlink()

    log_fn(f"{plan.mode.upper()} -> {plan.target_container}: {src}")
    ok = _run_ffmpeg(ffmpeg, build_ffmpeg_args(plan, staging), log_file, cancel_event)

    if cancel_event is not None and cancel_event.is_set():
        if staging.exists():
            staging.unlink()
        log_fn(f"CANCELLED: {src}")
        result["status"] = "cancelled"
        result["error"] = "Cancelled by user"
        return result

    if not ok or not staging.is_file() or staging.stat().st_size == 0:
        log_fn(f"FAIL: {src}")
        if staging.exists():
            staging.unlink()
        result["status"] = "fail"
        result["error"] = "ffmpeg returned a non-zero exit code (see log)"
        return result

    partial = Path(str(dest) + ".partial")
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(staging, partial)
        partial.replace(dest)
    except OSError as e:
        log_fn(f"FAIL move-to-dest: {src} ({e})")
        if partial.exists():
            partial.unlink()
        result["status"] = "fail"
        result["error"] = str(e)
        return result
    finally:
        if staging.exists():
            staging.unlink()

    result["status"] = "ok"
    result["bytes"] = dest.stat().st_size
    log_fn(f"OK ({plan.mode} -> {plan.target_container}): {dest}")
    return result


def run_batch(
    *,
    app: Optional[Path] = None,
    sources: Optional[list[Path]] = None,
    scan_root: Optional[Path] = None,
    recursive: bool = True,
    out_dir: Optional[Path] = None,
    prefer: str = "auto",
    allow_reencode: bool = False,
    overwrite: bool = False,
    cancel_event: Optional[threading.Event] = None,
    log_fn: Optional[LogFn] = None,
    progress_fn: Optional[ProgressFn] = None,
) -> RemuxSummary:
    app_path = app or app_dir()
    log_fn = log_fn or (lambda m: None)
    progress_fn = progress_fn or (lambda i, t, n: None)
    cancel_event = cancel_event or threading.Event()

    summary = RemuxSummary()
    logs = logs_dir(app_path)
    logs.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = logs / f"remux_{ts}.log"
    summary_file = logs / f"summary_{ts}.txt"
    summary.log_file = log_file
    summary.summary_file = summary_file

    def emit(msg: str) -> None:
        line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
        with log_file.open("a", encoding="utf-8", errors="replace") as lf:
            lf.write(line + "\n")
        log_fn(line)

    ffmpeg, ffprobe = resolve_tools(app_path)

    if sources is None:
        root = scan_root or library_root(app_path)
        emit(f"Scan root: {root}")
        files = find_media_files(root, recursive=recursive)
    else:
        files = list(sources)

    summary.total = len(files)
    emit(f"{APP_NAME} {VERSION} | target: {prefer} | files: {summary.total}")

    staging = Path(tempfile.mkdtemp(prefix="mediaremux-"))
    emit(f"Staging: {staging}")

    try:
        for i, src in enumerate(files, start=1):
            if cancel_event.is_set():
                emit("Cancelled by user")
                break
            label = f"{src.parent.name} / {src.name}"
            emit(f"=== [{i}/{summary.total}] {label} ===")
            progress_fn(i, summary.total, label)
            try:
                res = remux_one(
                    ffmpeg, ffprobe, src,
                    staging_dir=staging, out_dir=out_dir, prefer=prefer,
                    allow_reencode=allow_reencode, overwrite=overwrite,
                    log_fn=emit, log_file=log_file, cancel_event=cancel_event,
                )
            except Exception as e:  # noqa: BLE001 - one bad file must not kill the batch
                emit(f"FAIL probe/plan: {src} ({e})")
                res = {"source": str(src), "status": "fail", "error": str(e)}
            summary.results.append(res)
            status = res.get("status")
            if status == "ok":
                summary.ok += 1
            elif status == "skip":
                summary.skip += 1
            elif status == "cancelled":
                emit("Cancelled by user")
                break
            else:
                summary.fail += 1
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    lines = [
        f"{APP_NAME} {VERSION} remux summary",
        f"Finished: {datetime.now()}",
        f"Total: {summary.total}",
        f"Succeeded: {summary.ok}",
        f"Skipped: {summary.skip}",
        f"Failed/refused: {summary.fail}",
        f"Log: {log_file}",
    ]
    text = "\n".join(lines) + "\n"
    summary_file.write_text(text, encoding="utf-8")
    with log_file.open("a", encoding="utf-8", errors="replace") as lf:
        lf.write(text)
    for line in lines:
        log_fn(line)

    return summary
