"""MediaShrink — probe helpers, size estimates, and FFmpeg encode orchestration."""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parent.parent  # project root (this file lives in scripts/)
SCRIPTS_DIR = Path(__file__).resolve().parent
VIDEO_EXTENSIONS = {".mkv", ".mp4", ".m4v", ".mov", ".avi", ".wmv", ".webm", ".ts", ".m2ts"}

# Slider 0 (least compressed / highest quality) → 100 (most compressed)
CRF_MIN = 16.0
CRF_MAX = 32.0


@dataclass
class MediaInfo:
    path: Path
    duration_sec: float
    width: int
    height: int
    fps: float
    size_bytes: int
    audio_channels: int
    video_codec: str
    audio_codec: str

    @property
    def size_gb(self) -> float:
        return self.size_bytes / (1024 ** 3)


@dataclass
class EncodeSettings:
    crf: float
    output_dir: Path
    preset: str = "medium"

    @property
    def compression_percent(self) -> int:
        """Map CRF back to 0–100 slider value."""
        t = (self.crf - CRF_MIN) / (CRF_MAX - CRF_MIN)
        return int(round(max(0.0, min(1.0, t)) * 100))


def slider_to_crf(slider_value: float) -> float:
    """Map UI slider 0–100 to x265 CRF (16–32)."""
    t = max(0.0, min(100.0, float(slider_value))) / 100.0
    return CRF_MIN + t * (CRF_MAX - CRF_MIN)


def crf_label(crf: float) -> str:
    if crf <= 18:
        return "Highest quality (larger file)"
    if crf <= 22:
        return "High quality"
    if crf <= 26:
        return "Balanced"
    if crf <= 30:
        return "Smaller file"
    return "Smallest file (more compression)"


