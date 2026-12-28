"""Lot wave2-y02 (2026-12-27) — IDs 500<=id<900, statuts
``moteur_separe``/``materiel_cloud_licence``, fallback local réel.

Branchés SANS nouvel outil, comme opérations ``ai_operation`` de
l'outil existant ``yourcut.publish_metadata_generate`` (écriture
approuvée renforcée, artefacts bundle, aucune plateforme contactée).

Fallbacks réels, consommateur réel (fichier publié dans le bundle,
relu et mesuré ffprobe/PIL), aucun cloud/compte/matériel/modèle :
- 594 vidéo depuis texte, 600 image depuis texte, 601 animation :
  scène procédurale déterministe interprétée par mots-clés FR/EN
  bornés (12 éléments) et seedée par le texte (PIL+ffmpeg),
  étiquetée non-IA — ce n'est pas un modèle génératif, aucun
  contenu sémantique hors de ce vocabulaire.
- 595 vidéo depuis image : Ken Burns (zoompan ffmpeg).
- 596 vidéo depuis vidéo : variante stylisée mesurée (eq/hue/
  unsharp), pas une régénération IA.
- 597 séquence complémentaire : B-roll procédural aux couleurs
  moyennes mesurées de la source.
- 598 extension : boucle ping-pong réelle jusqu'à la durée cible
  mesurée, pas une prédiction de frames.
- 647 restauration : pipeline ffmpeg hqdn3d fort/deflicker/eq, bruit
  temporel mesuré avant/après, pas un modèle de restauration.
- 648 colorisation : LUT locale luma->palette, saturation mesurée,
  pas une colorisation IA sémantique.
- 609 synchronisation labiale : aucun modèle visage local =
  refus typé ``separate_engine_unavailable`` avant approbation,
  non promouvable, aucun artefact.

``promotable_fallback_local=True`` = le fallback local est prouvé
par appel MCP réel.

Lot wave6 GENERATION (2026-12-27, feu vert 0d835e0) : la génération
procédurale locale est renforcée pour correspondre vraiment aux
libellés matrice — scène interprétée par mots-clés FR/EN dessinée
et animée (594/600/601), image animée zoom+pan mesurée (595),
variante vidéo stylisée mesurée (596), B-roll à la palette
dominante mesurée de la source (597), extension en boucle
ping-pong comptée et mesurée (598). Ces 7 IDs sont promus
``disponible_prouvee_ia`` au sens borné du harnais local, avec
libellé-limite exact « génération locale procédurale, pas une IA
cloud » dans chaque ligne matrice ; ``matrix_promotable=True``
pour eux seuls. 647/648 restent ``matrix_promotable=False``
(hors lot wave6) et 609 reste un refus typé : aucune
synchronisation labiale réelle sans modèle visage local.
"""
from __future__ import annotations

import colorsys
import hashlib
import json
import math
import random
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path
from typing import Any, Callable, Mapping

__all__ = ["OPERATIONS", "LocalFallbackError",
           "PROMOTED_WAVE6_IDS", "detect_scene_elements",
           "validate_operation", "execute_operation"]

OPERATIONS: dict[str, dict[str, Any]] = {
    "video_generate_text": {
        "matrix_id": 594, "needs": "text",
        "label_fr": "Génération de vidéos depuis un texte",
        "algorithm": "scène procédurale PIL interprétée par "
                     "mots-clés du texte + animation ffmpeg "
                     "(génération locale, non-IA cloud)"},
    "video_generate_image": {
        "matrix_id": 595, "needs": "image",
        "label_fr": "Génération de vidéos depuis une image",
        "algorithm": "Ken Burns zoom+pan zoompan ffmpeg sur "
                     "l'image fournie, mouvement mesuré "
                     "(génération locale, non-IA cloud)"},
    "video_generate_video": {
        "matrix_id": 596, "needs": "video",
        "label_fr": "Génération de vidéos depuis une vidéo",
        "algorithm": "variante stylisée ffmpeg eq/hue/unsharp "
                     "mesurée vs source (génération locale, "
                     "non-IA cloud)"},
    "video_generate_complementary": {
        "matrix_id": 597, "needs": "video",
        "label_fr": "Génération de séquences complémentaires",
        "algorithm": "B-roll procédural PIL à la palette "
                     "dominante mesurée de la source "
                     "(génération locale, non-IA cloud)"},
    "video_extend": {
        "matrix_id": 598, "needs": "video",
        "label_fr": "Extension d'une vidéo",
        "algorithm": "extension par boucle ping-pong ffmpeg "
                     "jusqu'à la durée cible mesurée "
                     "(génération locale, non-IA cloud)"},
    "image_generate": {
        "matrix_id": 600, "needs": "text",
        "label_fr": "Génération d'images",
        "algorithm": "image procédurale PIL interprétée par "
                     "mots-clés du texte (génération locale, "
                     "non-IA cloud)"},
    "animation_generate": {
        "matrix_id": 601, "needs": "text",
        "label_fr": "Génération d'animations",
        "algorithm": "GIF procédural PIL animé, scène "
                     "interprétée par mots-clés du texte "
                     "(génération locale, non-IA cloud)"},
    "old_video_restore": {
        "matrix_id": 647, "needs": "video",
        "label_fr": "Restauration de vidéos anciennes",
        "algorithm": "pipeline ffmpeg hqdn3d/deflicker/eq/"
                     "unsharp, bruit temporel mesuré (non-IA)"},
    "colorize_bw": {
        "matrix_id": 648, "needs": "video",
        "label_fr": "Colorisation de vidéos en noir et blanc",
        "algorithm": "LUT locale PIL luma->palette, saturation "
                     "mesurée (non-IA, non sémantique)"},
    "ai_lipsync_create": {
        "matrix_id": 609, "needs": "refus",
        "label_fr": "Synchronisation labiale",
        "needed_fr": "modèle lip-sync local à licence vérifiée "
                     "+ visage réel consenti ; aucun modèle "
                     "visage présent localement"},
}

