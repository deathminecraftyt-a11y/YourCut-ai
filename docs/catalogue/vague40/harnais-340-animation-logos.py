#!/usr/bin/env python3
"""Vague 40, candidate 340 — animation de logos, voie IA complète.

Asset logo alpha RÉEL : ``assets/logo/yourcut-logo-blanc.svg`` du
dépôt (Y Nova Cut blanc transparent, créé pour YourCut, licence du
dépôt — aucun asset tiers, aucun motif procédural présenté comme
logo). Import par ``yourcut.asset_import`` (dépôt confiné + approbation),
clip image, keyframes opacity 0->1 + scale 0,5->1 + x -0,1->0 en
``ease_out`` posées par ``yourcut.keyframe_set`` (plan approuvé, hash
exact, CLI locale = même serveur que le MCP), rendu
``yourcut.render_create``. Delta dispatch nul, aucun outil
``yourcut.animation.logo`` inventé (le preset ``logo_reveal`` de
l'agent 039 reste un planificateur non branché ; la ligne 340 devra
être repointée vers ``yourcut.keyframe_set`` par l'intégrateur).

Preuve discriminante vs 337/338 : la forme alpha de l'asset est
mesurée dans le rendu (taux de remplissage de la bbox << 1, coins de
bbox sombres = transparence réelle, pas un rectangle), et la
révélation suit les keyframes choisies par le harnais à 5 instants.
Contrôle no-op : même logo sans keyframes, mesures constantes.
Négatifs : keyframes hors bornes / interpolation inconnue refusées
dès ``plan_preview`` ; dépôt d'un format non supporté et d'un SVG
avec script refusés à l'import. Asset sans alpha : sondé et rapporté
tel quel (voir ``sans_alpha`` dans la sortie) — aucun refus inventé.

Limite honnête mesurée dans le code : le rendu local refuse les clips
vidéo superposés (« composition multi-pistes non modélisée »,
jobs_render._plan_segments) — ce harnais prouve le reveal plein cadre
(outro), pas l'overlay sur fond vidéo, qui reste à brancher.

Promotion/comptage matrice : bloqués (D1 555/1323 décidé par Nlox,
promotion après déploiement prouvé + retest Claude) — ce harnais
produit la preuve locale, il ne promeut et ne compte rien.

Usage :
  python3 docs/catalogue/vague40/harnais-340-animation-logos.py \
      --out docs/catalogue/vague40/preuves-340.json \
      --storyboard /tmp/storyboard-340.png
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    "harnais83", REPO / "docs/catalogue/vague2/agent-06-harnais-preuves-83.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
Harnais = mod.Harnais

W = H = 320
FPS = 10
INSTANTS = [(0, 0.0), (5, 0.5), (10, 1.0), (15, 1.5), (19, 1.9)]
LOGO = REPO / "assets/logo/yourcut-logo-blanc.svg"


def ease_out(u: float) -> float:
    return 1.0 - (1.0 - u) * (1.0 - u)


def ff(*argv, timeout=300):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *argv],
                   check=True, capture_output=True, timeout=timeout)


def mesure(frame: bytes) -> dict:
    """Masque clair (>30) : centroïde, aire, bbox, remplissage, lum."""
    xs = ys = count = 0
    reds = []
    minx, miny, maxx, maxy = W, H, -1, -1
    for i in range(0, len(frame), 3):
        if frame[i] > 30:
            px = i // 3
            x, y = px % W, px // W
            xs += x
            ys += y
            reds.append(frame[i])
            count += 1
            minx, maxx = min(minx, x), max(maxx, x)
            miny, maxy = min(miny, y), max(maxy, y)
    if not count:
        return {"cx": None, "cy": None, "aire": 0, "bbox": None,
                "remplissage": None, "luminance_p75": 0,
                "coins_bbox_sombres": None}
    reds.sort()
    bw, bh = maxx - minx + 1, maxy - miny + 1

    def lum(x, y):
        return frame[(y * W + x) * 3]

    coins = [lum(minx, miny), lum(maxx, miny),
             lum(minx, maxy), lum(maxx, maxy)]
    return {"cx": round(xs / count, 1), "cy": round(ys / count, 1),
            "aire": count, "bbox": [minx, miny, maxx, maxy],
            "remplissage": round(count / (bw * bh), 3),
            "luminance_p75": reds[3 * count // 4],
            "coins_bbox_sombres": sum(1 for c in coins if c <= 30)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--storyboard", default="")
    ap.add_argument("--keep", action="store_true")
    opts = ap.parse_args()
    debut = time.time()
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague40-340-"))
    h = Harnais(root)

    def approve_robuste(ident):
        show = h.cli("approve", "show", "--", ident)
        m = re.search(r"hash exact\s+:\s+(sha256:[0-9a-f]{64})", show.stdout)
        if show.returncode != 0 or not m:
            return False, (show.stdout + show.stderr)[:400]
        done = h.cli("approve", "approve", "--hash", m.group(1), "--", ident)
        return done.returncode == 0, (done.stdout + done.stderr)[:400]

    h.approve = approve_robuste

    def creer_projet(nom):
        args = {"name": nom, "width": W, "height": H, "fps_num": FPS,
                "fps_den": 1, "language": "fr", "expected_revision": 0,
                "idempotency_key": f"vague40-340-{nom}"}
        code, payload = h.call("project_create", args)
        err = payload.get("error") or {}
        if code == 1 and err.get("code") == "approval_required":
            ok, detail = h.approve(err["approval_request_id"])
            assert ok, detail
            code, payload = h.call(
                "project_create",
                {**args, "approval_request_id": err["approval_request_id"]})
        assert code == 0, payload
        return payload["project_id"]

    compteur = [0]

    def plan(tool, args, ops):
        compteur[0] += 1
        revision = h.rev()
        code_p, preview = h.call("plan_preview", {
            "project_id": h.project_id, "expected_revision": revision,
            "operations": ops, "summary_fr": f"vague40 340 {tool}"})
        if code_p != 0 or not preview.get("plan_id"):
            return 1, preview
        ok, detail = h.approve(preview["plan_id"])
        if not ok:
            return 1, {"error": {"code": "approbation_echouee",
                                 "message": detail}}
        full = {**args, "project_id": h.project_id,
                "plan_id": preview["plan_id"],
                "plan_hash": preview["plan_hash"],
                "expected_revision": revision,
                "idempotency_key": f"vague40-340-{tool}-{compteur[0]}"}
        return h.call(tool, full)

    assert LOGO.is_file(), LOGO
    logo_sha = hashlib.sha256(LOGO.read_bytes()).hexdigest()
    h.project_id = creer_projet("Vague40 340 animation logos")

    # Négatifs d'import (dépôt confiné, avant toute approbation).
    mauvais_txt = root / "pas-un-logo.txt"
    mauvais_txt.write_text("texte, pas un logo\n", encoding="utf-8")
    svg_script = root / "logo-script.svg"
    svg_script.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
        "<script>alert(1)</script>"
        '<rect width="10" height="10" fill="#fff"/></svg>\n',
        encoding="utf-8")
    # Asset sans canal alpha (PNG opaque généré par le harnais pour le
    # sondage uniquement, jamais présenté comme logo).
    opaque = root / "opaque.png"
    ff("-f", "lavfi", "-i", "color=c=white:s=64x64", "-frames:v", "1",
       str(opaque))
    depots = {}
    for nom, chemin in (("format_non_supporte", mauvais_txt),
                        ("svg_avec_script", svg_script),
                        ("png_sans_alpha", opaque)):
        proc = h.cli("--json", "import", "deposit", str(chemin),
                     "--project-id", h.project_id)
        depots[nom] = {"code_retour": proc.returncode,
                       "refuse": proc.returncode != 0,
                       "sortie": (proc.stdout + proc.stderr)[:300]}
        print("depot", nom, proc.returncode, flush=True)

    logo_id = h.import_asset(LOGO)
    ops = [{"op": "clip.add", "params": {
                "clip_id": f"clip_{i}", "track_id": "V1",
                "asset_id": logo_id, "start_ms": (i - 1) * 2000,
                "duration_ms": 2000}} for i in (1, 2)]
    code, payload = plan("timeline_apply_operations",
                         {"operations": ops}, ops)
    assert code == 0, payload
    ops = [{"op": "effect.add", "params": {
        "effect_id": "fx_340", "clip_id": "clip_2",
        "effect_kind": "zoom", "intensity": 0.0}}]
    code, payload = plan("timeline_apply_operations",
                         {"operations": ops}, ops)
    assert code == 0, payload

    # Négatifs keyframes : refusés dès plan_preview.
    negatifs = [
        {"property": "opacity", "value": 1.5},
        {"property": "scale", "value": 0},
        {"property": "x", "value": 2.5},
        {"property": "opacity", "value": 0.5, "interpolation": "spring"},
    ]
    refuses = 0
    for neg in negatifs:
        params = {"effect_id": "fx_340", "clip_id": "clip_2",
                  "at_ms": 0, "interpolation": "ease_out", **neg}
        code_p, preview = h.call("plan_preview", {
            "project_id": h.project_id, "expected_revision": h.rev(),
            "operations": [{"op": "keyframe.set", "params": params}],
            "summary_fr": "vague40 340 negatif"})
        if code_p != 0 or not preview.get("plan_id"):
            refuses += 1
        print("negatif", neg, "code", code_p, flush=True)

    # Reveal : opacity 0->1, scale 0,5->1, x -0,1->0, ease_out.
    poses = [("opacity", 0, 0.0), ("opacity", 2000, 1.0),
             ("scale", 0, 0.5), ("scale", 2000, 1.0),
             ("x", 0, -0.1), ("x", 2000, 0.0)]
    for prop, at_ms, value in poses:
        args = {"effect_id": "fx_340", "clip_id": "clip_2",
                "property": prop, "at_ms": at_ms, "value": value,
                "interpolation": "ease_out"}
        code, payload = plan(
            "keyframe_set", args,
            [{"op": "keyframe.set", "params": args}])
        assert code == 0, (args, payload)
        print("keyframe_set", prop, at_ms, value, "ok", flush=True)

    code, payload = h.write_action("render_create", {
        "preset_id": "yourcut-apercu-rapide", "width": W, "height": H,
        "fps_num": FPS, "fps_den": 1, "include_before_after": False},
        wait=300, counted=False)
    assert code == 0, payload
    art = ((payload.get("result") or {}).get("artifact")
           or payload.get("artifact") or {})
    rid = art.get("artifact_id") or art.get("render_id")
    rendu = next((c for c in sorted(root.glob(f"*.yourcut/exports/{rid}.*"))
                  if c.suffix in (".mp4", ".mov", ".webm", ".mkv")), None)
    assert rendu is not None, payload

    if opts.storyboard:
        entrees = []
        for _i, t in INSTANTS:
            entrees += ["-ss", str(2 + t), "-i", str(rendu)]
        ff(*entrees, "-filter_complex",
           "".join(f"[{i}:v]scale=160:160[s{i}];" for i in range(5))
           + "".join(f"[s{i}]" for i in range(5))
           + "hstack=inputs=5", "-frames:v", "1", opts.storyboard)

    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(rendu),
         "-vf", f"scale={W}:{H},format=rgb24", "-f", "rawvideo", "-"],
        check=True, capture_output=True, timeout=120)
    size = W * H * 3
    frames = [proc.stdout[i * size:(i + 1) * size]
              for i in range(len(proc.stdout) // size)]
    assert len(frames) >= 39, len(frames)
    noop = [mesure(frames[i]) for i, _t in INSTANTS]
    anime = [mesure(frames[20 + i]) for i, _t in INSTANTS]

    controles = {}
    controles["noop_constant"] = bool(
        noop[0]["aire"] > 1000
        and all(abs(m["aire"] - noop[0]["aire"]) <= 0.02 * noop[0]["aire"]
                and abs(m["cx"] - noop[0]["cx"]) <= 2
                and m["luminance_p75"] > 240 for m in noop))
    # Forme alpha réelle : remplissage bbox très inférieur à un
    # rectangle plein (~1) et coins de bbox sombres (transparence).
    controles["forme_alpha_pas_rectangle"] = bool(
        noop[0]["remplissage"] is not None
        and noop[0]["remplissage"] < 0.65
        and noop[0]["coins_bbox_sombres"] >= 3)
    # Reveal : invisible au départ, aire + luminance croissantes,
    # arrivée proche du no-op (scale 1, opacity 1, x 0).
    controles["reveal_opacity_scale_5_instants"] = bool(
        anime[0]["aire"] <= 0.02 * noop[0]["aire"]
        and anime[1]["aire"] > anime[0]["aire"]
        and anime[2]["aire"] > anime[1]["aire"]
        and anime[-1]["aire"] >= 0.85 * noop[0]["aire"]
        and anime[-1]["luminance_p75"] > 240
        and anime[1]["luminance_p75"] < anime[-1]["luminance_p75"])
    controles["reveal_position_x_converge"] = bool(
        anime[1]["cx"] is not None and anime[-1]["cx"] is not None
        and anime[1]["cx"] < anime[-1]["cx"] - 3
        and abs(anime[-1]["cx"] - noop[0]["cx"]) <= 6)
    # Easing mesuré sur la luminance (opacity ease_out) à u=0,25 :
    # attendu ~0,44, linéaire 0,25 exclu.
    p_infere = anime[1]["luminance_p75"] / 255.0
    controles["easing_ease_out_pas_lineaire"] = 0.32 < p_infere < 0.58
    controles["negatifs_keyframes_refuses"] = refuses == len(negatifs)
    controles["depots_invalides_refuses"] = bool(
        depots["format_non_supporte"]["refuse"]
        and depots["svg_avec_script"]["refuse"])

    resultat = {
        "date": "2026-12-23", "vague": 40, "candidate": 340,
        "ligne": "Animation de logos",
        "outil": "yourcut.keyframe_set",
        "delta_dispatch": 0,
        "asset": {"chemin_depot": "assets/logo/yourcut-logo-blanc.svg",
                  "sha256": logo_sha,
                  "licence": "logo propre YourCut, licence du dépôt, "
                             "aucun tiers"},
        "branchement": "reveal opacity+scale+x ease_out sur asset logo "
                       "alpha réel, rendu local keyframe_render, "
                       "sans geq, plein cadre (overlay multi-pistes "
                       "non modélisé au rendu local, refus explicite)",
        "preuve_locale": all(controles.values()),
        "promotion_matrice": "bloquée : D1 555/1323 décidé, promotion "
                             "après déploiement + retest Claude",
        "controles": controles,
        "negatifs_keyframes_refuses": f"{refuses}/{len(negatifs)}",
        "depots": depots,
        "sans_alpha": ("refusé au dépôt" if depots["png_sans_alpha"]["refuse"]
                       else "accepté au dépôt (image normale) : aucun "
                            "garde-fou alpha spécifique logo n'existe, "
                            "à brancher avec l'overlay si Nlox le veut"),
        "progression_inferee_u_0_25": round(p_infere, 3),
        "noop": noop, "anime": anime,
        "duree_s": round(time.time() - debut, 1),
        "racine": str(root) if opts.keep else "temporaire supprimée",
    }
    print(json.dumps(resultat, ensure_ascii=False, indent=2))
    if opts.out:
        Path(opts.out).write_text(
            json.dumps(resultat, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
    ok = resultat["preuve_locale"]
    print("VAGUE40-340", "OK" if ok else "ECHEC", controles)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
