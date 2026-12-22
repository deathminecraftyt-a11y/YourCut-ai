"""Asset ``audio_only`` : son seul, image interdite (P1-7, edit Gojo).

Cas d'origine (2026-12-22) : la 1re vidéo fournie par Nlox est un mp4
dont seul le son doit servir ; ses photos aléatoires ne doivent
**jamais** apparaître à l'écran. Importée en kind ``video`` puis placée
en A1, rien ne disait « audio seul, image interdite » : un clip.move
vers V1 aurait montré les photos sans aucun refus.

Modèle, fail closed :

- Un asset peut porter ``audio_only: true`` (kind ``audio`` obligatoire,
  conteneur vidéo type mp4 accepté à l'import explicite). Le flag est
  posé à l'import et n'est jamais déduit en silence.
- **Verrou de piste** : un clip référençant un asset ``audio_only``
  n'est valide que sur une piste audio (``A1``, ``A2``… convention du
  rendu local : piste ``A*`` = audio, sinon vidéo). Piste vidéo
  (``V1``…) ou piste au rôle inconnu = violation, refusée par la
  validation du bundle, par l'état documentaire (plan approuvé) et par
  le plan de rendu — trois couches, même règle, ce module.
- **Garde QA** : :func:`audit_document` prouve, depuis le document
  seul, la séparation V1/A1 : pour chaque asset ``audio_only``, la
  liste de ses placements, le nombre de placements vidéo (doit valoir
  0 : aucune frame de cet asset ne peut atteindre l'écran, le rendu ne
  composant l'image que depuis les pistes vidéo) et le détail par
  piste. C'est la preuve vérifiable par outil demandée par Nlox ;
  elle ne prétend pas analyser les pixels du rendu.
"""
from __future__ import annotations

import re
from typing import Any, Mapping

__all__ = [
    "track_role", "is_audio_track", "is_video_track",
    "is_audio_only_asset", "audit_document", "placement_violations",
]

_AUDIO_TRACK_RE = re.compile(r"^A\d+$", re.IGNORECASE)
_VIDEO_TRACK_RE = re.compile(r"^V\d+$", re.IGNORECASE)


def track_role(track: Any) -> str:
    """Rôle d'une piste : ``audio`` (A1…), ``video`` (V1…) ou ``unknown``.

    Le rendu local traite toute piste non-``A`` comme vidéo : pour un
    asset audio-only, ``unknown`` est donc aussi dangereux que
    ``video`` et le verrou le refuse pareil.
    """
    if not isinstance(track, str):
        return "unknown"
    name = track.strip()
    if _AUDIO_TRACK_RE.match(name):
        return "audio"
    if _VIDEO_TRACK_RE.match(name):
        return "video"
    return "unknown"


def is_audio_track(track: Any) -> bool:
    return track_role(track) == "audio"


def is_video_track(track: Any) -> bool:
    return track_role(track) == "video"


def is_audio_only_asset(asset: Mapping[str, Any] | None) -> bool:
    """Vrai ssi l'entrée asset du bundle porte le flag explicite.

    ``audio_only`` non booléen (document trafiqué) ne vaut pas vrai
    ici ; la validation du bundle le signale comme faute de schéma.
    """
    return isinstance(asset, Mapping) and asset.get("audio_only") is True


def _clips(doc: Mapping[str, Any]):
    for timeline in doc.get("timelines") or []:
        if not isinstance(timeline, Mapping):
            continue
        for clip in timeline.get("clips") or []:
            if isinstance(clip, Mapping):
                yield timeline, clip