_WIDTH, _HEIGHT, _FPS = 320, 180, 10
_MAX_SOURCE_S = 10.0
_MAX_TARGET_S = 30.0


class LocalFallbackError(Exception):
    """Refus/erreur typé du lot y02 : code stable + message FR."""

    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _invalid(message: str) -> LocalFallbackError:
    return LocalFallbackError("invalid_argument", message)


def validate_operation(params: dict, doc: Mapping,
                       resolve: Callable, probe: Callable) -> dict:
    """Contrôles + résolution asset avant approbation.

    Le refus 609 part d'ici : aucune demande d'approbation n'est
    créée. Les choix dérivés sont figés dans ``y02_frozen`` pour
    que l'approbation couvre exactement ce qui sera exécuté.
    """
    op = params["ai_operation"]
    meta = OPERATIONS[op]
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise LocalFallbackError(
            "engine_unavailable",
            f"{op} : ffmpeg/ffprobe absent, fallback local "
            "impossible sur cette machine.")
    if meta["needs"] == "refus":
        raise LocalFallbackError(
            "separate_engine_unavailable",
            f"{op} (matrice {meta['matrix_id']}, "
            f"{meta['label_fr']}) : moteur séparé absent ; "
            f"requis : {meta['needed_fr']}. "
            "[non_promouvable : aucun artefact produit, aucune "
            "promotion matrice, rien téléchargé]")
    duration = params.get("duration_s")
    duration = 2.0 if duration is None else float(duration)
    if not 0.5 <= duration <= _MAX_TARGET_S:
        raise _invalid(
            f"{op} : duration_s {duration} hors "
            f"[0.5, {_MAX_TARGET_S:.0f}] (rendu local borné).")
    if op != "video_extend" and duration > 10.0:
        raise _invalid(
            f"{op} : duration_s {duration} > 10 s "
            "(rendu local borné).")
    frozen: dict[str, Any] = {
        "width": _WIDTH, "height": _HEIGHT, "fps": _FPS,
        "duration_s": round(duration, 3)}
    assets: dict[str, Any] = {}
    if meta["needs"] == "text":
        text = (params.get("text") or "").strip()
        if not text:
            raise _invalid(f"{op} : text requis (prompt local).")
        if len(text) > 500:
            raise _invalid(f"{op} : text > 500 caractères.")
        frozen["text"] = text
        frozen["seed"] = hashlib.sha256(
            text.encode("utf-8")).hexdigest()[:16]
    else:
        asset_id = params.get("asset_id")
        if not asset_id:
            raise _invalid(f"{op} : asset_id requis.")
        kind = "image" if meta["needs"] == "image" else "video"
        assets["source"] = resolve(asset_id, (kind,))
        info = probe(assets["source"][2])
        assets["probe"] = info
        if not info.width or not info.height:
            raise LocalFallbackError(
                "media_unreadable",
                f"{op} : asset sans dimensions mesurables.")
        frozen["source_width"] = info.width
        frozen["source_height"] = info.height
        if kind == "video":
            source_duration = float(info.duration_s or 0.0)
            if source_duration <= 0:
                raise LocalFallbackError(
                    "media_unreadable",
                    f"{op} : durée vidéo illisible.")
            frozen["source_duration_s"] = round(source_duration, 3)
            frozen["window_s"] = round(
                min(source_duration, _MAX_SOURCE_S), 3)
            if op == "video_extend" and \
                    duration <= source_duration:
                raise _invalid(
                    f"video_extend : duration_s {duration} doit "
                    f"dépasser la durée source mesurée "
                    f"({source_duration:.3f} s).")
    params["y02_frozen"] = frozen
    return assets


def _ffmpeg(args: list[str], *, timeout: int = 600) -> None:
    proc = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", *args],
        capture_output=True, timeout=timeout)
    if proc.returncode != 0:
        raise LocalFallbackError(
            "engine_failed",
            "ffmpeg a échoué : "
            + proc.stderr.decode("utf-8", "replace")[-400:])


def _probe_file(path: Path) -> dict[str, Any]:
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=codec_name,width,height",
         "-show_entries", "format=duration", "-of", "json",
         str(path)], capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise LocalFallbackError(
            "engine_failed", f"ffprobe illisible : {path.name}")
    data = json.loads(proc.stdout)
    stream = data["streams"][0] if data["streams"] else {}
    return {"codec": stream.get("codec_name"),
            "width": stream.get("width"),
            "height": stream.get("height"),
            "duration_s": round(
                float(data["format"].get("duration") or 0), 3)}


