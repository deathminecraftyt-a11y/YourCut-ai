"""IA locale + bibliothèques procédurales (lot wave50-34).

Ids matrice : 654 correction couleurs auto, 655 correspondance des
plans (extension multi-références), 658 suggestions, 665
orchestration multi-agents, 670 flou d'arrière-plan, 671 flou
d'avant-plan, 675 travelling, 676 zoom optique, 689 capteurs,
696 bordures de film, 697 ratios cinéma, 698 (dés)anamorphose,
699 métadonnées caméra, 700 profils caméra, et bibliothèques
706 compositions, 708 logos, 709 formes, 710 icônes, 711 stickers,
713 illustrations, 714 textures, 715 fonds, 716 cadres, 717 masques,
718 particules, 719 bruitages (catalogue ; synthèse dans
``ai_generate_ops``), 722 polices système, 723 modèles 3D
primitifs, 724 personnages procéduraux.

Aucun nouvel outil MCP : ce module est branché derrière les outils
existants ``yourcut.color_match_apply``, ``yourcut.qa_check``,
``yourcut.thumbnail_generate``, ``yourcut.template_list``,
``yourcut.template_render_create`` et ``yourcut.audio_bounce_create``.
Tout est local, déterministe (seed), sans cloud ni asset tiers :
les éléments de bibliothèque sont dessinés procéduralement (PIL)
et étiquetés ``source=procedural`` ; les logos/stickers utilisateur
ne référencent que des assets déjà dans le bundle ; les polices
sont celles du système (aucun chemin exposé) ; les modèles 3D sont
des primitives OBJ générées, pas des modèles importés ; le flou
arrière/avant-plan sans masque fourni utilise un masque radial
procédural déclaré (pas une segmentation IA).
"""
from __future__ import annotations

import json
import math
import random
import re
import subprocess
import unicodedata
from pathlib import Path

LIBRARY_KINDS = (
    "compositions", "logos", "shapes", "icons", "stickers",
    "illustrations", "textures", "backgrounds", "frames", "masks",
    "particles", "sfx", "fonts", "models3d", "characters",
)

_CATALOG = {
    "compositions": [
        ("title-lower-third", "Titre + bandeau bas"),
        ("split-screen", "Écran partagé"),
        ("quote-card", "Carte citation"),
        ("product-hero", "Produit en avant"),
        ("custom", "Composition personnalisée (elements)"),
    ],
    "logos": [
        ("monogram", "Monogramme texte"),
        ("wordmark", "Logo texte"),
        ("badge", "Badge rond texte"),
        ("user-asset", "Logo utilisateur (asset du projet)"),
    ],
    "shapes": [
        ("circle", "Cercle"), ("ring", "Anneau"),
        ("rounded-rect", "Rectangle arrondi"),
        ("triangle", "Triangle"), ("star", "Étoile"),
        ("arrow", "Flèche"), ("hexagon", "Hexagone"),
        ("blob", "Forme organique"),
    ],
    "icons": [
        ("play", "Lecture"), ("pause", "Pause"),
        ("heart", "Cœur"), ("star", "Étoile"),
        ("check", "Validation"), ("arrow-right", "Flèche droite"),
        ("music", "Musique"), ("camera", "Caméra"),
        ("share", "Partager"), ("download", "Télécharger"),
    ],
    "stickers": [
        ("burst", "Explosion pop"), ("smiley", "Sourire"),
        ("crown", "Couronne"), ("flame", "Flamme"),
        ("sparkle", "Étincelle"),
        ("user-asset", "Sticker utilisateur (asset du projet)"),
    ],
    "illustrations": [
        ("mountain-sun", "Montagnes et soleil"),
        ("city", "Ville"), ("ocean", "Océan"),
        ("space", "Espace"), ("forest", "Forêt"),
    ],
    "textures": [
        ("grain", "Grain"), ("paper", "Papier"),
        ("marble", "Marbre"), ("grid", "Grille"),
        ("dots", "Points"), ("waves", "Vagues"),
    ],
    "backgrounds": [
        ("violet-galaxy", "Galaxie violette"),
        ("royal-blue", "Bleu royal"), ("sunset", "Coucher de soleil"),
        ("mint", "Menthe"), ("dark-studio", "Studio sombre"),
    ],
    "frames": [
        ("royal-gold", "Cadre doré royal"), ("neon", "Cadre néon"),
        ("film", "Cadre pellicule"), ("rounded", "Cadre arrondi"),
        ("polaroid", "Cadre polaroid"),
    ],
    "masks": [
        ("circle", "Masque cercle"),
        ("rounded-rect", "Masque rectangle arrondi"),
        ("arch", "Masque arche"), ("blob", "Masque organique"),
        ("gradient-linear", "Masque dégradé linéaire"),
        ("gradient-radial", "Masque dégradé radial"),
    ],
    "particles": [
        ("sparkles", "Étincelles"), ("confetti", "Confettis"),
        ("snow", "Neige"), ("embers", "Braises"),
        ("bubbles", "Bulles"),
    ],
    "sfx": [
        ("whoosh", "Whoosh"), ("pop", "Pop"), ("impact", "Impact"),
        ("riser", "Montée"), ("click", "Clic"),
        ("notification", "Notification"), ("rain", "Pluie"),
        ("wind", "Vent"), ("thunder", "Tonnerre"),
        ("beep", "Bip"), ("applause", "Applaudissements"),
        ("heartbeat", "Battement de cœur"),
    ],
    "models3d": [
        ("cube", "Cube primitif"), ("sphere", "Sphère primitive"),
        ("cone", "Cône primitif"), ("cylinder", "Cylindre primitif"),
        ("torus", "Tore primitif"),
    ],
    "characters": [
        ("robot", "Robot procédural"),
        ("astronaut", "Astronaute procédural"),
        ("cat", "Chat procédural"), ("hero", "Héros procédural"),
        ("owl", "Hibou procédural"),
    ],
}

CAMERA_EFFECTS = (
    "none", "background_blur", "foreground_blur", "travelling",
    "optical_zoom", "sensor_simulation", "film_borders",
    "cinematic_ratio", "anamorphic_desqueeze", "camera_profile",
    # Lot wave3-lot08 : 669/672/673/674/677/678/679.
    "depth_of_field", "anamorphic", "shoulder_sim",
    "handheld_sim", "digital_zoom", "drone_sim", "pov_sim",
)
CAMERA_EFFECT_MATRIX_IDS = {
    "depth_of_field": 669, "anamorphic": 672,
    "shoulder_sim": 673, "handheld_sim": 674,
    "digital_zoom": 677, "drone_sim": 678, "pov_sim": 679,
}
SENSOR_PROFILES = {
    # crop: facteur de recadrage ; noise: force 0..40 ; eq extra
    "full_frame_clean": {"crop": 1.0, "noise": 2, "saturation": 1.0,
                         "contrast": 1.0, "iso_label": "ISO 100 simulé"},
    "aps_c": {"crop": 1.5, "noise": 6, "saturation": 0.98,
              "contrast": 1.02, "iso_label": "ISO 400 simulé"},
    "micro43": {"crop": 2.0, "noise": 10, "saturation": 0.96,
                "contrast": 1.03, "iso_label": "ISO 800 simulé"},
    "smartphone_small": {"crop": 2.6, "noise": 14, "saturation": 1.08,
                         "contrast": 1.05,
                         "iso_label": "petit capteur simulé"},
    "high_iso": {"crop": 1.0, "noise": 26, "saturation": 0.9,
                 "contrast": 0.97, "iso_label": "ISO 6400 simulé"},
}
CAMERA_PROFILES = {
    "neutral_cinema": {"saturation": 0.92, "contrast": 1.04,
                       "brightness": 0.0, "noise": 3,
                       "balance": (0.0, 0.0, 0.0)},
    "warm_documentary": {"saturation": 1.05, "contrast": 1.02,
                         "brightness": 0.01, "noise": 4,
                         "balance": (0.08, 0.0, -0.08)},
    "cool_tech": {"saturation": 0.95, "contrast": 1.06,
                  "brightness": 0.0, "noise": 2,
                  "balance": (-0.06, 0.0, 0.09)},
    "vintage_film": {"saturation": 0.82, "contrast": 0.96,
                     "brightness": 0.02, "noise": 12,
                     "balance": (0.06, 0.02, -0.05)},
    "high_contrast_bw": {"saturation": 0.0, "contrast": 1.18,
                         "brightness": 0.0, "noise": 6,
                         "balance": (0.0, 0.0, 0.0)},
}
CINEMATIC_RATIOS = {"2.76": 2.76, "2.39": 2.39, "2.35": 2.35,
                    "1.85": 1.85, "1.43": 1.43, "4:3": 4 / 3,
                    "9:16": 9 / 16}
AGENT_ROLES = ("director", "editor", "colorist", "sound",
               "captions", "verification")


