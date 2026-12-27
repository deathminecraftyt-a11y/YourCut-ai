"""Lot wave42 (2026-12-27) — IDs MATRICE ``moteur_separe``.

IDs lus dans ``docs/catalogue/MATRICE-1320.md`` : 532-536
(séparation/extraction de stems), 557 transcription, 559
reconnaissance vocale, 560 identification des locuteurs, 569/570
sous-titres, 608 doublage automatique. Aucun nouvel outil MCP :
chaque tâche passe par un outil existant — ``captions_generate``
(tâches faster-whisper, moteur ``engines/captions`` déjà branché),
``audio_dialogue_restore_create`` (stems/locuteur, refus typé) et
``voice_synthesize`` (doublage, refus typé).

Règle du lot : brancher seulement si le moteur local est réellement
présent ET provisionné par l'hôte ; sinon refus typé
``engine_unavailable`` avant toute approbation, explicitement
``non_promotable``. Rien n'est téléchargé, aucun stem/locuteur/
doublage n'est simulé (pas de filtre ffmpeg rebaptisé séparation,
pas de TTS seule rebaptisée doublage). La détection ci-dessous est
réelle et en lecture seule : variables de provisionnement de
l'hôte, snapshot de poids local, binaires/modules présents sur
cette machine. Aucun chemin local n'est exposé dans les rapports.
"""
from __future__ import annotations

import importlib.util
import os
import shutil
from pathlib import Path
from typing import Any

__all__ = ["WAVE42_TASKS", "WHISPER_TASKS", "STEM_TASKS",
           "task_info", "engine_status", "capability_report",
           "refusal_message"]

#: task -> (id MATRICE, libellé FR, outil MCP existant porteur)
WAVE42_TASKS: dict[str, dict[str, Any]] = {
    "separate_voice_music": {
        "matrice_id": 532, "label_fr": "Séparation voix/musique",
        "tool": "yourcut.audio_dialogue_restore_create",
        "engine": "stems (Demucs/Spleeter)"},
    "separate_instruments": {
        "matrice_id": 533, "label_fr": "Séparation des instruments",
        "tool": "yourcut.audio_dialogue_restore_create",
        "engine": "stems 4 voies (Demucs/Spleeter)"},
    "extract_voice": {
        "matrice_id": 534, "label_fr": "Extraction de la voix",
        "tool": "yourcut.audio_dialogue_restore_create",
        "engine": "stems 2 voies, sortie vocals"},
    "extract_music": {
        "matrice_id": 535, "label_fr": "Extraction de la musique",
        "tool": "yourcut.audio_dialogue_restore_create",
        "engine": "stems 2 voies, sortie music/no_vocals"},
    "extract_sfx": {
        "matrice_id": 536,
        "label_fr": "Extraction des effets sonores",
        "tool": "yourcut.audio_dialogue_restore_create",
        "engine": "stems, résidu other (qualité non garantie)"},
    "transcribe": {
        "matrice_id": 557, "label_fr": "Transcription automatique",
        "tool": "yourcut.captions_generate",
        "engine": "faster-whisper (processus séparé)"},
    "speech_recognize": {
        "matrice_id": 559, "label_fr": "Reconnaissance vocale",
        "tool": "yourcut.captions_generate",
        "engine": "faster-whisper (processus séparé)"},
    "speaker_identify": {
        "matrice_id": 560,
        "label_fr": "Identification des locuteurs",
        "tool": "yourcut.audio_dialogue_restore_create",
        "engine": "diarisation/embeddings vocaux séparés"},
    "captions_generate": {
        "matrice_id": 569, "label_fr": "Génération de sous-titres",
        "tool": "yourcut.captions_generate",
        "engine": "faster-whisper (processus séparé)"},
    "captions_auto": {
        "matrice_id": 570, "label_fr": "Sous-titres automatiques",
        "tool": "yourcut.captions_generate",
        "engine": "faster-whisper (processus séparé)"},
    "ai_dubbing": {
        "matrice_id": 608, "label_fr": "Doublage automatique",
        "tool": "yourcut.voice_synthesize",
        "engine": "transcription + traduction + TTS + alignement"},
}

WHISPER_TASKS = ("transcribe", "speech_recognize",
                 "captions_generate", "captions_auto")
STEM_TASKS = ("separate_voice_music", "separate_instruments",
              "extract_voice", "extract_music", "extract_sfx")


def task_info(task: str) -> dict[str, Any]:
    return WAVE42_TASKS[task]


