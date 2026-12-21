"""Prototype pur — contrat d'aperçu avant/après IA, gate fail-closed.

Constat (synthèse P0/P1, 2026-12-21) : le produit ne renvoie à l'IA que
des *références* d'aperçu, jamais d'image ; l'IA approuve donc à
l'aveugle sur un diff JSON. ``p0_apercus/previews.py`` définit déjà une
paire liée au plan, mais rien ne *refuse* une approbation présentée sans
image vue. Ce prototype simule ce gate manquant, en logique pure :

- une référence d'image est bornée (format en liste fermée, taille,
  dimensions, pixels) et adressée par contenu : ``asset_id`` =
  ``pv_<sha256 hex>`` — aucun chemin libre, aucune URL, aucun base64
  dans le descripteur (les octets voyagent hors contrat, côté transport) ;
- avant et après partagent timecode, résolution et format, et diffèrent
  (paire identique = aucun changement visible à juger) ;
- ``preview_hash`` (JSON canonique à domaine séparé) lie le
  ``plan_hash``, les deux ``asset_id``, le timecode et l'expiration :
  altérer un champ casse le hash, re-dérivé à chaque lecture ;
- ``PreviewGate.authorize`` est fail-closed : aperçu absent, hash vu
  absent ou divergent, plan divergent ou remplacé, aperçu expiré ou pas
  encore valide, rejeu = refus typé, aucun reçu. L'IA doit présenter le
  ``preview_hash`` exact de la paire reçue — mais ce hash est copiable
  depuis le descripteur texte, donc l'autorité est côté serveur : le
  transport enregistre la livraison des blocs image
  (``record_delivery``, par session) et le gate exige cette livraison,
  consommée à l'approbation. Sans image émise, pas d'approbation ;
- usage unique sous verrou : N approbations concurrentes de la même
  paire donnent exactement un reçu ; un plan remplacé pendant que l'IA
  regarde invalide l'aperçu même non expiré.

Aucune E/S, aucun rendu, aucune horloge implicite : le temps (secondes
epoch entières) est injecté. Non câblé : ni rendu Craft, ni transport
MCP, ni persistance — voir ``docs/catalogue/preview-contract-sim.md``.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import threading
from dataclasses import dataclass
from typing import Any, Mapping, Optional

__all__ = [
    "ALLOWED_FPS",
    "ALLOWED_FORMATS",
    "CONTRACT_VERSION",
    "MAX_IMAGE_BYTES",
    "MAX_IMAGE_DIMENSION",
    "MAX_IMAGE_PIXELS",
    "MAX_TTL_SECONDS",
    "MIN_LONG_SIDE",
    "ApprovalReceipt",
    "ImageRef",
    "PreviewContract",
    "PreviewGate",
    "PreviewRefusal",
    "build_contract",
    "contract_from_dict",
]

CONTRACT_VERSION = "yourcut.preview-contract-sim/1"

# Un aperçu sert à *voir*, pas à livrer : bornes strictes.
MAX_IMAGE_BYTES = 2 * 1024 * 1024        # 2 Mio par image
MAX_IMAGE_DIMENSION = 1920               # px, chaque côté
MAX_IMAGE_PIXELS = 1920 * 1080           # 1080p ou portrait équivalent
MIN_LONG_SIDE = 320                      # en dessous, rien à juger
MAX_TTL_SECONDS = 900                    # 15 min, aligné plans P0
MAX_CLOCK_SKEW_SECONDS = 60
DEFAULT_MAX_CONSUMED = 10_000

ALLOWED_FORMATS = ("image/png", "image/jpeg", "image/webp")
# (numérateur, dénominateur) — liste fermée, pas de fps libre.
ALLOWED_FPS = (
    (24000, 1001), (24, 1), (25, 1), (30000, 1001), (30, 1),
    (50, 1), (60000, 1001), (60, 1),
)

_HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_ASSET_ID_RE = re.compile(r"^pv_[0-9a-f]{64}$")
_APPROVAL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")

# Clés qui désigneraient un chemin libre ou des octets embarqués : refus
# explicite, distinct d'une simple clé inconnue.
_FORBIDDEN_KEYS = frozenset({
    "path", "file", "filename", "filepath", "url", "uri", "href",
    "data", "base64", "bytes", "content",
})

_REF_KEYS = frozenset({
    "asset_id", "sha256", "format", "width", "height",
    "size_bytes", "timecode_ticks",
})
_CONTRACT_KEYS = frozenset({
    "version", "plan_hash", "before", "after", "fps_num", "fps_den",
    "created_at", "expires_at", "preview_hash",
})


class PreviewRefusal(Exception):
    """Refus typé du gate (code stable, message FR). Jamais de reçu."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _refuse(code: str, message: str) -> PreviewRefusal:
    return PreviewRefusal(code, message)


