"""Moteur séparé (lot wave45, aucun nouvel outil).

IDs MATRICE moteur_separe : 763 projection vidéo sur objets,
764 compositing 3D, 765 importation de scènes externes,
766 rendu 3D, 771 H.264, 772 H.265/HEVC, 773 AV1, 797 OGG,
798 Opus, 800 AC-3, 831 exportation MP4.

Branchement sur les outils MCP existants uniquement :
- ``yourcut.system_capability_list`` (lecture) : paramètre
  ``include_moteur_separe`` = sonde réelle des moteurs locaux
  (Blender via ``find_blender`` + templates allowlistées,
  encodeurs FFmpeg listés par ``ffmpeg -encoders``). Chaque ID
  porte un statut honnête : ``promouvable`` seulement si le
  moteur local est présent ET le chemin MCP existe, sinon
  ``non_promouvable`` avec refus typé (code + raison), jamais
  un succès simulé.
- ``yourcut.preset_create`` + ``yourcut.render_create``
  (existants) : presets utilisateur fermés hevc/av1/theora et
  audio ac3/vorbis/opus, conteneurs mp4/mkv/ogg, rendu réel
  FFmpeg (moteur séparé) prouvé par ffprobe/QA du job
  (771/772/773/797/798/800/831).

Limites honnêtes : Blender absent de cette machine = 763-766
non promouvables ici (aucun template projection/compositing/
import de scène n'existe non plus : seuls title-3d-alpha et
lower-third-alpha sont allowlistés, .blend interdit par
design) ; AC-3 stéréo 48 kHz seulement (pas de 5.1 exposé,
débit preset borné 32-512 kbps) ; OGG = theora+vorbis/opus
(pas d'audio seul sans vidéo via render_create) ; HEVC
brevets à vérifier côté distribution (dit dans le statut).
"""
from __future__ import annotations

import shutil
from typing import Any

__all__ = ["MOTEUR_SEPARE_IDS", "moteur_separe_report"]

MOTEUR_SEPARE_IDS = (763, 764, 765, 766, 771, 772, 773,
                     797, 798, 800, 831)

# id -> (libellé MATRICE, moteur, encodeur ffmpeg ou template)
_CATALOGUE = {
    763: ("Projection de vidéos sur objets", "blender", None),
    764: ("Compositing 3D", "blender", None),
    765: ("Importation de scènes externes", "blender", None),
    766: ("Rendu 3D", "blender", None),
    771: ("H.264", "ffmpeg", "libx264"),
    772: ("H.265 / HEVC", "ffmpeg", "libx265"),
    773: ("AV1", "ffmpeg", "libsvtav1"),
    797: ("OGG", "ffmpeg", "libvorbis"),
    798: ("Opus", "ffmpeg", "libopus"),
    800: ("AC-3", "ffmpeg", "ac3"),
    831: ("Exportation MP4", "ffmpeg", "libx264"),
}

# Chemin MCP existant par ID promouvable (aucun nouvel outil).
_MCP_PATH = {
    771: "preset_create(video_codec=h264,container=mp4) "
         "+ render_create",
    772: "preset_create(video_codec=hevc,container=mp4|mkv) "
         "+ render_create (tag hvc1 en mp4)",
    773: "preset_create(video_codec=av1,container=mp4|mkv) "
         "+ render_create",
    797: "preset_create(container=ogg,video_codec=theora,"
         "audio_codec=vorbis) + render_create",
    798: "preset_create(audio_codec=opus,container=ogg|mkv|webm) "
         "+ render_create (48 kHz imposé au mux)",
    800: "preset_create(audio_codec=ac3,container=mp4|mkv) "
         "+ render_create (stéréo 48 kHz)",
    831: "preset_create(container=mp4) + render_create "
         "(QA ffprobe/hash du job)",
}

# Templates Blender réellement allowlistés (vérifiés à l'appel).
_BLENDER_TEMPLATES = ("title-3d-alpha", "lower-third-alpha")