def _module_present(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _whisper_status(model: str) -> dict[str, Any]:
    python_bin = os.environ.get("YOURCUT_CAPTIONS_PYTHON")
    model_dir = os.environ.get("YOURCUT_CAPTIONS_MODEL_DIR")
    python_ok = bool(python_bin) and Path(python_bin).is_file()
    model_dir_ok = bool(model_dir) and Path(model_dir).is_dir()
    snapshot = False
    if model_dir_ok:
        from yourcut.engines.captions.engine import (
            whisper_snapshot_present)
        snapshot = whisper_snapshot_present(model_dir, model)
    missing = []
    if not python_ok:
        missing.append("YOURCUT_CAPTIONS_PYTHON (venv faster-whisper "
                       "de l'hôte)")
    if not model_dir_ok:
        missing.append("YOURCUT_CAPTIONS_MODEL_DIR (poids locaux)")
    elif not snapshot:
        missing.append(f"snapshot du modèle Whisper {model!r}")
    return {
        "code_present": True,  # engines/captions + captions_job.py
        "provisioned": not missing,
        "status": ("provisioned" if not missing
                   else "code_present_not_provisioned"),
        "missing": missing,
    }


def _kokoro_status() -> dict[str, Any]:
    python_bin = os.environ.get("YOURCUT_KOKORO_PYTHON")
    model_dir = os.environ.get("YOURCUT_KOKORO_MODEL_DIR")
    missing = []
    if not python_bin or not Path(python_bin).is_file():
        missing.append("YOURCUT_KOKORO_PYTHON (venv kokoro-onnx)")
    if not model_dir or not Path(model_dir).is_dir():
        missing.append("YOURCUT_KOKORO_MODEL_DIR (poids Kokoro)")
    else:
        for name in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
            if not (Path(model_dir) / name).is_file():
                missing.append(f"poids Kokoro {name}")
    return {"code_present": True, "provisioned": not missing,
            "missing": missing}


def _detected(names: tuple[str, ...]) -> list[str]:
    return [n for n in names
            if shutil.which(n) or _module_present(n)]


def engine_status(task: str, model: str = "small") -> dict[str, Any]:
    """État réel du moteur de ``task`` sur cette machine.

    ``promotable`` reste faux dans tous les cas : la promotion
    exige un appel MCP réel produisant un fichier/rendu vérifié
    sur un média réel, pas une simple détection de présence.
    """
    info = task_info(task)
    base = {"task": task, "matrice_id": info["matrice_id"],
            "label_fr": info["label_fr"], "tool": info["tool"],
            "engine": info["engine"], "promotable": False}
    if task in WHISPER_TASKS:
        return {**base, **_whisper_status(model)}
    if task in STEM_TASKS:
        found = _detected(("demucs", "spleeter"))
        # Aucun adaptateur stems dans le dépôt : même détecté, le
        # moteur n'est pas branché, donc jamais exécuté en douce.
        return {**base, "code_present": False, "provisioned": False,
                "detected": found,
                "status": ("engine_detected_not_wired" if found
                           else "engine_absent"),
                "missing": ["moteur de séparation de stems "
                            "(Demucs/Spleeter, licence/poids "
                            "vérifiés) provisionné par l'hôte",
                            "adaptateur YourCut stems (job asset_id)"]}
    if task == "speaker_identify":
        found = _detected(("pyannote", "speechbrain", "resemblyzer"))
        return {**base, "code_present": False, "provisioned": False,
                "detected": found,
                "status": ("engine_detected_not_wired" if found
                           else "engine_absent"),
                "missing": ["moteur de diarisation libre "
                            "(licence/poids vérifiés) provisionné "
                            "par l'hôte",
                            "consentement voix + adaptateur "
                            "d'étiquetage des locuteurs"]}
    # ai_dubbing : chaîne complète requise, jamais la TTS seule.
    whisper = _whisper_status(model)
    kokoro = _kokoro_status()
    translation = _detected(("argostranslate", "argos-translate"))
    missing = []
    if not whisper["provisioned"]:
        missing.append("transcription faster-whisper provisionnée")
    if not translation:
        missing.append("moteur de traduction local provisionné")
    if not kokoro["provisioned"]:
        missing.append("TTS Kokoro provisionnée (voix prédéfinie) "
                       "ou clonage sous consentement hôte")
    missing.append("alignement temporel doublage + mixage "
                   "(adaptateur absent du dépôt)")
    return {**base, "code_present": False, "provisioned": False,
            "detected": translation,
            "status": "components_missing", "missing": missing}


def refusal_message(task: str, model: str = "small") -> str:
    """Message du refus typé ``engine_unavailable`` (non promouvable)."""
    status = engine_status(task, model)
    return (
        f"[wave42 id={status['matrice_id']} task={task} "
        f"non_promotable] {status['label_fr']} : moteur séparé "
        f"« {status['engine']} » non utilisable sur cette machine "
        f"(statut {status['status']}). Manquant : "
        + " ; ".join(status["missing"])
        + ". Rien n'a été produit, rien n'est téléchargé, aucune "
          "approbation n'est demandée pour une action impossible, "
          "et ce refus ne promeut pas la fonctionnalité.")


def capability_report(model: str = "small") -> dict[str, Any]:
    """Rapport des 11 IDs wave42 pour system_capability_list."""
    rows = [engine_status(task, model) for task in WAVE42_TASKS]
    return {
        "lot": "wave42",
        "ids": [row["matrice_id"] for row in rows],
        "tasks": rows,
        "note_fr": "Moteurs séparés détectés sur cette machine "
                   "seulement ; code présent != provisionné, "
                   "détecté != branché, et aucune ligne n'est "
                   "promouvable sans appel MCP réel produisant "
                   "un fichier vérifié sur média réel.",
    }
