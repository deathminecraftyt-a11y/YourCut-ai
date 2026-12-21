"""Pure logic for catalogue 757-765 (3D simulation / tracking / compositing).

No engine is claimed here: this validates bounded job specs, scores camera
tracks, detects AABB collisions, guards external-scene imports, checks the
captions safe zone against projected/composited overlays, and diagnoses
failures root-cause style (hypotheses eliminated cheapest-first, never a
downstream symptom fix). Execution would go through the existing separate-
process Blender engine (allowlisted templates only) or a future tracker.
"""
import math
from dataclasses import dataclass

FEATURES = {
    757: ("cloth_sim", "yourcut.sim3d_cloth"),
    758: ("hair_sim", "yourcut.sim3d_hair"),
    759: ("collision_sim", "yourcut.sim3d_collisions"),
    760: ("camera_track", "yourcut.track_camera"),
    761: ("scene_reconstruct", "yourcut.reconstruct_scene"),
    762: ("texture_projection", "yourcut.project_texture"),
    763: ("video_projection", "yourcut.project_video"),
    764: ("compositing_3d", "yourcut.composite_3d"),
    765: ("scene_import", "yourcut.import_scene"),
}
SAFE_SCENE_EXT = {".gltf", ".glb", ".usd", ".usda", ".obj", ".fbx"}
# .blend is deliberately excluded: it can carry scripts/drivers; the Blender
# engine bans .blend references and runs with --disable-autoexec.
BANNED_EXT = {".blend", ".py", ".exe", ".sh", ".dll", ".so"}


class SpecError(ValueError):
    pass