def _palette(seed_hex: str) -> list[tuple[int, int, int]]:
    rng = random.Random(int(seed_hex[:8], 16))
    base = rng.random()
    colors = []
    for i in range(5):
        r, g, b = colorsys.hsv_to_rgb(
            (base + i * 0.13) % 1.0, 0.65, 0.45 + 0.12 * i)
        colors.append((int(r * 255), int(g * 255), int(b * 255)))
    return colors


# --- Lot wave6 GENERATION : scène procédurale interprétée -------
# Le texte est interprété par mots-clés FR/EN (insensible aux
# accents) : chaque élément reconnu est dessiné de façon
# reconnaissable et animé dans le temps. Ce n'est pas un modèle
# génératif : aucun contenu hors de ce vocabulaire d'éléments
# n'est produit, et le résultat est étiqueté tel quel.
_SCENE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "soleil": ("soleil", "sun", "sunny", "ensoleille", "aube",
               "lever du soleil", "sunrise", "sunset",
               "coucher de soleil", "crepuscule"),
    "lune": ("lune", "moon", "lunaire"),
    "etoiles": ("etoile", "etoiles", "star", "stars", "nuit",
                "night", "galaxie", "galaxy", "cosmos", "espace",
                "space", "ciel etoile"),
    "mer": ("mer", "ocean", "sea", "vague", "vagues", "wave",
            "waves", "plage", "beach", "beaches", "lac", "lake",
            "riviere", "river", "eau", "water"),
    "montagne": ("montagne", "montagnes", "mountain", "mountains",
                 "sommet", "peak", "alpes", "volcan", "volcano",
                 "montagneux", "montagneuse"),
    "foret": ("foret", "forest", "arbre", "arbres", "tree",
              "trees", "bois", "jungle", "pin", "sapin",
              "forestier", "forestiere"),
    "ville": ("ville", "city", "cities", "immeuble", "building",
              "buildings", "urbain", "urban", "rue", "street",
              "maison", "house", "village"),
    "pluie": ("pluie", "rain", "orage", "storm", "averse",
              "pluvieux"),
    "neige": ("neige", "snow", "hiver", "winter", "flocon",
              "flocons", "snowflake", "neigeux", "neigeuse",
              "enneige", "enneigee"),
    "feu": ("feu", "fire", "flamme", "flammes", "flame", "flames",
            "incendie", "braise"),
    "coeur": ("coeur", "heart", "amour", "love"),
    "desert": ("desert", "sable", "sand", "dune", "dunes",
               "sahara"),
}

PROMOTED_WAVE6_IDS = frozenset({594, 595, 596, 597, 598, 600, 601})


def _normalize(text: str) -> str:
    # NFKD ne décompose pas les ligatures œ/æ : les étendre
    # d'abord (cœur -> coeur) pour matcher le vocabulaire.
    lowered = text.lower().replace("œ", "oe").replace("æ", "ae")
    decomposed = unicodedata.normalize("NFKD", lowered)
    plain = "".join(c for c in decomposed
                    if not unicodedata.combining(c))
    return " " + re.sub(r"[^a-z0-9]+", " ", plain).strip() + " "


_NEGATION_ARTICLES = frozenset(
    {"le", "la", "les", "un", "une", "des", "du", "the", "a",
     "an"})


def _is_negated(tokens: list[str], start: int) -> bool:
    """Négation immédiate devant le mot-clé : ``sans X``,
    ``no X``, ``pas de X`` (article optionnel entre les deux)."""
    j = start - 1
    if j >= 0 and tokens[j] in _NEGATION_ARTICLES:
        j -= 1
    if j < 0:
        return False
    if tokens[j] in ("sans", "no"):
        return True
    return j >= 1 and tokens[j - 1:j + 1] == ["pas", "de"]


def detect_scene_elements(text: str) -> list[str]:
    """Éléments de scène reconnus dans le texte (ordre stable).

    Une occurrence niée (sans/no/pas de juste devant) ne compte
    pas ; une occurrence positive du même élément l'emporte."""
    tokens = _normalize(text).split()

    def occurrences(words):
        for word in words:
            phrase = word.split()
            for variant in (phrase,
                            phrase[:-1] + [phrase[-1] + "s"]):
                size = len(variant)
                for start in range(len(tokens) - size + 1):
                    if tokens[start:start + size] == variant:
                        yield start, start + size

    # Zones niées : une expression multi-mots niée (« sans lever
    # du soleil ») couvre aussi le mot seul à l'intérieur.
    negated_spans = [
        (start, end)
        for words in _SCENE_KEYWORDS.values()
        for start, end in occurrences(words)
        if _is_negated(tokens, start)]
    elements = []
    for element, words in _SCENE_KEYWORDS.items():
        if any(not _is_negated(tokens, start)
               and not any(span_start <= start
                           and end <= span_end
                           for span_start, span_end
                           in negated_spans)
               for start, end in occurrences(words)):
            elements.append(element)
    return elements


