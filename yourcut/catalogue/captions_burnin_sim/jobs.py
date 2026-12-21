"""Job burn-in simulé : aperçu obligatoire + idempotence (logique pure).

Chaîne imposée par l'API — il n'existe **aucun** chemin de création de
job sans aperçu :

1. ``request_preview(track, style, video_asset_id)`` valide tout
   (fail-closed), mesure le contraste, et émet un aperçu lié au
   ``payload_hash`` exact (piste + style + asset vidéo). L'hôte réel
   rendrait ici une frame avant/après ; la simulation émet le contrat
   d'aperçu (boîtes zone sûre par cue, flags, accusés requis).
2. ``confirm_burnin(preview_id, idempotency_key, ack_flags)`` crée le
   job. Même clé + même payload = même job (rejeu sans effet) ; même
   clé + payload différent = conflit ; aperçu déjà confirmé sous une
   autre clé = refus (pas de double gravure). Les flags à risque
   (RTL…) doivent être accusés explicitement.
3. ``run_burnin(job_id, executor)`` : l'exécuteur simulé ne reçoit que
   des ids et le hash (jamais de chemin). Rejouer un job ``done``
   retourne le même ``output_asset_id`` sans re-rendre
   (``render_count`` reste à 1). Échec exécuteur = ``failed``,
   ``retry_burnin`` explicite, jamais de nouveau job silencieux.

Le rendu FFmpeg/Craft réel n'est **pas** branché : non vérifié.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re

from .contract import (ContractError, layout_cue, require_valid_style,
                       require_valid_track)

_ASSET_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_IDEM_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{7,127}$")
# Flags qui exigent un accusé humain/IA explicite avant gravure.
ACK_REQUIRED_FLAGS = ("rtl_requires_bidi_shaping",
                      "ass_rtl_rendering_unverified",
                      "mixed_direction_text",
                      "script_language_mismatch")


def payload_hash(track, style, video_asset_id) -> str:
    canonical = json.dumps(
        {"track": track, "style": style, "video_asset_id": video_asset_id},
        sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class BurnInSim:
    """Store en mémoire de la simulation (persistance = socle jobs P0)."""

    def __init__(self):
        self._previews = {}
        self._jobs = {}
        self._by_key = {}
        self._payloads = {}   # payload_hash -> (track, style) figés à l'aperçu

    # -- aperçu ---------------------------------------------------------------
    def request_preview(self, track, style, video_asset_id) -> dict:
        if not isinstance(video_asset_id, str) or \
                not _ASSET_ID.match(video_asset_id):
            raise ContractError("video_asset_id_invalid",
                                "id d'asset vidéo invalide (jamais un chemin)")
        style_report = require_valid_style(style)
        track_report = require_valid_track(track, style)
        digest = payload_hash(track, style, video_asset_id)
        preview_id = f"prev_{digest[:24]}"
        flags = track_report["flags"]
        preview = {
            "preview_id": preview_id,
            "payload_hash": digest,
            "video_asset_id": video_asset_id,
            "direction": track_report["direction"],
            "flags": flags,
            "ack_required": [f for f in flags if f in ACK_REQUIRED_FLAGS],
            "contrast": style_report["contrast"],
            "cue_boxes": [layout_cue(" ".join(w["text"] for w in cue["words"]),
                                     style)
                          for cue in track["cues"]],
            "stats": track_report["stats"],
            "confirmed_job_id": None,
        }
        self._payloads[digest] = (copy.deepcopy(track), copy.deepcopy(style))
        existing = self._previews.get(preview_id)
        if existing is not None:      # même payload : aperçu idempotent
            return copy.deepcopy(existing)
        self._previews[preview_id] = preview
        return copy.deepcopy(preview)

    # -- confirmation idempotente ---------------------------------------------
    def confirm_burnin(self, preview_id, idempotency_key, ack_flags=()) -> dict:
        if not isinstance(preview_id, str) or not preview_id:
            raise ContractError("preview_required",
                                "aperçu obligatoire avant tout burn-in")
        if not isinstance(idempotency_key, str) or \
                not _IDEM_KEY.match(idempotency_key):
            raise ContractError("idempotency_key_invalid",
                                "clé d'idempotence invalide (8-128 car.)")
        preview = self._previews.get(preview_id)
        if preview is None:
            raise ContractError("preview_unknown_or_stale",
                                "aperçu inconnu : re-demander un aperçu "
                                "sur le payload exact")
        known = self._by_key.get(idempotency_key)
        if known is not None:
            job = self._jobs[known]
            if job["payload_hash"] != preview["payload_hash"]:
                raise ContractError(
                    "idempotency_conflict",
                    "même clé d'idempotence, payload différent")
            return copy.deepcopy(job)          # rejeu : aucun effet
        if preview["confirmed_job_id"] is not None:
            raise ContractError("preview_already_confirmed",
                                "aperçu déjà confirmé sous une autre clé : "
                                "pas de double gravure")
        if not isinstance(ack_flags, (list, tuple, set)) or \
                not all(isinstance(f, str) for f in ack_flags):
            raise ContractError("flag_ack_required",
                                "ack_flags doit être une liste de flags")
        missing = [f for f in preview["ack_required"] if f not in ack_flags]
        if missing:
            raise ContractError("flag_ack_required",
                                "accusé explicite requis : " + ", ".join(missing))
        job_id = "job_" + hashlib.sha256(
            (idempotency_key + ":" + preview["payload_hash"]).encode()
        ).hexdigest()[:24]
        job = {"job_id": job_id, "preview_id": preview_id,
               "payload_hash": preview["payload_hash"],
               "video_asset_id": preview["video_asset_id"],
               "idempotency_key": idempotency_key,
               "status": "queued", "attempts": 0, "render_count": 0,
               "output_asset_id": None, "error_code": None,
               "flags": preview["flags"]}
        self._jobs[job_id] = job
        self._by_key[idempotency_key] = job_id
        preview["confirmed_job_id"] = job_id
        return copy.deepcopy(job)

    # -- exécution simulée ------------------------------------------------------
    def run_burnin(self, job_id, executor=None) -> dict:
        job = self._jobs.get(job_id)
        if job is None:
            raise ContractError("job_unknown", "job inconnu")
        if job["status"] == "done":
            return copy.deepcopy(job)          # idempotent : pas de re-rendu
        if job["status"] == "failed":
            raise ContractError("job_failed_retry_required",
                                "job en échec : retry explicite requis")
        job["status"] = "running"
        job["attempts"] += 1
        try:
            if executor is None:
                output = f"out_{job['payload_hash'][:16]}"
            else:
                track, style = self._payloads[job["payload_hash"]]
                if payload_hash(track, style, job["video_asset_id"]) != \
                        job["payload_hash"]:
                    raise ContractError("payload_tampered",
                                        "payload != hash aperçu, refus")
                output = executor({"job_id": job_id,
                                   "video_asset_id": job["video_asset_id"],
                                   "payload_hash": job["payload_hash"],
                                   "track": copy.deepcopy(track),
                                   "style": copy.deepcopy(style)})
            if not isinstance(output, str) or not _ASSET_ID.match(output):
                raise ContractError("executor_output_invalid",
                                    "l'exécuteur doit rendre un id d'asset")
        except ContractError as exc:
            job["status"], job["error_code"] = "failed", exc.code
            return copy.deepcopy(job)
        except Exception:
            job["status"], job["error_code"] = "failed", "executor_failed"
            return copy.deepcopy(job)
        job["status"] = "done"
        job["render_count"] += 1
        job["output_asset_id"] = output
        job["error_code"] = None
        return copy.deepcopy(job)

    def retry_burnin(self, job_id) -> dict:
        job = self._jobs.get(job_id)
        if job is None:
            raise ContractError("job_unknown", "job inconnu")
        if job["status"] != "failed":
            raise ContractError("job_not_failed", "retry réservé aux échecs")
        job["status"] = "queued"
        return copy.deepcopy(job)

    def get_job(self, job_id) -> dict:
        job = self._jobs.get(job_id)
        if job is None:
            raise ContractError("job_unknown", "job inconnu")
        return copy.deepcopy(job)