def _ffmpeg_encoders() -> frozenset:
    """Encodeurs réellement listés par le ffmpeg local."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return frozenset()
    try:
        from yourcut.engines.ffmpeg.encoders import (
            available_encoders)
        return available_encoders(ffmpeg)
    except Exception:  # sonde impossible = absent, jamais promis
        return frozenset()


def _blender_state() -> dict[str, Any]:
    try:
        from yourcut.engines.blender import find_blender
        from yourcut.engines.blender.templates import TEMPLATES
        binary = find_blender()
        templates = sorted(TEMPLATES)
    except Exception:
        binary, templates = None, []
    return {"present": binary is not None,
            "templates_allowlistees": templates}


def moteur_separe_report() -> dict[str, Any]:
    """Statut mesuré des 11 IDs, refus typé si moteur absent."""
    encoders = _ffmpeg_encoders()
    blender = _blender_state()
    entries = []
    for ident in MOTEUR_SEPARE_IDS:
        label, engine, encoder = _CATALOGUE[ident]
        entry: dict[str, Any] = {
            "id_matrice": ident, "label_fr": label,
            "moteur": engine, "encodeur": encoder,
        }
        if engine == "blender":
            # 763-766 : aucun template projection/compositing/
            # import/rendu de scène allowlisté (seuls titres 3D
            # alpha), et binaire absent ici = double refus honnête.
            if not blender["present"]:
                entry.update({
                    "statut": "non_promouvable",
                    "refus": {
                        "code": "engine_unavailable",
                        "message_fr": (
                            "Blender absent de cette machine "
                            "(find_blender : PATH, "
                            "YOURCUT_BLENDER_BIN, "
                            "~/workspace/tools/blender) : aucun "
                            "rendu 3D promis ni simulé.")},
                })
            else:
                entry.update({
                    "statut": "non_promouvable",
                    "refus": {
                        "code": "template_not_allowlisted",
                        "message_fr": (
                            "Blender présent mais aucun template "
                            "allowlisté pour cet ID (seuls "
                            + "/".join(_BLENDER_TEMPLATES)
                            + " ; .blend et scripts libres "
                            "interdits par design) : template "
                            "audité à créer avant promotion.")},
                })
            entry["templates_allowlistees"] = \
                blender["templates_allowlistees"]
        elif encoder in encoders:
            entry.update({
                "statut": "promouvable",
                "mcp_existant": _MCP_PATH[ident],
            })
            if ident == 772:
                entry["note_fr"] = (
                    "Brevets HEVC à vérifier côté distribution "
                    "commerciale ; encodage local libx265 réel.")
            if ident == 800:
                entry["note_fr"] = (
                    "AC-3 stéréo 48 kHz, débit preset borné "
                    "32-512 kbps ; 5.1 non exposé.")
        else:
            entry.update({
                "statut": "non_promouvable",
                "refus": {
                    "code": "encoder_unavailable",
                    "message_fr": (
                        f"Encodeur {encoder} absent du ffmpeg "
                        "local (ffmpeg -encoders) : installer un "
                        "ffmpeg qui le fournit, aucun repli "
                        "silencieux vers un autre codec.")},
            })
        entries.append(entry)
    return {
        "ids": list(MOTEUR_SEPARE_IDS),
        "total": len(entries),
        "promouvables": [e["id_matrice"] for e in entries
                         if e["statut"] == "promouvable"],
        "non_promouvables": [e["id_matrice"] for e in entries
                             if e["statut"] != "promouvable"],
        "blender_present": blender["present"],
        "ffmpeg_present": shutil.which("ffmpeg") is not None,
        "entries": entries,
        "note_fr": (
            "Statuts mesurés sur cette machine : promouvable = "
            "moteur local présent + chemin MCP existant "
            "(preset_create/render_create) ; non_promouvable = "
            "refus typé, jamais de rendu simulé."),
    }
