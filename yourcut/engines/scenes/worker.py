#!/usr/bin/env python3
"""PySceneDetect sidecar: runs as a SEPARATE process, never imported by
the YourCut core. Protocol: one JSON object on stdin
{"input_path", "content_threshold", "min_scene_len_frames"}, one JSON
object on stdout: {"ok": true, "cuts_s": [...], "duration_s": ...} or
{"ok": false, "error": "pyscenedetect_unavailable" | "..."}.
Exit codes: 0 ok, 3 PySceneDetect unavailable, 2 other error.
The input_path is resolved and confined by the engine before launch;
it never comes from the AI (which only supplies an asset_id).
"""
import json
import math
import sys
from pathlib import Path


def _fail(error, code):
    print(json.dumps({"ok": False, "error": error}))
    return code


def main() -> int:
    try:
        raw = sys.stdin.read(64 * 1024 + 1)  # request is tiny; cap it
        if len(raw) > 64 * 1024:
            return _fail("invalid_request", 2)
        request = json.loads(raw)
        path = Path(request["input_path"])
        threshold = float(request.get("content_threshold", 27.0))
        min_len_frames = int(request.get("min_scene_len_frames", 15))
        if not math.isfinite(threshold) or not 1.0 <= threshold <= 100.0 \
                or not 1 <= min_len_frames <= 1_000_000:
            return _fail("invalid_request", 2)
    except Exception:
        return _fail("invalid_request", 2)
    if not path.is_file():
        return _fail("input_missing", 2)
    try:
        from scenedetect import ContentDetector, detect
    except ImportError:
        return _fail("pyscenedetect_unavailable", 3)
    try:
        detector = ContentDetector(threshold=threshold,
                                   min_scene_len=max(1, min_len_frames))
        scene_list = detect(str(path), detector)
    except Exception as exc:  # decode errors etc.: report type only
        return _fail(f"pyscenedetect_failed:{type(exc).__name__}", 2)
    cuts, duration = [], None
    for start, end in scene_list:
        if start.get_seconds() > 0:
            cuts.append(round(start.get_seconds(), 6))
        duration = round(end.get_seconds(), 6)
    print(json.dumps({"ok": True, "cuts_s": cuts, "duration_s": duration}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
