"""Multicam bundle natif (L16, 2026-12-23) : sync audio + timeline aplatie.

Portée honnête : ce module ne pilote pas le moteur FilmCraft
(``clip.createMulticam``/``multicam.*`` restent non allowlistés,
aucun binaire ``filmcraft-cli`` ni pont asset->ItemId sur cette
machine — voir rapport L16). Il crée dans le bundle YourCut une
nouvelle timeline multicam **aplatie** : les angles sont
synchronisés (forme d'onde audio mesurée par ffmpeg, corrélation
d'enveloppe RMS) puis les coupes demandées deviennent des clips
vidéo séquentiels V1 dont ``source_in`` porte l'offset de sync de
l'angle actif. Le rendu local existant (``jobs_render`` : clips
vidéo séquentiels + clips audio additionnels) rend donc le
multicam tel quel, mesurable au pixel. La structure multicam
(angles, offsets, scores, coupes) est conservée dans la section
``multicam`` du document et relue par ``multicam_get`` ; ce n'est
pas une structure multicam FilmCraft éditable angle par angle
dans l'UI Craft — les coupes sont figées à la création, un
nouveau ``multicam_create`` refait une timeline.

Aucun faux succès : sync audio non fiable (score < seuil),
asset sans audio/vidéo, durées sans recouvrement commun, coupes
hors bornes ou angle inconnu = refus typé avant approbation
(``_check_write``) et avant exécution, rien n'est écrit.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import struct
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "MulticamError", "HOP_MS", "MAX_ANGLES", "MAX_CUTS",
    "SYNC_SCORE_MIN", "audio_envelope", "waveform_lag",
    "plan_multicam", "apply_multicam", "multicam_get",
]

TICKS_PER_MS = 254_016_000_000 // 1000
HOP_MS = 25                 # pas d'enveloppe : précision ±25 ms
_SAMPLE_RATE = 8000
_WINDOW = _SAMPLE_RATE * HOP_MS // 1000   # 200 échantillons
_ANALYSIS_MAX_S = 120       # sync mesurée sur les 120 premières s
_MAX_LAG_MS = 30_000        # décalage caméra borné à ±30 s
MAX_ANGLES = 9
MAX_CUTS = 200
SYNC_SCORE_MIN = 0.5


class MulticamError(ValueError):
    """Refus typé : ``code`` stable, message FR, aucun chemin."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _bad(message: str) -> MulticamError:
    return MulticamError("invalid_multicam", message)


# ----------------------------------------------------------------------
# Sync forme d'onde (159) : enveloppe RMS ffmpeg + corrélation bornée
# ----------------------------------------------------------------------

def audio_envelope(path: Path) -> list[float]:
    """Enveloppe RMS 25 ms de la piste audio, 120 s max, bornée.

    Décodage ffmpeg confiné par ``run_bounded`` (pas de shell,
    environnement expurgé, plafond stdout). Asset sans audio ou
    décodage vide = refus typé, jamais une enveloppe inventée.
    """
    from yourcut.engines._proc import ProcError, run_bounded
    max_bytes = _ANALYSIS_MAX_S * _SAMPLE_RATE * 2 + 4096
    try:
        proc = run_bounded(
            ["ffmpeg", "-hide_banner", "-nostdin",
             "-protocol_whitelist", "file", "-i", str(path),
             "-map", "0:a:0", "-vn", "-ac", "1",
             "-ar", str(_SAMPLE_RATE), "-t", str(_ANALYSIS_MAX_S),
             "-f", "s16le", "pipe:1"],
            timeout_s=180, binary=True,
            max_stdout_bytes=max_bytes)
    except (OSError, ProcError) as exc:
        raise MulticamError(
            "engine_unavailable",
            f"Décodage audio impossible (ffmpeg) : {exc}") from exc
    raw = proc.stdout if isinstance(proc.stdout, bytes) else b""
    if proc.returncode != 0 or len(raw) < _WINDOW * 2 * 4:
        raise MulticamError(
            "media_unreadable",
            "Piste audio absente ou trop courte pour la "
            "synchronisation multicam (method=audio).")
    count = len(raw) // 2
    samples = struct.unpack(f"<{count}h", raw[:count * 2])
    envelope = []
    for start in range(0, count - _WINDOW + 1, _WINDOW):
        window = samples[start:start + _WINDOW]
        envelope.append(math.sqrt(
            sum(s * s for s in window) / _WINDOW) / 32768.0)
    if not envelope or max(envelope) <= 0.0:
        raise MulticamError(
            "multicam_sync_unreliable",
            "Audio silencieux : synchronisation par forme d'onde "
            "impossible, aucun offset inventé.")
    return envelope


