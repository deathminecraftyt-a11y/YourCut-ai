"""Lot wave3-lot12 (2026-12-27) — logique mesurée IDs
929,930,931,932,937,938,939,944,975,992.

Branchée via des outils existants du MCP Quantum unique
(publish_list, share_link_create, collab_member_update/list,
collab_permission_check, comment_create/list,
system_capability_list) : aucun nouvel outil.

Honnêteté : aucun réseau, aucun compte plateforme, aucun
envoi d'invitation/partage, métriques seulement fournies par
l'utilisateur, encodage matériel seulement si le micro-
encodage réel réussit (sinon fallback logiciel mesuré et dit),
GPU null sans GPU mesurable. Code propre YourCut, clean-room.
"""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import time
from pathlib import Path

# 937 monteur / 938 coloriste / 939 ingénieur du son (+ métiers
# voisins du catalogue agent_107, réimplémentés proprement).
METIERS = ("monteur", "coloriste", "ingenieur_son", "editeur",
           "lecteur", "administrateur")
METIER_PERMISSIONS = (
    "project.read", "project.write", "timeline.edit",
    "media.import", "color.edit", "audio.edit",
    "comment.create", "comment.resolve", "export.create",
    "members.manage")
_METIER_MATRIX = {
    "administrateur": frozenset(METIER_PERMISSIONS),
    "editeur": frozenset({
        "project.read", "project.write", "timeline.edit",
        "media.import", "color.edit", "audio.edit",
        "comment.create", "comment.resolve", "export.create"}),
    "monteur": frozenset({
        "project.read", "timeline.edit", "media.import",
        "comment.create", "comment.resolve"}),
    "coloriste": frozenset({
        "project.read", "color.edit", "comment.create",
        "comment.resolve"}),
    "ingenieur_son": frozenset({
        "project.read", "audio.edit", "comment.create",
        "comment.resolve"}),
    "lecteur": frozenset({"project.read"}),
}

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PLATFORMS = ("youtube", "tiktok", "instagram")
HW_ENCODERS = ("h264_nvenc", "hevc_nvenc", "h264_qsv",
               "h264_vaapi", "h264_videotoolbox", "h264_amf")


class Lot12Error(ValueError):
    def __init__(self, message_fr: str):
        super().__init__(message_fr)
        self.code = "invalid_argument"
        self.message_fr = message_fr


def metier_permissions(metier) -> list:
    return sorted(_METIER_MATRIX.get(metier) or ())


def metier_can(metier, permission) -> bool:
    """Fail-closed : métier/permission inconnu = refus."""
    if permission not in METIER_PERMISSIONS:
        return False
    return permission in (_METIER_MATRIX.get(metier)
                          or frozenset())


def validate_email(email) -> str:
    clean = str(email or "").strip().lower()
    if len(clean) > 254 or not EMAIL_RE.match(clean):
        raise Lot12Error("email d'invitation invalide (932).")
    return clean


def validate_annotation(annotation, target_type) -> dict:
    """944 : rectangle normalisé entièrement dans l'image."""
    if not isinstance(annotation, dict) or set(annotation) - {
            "x", "y", "w", "h"} or not {"x", "y", "w", "h"} <= \
            set(annotation):
        raise Lot12Error(
            "annotation {x,y,w,h} normalisée requise (944).")
    if target_type not in ("clip", "asset"):
        raise Lot12Error(
            "annotation image : target_type clip ou asset "
            "requis (944).")
    vals = {}
    for key in ("x", "y", "w", "h"):
        value = annotation[key]
        if isinstance(value, bool) or not isinstance(
                value, (int, float)) or not 0 <= value <= 1:
            raise Lot12Error(
                f"annotation.{key} normalisé 0..1 requis (944).")
        vals[key] = float(value)
    if vals["w"] == 0 or vals["h"] == 0 or \
            vals["x"] + vals["w"] > 1 or \
            vals["y"] + vals["h"] > 1:
        raise Lot12Error(
            "annotation hors image : rectangle refusé (944).")
    vals["area_ratio"] = round(vals["w"] * vals["h"], 6)
    return vals


