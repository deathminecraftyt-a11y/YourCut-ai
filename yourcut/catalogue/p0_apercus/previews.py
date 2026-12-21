"""Contrat P0 — aperçus image avant/après renvoyés à l'IA (logique pure).

Constat d'audit (2026-12-21) : ``yourcut.preview_frame`` /
``preview_contact_sheet`` (``yourcut/core/read_tools.py``) ne renvoient que
des *références* (artifact_id + hash + métadonnées) — « jamais le média ».
Une IA de montage ne peut donc pas *voir* le résultat d'un plan avant de
demander l'approbation : elle approuve à l'aveugle sur un diff JSON.

Ce module définit le contrat manquant, sans aucun rendu ni transport :

- chaque image d'aperçu est adressée par contenu : ``asset_id`` =
  ``pv_<sha256 hex>`` des octets exacts (hashé, immuable, dédupliqué) ;
- un aperçu utile à l'approbation est une *paire* avant/après liée au
  ``plan_hash`` approuvé, au projet, à la révision de base, à la timeline
  et à l'instant (ticks) — impossible de substituer une image d'un autre
  plan/projet/instant sans casser ``pair_hash`` ;
- le descripteur structuré ne contient ni chemin, ni URL, ni base64 ;
  les octets voyagent séparément (bloc image MCP ``{type:image,
  data:<base64>, mimeType}`` côté transport, hors de ce module) ;
- bornes dures : types d'image en liste fermée, taille et dimensions
  plafonnées (un aperçu n'est pas un export), signature magique vérifiée
  contre le type déclaré ;
- l'approbation humaine porte sur ``pair_hash`` + ``plan_hash`` exacts,
  expire, et est à usage unique (rejouable = refusée).

Aucune E/S, aucun rendu, aucune horloge implicite : le temps est injecté.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Optional

__all__ = [
    "MAX_PREVIEW_BYTES",
    "MAX_PREVIEW_DIMENSION",
    "PREVIEW_MEDIA_TYPES",
    "ApprovalReceipt",
    "PreviewAsset",
    "PreviewError",
    "PreviewPair",
    "approve_pair",
    "asset_id_for",
    "build_pair",
    "image_content_block",
    "verify_asset_bytes",
]

# Un aperçu sert à *voir*, pas à livrer : plafonds stricts.
MAX_PREVIEW_BYTES = 2 * 1024 * 1024          # 2 Mio par image
MAX_PREVIEW_DIMENSION = 1920                 # px, côté le plus long
PAIR_TTL = timedelta(minutes=15)             # aligné sur l'expiry des plans

PREVIEW_MEDIA_TYPES = ("image/png", "image/jpeg", "image/webp")

_MAGIC = {
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/webp": (b"RIFF",),  # + "WEBP" en offset 8, vérifié à part
}

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_ASSET_ID_RE = re.compile(r"^pv_[0-9a-f]{64}$")

ROLES = ("before", "after")


class PreviewError(Exception):
    """Erreur typée du contrat d'aperçu (code stable, message FR)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _err(message: str) -> PreviewError:
    return PreviewError("invalid_preview", message)


def asset_id_for(data: bytes) -> str:
    """Identifiant adressé par contenu : mêmes octets = même asset_id."""
    return "pv_" + hashlib.sha256(data).hexdigest()