def waveform_lag(reference: Sequence[float],
                 target: Sequence[float]) -> dict:
    """Meilleur décalage alignant ``target`` sur ``reference``.

    ``lag_ms > 0`` : le même événement arrive ``lag_ms`` plus tard
    dans target que dans reference. Corrélation de Pearson sur
    l'enveloppe RMS, lag borné à ±30 s, recouvrement minimal
    1 s. Retourne aussi le score du meilleur lag (fiabilité).
    """
    if len(reference) < 40 or len(target) < 40:
        raise MulticamError(
            "multicam_sync_unreliable",
            "Enveloppes trop courtes (< 1 s) pour synchroniser.")
    max_lag = min(_MAX_LAG_MS // HOP_MS,
                  min(len(reference), len(target)) - 40)
    # Sommes préfixées : moyenne/variance de chaque fenêtre en
    # O(1), seul le produit scalaire reste O(n) par lag.
    def prefix(values):
        sums, squares = [0.0], [0.0]
        for v in values:
            sums.append(sums[-1] + v)
            squares.append(squares[-1] + v * v)
        return sums, squares
    ref_s, ref_q = prefix(reference)
    tgt_s, tgt_q = prefix(target)
    best_lag, best_score = 0, -2.0
    for lag in range(-max_lag, max_lag + 1):
        lo = max(0, -lag)
        hi = min(len(reference), len(target) - lag)
        n = hi - lo
        if n < 40:
            continue
        sum_r = ref_s[hi] - ref_s[lo]
        sum_t = tgt_s[hi + lag] - tgt_s[lo + lag]
        var_r = (ref_q[hi] - ref_q[lo]) - sum_r * sum_r / n
        var_t = (tgt_q[hi + lag] - tgt_q[lo + lag]) \
            - sum_t * sum_t / n
        if var_r <= 0 or var_t <= 0:
            continue
        dot = sum(a * b for a, b in zip(
            reference[lo:hi], target[lo + lag:hi + lag]))
        score = (dot - sum_r * sum_t / n) / math.sqrt(var_r * var_t)
        if score > best_score:
            best_lag, best_score = lag, score
    return {"lag_ms": best_lag * HOP_MS,
            "score": round(best_score, 6)}


# ----------------------------------------------------------------------
# Plan (validation complète, aucune écriture)
# ----------------------------------------------------------------------