def _check_int(value: Any, name: str, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) \
            or not lo <= value <= hi:
        raise _refuse("invalid_preview",
                      f"{name} : entier {lo}..{hi} requis.")
    return value


def _check_hash(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _HASH_RE.match(value):
        raise _refuse("invalid_preview",
                      f"{name} : hash sha256:<64 hex> requis.")
    return value


def _check_keys(mapping: Any, allowed: frozenset, name: str) -> Mapping:
    if not isinstance(mapping, Mapping):
        raise _refuse("invalid_preview", f"{name} : objet requis.")
    keys = set(mapping.keys())
    forbidden = keys & _FORBIDDEN_KEYS
    if forbidden:
        raise _refuse(
            "free_path_forbidden",
            f"{name} : clé(s) {sorted(forbidden)} interdite(s) — "
            "asset_id seulement, aucun chemin/URL/octets embarqués.")
    if keys != allowed:
        raise _refuse(
            "invalid_preview",
            f"{name} : clés exactes {sorted(allowed)} requises, "
            f"reçu {sorted(str(k) for k in keys)}.")
    return mapping


@dataclass(frozen=True)
class ImageRef:
    """Référence bornée d'une image d'aperçu — jamais d'octets/chemin."""

    asset_id: str
    sha256: str
    format: str
    width: int
    height: int
    size_bytes: int
    timecode_ticks: int

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) \
                or not _ASSET_ID_RE.match(self.asset_id):
            raise _refuse(
                "free_path_forbidden",
                "asset_id : pv_<sha256 hex> requis — aucun chemin libre, "
                "URL ou identifiant arbitraire.")
        _check_hash(self.sha256, "sha256")
        if not hmac.compare_digest(self.asset_id[3:], self.sha256[7:]):
            raise _refuse(
                "preview_hash_mismatch",
                "asset_id ne correspond pas au sha256 déclaré.")
        if self.format not in ALLOWED_FORMATS:
            raise _refuse(
                "invalid_preview",
                f"format hors liste fermée {ALLOWED_FORMATS} : "
                f"{self.format!r}.")
        _check_int(self.width, "width", 1, MAX_IMAGE_DIMENSION)
        _check_int(self.height, "height", 1, MAX_IMAGE_DIMENSION)
        if self.width * self.height > MAX_IMAGE_PIXELS:
            raise _refuse(
                "invalid_preview",
                f"pixels {self.width}x{self.height} > plafond "
                f"{MAX_IMAGE_PIXELS}.")
        if max(self.width, self.height) < MIN_LONG_SIDE:
            raise _refuse(
                "invalid_preview",
                f"grand côté < {MIN_LONG_SIDE}px : aperçu trop petit "
                "pour juger un changement.")
        _check_int(self.size_bytes, "size_bytes", 1, MAX_IMAGE_BYTES)
        _check_int(self.timecode_ticks, "timecode_ticks", 0, 2**63 - 1)

    def to_dict(self) -> dict[str, Any]:
        return {
            "asset_id": self.asset_id,
            "sha256": self.sha256,
            "format": self.format,
            "width": self.width,
            "height": self.height,
            "size_bytes": self.size_bytes,
            "timecode_ticks": self.timecode_ticks,
        }

    @classmethod
    def from_dict(cls, data: Any, name: str = "image") -> "ImageRef":
        m = _check_keys(data, _REF_KEYS, name)
        return cls(
            asset_id=m["asset_id"], sha256=m["sha256"],
            format=m["format"], width=m["width"], height=m["height"],
            size_bytes=m["size_bytes"],
            timecode_ticks=m["timecode_ticks"],
        )


