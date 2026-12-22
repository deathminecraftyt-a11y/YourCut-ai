#!/usr/bin/env python3
"""Preuve mesurée : crossfade xfade rendu par RenderEngine.

Bundle temporaire : clip rouge 2 s + clip bleu 2 s (320x240, 30 fps),
transition crossfade 0,5 s entre les deux. Rend via le vrai moteur,
extrait des frames PNG, mesure le pixel moyen et la durée ffprobe,
écrit preuve.json à côté de ce script.

Lancer depuis la racine du dépôt :
    python3 docs/transitions-xfade-2026-12-22/preuve.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from yourcut.mcp.tests.test_transition_render import (  # noqa: E402
    entry, make_bundle, mean_pixel, probe_duration, render)

HERE = Path(__file__).resolve().parent


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        bundle = make_bundle(root, "preuve", ["0xFF0000", "0x0000FF"],
                             [entry("tr_1", "clip_1", "clip_2",
                                    "crossfade")])
        result, video = render(root, bundle, "preuve")
        frames = {}
        for at_s in (1.0, 1.9, 2.0, 2.1, 3.0):
            png = HERE / f"frame-{at_s:.1f}s.png"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-ss", str(at_s),
                 "-i", str(video), "-frames:v", "1", str(png)],
                check=True, capture_output=True)
            frames[f"{at_s:.1f}"] = {
                "png": png.name,
                "pixel_moyen_rgb": list(mean_pixel(video, at_s)),
            }
        preuve = {
            "scenario": "rouge 2 s + bleu 2 s, crossfade 0,5 s, "
                        "320x240@30, fenêtre centrée sur le cut (2,0 s)",
            "duree_ffprobe_s": probe_duration(video),
            "duree_timeline_s": 4.0,
            "transitions_resultat": result["transitions"],
            "warnings": result["warnings"],
            "frames": frames,
        }
    (HERE / "preuve.json").write_text(
        json.dumps(preuve, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps(preuve, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