def _scene_frame(seed_hex: str, text: str, index: int,
                 total: int, palette=None):
    """Image procédurale déterministe : scène interprétée par
    mots-clés, animée selon ``index/total`` ; sans mot-clé reconnu,
    formes abstraites mobiles seedées par le texte."""
    from PIL import Image, ImageDraw
    rng = random.Random(int(seed_hex[:8], 16))
    colors = palette or _palette(seed_hex)
    elements = detect_scene_elements(text)
    night = "etoiles" in elements or "lune" in elements
    phase = index / max(1, total)
    img = Image.new("RGB", (_WIDTH, _HEIGHT))
    draw = ImageDraw.Draw(img, "RGBA")
    if night:
        top, bottom = (8, 10, 38), (38, 30, 84)
    elif "soleil" in elements:
        top, bottom = (64, 128, 208), (252, 196, 110)
    elif palette:
        top, bottom = colors[0], colors[-1]
    else:
        top, bottom = colors[0], colors[-1]
    for y in range(_HEIGHT):
        t = y / max(1, _HEIGHT - 1)
        draw.line([(0, y), (_WIDTH, y)], fill=tuple(
            int(top[c] + (bottom[c] - top[c]) * t)
            for c in range(3)))

    if "etoiles" in elements:
        star_rng = random.Random(int(seed_hex[:8], 16) ^ 0x57A2)
        for _ in range(90):
            sx = star_rng.uniform(0, _WIDTH)
            sy = star_rng.uniform(0, _HEIGHT * 0.72)
            twinkle = 0.45 + 0.55 * abs(math.sin(
                2 * math.pi * (phase + star_rng.random())))
            level = int(255 * twinkle)
            draw.ellipse([sx - 1.4, sy - 1.4, sx + 1.4, sy + 1.4],
                         fill=(level, level, int(level * 0.92), 255))
    if "lune" in elements:
        mx = _WIDTH * (0.78 - 0.1 * phase)
        my = _HEIGHT * 0.24
        draw.ellipse([mx - 20, my - 20, mx + 20, my + 20],
                     fill=(238, 240, 220, 255))
        draw.ellipse([mx - 6, my - 24, mx + 30, my + 16],
                     fill=(*top, 255))
    if "soleil" in elements or not elements:
        sun_x = _WIDTH * (0.15 + 0.7 * phase)
        sun_y = _HEIGHT * (0.72 - 0.45 * math.sin(math.pi * phase))
        for k in range(8):
            angle = 2 * math.pi * (k / 8 + phase * 0.25)
            draw.line(
                [(sun_x + 26 * math.cos(angle),
                  sun_y + 26 * math.sin(angle)),
                 (sun_x + 38 * math.cos(angle),
                  sun_y + 38 * math.sin(angle))],
                fill=(255, 214, 90, 220), width=3)
        draw.ellipse([sun_x - 22, sun_y - 22, sun_x + 22, sun_y + 22],
                     fill=(255, 230, 150, 255))
    if "montagne" in elements:
        horizon = _HEIGHT * 0.82
        for i, (peak_x, peak_h) in enumerate(
                [(0.18, 0.52), (0.48, 0.68), (0.8, 0.46)]):
            px, ph = _WIDTH * peak_x, _HEIGHT * peak_h
            shade = (86 + 26 * i, 92 + 22 * i, 122 + 18 * i)
            draw.polygon([(px - _WIDTH * 0.24, horizon),
                          (px, horizon - ph),
                          (px + _WIDTH * 0.24, horizon)],
                         fill=(*shade, 255))
            cap = ph * 0.24
            draw.polygon([(px - cap * 0.55, horizon - ph + cap),
                          (px, horizon - ph),
                          (px + cap * 0.55, horizon - ph + cap)],
                         fill=(245, 248, 255, 255))
    if "desert" in elements:
        for i, base_y in enumerate((0.72, 0.84)):
            points = [(x, _HEIGHT * base_y + 10 * math.sin(
                x / 46 + i * 2 + phase * 2))
                for x in range(0, _WIDTH + 16, 16)]
            draw.polygon(points + [(_WIDTH, _HEIGHT), (0, _HEIGHT)],
                         fill=((232 - 30 * i, 184 - 26 * i,
                                106 - 18 * i, 255)))
    if "mer" in elements:
        sea_top = _HEIGHT * 0.66
        draw.rectangle([0, sea_top, _WIDTH, _HEIGHT],
                       fill=(22, 96, 168, 255))
        for row in range(4):
            wy = sea_top + 8 + row * 13
            points = [(x, wy + 3.5 * math.sin(
                x / 22 + phase * 4 * math.pi + row))
                for x in range(0, _WIDTH + 8, 8)]
            draw.line(points, fill=(170, 220, 250, 230), width=2)
    if "foret" in elements:
        tree_rng = random.Random(int(seed_hex[:8], 16) ^ 0xF02E)
        for _ in range(9):
            tx = tree_rng.uniform(8, _WIDTH - 8)
            th = tree_rng.uniform(38, 74)
            sway = 3 * math.sin(2 * math.pi * phase + tx)
            base = _HEIGHT * 0.9
            draw.rectangle([tx - 3, base - th * 0.3, tx + 3, base],
                           fill=(96, 64, 38, 255))
            for level in range(3):
                width = th * (0.42 - 0.1 * level)
                ty = base - th * (0.3 + 0.24 * level)
                draw.polygon(
                    [(tx - width, ty), (tx + sway, ty - th * 0.34),
                     (tx + width, ty)],
                    fill=(34, 112 + 18 * level, 52, 255))
    if "ville" in elements:
        city_rng = random.Random(int(seed_hex[:8], 16) ^ 0xC17A)
        x = 4.0
        while x < _WIDTH - 18:
            bw = city_rng.uniform(24, 44)
            bh = city_rng.uniform(46, 108)
            base = _HEIGHT * 0.92
            shade = city_rng.randint(48, 96)
            draw.rectangle([x, base - bh, x + bw, base],
                           fill=(shade, shade + 8, shade + 30, 255))
            for wy in range(int(base - bh) + 8, int(base) - 8, 13):
                for wx in range(int(x) + 5, int(x + bw) - 5, 11):
                    lit = city_rng.random() < 0.55
                    flicker = lit and (phase * 7 + wx + wy) % 3 < 2.4
                    draw.rectangle(
                        [wx, wy, wx + 5, wy + 7],
                        fill=(255, 214, 110, 255) if flicker
                        else (30, 36, 58, 255))
            x += bw + 5
    if "feu" in elements:
        fire_rng = random.Random(int(seed_hex[:8], 16) ^ 0xF12E)
        for _ in range(7):
            fx = fire_rng.uniform(30, _WIDTH - 30)
            fh = fire_rng.uniform(36, 70) * (
                0.82 + 0.3 * abs(math.sin(
                    2 * math.pi * phase * 2 + fx)))
            base = _HEIGHT * 0.92
            for scale, color in ((1.0, (232, 92, 24, 235)),
                                 (0.62, (248, 160, 40, 240)),
                                 (0.34, (255, 226, 130, 255))):
                w = fh * 0.34 * scale
                draw.polygon(
                    [(fx - w, base), (fx, base - fh * scale),
                     (fx + w, base)], fill=color)
    if "coeur" in elements:
        pulse = 1 + 0.14 * math.sin(2 * math.pi * phase * 2)
        cx, cy, r = _WIDTH / 2, _HEIGHT * 0.46, 34 * pulse
        points = []
        for k in range(60):
            t = 2 * math.pi * k / 60
            hx = 16 * math.sin(t) ** 3
            hy = (13 * math.cos(t) - 5 * math.cos(2 * t)
                  - 2 * math.cos(3 * t) - math.cos(4 * t))
            points.append((cx + hx * r / 16, cy - hy * r / 16))
        draw.polygon(points, fill=(228, 48, 84, 255))
    if "pluie" in elements:
        rain_rng = random.Random(int(seed_hex[:8], 16) ^ 0x9A11)
        fall = (phase * _HEIGHT * 2.4) % _HEIGHT
        for _ in range(110):
            rx = rain_rng.uniform(0, _WIDTH)
            ry = (rain_rng.uniform(0, _HEIGHT) + fall) % _HEIGHT
            draw.line([(rx, ry), (rx - 3, ry + 11)],
                      fill=(190, 220, 250, 200), width=1)
    if "neige" in elements:
        snow_rng = random.Random(int(seed_hex[:8], 16) ^ 0x51E6)
        fall = (phase * _HEIGHT * 0.9) % _HEIGHT
        for _ in range(90):
            sx = snow_rng.uniform(0, _WIDTH) + 6 * math.sin(
                2 * math.pi * phase + _phase_seed(snow_rng))
            sy = (snow_rng.uniform(0, _HEIGHT) + fall) % _HEIGHT
            draw.ellipse([sx - 2, sy - 2, sx + 2, sy + 2],
                         fill=(250, 252, 255, 240))
    if not elements:
        for i in range(7):
            cx = rng.uniform(0, _WIDTH)
            cy = rng.uniform(0, _HEIGHT)
            radius = rng.uniform(14, 52)
            drift = math.sin(2 * math.pi * (phase + i / 7)) * 26
            color = colors[i % len(colors)]
            draw.ellipse(
                [cx - radius + drift, cy - radius,
                 cx + radius + drift, cy + radius],
                fill=(*color, 150))
    label = text[:48]
    draw.rectangle([0, _HEIGHT - 24, _WIDTH, _HEIGHT],
                   fill=(0, 0, 0, 140))
    draw.text((8, _HEIGHT - 18), label, fill=(255, 255, 255))
    return img


