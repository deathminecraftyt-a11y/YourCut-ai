"""CLI: python3 -m yourcut.engines.mlt {probe|convert|render|synthetic} ...

Examples:
  python3 -m yourcut.engines.mlt probe
  python3 -m yourcut.engines.mlt convert timeline.json -o out.mlt --loss loss.json
  python3 -m yourcut.engines.mlt render timeline.json --out-dir jobs --name demo
  python3 -m yourcut.engines.mlt synthetic --out-dir jobs --name demo1s
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .interchange import synthetic_timeline, timeline_to_mlt_xml, validate_mlt_xml
from .runner import PRESETS, MeltNotFound, probe_melt, render_timeline


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="yourcut-mlt")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("probe", help="report whether melt is present")
    conv = sub.add_parser("convert", help="timeline JSON -> .mlt XML + loss report")
    conv.add_argument("timeline")
    conv.add_argument("-o", "--output", required=True)
    conv.add_argument("--loss", default=None)
    conv.add_argument("--check-files", action="store_true")
    for name, help_text in (("render", "timeline JSON -> melt render"),
                            ("synthetic", "render the built-in 1s synthetic timeline")):
        cmd = sub.add_parser(name, help=help_text)
        if name == "render":
            cmd.add_argument("timeline")
        cmd.add_argument("--out-dir", required=True)
        cmd.add_argument("--name", required=True)
        cmd.add_argument("--preset", default="mp4-h264", choices=sorted(PRESETS))
        cmd.add_argument("--timeout", type=float, default=600)
        cmd.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)

    try:
        if args.command == "probe":
            info = probe_melt()
            print(json.dumps({"present": info.present, "path": info.path,
                              "version": info.version}, indent=2))
            return 0 if info.present else 3
        if args.command == "convert":
            data = json.loads(Path(args.timeline).read_text(encoding="utf-8"))
            xml, loss = timeline_to_mlt_xml(data, check_files=args.check_files)
            Path(args.output).write_text(xml, encoding="utf-8")
            if args.loss:
                Path(args.loss).write_text(loss.to_json(), encoding="utf-8")
            print(json.dumps({"mlt": args.output,
                              "xml_stats": validate_mlt_xml(xml),
                              "loss": loss.to_dict()}, indent=2))
            return 0
        data = synthetic_timeline() if args.command == "synthetic" else \
            json.loads(Path(args.timeline).read_text(encoding="utf-8"))
        result = render_timeline(data, args.out_dir, args.name,
                                 preset_id=args.preset, timeout_s=args.timeout,
                                 overwrite=args.overwrite)
        print(json.dumps({
            "preset": result.preset_id, "melt": result.melt_path,
            "melt_version": result.melt_version, "xml": result.xml_path,
            "output": result.output_path, "size_bytes": result.size_bytes,
            "duration_ms": result.duration_ms, "xml_stats": result.xml_stats,
            "loss": result.loss, "warnings": result.warnings}, indent=2))
        return 0
    except MeltNotFound as exc:
        print(f"melt absent: {exc}", file=sys.stderr)
        return 3
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
