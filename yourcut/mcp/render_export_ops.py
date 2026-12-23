"""STATUT VAGUE 5 (2026-12-23) : rollback batch branché dans
``render_batch_create`` (registry_tools) ; la conversion voix
(``map_voice_generate_to_synthesize``/``VOICE_DOUBLON``) reste NON
branchée — doublon voice_generate/voice_synthesize non tranché,
décision produit/registre en attente, jamais comptée capacité.

Ops disjointes rendu/export (vague 2 agent 14).

Ce module ne modifie ni n'est importé par les fichiers partagés
(``registry_tools.py``, ``server.py``, ``jobs_render.py``) : il fournit
à l'intégrateur deux pièces pures et testées pour deux manques prouvés
(voir ``docs/catalogue/agents-20261223/vague2-agent-14-rendu-export.md``) :

1. Rollback batch honnête : le code actuel compte un job comme
   « annulé » dès que ``render_canceller`` ne lève pas, alors que
   ``JobManager.cancel`` renvoie le job terminal tel quel (un job déjà
   ``succeeded`` est donc rapporté « annulé », faux succès).
   ``rollback_started_jobs`` interprète le retour du canceller et ne
   classe « annulé » que sur statut ``cancelled`` prouvé.
2. Doublon voix : ``voice_generate`` (base) et ``voice_synthesize``
   (H) font la même synthèse Kokoro prédéfinie avec des schémas et
   résultats différents. ``map_voice_generate_to_synthesize`` donne la
   conversion exacte vers l'outil canonique recommandé
   (``voice_synthesize``, artefact bundle id+sha256), en refusant
   explicitement ce qui n'a pas d'équivalent (voix hors enum fermé,
   ``output_name``) au lieu de le perdre en silence.

Aucun effet de bord, aucune I/O, aucun import des modules partagés.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable, Mapping, Optional

# --- 1. Rollback batch -------------------------------------------------

_TERMINAL_NOT_CANCELLED = frozenset({"succeeded", "failed"})


def rollback_started_jobs(
    started_ids: Iterable[str],
    canceller: Optional[Callable[[str], Any]],
) -> dict:
    """Annule (best effort) les jobs démarrés, sans faux succès.

    Classement par job, d'après le retour réel du canceller :
    - ``cancelled`` : statut retourné ``cancelled`` (prouvé) ;
    - ``cancel_requested`` : statut ``running``/``queued`` avec
      annulation demandée, ou retour ``True``/dict sans statut
      terminal — annulation coopérative, issue non prouvée ;
    - ``already_terminal`` : ``succeeded``/``failed`` avant
      l'annulation — le job n'a PAS été annulé, son résultat existe ;
    - ``cancel_failed`` : canceller absent, exception, retour
      ``False``/``None`` (non vérifiable) ou statut inconnu.
    """
    result: dict[str, list[str]] = {
        "cancelled": [], "cancel_requested": [],
        "already_terminal": [], "cancel_failed": [],
    }
    for job_id in started_ids:
        if canceller is None:
            result["cancel_failed"].append(job_id)
            continue
        try:
            outcome = canceller(job_id)
        except Exception:
            result["cancel_failed"].append(job_id)
            continue
        if outcome is True:
            result["cancel_requested"].append(job_id)
        elif isinstance(outcome, Mapping):
            status = outcome.get("status")
            if status == "cancelled":
                result["cancelled"].append(job_id)
            elif status in _TERMINAL_NOT_CANCELLED:
                result["already_terminal"].append(job_id)
            elif status in ("running", "queued"):
                result["cancel_requested"].append(job_id)
            else:
                result["cancel_failed"].append(job_id)
        else:  # False, None, autre : rien de prouvé
            result["cancel_failed"].append(job_id)
    return result


def format_batch_partial_failure(index: int, code: str, detail: str,
                                 started_ids: list[str],
                                 rollback: Mapping[str, list[str]]) -> str:
    """Message FR honnête pour ``render_batch_partial_failure``."""
    def _fmt(ids: list[str]) -> str:
        return str(ids) if ids else "aucun"
    return (
        f"render_batch_create : échec au démarrage de l'item {index} "
        f"({code} : {detail}). {len(started_ids)} job(s) déjà "
        f"démarré(s) : {_fmt(started_ids)} ; annulés prouvés "
        f"(rollback) : {_fmt(rollback.get('cancelled', []))} ; "
        f"annulation demandée, issue à vérifier avec job_status : "
        f"{_fmt(rollback.get('cancel_requested', []))} ; déjà "
        f"terminés avant annulation (résultat existant, non annulés) : "
        f"{_fmt(rollback.get('already_terminal', []))} ; annulation "
        f"impossible à vérifier avec job_status/job_cancel : "
        f"{_fmt(rollback.get('cancel_failed', []))}."
    )


# --- 2. Doublon voix -----------------------------------------------------

#: Enum fermé de voice_synthesize (registry_tools) et langue de chaque voix.
VOICE_SYNTHESIZE_CATALOG = {
    "ff_siwis": "fr", "af_heart": "en",
    "am_michael": "en", "am_adam": "en",
}

VOICE_DOUBLON = {
    "canonical": "voice_synthesize",
    "deprecated_candidate": "voice_generate",
    "reason_fr": (
        "Même moteur Kokoro prédéfini, aucun clonage des deux côtés ; "
        "voice_synthesize publie un artefact bundle id+sha256 avec "
        "mesures et un enum fermé de 4 voix, voice_generate renvoie un "
        "nom de fichier seul avec un voice_id en pattern libre validé "
        "côté serveur. Garder voice_synthesize, déprécier "
        "voice_generate (décision produit/registre de l'intégrateur)."),
}


def map_voice_generate_to_synthesize(args: Mapping[str, Any]) -> dict:
    """Convertit des arguments voice_generate vers voice_synthesize.

    Refus explicites (ValueError, message FR) plutôt que pertes
    silencieuses : voix hors enum fermé, ``output_name`` (aucun
    équivalent, l'artefact bundle nomme le fichier), langue
    incompatible avec la voix. Les champs d'action
    (``project_id``/``expected_revision``/``idempotency_key``/
    ``approval_request_id``) passent inchangés.
    """
    voice_id = args.get("voice_id")
    if voice_id not in VOICE_SYNTHESIZE_CATALOG:
        raise ValueError(
            f"voice_generate→voice_synthesize : voix {voice_id!r} hors "
            f"enum fermé {sorted(VOICE_SYNTHESIZE_CATALOG)} ; aucun "
            "équivalent, conversion refusée.")
    if args.get("output_name"):
        raise ValueError(
            "voice_generate→voice_synthesize : output_name sans "
            "équivalent (artefact bundle id+sha256) ; conversion "
            "refusée plutôt que perte silencieuse.")
    language = str(args.get("language") or
                   VOICE_SYNTHESIZE_CATALOG[voice_id])
    if language.split("-")[0] != VOICE_SYNTHESIZE_CATALOG[voice_id]:
        raise ValueError(
            f"voice_generate→voice_synthesize : langue {language!r} "
            f"incompatible avec la voix {voice_id} "
            f"({VOICE_SYNTHESIZE_CATALOG[voice_id]}).")
    mapped = {k: args[k] for k in (
        "project_id", "expected_revision", "idempotency_key",
        "approval_request_id", "text", "speed") if k in args}
    mapped["voice_id"] = voice_id
    mapped["language"] = language
    return mapped
