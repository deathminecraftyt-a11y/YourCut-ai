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

from .interchange import (
    _check_write_target, _write_text_guarded, synthetic_timeline,
    timeline_to_mlt_xml, validate_mlt_xml,
)
from .interchange import _MAX_XML_BYTES
from .runner import (
    PRESETS, MeltNotFound, MeltRenderError, probe_melt, render_timeline,
)


def _read_timeline(path):
    # Same cap as the MLT XML itself: a timeline JSON beyond it can
    # only produce an XML that would be refused anyway.
    if Path(path).stat().st_size > _MAX_XML_BYTES:
        raise ValueError(f"timeline file exceeds {_MAX_XML_BYTES} bytes")
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="yourcut-mlt")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("probe", help="report whether melt is present")
    conv = sub.add_parser("convert", help="timeline JSON -> .mlt XML + loss report")
    conv.add_argument("timeline")
    conv.add_argument("-o", "--output", required=True)
    conv.add_argument("--loss", default=None)
    conv.add_argument("--check-files", action="store_true")
    conv.add_argument("--assets-root", default=None,
                      help="confine file resources to this directory")
    conv.add_argument("--overwrite", action="store_true")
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
        cmd.add_argument("--assets-root", default=None,
                          help="required when the timeline opens files: "
                               "file resources are confined to it")
    args = parser.parse_args(argv)

    try:
        if args.command == "probe":
            info = probe_melt()
            print(json.dumps({"present": info.present, "path": info.path,
                              "version": info.version}, indent=2))
            return 0 if info.present else 3
        if args.command == "convert":
            data = _read_timeline(args.timeline)
            # Validate everything and check both targets before writing.
            xml, loss = timeline_to_mlt_xml(
                data, check_files=args.check_files,
                assets_root=args.assets_root)
            stats = validate_mlt_xml(xml, assets_root=args.assets_root)
            targets = [(args.output, xml, "mlt output")]
            if args.loss:
                if Path(args.loss).resolve() == Path(args.output).resolve():
                    raise ValueError("--loss must differ from --output")
                targets.append((args.loss, loss.to_json(), "loss report"))
            for path, _text, label in targets:
                _check_write_target(path, args.overwrite, label)
            for path, text, label in targets:
                _write_text_guarded(path, text, args.overwrite, label)
            print(json.dumps({"mlt": args.output, "xml_stats": stats,
                              "loss": loss.to_dict()}, indent=2))
            return 0
        data = synthetic_timeline() if args.command == "synthetic" else \
            _read_timeline(args.timeline)
        result = render_timeline(data, args.out_dir, args.name,
                                 preset_id=args.preset, timeout_s=args.timeout,
                                 overwrite=args.overwrite,
                                 assets_root=args.assets_root)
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
    except (ValueError, OSError, MeltRenderError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