def _phase_seed(rng) -> float:
    return rng.random() * 6.28


def _mean_abs_diff(img_a, img_b) -> float:
    """Écart moyen absolu RGB entre deux images (mesure)."""
    a = list(img_a.convert("RGB").resize((_WIDTH, _HEIGHT))
             .getdata())
    b = list(img_b.convert("RGB").resize((_WIDTH, _HEIGHT))
             .getdata())
    total = sum(abs(x[c] - y[c]) for x, y in zip(a, b)
                for c in range(3))
    return round(total / max(1, len(a) * 3), 3)



def _frame_stats(img) -> dict[str, Any]:
    from PIL import ImageStat
    rgb = img.convert("RGB")
    stat = ImageStat.Stat(rgb)
    return {"width": rgb.size[0], "height": rgb.size[1],
            "mean_rgb": [round(v, 2) for v in stat.mean],
            "color_stddev_mean": round(
                sum(stat.stddev) / 3, 2)}


def _saturation(img) -> float:
    hsv = img.convert("HSV")
    data = list(hsv.getchannel("S").getdata())
    return round(sum(data) / max(1, len(data)) / 255, 4)


def _extract_frame(source: Path, at_s: float, out: Path) -> Path:
    _ffmpeg(["-ss", f"{max(0.0, at_s):.3f}", "-i", str(source),
             "-frames:v", "1", str(out)])
    if not out.is_file() or out.stat().st_size == 0:
        raise LocalFallbackError(
            "engine_failed",
            f"Extraction d'image impossible à {at_s:.3f} s.")
    return out