def _num(v, lo, hi, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise SpecError(f"{name}: nombre fini requis")
    if not lo <= v <= hi:
        raise SpecError(f"{name}: hors bornes [{lo},{hi}]")
    return float(v)


def validate_sim(feature_id, *, frames, substeps=10, gravity=-9.81,
                 stiffness=0.5, damping=0.1, particles=1000):
    if feature_id not in (757, 758, 759):
        raise SpecError("feature sim inconnue")
    if not isinstance(frames, int) or not 1 <= frames <= 3600:
        raise SpecError("frames: 1..3600")
    if not isinstance(substeps, int) or not 1 <= substeps <= 100:
        raise SpecError("substeps: 1..100")
    if not isinstance(particles, int) or not 1 <= particles <= 200_000:
        raise SpecError("particles: 1..200000 (budget memoire)")
    return {"kind": FEATURES[feature_id][0], "frames": frames,
            "substeps": substeps, "gravity": _num(gravity, -30, 30, "gravity"),
            "stiffness": _num(stiffness, 0, 1, "stiffness"),
            "damping": _num(damping, 0, 1, "damping"),
            "particles": particles,
            # Root-cause guard: instability is usually substeps/stiffness,
            # not the renderer; surface the cheapest hypothesis first.
            "stability_risk": "eleve" if stiffness > 0.9 and substeps < 10 else "normal"}


@dataclass(frozen=True)
class AABB:
    lo: tuple
    hi: tuple

    def __post_init__(self):
        if len(self.lo) != 3 or len(self.hi) != 3 or any(a > b for a, b in zip(self.lo, self.hi)):
            raise SpecError("AABB invalide (lo<=hi, 3 axes)")


def aabb_collisions(boxes):
    """Pairs (i,j) whose AABBs overlap on all axes (touching = collision)."""
    out = []
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            if all(a.lo[k] <= b.hi[k] and b.lo[k] <= a.hi[k] for k in range(3)):
                out.append((i, j))
    return out


def camera_track_quality(reprojection_errors_px, tracked_ratio):
    """760: accept only a track good enough to composite against."""
    if not reprojection_errors_px:
        raise SpecError("aucun point de suivi")
    errs = sorted(_num(e, 0, 1000, "erreur") for e in reprojection_errors_px)
    median = errs[len(errs) // 2]
    ratio = _num(tracked_ratio, 0, 1, "tracked_ratio")
    verdict = "accepte" if median <= 1.0 and ratio >= 0.8 else \
        "a_revoir" if median <= 3.0 and ratio >= 0.5 else "rejete"
    return {"median_px": median, "tracked_ratio": ratio, "verdict": verdict,
            "next": None if verdict == "accepte" else
            "cause racine probable: points flous/occlusions, pas le compositing"}


def validate_projection(feature_id, *, uv, opacity=1.0, blend="normal"):
    if feature_id not in (762, 763):
        raise SpecError("feature projection inconnue")
    if len(uv) != 4 or any(len(p) != 2 for p in uv):
        raise SpecError("uv: 4 coins (u,v) requis")
    pts = [(_num(u, -0.5, 1.5, "u"), _num(v, -0.5, 1.5, "v")) for u, v in uv]
    area2 = abs(sum(pts[i][0] * pts[(i + 1) % 4][1] - pts[(i + 1) % 4][0] * pts[i][1]
                    for i in range(4)))
    if area2 < 1e-6:
        raise SpecError("uv degenere (aire nulle): projection invisible")
    if blend not in ("normal", "multiply", "screen", "overlay"):
        raise SpecError("blend inconnu")
    return {"kind": FEATURES[feature_id][0], "uv": pts,
            "opacity": _num(opacity, 0, 1, "opacity"), "blend": blend}


def validate_compositing(layers):
    """764: layers back-to-front; each needs alpha handling declared."""
    if not layers:
        raise SpecError("aucune couche")
    seen = set()
    for lay in layers:
        name = lay.get("name")
        if not name or name in seen:
            raise SpecError("nom de couche manquant/duplique")
        seen.add(name)
        if lay.get("alpha") not in ("premultiplied", "straight", "none"):
            raise SpecError(f"{name}: alpha non declare (cause racine des franges)")
        _num(lay.get("opacity", 1.0), 0, 1, "opacity")
    return {"layers": [l["name"] for l in layers], "count": len(layers)}


def validate_scene_import(filename, *, size_bytes, has_scripts=False):
    """765: external scenes are untrusted input, never executed."""
    name = str(filename).replace("\\", "/")
    if "/" in name or ".." in name or name.startswith("."):
        raise SpecError("chemin refuse: nom de fichier seul, sans traversee")
    ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext in BANNED_EXT or has_scripts:
        raise SpecError("scene executable/script refusee (.blend inclus)")
    if ext not in SAFE_SCENE_EXT:
        raise SpecError(f"extension non allowlistee: {ext or '(aucune)'}")
    if not isinstance(size_bytes, int) or not 1 <= size_bytes <= 500_000_000:
        raise SpecError("taille: 1..500 Mo")
    return {"filename": name, "ext": ext, "size_bytes": size_bytes,
            "route": "moteur Blender separe, template allowliste, --disable-autoexec"}


def caption_safe_zone_ok(overlay_box):
    """Captions skill guard: a 3D/projected overlay (x0,y0,x1,y1 in 0..1,
    origin top-left) must not cover the caption band (centre ~71.5% height,
    bottom 25% is Shorts UI) nor the right 16% action rail."""
    x0, y0, x1, y1 = (_num(v, 0, 1, "coord") for v in overlay_box)
    if x0 >= x1 or y0 >= y1:
        raise SpecError("boite overlay invalide")
    covers_caption = y0 < 0.75 and y1 > 0.68 and x0 < 0.84
    covers_rail = x1 > 0.84 and y1 > 0.45
    return {"ok": not (covers_caption or covers_rail),
            "covers_caption_band": covers_caption, "covers_action_rail": covers_rail}


def diagnose(symptom):
    """Root-cause: ordered hypotheses, cheapest test first; no symptom fix."""
    table = {
        "sim_explose": ["substeps trop bas pour la rigidite",
                        "echelle scene incoherente (unites)",
                        "colliders qui se chevauchent a la frame 0"],
        "track_derives": ["points de suivi flous/occlus",
                          "distorsion objectif non calibree",
                          "rolling shutter non compense"],
        "frange_alpha": ["alpha premultiplied/straight melange",
                         "fond non transparent au rendu",
                         "despill absent"],
        "projection_deformee": ["UV degeneres ou inverses",
                                "ratio source/cible incoherent",
                                "camera de projection differente du rendu"],
    }
    if symptom not in table:
        raise SpecError(f"symptome inconnu: {symptom}")
    return {"symptom": symptom, "hypotheses_ordre_test": table[symptom],
            "regle": "reproduire, eliminer une hypothese a la fois, corriger a la racine"}