def bundle_manifest(bundle: Path) -> dict:
    """931 : manifeste mesuré du bundle partagé (hashs réels,
    symlinks jamais suivis, borné)."""
    bundle = Path(bundle)
    files = []
    total = 0
    for path in sorted(bundle.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        if len(files) >= 5000:
            raise Lot12Error(
                "bundle trop gros pour un manifeste de "
                "partage (>5000 fichiers, 931).")
        data_hash = hashlib.sha256()
        size = 0
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                data_hash.update(chunk)
                size += len(chunk)
        rel = path.relative_to(bundle).as_posix()
        files.append({"path": rel, "size_bytes": size,
                      "sha256": data_hash.hexdigest()})
        total += size
    manifest_hash = hashlib.sha256(
        "\n".join(f"{f['path']}:{f['sha256']}:{f['size_bytes']}"
                  for f in files).encode()).hexdigest()
    project = next((f for f in files
                    if f["path"] == "yourcut.json"), None)
    return {
        "file_count": len(files), "total_bytes": total,
        "manifest_sha256": manifest_hash,
        "project_sha256": project["sha256"] if project else None,
        "quarantine_on_import": True,
        "note_fr": "Manifeste mesuré sur le bundle local ; "
                   "l'import doit passer par la quarantaine "
                   "collab (anti-traversal) et vérifier ces "
                   "hashs. Rien n'a été envoyé.",
    }


_NEXT_ACTION = {
    "preview": "Valider l'aperçu puis approuver la publication.",
    "package_prepared": "Paquet local prêt : envoi manuel par "
                        "l'utilisateur sur la plateforme "
                        "(rien n'a été publié).",
    "approved": "Publication approuvée : lancer l'envoi "
                "manuel ou le connecteur autorisé.",
    "started": "Envoi en cours : attendre la confirmation "
               "de la plateforme.",
    "done": "Publié : suivre les performances (930).",
    "failed": "Échec : corriger puis relancer la publication.",
    "updated": "Métadonnées mises à jour sur la plateforme.",
    "update_failed": "Mise à jour échouée : réessayer.",
    "cancelled": "Publication annulée : rien à faire.",
    "cancel_failed": "Annulation échouée : vérifier sur la "
                     "plateforme.",
}


def tracking(publications: list, now: int) -> dict:
    """929 : suivi replié du journal réel des publications."""
    by_status: dict = {}
    items = []
    for pub in publications:
        status = str(pub.get("status") or "inconnu")
        by_status[status] = by_status.get(status, 0) + 1
        stamps = [pub[k] for k in (
            "created_at", "prepared_at", "approved_at",
            "started_at", "published_at", "failed_at")
            if isinstance(pub.get(k), (int, float))]
        age = max(0, now - int(max(stamps))) if stamps else 0
        items.append({
            "plan_hash": pub.get("plan_hash"),
            "status": status,
            "platform": pub.get("platform"),
            "title": pub.get("title"),
            "published": bool(pub.get("published")),
            "url": pub.get("url"),
            "events": list(pub.get("events") or []),
            "age_s": age,
            "stale": bool(status in ("package_prepared",
                                     "approved", "started")
                          and age > 7 * 86400),
            "next_action_fr": _NEXT_ACTION.get(
                status, "État inconnu : relire le journal."),
        })
    return {
        "source": "local_journal", "network_used": False,
        "account_required": False, "total": len(items),
        "by_status": by_status, "items": items,
        "note_fr": "Suivi lu au journal chaîné local "
                   "(publish.*) ; aucune plateforme "
                   "contactée, published=false tant qu'aucun "
                   "événement done réel n'existe.",
    }


def performance(rows) -> dict:
    """930 : agrège des métriques fournies (export autorisé de
    l'utilisateur). Aucune collecte, aucune API."""
    if not isinstance(rows, list) or not rows or len(rows) > 200:
        raise Lot12Error(
            "metrics_rows : 1..200 lignes requises (930).")
    by_platform: dict = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) - {
                "platform", "views", "clicks",
                "watch_minutes"}:
            raise Lot12Error(
                "metrics_rows : clés platform/views/clicks/"
                "watch_minutes seulement (930).")
        platform = row.get("platform")
        if platform not in PLATFORMS:
            raise Lot12Error(
                f"metrics_rows : plateforme inconnue "
                f"{platform!r} (930).")
        vals = {}
        for key in ("views", "clicks", "watch_minutes"):
            value = row.get(key, 0)
            if isinstance(value, bool) or not isinstance(
                    value, (int, float)) or value < 0:
                raise Lot12Error(
                    f"metrics_rows.{key} nombre >= 0 requis "
                    f"(930).")
            vals[key] = float(value)
        if vals["clicks"] > vals["views"]:
            raise Lot12Error(
                "metrics_rows incohérent : clicks > views "
                "refusé, jamais corrigé en silence (930).")
        agg = by_platform.setdefault(platform, {
            "views": 0.0, "clicks": 0.0,
            "watch_minutes": 0.0, "rows": 0})
        for key, value in vals.items():
            agg[key] += value
        agg["rows"] += 1
    totals = {"views": 0.0, "clicks": 0.0,
              "watch_minutes": 0.0}
    for agg in by_platform.values():
        for key in totals:
            totals[key] += agg[key]
        agg["ctr"] = round(agg["clicks"] / agg["views"], 6) \
            if agg["views"] else None
        agg["avg_watch_minutes"] = round(
            agg["watch_minutes"] / agg["views"], 6) \
            if agg["views"] else None
    return {
        "source": "user_supplied_authorized_export",
        "network_used": False, "api_connected": False,
        "account_required": False,
        "by_platform": by_platform, "totals": totals,
        "note_fr": "Agrégats calculés sur les lignes fournies "
                   "par l'utilisateur (export autorisé de son "
                   "compte) ; aucune API plateforme contactée, "
                   "aucune métrique inventée. Connecter l'API "
                   "officielle reste à faire avec son compte.",
    }


