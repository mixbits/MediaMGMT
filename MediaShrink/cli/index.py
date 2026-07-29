#!/usr/bin/env python
"""MediaShrink CLI - headless entry point for agents and automation.

The encode engine is Python (scripts/compressor.py), so this CLI is Python too.

Contracts (do not break - agents depend on them):
  * `paths --json` and `probe --json` and `estimate --json` print PURE JSON on
    stdout. Every human-readable note goes to stderr.
  * `shrink` emits `PROGRESS <fileIndex> <percent>` lines on stdout.
  * Exit code 0 on success, 1 on any error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import compressor  # noqa: E402  (path set above)

VERSION = "1.0"

_banner_printed = False


def banner() -> None:
    """Print the one-line banner at most once."""
    global _banner_printed
    if _banner_printed:
        return
    _banner_printed = True
    print(f"MediaShrink CLI v{VERSION}")


def note(message: str) -> None:
    """Human-readable side channel - never pollutes stdout JSON."""
    print(message, file=sys.stderr)


USAGE = """Usage (Linux/macOS -> ./app.sh | Windows -> app.bat):
  app.sh / app.bat                          launch the branded GUI
  app.sh / app.bat --gui                    same
  app.sh / app.bat shrink <file|dir> [--level 0-100] [--out-dir DIR] [--preset P]
  app.sh / app.bat estimate <file> [--level 0-100] [--json]
  app.sh / app.bat probe <file> [--json]    media summary (or raw JSON)
  app.sh / app.bat paths [--json]           resolved ffmpeg/ffprobe paths
  app.sh / app.bat help                     this text

--level is the compression slider: 0 = least compressed (CRF 16, highest
quality), 100 = most compressed (CRF 32). Default 50. Resolution, codec,
bit depth, and 5.1 audio never change - only CRF moves.

Every encode targets 1080P H.265 (HEVC) 10-bit + AC3 5.1 and writes .mkv
into ./output/ unless --out-dir says otherwise.