def _preview_hash(fields: Mapping[str, Any]) -> str:
    canonical = json.dumps(
        fields, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False).encode("utf-8")
    digest = hashlib.sha256(
        CONTRACT_VERSION.encode("utf-8") + b"\n" + canonical).hexdigest()
    return "sha256:" + digest


@dataclass(frozen=True)
class PreviewContract:
    """Paire avant/après liée à un plan, prête à être *vue* puis jugée."""

    plan_hash: str
    before: ImageRef
    after: ImageRef
    fps_num: int
    fps_den: int
    created_at: int
    expires_at: int
    preview_hash: str

    def __post_init__(self) -> None:
        _check_hash(self.plan_hash, "plan_hash")
        if not isinstance(self.before, ImageRef) \
                or not isinstance(self.after, ImageRef):
            raise _refuse("preview_absent",
                          "before et after (ImageRef) requis tous deux.")
        if self.before.timecode_ticks != self.after.timecode_ticks:
            raise _refuse(
                "preview_mismatch",
                "avant/après à des timecodes différents : comparaison "
                "honnête impossible.")
        if (self.before.width, self.before.height) != \
                (self.after.width, self.after.height):
            raise _refuse(
                "preview_mismatch",
                "avant/après à des résolutions différentes.")
        if self.before.format != self.after.format:
            raise _refuse("preview_mismatch",
                          "avant/après à des formats différents.")
        if self.before.asset_id == self.after.asset_id:
            raise _refuse(
                "preview_unchanged",
                "avant et après identiques : aucun changement visible "
                "à cet instant ; choisir un autre timecode ou déclarer "
                "le changement non visuel hors de ce contrat.")
        if (self.fps_num, self.fps_den) not in ALLOWED_FPS:
            raise _refuse(
                "invalid_preview",
                f"fps {self.fps_num}/{self.fps_den} hors liste fermée.")
        _check_int(self.created_at, "created_at", 0, 2**63 - 1)
        _check_int(self.expires_at, "expires_at", 0, 2**63 - 1)
        ttl = self.expires_at - self.created_at
        if not 1 <= ttl <= MAX_TTL_SECONDS:
            raise _refuse(
                "invalid_preview",
                f"TTL {ttl}s hors 1..{MAX_TTL_SECONDS}s.")
        _check_hash(self.preview_hash, "preview_hash")
        if not hmac.compare_digest(self.preview_hash,
                                   _preview_hash(self._fields())):
            raise _refuse(
                "preview_hash_mismatch",
                "preview_hash ne correspond pas au contenu : contrat "
                "altéré ou forgé.")

    def _fields(self) -> dict[str, Any]:
        return {
            "version": CONTRACT_VERSION,
            "plan_hash": self.plan_hash,
            "before": self.before.to_dict(),
            "after": self.after.to_dict(),
            "fps_num": self.fps_num,
            "fps_den": self.fps_den,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
        }

    @property
    def timecode_ticks(self) -> int:
        return self.before.timecode_ticks

    def to_dict(self) -> dict[str, Any]:
        d = self._fields()
        d["preview_hash"] = self.preview_hash
        return d


def build_contract(*, plan_hash: str, before: ImageRef, after: ImageRef,
                   fps_num: int, fps_den: int, created_at: int,
                   ttl_seconds: int = MAX_TTL_SECONDS) -> PreviewContract:
    """Construit un contrat valide (hash dérivé, jamais fourni)."""
    _check_int(ttl_seconds, "ttl_seconds", 1, MAX_TTL_SECONDS)
    _check_int(created_at, "created_at", 0, 2**63 - 1 - MAX_TTL_SECONDS)
    if not isinstance(before, ImageRef) or not isinstance(after, ImageRef):
        raise _refuse("preview_absent",
                      "before et after (ImageRef) requis tous deux.")
    fields = {
        "version": CONTRACT_VERSION,
        "plan_hash": plan_hash,
        "before": before.to_dict(),
        "after": after.to_dict(),
        "fps_num": fps_num,
        "fps_den": fps_den,
        "created_at": created_at,
        "expires_at": created_at + ttl_seconds,
    }
    return PreviewContract(
        plan_hash=plan_hash, before=before, after=after,
        fps_num=fps_num, fps_den=fps_den, created_at=created_at,
        expires_at=created_at + ttl_seconds,
        preview_hash=_preview_hash(fields),
    )


