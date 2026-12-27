"""Compositing réel multi-pistes (lot wave09, 2026-12-27).

IDs matrice visés : 319 détourage personnes, 320 détourage objets,
321 compositing multicouche, 322 précomposition, 323 compositions
imbriquées, 328 compositing par calques, 329 fusion de vidéos,
333 incrustation d'éléments 3D, 334 suivi de caméra 3D.

Ce module ne contient que les briques pures du rendu local
(jobs_render assemble le graphe FFmpeg) :

- matte personne/objet : clé chroma -> alpha + despill + feather
  d'alpha. Honnête : fond uniforme (vert/bleu/magenta) requis,
  aucun modèle SAM/segmentation (poids absents de l'environnement,
  jamais bundlés) — ce n'est pas un détourage IA sur fond réel.
- élément 3D : cube/pyramide procédural projeté en perspective
  (rotation Y animée, faces ombrées, ombre portée elliptique),
  rastérisé Pillow en séquence PNG transparente. Pas d'import
  glTF/OBJ/FBX.
- marqueur caméra : point suivi (template NCC existant) dessiné
  en séquence PNG ; le suivi est une translation 2D mesurée,
  pas un solve caméra 3D (focale/rotation non estimées).
- groupes de précomposition : clips portant ``precomp_id``
  aplatis entre eux (ordre de piste) avant compositing sur la
  base ; ``precomp_parent_id`` imbrique un groupe dans un autre
  (cycle = refus). L'opacité de groupe (effet ``precompose``)
  s'applique au résultat aplati, pas clip par clip.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

__all__ = [
    "MATTE_COLORS", "BLEND_MODES", "matte_filter_chain",
    "element_3d_frames", "camera_marker_frames",
    "precomp_groups", "track_order_key",
]

MATTE_COLORS = {"green": "0x00FF00", "blue": "0x0000FF",
                "magenta": "0xFF00FF"}
# Modes FFmpeg blend réellement branchés au rendu (329).
BLEND_MODES = ("normal", "screen", "multiply", "overlay",
               "addition")


def track_order_key(track: str) -> tuple[int, str]:
    """Ordre d'empilement : V1 (base) < V2 < V3… ; autre nom après,
    trié lexicalement (jamais un ordre inventé silencieux : les
    pistes vidéo non V<n> restent au-dessus de la base V)."""
    name = str(track or "")
    if len(name) > 1 and name[0] in "Vv" and name[1:].isdigit():
        return (int(name[1:]), name)
    return (1000, name)


def matte_filter_chain(kind: str, params: Mapping[str, Any],
                       label_suffix: str = "0") -> list[str]:
    """Chaîne FFmpeg détourage -> alpha (319 personne / 320 objet).

    Personne : despill renforcé (franges sur peau/cheveux) ;
    objet : similarité plus serrée par défaut (resolve core).
    Le feather floute le seul canal alpha (split + alphamerge),
    jamais les couleurs du sujet.
    """
    color = MATTE_COLORS[params.get("matte_color", "green")]
    similarity = float(params.get("matte_similarity", 0.3))
    blend = float(params.get("matte_blend", 0.1))
    feather = float(params.get("matte_feather", 0.0))
    despill_type = "green" if color == "0x00FF00" else "blue"
    chain = [
        "format=rgba",
        f"chromakey={color}:{similarity:.4f}:{blend:.4f}",
    ]
    if color != "0xFF00FF":  # despill FFmpeg : green/blue seulement
        mix = 0.9 if kind == "matte_person" else 0.6
        chain.append(
            f"despill=type={despill_type}:mix={mix:.2f}"
            f":expand=0.2:brightness=0.0")
    if feather > 0:
        # Un seul élément avec ';' : la chaîne appelante joint
        # par ',' — split/alphamerge exige des chaînes séparées,
        # la sortie alphamerge enchaîne sur le filtre suivant.
        sigma = max(0.1, feather * 4.0)
        s = "".join(c if c.isalnum() else "_" for c in label_suffix)
        chain.append(
            f"split=2[matte_rgb{s}][matte_a{s}];"
            f"[matte_a{s}]alphaextract,gblur=sigma={sigma:.2f}"
            f"[matte_alpha{s}];"
            f"[matte_rgb{s}][matte_alpha{s}]alphamerge")
    return chain


def _shade(hex_color: str, factor: float) -> tuple[int, int, int]:
    r = int(hex_color[1:3], 16)
    g = int(hex_color[3:5], 16)
    b = int(hex_color[5:7], 16)
    return tuple(max(0, min(255, int(round(c * factor))))
                 for c in (r, g, b))


def element_3d_frames(params: Mapping[str, Any], frames: int,
                      width: int, height: int):
    """Séquence RGBA d'un élément 3D procédural (333).

    Cube ou pyramide, rotation autour de l'axe Y (``element_turns``
    tours sur la durée du clip), projection perspective simple,
    faces triées par profondeur et ombrées selon leur normale,
    ombre portée elliptique translucide sous l'élément.
    """
    from PIL import Image, ImageDraw

    shape = params.get("element_shape", "cube")
    size = float(params.get("element_size", 0.4))
    color = params.get("element_color", "#7C4DFF")
    turns = float(params.get("element_turns", 0.5))
    cx = float(params.get("element_x", 0.5)) * width
    cy = float(params.get("element_y", 0.5)) * height
    half = size * min(width, height) / 2.0
    if shape == "pyramid":
        verts = [(-1, 1, -1), (1, 1, -1), (1, 1, 1), (-1, 1, 1),
                 (0, -1, 0)]
        faces = [(0, 1, 2, 3), (0, 4, 1), (1, 4, 2), (2, 4, 3),
                 (3, 4, 0)]
    else:  # cube
        verts = [(x, y, z) for y in (-1, 1) for z in (-1, 1)
                 for x in (-1, 1)]
        # indices : y=-1: 0(-,-) 1(+,-) 2(-,+) 3(+,+) en (x,z)
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1),
                 (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    tilt = 0.45  # inclinaison X fixe : on voit le dessus
    images = []
    for i in range(max(1, frames)):
        angle = 2 * math.pi * turns * (i / max(1, frames - 1)
                                       if frames > 1 else 0.0)
        ca, sa = math.cos(angle), math.sin(angle)
        ct, st = math.cos(tilt), math.sin(tilt)
        projected = []
        for x, y, z in verts:
            rx, rz = x * ca + z * sa, -x * sa + z * ca
            ry, rz2 = y * ct - rz * st, y * st + rz * ct
            depth = 4.0 + rz2
            scale = half * 4.0 / depth
            projected.append((cx + rx * scale, cy + ry * scale,
                              rz2))
        img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        # Ombre portée : ellipse translucide sous l'élément.
        shadow_y = cy + half * 1.25
        draw.ellipse(
            [cx - half * 0.9, shadow_y - half * 0.18,
             cx + half * 0.9, shadow_y + half * 0.18],
            fill=(0, 0, 0, 90))
        ordered = sorted(
            faces,
            key=lambda f: sum(projected[v][2] for v in f) / len(f),
            reverse=True)
        for face in ordered:
            pts = [(projected[v][0], projected[v][1]) for v in face]
            # Ombrage par profondeur moyenne de la face (avant =
            # clair, arrière = sombre) : lisible sans éclairage
            # prétendu physiquement exact.
            depth_mean = sum(projected[v][2] for v in face) / len(face)
            factor = 1.05 - 0.28 * (depth_mean + 1.4) / 2.8
            draw.polygon(pts, fill=_shade(color, factor) + (255,),
                         outline=(20, 20, 30, 255))
        images.append(img)
    return images


def camera_marker_frames(points: Sequence[tuple[float, float]],
                         frames: int, width: int, height: int,
                         opacity: float = 1.0):
    """Marqueur épinglé au point suivi (334) : anneau + croix.

    ``points`` : centres normalisés [0,1] par frame échantillonnée
    (template NCC) ; rééchantillonnés linéairement sur ``frames``.
    """
    from PIL import Image, ImageDraw

    if not points:
        raise ValueError("camera_track : aucun point suivi")
    alpha = max(0, min(255, int(round(255 * opacity))))
    radius = max(4.0, min(width, height) * 0.045)
    images = []
    for i in range(max(1, frames)):
        pos = (i / max(1, frames - 1) * (len(points) - 1)
               if frames > 1 else 0.0)
        lo = int(math.floor(pos))
        hi = min(len(points) - 1, lo + 1)
        frac = pos - lo
        x = (points[lo][0] * (1 - frac) + points[hi][0] * frac) \
            * width
        y = (points[lo][1] * (1 - frac) + points[hi][1] * frac) \
            * height
        img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.ellipse([x - radius, y - radius, x + radius,
                      y + radius],
                     outline=(255, 64, 64, alpha), width=3)
        draw.line([x - radius * 1.6, y, x + radius * 1.6, y],
                  fill=(255, 64, 64, alpha), width=2)
        draw.line([x, y - radius * 1.6, x, y + radius * 1.6],
                  fill=(255, 64, 64, alpha), width=2)
        images.append(img)
    return images


def precomp_groups(segments: Sequence[Mapping[str, Any]]) -> dict:
    """Arbre des groupes de précomposition (322/323).

    Retourne {precomp_id: {"parent": id|None, "members": [segment…],
    "children": [precomp_id…]}} pour les segments overlay portant
    ``precomp_id``. Refus (ValueError) : parents incohérents dans
    un groupe, parent inconnu, cycle d'imbrication, profondeur > 4.
    """
    groups: dict[str, dict[str, Any]] = {}
    for segment in segments:
        gid = segment.get("precomp_id")
        if not gid:
            continue
        parent = segment.get("precomp_parent_id") or None
        group = groups.setdefault(
            gid, {"parent": parent, "members": [], "children": []})
        if group["parent"] != parent:
            raise ValueError(
                f"précomposition {gid} : parents incohérents "
                f"({group['parent']!r} / {parent!r})")
        group["members"].append(segment)
    for gid, group in groups.items():
        parent = group["parent"]
        if parent is not None:
            if parent == gid:
                raise ValueError(
                    f"précomposition {gid} : parent = elle-même")
            if parent not in groups:
                raise ValueError(
                    f"précomposition {gid} : parent {parent!r} "
                    "sans clip membre (groupe inconnu)")
            groups[parent]["children"].append(gid)
    for gid in groups:  # cycle + profondeur bornée
        seen, depth, cur = set(), 0, gid
        while cur is not None:
            if cur in seen:
                raise ValueError(
                    f"précompositions imbriquées : cycle via {gid}")
            seen.add(cur)
            depth += 1
            if depth > 4:
                raise ValueError(
                    "précompositions imbriquées : profondeur > 4, "
                    "refus borné")
            cur = groups[cur]["parent"]
    return groups
