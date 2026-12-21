#!/usr/bin/env python3
"""Catalogue UI des templates Quantum Effets — généré, jamais maintenu à la main.

Source unique : ``index.json`` + les 6 JSON de ce dossier (validés par
``validate_templates.py`` avant toute émission, échec fermé). Sortie :
``yourcut/web/templates-catalogue.json``, consommée par la vue Modèles de
la PWA (aperçu miniature dessiné depuis les éléments réels, props
éditables, formats, durée, ressorts). Aucun asset tiers, aucune URL :
formes et typographie uniquement, comme les templates eux-mêmes.

Usage :
    python3 catalogue.py            # régénère le catalogue web
    python3 catalogue.py --check    # échoue si le catalogue a dérivé
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WEB_CATALOGUE = HERE.parent / "web" / "templates-catalogue.json"

sys.path.insert(0, str(HERE))
from validate_templates import validate_dir  # noqa: E402

CATEGORY_FR = {"title": "Titre", "lower-third": "Lower-third", "outro": "Outro"}
FORMAT_FR = {
    "landscape_16_9": "16:9",
    "portrait_9_16": "9:16",
    "square_1_1": "1:1",
}
PREVIEW_FORMAT = "landscape_16_9"


class CatalogueError(ValueError):
    """Templates invalides ou catalogue incohérent : rien n'est émis."""


def _preview_element(element: dict, tokens: dict, defaults: dict) -> dict | None:
    style = element.get("style", {})
    out: dict = {
        "id": element["id"],
        "kind": element["kind"],
        "role": element.get("role", ""),
        "box": element["layouts"][PREVIEW_FORMAT],
    }
    if element["kind"] == "text":
        text = defaults.get(element.get("prop", ""), element.get("fixed_text", ""))
        if not text:
            return None  # texte sans prop ni fixed_text : rien à montrer
        out.update(
            text=text,
            color=tokens.get(style.get("color", ""), "#F8FAFC"),
            font_weight=style.get("font_weight", 500),
            font_size_px_1080=style.get("font_size_px_1080", 40),
            align=style.get("align", "left"),
            uppercase=bool(style.get("uppercase", False)),
        )
    else:
        out.update(
            fill=tokens.get(style.get("fill", ""), "transparent"),
            gradient_to=tokens.get(style.get("gradient_to", "")),
            border=tokens.get(style.get("border", "")),
            radius_px=style.get("radius_px", 0),
        )
    return out


def _motion_summary(template: dict) -> dict:
    springs, delays = [], []
    for element in template["elements"]:
        enter = element.get("animation", {}).get("enter", {})
        if enter.get("easing") != "spring" or "spring" not in enter:
            raise CatalogueError(
                f"{template['id']}/{element['id']} : entrée non-ressort refusée")
        springs.append(enter["spring"])
        delays.append(enter.get("delay_frames", 0))
    return {
        "entrance": "spring",
        "damping": [min(s["damping"] for s in springs),
                    max(s["damping"] for s in springs)],
        "stiffness": [min(s["stiffness"] for s in springs),
                      max(s["stiffness"] for s in springs)],
        "stagger_delays_frames": sorted(set(delays)),
    }


def build_catalogue(folder: Path = HERE) -> dict:
    errors = validate_dir(folder)
    if errors:
        raise CatalogueError("templates invalides : " + "; ".join(errors))
    index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    entries = []
    for ref in index["templates"]:
        template = json.loads((folder / ref["file"]).read_text(encoding="utf-8"))
        if template["id"] != ref["id"] or template["category"] != ref["category"]:
            raise CatalogueError(f"index incohérent pour {ref['id']}")
        tokens = template["theme"]["tokens"]
        defaults = {p["name"]: p["default"] for p in template["props"]}
        preview = [e for e in (_preview_element(el, tokens, defaults)
                               for el in template["elements"]) if e]
        duration = template["duration_frames_at_30fps"]
        entries.append({
            "id": template["id"],
            "name_fr": template["name_fr"],
            "category": template["category"],
            "category_fr": CATEGORY_FR[template["category"]],
            "description_fr": template.get("description_fr", ""),
            "version": template["version"],
            "source_file": ref["file"],
            "duration_frames_at_30fps": duration,
            "duration_s_default": round(duration["default"] / 30, 2),
            "fps_supported": template["fps_supported"],
            "formats": [
                {"id": fid, "label_fr": FORMAT_FR[fid],
                 "canvas_px": template["formats"][fid]["canvas_px"]}
                for fid in FORMAT_FR
            ],
            "props": template["props"],
            "motion": _motion_summary(template),
            "preview": {"format": PREVIEW_FORMAT, "elements": preview},
            "external_assets": False,
        })
    return {
        "schema": "yourcut.templates-catalogue/1",
        "generated_from": "yourcut/templates/index.json + templates JSON "
                          "(catalogue.py, ne pas éditer à la main)",
        "name_fr": index.get("name_fr", "Templates motion Quantum"),
        "templates": entries,
    }


def render(catalogue: dict) -> str:
    return json.dumps(catalogue, ensure_ascii=False, indent=2,
                      sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="échoue si le catalogue web a dérivé de la source")
    parser.add_argument("--output", type=Path, default=WEB_CATALOGUE)
    args = parser.parse_args(argv)
    try:
        text = render(build_catalogue())
    except CatalogueError as exc:
        print(f"ÉCHEC catalogue : {exc}")
        return 1
    if args.check:
        current = args.output.read_text(encoding="utf-8") \
            if args.output.is_file() else ""
        if current != text:
            print("ÉCHEC catalogue : dérive détectée, relancer catalogue.py")
            return 1
        print("OK catalogue à jour (6 templates Quantum Effets)")
        return 0
    args.output.write_text(text, encoding="utf-8")
    print(f"OK catalogue écrit : {args.output} (6 templates)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
