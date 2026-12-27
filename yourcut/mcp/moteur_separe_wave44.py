"""Lot wave44 (2026-12-27) — moteur_separe 647/648/653/663/686/
736/737/757/758/759/762 : sonde réelle des moteurs locaux.

Aucun nouvel outil MCP : l'état est exposé par l'outil existant
``yourcut.system_capability_list`` et le seul branchement réel
(686, vidstab présent dans ffmpeg local) passe par l'outil
existant ``yourcut.effect_add`` (kind ``stabilize_advanced``,
rendu deux passes vidstabdetect/vidstabtransform).

Moteur absent = refus typé ``engine_unavailable``,
``promotable=False`` : jamais présenté comme disponible, jamais
de faux rendu. La sonde mesure l'appareil (binaires, filtres
ffmpeg, provisionnement captions, templates Blender présents),
elle ne code aucun verdict en dur.
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

__all__ = ["moteur_separe_status", "IDS"]

IDS = (647, 648, 653, 663, 686, 736, 737, 757, 758, 759, 762)


@lru_cache(maxsize=1)
def _ffmpeg_filters() -> frozenset:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return frozenset()
    try:
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-filters"],
            capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return frozenset()
    names = set()
    for line in proc.stdout.splitlines():
        parts = line.split()
        # Format ffmpeg : " TS nom V->V description".
        if len(parts) >= 3 and "->" in parts[2]:
            names.add(parts[1])
    return frozenset(names)


def _blender_present() -> bool:
    try:
        from yourcut.engines.blender.engine import find_blender
        return find_blender() is not None
    except Exception:
        return shutil.which("blender") is not None


def _blender_templates() -> list:
    folder = (Path(__file__).resolve().parents[1]
              / "engines" / "blender" / "bpy_templates")
    if not folder.is_dir():
        return []
    return sorted(p.stem for p in folder.glob("*.py"))


def _captions_provisioned() -> bool:
    python = os.environ.get("YOURCUT_CAPTIONS_PYTHON", "")
    model = os.environ.get("YOURCUT_CAPTIONS_MODEL_DIR", "")
    return bool(python and Path(python).is_file()
                and model and Path(model).is_dir())


def _module_present(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _refus(fid, name_fr, tool, engine, raison_fr, limite_fr):
    return {
        "id": fid, "name_fr": name_fr, "statut_matrice":
        "moteur_separe", "outil_matrice": tool,
        "moteur_requis": engine, "moteur_present": False,
        "branche": False, "promotable": False,
        "refus": {"code": "engine_unavailable",
                  "raison_fr": raison_fr},
        "limite_fr": limite_fr,
    }


def moteur_separe_status() -> list[dict]:
    """État mesuré des 11 IDs wave44, refus typés si absent."""
    filters = _ffmpeg_filters()
    vidstab = {"vidstabdetect", "vidstabtransform"} <= filters
    blender = _blender_present()
    templates = _blender_templates()
    captions = _captions_provisioned()
    demucs = (_module_present("demucs")
              or shutil.which("demucs") is not None)
    out = []
    # 647 : pièces non-IA (denoise) existent via kind color, mais
    # aucun modèle/code de restauration IA dans le dépôt local.
    out.append(_refus(
        647, "Restauration de vidéos anciennes",
        "yourcut.ai.old_video_restore",
        "modèle restauration IA séparé",
        "Aucun moteur ni modèle de restauration IA branché "
        "localement (grep MATRICE confirmé : seules des pièces "
        "non-IA dust/denoise existent).",
        "Le débruitage non-IA reste possible via effect_add "
        "kind=color (video_denoise_strength) ; ce n'est pas la "
        "restauration IA 647, non promouvable."))
    out.append(_refus(
        648, "Colorisation de vidéos en noir et blanc",
        "yourcut.ai.colorize_bw",
        "modèle colorisation IA séparé",
        "Aucun moteur ni modèle de colorisation (type DeOldify) "
        "présent localement.",
        "Aucune colorisation prétendue ; teinte manuelle via "
        "color_update ne vaut pas 648, non promouvable."))
    if demucs:
        out.append(_refus(
            653, "Séparation des sources audio",
            "yourcut.audio_separate_sources", "Demucs",
            "Demucs détecté mais aucun adaptateur MCP YourCut "
            "ne le branche (aucun nouvel outil autorisé ce lot).",
            "Présence du module seule, sans branchement prouvé : "
            "non promouvable."))
    else:
        out.append(_refus(
            653, "Séparation des sources audio",
            "yourcut.audio_separate_sources", "Demucs (MIT)",
            "Demucs absent localement (module et binaire "
            "introuvables) ; aucun moteur de séparation de stems.",
            "Aucun stem inventé, non promouvable."))
    if captions:
        out.append({
            "id": 663, "name_fr": "Agent sous-titres",
            "statut_matrice": "moteur_separe",
            "outil_matrice": "yourcut.agent_captions_plan",
            "moteur_requis": "faster-whisper provisionné hôte",
            "moteur_present": True, "branche": True,
            "promotable": False,
            "outil_mcp_existant": "yourcut.captions_generate",
            "limite_fr": "Provisionnement détecté ; promotion "
                         "seulement après appel MCP réel prouvé "
                         "sur cet appareil, pas sur la sonde."})
    else:
        out.append(_refus(
            663, "Agent sous-titres",
            "yourcut.agent_captions_plan",
            "faster-whisper provisionné hôte",
            "Venv/poids faster-whisper non provisionnés "
            "(YOURCUT_CAPTIONS_PYTHON / "
            "YOURCUT_CAPTIONS_MODEL_DIR absents ou invalides) ; "
            "yourcut.captions_generate refuse engine_unavailable "
            "avant approbation.",
            "Code captions présent mais moteur absent : "
            "non promouvable."))
    if vidstab:
        out.append({
            "id": 686, "name_fr": "Stabilisation avancée",
            "statut_matrice": "moteur_separe",
            "outil_matrice": "yourcut.camera.stabilize_advanced",
            "moteur_requis": "ffmpeg vidstab (GPL, processus "
                             "séparé)",
            "moteur_present": True, "branche": True,
            "promotable": True,
            "outil_mcp_existant": "yourcut.effect_add",
            "effect_kind": "stabilize_advanced",
            "limite_fr": "Deux passes vidstabdetect/transform "
                         "sur la fenêtre du clip, vitesse 1, "
                         "sans velocity/reframe, effet vidéo "
                         "en tête de chaîne, clip ≤ 120 s ; "
                         "hors bornes = refus typé au rendu."})
    else:
        out.append(_refus(
            686, "Stabilisation avancée",
            "yourcut.camera.stabilize_advanced",
            "ffmpeg vidstab",
            "Filtres vidstabdetect/vidstabtransform absents du "
            "ffmpeg local.",
            "Aucune stabilisation prétendue, non promouvable."))
    for fid, name, tool in (
            (736, "Importation de modèles 3D",
             "yourcut.model3d_import"),
            (737, "Visualisation de modèles 3D",
             "yourcut.model3d_preview"),
            (757, "Simulation de tissus", "yourcut.sim3d_cloth"),
            (758, "Simulation de cheveux", "yourcut.sim3d_hair"),
            (759, "Simulation de collisions",
             "yourcut.sim3d_collisions"),
            (762, "Projection de textures",
             "yourcut.project_texture")):
        if not blender:
            raison = ("Blender absent localement (find_blender "
                      "None) ; templates présents : "
                      + (", ".join(templates) or "aucun")
                      + " (titres seulement, aucun template "
                        "modèle/sim/projection).")
        else:
            raison = ("Blender présent mais aucun template "
                      "allowlisté pour cette fonction (templates : "
                      + (", ".join(templates) or "aucun") + ").")
        out.append(_refus(
            fid, name, tool, "Blender (GPL, processus séparé)",
            raison,
            "Aucun rendu 3D prétendu, non promouvable."))
    assert [row["id"] for row in out] == list(IDS)
    return out
