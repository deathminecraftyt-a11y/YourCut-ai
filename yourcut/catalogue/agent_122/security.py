"""Agent 122 — Sécurité et protection des données (pure logique stdlib).

Checkpoint catalogue, non intégré au MCP. Principes fail-closed :
asset_id opaque seulement côté IA, aucun secret brut accepté/retourné,
aucun chemin libre, aucun shell. La résolution asset_id -> chemin et le
coffre de secrets (keyring OS / Secure Vault) restent au noyau.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

__all__ = ["verify_extension", "scan_malicious", "redact_secrets",
           "secret_reference_valid", "AuditChain", "transfer_policy",
           "cloud_policy", "secure_delete_file"]

ALLOWED = {
    "video": {"mp4", "mov", "mkv", "webm"},
    "audio": {"wav", "mp3", "flac", "m4a", "ogg"},
    "image": {"png", "jpg", "jpeg", "webp", "avif"},
    "captions": {"srt", "vtt", "ass"},
    "lut": {"cube"},
    "preset": {"json"},
    "template": {"json"},
    "project": {"json", "zip"},
}
# Formats sondés par contenu -> extensions déclarées compatibles.
_SNIFFED_OK = {"mp4": {"mp4", "mov", "m4v"}, "png": {"png"},
               "jpeg": {"jpg", "jpeg"}, "wav": {"wav"}, "mp3": {"mp3"},
               "webvtt": {"vtt"}, "json": {"json"}}
_EXEC_MAGICS = (b"MZ", b"\x7fELF", b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe",
                b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe",
                b"#!", b"PK\x03\x04", b"\x1f\x8b", b"Rar!", b"7z\xbc\xaf\x27\x1c")
_DANGEROUS_EXT = {"exe", "dll", "sh", "bat", "cmd", "ps1", "scr", "msi",
                  "dmg", "jar", "com", "vbs", "js", "html", "htm", "svg"}


def _ext(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def verify_extension(filename: str, kind: str,
                     sniffed_format: str | None = None) -> dict:
    """1073 — extension en liste blanche par kind + cohérence contenu."""
    if not isinstance(filename, str) or "/" in filename or "\\" in filename:
        return {"ok": False, "reason": "invalid_name"}
    parts = filename.lower().split(".")
    if len(parts) > 2 and parts[-2] in _DANGEROUS_EXT:
        return {"ok": False, "reason": "double_extension"}
    ext = _ext(filename)
    if kind not in ALLOWED or ext not in ALLOWED[kind]:
        return {"ok": False, "reason": "extension_not_allowed"}
    if sniffed_format is not None:
        if ext not in _SNIFFED_OK.get(sniffed_format, set()):
            return {"ok": False, "reason": "content_extension_mismatch"}
    return {"ok": True, "reason": "ok", "canonical_ext": ext}


def scan_malicious(header: bytes, declared_ext: str) -> dict:
    """1072 — barrière d'import : magics exécutables/archives rejetés.

    Ne remplace pas un antivirus (moteur séparé) ni le sondage profond.
    """
    if not isinstance(header, (bytes, bytearray)) or not header:
        return {"ok": False, "reason": "empty_or_invalid"}
    if declared_ext.lower().lstrip(".") in _DANGEROUS_EXT:
        return {"ok": False, "reason": "dangerous_extension"}
    for magic in _EXEC_MAGICS:
        if bytes(header).startswith(magic):
            return {"ok": False, "reason": "executable_or_archive_content"}
    return {"ok": True, "reason": "no_known_malicious_magic"}


_SECRET_PATTERNS = [
    re.compile(r"(?i)\b(api[_-]?key|secret|token|password|passwd)\b\s*[:=]\s*\S+"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._-]{8,}"),
]
_SECRET_KEYS = {"api_key", "apikey", "secret", "token", "password",
                "authorization", "private_key"}


def redact_secrets(value):
    """1070/1071 — expurge secrets de tout texte/dict avant journal/IA."""
    if isinstance(value, dict):
        return {k: ("[REDACTED]" if k.lower() in _SECRET_KEYS
                    else redact_secrets(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_secrets(v) for v in value]
    if isinstance(value, str):
        out = value
        for pat in _SECRET_PATTERNS:
            out = pat.sub("[REDACTED]", out)
        return out
    return value


_REF_RE = re.compile(r"^(vault|keyring|env)://[A-Za-z0-9_./-]{1,128}$")


def secret_reference_valid(ref: str) -> bool:
    """1071 — seule une référence de coffre est acceptée, jamais la valeur."""
    return isinstance(ref, str) and bool(_REF_RE.fullmatch(ref))


class AuditChain:
    """1068/1069 — journal d'audit chaîné par hash + historique d'accès.

    Complète yourcut/core/journal.py (durabilité WAL) au niveau politique :
    événements expurgés, asset_id seulement, vérification d'intégrité.
    """

    def __init__(self) -> None:
        self._events: list[dict] = []

    def append(self, actor: str, action: str, asset_id: str | None,
               ts: str, detail: dict | None = None) -> dict:
        if asset_id is not None and not re.fullmatch(
                r"asset_[A-Za-z0-9_-]{8,64}", asset_id):
            raise ValueError("asset_id invalide")
        prev = self._events[-1]["hash"] if self._events else "0" * 64
        body = {"seq": len(self._events), "actor": actor, "action": action,
                "asset_id": asset_id, "ts": ts,
                "detail": redact_secrets(detail or {}), "prev": prev}
        body["hash"] = hashlib.sha256(json.dumps(
            body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        self._events.append(body)
        return dict(body)

    def verify(self) -> bool:
        prev = "0" * 64
        for i, ev in enumerate(self._events):
            if ev["seq"] != i or ev["prev"] != prev:
                return False
            body = {k: ev[k] for k in ev if k != "hash"}
            if hashlib.sha256(json.dumps(
                    body, sort_keys=True,
                    ensure_ascii=False).encode()).hexdigest() != ev["hash"]:
                return False
            prev = ev["hash"]
        return True

    def access_history(self, asset_id: str) -> list[dict]:
        return [dict(e) for e in self._events if e["asset_id"] == asset_id]


def transfer_policy(direction: str, destination: str, size_bytes: int,
                    approved: bool, contains_secrets: bool = False) -> dict:
    """1066 — contrôle des transferts, fail-closed, approbation requise."""
    if direction not in ("import", "export", "cloud_upload", "cloud_download"):
        return {"allowed": False, "reason": "unknown_direction"}
    if contains_secrets:
        return {"allowed": False, "reason": "secrets_never_transferred"}
    if not approved:
        return {"allowed": False, "reason": "approval_required"}
    if not isinstance(size_bytes, int) or size_bytes < 0 or size_bytes > 8 * 1024**3:
        return {"allowed": False, "reason": "size_out_of_bounds"}
    if direction.startswith("cloud") and destination not in ("user_cloud",):
        return {"allowed": False, "reason": "destination_not_allowlisted"}
    return {"allowed": True, "reason": "ok"}


def cloud_policy(enabled: bool, encrypted: bool, approved: bool) -> dict:
    """1065 — stockage cloud facultatif : opt-in + chiffrement + compte.

    L'exécution exige un compte cloud de l'utilisateur (matériel/cloud).
    """
    if not enabled:
        return {"allowed": False, "reason": "cloud_disabled_by_default"}
    if not encrypted:
        return {"allowed": False, "reason": "encryption_required"}
    if not approved:
        return {"allowed": False, "reason": "approval_required"}
    return {"allowed": True, "reason": "ok_requires_user_cloud_account"}


def secure_delete_file(path: Path, passes: int = 1) -> dict:
    """1067 — écrasement + fsync + unlink (fichier régulier, pas symlink).

    Limite honnête : sur SSD/CoW, l'écrasement logique ne garantit pas
    l'effacement physique ; le chiffrement au repos reste la vraie barrière.
    Appelé par le noyau après résolution d'un asset_id, jamais par l'IA.
    """
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        return {"ok": False, "reason": "not_regular_file"}
    size = p.stat().st_size
    with open(p, "r+b") as fh:
        for i in range(max(1, passes)):
            fh.seek(0)
            remaining = size
            while remaining > 0:
                chunk = os.urandom(min(remaining, 1024 * 1024)) if i else \
                    b"\x00" * min(remaining, 1024 * 1024)
                fh.write(chunk)
                remaining -= len(chunk)
            fh.flush()
            os.fsync(fh.fileno())
    p.unlink()
    return {"ok": True, "reason": "overwritten_and_unlinked",
            "bytes": size, "ssd_caveat": True}
