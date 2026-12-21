#!/usr/bin/env python3
"""Validation des templates motion YourCut (stdlib uniquement, aucun asset tiers).

Usage : python3 validate_templates.py [dossier]
Sortie : une ligne OK/ÉCHEC par contrôle résumé ; code 1 si un contrôle échoue.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

CATEGORIES = {"title": 2, "lower-third": 2, "outro": 2}
FORMATS = {"landscape_16_9", "portrait_9_16", "square_1_1"}
# Palette bleu royal Quantum (skill quantum-royal-glass-style) — rien d'autre.
PALETTE = {
    "#1D4ED8", "#2563EB", "#3B82F6", "#60A5FA", "#93C5FD", "#1E40AF",
    "#060A14", "#0B1222", "#0F172A", "#F8FAFC", "#CBD5E1", "#FFFFFF",
    "rgba(15,23,42,0.62)", "rgba(147,197,253,0.28)",
}
FORBIDDEN = re.compile(
    r"https?://|www\.|\.(png|jpe?g|gif|svg|webp|mp4|mov|mp3|wav|ttf|otf|woff2?)\b",
    re.IGNORECASE,
)
EPS = 1e-9


def _rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def contrast_ratio(fg: str, bg: str) -> float:
    def lum(c: tuple[float, float, float]) -> float:
        f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        r, g, b = (f(v) for v in c)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    l1, l2 = sorted((lum(_rgb(fg)), lum(_rgb(bg))), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def _inside(box: dict, zone: dict) -> bool:
    return (
        box["x"] >= zone["x"] - EPS and box["y"] >= zone["y"] - EPS
        and box["x"] + box["w"] <= zone["x"] + zone["w"] + EPS
        and box["y"] + box["h"] <= zone["y"] + zone["h"] + EPS
    )


def _intersects(a: dict, b: dict) -> bool:
    return not (
        a["x"] + a["w"] <= b["x"] + EPS or b["x"] + b["w"] <= a["x"] + EPS
        or a["y"] + a["h"] <= b["y"] + EPS or b["y"] + b["h"] <= a["y"] + EPS
    )


def validate_template(t: dict, raw: str) -> list[str]:
    errs: list[str] = []
    tid = t.get("id", "<sans id>")

    def err(msg: str) -> None:
        errs.append(f"{tid}: {msg}")

    if t.get("schema") != "yourcut.motion-template" or t.get("schema_version") != 1:
        err("schema/schema_version invalides")
    if t.get("category") not in CATEGORIES:
        err(f"catégorie inconnue {t.get('category')!r}")
    if t.get("external_assets") is not False or t.get("assets") != []:
        err("external_assets doit être false et assets vide (aucun asset tiers)")
    if FORBIDDEN.search(raw):
        err("URL ou référence de fichier asset détectée")
    if t.get("theme", {}).get("font_bundled") is not False:
        err("font_bundled doit être false")

    tokens = t.get("theme", {}).get("tokens", {})
    for name, value in tokens.items():
        if isinstance(value, str) and value not in PALETTE:
            err(f"token {name} hors palette bleu royal : {value}")
    if tokens.get("accent") != "#1D4ED8" or tokens.get("accent_3") != "#3B82F6":
        err("ancrage bleu royal #1D4ED8 / #3B82F6 manquant")

    for pair in t.get("contrast_pairs", []):
        fg, bg = tokens.get(pair["text"]), tokens.get(pair["on"])
        if not (isinstance(fg, str) and fg.startswith("#")
                and isinstance(bg, str) and bg.startswith("#")):
            err(f"paire de contraste non hexadécimale : {pair}")
        elif contrast_ratio(fg, bg) < pair["min_ratio"]:
            err(f"contraste {pair['text']} sur {pair['on']} = "
                f"{contrast_ratio(fg, bg):.2f} < {pair['min_ratio']}")

    dur = t.get("duration_frames_at_30fps", {})
    if not (75 <= dur.get("min", 0) <= dur.get("default", 0)
            <= dur.get("max", 0) <= 150):
        err(f"durée hors 75–150 frames @30fps : {dur}")

    props = {p["name"]: p for p in t.get("props", [])}
    if len(props) != len(t.get("props", [])):
        err("props en double")
    for p in t.get("props", []):
        if len(p.get("default", "")) > p.get("max_chars", 0):
            err(f"prop {p['name']} : défaut plus long que max_chars")

    formats = t.get("formats", {})
    if set(formats) != FORMATS:
        err(f"formats attendus {sorted(FORMATS)}, reçus {sorted(formats)}")

    cam = t.get("camera", {})
    if not (1.01 <= cam.get("zoom_to", 0) / max(cam.get("zoom_from", 1), EPS) <= 1.05):
        err("zoom caméra hors 1–5 % par scène")

    delays: list[int] = []
    for e in t.get("elements", []):
        eid = e.get("id", "?")
        if e.get("kind") not in {"text", "shape"}:
            err(f"élément {eid} : kind {e.get('kind')!r} (texte/forme uniquement)")
        if "prop" in e and e["prop"] not in props:
            err(f"élément {eid} : prop inconnue {e['prop']!r}")
        if e.get("kind") == "text":
            size = e.get("style", {}).get("font_size_px_1080", 0)
            if size < 40:
                err(f"élément {eid} : texte {size}px < 40px (lisibilité téléphone)")
            color = e.get("style", {}).get("color")
            if color not in tokens:
                err(f"élément {eid} : couleur {color!r} absente des tokens")
        anim = e.get("animation", {})
        enter = anim.get("enter", {})
        if enter.get("easing") != "spring":
            err(f"élément {eid} : entrée non-ressort (animation linéaire interdite)")
        spring = enter.get("spring", {})
        if not (8 <= spring.get("damping", 0) <= 13):
            err(f"élément {eid} : damping {spring.get('damping')} hors 8–13 (vidéo)")
        if not (160 <= spring.get("stiffness", 0) <= 220):
            err(f"élément {eid} : stiffness {spring.get('stiffness')} hors 160–220")
        if not e.get("decorative_bleed"):
            delays.append(enter.get("delay_frames", 0))
            frm = enter.get("from", {})
            if frm.get("translate_y_px", 0) < 40 and frm.get("scale", 1) > 0.6:
                err(f"élément {eid} : amplitude d'entrée trop faible")
        layouts = e.get("layouts", {})
        if set(layouts) != FORMATS:
            err(f"élément {eid} : layouts incomplets {sorted(layouts)}")
            continue
        for fmt, box in layouts.items():
            if not all(0 <= box[k] <= 1 for k in ("x", "y", "w", "h")):
                err(f"élément {eid}/{fmt} : coordonnées hors 0–1")
            if e.get("decorative_bleed"):
                continue
            zone = formats[fmt]["safe_zone"]
            if not _inside(box, zone):
                err(f"élément {eid}/{fmt} hors zone sûre : {box} ⊄ {zone}")
            for avoid in formats[fmt].get("avoid_zones", []):
                if _intersects(box, avoid):
                    err(f"élément {eid}/{fmt} chevauche {avoid['name']}")
    if len(set(delays)) < 3:
        err("entrées insuffisamment décalées (stagger < 3 délais distincts)")
    if t.get("reduced_motion", {}).get("mode") != "fade-only":
        err("reduced_motion fade-only manquant")
    return errs


def validate_dir(folder: Path) -> list[str]:
    errs: list[str] = []
    index_path = folder / "index.json"
    if not index_path.exists():
        return ["index.json manquant"]
    index = json.loads(index_path.read_text(encoding="utf-8"))
    entries = index.get("templates", [])
    if len(entries) != 6:
        errs.append(f"index : {len(entries)} templates, 6 attendus")
    counts: dict[str, int] = {}
    seen_ids: set[str] = set()
    indexed_files = set()
    for entry in entries:
        indexed_files.add(entry["file"])
        path = folder / entry["file"]
        if not path.exists():
            errs.append(f"index : fichier manquant {entry['file']}")
            continue
        raw = path.read_text(encoding="utf-8")
        try:
            t = json.loads(raw)
        except json.JSONDecodeError as exc:
            errs.append(f"{entry['file']} : JSON invalide ({exc})")
            continue
        if t.get("id") != entry["id"] or path.name != f"{t.get('id')}.json":
            errs.append(f"{entry['file']} : id incohérent avec l'index/nom de fichier")
        if t.get("category") != entry["category"]:
            errs.append(f"{entry['file']} : catégorie incohérente avec l'index")
        if t["id"] in seen_ids:
            errs.append(f"id en double : {t['id']}")
        seen_ids.add(t["id"])
        counts[t.get("category")] = counts.get(t.get("category"), 0) + 1
        errs.extend(validate_template(t, raw))
    if counts != CATEGORIES:
        errs.append(f"répartition catégories {counts}, attendue {CATEGORIES}")
    orphans = {p.name for p in folder.glob("*.json")} - indexed_files - {"index.json", "schema.json"}
    if orphans:
        errs.append(f"fichiers JSON non indexés : {sorted(orphans)}")
    return errs


def main(argv: list[str]) -> int:
    folder = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent
    errs = validate_dir(folder)
    if errs:
        print(f"ÉCHEC — {len(errs)} problème(s) dans {folder} :")
        for e in errs:
            print(f"  - {e}")
        return 1
    print(f"OK — 6 templates valides dans {folder} "
          "(2 titres, 2 lower-thirds, 2 outros ; zones sûres 16:9/9:16/1:1 ; "
          "palette bleu royal ; aucun asset tiers)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