class BinaryResolver:
    """Resolve ffmpeg/ffprobe paths via the Node helper script."""

    def __init__(self, root: Path = ROOT) -> None:
        self.root = root
        self._ffmpeg: Optional[Path] = None
        self._ffprobe: Optional[Path] = None

    def resolve(self) -> tuple[Path, Path]:
        if self._ffmpeg and self._ffprobe:
            return self._ffmpeg, self._ffprobe

        script = self.root / "scripts" / "resolve_bins.js"
        if not script.exists():
            raise FileNotFoundError(f"Missing helper: {script}")

        proc = subprocess.run(
            ["node", str(script)],
            cwd=str(self.root),
            capture_output=True,
            text=True,
            check=False,
            creationflags=_no_window_flags(),
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(err or "Failed to resolve FFmpeg binaries via Node.js")

        lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        if len(lines) < 2:
            raise RuntimeError("resolve_bins.js did not return ffmpeg/ffprobe paths")

        self._ffmpeg = Path(lines[0])
        self._ffprobe = Path(lines[1])
        if not self._ffmpeg.exists() or not self._ffprobe.exists():
            raise FileNotFoundError("FFmpeg binaries reported by Node were not found on disk")
        return self._ffmpeg, self._ffprobe


def _no_window_flags() -> int:
    """Hide child console windows on Windows."""
    if os.name == "nt":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return 0


def is_video_file(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS


def collect_inputs(raw: str) -> list[Path]:
    text = (raw or "").strip().strip('"')
    if not text:
        return []
    path = Path(text)
    if path.is_file() and is_video_file(path):
        return [path.resolve()]
    if path.is_dir():
        files = [p.resolve() for p in sorted(path.iterdir()) if is_video_file(p)]
        return files
    return []


def probe_media(ffprobe: Path, path: Path) -> MediaInfo:
    cmd = [
        str(ffprobe),
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=False,
        creationflags=_no_window_flags(),
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path.name}: {proc.stderr.strip()}")

    data = json.loads(proc.stdout)
    format_info = data.get("format") or {}
    streams = data.get("streams") or []

    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video:
        raise RuntimeError(f"No video stream found in {path.name}")

    duration = float(format_info.get("duration") or video.get("duration") or 0.0)
    size_bytes = int(format_info.get("size") or path.stat().st_size)

    fps = 24.0
    rate = video.get("avg_frame_rate") or video.get("r_frame_rate") or "24/1"
    if isinstance(rate, str) and "/" in rate:
        num, den = rate.split("/", 1)
        try:
            den_f = float(den)
            fps = float(num) / den_f if den_f else 24.0
        except ValueError:
            fps = 24.0

    return MediaInfo(
        path=path,
        duration_sec=duration,
        width=int(video.get("width") or 0),
        height=int(video.get("height") or 0),
        fps=fps,
        size_bytes=size_bytes,
        audio_channels=int((audio or {}).get("channels") or 2),
        video_codec=str(video.get("codec_name") or "unknown"),
        audio_codec=str((audio or {}).get("codec_name") or "unknown"),
    )


def _fit_1080p_dims(width: int, height: int) -> tuple[int, int]:
    """Match compressor scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2."""
    if width <= 0 or height <= 0:
        return 1920, 1080
    scale = min(1920 / width, 1080 / height, 1.0)  # never upscale
    out_w = max(2, int(round(width * scale / 2.0) * 2))
    out_h = max(2, int(round(height * scale / 2.0) * 2))
    return out_w, out_h


def _is_hevc(codec: str) -> bool:
    name = (codec or "").lower().replace(".", "")
    return name in {"hevc", "h265", "x265", "hev1", "hvc1"}


def estimate_output_bytes(info: MediaInfo, crf: float) -> int:
    """
    Heuristic estimate for 1080p HEVC 10-bit + AC3 5.1.

    Calibrated against MediaShrink libx265 medium Main10 encodes:
      Sample A (h264)  @ CRF 24.2 -> 1.27 GB
      Sample B (hevc)  @ CRF 24.1 -> 2.05 GB
      Sample C (hevc)  @ CRF 21.1 -> 1.60 GB

    Already-efficient HEVC sources are estimated as a fraction of source size
    (observed ~35-45% near mid CRF). Other codecs use a fatness/CRF blend.
    """
    duration = max(info.duration_sec, 1.0)
    out_w, out_h = _fit_1080p_dims(info.width, info.height)
    px_scale = (out_w * out_h) / float(1920 * 1080)
    audio_kbps = 640.0

    src_kbps = (info.size_bytes * 8.0) / duration / 1000.0
    lean_kbps = 2000.0 * px_scale + audio_kbps
    fatness = max(src_kbps / lean_kbps, 0.55)

    # Absolute model (cooler + flatter than classic x265 rules of thumb).
    ref_video_kbps_1080p = 2100.0
    video_kbps = ref_video_kbps_1080p * px_scale * (2 ** ((23.0 - crf) / 4.0))
    if info.height >= 2160 or info.width >= 3840:
        video_kbps *= 1.05
    est_absolute = int((video_kbps + audio_kbps) * 1000 / 8 * duration)

    if _is_hevc(info.video_codec):
        # Re-encoding HEVC at similar resolution typically lands near ~40% of source
        # around CRF 24; CRF moves this only mildly in our observed set.
        ratio = 0.41 * (2 ** ((24.0 - crf) / 12.0))
        ratio = min(0.70, max(0.22, ratio))
        est_from_source = int(info.size_bytes * ratio)
        est = int(0.80 * est_from_source + 0.20 * est_absolute)
    else:
        # Fatter (often h264) sources shrink more aggressively.
        ratio_at_24 = min(0.58, max(0.14, 1.12 / (fatness**1.35)))
        ratio = ratio_at_24 * (2 ** ((24.0 - crf) / 5.5))
        ratio = min(0.90, max(0.12, ratio))
        est_from_source = int(info.size_bytes * ratio)
        est = int(0.50 * est_from_source + 0.50 * est_absolute)

    if crf >= 18.0:
        est = min(est, int(info.size_bytes * 0.97))

    floor = int((700.0 * px_scale + audio_kbps) * 1000 / 8 * duration)
    return max(est, floor)


def format_bytes(num: float) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(num)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            if unit in {"B", "KB"}:
                return f"{size:.0f} {unit}"
            return f"{size:.2f} {unit}"
        size /= 1024
    return f"{num:.2f} B"


def default_output_path(source: Path, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = source.stem
    candidate = output_dir / f"{stem}.1080p.hevc10.ac3.mkv"
    if not candidate.exists():
        return candidate
    idx = 2
    while True:
        alt = output_dir / f"{stem}.1080p.hevc10.ac3.{idx}.mkv"
        if not alt.exists():
            return alt
        idx += 1


class EncodeJob:
    def __init__(
        self,
        binaries: BinaryResolver,
        source: Path,
        settings: EncodeSettings,
        on_progress: Optional[Callable[[float, str], None]] = None,
        on_log: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.binaries = binaries
        self.source = source
        self.settings = settings
        self.on_progress = on_progress
        self.on_log = on_log
        self._proc: Optional[subprocess.Popen] = None
        self._cancel = threading.Event()
        self.output_path = default_output_path(source, settings.output_dir)
        self.returncode: Optional[int] = None

    def cancel(self) -> None:
        self._cancel.set()
        proc = self._proc
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
            try:
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except OSError:
                    pass

    def _log(self, message: str) -> None:
        if self.on_log:
            self.on_log(message)

    def _progress(self, fraction: float, message: str) -> None:
        if self.on_progress:
            self.on_progress(max(0.0, min(1.0, fraction)), message)

    def run(self) -> Path:
        ffmpeg, ffprobe = self.binaries.resolve()
        info = probe_media(ffprobe, self.source)
        duration = max(info.duration_sec, 0.1)

        # Fit inside 1920x1080 without upscaling; keep AR; even dims; 10-bit.
        vf = "scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2,format=yuv420p10le"

        cmd = [
            str(ffmpeg),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(self.source),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-vf",
            vf,
            "-c:v",
            "libx265",
            "-pix_fmt",
            "yuv420p10le",
            "-profile:v",
            "main10",
            "-crf",
            f"{self.settings.crf:.2f}",
            "-preset",
            self.settings.preset,
            "-tag:v",
            "hvc1",
            "-x265-params",
            "log-level=error",
            "-c:a",
            "ac3",
            "-ac",
            "6",
            "-b:a",
            "640k",
            "-progress",
            "pipe:1",
            "-nostats",
            str(self.output_path),
        ]

        self._log(f"Encoding -> {self.output_path.name}")
        self._log(f"Target: 1080P H.265 (HEVC) 10-bit 5.1 | CRF {self.settings.crf:.1f}")
        self._progress(0.0, f"{self.source.name}: starting FFmpeg...")

        # IMPORTANT: drain stderr on a side thread. If stderr fills the OS pipe
        # buffer while we only read stdout, FFmpeg deadlocks and progress never moves.
        self._proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=_no_window_flags(),
        )

        stderr_chunks: list[str] = []

        def _drain_stderr() -> None:
            assert self._proc is not None and self._proc.stderr is not None
            try:
                for line in self._proc.stderr:
                    stderr_chunks.append(line)
            except OSError:
                pass

        stderr_thread = threading.Thread(target=_drain_stderr, name="ffmpeg-stderr", daemon=True)
        stderr_thread.start()

        time_re = re.compile(r"out_time_ms=(\d+)")
        time_alt_re = re.compile(r"out_time=(\d+):(\d+):(\d+\.\d+)")
        assert self._proc.stdout is not None
        try:
            for line in self._proc.stdout:
                if self._cancel.is_set():
                    break
                line = line.strip()
                if not line:
                    continue
                match = time_re.match(line)
                if match:
                    out_ms = int(match.group(1))
                    # ffmpeg may emit out_time_ms=N/A as -1 style; guard negatives.
                    if out_ms < 0:
                        continue
                    frac = (out_ms / 1_000_000) / duration
                    self._progress(frac, f"{self.source.name}: {frac * 100:.1f}%")
                    continue
                alt = time_alt_re.match(line)
                if alt:
                    hours, mins, secs = alt.groups()
                    out_sec = int(hours) * 3600 + int(mins) * 60 + float(secs)
                    frac = out_sec / duration
                    self._progress(frac, f"{self.source.name}: {frac * 100:.1f}%")
                elif line.startswith("progress=end"):
                    self._progress(1.0, f"{self.source.name}: 100%")
        finally:
            if self._cancel.is_set():
                self.cancel()

        stderr_thread.join(timeout=5)
        self.returncode = self._proc.wait()
        stderr = "".join(stderr_chunks)

        if self._cancel.is_set():
            if self.output_path.exists():
                try:
                    self.output_path.unlink()
                except OSError:
                    pass
            raise RuntimeError("Encode cancelled")

        if self.returncode != 0:
            detail = stderr.strip().splitlines()[-8:] if stderr.strip() else ["Unknown FFmpeg error"]
            raise RuntimeError("FFmpeg failed:\n" + "\n".join(detail))

        self._progress(1.0, f"Finished: {self.output_path.name}")
        return self.output_path
