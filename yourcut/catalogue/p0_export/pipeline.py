"""Contrat P0 du pipeline export unique YourCut (logique pure, stdlib).

Un seul chemin d'export, quel que soit l'appelant (UI, CLI, MCP) :

    preset de livraison (yourcut/export/presets.py, 7 ids fermés)
      -> preset moteur (yourcut/engines/ffmpeg/presets.py, processus séparé)
      -> QA obligatoire (yourcut/qa/analyze.py : probe, LUFS/TP, noir/gel/
         silence, SHA-256, liste ``unverified``)
      -> manifeste SHA-256 figé (entrée, sortie, versions épinglées)
      -> exposition MCP unique ``yourcut.render_create`` (approbation
         renforcée, plan approuvé) ; la publication reste un geste séparé
         approuvé sur le hash exact (yourcut/export/publish.py).

Ce module ne fait aucune E/S : il résout la route, refuse les routes
incomplètes au lieu de les dégrader en silence, valide les transitions
d'état, la porte QA, le manifeste et la porte licence de l'installeur
FFmpeg. L'hôte exécute ; il ne réinvente pas le contrat.

Écarts constatés le 2026-12-21 entre les trois catalogues existants
(voir docs/catalogue/p0-export-pipeline.md) encodés ici comme bloqueurs :
- moteur : fps figé à 30 alors que la livraison exige fps=sequence ;
- moteur : qualité CRF alors que la livraison promet un débit Mbps,
  audio 192/256 kbps alors que la livraison promet 320 kbps (YouTube) ;
- aucun preset moteur ProRes / TikTok / Reels / aperçu scale 0.5 ;
- QA : seuls shorts-1080x1920-30 et podcast-audio existent ; les autres
  routes portent une ``qa_spec`` dérivée du preset, à matérialiser en
  preset QA versionné par la zone qa/ (hors zone de ce lot).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping, Optional

__all__ = [
    "ROUTES", "Route", "plan_export", "qa_gate", "transition",
    "ffmpeg_installer_gate", "verify_manifest", "plan_hash",
    "MCP_TOOL", "STEPS",
]

MCP_TOOL = "yourcut.render_create"          # scope write + approbation renforcée
MCP_STATUS_TOOL = "yourcut.job_status"      # lecture seule
STEPS = ("preset_resolve", "engine_render", "qa_analyze",
         "sha_manifest", "publish_gate")

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
# Clés interdites dans une demande : jamais de chemin, filtre ou commande
# libre venant d'une IA ou d'un client MCP (même règle que les moteurs).
_FORBIDDEN_KEYS = frozenset({
    "path", "input_path", "output_path", "file", "filter", "filter_complex",
    "command", "cmd", "shell", "args", "ffmpeg_args", "url",
})


@dataclass(frozen=True)
class Route:
    delivery_preset_id: str        # yourcut/export/presets.py
    engine_preset_id: Optional[str]  # yourcut/engines/ffmpeg/presets.py
    qa_preset_id: Optional[str]      # yourcut/qa/presets/*.json si existant
    container: str
    width: Optional[int]
    height: Optional[int]
    video_codec_family: str
    audio_codec: str
    loudness_lufs: Optional[float]
    true_peak_dbtp: Optional[float]
    safe_zones_check: bool
    blockers: tuple = ()           # écarts qui interdisent "prêt"
    warnings: tuple = ()

    @property
    def status(self) -> str:
        if self.engine_preset_id is None or self.blockers:
            return "blocked"
        return "degraded" if self.warnings else "ready"

    def qa_spec(self) -> dict:
        """Attentes QA dérivées du preset de livraison (source de vérité).

        fps reste ``sequence`` : la QA compare au fps de la séquence
        fourni par l'hôte, elle ne force jamais 30.
        """
        return {
            "expected": {
                "container": self.container,
                "width": self.width, "height": self.height,
                "fps": "sequence",
                "video_codec_family": self.video_codec_family,
                "audio_codec": self.audio_codec,
                "sample_rate_hz": 48000,
            },
            "loudness": {
                "target_lufs": self.loudness_lufs,
                "tolerance_lu": 1.0, "fail_tolerance_lu": 2.0,
                "true_peak_max_dbtp": self.true_peak_dbtp,
            },
            "safe_zones_check": self.safe_zones_check,
            "sha256_required": True,
            "unverified_required": True,
        }


_FPS = "moteur fps figé 30 != livraison fps=sequence"
_CR = "moteur CRF != débit Mbps promis par le preset de livraison"
_QA = "preset QA versionné absent : qa_spec dérivée à matérialiser (zone qa/)"

_ROUTES = {
    "yourcut-youtube-1080p": Route(
        "yourcut-youtube-1080p", "youtube-1080p", None, "mp4", 1920, 1080,
        "h264", "aac", -14.0, -1.0, False,
        blockers=(_FPS,),
        warnings=(_CR, "audio moteur 192 kbps != 320 kbps promis", _QA)),
    "yourcut-youtube-4k": Route(
        "yourcut-youtube-4k", "youtube-4k", None, "mp4", 3840, 2160,
        "h264", "aac", -14.0, -1.0, False,
        blockers=(_FPS,),
        warnings=(_CR, "audio moteur 256 kbps != 320 kbps promis", _QA)),
    "yourcut-shorts": Route(
        "yourcut-shorts", "shorts-1080x1920", "shorts-1080x1920-30",
        "mp4", 1080, 1920, "h264", "aac", -14.0, -1.0, True,
        blockers=(_FPS + " (preset QA shorts force aussi 30)",),
        warnings=(_CR,)),
    "yourcut-tiktok": Route(
        "yourcut-tiktok", None, None, "mp4", 1080, 1920,
        "h264", "aac", -14.0, -1.0, True,
        blockers=("aucun preset moteur TikTok (10 Mbps) : réutiliser "
                  "shorts-1080x1920 changerait le débit en silence", _QA)),
    "yourcut-reels": Route(
        "yourcut-reels", None, None, "mp4", 1080, 1920,
        "h264", "aac", -14.0, -1.0, True,
        blockers=("aucun preset moteur Reels (8 Mbps)", _QA)),
    "yourcut-master-prores": Route(
        "yourcut-master-prores", None, None, "mov", None, None,
        "prores_422_hq", "pcm_s24le", None, None, False,
        blockers=("aucun preset moteur ProRes 422 HQ / PCM 24-bit", _QA)),
    "yourcut-apercu-rapide": Route(
        "yourcut-apercu-rapide", None, None, "mp4", None, None,
        "h264", "aac", None, None, False,
        blockers=("aperçu scale 0.5 de la séquence != proxy-540p fixe "
                  "960x540 du moteur", _QA)),
}
ROUTES: Mapping[str, Route] = MappingProxyType(_ROUTES)


def _check_id(value, field: str) -> str:
    if not isinstance(value, str) or not _ID.match(value):
        raise ValueError(f"{field} invalide (id typé requis, jamais un chemin)")
    return value


def plan_export(request: dict, *, allow_blocked: bool = False) -> dict:
    """Valide une demande d'export et retourne le plan figé du pipeline.

    Entrée fermée : ``delivery_preset_id``, ``source_asset_id``,
    ``project_id``, ``revision`` (int >= 0), ``sequence_fps`` (> 0),
    ``output_name`` (nom simple, extension du conteneur). Toute clé de
    chemin/filtre/commande est refusée. Une route ``blocked`` est refusée
    sauf ``allow_blocked=True`` (aperçu du plan pour l'UI, jamais un rendu).
    """
    if not isinstance(request, dict):
        raise ValueError("demande invalide")
    bad = _FORBIDDEN_KEYS & set(request)
    if bad:
        raise ValueError(f"clés interdites dans un export typé: {sorted(bad)}")
    allowed = {"delivery_preset_id", "source_asset_id", "project_id",
               "revision", "sequence_fps", "output_name"}
    extra = set(request) - allowed
    if extra:
        raise ValueError(f"clés inconnues: {sorted(extra)}")
    preset_id = request.get("delivery_preset_id")
    route = ROUTES.get(preset_id) if isinstance(preset_id, str) else None
    if route is None:
        raise ValueError(f"preset de livraison inconnu: {preset_id!r} "
                         "(catalogue fermé de 7)")
    _check_id(request.get("source_asset_id"), "source_asset_id")
    _check_id(request.get("project_id"), "project_id")
    revision = request.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
        raise ValueError("revision: entier >= 0 requis")
    fps = request.get("sequence_fps")
    if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not (0 < fps <= 240):
        raise ValueError("sequence_fps: nombre dans (0, 240] requis")
    name = request.get("output_name")
    if (not isinstance(name, str) or "/" in name or "\\" in name
            or name in ("", ".", "..")
            or not name.lower().endswith("." + route.container)):
        raise ValueError(f"output_name: nom simple en .{route.container} requis")
    if route.status == "blocked" and not allow_blocked:
        raise ValueError("route bloquée, rendu refusé: "
                         + "; ".join(route.blockers))
    plan = {
        "contract": "yourcut.export-pipeline/v1",
        "mcp_tool": MCP_TOOL,
        "approval": "enhanced",       # render_create : approbation renforcée
        "applied": False,             # rien n'est rendu par ce module
        "delivery_preset_id": route.delivery_preset_id,
        "engine_preset_id": route.engine_preset_id,
        "qa_preset_id": route.qa_preset_id,
        "route_status": route.status,
        "blockers": list(route.blockers),
        "warnings": list(route.warnings),
        "source_asset_id": request["source_asset_id"],
        "project_id": request["project_id"],
        "revision": revision,
        "sequence_fps": fps,
        "output_name": name,
        "steps": list(STEPS),
        "qa_spec": route.qa_spec(),
        "qa_required": True,
        "watermark": False,
        "manifest_required": ["input_sha256", "output_sha256",
                              "output_size_bytes", "delivery_preset_version",
                              "engine_preset_version", "qa_report_sha256",
                              "ffmpeg_version", "ffmpeg_build_sha256"],
        "publish": "separate_approved_gate_on_output_sha256",
    }
    plan["plan_hash"] = plan_hash(plan)
    return plan


def plan_hash(plan: dict) -> str:
    """SHA-256 canonique du plan (sans le champ plan_hash lui-même)."""
    body = {k: v for k, v in plan.items() if k != "plan_hash"}
    raw = json.dumps(body, sort_keys=True, ensure_ascii=False,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


# --- Machine à états du job (une seule, UI/CLI/MCP) -----------------------
_TRANSITIONS = {
    "queued": {"rendering", "cancelled", "failed"},
    "rendering": {"qa", "cancelled", "failed"},
    "qa": {"done", "done_with_warnings", "failed", "cancelled"},
    "done": set(), "done_with_warnings": set(),
    "failed": set(), "cancelled": set(),
}


def transition(current: str, nxt: str, *, qa_status: Optional[str] = None) -> str:
    """Valide une transition ; ``done`` exige une QA ``pass`` explicite,
    ``done_with_warnings`` une QA ``warn`` acquittée par l'appelant."""
    if current not in _TRANSITIONS or nxt not in _TRANSITIONS[current]:
        raise ValueError(f"transition interdite: {current} -> {nxt}")
    if nxt == "done" and qa_status != "pass":
        raise ValueError("done exige qa_status='pass' (QA obligatoire)")
    if nxt == "done_with_warnings" and qa_status != "warn":
        raise ValueError("done_with_warnings exige qa_status='warn'")
    if current == "qa" and nxt == "failed" and qa_status not in ("fail", None):
        raise ValueError("échec QA incohérent avec qa_status")
    return nxt


def qa_gate(report: dict, *, warnings_acknowledged: bool = False) -> dict:
    """Porte QA -> publication. Fail ou rapport incomplet = bloqué.

    Le rapport doit porter ``status`` pass/warn/fail, ``file_sha256`` et
    une liste ``unverified`` (même vide, mais présente : jamais de
    silence sur le non-vérifié).
    """
    if not isinstance(report, dict):
        raise ValueError("rapport QA invalide")
    status = report.get("status")
    if status not in ("pass", "warn", "fail"):
        raise ValueError("rapport QA: status pass/warn/fail requis")
    sha = report.get("file_sha256")
    if not isinstance(sha, str) or not _SHA256.match(sha):
        raise ValueError("rapport QA: file_sha256 (64 hex) requis")
    if not isinstance(report.get("unverified"), list):
        raise ValueError("rapport QA: liste unverified requise")
    if status == "fail":
        return {"publishable": False, "reason": "qa_fail",
                "output_sha256": sha}
    if status == "warn" and not warnings_acknowledged:
        return {"publishable": False, "reason": "qa_warn_unacknowledged",
                "output_sha256": sha}
    return {"publishable": True,
            "reason": "qa_pass" if status == "pass" else "qa_warn_acknowledged",
            "output_sha256": sha,
            "unverified": list(report["unverified"])}


def verify_manifest(manifest: dict, *, actual_output_sha256: str,
                    actual_output_size_bytes: int) -> dict:
    """Vérifie le manifeste figé contre le fichier réellement produit.

    Tous les champs de ``manifest_required`` doivent être présents,
    les SHA au format 64 hex, la taille > 0 et égale, le hash de sortie
    égal octet pour octet à celui approuvé/QA. Sinon : non publiable.
    """
    required = ("input_sha256", "output_sha256", "output_size_bytes",
                "delivery_preset_version", "engine_preset_version",
                "qa_report_sha256", "ffmpeg_version", "ffmpeg_build_sha256")
    if not isinstance(manifest, dict):
        raise ValueError("manifeste invalide")
    missing = [k for k in required if k not in manifest]
    if missing:
        return {"ok": False, "reason": f"champs manquants: {missing}"}
    for key in ("input_sha256", "output_sha256", "qa_report_sha256",
                "ffmpeg_build_sha256"):
        if not isinstance(manifest[key], str) or not _SHA256.match(manifest[key]):
            return {"ok": False, "reason": f"{key}: SHA-256 64 hex requis"}
    if not isinstance(actual_output_sha256, str) \
            or not _SHA256.match(actual_output_sha256):
        return {"ok": False, "reason": "actual_output_sha256 invalide"}
    size = manifest["output_size_bytes"]
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        return {"ok": False, "reason": "output_size_bytes > 0 requis"}
    if size != actual_output_size_bytes:
        return {"ok": False, "reason": "taille de sortie différente du manifeste"}
    if manifest["output_sha256"] != actual_output_sha256:
        return {"ok": False,
                "reason": "SHA-256 de sortie différent (fichier modifié "
                          "depuis QA/approbation)"}
    if not str(manifest["ffmpeg_version"]).strip():
        return {"ok": False, "reason": "ffmpeg_version requise"}
    return {"ok": True, "reason": "manifest_verified",
            "output_sha256": actual_output_sha256}


# --- Porte licence / installeur FFmpeg ------------------------------------
# FFmpeg de base : LGPL-2.1+. --enable-gpl (ou libx264/libx265, GPL)
# bascule le binaire entier en GPL-2.0+ (v3 si --enable-version3).
# --enable-nonfree rend le binaire non redistribuable : interdit ici.
_GPL_ENCODERS = frozenset({"libx264", "libx265", "libxvid"})


def ffmpeg_installer_gate(descriptor: dict) -> dict:
    """Décide si un binaire FFmpeg peut être embarqué dans l'installeur.

    Descripteur fermé : ``version``, ``platform``, ``build_flags`` (liste),
    ``encoders`` (liste), ``binary_sha256``, ``source_archive_sha256``,
    ``separate_process`` (bool), ``licence_files_included`` (bool),
    ``corresponding_source_offered`` (bool), ``notices_in_third_party``
    (bool). Aucun téléchargement non épinglé : version + SHA-256 du
    binaire ET des sources correspondantes sont obligatoires avant
    exécution comme avant distribution.
    """
    if not isinstance(descriptor, dict):
        raise ValueError("descripteur FFmpeg invalide")
    flags = descriptor.get("build_flags") or []
    encoders = descriptor.get("encoders") or []
    if not all(isinstance(x, str) for x in flags + encoders):
        raise ValueError("build_flags/encoders: listes de chaînes requises")
    blockers, obligations = [], []
    nonfree = "--enable-nonfree" in flags
    gpl = ("--enable-gpl" in flags
           or bool(_GPL_ENCODERS & set(encoders)))
    version3 = "--enable-version3" in flags
    if nonfree:
        licence = "nonfree-non-redistributable"
        blockers.append("--enable-nonfree : binaire non redistribuable, "
                        "embarquement interdit")
    elif gpl:
        licence = "GPL-3.0-or-later" if version3 else "GPL-2.0-or-later"
        obligations += [
            "processus séparé obligatoire (jamais lié/copié dans YourCut)",
            "sources correspondantes exactes du binaire offertes avec "
            "l'installeur (archive épinglée par SHA-256)",
            "texte GPL + notices des composants dans l'installeur et "
            "THIRD-PARTY.md",
            "la licence source-available YourCut ne couvre pas FFmpeg : "
            "les droits GPL de l'utilisateur sur FFmpeg restent entiers",
        ]
    else:
        licence = "LGPL-3.0-or-later" if version3 else "LGPL-2.1-or-later"
        obligations += [
            "texte LGPL + notices dans l'installeur et THIRD-PARTY.md",
            "bibliothèques remplaçables / relink possible (processus "
            "séparé YourCut satisfait ce point)",
            "sources de FFmpeg et des bibliothèques LGPL offertes",
        ]
    if not str(descriptor.get("version") or "").strip():
        blockers.append("version FFmpeg non épinglée")
    if descriptor.get("platform") not in ("linux-x86_64", "linux-arm64",
                                          "windows-x86_64", "macos-arm64",
                                          "macos-x86_64"):
        blockers.append("plateforme inconnue ou absente")
    for key in ("binary_sha256", "source_archive_sha256"):
        value = descriptor.get(key)
        if not isinstance(value, str) or not _SHA256.match(value):
            blockers.append(f"{key}: SHA-256 épinglé (64 hex) requis")
    if descriptor.get("separate_process") is not True:
        blockers.append("separate_process=True requis (jamais de liaison)")
    if descriptor.get("licence_files_included") is not True:
        blockers.append("fichiers de licence FFmpeg absents de l'installeur")
    if descriptor.get("corresponding_source_offered") is not True:
        blockers.append("sources correspondantes non offertes")
    if descriptor.get("notices_in_third_party") is not True:
        blockers.append("notices absentes de THIRD-PARTY.md")
    if {"libx264", "libx265"} & set(encoders):
        obligations.append(
            "brevets H.264/HEVC : la licence logicielle ne couvre pas les "
            "brevets ; distribution commerciale à valider juridiquement")
    return {
        "embeddable": not blockers,
        "licence": licence,
        "blockers": blockers,
        "obligations": obligations,
        "fallback": "détecter le FFmpeg système, sinon refuser l'export "
                    "avec un message clair (jamais de téléchargement "
                    "non épinglé en silence)",
    }