class AiLibraryError(Exception):
    def __init__(self, code, message_fr):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _slug(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    ascii_text = "".join(c for c in nfkd
                         if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")[:80]


# -- polices système (722) -------------------------------------------------

_FONT_CACHE = None


def system_fonts() -> list[dict]:
    """Polices réellement installées (scan borné, aucun chemin exposé
    dans le catalogue ; le chemin reste interne au rendu)."""
    global _FONT_CACHE
    if _FONT_CACHE is not None:
        return _FONT_CACHE
    found = []
    roots = [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"),
             Path.home() / ".fonts"]
    for root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if path.suffix.lower() not in (".ttf", ".otf"):
                continue
            stem = path.stem
            family = re.sub(r"[-_](Regular|Bold|Italic|Medium|Light|"
                            r"Semibold|ExtraBold|Thin|Black).*$", "",
                            stem).replace("-", " ").replace("_", " ")
            found.append({"id": _slug(stem), "family": family.strip()
                          or stem, "style_file": stem,
                          "_path": str(path)})
            if len(found) >= 3000:
                break
    # Dédoublonner par id (premier chemin gagne).
    seen, unique = set(), []
    for entry in found:
        if entry["id"] and entry["id"] not in seen:
            seen.add(entry["id"])
            unique.append(entry)
    _FONT_CACHE = unique
    return unique


def _font_by_id(item_id: str):
    for entry in system_fonts():
        if entry["id"] == item_id:
            return entry
    return None


def _default_font_path(bold=False):
    fonts = system_fonts()
    for needle in (("dejavu-sans-bold", "noto-sans-bold",
                    "liberation-sans-bold") if bold else
                   ("dejavu-sans", "noto-sans-regular", "noto-sans")):
        for entry in fonts:
            if entry["id"].startswith(needle):
                return entry["_path"]
    return fonts[0]["_path"] if fonts else None


# -- catalogue bibliothèque ------------------------------------------------

def library_catalog(kind, *, query=None, doc=None, limit=50):
    if kind not in LIBRARY_KINDS:
        raise AiLibraryError("invalid_argument",
                             f"library_kind fermé : {LIBRARY_KINDS}.")
    items = []
    if kind == "fonts":
        for entry in system_fonts():
            items.append({
                "id": entry["id"], "name_fr": entry["family"],
                "kind": kind, "source": "system_font",
                "style_file": entry["style_file"],
                "method_fr": "police installée sur l'appareil, "
                             "spécimen rendu localement",
                "insert_tool": "yourcut.template_render_create",
                "licence_fr": "police système de l'appareil, "
                              "vérifier sa licence avant usage "
                              "commercial"})
    else:
        for item_id, name in _CATALOG.get(kind, []):
            source = "procedural"
            if item_id == "user-asset":
                source = "user_asset"
            items.append({
                "id": item_id, "name_fr": name, "kind": kind,
                "source": source,
                "method_fr": ("asset déjà dans le projet (aucun "
                              "asset tiers embarqué)"
                              if source == "user_asset" else
                              "dessiné/synthétisé procéduralement "
                              "en local, seed déterministe"),
                "insert_tool": (
                    "yourcut.audio_bounce_create"
                    if kind == "sfx" else
                    "yourcut.template_render_create"),
                "licence_fr": "généré par YourCut, libre d'usage "
                              "dans vos vidéos"})
    # Entrées utilisateur persistées dans le bundle (706/708/711…).
    library = (doc or {}).get("library") \
        if isinstance(doc, dict) else None
    saved = []
    if isinstance(library, dict):
        for entry in library.get(kind) or []:
            if isinstance(entry, dict) and entry.get("id"):
                saved.append({
                    "id": entry["id"],
                    "name_fr": entry.get("name_fr") or entry["id"],
                    "kind": kind, "source": "user_saved",
                    "asset_id": entry.get("asset_id"),
                    "method_fr": "enregistré dans le bundle du "
                                 "projet (persistance relue ici)",
                    "insert_tool": "yourcut.template_render_create",
                    "licence_fr": "contenu de l'utilisateur"})
    items = saved + items
    if query:
        folded = _slug(query)
        items = [i for i in items
                 if folded in _slug(i["id"] + " " + i["name_fr"])]
    total = len(items)
    return {"kind": kind, "items": items[:limit], "total": total,
            "limit": limit, "truncated": total > limit,
            "note_fr": "Bibliothèque locale procédurale/système/"
                       "utilisateur : aucun catalogue cloud, aucun "
                       "asset tiers."}


def catalog_item_exists(kind, item_id, doc=None) -> bool:
    if kind == "fonts":
        return _font_by_id(item_id) is not None
    if item_id in {i for i, _ in _CATALOG.get(kind, [])}:
        return True
    library = (doc or {}).get("library") \
        if isinstance(doc, dict) else None
    if isinstance(library, dict):
        return any(isinstance(e, dict) and e.get("id") == item_id
                   for e in library.get(kind) or [])
    return False


def saved_entry(doc, kind, item_id):
    library = (doc or {}).get("library") \
        if isinstance(doc, dict) else None
    if isinstance(library, dict):
        for entry in library.get(kind) or []:
            if isinstance(entry, dict) and entry.get("id") == item_id:
                return entry
    return None


# -- 654 : correction automatique des couleurs ------------------------------

def auto_color_affine(before: dict, strength: float = 1.0):
    """Balance des blancs gray-world + exposition/contraste bornés.

    Cible : moyennes par canal égales (neutre) à ~118, écart-type
    moyen ~52. Gains bornés [0.6, 1.7], jamais d'invention de teinte
    au-delà de la statistique mesurée.
    """
    means = [max(1.0, float(m)) for m in before["mean_rgb"]]
    stds = [max(1.0, float(s)) for s in before["std_rgb"]]
    grey = sum(means) / 3.0
    target_mean = min(150.0, max(90.0, grey)) if grey > 40 else 110.0
    target_mean = 0.5 * target_mean + 0.5 * 118.0
    target_std = 52.0
    affine = []
    for channel in range(3):
        white = grey / means[channel]
        contrast = target_std / max(8.0, sum(stds) / 3.0)
        contrast = min(1.45, max(0.75, contrast))
        gain = min(1.7, max(0.6, white * contrast))
        # offset pour amener la moyenne corrigée vers target_mean
        offset = (target_mean - gain * means[channel]) / 255.0
        offset = min(0.25, max(-0.25, offset))
        affine.append((1.0 + (gain - 1.0) * strength,
                       offset * strength))
    neutral_before = max(means) - min(means)
    return affine, {
        "method": "gray-world (balance des blancs statistique) + "
                  "exposition/contraste bornés, LUT affine .cube",
        "target_mean_rgb": round(target_mean, 2),
        "target_std": target_std,
        "neutral_spread_before": round(neutral_before, 3),
        "unverified": ["correction statistique globale, pas un "
                       "étalonnage perceptuel ni par zone"]}


# -- 658 : suggestions d'amélioration ---------------------------------------

def improvement_suggestions(doc: dict, qa_result=None) -> dict:
    suggestions = []

    def add(code, priority, message, tool):
        suggestions.append({
            "code": code, "priority": priority,
            "message_fr": message, "tool_hint": tool,
            "requires_approval": tool not in (
                "yourcut.qa_check", "yourcut.timeline_analyze",
                "yourcut.template_list", "yourcut.asset_list")})

    timelines = [t for t in doc.get("timelines") or []
                 if isinstance(t, dict)]
    assets = [a for a in doc.get("assets") or []
              if isinstance(a, dict)]
    clips = [c for t in timelines for c in t.get("clips") or []
             if isinstance(c, dict)]
    settings = doc.get("settings") or {}
    if not timelines or not clips:
        add("timeline_empty", "high",
            "Timeline vide : ajouter des clips avant tout rendu.",
            "yourcut.plan_preview")
    if assets and not any(a.get("kind") == "audio" for a in assets):
        add("no_audio_asset", "medium",
            "Aucun asset audio : musique/voix/bruitages locaux "
            "possibles via audio_bounce_create/voice_synthesize.",
            "yourcut.audio_bounce_create")
    if not doc.get("captions"):
        add("no_captions", "medium",
            "Aucun sous-titre : générer les captions améliore "
            "accessibilité et rétention.",
            "yourcut.captions_generate")
    width, height = settings.get("width"), settings.get("height")
    if width and height and width / max(1, height) not in (16 / 9,):
        add("nonstandard_ratio", "low",
            f"Ratio projet {width}x{height} : vérifier le ratio "
            "cinéma/livraison visé (thumbnail_generate "
            "camera_effect=cinematic_ratio pour prévisualiser).",
            "yourcut.thumbnail_generate")
    # Trous/chevauchements simples par piste (ticks).
    by_track = {}
    for clip in clips:
        by_track.setdefault(str(clip.get("track", "?")), []).append(clip)
    for track, track_clips in sorted(by_track.items()):
        ordered = sorted(
            track_clips,
            key=lambda c: c.get("start_ticks") or 0)
        for prev, nxt in zip(ordered, ordered[1:]):
            prev_end = (prev.get("start_ticks") or 0) + \
                (prev.get("duration_ticks") or 0)
            nxt_start = nxt.get("start_ticks") or 0
            if nxt_start > prev_end:
                add("timeline_gap", "medium",
                    f"Espace vide sur la piste {track} entre deux "
                    "clips : vérifier s'il est voulu.",
                    "yourcut.timeline_analyze")
            elif nxt_start < prev_end:
                add("timeline_overlap", "high",
                    f"Chevauchement de clips sur la piste {track}.",
                    "yourcut.timeline_analyze")
    if isinstance(qa_result, dict):
        report = qa_result.get("report") or qa_result
        checks = report.get("checks") if isinstance(report, dict) \
            else None
        for check in checks or []:
            if isinstance(check, dict) and check.get("status") in (
                    "fail", "warn"):
                add(f"qa_{check.get('code', 'check')}",
                    "high" if check["status"] == "fail" else "medium",
                    str(check.get("message_fr")
                        or check.get("message")
                        or check.get("code")),
                    "yourcut.qa_check")
    if not suggestions:
        add("looks_clean", "low",
            "Aucun problème structurel détecté localement : "
            "prévisualiser un rendu avant export.",
            "yourcut.qa_check")
    order = {"high": 0, "medium": 1, "low": 2}
    suggestions.sort(key=lambda s: order[s["priority"]])
    return {"suggestions": suggestions, "total": len(suggestions),
            "method_fr": "règles locales sur le document projet + "
                         "rapport QA bundle (lecture seule, rien "
                         "appliqué)",
            "applied": False}


# -- 664 : agent de vérification -------------------------------------------

def agent_verification(doc: dict, qa_result=None,
                       offscreen=None) -> dict:
    """664 : rapport de vérification agrégé, lecture seule.

    Agrège le rapport QA du bundle, les sous-titres hors écran
    (bbox estimée, calculée par l'appelant) et les suggestions
    locales 658 ; verdict mesuré depuis les statuts réels des
    contrôles (fail -> bloqueur, warn -> avertissement), rien
    n'est corrigé ni appliqué ici : toute correction passe par
    un plan approuvé séparé.
    """
    timelines = [t for t in doc.get("timelines") or []
                 if isinstance(t, dict)]
    assets = [a for a in doc.get("assets") or []
              if isinstance(a, dict)]
    clips = [c for t in timelines for c in t.get("clips") or []
             if isinstance(c, dict)]
    cues = [c for track in doc.get("captions") or []
            if isinstance(track, dict)
            for c in track.get("cues") or []
            if isinstance(c, dict) and c.get("text")]
    checks = []
    if isinstance(qa_result, dict):
        report = qa_result.get("report") or qa_result
        if isinstance(report, dict):
            checks = [c for c in report.get("checks") or []
                      if isinstance(c, dict)]
    blockers, warnings = [], []
    for check in checks:
        status = check.get("status") or check.get("severity")
        entry = {"code": check.get("code"), "status": status,
                 "detail_fr": str(check.get("message_fr")
                                  or check.get("message")
                                  or check.get("detail")
                                  or check.get("code"))}
        if status == "fail":
            blockers.append(entry)
        elif status == "warn":
            warnings.append(entry)
    offscreen = offscreen or {"cues": []}
    for cue in offscreen.get("cues") or []:
        if cue.get("offscreen"):
            blockers.append({
                "code": "subtitle_offscreen", "status": "fail",
                "cue_id": cue.get("cue_id"),
                "detail_fr": "Sous-titre hors écran "
                             "(bbox estimée)."})
        elif not cue.get("safe_zone", True):
            warnings.append({
                "code": "subtitle_outside_safe_zone",
                "status": "warn", "cue_id": cue.get("cue_id"),
                "detail_fr": "Sous-titre hors safe-zone "
                             "(bbox estimée)."})
    suggestions = improvement_suggestions(doc, qa_result)
    verdict = ("fail" if blockers else
               "warn" if warnings else "pass")
    return {
        "matrix_id": 664, "verdict": verdict,
        "applied": False, "executed": False,
        "human_validation_required": bool(blockers),
        "checks_total": len(checks),
        "checks_failed": sum(
            1 for c in checks
            if (c.get("status") or c.get("severity")) == "fail"),
        "checks_warned": sum(
            1 for c in checks
            if (c.get("status") or c.get("severity")) == "warn"),
        "blockers": blockers, "warnings": warnings,
        "counts": {"assets": len(assets),
                   "timelines": len(timelines),
                   "clips": len(clips),
                   "captions_cues": len(cues)},
        "subtitle_offscreen": offscreen,
        "suggestions": suggestions["suggestions"],
        "method_fr": ("agent de vérification local : QA bundle "
                      "+ sous-titres hors écran (bbox estimée, "
                      "pas d'OCR) + suggestions 658, verdict "
                      "depuis les statuts mesurés ; lecture "
                      "seule, aucune correction appliquée, "
                      "validation humaine requise si bloqueur")}


# -- 665 : orchestration de plusieurs agents --------------------------------

def orchestrate_agents(tasks) -> dict:
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= 32:
        raise AiLibraryError(
            "invalid_argument",
            "agent_tasks : 1 à 32 tâches {task_id, role, "
            "depends_on, summary_fr} requises.")
    by_id = {}
    for task in tasks:
        if not isinstance(task, dict) \
                or set(task) - {"task_id", "role", "depends_on",
                                "summary_fr"}:
            raise AiLibraryError(
                "invalid_argument",
                "agent_tasks[] : champs fermés task_id/role/"
                "depends_on/summary_fr.")
        task_id = task.get("task_id")
        if not isinstance(task_id, str) or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}", task_id):
            raise AiLibraryError("invalid_argument",
                                 "task_id invalide.")
        if task_id in by_id:
            raise AiLibraryError("invalid_argument",
                                 f"task_id dupliqué : {task_id}.")
        if task.get("role") not in AGENT_ROLES:
            raise AiLibraryError(
                "invalid_argument",
                f"role fermé : {', '.join(AGENT_ROLES)}.")
        deps = task.get("depends_on") or []
        if not isinstance(deps, list) or len(deps) > 32 or any(
                not isinstance(d, str) for d in deps):
            raise AiLibraryError("invalid_argument",
                                 "depends_on : liste d'ids bornée.")
        summary = task.get("summary_fr") or ""
        if not isinstance(summary, str) or len(summary) > 300:
            raise AiLibraryError("invalid_argument",
                                 "summary_fr : 300 caractères max.")
        by_id[task_id] = {"task_id": task_id, "role": task["role"],
                          "depends_on": list(dict.fromkeys(deps)),
                          "summary_fr": summary}
    for task in by_id.values():
        for dep in task["depends_on"]:
            if dep not in by_id:
                raise AiLibraryError(
                    "invalid_argument",
                    f"Dépendance inconnue {dep} pour "
                    f"{task['task_id']}.")
            if dep == task["task_id"]:
                raise AiLibraryError("invalid_argument",
                                     "Auto-dépendance interdite.")
    # Tri topologique par vagues (parallélisables dans une vague).
    waves, done, remaining = [], set(), dict(by_id)
    while remaining:
        ready = sorted(tid for tid, t in remaining.items()
                       if all(d in done for d in t["depends_on"]))
        if not ready:
            raise AiLibraryError(
                "invalid_argument",
                "Cycle de dépendances entre agents : orchestration "
                "refusée, rien exécuté.")
        waves.append(ready)
        done.update(ready)
        for tid in ready:
            del remaining[tid]
    role_tools = {
        "director": "yourcut.plan_preview",
        "editor": "yourcut.plan_preview",
        "colorist": "yourcut.color_match_apply",
        "sound": "yourcut.audio_bounce_create",
        "captions": "yourcut.captions_generate",
        "verification": "yourcut.qa_check",
    }
    ordered = []
    for wave_index, wave in enumerate(waves):
        for task_id in wave:
            task = by_id[task_id]
            ordered.append({
                **task, "wave": wave_index,
                "tool_hint": role_tools[task["role"]],
                # 665 : approbation humaine par tâche d'écriture,
                # la vérification reste en lecture seule.
                "approval_required":
                    task["role"] != "verification",
                "approval_gate_fr": (
                    "lecture seule" if task["role"] == "verification"
                    else "plan + approbation humaine avant toute "
                         "écriture")})
    verification = any(t["role"] == "verification"
                       for t in ordered)
    return {"matrix_id": 665,
            "orchestration": ordered, "waves": waves,
            "total": len(ordered), "applied": False,
            "executed": False,
            "verification_included": verification,
            "warning_fr": (None if verification else
                           "Aucune tâche de vérification dans "
                           "l'orchestration : ajouter un rôle "
                           "verification en dernière vague avant "
                           "toute écriture."),
            "method_fr": "tri topologique local des rôles fermés "
                         "réalisateur/monteur/coloriste/sound/"
                         "sous-titres/vérification ; plan "
                         "seulement, aucune tâche exécutée ici"}


# -- 699 : métadonnées caméra ------------------------------------------------

_CAMERA_TAG_KEYS = {
    "make": ("make", "manufacturer", "camera_make",
             "com.apple.quicktime.make"),
    "model": ("model", "camera_model", "com.apple.quicktime.model"),
    "lens": ("lens", "lens_model", "lensmodel"),
    "iso": ("iso", "isospeedratings", "sensitivity"),
    "focal_length": ("focal_length", "focallength",
                     "focal_length_in_35mm_film"),
    "aperture": ("aperture", "fnumber", "f_number"),
    "shutter": ("shutter", "exposure_time", "exposuretime"),
    "creation_time": ("creation_time", "date_time_original",
                      "datetimeoriginal"),
    "color_space": ("color_space", "colorspace"),
    "software": ("software", "encoder"),
}


def camera_metadata(path: Path) -> dict:
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "error", "-protocol_whitelist", "file",
             "-show_format", "-show_streams", "-of", "json",
             str(path)], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AiLibraryError("engine_unavailable",
                             f"ffprobe indisponible : {exc}") from exc
    if proc.returncode != 0:
        raise AiLibraryError("media_unreadable",
                             "Métadonnées illisibles (ffprobe).")
    data = json.loads(proc.stdout or "{}")
    fmt = data.get("format") or {}
    streams = data.get("streams") or []
    video = next((s for s in streams
                  if s.get("codec_type") == "video"), {})
    tags = {}
    for source in (fmt.get("tags") or {}, video.get("tags") or {}):
        for key, value in source.items():
            tags[str(key).lower()] = str(value)[:200]
    camera = {}
    for field, keys in _CAMERA_TAG_KEYS.items():
        camera[field] = next((tags[k] for k in keys if k in tags),
                             None)
    fps = None
    rate = str(video.get("avg_frame_rate") or "")
    if "/" in rate:
        num, den = rate.split("/", 1)
        if den.isdigit() and int(den):
            fps = round(int(num) / int(den), 3)
    return {
        "camera": camera,
        "video": {"codec": video.get("codec_name"),
                  "width": video.get("width"),
                  "height": video.get("height"), "fps": fps,
                  "pix_fmt": video.get("pix_fmt"),
                  "color_primaries": video.get("color_primaries"),
                  "color_transfer": video.get("color_transfer"),
                  "color_space_stream": video.get("color_space")},
        "container": {"format": fmt.get("format_name"),
                      "duration_s": float(fmt["duration"])
                      if str(fmt.get("duration", "")).replace(
                          ".", "", 1).isdigit() else None},
        "tag_keys_present": sorted(tags),
        "unknown_fields_fr": [k for k, v in camera.items()
                              if v is None],
        "method_fr": "ffprobe local, champs fermés normalisés ; "
                     "absent = null, jamais inventé"}


