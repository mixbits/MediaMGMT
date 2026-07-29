"""Quick calibration check for size estimates (run from project root)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from compressor import (  # noqa: E402
    BinaryResolver,
    MediaInfo,
    estimate_output_bytes,
    format_bytes,
    probe_media,
)

os_chdir = __import__("os").chdir
os_chdir(ROOT)

_, fp = BinaryResolver(ROOT).resolve()
cases = []

# Reference encodes the estimator was calibrated against. The file names are
# placeholders - point them at your own sources/outputs. Any case whose file is
# not on disk is skipped, so the script runs cleanly on a fresh checkout.
for src, crf, actual in [
    (Path("media") / "SampleA.mkv", 24.2, 1363150339),
    (Path("media") / "SampleB.mkv", 24.1, 2208346101),
]:
    if src.exists():
        cases.append((src.name, probe_media(fp, src), crf, actual))

sample_c_out = Path("output") / "SampleC.1080p.hevc10.ac3.mkv"
if sample_c_out.exists():
    out = probe_media(fp, sample_c_out)
    sample_c = MediaInfo(
        path=Path("SampleC.mkv"),
        duration_sec=out.duration_sec,
        width=1920,
        height=800,
        fps=out.fps,
        size_bytes=int(4.10 * (1024**3)),
        audio_channels=6,
        video_codec="hevc",
        audio_codec="eac3",
    )
    cases.append(("SampleC [synth hevc]", sample_c, 21.1, 1725953038))

print(f"{'title':40} {'est':>8} {'actual':>8} {'err':>8}")
for name, info, crf, actual in cases:
    est = estimate_output_bytes(info, crf)
    err = (est / actual - 1) * 100
    print(f"{name[:40]:40} {format_bytes(est):>8} {format_bytes(actual):>8} {err:+7.1f}%")
