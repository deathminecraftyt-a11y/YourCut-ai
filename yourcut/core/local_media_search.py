"""Recherches médias locales (lot wave2-y01, 2026-12-27).

IDs MATRICE ``moteur_separe`` < 500 faisables sans moteur externe,
en repli local réel et honnête, branchés sur l'outil existant
``yourcut.asset_list`` (paramètre ``local_search``) :

- 92 recherche par personne : étiquettes manuelles consenties
  ``personne:<nom>`` posées via ``yourcut.media_organize`` ;
  aucune reconnaissance faciale, aucun gabarit, aucune détection.
- 93 recherche par contenu visuel : histogramme couleur RGB 4x4x4
  mesuré sur les pixels réellement décodés localement (Pillow,
  déjà utilisé par YourCut), similarité par intersection
  d'histogrammes normalisés. Ce n'est pas un modèle IA sémantique :
  deux images de même palette se ressemblent, le sens n'est pas lu.
- 94 recherche par mots prononcés : index des cues de sous-titres
  déjà présentes dans le bundle (tous les mots, sans accents ni
  casse), hits horodatés en ms/ticks. Aucune transcription audio.
- 95 recherche par scène : coupures mesurées par différence
  moyenne absolue (0..1) entre aperçus stockés successifs du
  bundle (``previews/``), seuil fourni. Aucun décodage vidéo :
  la cadence d'échantillonnage est celle des aperçus stockés.

Bornes : entrées fermées validées, fichiers décodés bornés en
taille et en pixels, aucun chemin libre en entrée ni en sortie.
"""
from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import Any, Mapping

__all__ = ["validate_local_search", "person_tag_match",
           "image_histogram", "histogram_similarity",
           "spoken_hits", "scene_cuts"]

_KEYS = {"person", "visual_reference_asset_id",
         "visual_min_similarity", "spoken_words", "scene_threshold"}
_MAX_FILE_BYTES = 20 * 1024 * 1024
_MAX_PIXELS = 40_000_000
_SAMPLE = 64  # côté max de l'échantillon décodé


def fold(value: str) -> str:
    nfkd = unicodedata.normalize("NFKD", value)
    return "".join(c for c in nfkd
                   if not unicodedata.combining(c)).casefold().strip()


def _bounded_str(value: Any, name: str, max_len: int) -> str:
    if not isinstance(value, str) or not value.strip() \
            or len(value.strip()) > max_len:
        raise ValueError(
            f"local_search.{name} : texte de 1 à {max_len} "
            "caractères attendu.")
    return value.strip()


def _unit(value: Any, name: str) -> float:
    if isinstance(value, bool) \
            or not isinstance(value, (int, float)) \
            or not 0.0 <= float(value) <= 1.0:
        raise ValueError(
            f"local_search.{name} : nombre entre 0 et 1 attendu.")
    return float(value)


def validate_local_search(raw: Any) -> dict[str, Any]:
    """Valide l'objet fermé ``local_search`` (au moins un critère)."""
    if not isinstance(raw, Mapping) or not raw:
        raise ValueError(
            "local_search : objet non vide attendu "
            "(person, visual_reference_asset_id, spoken_words "
            "ou scene_threshold).")
    unknown = sorted(set(raw) - _KEYS)
    if unknown:
        raise ValueError(
            "local_search : clé(s) non autorisée(s) : "
            + ", ".join(unknown) + ".")
    clean: dict[str, Any] = {}
    if "person" in raw:
        clean["person"] = _bounded_str(raw["person"], "person", 80)
    if "visual_reference_asset_id" in raw:
        clean["visual_reference_asset_id"] = _bounded_str(
            raw["visual_reference_asset_id"],
            "visual_reference_asset_id", 128)
    if "visual_min_similarity" in raw:
        if "visual_reference_asset_id" not in clean:
            raise ValueError(
                "local_search.visual_min_similarity exige "
                "visual_reference_asset_id.")
        clean["visual_min_similarity"] = _unit(
            raw["visual_min_similarity"], "visual_min_similarity")
    if "spoken_words" in raw:
        clean["spoken_words"] = _bounded_str(
            raw["spoken_words"], "spoken_words", 200)
    if "scene_threshold" in raw:
        clean["scene_threshold"] = _unit(
            raw["scene_threshold"], "scene_threshold")
    if not ({"person", "visual_reference_asset_id", "spoken_words",
             "scene_threshold"} & set(clean)):
        raise ValueError("local_search : aucun critère de recherche.")
    return clean