# -- rendu bibliothèque PIL ---------------------------------------------------

def _hex_rgb(value, default):
    if isinstance(value, str) and re.fullmatch(
            r"#[0-9A-Fa-f]{6}", value):
        return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
    return default


def _font(size, bold=True, path=None):
    from PIL import ImageFont
    chosen = path or _default_font_path(bold)
    if chosen:
        try:
            return ImageFont.truetype(chosen, max(8, int(size)))
        except OSError:
            pass
    return ImageFont.load_default()


def _gradient(draw, w, h, top, bottom):
    for y in range(h):
        ratio = y / max(1, h - 1)
        draw.line([(0, y), (w, y)], fill=tuple(
            round(top[i] + (bottom[i] - top[i]) * ratio)
            for i in range(3)) + (255,))


def _star_points(cx, cy, r_outer, r_inner=None, points=5):
    r_inner = r_inner or r_outer * 0.45
    pts = []
    for i in range(points * 2):
        radius = r_outer if i % 2 == 0 else r_inner
        angle = -math.pi / 2 + i * math.pi / points
        pts.append((cx + radius * math.cos(angle),
                    cy + radius * math.sin(angle)))
    return pts


def _draw_shape(draw, item, box, fill):
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, h = x1 - x0, y1 - y0
    if item in ("circle", "ring"):
        draw.ellipse(box, fill=fill if item == "circle" else None,
                     outline=fill, width=max(2, int(w * 0.08)))
    elif item == "rounded-rect":
        draw.rounded_rectangle(box, radius=int(min(w, h) * 0.18),
                               fill=fill)
    elif item == "triangle":
        draw.polygon([(cx, y0), (x1, y1), (x0, y1)], fill=fill)
    elif item == "star":
        draw.polygon(_star_points(cx, cy, min(w, h) / 2), fill=fill)
    elif item == "arrow":
        draw.polygon([(x0, cy - h * 0.18), (x0 + w * 0.55, cy - h * 0.18),
                      (x0 + w * 0.55, y0), (x1, cy),
                      (x0 + w * 0.55, y1), (x0 + w * 0.55, cy + h * 0.18),
                      (x0, cy + h * 0.18)], fill=fill)
    elif item == "hexagon":
        pts = [(cx + w / 2 * math.cos(math.pi / 3 * i),
                cy + h / 2 * math.sin(math.pi / 3 * i))
               for i in range(6)]
        draw.polygon(pts, fill=fill)
    else:  # blob
        pts = []
        for i in range(40):
            angle = 2 * math.pi * i / 40
            radius = 0.42 + 0.08 * math.sin(3 * angle + 1.0)
            pts.append((cx + w * radius * math.cos(angle),
                        cy + h * radius * math.sin(angle)))
        draw.polygon(pts, fill=fill)


