#!/usr/bin/env python
"""MediaRemux CLI - headless entry point for agents and automation.

This CLI is Python because the engine is Python (gui/remux_engine.py).

Contracts (do not break - agents depend on them):
  * `paths --json`, `probe --json`, `plan --json` print PURE JSON on stdout.
    Every human-readable note goes to stderr.
  * `remux` emits `PROGRESS <fileIndex> <percent>` lines on stdout.
  * Exit code 0 on success, 1 on any error or refusal.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gui import remux_engine as engine  # noqa: E402

VERSION = engine.VERSION

_banner_printed = False


def banner() -> None:
    global _banner_printed
    if _banner_printed:
        return
    _banner_printed = True
    print(f"MediaRemux CLI v{VERSION}")


def note(message: str) -> None:
    print(message, file=sys.stderr)


USAGE = """Usage (Linux/macOS -> ./app.sh | Windows -> app.bat):
  app.sh / app.bat                          launch the branded GUI
  app.sh / app.bat --gui                    same
  app.sh / app.bat remux <file|dir> [--to auto|mp4|mkv|avi] [--out-dir DIR]
                                            [--no-recursive] [--allow-reencode]
                                            [--overwrite] [--dry-run]
  app.sh / app.bat plan <file> [--to auto|mp4|mkv|avi] [--json]
  app.sh / app.bat probe <file> [--json]
  app.sh / app.bat paths [--json]
  app.sh / app.bat help                     this text

Remuxing is a LOSSLESS container change (ffmpeg -c copy): the video and audio
bitstreams are copied bit-for-bit, nothing is re-encoded, and it runs at disk
speed.

--to auto (default) picks the best container that stays lossless:
  MP4  when every stream is MP4-compatible (best device/browser support)
  MKV  otherwise - Matroska accepts virtually any codec, so it is the
       universal lossless fallback (VP9, Opus, Vorbis, PCM, subtitles...)
  AVI  only if you ask for it. AVI cannot hold H.264 B-frames or H.265
       correctly and has no subtitle support, so it is NOT recommended.

If a target cannot be reached losslessly, MediaRemux REFUSES the file rather
than silently re-encoding. Pass --allow-reencode to override (output is then
no longer lossless, and every such file is reported).