def _encode_frames(frames_dir: Path, out: Path) -> None:
    _ffmpeg(["-framerate", str(_FPS), "-i",
             str(frames_dir / "f%04d.png"),
             "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-r", str(_FPS), str(out)])


def _result(op: str, artifacts: list[dict], payload: dict,
            limits: list[str]) -> dict:
    meta = OPERATIONS[op]
    return {
        "ai_operation": op,
        "matrix_id": meta["matrix_id"],
        "algorithm": {"kind": "deterministe_local_non_ia",
                      "name": meta["algorithm"],
                      "cloud": False, "llm": False,
                      "separate_ai_engine_present": False},
        "fallback_local_reel": True,
        "generation_locale_procedurale": True,
        "ai_cloud": False,
        "promotable_fallback_local": True,
        "matrix_promotable": meta["matrix_id"]
        in PROMOTED_WAVE6_IDS,
        "promotion_note_fr": (
            "Lot wave6 GENERATION : génération locale "
            "procédurale réelle mesurée par appel MCP, promue "
            "bornée avec ce libellé-limite exact ; ce n'est "
            "pas une IA cloud ni un modèle génératif."
            if meta["matrix_id"] in PROMOTED_WAVE6_IDS else
            "Fallback local réel prouvé par appel MCP ; hors "
            "lot wave6 GENERATION, ne pas promouvoir l'ID "
            "matrice comme moteur IA/cloud/matériel sans vrai "
            "moteur séparé provisionné et prouvé."),
        "artifact": artifacts[0] if artifacts else None,
        "artifacts": artifacts,
        "result": payload,
        "limits_fr": limits,
        "published": False,
    }