def placement_violations(doc: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Placements interdits d'assets audio-only (liste vide = verrou tenu)."""
    assets = {a.get("id"): a for a in doc.get("assets") or []
              if isinstance(a, Mapping)}
    violations = []
    for _timeline, clip in _clips(doc):
        asset_id = clip.get("asset") or clip.get("asset_id")
        if not is_audio_only_asset(assets.get(asset_id)):
            continue
        track = clip.get("track") or clip.get("track_id")
        role = track_role(track)
        if role != "audio":
            violations.append({
                "code": "audio_only_on_video_track",
                "asset_id": asset_id,
                "clip_id": clip.get("id"),
                "track": track if isinstance(track, str) else None,
                "track_role": role,
                "detail_fr": (
                    f"Clip {clip.get('id')} : asset audio-only "
                    f"{asset_id} placé sur la piste {track!r} "
                    f"(rôle {role}) ; image interdite, piste audio "
                    "A1/A2… obligatoire."),
            })
    return violations


def audit_document(doc: Mapping[str, Any]) -> dict[str, Any]:
    """Preuve QA de séparation V1/A1 pour les assets audio-only.

    Retourne un rapport sérialisable : par asset audio-only, ses
    placements et ``video_placements`` (0 exigé) ; par piste, les
    clips et leurs assets (séparation vérifiable d'un coup d'œil) ;
    ``ok`` vrai ssi aucune violation. Aucune frame d'un asset
    audio-only ne peut apparaître à l'écran quand ``ok`` : le rendu
    ne compose l'image que depuis les pistes vidéo, et l'asset n'y a
    aucun clip.
    """
    assets = [a for a in doc.get("assets") or [] if isinstance(a, Mapping)]
    by_id = {a.get("id"): a for a in assets}
    audio_only_ids = [a.get("id") for a in assets if is_audio_only_asset(a)]

    tracks: dict[str, dict[str, Any]] = {}
    placements: dict[Any, list[dict[str, Any]]] = {
        aid: [] for aid in audio_only_ids}
    for _timeline, clip in _clips(doc):
        track = clip.get("track") or clip.get("track_id")
        track_name = track if isinstance(track, str) and track else "?"
        asset_id = clip.get("asset") or clip.get("asset_id")
        entry = tracks.setdefault(track_name, {
            "track": track_name, "role": track_role(track_name),
            "clips": []})
        entry["clips"].append({
            "clip_id": clip.get("id"),
            "asset_id": asset_id,
            "audio_only": is_audio_only_asset(by_id.get(asset_id)),
            "start_ticks": clip.get("start_ticks"),
            "duration_ticks": clip.get("duration_ticks"),
        })
        if asset_id in placements:
            placements[asset_id].append({
                "clip_id": clip.get("id"),
                "track": track_name,
                "track_role": track_role(track_name),
                "start_ticks": clip.get("start_ticks"),
                "duration_ticks": clip.get("duration_ticks"),
            })

    violations = placement_violations(doc)
    per_asset = []
    for aid in audio_only_ids:
        asset = by_id[aid]
        spots = placements[aid]
        video_spots = [s for s in spots if s["track_role"] != "audio"]
        per_asset.append({
            "asset_id": aid,
            "kind": asset.get("kind"),
            "audio_only": True,
            "placements": spots,
            "audio_placements": len(spots) - len(video_spots),
            "video_placements": len(video_spots),
            "frames_on_screen": 0 if not video_spots else None,
            "verdict": "ok" if not video_spots else "violation",
        })
    ok = not violations
    return {
        "ok": ok,
        "audio_only_assets": per_asset,
        "tracks": [tracks[name] for name in sorted(tracks)],
        "violations": violations,
        "proof_fr": (
            "Séparation V1/A1 prouvée depuis le document : chaque "
            "asset audio-only n'a de clips que sur des pistes audio "
            "(video_placements=0), donc aucune de ses frames ne peut "
            "apparaître à l'écran."
            if ok else
            "VIOLATION audio-only : un asset son-seul a un clip hors "
            "piste audio ; ses images pourraient apparaître à "
            "l'écran. Déplacer le clip en A1/A2… ou retirer l'asset."),
        "unverified": [
            "Pixels du rendu non analysés : preuve structurelle "
            "(placements), pas une détection d'image dans la vidéo "
            "exportée.",
        ],
    }