Outputs land beside each source file unless --out-dir is given.
"""


def _resolve_tools():
    return engine.resolve_tools(ROOT)


def _plan_to_dict(plan: engine.RemuxPlan) -> dict:
    return {
        "source": str(plan.source),
        "targetContainer": plan.target_container,
        "mode": plan.mode,
        "lossless": plan.lossless,
        "reasons": plan.reasons,
        "droppedStreams": plan.dropped,
        "warnings": plan.warnings,
    }


def _info_to_dict(info: engine.MediaInfo) -> dict:
    return {
        "path": str(info.path),
        "container": info.container,
        "durationSec": info.duration_sec,
        "sizeBytes": info.size_bytes,
        "streams": [
            {
                "index": s.index,
                "kind": s.kind,
                "codec": s.codec,
                "language": s.language,
                "title": s.title,
            }
            for s in info.streams
        ],
    }


def cmd_paths(args) -> int:
    ffmpeg, ffprobe = _resolve_tools()
    if args.json:
        print(json.dumps({"ffmpeg": str(ffmpeg), "ffprobe": str(ffprobe)}))
    else:
        banner()
        print(f"ffmpeg : {ffmpeg}")
        print(f"ffprobe: {ffprobe}")
    return 0


def _require_file(raw: str) -> Path:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    if not path.is_file():
        raise RuntimeError(f"File not found: {path}")
    return path


def cmd_probe(args) -> int:
    _, ffprobe = _resolve_tools()
    path = _require_file(args.file)
    info = engine.probe_media(ffprobe, path)
    if args.json:
        print(json.dumps(_info_to_dict(info)))
    else:
        banner()
        print(f"File      : {info.path}")
        print(f"Container : {info.container}")
        print(f"Duration  : {info.duration_sec:.3f}s")
        print(f"Size      : {info.size_bytes} bytes")
        print("Streams   :")
        for s in info.streams:
            print(f"  {s.describe()}")
    return 0


def cmd_plan(args) -> int:
    _, ffprobe = _resolve_tools()
    path = _require_file(args.file)
    info = engine.probe_media(ffprobe, path)
    plan = engine.plan_remux(info, prefer=args.to)
    if args.json:
        print(json.dumps(_plan_to_dict(plan)))
    else:
        banner()
        print(f"Source    : {plan.source}")
        print(f"Target    : {plan.target_container.upper()}")
        print(f"Mode      : {plan.mode}  (lossless={plan.lossless})")
        for r in plan.reasons:
            print(f"Reason    : {r}")
        for d in plan.dropped:
            print(f"Dropped   : {d}")
        for w in plan.warnings:
            print(f"WARNING   : {w}")
    return 0


def cmd_remux(args) -> int:
    banner()
    ffmpeg, ffprobe = _resolve_tools()

    target = Path(args.target).expanduser()
    if not target.is_absolute():
        target = (Path.cwd() / target).resolve()
    if not target.exists():
        raise RuntimeError(f"Path not found: {target}")

    files = engine.find_media_files(target, recursive=not args.no_recursive)
    if not files:
        raise RuntimeError(
            f"No convertible media found at: {target}\n"
            f"Supported extensions: {', '.join(sorted(engine.VIDEO_EXTENSIONS))}"
        )

    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else None

    print(f"Target    : {args.to}")
    print(f"Output    : {out_dir if out_dir else '(beside each source file)'}")
    print(f"Files     : {len(files)}")
    print(f"Lossless  : {'copy only' if not args.allow_reencode else 'copy, re-encode allowed'}")

    if args.dry_run:
        print("Mode      : DRY RUN (nothing will be written)")

    ok = skipped = failed = 0
    staging = Path(tempfile.mkdtemp(prefix="mediaremux-cli-"))
    try:
        for index, src in enumerate(files, start=1):
            print(f"\n[{index}/{len(files)}] {src.name}")
            print(f"PROGRESS {index} 0", flush=True)
            try:
                if args.dry_run:
                    info = engine.probe_media(ffprobe, src)
                    plan = engine.plan_remux(info, prefer=args.to)
                    dest = engine.destination_for(plan, out_dir)
                    verdict = "COPY" if plan.lossless else (
                        "REENCODE" if args.allow_reencode else "REFUSE"
                    )
                    print(f"{verdict} -> {dest}  ({plan.target_container}, lossless={plan.lossless})")
                    for w in plan.warnings:
                        note(f"  WARN: {w}")
                    if verdict == "REFUSE":
                        failed += 1
                    else:
                        ok += 1
                    print(f"PROGRESS {index} 100", flush=True)
                    continue

                res = engine.remux_one(
                    ffmpeg, ffprobe, src,
                    staging_dir=staging,
                    out_dir=out_dir,
                    prefer=args.to,
                    allow_reencode=args.allow_reencode,
                    overwrite=args.overwrite,
                    log_fn=lambda m: note(f"  {m}"),
                    log_file=None,
                )
                status = res.get("status")
                print(f"PROGRESS {index} 100", flush=True)
                if status == "ok":
                    print(f"OK {res['target']}  ({res['container']}, {res['mode']}, "
                          f"lossless={res['lossless']}, {res.get('bytes', 0)} bytes)")
                    ok += 1
                elif status == "skip":
                    print(f"SKIP {res.get('target')}")
                    skipped += 1
                elif status == "refused":
                    print(f"REFUSED {src.name}: {res.get('error')}", file=sys.stderr)
                    failed += 1
                else:
                    print(f"FAILED {src.name}: {res.get('error')}", file=sys.stderr)
                    failed += 1
                for w in res.get("warnings", []):
                    note(f"  WARN: {w}")
            except Exception as exc:  # noqa: BLE001 - one bad file must not kill the batch
                print(f"FAILED {src.name}: {exc}", file=sys.stderr)
                failed += 1
    finally:
        import shutil
        shutil.rmtree(staging, ignore_errors=True)

    print(f"\nFinished: {ok} ok, {skipped} skipped, {failed} failed/refused")
    return 0 if failed == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="app.sh / app.bat", add_help=False,
                                     usage=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command")

    p_paths = sub.add_parser("paths", add_help=False)
    p_paths.add_argument("--json", action="store_true")
    p_paths.set_defaults(func=cmd_paths)

    p_probe = sub.add_parser("probe", add_help=False)
    p_probe.add_argument("file")
    p_probe.add_argument("--json", action="store_true")
    p_probe.set_defaults(func=cmd_probe)

    p_plan = sub.add_parser("plan", add_help=False)
    p_plan.add_argument("file")
    p_plan.add_argument("--to", choices=engine.CONTAINERS, default="auto")
    p_plan.add_argument("--json", action="store_true")
    p_plan.set_defaults(func=cmd_plan)

    p_remux = sub.add_parser("remux", add_help=False)
    p_remux.add_argument("target")
    p_remux.add_argument("--to", choices=engine.CONTAINERS, default="auto")
    p_remux.add_argument("--out-dir", dest="out_dir", default=None)
    p_remux.add_argument("--no-recursive", action="store_true")
    p_remux.add_argument("--allow-reencode", action="store_true")
    p_remux.add_argument("--overwrite", action="store_true")
    p_remux.add_argument("--dry-run", action="store_true")
    p_remux.set_defaults(func=cmd_remux)

    return parser


def main(argv: list[str]) -> int:
    # stdout is block-buffered when redirected (agents always redirect), which
    # would reorder our lines against stderr and delay PROGRESS.
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass

    args = [a for a in argv if a not in ("--cli", "--no-gui")]

    if not args or args[0] in ("help", "-h", "--help"):
        banner()
        print(USAGE)
        return 0

    command = args[0].lower()
    known = {"paths", "probe", "plan", "remux"}
    if command not in known:
        banner()
        print(f"ERROR: unknown command \"{args[0]}\"", file=sys.stderr)
        print(USAGE)
        return 1

    parser = build_parser()
    try:
        parsed = parser.parse_args(args)
    except SystemExit:
        return 1

    try:
        return parsed.func(parsed)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