def plan_multicam(angles: Sequence[Mapping[str, Any]],
                  params: Mapping[str, Any]) -> dict:
    """Plan multicam validé : offsets, durée commune, segments.

    ``angles`` : [{asset_id, path, duration_ms, has_video,
    has_audio}] dans l'ordre des angles (0 = référence).
    ``params`` : method audio|in, name, first_angle, cuts
    [{angle, at_ms}], duration_ms optionnel, audio_mode
    switch|camera1.
    """
    if not 2 <= len(angles) <= MAX_ANGLES:
        raise _bad(f"multicam_create : 2 à {MAX_ANGLES} angles "
                   "requis.")
    ids = [a["asset_id"] for a in angles]
    if len(set(ids)) != len(ids):
        raise _bad("multicam_create : asset_id dupliqué, chaque "
                   "angle doit être un asset distinct.")
    for angle in angles:
        if not angle.get("has_video"):
            raise MulticamError(
                "media_unreadable",
                f"Angle {angle['asset_id']} sans piste vidéo : "
                "multicam vidéo impossible.")
        if int(angle["duration_ms"]) <= 0:
            raise MulticamError(
                "media_unreadable",
                f"Angle {angle['asset_id']} de durée nulle.")
    method = params.get("method", "audio")
    lags_ms = [0] * len(angles)
    scores: list[Optional[float]] = [None] * len(angles)
    if method == "audio":
        for angle in angles:
            if not angle.get("has_audio"):
                raise MulticamError(
                    "media_unreadable",
                    f"Angle {angle['asset_id']} sans piste audio : "
                    "method=audio impossible (utiliser method=in "
                    "si les angles partent déjà alignés).")
        reference = audio_envelope(Path(angles[0]["path"]))
        for i in range(1, len(angles)):
            result = waveform_lag(
                reference, audio_envelope(Path(angles[i]["path"])))
            if result["score"] < SYNC_SCORE_MIN:
                raise MulticamError(
                    "multicam_sync_unreliable",
                    f"Synchronisation de l'angle {i} non fiable "
                    f"(score {result['score']:.3f} < "
                    f"{SYNC_SCORE_MIN}) : refus, aucun offset "
                    "deviné. Vérifier que les angles partagent "
                    "le même événement sonore.")
            lags_ms[i] = result["lag_ms"]
            scores[i] = result["score"]
    elif method != "in":
        raise _bad("multicam_create : method audio|in seulement "
                   "(out/timecode/marker non branchés).")
    # Timeline 0 = instant de référence S tel que chaque
    # source_in_i = S + lag_i >= 0, S minimal.
    start_ref_ms = max(0, -min(lags_ms))
    source_in_ms = [start_ref_ms + lag for lag in lags_ms]
    common_ms = min(int(a["duration_ms"]) - source_in_ms[i]
                    for i, a in enumerate(angles))
    if common_ms <= 0:
        raise _bad("multicam_create : aucun recouvrement commun "
                   "entre les angles après synchronisation.")
    duration_ms = params.get("duration_ms") or common_ms
    if duration_ms > common_ms:
        raise _bad(
            f"multicam_create : duration_ms {duration_ms} au-delà "
            f"du recouvrement commun synchronisé ({common_ms} ms).")
    first_angle = params.get("first_angle", 0)
    if not 0 <= first_angle < len(angles):
        raise _bad("multicam_create : first_angle hors des "
                   "angles fournis.")
    cuts = params.get("cuts") or []
    if len(cuts) > MAX_CUTS:
        raise _bad(f"multicam_create : {MAX_CUTS} coupes max.")
    segments = []
    cursor_ms, active = 0, first_angle
    for cut in cuts:
        angle, at_ms = cut["angle"], cut["at_ms"]
        if not 0 <= angle < len(angles):
            raise _bad("multicam_create : coupe vers un angle "
                       "inconnu.")
        if not cursor_ms < at_ms < duration_ms:
            raise _bad("multicam_create : coupes strictement "
                       "croissantes dans (0, duration_ms) "
                       "requises.")
        if angle == active:
            raise _bad("multicam_create : coupe vers l'angle "
                       "déjà actif, refusée (aucun segment vide).")
        segments.append({"angle": active, "start_ms": cursor_ms,
                         "duration_ms": at_ms - cursor_ms})
        cursor_ms, active = at_ms, angle
    segments.append({"angle": active, "start_ms": cursor_ms,
                     "duration_ms": duration_ms - cursor_ms})
    return {
        "method": method,
        "name": (params.get("name") or "Multicam")[:200],
        "audio_mode": params.get("audio_mode", "switch"),
        "duration_ms": int(duration_ms),
        "common_ms": int(common_ms),
        "angles": [{
            "angle": i, "asset_id": a["asset_id"],
            "lag_ms": lags_ms[i],
            "source_in_ms": source_in_ms[i],
            "sync_score": scores[i],
            "asset_duration_ms": int(a["duration_ms"]),
        } for i, a in enumerate(angles)],
        "segments": segments,
    }


# ----------------------------------------------------------------------
# Écriture (timeline aplatie + section multicam, révision +1)
# ----------------------------------------------------------------------

def apply_multicam(bundle: Path, doc: Mapping[str, Any],
                   plan: Mapping[str, Any],
                   params: Mapping[str, Any]) -> dict:
    """Ajoute la timeline multicam au bundle (save_bundle validé).

    audio_mode=switch : l'audio suit l'angle actif (clips V1
    gain 0). audio_mode=camera1 : clips V1 à -60 dB (borne basse
    du modèle, pas un silence exact) + clip A1 continu de
    l'angle 0 synchronisé. Dit tel quel dans le résultat.
    """
    seed = json.dumps({"params": dict(params), "plan": plan,
                       "revision": doc.get("revision")},
                      sort_keys=True, ensure_ascii=False)
    tag = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]
    existing = {t.get("id") for t in doc.get("timelines") or []
                if isinstance(t, dict)}
    timeline_id = f"tl_mc_{tag}"
    suffix = 2
    while timeline_id in existing:
        timeline_id = f"tl_mc_{tag}_{suffix}"
        suffix += 1
    camera1 = plan["audio_mode"] == "camera1"
    clips = []
    for index, segment in enumerate(plan["segments"], start=1):
        angle = plan["angles"][segment["angle"]]
        clips.append({
            "id": f"clip_mc_{tag}_{index}",
            "track": "V1", "asset": angle["asset_id"],
            "start_ticks": segment["start_ms"] * TICKS_PER_MS,
            "source_in_ticks": (angle["source_in_ms"]
                                + segment["start_ms"])
            * TICKS_PER_MS,
            "duration_ticks": segment["duration_ms"]
            * TICKS_PER_MS,
            "speed": 1, "effects": [],
            "gain_db": -60 if camera1 else 0,
            "multicam_angle": segment["angle"],
        })
    if camera1:
        ref = plan["angles"][0]
        clips.append({
            "id": f"clip_mc_{tag}_audio",
            "track": "A1", "asset": ref["asset_id"],
            "start_ticks": 0,
            "source_in_ticks": ref["source_in_ms"] * TICKS_PER_MS,
            "duration_ticks": plan["duration_ms"] * TICKS_PER_MS,
            "speed": 1, "effects": [], "gain_db": 0,
        })
    new_doc = copy.deepcopy(dict(doc))
    timelines = new_doc.get("timelines")
    if not isinstance(timelines, list):
        timelines = []
        new_doc["timelines"] = timelines
    timelines.append({
        "id": timeline_id, "name": plan["name"],
        "sequence_id": timeline_id, "clips": clips})
    section = new_doc.get("multicam")
    if not isinstance(section, list):
        section = []
        new_doc["multicam"] = section
    entry = {
        "timeline_id": timeline_id, "name": plan["name"],
        "method": plan["method"], "audio_mode": plan["audio_mode"],
        "duration_ms": plan["duration_ms"],
        "angles": plan["angles"], "segments": plan["segments"],
        "flattened": True,
        "note_fr": "Timeline multicam aplatie bundle natif "
                   "(pas une structure FilmCraft) : coupes "
                   "figées, refaire multicam_create pour "
                   "changer les angles.",
    }
    section.append(entry)
    from yourcut.core.bundle import BundleError, save_bundle
    try:
        written = save_bundle(bundle, new_doc)
    except BundleError as exc:
        raise MulticamError(
            "multicam_apply_failed",
            f"Application refusée, rien écrit : {exc}") from exc
    return {"timeline_id": timeline_id,
            "result_revision": written.get("revision"),
            "clip_count": len(clips),
            "multicam": entry}