def _check_id(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise _err(f"{name} : identifiant invalide.")
    return value


def _check_hash(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _HASH_RE.match(value):
        raise _err(f"{name} : hash sha256:<64 hex> requis.")
    return value


def _check_dimension(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) \
            or not 1 <= value <= MAX_PREVIEW_DIMENSION:
        raise _err(f"{name} : entier 1..{MAX_PREVIEW_DIMENSION} requis.")
    return value


def _check_magic(data: bytes, media_type: str) -> None:
    if media_type == "image/webp":
        ok = len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    else:
        ok = any(data.startswith(m) for m in _MAGIC[media_type])
    if not ok:
        raise _err(f"Signature des octets incompatible avec {media_type}.")


@dataclass(frozen=True)
class PreviewAsset:
    """Descripteur d'une image d'aperçu — jamais d'octets, chemin ou URL."""

    asset_id: str
    role: str                      # "before" | "after"
    media_type: str
    width: int
    height: int
    size_bytes: int
    sha256: str                    # "sha256:<hex>" des octets exacts

    def to_dict(self) -> dict[str, Any]:
        return {
            "asset_id": self.asset_id,
            "role": self.role,
            "media_type": self.media_type,
            "width": self.width,
            "height": self.height,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
        }


def _make_asset(role: str, data: bytes, media_type: str,
                width: int, height: int) -> PreviewAsset:
    if role not in ROLES:
        raise _err(f"role : {'|'.join(ROLES)} requis.")
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise _err("Image d'aperçu vide ou non binaire.")
    data = bytes(data)
    if len(data) > MAX_PREVIEW_BYTES:
        raise PreviewError(
            "preview_too_large",
            f"Aperçu de {len(data)} octets > plafond {MAX_PREVIEW_BYTES}.")
    if media_type not in PREVIEW_MEDIA_TYPES:
        raise _err(f"media_type hors liste fermée : {media_type!r}.")
    _check_magic(data, media_type)
    digest = hashlib.sha256(data).hexdigest()
    return PreviewAsset(
        asset_id="pv_" + digest,
        role=role,
        media_type=media_type,
        width=_check_dimension(width, "width"),
        height=_check_dimension(height, "height"),
        size_bytes=len(data),
        sha256="sha256:" + digest,
    )


def verify_asset_bytes(asset: PreviewAsset, data: bytes) -> None:
    """Re-vérifie que des octets correspondent exactement au descripteur.

    À appeler côté transport avant d'émettre le bloc image, et côté
    réception avant de montrer l'image : un asset_id ne doit jamais
    désigner d'autres octets que ceux hashés.
    """
    if not isinstance(data, (bytes, bytearray)):
        raise _err("Octets d'aperçu non binaires.")
    if len(data) != asset.size_bytes or not hmac.compare_digest(
            asset_id_for(bytes(data)), asset.asset_id):
        raise PreviewError(
            "preview_hash_mismatch",
            "Les octets ne correspondent pas à l'asset_id hashé.")


def image_content_block(asset: PreviewAsset, data: bytes) -> dict[str, Any]:
    """Bloc image MCP prêt à émettre (transport), après re-vérification.

    C'est ce bloc — et lui seul — qui permet à l'IA de *voir* l'image.
    Le descripteur structuré (``PreviewPair.to_dict``) reste sans base64.
    """
    verify_asset_bytes(asset, data)
    return {
        "type": "image",
        "data": base64.b64encode(bytes(data)).decode("ascii"),
        "mimeType": asset.media_type,
        "asset_id": asset.asset_id,
        "role": asset.role,
    }


@dataclass(frozen=True)
class PreviewPair:
    """Paire avant/après liée à un plan précis, prête pour approbation."""

    project_id: str
    timeline_id: str
    base_revision: int
    plan_hash: str
    at_ticks: int
    before: PreviewAsset
    after: PreviewAsset
    created_at: datetime
    expires_at: datetime
    pair_hash: str

    def to_dict(self) -> dict[str, Any]:
        """Descripteur structuré : aucun octet, chemin, URL ni base64."""
        return {
            "project_id": self.project_id,
            "timeline_id": self.timeline_id,
            "base_revision": self.base_revision,
            "plan_hash": self.plan_hash,
            "at_ticks": self.at_ticks,
            "before": self.before.to_dict(),
            "after": self.after.to_dict(),
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
            "pair_hash": self.pair_hash,
        }


def _pair_hash(fields: Mapping[str, Any]) -> str:
    canonical = json.dumps(fields, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


def build_pair(*, project_id: str, timeline_id: str, base_revision: int,
               plan_hash: str, at_ticks: int,
               before: tuple[bytes, str, int, int],
               after: tuple[bytes, str, int, int],
               now: datetime) -> PreviewPair:
    """Construit la paire avant/après d'un plan (``plan_preview``).

    ``before``/``after`` = (octets, media_type, width, height) rendus au
    même ``at_ticks`` : avant = révision de base, après = état proposé.
    Refuse une paire identique (aucun changement visible = pas d'aperçu
    honnête à approuver ; l'appelant doit le dire, pas simuler).
    """
    _check_id(project_id, "project_id")
    _check_id(timeline_id, "timeline_id")
    _check_hash(plan_hash, "plan_hash")
    if isinstance(base_revision, bool) or not isinstance(base_revision, int) \
            or base_revision < 0:
        raise _err("base_revision : entier >= 0 requis.")
    if isinstance(at_ticks, bool) or not isinstance(at_ticks, int) \
            or at_ticks < 0:
        raise _err("at_ticks : entier >= 0 requis.")
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise _err("now : datetime conscient du fuseau requis.")
    before_asset = _make_asset("before", *before)
    after_asset = _make_asset("after", *after)
    if before_asset.asset_id == after_asset.asset_id:
        raise PreviewError(
            "preview_unchanged",
            "Avant et après identiques : aucun changement visible à cet "
            "instant ; choisir un autre at_ticks ou le déclarer.")
    fields = {
        "project_id": project_id,
        "timeline_id": timeline_id,
        "base_revision": base_revision,
        "plan_hash": plan_hash,
        "at_ticks": at_ticks,
        "before_asset_id": before_asset.asset_id,
        "after_asset_id": after_asset.asset_id,
    }
    return PreviewPair(
        project_id=project_id, timeline_id=timeline_id,
        base_revision=base_revision, plan_hash=plan_hash,
        at_ticks=at_ticks, before=before_asset, after=after_asset,
        created_at=now, expires_at=now + PAIR_TTL,
        pair_hash=_pair_hash(fields),
    )


@dataclass(frozen=True)
class ApprovalReceipt:
    """Preuve d'approbation humaine portant sur la paire exacte vue."""

    pair_hash: str
    plan_hash: str
    approved_at: datetime
    nonce: str


class _ApprovalLedger:
    """Registre d'usage unique des approbations (en mémoire, injectable).

    La persistance durable relève du store de jobs (``jobs.py``) : ce
    registre prouve la règle « une approbation = une application ».
    """

    def __init__(self) -> None:
        self._used: set[str] = set()

    def consume(self, nonce: str) -> None:
        if nonce in self._used:
            raise PreviewError(
                "approval_replayed",
                "Approbation déjà consommée : refus du rejeu.")
        self._used.add(nonce)


def approve_pair(pair: PreviewPair, *, plan_hash: str, pair_hash: str,
                 nonce: str, now: datetime,
                 ledger: Optional[_ApprovalLedger] = None) -> ApprovalReceipt:
    """Valide l'approbation humaine de la paire *vue* par l'humain/IA.

    Fail-closed : hash de plan ou de paire différent, paire expirée,
    nonce absent ou rejoué = refus typé, aucune application.
    """
    _check_hash(plan_hash, "plan_hash")
    _check_hash(pair_hash, "pair_hash")
    if not isinstance(nonce, str) or not _ID_RE.match(nonce):
        raise _err("nonce d'approbation invalide.")
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise _err("now : datetime conscient du fuseau requis.")
    if now >= pair.expires_at:
        raise PreviewError(
            "preview_expired",
            "Paire d'aperçu expirée : re-rendre avant/après et "
            "re-demander l'approbation.")
    if not hmac.compare_digest(pair.plan_hash, plan_hash) or \
            not hmac.compare_digest(pair.pair_hash, pair_hash):
        raise PreviewError(
            "preview_hash_mismatch",
            "L'approbation ne porte pas sur ce plan / cette paire exacte.")
    if ledger is not None:
        ledger.consume(nonce)
    return ApprovalReceipt(pair_hash=pair.pair_hash, plan_hash=pair.plan_hash,
                           approved_at=now, nonce=nonce)


def utcnow() -> datetime:  # pragma: no cover - commodité transport
    return datetime.now(timezone.utc)