def _draw_icon(draw, item, box, fill):
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, h = x1 - x0, y1 - y0
    lw = max(3, int(w * 0.09))
    if item == "play":
        draw.polygon([(x0 + w * 0.25, y0 + h * 0.15),
                      (x0 + w * 0.25, y1 - h * 0.15), (x1 - w * 0.15, cy)],
                     fill=fill)
    elif item == "pause":
        draw.rectangle([x0 + w * 0.22, y0 + h * 0.15,
                        x0 + w * 0.42, y1 - h * 0.15], fill=fill)
        draw.rectangle([x0 + w * 0.58, y0 + h * 0.15,
                        x0 + w * 0.78, y1 - h * 0.15], fill=fill)
    elif item == "heart":
        draw.ellipse([x0 + w * 0.08, y0 + h * 0.12,
                      cx, y0 + h * 0.55], fill=fill)
        draw.ellipse([cx, y0 + h * 0.12, x1 - w * 0.08,
                      y0 + h * 0.55], fill=fill)
        draw.polygon([(x0 + w * 0.12, y0 + h * 0.38),
                      (x1 - w * 0.12, y0 + h * 0.38), (cx, y1)],
                     fill=fill)
    elif item == "star":
        draw.polygon(_star_points(cx, cy, min(w, h) / 2), fill=fill)
    elif item == "check":
        draw.line([(x0 + w * 0.15, cy), (cx - w * 0.05, y1 - h * 0.2),
                   (x1 - w * 0.12, y0 + h * 0.18)],
                  fill=fill, width=lw, joint="curve")
    elif item == "arrow-right":
        _draw_shape(draw, "arrow", box, fill)
    elif item == "music":
        draw.ellipse([x0 + w * 0.15, y1 - h * 0.32,
                      x0 + w * 0.45, y1 - h * 0.05], fill=fill)
        draw.rectangle([x0 + w * 0.4, y0 + h * 0.12,
                        x0 + w * 0.48, y1 - h * 0.18], fill=fill)
        draw.polygon([(x0 + w * 0.4, y0 + h * 0.12),
                      (x1 - w * 0.15, y0 + h * 0.25),
                      (x1 - w * 0.15, y0 + h * 0.45),
                      (x0 + w * 0.48, y0 + h * 0.32)], fill=fill)
    elif item == "camera":
        draw.rounded_rectangle([x0 + w * 0.08, y0 + h * 0.28,
                                x1 - w * 0.08, y1 - h * 0.15],
                               radius=int(w * 0.06), fill=fill)
        draw.ellipse([cx - w * 0.16, cy - h * 0.14,
                      cx + w * 0.16, cy + h * 0.18],
                     fill=(255, 255, 255, 255))
    elif item == "share":
        pts = [(x0 + w * 0.25, cy), (x1 - w * 0.2, y0 + h * 0.2),
               (x1 - w * 0.2, y1 - h * 0.2)]
        draw.line([pts[0], pts[1]], fill=fill, width=lw)
        draw.line([pts[0], pts[2]], fill=fill, width=lw)
        for px, py in pts:
            r = w * 0.11
            draw.ellipse([px - r, py - r, px + r, py + r], fill=fill)
    else:  # download
        draw.line([(cx, y0 + h * 0.12), (cx, y1 - h * 0.3)],
                  fill=fill, width=lw)
        draw.polygon([(cx - w * 0.18, y1 - h * 0.42),
                      (cx + w * 0.18, y1 - h * 0.42),
                      (cx, y1 - h * 0.18)], fill=fill)
        draw.line([(x0 + w * 0.18, y1 - h * 0.1),
                   (x1 - w * 0.18, y1 - h * 0.1)],
                  fill=fill, width=lw)


def _obj_mesh(item):
    """Primitive 3D OBJ générée (vertices/faces), étiquetée."""
    verts, faces = [], []
    if item == "cube":
        verts = [(-.5, -.5, -.5), (.5, -.5, -.5), (.5, .5, -.5),
                 (-.5, .5, -.5), (-.5, -.5, .5), (.5, -.5, .5),
                 (.5, .5, .5), (-.5, .5, .5)]
        faces = [(1, 2, 3, 4), (5, 8, 7, 6), (1, 5, 6, 2),
                 (2, 6, 7, 3), (3, 7, 8, 4), (4, 8, 5, 1)]
    elif item in ("sphere", "torus"):
        rings, segs = 12, 18
        for i in range(rings + 1):
            phi = math.pi * i / rings
            for j in range(segs):
                theta = 2 * math.pi * j / segs
                if item == "sphere":
                    verts.append((0.5 * math.sin(phi) * math.cos(theta),
                                  0.5 * math.cos(phi),
                                  0.5 * math.sin(phi) * math.sin(theta)))
                else:
                    u = 2 * math.pi * i / rings
                    verts.append(((0.35 + 0.15 * math.cos(u))
                                  * math.cos(theta),
                                  0.15 * math.sin(u),
                                  (0.35 + 0.15 * math.cos(u))
                                  * math.sin(theta)))
        for i in range(rings):
            for j in range(segs):
                a = i * segs + j + 1
                b = i * segs + (j + 1) % segs + 1
                c = (i + 1) * segs + (j + 1) % segs + 1
                d = (i + 1) * segs + j + 1
                faces.append((a, b, c, d))
    else:  # cone / cylinder
        segs = 24
        top_r = 0.0 if item == "cone" else 0.4
        for j in range(segs):
            theta = 2 * math.pi * j / segs
            verts.append((0.45 * math.cos(theta), -0.5,
                          0.45 * math.sin(theta)))
        for j in range(segs):
            theta = 2 * math.pi * j / segs
            verts.append((top_r * math.cos(theta), 0.5,
                          top_r * math.sin(theta)))
        for j in range(segs):
            a, b = j + 1, (j + 1) % segs + 1
            faces.append((a, b, segs + b, segs + a))
        faces.append(tuple(range(segs, 0, -1)))
        if item == "cylinder":
            faces.append(tuple(range(segs + 1, 2 * segs + 1)))
    lines = [f"# YourCut primitive procedurale {item} "
             "(genere localement, pas un modele importe)",
             f"o yourcut_{item}"]
    lines += [f"v {x:.6f} {y:.6f} {z:.6f}" for x, y, z in verts]
    lines += ["f " + " ".join(str(i) for i in face) for face in faces]
    return "\n".join(lines) + "\n", len(verts), len(faces)


def validate_composition_elements(elements):
    if elements is None:
        return []
    if not isinstance(elements, list) or len(elements) > 24:
        raise AiLibraryError("invalid_argument",
                             "composition_elements : 24 max.")
    out = []
    for i, el in enumerate(elements):
        if not isinstance(el, dict) or set(el) - {
                "kind", "text", "x", "y", "w", "h", "color"}:
            raise AiLibraryError(
                "invalid_argument",
                f"composition_elements[{i}] : champs fermés.")
        if el.get("kind") not in ("text", "shape", "icon"):
            raise AiLibraryError("invalid_argument",
                                 "element kind text|shape|icon.")
        cleaned = {"kind": el["kind"],
                   "text": str(el.get("text") or "")[:120]}
        for key, default in (("x", 0.1), ("y", 0.1), ("w", 0.8),
                             ("h", 0.2)):
            value = el.get(key, default)
            if isinstance(value, bool) or not isinstance(
                    value, (int, float)) or not 0 <= value <= 1:
                raise AiLibraryError(
                    "invalid_argument",
                    f"composition_elements[{i}].{key} : 0..1.")
            cleaned[key] = float(value)
        color = el.get("color") or "#FFFFFF"
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(color)):
            raise AiLibraryError("invalid_argument",
                                 "element color #RRGGBB.")
        cleaned["color"] = color
        out.append(cleaned)
    return out