# ----------------------------------------------------------------------
# Lecture (multicam_get)
# ----------------------------------------------------------------------

def multicam_get(doc: Mapping[str, Any], timeline_id: str,
                 at_ms: Optional[int] = None,
                 grid: bool = False,
                 columns: Optional[int] = None) -> dict:
    """Relit une structure multicam du bundle, angle actif à at_ms.

    ``grid=True`` (163, prévisualisation de plusieurs angles) :
    grille des angles visibles à ``at_ms`` (défaut 0), chaque
    cellule porte l'instant source synchronisé à prévisualiser
    (``source_at_ms``), l'angle actif, le nom/muet édités (164)
    et sa position ligne/colonne ; les angles masqués sont
    listés à part, jamais affichés.
    """
    section = doc.get("multicam") if isinstance(
        doc.get("multicam"), list) else []
    entry = next((e for e in section if isinstance(e, dict)
                  and e.get("timeline_id") == timeline_id), None)
    if entry is None:
        raise MulticamError(
            "multicam_not_found",
            f"Aucun multicam pour la timeline {timeline_id} "
            "(créer d'abord avec multicam_create).")
    result = {"multicam": entry}
    if at_ms is not None:
        if not 0 <= at_ms < int(entry["duration_ms"]):
            raise _bad("multicam_get : at_ms hors de la durée "
                       "du multicam.")
        active = next(
            s for s in entry["segments"]
            if s["start_ms"] <= at_ms
            < s["start_ms"] + s["duration_ms"])
        result["at_ms"] = at_ms
        result["active_angle"] = active["angle"]
        result["active_segment"] = active
    if grid:
        instant = at_ms if at_ms is not None else 0
        if not 0 <= instant < int(entry["duration_ms"]):
            raise _bad("multicam_get : at_ms hors de la durée "
                       "du multicam.")
        active_angle = next(
            s["angle"] for s in entry["segments"]
            if s["start_ms"] <= instant
            < s["start_ms"] + s["duration_ms"])
        visible = [a for a in entry["angles"]
                   if a.get("visible", True) is not False]
        hidden = [a["angle"] for a in entry["angles"]
                  if a.get("visible", True) is False]
        cols = columns or max(
            1, math.ceil(math.sqrt(len(visible))) if visible else 1)
        if isinstance(cols, bool) or not isinstance(cols, int) \
                or not 1 <= cols <= 4:
            raise _bad("multicam_get : columns entier 1..4 requis.")
        cells = [{
            "angle": a["angle"],
            "name": a.get("name") or f"Angle {a['angle'] + 1}",
            "asset_id": a["asset_id"],
            "source_at_ms": int(a["source_in_ms"]) + instant,
            "active": a["angle"] == active_angle,
            "muted": a.get("muted") is True,
            "row": index // cols, "col": index % cols,
        } for index, a in enumerate(visible)]
        result["grid"] = {
            "at_ms": instant, "columns": cols,
            "rows": math.ceil(len(cells) / cols) if cells else 0,
            "cells": cells, "hidden_angles": hidden}
    return result