def _micro_encode(ffmpeg: str, encoder: str) -> dict:
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-v", "error"]
    if encoder.endswith("_vaapi"):
        cmd += ["-vaapi_device", "/dev/dri/renderD128"]
    cmd += ["-f", "lavfi", "-i",
            "testsrc=size=128x72:rate=10:duration=1"]
    if encoder.endswith("_vaapi"):
        cmd += ["-vf", "format=nv12,hwupload"]
    elif encoder.endswith("_qsv"):
        cmd += ["-vf", "format=nv12"]
    cmd += ["-c:v", encoder, "-f", "null", "-"]
    started = time.perf_counter()
    try:
        proc = subprocess.run(cmd, capture_output=True,
                              text=True, timeout=20)
        elapsed = time.perf_counter() - started
        detail = None
        if proc.returncode != 0:
            lines = [ln for ln in proc.stderr.strip()
                     .splitlines() if ln]
            detail = (lines[-1][:200] if lines
                      else f"code {proc.returncode}")
        return {"works": proc.returncode == 0,
                "elapsed_s": round(elapsed, 3),
                "detail": detail}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"works": False,
                "elapsed_s": round(
                    time.perf_counter() - started, 3),
                "detail": f"sonde échouée : {exc}"[:200]}


def encode_test(encoder: str, fallback) -> dict:
    """975 : micro-encodage matériel réel mesuré ; fallback
    logiciel seulement si demandé, et dit tel quel."""
    if encoder not in HW_ENCODERS:
        raise Lot12Error(
            f"encode_encoder : {'|'.join(HW_ENCODERS)} (975).")
    if fallback not in (None, "software"):
        raise Lot12Error(
            "encode_fallback : software seulement (975).")
    ffmpeg = shutil.which("ffmpeg")
    frames = 10
    if not ffmpeg:
        return {"requested_encoder": encoder,
                "encoder_used": None, "hardware_used": False,
                "works": False, "frames": 0,
                "measured_fps": None, "elapsed_s": None,
                "fallback_used": None,
                "note_fr": "ffmpeg absent : aucun encodage "
                           "possible sur cet appareil."}
    hw = _micro_encode(ffmpeg, encoder)
    if hw["works"]:
        return {"requested_encoder": encoder,
                "encoder_used": encoder, "hardware_used": True,
                "works": True, "frames": frames,
                "elapsed_s": hw["elapsed_s"],
                "measured_fps": round(
                    frames / max(hw["elapsed_s"], 0.001), 1),
                "fallback_used": None,
                "note_fr": "Encodage matériel prouvé par "
                           "micro-encodage réel mesuré sur "
                           "cette machine."}
    result = {"requested_encoder": encoder,
              "hardware_detail": hw["detail"],
              "hardware_used": False}
    if fallback != "software":
        return {**result, "encoder_used": None, "works": False,
                "frames": 0, "measured_fps": None,
                "elapsed_s": hw["elapsed_s"],
                "fallback_used": None,
                "note_fr": "Encodeur matériel inutilisable sur "
                           "cette machine (matériel/pilote "
                           "absent) ; aucun fallback demandé, "
                           "rien n'est promis."}
    sw = _micro_encode(ffmpeg, "libx264")
    return {**result,
            "encoder_used": "libx264" if sw["works"] else None,
            "works": sw["works"],
            "frames": frames if sw["works"] else 0,
            "elapsed_s": sw["elapsed_s"],
            "measured_fps": round(
                frames / max(sw["elapsed_s"], 0.001), 1)
            if sw["works"] else None,
            "fallback_used": "software" if sw["works"] else None,
            "note_fr": "Matériel inutilisable ici : fallback "
                       "logiciel libx264 réellement encodé et "
                       "mesuré, hardware_used=false dit tel "
                       "quel. Retester sur l'appareil avec "
                       "GPU réel."}