Passing a directory to `shrink` queues every video file inside it.
"""


def _resolve_binaries():
    return compressor.BinaryResolver(ROOT).resolve()


def _level_to_crf(level: float) -> float:
    return compressor.slider_to_crf(level)


def _info_to_dict(info) -> dict:
    return {
        "path": str(info.path),
        "durationSec": info.duration_sec,
        "width": info.width,
        "height": info.height,
        "fps": info.fps,
        "sizeBytes": info.size_bytes,
        "audioChannels": info.audio_channels,
        "videoCodec": info.video_codec,
        "audioCodec": info.audio_codec,
    }


def _require_inputs(target: str) -> list[Path]:
    inputs = compressor.collect_inputs(target)
    if not inputs:
        raise RuntimeError(
            f"No video files found at: {target}\n"
            f"Supported extensions: {', '.join(sorted(compressor.VIDEO_EXTENSIONS))}"
        )
    return inputs


def cmd_paths(args) -> int:
    ffmpeg, ffprobe = _resolve_binaries()
    if args.json:
        print(json.dumps({"ffmpeg": str(ffmpeg), "ffprobe": str(ffprobe)}))
    else:
        banner()
        print(f"ffmpeg : {ffmpeg}")
        print(f"ffprobe: {ffprobe}")
    return 0


def cmd_probe(args) -> int:
    _, ffprobe = _resolve_binaries()
    path = Path(args.file).expanduser().resolve()
    if not path.is_file():
        raise RuntimeError(f"File not found: {path}")
    info = compressor.probe_media(ffprobe, path)
    if args.json:
        print(json.dumps(_info_to_dict(info)))
    else:
        banner()
        print(f"File   : {info.path}")
        print(f"Media  : {info.width}x{info.height} {info.video_codec} @ {info.fps:.3f}fps")
        print(f"Audio  : {info.audio_codec} {info.audio_channels}ch")
        print(f"Length : {info.duration_sec:.3f}s")
        print(f"Size   : {compressor.format_bytes(info.size_bytes)}")
    return 0


def cmd_estimate(args) -> int:
    _, ffprobe = _resolve_binaries()
    path = Path(args.file).expanduser().resolve()
    if not path.is_file():
        raise RuntimeError(f"File not found: {path}")
    info = compressor.probe_media(ffprobe, path)
    crf = _level_to_crf(args.level)
    est = compressor.estimate_output_bytes(info, crf)
    if args.json:
        print(
            json.dumps(
                {
                    "path": str(path),
                    "level": args.level,
                    "crf": round(crf, 2),
                    "quality": compressor.crf_label(crf),
                    "sourceBytes": info.size_bytes,
                    "estimatedBytes": est,
                    "estimatedRatio": round(est / info.size_bytes, 4) if info.size_bytes else None,
                    "approximate": True,
                }
            )
        )
    else:
        banner()
        print(f"File     : {path.name}")
        print(f"Level    : {args.level} (CRF {crf:.1f} - {compressor.crf_label(crf)})")
        print(f"Source   : {compressor.format_bytes(info.size_bytes)}")
        print(f"Estimate : {compressor.format_bytes(est)}  (approximate)")
    return 0


def cmd_shrink(args) -> int:
    banner()
    inputs = _require_inputs(args.target)
    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else ROOT / "output"
    crf = _level_to_crf(args.level)
    binaries = compressor.BinaryResolver(ROOT)

    print(f"Target   : 1080P H.265 (HEVC) 10-bit 5.1")
    print(f"Level    : {args.level} (CRF {crf:.1f} - {compressor.crf_label(crf)})")
    print(f"Output   : {out_dir}")
    print(f"Files    : {len(inputs)}")

    settings_preset = args.preset
    ok = 0
    failed = 0
    results = []

    for index, source in enumerate(inputs, start=1):
        print(f"\n[{index}/{len(inputs)}] {source.name}")
        settings = compressor.EncodeSettings(crf=crf, output_dir=out_dir, preset=settings_preset)

        last_pct = {"value": -1}

        def on_progress(fraction: float, _message: str) -> None:
            pct = int(fraction * 100)
            # Emit one PROGRESS line per whole percent - the GUI/agent contract.
            if pct != last_pct["value"]:
                last_pct["value"] = pct
                print(f"PROGRESS {index} {pct}", flush=True)

        job = compressor.EncodeJob(
            binaries=binaries,
            source=source,
            settings=settings,
            on_progress=on_progress,
            on_log=lambda m: note(f"  {m}"),
        )
        try:
            output = job.run()
            size = output.stat().st_size if output.exists() else 0
            print(f"OK {output}  ({compressor.format_bytes(size)})")
            results.append({"source": str(source), "output": str(output), "bytes": size})
            ok += 1
        except Exception as exc:  # noqa: BLE001 - report and continue the batch
            print(f"FAILED {source.name}: {exc}", file=sys.stderr)
            results.append({"source": str(source), "error": str(exc)})
            failed += 1

    print(f"\nFinished: {ok} ok, {failed} failed")
    return 0 if failed == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="app.sh / app.bat",
        add_help=False,
        usage=argparse.SUPPRESS,
    )
    sub = parser.add_subparsers(dest="command")

    p_paths = sub.add_parser("paths", add_help=False)
    p_paths.add_argument("--json", action="store_true")
    p_paths.set_defaults(func=cmd_paths)

    p_probe = sub.add_parser("probe", add_help=False)
    p_probe.add_argument("file")
    p_probe.add_argument("--json", action="store_true")
    p_probe.set_defaults(func=cmd_probe)

    p_est = sub.add_parser("estimate", add_help=False)
    p_est.add_argument("file")
    p_est.add_argument("--level", type=float, default=50.0)
    p_est.add_argument("--json", action="store_true")
    p_est.set_defaults(func=cmd_estimate)

    p_shrink = sub.add_parser("shrink", add_help=False)
    p_shrink.add_argument("target")
    p_shrink.add_argument("--level", type=float, default=50.0)
    p_shrink.add_argument("--out-dir", dest="out_dir", default=None)
    p_shrink.add_argument("--preset", default="medium")
    p_shrink.set_defaults(func=cmd_shrink)

    return parser


def main(argv: list[str]) -> int:
    # stdout is block-buffered when redirected (agents always redirect), which
    # would reorder our lines against stderr and delay PROGRESS. Force line
    # buffering so consumers see output as it happens.
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass

    # Launchers may forward their full argv; drop the force-headless flags so
    # subcommands parse identically on every path.
    args = [a for a in argv if a not in ("--cli", "--no-gui")]

    if not args or args[0] in ("help", "-h", "--help"):
        banner()
        print(USAGE)
        return 0

    command = args[0].lower()
    known = {"paths", "probe", "estimate", "shrink"}
    if command not in known:
        banner()
        print(f"ERROR: unknown command \"{args[0]}\"", file=sys.stderr)
        print(USAGE)
        return 1

    parser = build_parser()
    try:
        parsed = parser.parse_args(args)
    except SystemExit:
        # argparse already reported the problem; keep the exit code non-zero.
        return 1

    level = getattr(parsed, "level", None)
    if level is not None and not (0.0 <= level <= 100.0):
        print(f"ERROR: --level must be between 0 and 100 (got {level})", file=sys.stderr)
        return 1

    try:
        return parsed.func(parsed)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