def render_library_item(kind, item_id, produced: Path, *,
                        width=640, height=640, seed=1,
                        primary="#7C3AED", secondary="#38BDF8",
                        text="", asset_path=None,
                        placement="bottom_right", opacity=1.0,
                        composition_elements=None,
                        saved=None) -> dict:
    """Rend un élément de bibliothèque en PNG + mesures honnêtes.

    Retourne measurements ; ``extra_files`` éventuel =
    {nom: contenu_texte} (OBJ 3D, rig personnage) à publier par
    l'appelant comme artefacts supplémentaires.
    """
    from PIL import Image, ImageDraw, ImageFilter
    rng = random.Random(seed)
    w = max(64, min(1920, int(width)))
    h = max(64, min(1920, int(height)))
    c1 = _hex_rgb(primary, (124, 58, 237)) + (255,)
    c2 = _hex_rgb(secondary, (56, 189, 248)) + (255,)
    label = (text or "").strip()
    opaque = kind in ("backgrounds", "textures", "illustrations",
                      "compositions", "masks")
    image = Image.new("RGBA", (w, h),
                      (10, 12, 24, 255) if opaque else (0, 0, 0, 0))
    draw = ImageDraw.Draw(image, "RGBA")
    extra = {}
    method = "dessin procédural local PIL, seed déterministe"

    if kind == "backgrounds":
        palettes = {"violet-galaxy": ((30, 10, 70), (90, 30, 160)),
                    "royal-blue": ((5, 25, 80), (20, 90, 200)),
                    "sunset": ((80, 20, 60), (240, 120, 60)),
                    "mint": ((10, 70, 60), (120, 230, 190)),
                    "dark-studio": ((8, 8, 12), (45, 48, 60))}
        top, bottom = palettes.get(item_id, (c1[:3], c2[:3]))
        _gradient(draw, w, h, top, bottom)
        for _ in range(140 if item_id == "violet-galaxy" else 40):
            x, y, r = rng.uniform(0, w), rng.uniform(0, h), \
                rng.uniform(0.6, 2.4)
            draw.ellipse([x - r, y - r, x + r, y + r],
                         fill=(255, 255, 255, rng.randint(60, 220)))
    elif kind == "textures":
        _gradient(draw, w, h, c1[:3], c2[:3])
        if item_id == "grid":
            step = max(16, w // 16)
            for x in range(0, w, step):
                draw.line([(x, 0), (x, h)], fill=(255, 255, 255, 70))
            for y in range(0, h, step):
                draw.line([(0, y), (w, y)], fill=(255, 255, 255, 70))
        elif item_id == "dots":
            step = max(18, w // 14)
            for x in range(step // 2, w, step):
                for y in range(step // 2, h, step):
                    r = step * 0.16
                    draw.ellipse([x - r, y - r, x + r, y + r],
                                 fill=(255, 255, 255, 90))
        elif item_id == "waves":
            for row in range(12):
                pts = [(x, h * row / 12 + 12 * math.sin(
                    x / w * 6 + row)) for x in range(0, w, 8)]
                draw.line(pts, fill=(255, 255, 255, 80), width=2)
        elif item_id == "marble":
            for _ in range(26):
                pts, x, y = [], rng.uniform(0, w), 0
                while y < h:
                    pts.append((x, y))
                    x += rng.uniform(-14, 14)
                    y += h / 18
                draw.line(pts, fill=(255, 255, 255, 55), width=2)
        else:  # grain / paper
            for _ in range(9000):
                x, y = rng.uniform(0, w), rng.uniform(0, h)
                v = rng.randint(0, 255)
                draw.point((x, y), fill=(v, v, v, 70))
    elif kind == "illustrations":
        _gradient(draw, w, h, (20, 40, 110), (140, 200, 240))
        if item_id == "space":
            _gradient(draw, w, h, (5, 5, 30), (50, 20, 90))
            for _ in range(180):
                x, y = rng.uniform(0, w), rng.uniform(0, h)
                draw.point((x, y), fill=(255, 255, 255, 230))
            draw.ellipse([w * .62, h * .18, w * .86, h * .42],
                         fill=c1)
            draw.ellipse([w * .55, h * .3, w * .93, h * .38],
                         outline=c2, width=max(2, w // 80))
        elif item_id == "city":
            for i in range(9):
                bw = w / 9
                bh = h * rng.uniform(0.3, 0.75)
                draw.rectangle([i * bw + 2, h - bh, (i + 1) * bw - 2, h],
                               fill=(18, 24, 48, 255))
                for _ in range(14):
                    x = rng.uniform(i * bw + 6, (i + 1) * bw - 8)
                    y = rng.uniform(h - bh + 8, h - 10)
                    draw.rectangle([x, y, x + 4, y + 6],
                                   fill=(255, 220, 120, 255))
        elif item_id == "ocean":
            _gradient(draw, w, h, (10, 60, 130), (30, 180, 200))
            for row in range(10):
                pts = [(x, h * (0.25 + row * 0.07) + 8 * math.sin(
                    x / w * 8 + row * 1.7)) for x in range(0, w, 8)]
                draw.line(pts, fill=(255, 255, 255, 110), width=2)
            draw.ellipse([w * .72, h * .08, w * .88, h * .24],
                         fill=(255, 220, 130, 255))
        elif item_id == "forest":
            for i in range(11):
                x = w * (i + 0.5) / 11
                th = h * rng.uniform(0.45, 0.8)
                draw.polygon([(x, h - th), (x - w * .06, h),
                              (x + w * .06, h)],
                             fill=(16, 90, 50, 255))
        else:  # mountain-sun
            draw.ellipse([w * .68, h * .1, w * .86, h * .28],
                         fill=(255, 215, 110, 255))
            draw.polygon([(0, h), (w * .38, h * .35), (w * .72, h)],
                         fill=(40, 60, 110, 255))
            draw.polygon([(w * .3, h), (w * .66, h * .45), (w, h)],
                         fill=(25, 40, 85, 255))
            draw.polygon([(w * .32, h * .45), (w * .38, h * .35),
                          (w * .44, h * .45)], fill=(255, 255, 255, 255))
    elif kind == "shapes":
        _draw_shape(draw, item_id,
                    (w * .12, h * .12, w * .88, h * .88), c1)
    elif kind == "icons":
        _draw_icon(draw, item_id, (w * .15, h * .15, w * .85, h * .85),
                   c1)
    elif kind == "stickers":
        if item_id == "user-asset" and asset_path:
            method = "sticker = asset utilisateur du bundle"
        elif item_id == "smiley":
            draw.ellipse([w * .15, h * .15, w * .85, h * .85],
                         fill=(255, 205, 60, 255))
            for ex in (0.38, 0.62):
                draw.ellipse([w * (ex - .045), h * .36,
                              w * (ex + .045), h * .45],
                             fill=(30, 30, 30, 255))
            draw.arc([w * .3, h * .42, w * .7, h * .75], 15, 165,
                     fill=(30, 30, 30, 255), width=max(3, w // 60))
        elif item_id == "crown":
            draw.polygon([(w * .18, h * .72), (w * .18, h * .35),
                          (w * .38, h * .55), (w * .5, h * .25),
                          (w * .62, h * .55), (w * .82, h * .35),
                          (w * .82, h * .72)], fill=(250, 190, 40, 255))
        elif item_id == "flame":
            draw.polygon([(w * .5, h * .08), (w * .78, h * .5),
                          (w * .68, h * .85), (w * .32, h * .85),
                          (w * .22, h * .5)], fill=(245, 110, 30, 255))
            draw.polygon([(w * .5, h * .42), (w * .64, h * .66),
                          (w * .58, h * .85), (w * .42, h * .85),
                          (w * .36, h * .66)], fill=(255, 200, 60, 255))
        elif item_id == "sparkle":
            draw.polygon(_star_points(w / 2, h / 2, min(w, h) * .42,
                                      min(w, h) * .1, points=4),
                         fill=c2)
        else:  # burst
            draw.polygon(_star_points(w / 2, h / 2, min(w, h) * .46,
                                      min(w, h) * .34, points=12),
                         fill=c1)
            if label:
                font = _font(min(w, h) * .13)
                draw.text((w / 2, h / 2), label[:14], font=font,
                          fill=(255, 255, 255, 255), anchor="mm")
    elif kind == "logos":
        name = label or "YourCut"
        if item_id == "user-asset" and asset_path:
            method = "logo = asset utilisateur du bundle, aucun " \
                     "logo de marque tiers"
        elif item_id == "monogram":
            initials = "".join(p[0] for p in name.split()[:2]).upper() \
                or "Y"
            draw.ellipse([w * .2, h * .2, w * .8, h * .8], fill=c1)
            draw.text((w / 2, h / 2), initials,
                      font=_font(min(w, h) * .3),
                      fill=(255, 255, 255, 255), anchor="mm")
        elif item_id == "badge":
            draw.ellipse([w * .12, h * .12, w * .88, h * .88],
                         outline=c1, width=max(3, w // 40))
            draw.ellipse([w * .2, h * .2, w * .8, h * .8],
                         outline=c2, width=max(2, w // 70))
            draw.text((w / 2, h / 2), name[:18],
                      font=_font(min(w, h) * .11), fill=c1,
                      anchor="mm")
        else:  # wordmark
            draw.rounded_rectangle([w * .08, h * .36, w * .2, h * .64],
                                   radius=int(h * .06), fill=c1)
            draw.polygon([(w * .115, h * .43), (w * .115, h * .57),
                          (w * .17, h * .5)], fill=(255, 255, 255, 255))
            draw.text((w * .24, h / 2), name[:24],
                      font=_font(min(w, h) * .16), fill=c1,
                      anchor="lm")
    elif kind == "frames":
        lw = max(4, int(min(w, h) * 0.035))
        if item_id == "polaroid":
            draw.rectangle([0, 0, w, h], fill=(250, 250, 248, 255))
            draw.rectangle([w * .06, h * .06, w * .94, h * .8],
                           fill=(0, 0, 0, 0))
            # centre transparent : effacer via masque
            hole = Image.new("L", (w, h), 255)
            ImageDraw.Draw(hole).rectangle(
                [w * .06, h * .06, w * .94, h * .8], fill=0)
            image.putalpha(hole)
            draw = ImageDraw.Draw(image, "RGBA")
        elif item_id == "film":
            draw.rectangle([0, 0, w, h * .1], fill=(12, 12, 12, 255))
            draw.rectangle([0, h * .9, w, h], fill=(12, 12, 12, 255))
            holes = max(4, w // 64)
            for i in range(holes):
                x = w * (i + 0.5) / holes
                for y in (h * .05, h * .95):
                    draw.rounded_rectangle(
                        [x - w * .018, y - h * .022,
                         x + w * .018, y + h * .022],
                        radius=3, fill=(245, 245, 245, 255))
        elif item_id == "rounded":
            draw.rounded_rectangle([lw, lw, w - lw, h - lw],
                                   radius=int(min(w, h) * .09),
                                   outline=c1, width=lw)
        elif item_id == "neon":
            for i, alpha in enumerate((70, 130, 255)):
                inset = lw * (2 - i) + 2
                draw.rounded_rectangle(
                    [inset, inset, w - inset, h - inset],
                    radius=int(min(w, h) * .05),
                    outline=c2[:3] + (alpha,), width=lw)
        else:  # royal-gold
            draw.rectangle([lw, lw, w - lw, h - lw],
                           outline=(212, 175, 55, 255), width=lw)
            draw.rectangle([lw * 2.2, lw * 2.2, w - lw * 2.2,
                            h - lw * 2.2],
                           outline=(212, 175, 55, 160),
                           width=max(2, lw // 2))
            for cx, cy in ((0, 0), (w, 0), (0, h), (w, h)):
                draw.polygon(_star_points(cx, cy, min(w, h) * .05),
                             fill=(212, 175, 55, 255))
    elif kind == "masks":
        image = Image.new("RGBA", (w, h), (0, 0, 0, 255))
        draw = ImageDraw.Draw(image, "RGBA")
        white = (255, 255, 255, 255)
        if item_id == "circle":
            draw.ellipse([w * .12, h * .12, w * .88, h * .88],
                         fill=white)
        elif item_id == "rounded-rect":
            draw.rounded_rectangle([w * .08, h * .14, w * .92, h * .86],
                                   radius=int(min(w, h) * .14),
                                   fill=white)
        elif item_id == "arch":
            draw.pieslice([w * .18, h * .06, w * .82, h * .62], 180, 0,
                          fill=white)
            draw.rectangle([w * .18, h * .34, w * .82, h * .94],
                           fill=white)
        elif item_id == "blob":
            _draw_shape(draw, "blob", (w * .08, h * .08, w * .92, h * .92),
                        white)
        elif item_id == "gradient-linear":
            for x in range(w):
                v = round(255 * x / max(1, w - 1))
                draw.line([(x, 0), (x, h)], fill=(v, v, v, 255))
        else:  # gradient-radial
            for r in range(int(min(w, h) / 2), 0, -2):
                v = round(255 * (1 - r / (min(w, h) / 2)))
                draw.ellipse([w / 2 - r, h / 2 - r, w / 2 + r,
                              h / 2 + r], fill=(v, v, v, 255))
        image = image.filter(ImageFilter.GaussianBlur(2))
        draw = ImageDraw.Draw(image, "RGBA")
        method = "masque niveaux de gris procédural (blanc = " \
                 "visible), utilisable comme mask_asset_id après " \
                 "import dans le projet"
    elif kind == "particles":
        count = 160
        for _ in range(count):
            x, y = rng.uniform(0, w), rng.uniform(0, h)
            r = rng.uniform(1.5, min(w, h) * 0.02)
            if item_id == "confetti":
                color = rng.choice([c1, c2, (250, 200, 60, 255),
                                    (240, 90, 120, 255)])
                draw.rectangle([x, y, x + r * 2.4, y + r * 1.2],
                               fill=color)
            elif item_id == "snow":
                draw.ellipse([x - r, y - r, x + r, y + r],
                             fill=(255, 255, 255, rng.randint(120, 255)))
            elif item_id == "embers":
                draw.ellipse([x - r, y - r, x + r, y + r],
                             fill=(255, rng.randint(90, 180), 40, 230))
            elif item_id == "bubbles":
                draw.ellipse([x - r * 2, y - r * 2, x + r * 2,
                              y + r * 2], outline=(180, 230, 255, 200),
                             width=2)
            else:  # sparkles
                draw.polygon(_star_points(x, y, r * 2.2, r * 0.5,
                                          points=4),
                             fill=(255, 240, 180, 240))
    elif kind == "fonts":
        entry = _font_by_id(item_id)
        if entry is None:
            raise AiLibraryError(
                "invalid_argument",
                f"Police système introuvable : {item_id} "
                "(voir template_list library_kind=fonts).")
        image = Image.new("RGBA", (w, h), (16, 18, 32, 255))
        draw = ImageDraw.Draw(image, "RGBA")
        specimen = label or "YourCut AaBbCc 0123"
        draw.text((w * .06, h * .3), specimen[:40],
                  font=_font(min(w, h) * .16, path=entry["_path"]),
                  fill=(255, 255, 255, 255), anchor="lm")
        draw.text((w * .06, h * .62), entry["family"][:48],
                  font=_font(min(w, h) * .07, path=entry["_path"]),
                  fill=c2, anchor="lm")
        draw.text((w * .06, h * .8),
                  "abcdefghijklmnopqrstuvwxyz"[:40],
                  font=_font(min(w, h) * .08, path=entry["_path"]),
                  fill=(210, 215, 235, 255), anchor="lm")
        method = "spécimen rendu avec la police système réelle"
        extra = {}
        measurements_font = {"family": entry["family"],
                             "style_file": entry["style_file"]}
    elif kind == "models3d":
        obj, n_verts, n_faces = _obj_mesh(item_id)
        extra = {f"{item_id}.obj": obj}
        # Aperçu filaire projeté (rotation fixe déclarée).
        _gradient(draw, w, h, (14, 16, 34), (34, 24, 70))
        verts = []
        for line in obj.splitlines():
            if line.startswith("v "):
                verts.append(tuple(float(v) for v in line.split()[1:4]))
        angle = 0.7
        projected = []
        for x, y, z in verts:
            rx = x * math.cos(angle) - z * math.sin(angle)
            rz = x * math.sin(angle) + z * math.cos(angle)
            scale = min(w, h) * 0.72 / (1.6 + rz * 0.35)
            projected.append((w / 2 + rx * scale, h / 2 - y * scale))
        for line in obj.splitlines():
            if line.startswith("f "):
                idx = [int(v) - 1 for v in line.split()[1:]]
                pts = [projected[i] for i in idx if i < len(projected)]
                if len(pts) > 1:
                    draw.line(pts + [pts[0]], fill=c2, width=1)
        method = "primitive 3D OBJ générée + aperçu filaire PNG ; " \
                 "pas un modèle importé ni un rendu 3D complet"
        measurements_font = {"vertices": n_verts, "faces": n_faces,
                             "obj_file": f"{item_id}.obj"}
    elif kind == "characters":
        cx = w / 2
        if item_id == "robot":
            draw.rounded_rectangle([cx - w * .22, h * .18,
                                    cx + w * .22, h * .52],
                                   radius=int(w * .06), fill=(170, 185, 205, 255))
            draw.line([(cx, h * .18), (cx, h * .08)], fill=c1, width=4)
            draw.ellipse([cx - 8, h * .05, cx + 8, h * .11], fill=c2)
            for ex in (-0.1, 0.1):
                draw.ellipse([cx + w * ex - w * .035, h * .3,
                              cx + w * ex + w * .035, h * .38],
                             fill=c2)
            draw.rounded_rectangle([cx - w * .18, h * .55,
                                    cx + w * .18, h * .88],
                                   radius=int(w * .05), fill=c1)
        elif item_id == "astronaut":
            draw.ellipse([cx - w * .24, h * .1, cx + w * .24, h * .55],
                         fill=(240, 244, 250, 255))
            draw.ellipse([cx - w * .17, h * .17, cx + w * .17, h * .48],
                         fill=(30, 45, 90, 255))
            draw.rounded_rectangle([cx - w * .2, h * .56,
                                    cx + w * .2, h * .92],
                                   radius=int(w * .07),
                                   fill=(225, 232, 242, 255))
            draw.rectangle([cx - w * .1, h * .64, cx + w * .1, h * .74],
                           fill=c1)
        elif item_id == "cat":
            draw.ellipse([cx - w * .26, h * .22, cx + w * .26, h * .74],
                         fill=(245, 160, 70, 255))
            for side in (-1, 1):
                draw.polygon([(cx + side * w * .22, h * .3),
                              (cx + side * w * .26, h * .08),
                              (cx + side * w * .06, h * .2)],
                             fill=(245, 160, 70, 255))
            for ex in (-0.11, 0.11):
                draw.ellipse([cx + w * ex - 7, h * .42,
                              cx + w * ex + 7, h * .5],
                             fill=(30, 30, 30, 255))
            draw.polygon([(cx - 8, h * .56), (cx + 8, h * .56),
                          (cx, h * .62)], fill=(230, 110, 130, 255))
        elif item_id == "owl":
            draw.ellipse([cx - w * .24, h * .14, cx + w * .24, h * .86],
                         fill=(120, 85, 55, 255))
            for ex in (-0.11, 0.11):
                draw.ellipse([cx + w * ex - w * .09, h * .3,
                              cx + w * ex + w * .09, h * .48],
                             fill=(255, 255, 255, 255))
                draw.ellipse([cx + w * ex - 8, h * .36,
                              cx + w * ex + 8, h * .44],
                             fill=(25, 25, 25, 255))
            draw.polygon([(cx - 12, h * .52), (cx + 12, h * .52),
                          (cx, h * .62)], fill=(245, 180, 60, 255))
        else:  # hero
            draw.ellipse([cx - w * .15, h * .1, cx + w * .15, h * .4],
                         fill=(245, 200, 165, 255))
            draw.pieslice([cx - w * .16, h * .07, cx + w * .16, h * .34],
                          180, 0, fill=(50, 40, 35, 255))
            draw.polygon([(cx - w * .3, h * .95), (cx - w * .16, h * .42),
                          (cx + w * .16, h * .42), (cx + w * .3, h * .95)],
                         fill=c1)
            draw.polygon(_star_points(cx, h * .62, min(w, h) * .09),
                         fill=(255, 215, 90, 255))
        rig = {"character": item_id, "source": "procedural_2d",
               "joints": [{"name": name, "x": x, "y": y}
                          for name, x, y in (
                              ("head", 0.5, 0.25), ("neck", 0.5, 0.45),
                              ("shoulder_l", 0.32, 0.5),
                              ("shoulder_r", 0.68, 0.5),
                              ("hip", 0.5, 0.75),
                              ("foot_l", 0.4, 0.95),
                              ("foot_r", 0.6, 0.95))],
               "note_fr": "personnage 2D procédural + squelette "
                          "JSON de repères ; pas un modèle 3D riggé"}
        extra = {f"{item_id}-rig.json": json.dumps(
            rig, ensure_ascii=False, indent=2)}
        method = "personnage 2D procédural transparent + rig JSON"
    elif kind == "sfx":
        _gradient(draw, w, h, (14, 16, 34), (30, 24, 64))
        mid = h / 2
        for x in range(0, w, 4):
            amp = abs(math.sin(x / w * 22)) * rng.uniform(0.25, 1.0)
            draw.line([(x, mid - amp * h * .38),
                       (x, mid + amp * h * .38)], fill=c2, width=2)
        draw.text((w / 2, h * .88),
                  f"{item_id} — audio via audio_bounce_create",
                  font=_font(min(w, h) * .055),
                  fill=(255, 255, 255, 255), anchor="mm")
        method = "aperçu forme d'onde ; le WAV réel se génère via " \
                 "yourcut.audio_bounce_create source_kind=sfx"
    elif kind == "compositions":
        elements = composition_elements or (
            (saved or {}).get("elements") if saved else None)
        _gradient(draw, w, h, (12, 14, 36), (52, 28, 110))
        if elements:
            for el in elements:
                box = (el["x"] * w, el["y"] * h,
                       (el["x"] + el["w"]) * w,
                       (el["y"] + el["h"]) * h)
                color = _hex_rgb(el.get("color"), (255, 255, 255)) \
                    + (255,)
                if el["kind"] == "shape":
                    draw.rounded_rectangle(
                        box, radius=int(min(w, h) * .03), fill=color)
                elif el["kind"] == "icon":
                    _draw_icon(draw, "play", box, color)
                else:
                    draw.text(((box[0] + box[2]) / 2,
                               (box[1] + box[3]) / 2),
                              (el.get("text") or label or "Texte")[:40],
                              font=_font(max(12, (box[3] - box[1]) * .5)),
                              fill=color, anchor="mm")
        elif item_id == "split-screen":
            draw.rectangle([0, 0, w / 2, h], fill=c1)
            draw.rectangle([w / 2, 0, w, h], fill=c2)
            draw.text((w / 2, h * .85), label or "Split screen",
                      font=_font(min(w, h) * .07),
                      fill=(255, 255, 255, 255), anchor="mm")
        elif item_id == "quote-card":
            draw.rounded_rectangle([w * .1, h * .18, w * .9, h * .82],
                                   radius=int(min(w, h) * .04),
                                   fill=(255, 255, 255, 235))
            draw.text((w / 2, h / 2),
                      f"« {label or 'Citation'} »"[:60],
                      font=_font(min(w, h) * .075),
                      fill=(25, 28, 48, 255), anchor="mm")
        elif item_id == "product-hero":
            draw.ellipse([w * .3, h * .14, w * .7, h * .62], fill=c2)
            draw.rounded_rectangle([w * .4, h * .3, w * .6, h * .72],
                                   radius=int(w * .04), fill=c1)
            draw.text((w / 2, h * .86), label or "Produit",
                      font=_font(min(w, h) * .08),
                      fill=(255, 255, 255, 255), anchor="mm")
        else:  # title-lower-third / custom sans éléments
            draw.text((w / 2, h * .38), label or "Titre",
                      font=_font(min(w, h) * .13),
                      fill=(255, 255, 255, 255), anchor="mm")
            draw.rounded_rectangle([w * .08, h * .68, w * .72, h * .86],
                                   radius=int(h * .03), fill=c1)
            draw.text((w * .12, h * .77), "Bandeau bas",
                      font=_font(min(w, h) * .06),
                      fill=(255, 255, 255, 255), anchor="lm")
        method = "composition procédurale rendue en PNG ; " \
                 "insertion timeline via plan_operations " \
                 "(plan_preview + approbation)"
    else:
        raise AiLibraryError("invalid_argument",
                             f"library_kind inconnu : {kind}.")

    # Asset utilisateur composé (logo/sticker/composition).
    if asset_path:
        try:
            overlay = Image.open(asset_path).convert("RGBA")
        except OSError as exc:
            raise AiLibraryError(
                "media_unreadable",
                f"Asset image illisible : {exc}") from exc
        max_w = int(w * (0.34 if kind == "logos" else 0.55))
        max_h = int(h * (0.34 if kind == "logos" else 0.55))
        overlay.thumbnail((max_w, max_h))
        if opacity < 1.0:
            alpha = overlay.getchannel("A").point(
                lambda a: int(a * opacity))
            overlay.putalpha(alpha)
        margin = int(min(w, h) * 0.04)
        positions = {
            "top_left": (margin, margin),
            "top_right": (w - overlay.width - margin, margin),
            "bottom_left": (margin, h - overlay.height - margin),
            "bottom_right": (w - overlay.width - margin,
                             h - overlay.height - margin),
            "center": ((w - overlay.width) // 2,
                       (h - overlay.height) // 2),
        }
        image.alpha_composite(
            overlay, positions.get(placement, positions["center"]))
        if kind in ("logos", "stickers") and item_id == "user-asset":
            method = ("asset utilisateur placé "
                      f"({placement}, opacité {opacity}) sur fond "
                      "transparent ; aucun asset tiers")

    image.save(produced, format="PNG")
    measurements = {
        "library_kind": kind, "library_item_id": item_id,
        "width": w, "height": h, "seed": seed,
        "source": ("user_asset" if asset_path and item_id
                   == "user-asset" else
                   "system_font" if kind == "fonts" else
                   "procedural"),
        "method_fr": method,
        "placement": placement if asset_path else None,
        "opacity": opacity if asset_path else None,
        "unverified": ["rendu procédural local, pas un asset de "
                       "bibliothèque commerciale"],
    }
    if kind in ("fonts", "models3d"):
        measurements.update(measurements_font)
    if extra:
        measurements["extra_files"] = sorted(extra)
    return {"measurements": measurements, "extra_files": extra}


def composition_plan_operations(elements, *, tag="lib"):
    """Éléments texte d'une composition -> opérations plan_preview."""
    operations = []
    for i, el in enumerate(elements or []):
        if el.get("kind") == "text" and (el.get("text") or "").strip():
            operations.append({"op": "text.set", "params": {
                "text_id": f"txt_{tag}_{i + 1}", "track_id": "V2",
                "start_ms": 0, "end_ms": 3000,
                "text": el["text"][:200],
                "position": "lower_third" if el.get("y", 0) > 0.55
                else "center"}})
    return operations


# -- effets caméra ffmpeg (670/671/675/676/689/696/697/698/700) -------------

def _even(value):
    return max(2, int(round(value / 2.0)) * 2)


def render_camera_effect(source: Path, produced: Path, *,
                         effect, fmt, at_ms, width, duration_ms,
                         fps, source_w, source_h, source_duration_s,
                         params, mask_path=None, work=None):
    """Rend une frame (png/jpeg) ou un GIF avec l'effet caméra.

    Retourne measurements. Filtres fermés construits depuis des
    paramètres bornés validés par l'appelant ; aucun filtre libre.
    """
    from PIL import Image, ImageDraw, ImageFilter
    out_w = _even(width)
    out_h = _even(source_h * out_w / max(1, source_w))
    blur = float(params.get("blur_radius") or 18)
    measurements = {"camera_effect": effect, "source_width": source_w,
                    "source_height": source_h}
    inputs = []
    at_s = at_ms / 1000.0
    if fmt == "gif":
        inputs += ["-ss", f"{at_s:.3f}", "-t",
                   f"{duration_ms / 1000.0:.3f}", "-i", str(source)]
    else:
        inputs += ["-ss", f"{at_s:.3f}", "-i", str(source)]

    vf = None
    filter_complex = None
    if effect in ("background_blur", "foreground_blur"):
        mask_file = mask_path
        mask_source = "asset_mask"
        if mask_file is None:
            # Masque radial procédural déclaré (pas de segmentation).
            mask_source = "procedural_radial_not_segmentation"
            mask_img = Image.new("L", (out_w, out_h), 0)
            md = ImageDraw.Draw(mask_img)
            md.ellipse([out_w * .28, out_h * .12, out_w * .72,
                        out_h * .92], fill=255)
            mask_img = mask_img.filter(
                ImageFilter.GaussianBlur(max(2, out_w // 40)))
            mask_file = Path(work) / "mask.png"
            mask_img.save(mask_file)
        if fmt == "gif":
            inputs += ["-loop", "1", "-t",
                       f"{duration_ms / 1000.0:.3f}", "-i",
                       str(mask_file)]
        else:
            inputs += ["-i", str(mask_file)]
        if effect == "background_blur":
            filter_complex = (
                f"[0:v]scale={out_w}:{out_h},split[base][fg];"
                f"[base]gblur=sigma={blur:g}[blurred];"
                f"[1:v]scale={out_w}:{out_h},format=gray[mask];"
                "[fg][mask]alphamerge[subject];"
                "[blurred][subject]overlay=0:0")
        else:
            filter_complex = (
                f"[0:v]scale={out_w}:{out_h},split[base][fg];"
                f"[fg]gblur=sigma={blur:g}[fgblurred];"
                f"[1:v]scale={out_w}:{out_h},format=gray[mask];"
                "[fgblurred][mask]alphamerge[subject];"
                "[base][subject]overlay=0:0")
        measurements.update({
            "blur_radius": blur, "mask_source": mask_source,
            "method_fr": (
                "arrière-plan flouté (gblur), sujet net via masque"
                if effect == "background_blur" else
                "avant-plan flouté (gblur) via masque, fond net")
            + (" ; masque radial procédural, PAS une segmentation "
               "IA du sujet" if mask_source.startswith("procedural")
               else " ; masque fourni par l'utilisateur")})
    elif effect == "travelling":
        direction = params.get("direction") or "right"
        crop_w, crop_h = _even(source_w * 0.68), _even(source_h * 0.68)
        span_x = max(0, source_w - crop_w)
        span_y = max(0, source_h - crop_h)
        if fmt == "gif":
            dur = max(0.1, duration_ms / 1000.0)
            frac = f"min(1\\,t/{dur:.3f})"
            if direction == "left":
                x_expr = f"{span_x}*(1-{frac})"
                y_expr = f"{span_y // 2}"
            elif direction == "up":
                x_expr, y_expr = f"{span_x // 2}", \
                    f"{span_y}*(1-{frac})"
            elif direction == "down":
                x_expr, y_expr = f"{span_x // 2}", f"{span_y}*{frac}"
            else:
                x_expr, y_expr = f"{span_x}*{frac}", f"{span_y // 2}"
        else:
            frac_v = min(1.0, at_s / max(0.1, source_duration_s))
            if direction == "left":
                frac_v = 1 - frac_v
            x_expr = str(int(span_x * (frac_v if direction in
                                       ("right", "left") else 0.5)))
            y_expr = str(int(span_y * (frac_v if direction in
                                       ("up", "down") else 0.5)))
            if direction == "up":
                y_expr = str(int(span_y * (1 - frac_v)))
        vf = (f"crop={crop_w}:{crop_h}:x='{x_expr}':y='{y_expr}',"
              f"scale={out_w}:{out_h}")
        measurements.update({
            "direction": direction, "crop_width": crop_w,
            "crop_height": crop_h,
            "method_fr": "travelling simulé par fenêtre de recadrage "
                         "mobile (pas un mouvement de caméra réel)"})
    elif effect == "optical_zoom":
        zoom = float(params.get("zoom_factor") or 2.0)
        crop_w = _even(source_w / zoom)
        crop_h = _even(source_h / zoom)
        vf = (f"crop={crop_w}:{crop_h},scale={out_w}:{out_h}"
              ":flags=lanczos")
        measurements.update({
            "zoom_factor": zoom, "crop_width": crop_w,
            "crop_height": crop_h,
            "effective_resolution": f"{crop_w}x{crop_h}",
            "resolution_margin_ok": crop_w >= out_w,
            "warning_fr": (None if crop_w >= out_w else
                           "marge résolution insuffisante : le zoom "
                           "dépasse la résolution source, image "
                           "upscalée"),
            "method_fr": "zoom optique simulé par recadrage central "
                         "haute résolution puis mise à l'échelle"})
    elif effect == "sensor_simulation":
        profile_name = params.get("sensor_profile") or "aps_c"
        profile = SENSOR_PROFILES[profile_name]
        crop_w = _even(source_w / profile["crop"])
        crop_h = _even(source_h / profile["crop"])
        vf = (f"crop={crop_w}:{crop_h},scale={out_w}:{out_h},"
              f"noise=alls={profile['noise']}:allf=t+u,"
              f"eq=saturation={profile['saturation']}:"
              f"contrast={profile['contrast']},vignette=PI/5")
        measurements.update({
            "sensor_profile": profile_name, **profile,
            "method_fr": "profil capteur générique original "
                         "(recadrage + bruit + vignette), aucune "
                         "marque ni LUT propriétaire ; rolling "
                         "shutter non simulé"})
    elif effect == "camera_profile":
        profile_name = params.get("camera_profile") or "neutral_cinema"
        profile = CAMERA_PROFILES[profile_name]
        rs, gs, bs = profile["balance"]
        vf = (f"scale={out_w}:{out_h},"
              f"eq=saturation={profile['saturation']}:"
              f"contrast={profile['contrast']}:"
              f"brightness={profile['brightness']},"
              f"colorbalance=rs={rs}:gs={gs}:bs={bs},"
              f"noise=alls={profile['noise']}:allf=t+u,vignette=PI/6")
        measurements.update({
            "camera_profile": profile_name,
            "method_fr": "profil caméra générique original "
                         "(couleur/grain/vignette), aucune LUT de "
                         "marque"})
    elif effect == "film_borders":
        style = params.get("border_style") or "filmstrip"
        if style == "pillarbox":
            border = _even(out_w * 0.12)
            vf = (f"scale={out_w - 2 * border}:{out_h},"
                  f"pad={out_w}:{out_h}:{border}:0:black")
            measurements["border_px"] = border
        else:
            border = _even(out_h * (0.14 if style == "filmstrip"
                                     else 0.11))
            vf = (f"scale={out_w}:{out_h},"
                  f"pad={out_w}:{out_h + 2 * border}:0:{border}:black")
            if style == "filmstrip":
                holes = max(4, out_w // 56)
                for i in range(holes):
                    x = int(out_w * (i + 0.5) / holes - out_w * 0.016)
                    for y in (border // 3,
                              out_h + border + border // 3):
                        vf += (f",drawbox=x={x}:y={y}:"
                               f"w={max(4, int(out_w * 0.032))}:"
                               f"h={max(3, border // 3)}:"
                               "color=white@0.92:t=fill")
            measurements["border_px"] = border
            out_h = out_h + 2 * border
        measurements.update({
            "border_style": style,
            "method_fr": "bordures de film procédurales "
                         "(letterbox/pellicule perforée/pillarbox)"})
    elif effect == "cinematic_ratio":
        ratio_name = params.get("cinematic_ratio") or "2.39"
        ratio = CINEMATIC_RATIOS[ratio_name]
        mode = params.get("ratio_mode") or "crop"
        target_h = _even(out_w / ratio)
        if mode == "pad":
            vf = (f"scale={out_w}:{out_h},"
                  f"pad={out_w}:{max(out_h, target_h)}:0:"
                  f"{max(0, (target_h - out_h) // 2)}:black,"
                  f"crop={out_w}:{target_h}")
        else:
            vf = (f"scale={out_w}:{out_h},"
                  f"crop={out_w}:{min(out_h, target_h)}")
            if target_h > out_h:  # ratio plus haut que la source
                vf = (f"scale={_even(out_h * ratio)}:{out_h},"
                      f"crop={_even(out_h * ratio)}:{out_h}")
                out_w = _even(out_h * ratio)
                target_h = out_h
        measurements.update({
            "cinematic_ratio": ratio_name, "ratio_mode": mode,
            "output_ratio": round(out_w / max(1, target_h), 4),
            "method_fr": "ratio cinématographique par recadrage/"
                         "bandes noires, dimensions mesurées"})
        out_h = target_h
    elif effect == "anamorphic_desqueeze":
        factor = float(params.get("desqueeze_factor") or 1.33)
        mode = params.get("desqueeze_mode") or "desqueeze"
        applied = factor if mode == "desqueeze" else 1.0 / factor
        vf = (f"scale='trunc(iw*{applied:.6f}/2)*2':ih,"
              f"scale={out_w}:-2,setsar=1")
        out_h = _even(source_h * out_w
                      / max(1.0, source_w * applied))
        measurements.update({
            "desqueeze_factor": factor, "desqueeze_mode": mode,
            "aspect_before": round(source_w / max(1, source_h), 4),
            "aspect_after": round(
                source_w * applied / max(1, source_h), 4),
            "method_fr": "désanamorphose/anamorphose par "
                         "rééchantillonnage horizontal (setsar=1)"})
    elif effect == "depth_of_field":
        # 669 : zone de netteté (masque fourni = zone de focus
        # déclarée, sinon ellipse procédurale), reste flouté.
        # Pas de carte de profondeur IA : depth_map_ai=False.
        mask_file = mask_path
        mask_source = "asset_mask_focus_zone"
        if mask_file is None:
            mask_source = "procedural_focus_ellipse_not_depth_map"
            mask_img = Image.new("L", (out_w, out_h), 0)
            md = ImageDraw.Draw(mask_img)
            md.ellipse([out_w * .30, out_h * .18, out_w * .70,
                        out_h * .82], fill=255)
            mask_img = mask_img.filter(
                ImageFilter.GaussianBlur(max(2, out_w // 24)))
            mask_file = Path(work) / "focus_mask.png"
            mask_img.save(mask_file)
        if fmt == "gif":
            inputs += ["-loop", "1", "-t",
                       f"{duration_ms / 1000.0:.3f}", "-i",
                       str(mask_file)]
        else:
            inputs += ["-i", str(mask_file)]
        filter_complex = (
            f"[0:v]scale={out_w}:{out_h},split[base][fg];"
            f"[base]gblur=sigma={blur:g}[blurred];"
            f"[1:v]scale={out_w}:{out_h},format=gray[mask];"
            "[fg][mask]alphamerge[subject];"
            "[blurred][subject]overlay=0:0")
        try:
            with Image.open(mask_file) as _m:
                _g = _m.convert("L").resize((160, 90))
                _px = list(_g.getdata())
            focus_fraction = round(
                sum(1 for v in _px if v > 128) / max(1, len(_px)), 4)
        except Exception:  # noqa: BLE001 - masque vidéo illisible PIL
            focus_fraction = None
        measurements.update({
            "matrix_id": 669, "blur_radius": blur,
            "focus_mask_source": mask_source,
            "focus_zone_fraction": focus_fraction,
            "depth_map_ai": False,
            "method_fr": "profondeur de champ simulée : zone de "
                         "focus nette, hors-focus flouté (gblur) "
                         "avec transition douce ; masque radial "
                         "procédural ou masque fourni, PAS une "
                         "carte de profondeur IA"})
    elif effect == "anamorphic":
        # 672 : desqueeze + streak horizontal bleu sur les hautes
        # lumières + vignette ; bokeh ovale anisotrope (wave6).
        factor = float(params.get("desqueeze_factor") or 1.33)
        streak_radius = max(4, min(40, out_w // 12))
        sigma_v = max(2, streak_radius // 6)
        # Desqueeze réellement appliqué aux pixels : à largeur
        # demandée constante, la hauteur est divisée par le facteur
        # (aspect final = aspect source x facteur, mesurable).
        squeezed_h = _even(out_h / factor)
        # rgb24 forcé : en yuv420p la chroma sous-échantillonnée
        # étalait le streak verticalement (mesuré wave6).
        filter_complex = (
            f"[0:v]scale={out_w}:{out_h},format=rgb24,split[base][hl];"
            "[hl]lutrgb=r='if(gt(val\\,180)\\,255\\,0)'"
            ":g='if(gt(val\\,180)\\,255\\,0)'"
            ":b='if(gt(val\\,180)\\,255\\,0)',"
            f"gblur=sigma={streak_radius}:sigmaV={sigma_v}:steps=1,"
            "lutrgb=r='val*0.15':g='val*0.4'"
            ":b='min(255\\,val*5)'[streak];"
            "[base][streak]blend=all_mode=screen,"
            f"vignette=PI/5,scale={out_w}:{squeezed_h}")
        measurements.update({
            "matrix_id": 672, "desqueeze_factor": factor,
            "aspect_before": round(source_w / max(1, source_h), 4),
            "aspect_after": round(out_w / max(1, squeezed_h), 4),
            "horizontal_streak": True,
            "streak_radius_px": streak_radius,
            "oval_bokeh": True,
            "bokeh_aspect_ratio": round(streak_radius / sigma_v, 2),
            "method_fr": "objectif anamorphique simulé : "
                         "desqueeze appliqué aux pixels (aspect "
                         "mesuré sur la sortie) + streak horizontal "
                         "bleu et bokeh ovale simulés par flou "
                         "anisotrope des hautes lumières (gblur "
                         "sigma horizontal >> sigma vertical, "
                         "blend screen) + vignette ; pas un vrai "
                         "objectif anamorphique"})
        out_h = squeezed_h
    elif effect in ("shoulder_sim", "handheld_sim"):
        # 673 épaule : grande amplitude, basse fréquence.
        # 674 main levée : petite amplitude, haute fréquence.
        # Overscan = marge de recadrage anti-bords noirs.
        if effect == "shoulder_sim":
            frac, freq, amp_frac = 0.80, 0.5, 0.34
        else:
            frac, freq, amp_frac = 0.88, 2.2, 0.30
        crop_w, crop_h = _even(source_w * frac), _even(
            source_h * frac)
        span_x, span_y = source_w - crop_w, source_h - crop_h
        amp_x = span_x * amp_frac
        amp_y = span_y * amp_frac
        cx, cy = span_x / 2.0, span_y / 2.0
        x_expr = (f"{cx:.1f}+{amp_x:.1f}*sin(2*PI*{freq}*t)"
                  f"+{amp_x * 0.4:.1f}*sin(2*PI*{freq * 2.7}*t+1.3)")
        y_expr = (f"{cy:.1f}+{amp_y:.1f}*sin(2*PI*{freq * 0.8}*t+0.7)"
                  f"+{amp_y * 0.4:.1f}*sin(2*PI*{freq * 3.1}*t)")
        vf = (f"crop={crop_w}:{crop_h}:x='{x_expr}':y='{y_expr}',"
              f"scale={out_w}:{out_h}")
        measurements.update({
            "matrix_id": CAMERA_EFFECT_MATRIX_IDS[effect],
            "amplitude_px": round(amp_x, 1),
            "frequency_hz": freq,
            "overscan_percent": round((1 - frac) * 100, 1),
            "crop_width": crop_w, "crop_height": crop_h,
            "real_camera_movement": False,
            "method_fr": (
                "caméra à l'épaule simulée : fenêtre de "
                "recadrage overscan, oscillation lente de "
                "grande amplitude déterministe (pas un vrai "
                "mouvement de caméra)"
                if effect == "shoulder_sim" else
                "caméra à main levée simulée : fenêtre de "
                "recadrage overscan, tremblement rapide de "
                "petite amplitude déterministe (pas un vrai "
                "mouvement de caméra)")})
    elif effect == "digital_zoom":
        # 677 : recadrage + upscale, perte de résolution
        # effective chiffrée (contrairement au zoom optique 676
        # qui suppose une marge capteur).
        zoom = float(params.get("zoom_factor") or 2.0)
        crop_w = _even(source_w / zoom)
        crop_h = _even(source_h / zoom)
        vf = (f"crop={crop_w}:{crop_h},scale={out_w}:{out_h}"
              ":flags=lanczos,unsharp=5:5:0.6:5:5:0.0")
        measurements.update({
            "matrix_id": 677, "zoom_factor": zoom,
            "crop_width": crop_w, "crop_height": crop_h,
            "effective_resolution": f"{crop_w}x{crop_h}",
            "effective_resolution_loss_percent": round(
                (1 - 1 / (zoom * zoom)) * 100, 1),
            "upscaled": crop_w < out_w or crop_h < out_h,
            "upscale_factor": round(out_w / max(1, crop_w), 3),
            "effective_pixels": crop_w * crop_h,
            "output_pixels": out_w * out_h,
            "method_fr": "zoom numérique simulé : recadrage "
                         "central puis upscale lanczos + "
                         "accentuation ; perte de résolution "
                         "effective mesurée, aucun détail "
                         "inventé"})
    elif effect == "drone_sim":
        # 678 : pullback aérien simulé (échelle animée eval=frame
        # 1.4 -> 1.0) + dérive latérale selon direction.
        dur = max(0.1, duration_ms / 1000.0)
        direction = params.get("direction") or "right"
        frac_expr = f"min(1\\,t/{dur:.3f})"
        if direction == "left":
            x_expr = f"(iw-ow)*(0.7-0.4*{frac_expr})"
        elif direction in ("up", "down"):
            x_expr = "(iw-ow)/2"
        else:
            x_expr = f"(iw-ow)*(0.3+0.4*{frac_expr})"
        if direction == "up":
            y_expr = f"(ih-oh)*(0.7-0.4*{frac_expr})"
        elif direction == "down":
            y_expr = f"(ih-oh)*(0.3+0.4*{frac_expr})"
        else:
            y_expr = "(ih-oh)/2"
        vf = (f"scale=w='iw*(1.4-0.4*{frac_expr})':h=-2"
              f":eval=frame,crop={out_w}:{out_h}"
              f":x='{x_expr}':y='{y_expr}'")
        measurements.update({
            "matrix_id": 678, "direction": direction,
            "real_camera_movement": False,
            "keyframes": [
                {"t_ms": 0, "scale": 1.4,
                 "label_fr": "plan serré simulé"},
                {"t_ms": int(duration_ms), "scale": 1.0,
                 "label_fr": "plan large simulé (pullback)"}],
            "method_fr": "caméra drone simulée : pullback par "
                         "échelle animée + dérive de recadrage, "
                         "pas un vrai vol ni une parallaxe 3D"})
    elif effect == "pov_sim":
        # 679 : subjective simulée : panoramique + balancement
        # vertical (pas) + vignette.
        dur = max(0.1, duration_ms / 1000.0)
        direction = params.get("direction") or "right"
        crop_w, crop_h = _even(source_w * 0.85), _even(
            source_h * 0.85)
        span_x, span_y = source_w - crop_w, source_h - crop_h
        frac_expr = f"min(1\\,t/{dur:.3f})"
        if direction == "left":
            x_expr = f"{span_x}*(1-{frac_expr})"
        elif direction in ("up", "down"):
            x_expr = f"{span_x // 2}"
        else:
            x_expr = f"{span_x}*{frac_expr}"
        bob = max(1.0, span_y * 0.22)
        y_expr = (f"{span_y / 2.0:.1f}"
                  f"+{bob:.1f}*sin(2*PI*1.6*t)")
        vf = (f"crop={crop_w}:{crop_h}:x='{x_expr}':y='{y_expr}',"
              f"scale={out_w}:{out_h},vignette=PI/4.5")
        measurements.update({
            "matrix_id": 679, "direction": direction,
            "real_camera_movement": False,
            "bob_amplitude_px": round(bob, 1),
            "bob_frequency_hz": 1.6,
            "keyframes": [
                {"t_ms": 0, "label_fr": "regard départ"},
                {"t_ms": int(duration_ms),
                 "label_fr": "regard arrivée"}],
            "method_fr": "caméra subjective simulée : "
                         "panoramique de recadrage + "
                         "balancement vertical de pas + "
                         "vignette, pas une vraie caméra "
                         "embarquée"})
    else:
        raise AiLibraryError("invalid_argument",
                             f"camera_effect fermé : {CAMERA_EFFECTS}.")

    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y",
           "-protocol_whitelist", "file", *inputs, "-an"]
    if fmt == "gif":
        graph = filter_complex or f"[0:v]{vf}"
        graph += (f",fps={fps},split[s0][s1];"
                  "[s0]palettegen=max_colors=256[p];"
                  "[s1][p]paletteuse=dither=bayer")
        # vf simple -> étiquette d'entrée explicite
        if filter_complex is None:
            graph = f"[0:v]{vf},fps={fps},split[s0][s1];" \
                    "[s0]palettegen=max_colors=256[p];" \
                    "[s1][p]paletteuse=dither=bayer"
        cmd += ["-filter_complex", graph, "-loop", "0"]
    elif filter_complex:
        cmd += ["-filter_complex", filter_complex,
                "-frames:v", "1"]
    else:
        cmd += ["-vf", vf, "-frames:v", "1"]
    if fmt == "jpeg":
        cmd += ["-q:v", "3"]
    cmd.append(str(produced))
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AiLibraryError("engine_failed",
                             f"Effet caméra échoué : {exc}") from exc
    if proc.returncode != 0 or not produced.is_file() \
            or produced.stat().st_size == 0:
        raise AiLibraryError(
            "engine_failed",
            "Effet caméra : aucun fichier produit "
            f"({proc.stderr.strip()[-300:]})")
    # Dimensions réelles mesurées sur le fichier produit.
    try:
        with Image.open(produced) as img:
            measurements["output_width"] = img.width
            measurements["output_height"] = img.height
            measurements["frames"] = getattr(img, "n_frames", 1)
    except Exception:  # noqa: BLE001 - mesure best effort déclarée
        measurements["output_width"] = out_w
        measurements["output_height"] = out_h
    measurements["format"] = fmt
    return measurements