def person_tag_match(tags: list[str], person: str) -> bool:
    """Vrai si une étiquette manuelle ``personne:<nom>`` correspond."""
    wanted = fold(person)
    for tag in tags:
        folded = fold(tag)
        if folded.startswith("personne:") \
                and folded[len("personne:"):].strip() == wanted:
            return True
    return False


def _load_sample(path: Path):
    """Échantillon RGB borné décodé localement, ou None honnête."""
    try:
        if path.stat().st_size > _MAX_FILE_BYTES:
            return None
        from PIL import Image
        with Image.open(path) as img:
            if img.width * img.height > _MAX_PIXELS:
                return None
            sample = img.convert("RGB")
            sample.thumbnail((_SAMPLE, _SAMPLE))
            return list(sample.getdata())
    except Exception:  # illisible/non-image = non mesuré, jamais inventé
        return None


def image_histogram(path: Path) -> dict[str, Any] | None:
    """Histogramme RGB 4x4x4 normalisé + couleur moyenne mesurés."""
    pixels = _load_sample(path)
    if not pixels:
        return None
    bins = [0.0] * 64
    sums = [0, 0, 0]
    for r, g, b in pixels:
        bins[(r >> 6) * 16 + (g >> 6) * 4 + (b >> 6)] += 1.0
        sums[0] += r
        sums[1] += g
        sums[2] += b
    total = float(len(pixels))
    return {"bins": [value / total for value in bins],
            "mean_rgb": [round(s / total, 2) for s in sums]}


def histogram_similarity(a: dict[str, Any],
                         b: dict[str, Any]) -> float:
    """Similarité 0..1 : moitié intersection d'histogrammes,
    moitié proximité des couleurs moyennes mesurées (évite le
    tout-ou-rien des cases voisines sur couleurs pleines)."""
    import math
    intersection = sum(min(x, y)
                       for x, y in zip(a["bins"], b["bins"]))
    distance = math.dist(a["mean_rgb"], b["mean_rgb"]) / 441.673
    return round(0.5 * intersection + 0.5 * (1.0 - distance), 4)


def spoken_hits(captions: list[dict[str, Any]], words: str,
                ticks_per_second: int) -> list[dict[str, Any]]:
    """Cues contenant tous les mots cherchés (pliés), horodatées."""
    wanted = fold(words).split()
    hits = []
    for track in captions:
        cues = track.get("cues")
        if not isinstance(cues, list):
            continue
        for cue in cues:
            if not isinstance(cue, dict) \
                    or not isinstance(cue.get("text"), str):
                continue
            folded = fold(cue["text"])
            if not all(word in folded for word in wanted):
                continue
            start = cue.get("start_ticks")
            end = cue.get("end_ticks")
            hits.append({
                "track_id": track.get("id"),
                "cue_id": cue.get("id"),
                "text": cue["text"][:500],
                "start_ticks": start if isinstance(start, int) else None,
                "end_ticks": end if isinstance(end, int) else None,
                "start_ms": round(start * 1000 / ticks_per_second)
                if isinstance(start, int) else None,
                "end_ms": round(end * 1000 / ticks_per_second)
                if isinstance(end, int) else None,
            })
    hits.sort(key=lambda h: (h["start_ticks"] is None,
                             h["start_ticks"] or 0))
    return hits[:200]


def scene_cuts(frame_paths: list[Path],
               threshold: float) -> dict[str, Any]:
    """Coupures entre aperçus successifs (diff. moyenne 0..1)."""
    samples = []
    for path in frame_paths:
        pixels = _load_sample(path)
        if pixels:
            samples.append(pixels)
    cuts = []
    for index in range(1, len(samples)):
        prev, cur = samples[index - 1], samples[index]
        count = min(len(prev), len(cur))
        if not count:
            continue
        diff = sum(abs(prev[i][c] - cur[i][c])
                   for i in range(count) for c in range(3)) \
            / (count * 3 * 255)
        if diff >= threshold:
            cuts.append({"frame_index": index,
                         "mean_abs_diff": round(diff, 4)})
    return {"frames_measured": len(samples), "cuts": cuts}