def contract_from_dict(data: Any) -> PreviewContract:
    """Lecture stricte d'un contrat non fiable : tout écart = refus.

    Clés exactes, types exacts, hash re-dérivé — un champ altéré
    (plan, asset, expiration, dimension…) casse ``preview_hash``.
    """
    if data is None:
        raise _refuse("preview_absent", "aucun aperçu fourni.")
    m = _check_keys(data, _CONTRACT_KEYS, "contrat")
    if m["version"] != CONTRACT_VERSION:
        raise _refuse("invalid_preview",
                      f"version {m['version']!r} non reconnue.")
    return PreviewContract(
        plan_hash=m["plan_hash"],
        before=ImageRef.from_dict(m["before"], "before"),
        after=ImageRef.from_dict(m["after"], "after"),
        fps_num=m["fps_num"], fps_den=m["fps_den"],
        created_at=m["created_at"], expires_at=m["expires_at"],
        preview_hash=m["preview_hash"],
    )


@dataclass(frozen=True)
class ApprovalReceipt:
    """Reçu liant l'approbation à la paire exacte présentée comme vue."""

    approval_id: str
    plan_hash: str
    preview_hash: str
    before_asset_id: str
    after_asset_id: str
    timecode_ticks: int
    approved_at: int


class PreviewGate:
    """Gate d'approbation IA : pas d'image vue, pas d'approbation.

    État simulé en mémoire (persistance = store de jobs, hors lot) :
    plan courant attendu, approbations et aperçus consommés. Le
    contrôle-et-consommation est atomique sous verrou : la concurrence
    ne produit jamais deux reçus pour la même paire.
    """

    def __init__(self, max_consumed: int = DEFAULT_MAX_CONSUMED) -> None:
        _check_int(max_consumed, "max_consumed", 1, 1_000_000)
        self._max_consumed = max_consumed
        self._lock = threading.Lock()
        self._current_plan_hash: Optional[str] = None
        self._consumed_approvals: set[str] = set()
        self._consumed_previews: set[str] = set()
        self._deliveries: set[tuple[str, str]] = set()

    def expect_plan(self, plan_hash: str) -> None:
        """Fixe/remplace le plan courant ; l'ancien aperçu devient périmé
        même s'il n'est pas expiré (plan remplacé pendant la lecture)."""
        _check_hash(plan_hash, "plan_hash")
        with self._lock:
            self._current_plan_hash = plan_hash

    @staticmethod
    def _revalidate(contract: Any) -> PreviewContract:
        if contract is None or not isinstance(contract, PreviewContract):
            raise _refuse(
                "preview_absent",
                "aucun aperçu avant/après : approbation sans image "
                "interdite.")
        # Re-dérivation défensive : un objet forgé sans passer par
        # __post_init__ (object.__new__) ne doit pas passer le gate.
        try:
            contract.__post_init__()
        except PreviewRefusal:
            raise
        except Exception as exc:  # champs absents/altérés
            raise _refuse("invalid_preview",
                          f"contrat illisible : {exc}") from exc
        return contract

    @staticmethod
    def _check_session(session_id: Any) -> str:
        if not isinstance(session_id, str) \
                or not _APPROVAL_ID_RE.match(session_id):
            raise _refuse("invalid_preview", "session_id invalide.")
        return session_id

    def record_delivery(self, contract: PreviewContract, *,
                        session_id: str, now: int) -> None:
        """Enregistre l'émission des blocs image par le transport.

        Appelé côté serveur au moment d'émettre avant+après vers la
        session IA — jamais par l'IA elle-même. Sans cet enregistrement,
        ``authorize`` refuse : un hash copié du descripteur ne suffit
        pas. (Prouve l'émission serveur, pas le traitement des pixels
        par le modèle — limite du transport, non vérifiée ici.)
        """
        _check_int(now, "now", 0, 2**63 - 1)
        self._check_session(session_id)
        contract = self._revalidate(contract)
        if now >= contract.expires_at:
            raise _refuse("preview_expired",
                          "livraison d'un aperçu déjà expiré refusée.")
        with self._lock:
            if self._current_plan_hash is not None and not \
                    hmac.compare_digest(self._current_plan_hash,
                                        contract.plan_hash):
                raise _refuse(
                    "stale_plan",
                    "plan remplacé : ne pas émettre un aperçu périmé.")
            if len(self._deliveries) >= self._max_consumed:
                raise _refuse(
                    "gate_saturated",
                    "registre de livraisons plein : gate fermé.")
            self._deliveries.add((contract.preview_hash, session_id))

    def authorize(self, contract: Optional[PreviewContract], *,
                  expected_plan_hash: Optional[str],
                  seen_preview_hash: Optional[str],
                  approval_id: str, session_id: str,
                  now: int) -> ApprovalReceipt:
        """Autorise ou refuse, fail-closed dans tous les cas douteux.

        Exige : contrat valide et non expiré, ``seen_preview_hash``
        exact, plan attendu = plan du contrat = plan courant, et une
        livraison serveur enregistrée pour cette session (consommée).
        """
        _check_int(now, "now", 0, 2**63 - 1)
        if not isinstance(approval_id, str) \
                or not _APPROVAL_ID_RE.match(approval_id):
            raise _refuse("invalid_preview", "approval_id invalide.")
        contract = self._revalidate(contract)
        self._check_session(session_id)
        if seen_preview_hash is None:
            raise _refuse(
                "preview_absent",
                "l'IA n'a présenté aucun preview_hash vu : "
                "approbation sans image interdite.")
        _check_hash(seen_preview_hash, "seen_preview_hash")
        if expected_plan_hash is None:
            raise _refuse("preview_absent",
                          "aucun plan attendu : rien à approuver.")
        _check_hash(expected_plan_hash, "expected_plan_hash")
        if now < contract.created_at - MAX_CLOCK_SKEW_SECONDS:
            raise _refuse("preview_not_yet_valid",
                          "aperçu daté dans le futur au-delà du skew.")
        if now >= contract.expires_at:
            raise _refuse(
                "preview_expired",
                "aperçu expiré : re-rendre avant/après et re-présenter "
                "l'image à l'IA.")
        if not hmac.compare_digest(seen_preview_hash,
                                   contract.preview_hash):
            raise _refuse(
                "preview_hash_mismatch",
                "le preview_hash vu par l'IA diffère du contrat : "
                "elle n'a pas vu cette paire.")
        if not hmac.compare_digest(expected_plan_hash,
                                   contract.plan_hash):
            raise _refuse(
                "preview_hash_mismatch",
                "l'aperçu ne porte pas sur le plan à approuver.")
        with self._lock:
            if self._current_plan_hash is not None and not \
                    hmac.compare_digest(self._current_plan_hash,
                                        contract.plan_hash):
                raise _refuse(
                    "stale_plan",
                    "plan remplacé depuis le rendu de l'aperçu : "
                    "re-rendre avant/après sur le plan courant.")
            if approval_id in self._consumed_approvals or \
                    contract.preview_hash in self._consumed_previews:
                raise _refuse(
                    "approval_replayed",
                    "approbation ou aperçu déjà consommé : refus du "
                    "rejeu.")
            if (contract.preview_hash, session_id) not in \
                    self._deliveries:
                raise _refuse(
                    "preview_absent",
                    "aucune livraison d'image enregistrée pour cette "
                    "session : l'IA n'a pas reçu la paire, approbation "
                    "sans image interdite.")
            if len(self._consumed_previews) >= self._max_consumed:
                # Saturé = fermé, jamais d'éviction qui rouvrirait le
                # rejeu des anciennes approbations.
                raise _refuse(
                    "gate_saturated",
                    "registre anti-rejeu plein : gate fermé jusqu'à "
                    "persistance/purge prouvée.")
            self._deliveries.discard((contract.preview_hash, session_id))
            self._consumed_approvals.add(approval_id)
            self._consumed_previews.add(contract.preview_hash)
        return ApprovalReceipt(
            approval_id=approval_id,
            plan_hash=contract.plan_hash,
            preview_hash=contract.preview_hash,
            before_asset_id=contract.before.asset_id,
            after_asset_id=contract.after.asset_id,
            timecode_ticks=contract.timecode_ticks,
            approved_at=now,
        )