def execute_operation(params: dict, bundle: Path, doc: dict,
                      assets: dict, work: Path,
                      publish: Callable) -> dict:
    """Exécute l'opération approuvée ; ``publish(path, kind, fmt,
    measurements) -> artifact`` publie dans bundle/exports/."""
    from PIL import Image
    op = params["ai_operation"]
    frozen = params.get("y02_frozen") or {}
    duration = float(frozen.get("duration_s") or 2.0)
    total_frames = max(2, int(round(duration * _FPS)))
    payload: dict[str, Any] = {
        "output": {"width": _WIDTH, "height": _HEIGHT,
                   "duration_s": duration}}
    if frozen.get("source_duration_s") is not None:
        payload["source"] = {
            "width": frozen["source_width"],
            "height": frozen["source_height"],
            "duration_s": frozen["source_duration_s"]}
    artifacts: list[dict] = []
    limits: list[str] = []
    produced: Path
    kind = fmt = ""

    if op in ("video_generate_text", "image_generate",
              "animation_generate"):
        seed, text = frozen["seed"], frozen["text"]
        elements = detect_scene_elements(text)
        payload.update({"text": text, "seed": seed,
                        "scene_elements": elements,
                        "scene_interpretation": (
                            "mots_cles_fr_en" if elements
                            else "formes_abstraites_seedees")})
        frames = [_scene_frame(seed, text, i, total_frames)
                  for i in range(total_frames)]
        payload["frame"] = _frame_stats(frames[len(frames) // 2])
        payload["frame_motion_mean_abs_diff"] = _mean_abs_diff(
            frames[0], frames[len(frames) // 2])
        if op == "image_generate":
            produced = work / "image_generee.png"
            frames[0].save(produced)
            kind, fmt = "local_image_generated", "png"
            payload["output"] = {"width": _WIDTH,
                                 "height": _HEIGHT}
        elif op == "animation_generate":
            produced = work / "animation.gif"
            frames[0].save(
                produced, save_all=True,
                append_images=frames[1:],
                duration=int(1000 / _FPS), loop=0)
            kind, fmt = "local_animation_generated", "gif"
            payload["frames"] = len(frames)
        else:
            frames_dir = work / "frames"
            frames_dir.mkdir()
            for i, frame in enumerate(frames):
                frame.save(frames_dir / f"f{i:04d}.png")
            produced = work / "video_generee.mp4"
            _encode_frames(frames_dir, produced)
            kind, fmt = "local_video_generated", "mp4"
            payload["output"].update(_probe_file(produced))
        limits = ["Génération procédurale locale déterministe "
                  "(seed du texte) : aucun modèle génératif, "
                  "aucun cloud, texte interprété seulement par "
                  "mots-clés FR/EN bornés (12 éléments), aucun "
                  "contenu sémantique hors vocabulaire."]

    elif op == "video_generate_image":
        source = assets["source"][2]
        produced = work / "video_depuis_image.mp4"
        zoom = (f"scale=1280:720,zoompan="
                f"z='min(zoom+0.002,1.35)'"
                f":x='iw/2-(iw/zoom/2)+on*1.2'"
                f":y='ih/2-(ih/zoom/2)-on*0.6'"
                f":d={total_frames}:s={_WIDTH}x{_HEIGHT}"
                f":fps={_FPS}")
        _ffmpeg(["-loop", "1", "-i", str(source), "-vf", zoom,
                 "-t", f"{duration:.3f}", "-c:v", "libx264",
                 "-pix_fmt", "yuv420p", str(produced)])
        kind, fmt = "local_video_from_image", "mp4"
        payload["output"].update(_probe_file(produced))
        frame = _extract_frame(produced, duration / 2,
                               work / "frame.png")
        with Image.open(frame) as img:
            payload["frame"] = _frame_stats(img)
        first = _extract_frame(produced, 0.0, work / "f0.png")
        last = _extract_frame(produced, max(0.0, duration - 0.15),
                              work / "f1.png")
        with Image.open(first) as a, Image.open(last) as b:
            payload["frame_motion_mean_abs_diff"] = \
                _mean_abs_diff(a, b)
        payload["camera"] = {"zoom_from": 1.0, "zoom_to": 1.35,
                             "pan": "droite_haut"}
        limits = ["Vidéo générée localement depuis l'image "
                  "fournie par animation caméra Ken Burns "
                  "zoom+pan (zoompan) : aucun contenu nouveau "
                  "généré par un modèle, aucune IA cloud."]

    elif op in ("video_generate_video", "old_video_restore",
                "colorize_bw", "video_generate_complementary",
                "video_extend"):
        source = assets["source"][2]
        window = float(frozen["window_s"])
        if op == "video_generate_video":
            produced = work / "video_variante.mp4"
            _ffmpeg(["-t", f"{window:.3f}", "-i", str(source),
                     "-vf", f"scale={_WIDTH}:{_HEIGHT},"
                            "eq=saturation=1.6:contrast=1.15,"
                            "hue=h=25,unsharp=5:5:0.8",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-an", str(produced)])
            kind, fmt = "local_video_variant", "mp4"
            mid = window / 2
            before = _extract_frame(source, mid, work / "av.png")
            after = _extract_frame(produced, mid, work / "ap.png")
            with Image.open(before) as a, Image.open(after) as b:
                a_rgb = a.convert("RGB").resize((_WIDTH, _HEIGHT))
                b_rgb = b.convert("RGB")
                pairs = list(zip(a_rgb.getdata(),
                                 b_rgb.getdata()))
                payload["frame_mean_abs_diff_rgb"] = [
                    round(sum(abs(x[c] - y[c]) for x, y in pairs)
                          / len(pairs), 2)
                    for c in range(3)]
                payload["frame_mean_abs_diff_rgb_max"] = max(
                    payload["frame_mean_abs_diff_rgb"])
                payload["frame"] = _frame_stats(b_rgb)
            limits = ["Nouvelle vidéo générée localement "
                      "depuis la source : variante stylisée "
                      "déterministe mesurée, aucune "
                      "régénération sémantique, aucune IA "
                      "cloud."]
        elif op == "old_video_restore":
            produced = work / "video_restauree.mp4"
            _ffmpeg(["-t", f"{window:.3f}", "-i", str(source),
                     "-vf", f"scale={_WIDTH}:{_HEIGHT},"
                            "hqdn3d=12:9:18:13.5,deflicker,"
                            "eq=contrast=1.03:brightness=0.01",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-an", str(produced)])
            kind, fmt = "local_video_restored", "mp4"

            def temporal_diff(path: Path) -> float:
                t0 = max(0.0, window / 2 - 0.05)
                f1 = _extract_frame(path, t0, work / "t1.png")
                f2 = _extract_frame(path, t0 + 0.1,
                                    work / "t2.png")
                with Image.open(f1) as a, Image.open(f2) as b:
                    ga = list(a.convert("L").resize(
                        (_WIDTH, _HEIGHT)).getdata())
                    gb = list(b.convert("L").resize(
                        (_WIDTH, _HEIGHT)).getdata())
                return round(
                    sum(abs(x - y) for x, y in zip(ga, gb))
                    / len(ga), 3)

            payload["temporal_diff_before"] = temporal_diff(source)
            payload["temporal_diff_after"] = temporal_diff(produced)
            limits = ["Pipeline de débruitage ffmpeg mesuré : "
                      "aucun modèle de restauration IA, les "
                      "détails perdus ne sont pas reconstruits."]
        elif op == "colorize_bw":
            frames_dir = work / "frames"
            frames_dir.mkdir()
            _ffmpeg(["-t", f"{window:.3f}", "-i", str(source),
                     "-vf", f"fps={_FPS},scale={_WIDTH}:{_HEIGHT}",
                     str(frames_dir / "f%04d.png")])
            paths = sorted(frames_dir.glob("f*.png"))
            if not paths:
                raise LocalFallbackError(
                    "engine_failed", "Aucune frame extraite.")
            # Palette luma : ombres bleues, tons moyens chauds,
            # hautes lumières dorées (LUT locale, non sémantique).
            stops = [(0, (24, 32, 72)), (96, (112, 84, 72)),
                     (170, (196, 144, 104)), (255, (248, 224, 176))]
            lut = []
            for value in range(256):
                for (v0, c0), (v1, c1) in zip(stops, stops[1:]):
                    if v0 <= value <= v1:
                        t = (value - v0) / max(1, v1 - v0)
                        lut.append(tuple(int(
                            c0[c] + (c1[c] - c0[c]) * t)
                            for c in range(3)))
                        break
            with Image.open(paths[len(paths) // 2]) as img:
                payload["saturation_before"] = _saturation(img)
            for path in paths:
                with Image.open(path) as img:
                    gray = img.convert("L")
                colored = Image.merge("RGB", tuple(
                    gray.point([lut[v][c] for v in range(256)])
                    for c in range(3)))
                colored.save(path)
            with Image.open(paths[len(paths) // 2]) as img:
                payload["saturation_after"] = _saturation(img)
                payload["frame"] = _frame_stats(img)
            produced = work / "video_colorisee.mp4"
            _encode_frames(frames_dir, produced)
            kind, fmt = "local_video_colorized", "mp4"
            limits = ["Colorisation par LUT locale selon la "
                      "luminance : aucune compréhension "
                      "sémantique des objets/couleurs réelles."]
        elif op == "video_generate_complementary":
            frame = _extract_frame(source, window / 2,
                                   work / "source.png")
            with Image.open(frame) as img:
                mean = _frame_stats(img)["mean_rgb"]
                quantized = img.convert("RGB").resize(
                    (80, 45)).quantize(colors=5)
                raw_palette = quantized.getpalette() or []
                counts = sorted(quantized.getcolors() or [],
                                reverse=True)
                palette = [tuple(raw_palette[i * 3:i * 3 + 3])
                           for _count, i in counts[:5]]
            while len(palette) < 5:
                palette.append(palette[-1] if palette
                               else (64, 64, 64))
            payload["source_mean_rgb"] = mean
            payload["source_dominant_rgb"] = [
                list(color) for color in palette]
            seed = hashlib.sha256(
                f"complement-{mean}".encode()).hexdigest()[:16]
            frames_dir = work / "frames"
            frames_dir.mkdir()
            for i in range(total_frames):
                _scene_frame(seed, "séquence complémentaire",
                             i, total_frames,
                             palette=palette).save(
                                 frames_dir / f"f{i:04d}.png")
            produced = work / "sequence_complementaire.mp4"
            _encode_frames(frames_dir, produced)
            kind, fmt = "local_complementary_sequence", "mp4"
            out_frame = _extract_frame(
                produced, duration / 2, work / "broll.png")
            with Image.open(out_frame) as img:
                out_mean = _frame_stats(img)["mean_rgb"]
            payload["output_mean_rgb"] = out_mean
            payload["mean_rgb_distance_source_output"] = round(
                math.sqrt(sum((mean[c] - out_mean[c]) ** 2
                              for c in range(3))), 2)
            limits = ["Séquence complémentaire locale : B-roll "
                      "procédural accordé à la palette dominante "
                      "mesurée de la source ; aucun contenu "
                      "sémantiquement complémentaire généré par "
                      "un modèle, aucune IA cloud."]
        else:  # video_extend
            pingpong = work / "pingpong.mp4"
            _ffmpeg(["-t", f"{window:.3f}", "-i", str(source),
                     "-filter_complex",
                     f"[0:v]scale={_WIDTH}:{_HEIGHT},split[a][b];"
                     "[b]reverse[r];[a][r]concat=n=2:v=1:a=0[v]",
                     "-map", "[v]", "-c:v", "libx264",
                     "-pix_fmt", "yuv420p", "-an", str(pingpong)])
            produced = work / "video_etendue.mp4"
            _ffmpeg(["-stream_loop", "-1", "-i", str(pingpong),
                     "-t", f"{duration:.3f}", "-c:v", "libx264",
                     "-pix_fmt", "yuv420p", "-an", str(produced)])
            kind, fmt = "local_video_extended", "mp4"
            cycle_s = round(2 * window, 3)
            payload["loop"] = {
                "mode": "ping_pong",
                "cycle_s": cycle_s,
                "repetitions": math.ceil(duration / cycle_s),
                "target_duration_s": duration}
            limits = ["Extension locale par boucle ping-pong "
                      "réelle jusqu'à la durée cible mesurée : "
                      "aucune frame prédite par un modèle, "
                      "aucune IA cloud, le contenu se répète en "
                      "aller-retour."]
        payload["output"].update(_probe_file(produced))
    else:  # pragma: no cover - enum fermé côté registre
        raise _invalid(f"{op} : opération y02 inconnue.")

    artifacts.append(publish(
        produced, kind, fmt,
        {"matrix_id": OPERATIONS[op]["matrix_id"],
         "output": payload["output"]}))
    report = work / "rapport_y02.json"
    report.write_text(json.dumps(
        {"ai_operation": op,
         "matrix_id": OPERATIONS[op]["matrix_id"],
         "algorithm": OPERATIONS[op]["algorithm"],
         "result": payload, "limits_fr": limits},
        ensure_ascii=False, indent=2), encoding="utf-8")
    artifacts.append(publish(
        report, "local_fallback_report", "json",
        {"matrix_id": OPERATIONS[op]["matrix_id"]}))
    return _result(op, artifacts, payload, limits)
