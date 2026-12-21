"""Garde licence IA média — prototype pur, fail-closed (simulation).

Aucun moteur réel n'est déclaré vérifié ici : le registre par défaut ne
contient que des pistes citées par ``docs/catalogue/p1-ia-media.md`` avec
tous les maillons ``verified=False`` / licence inconnue, donc refusés.
Les entrées « vérifiées » n'existent que dans les tests, étiquetées sim.

Chaîne par moteur, trois maillons séparés : ``code``, ``weights``
(poids du modèle), ``data`` (données d'entraînement ou média stock).
Un seul maillon non vérifié, inconnu ou incohérent => refus complet.
Aucun téléchargement, aucun réseau, aucune exécution de moteur.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from urllib.parse import urlparse

SCHEMA = "yourcut.ia-media-licence-gate-sim/1"
LINKS = ("code", "weights", "data")
FUNCTIONS = ("translate", "broll", "background", "upscale")
DISTRIBUTIONS = ("bundled", "download", "separate_process", "cloud_byok", "stock_api")
# Consigne lot I / p1-ia-media : écarté par défaut pour vidéos monétisées.
# Ce n'est pas une affirmation de licence vérifiée dans le registre.
DEFAULT_EXCLUDED_NAME_TOKENS = ("nllb",)

_LICENCE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-+]*$")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_DECISION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{7,}$")
_FLOATING_VERSIONS = {"latest", "stable", "current", "head", "main", "master", "*"}


class CommercialUse(Enum):
    ALLOWED = "allowed"
    FORBIDDEN = "forbidden"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class LicenceLink:
    """Un maillon : code, poids ou données. Tout inconnu par défaut."""

    licence_id: str | None = None          # ex. SPDX, jamais inventé ici
    verified: bool = False                  # doit valoir exactement True
    source_url: str | None = None           # source officielle lue
    verified_on: date | None = None
    commercial_video_use: CommercialUse = CommercialUse.UNKNOWN
    attribution_required: bool | None = None  # None = inconnu => refus
    attribution_text: str | None = None
    restrictions: tuple[str, ...] | None = None  # None = inconnu => refus
    version: str | None = None              # épinglée, jamais flottante
    sha256: str | None = None               # épinglé, 64 hex minuscules


@dataclass(frozen=True)
class NcException:
    """Exception NC/NLLB : décision explicite consignée, portée exacte.

    Ne lève jamais un maillon non vérifié/inconnu, l'attribution, le
    copyleft ou l'épinglage. En simulation, l'authenticité de la
    décision n'est pas prouvée (pas de signature) : à brancher sur
    l'approbation signée avant tout usage réel.
    """

    decision_id: str
    engine_id: str
    engine_version: str
    link_hashes: tuple[tuple[str, str], ...]  # (maillon, sha256) triés
    decided_on: date
    scope: str = "monetized_video"


@dataclass(frozen=True)
class EngineEntry:
    engine_id: str
    function: str
    distribution: str
    version: str | None = None
    links: tuple[tuple[str, LicenceLink], ...] = ()
    exception: NcException | None = None


@dataclass(frozen=True)
class Intent:
    monetized: bool = True  # YourCut autorise la monétisation : défaut strict
    attribution_will_be_shown: bool = False
    restrictions_acknowledged: bool = False
    cloud_consent: bool = False


@dataclass(frozen=True)
class Decision:
    engine_id: str
    allowed: bool
    reasons: tuple[str, ...]
    entry_fingerprint: str
    schema: str = SCHEMA


def _norm_licence(licence_id: str) -> str:
    return unicodedata.normalize("NFKC", licence_id).strip().upper().replace("_", "-").replace(" ", "-")


def _licence_tokens(norm: str) -> tuple[str, ...]:
    return tuple(t for t in re.split(r"[-+.]", norm) if t)


def _is_nc(norm: str) -> bool:
    tokens = _licence_tokens(norm)
    return "NC" in tokens or "NONCOMMERCIAL" in norm.replace("-", "") or "NON-COMMERCIAL" in norm


def _is_copyleft(norm: str) -> bool:
    return any(t in norm for t in ("GPL", "AGPL", "LGPL"))


def _pinned_version(version: object) -> bool:
    if not isinstance(version, str):
        return False
    v = version.strip()
    if not v or v.lower() in _FLOATING_VERSIONS:
        return False
    if any(c in v for c in "*<>=~^| \t"):
        return False
    # « 1.x » / « 1.X » sont flottants, pas épinglés.
    return not any(part.lower() == "x" for part in re.split(r"[.\-_+]", v))


def _valid_source(url: object) -> bool:
    if not isinstance(url, str) or not url.strip():
        return False
    try:
        p = urlparse(url.strip())
    except ValueError:
        return False
    return (
        p.scheme == "https"
        and bool(p.netloc)
        and p.username is None
        and p.password is None
        and "." in p.netloc
    )


def entry_fingerprint(entry: EngineEntry) -> str:
    """Empreinte canonique de l'entrée exacte évaluée (audit)."""
    def link_dict(link: LicenceLink) -> dict:
        return {
            "licence_id": link.licence_id,
            "verified": link.verified is True,
            "source_url": link.source_url,
            "verified_on": link.verified_on.isoformat() if isinstance(link.verified_on, date) else None,
            "commercial_video_use": link.commercial_video_use.value
            if isinstance(link.commercial_video_use, CommercialUse) else str(link.commercial_video_use),
            "attribution_required": link.attribution_required,
            "attribution_text": link.attribution_text,
            "restrictions": list(link.restrictions) if isinstance(link.restrictions, tuple) else None,
            "version": link.version,
            "sha256": link.sha256,
        }

    payload = {
        "schema": SCHEMA,
        "engine_id": entry.engine_id,
        "function": entry.function,
        "distribution": entry.distribution,
        "version": entry.version,
        "links": {name: link_dict(link) for name, link in entry.links},
        "exception_decision_id": entry.exception.decision_id if entry.exception else None,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _exception_valid(entry: EngineEntry, links: dict[str, LicenceLink], today: date) -> bool:
    exc = entry.exception
    if exc is None:
        return False
    expected = tuple(sorted((name, links[name].sha256 or "") for name in LINKS if name in links))
    return (
        isinstance(exc.decision_id, str)
        and bool(_DECISION_RE.match(exc.decision_id))
        and exc.engine_id == entry.engine_id
        and exc.engine_version == entry.version
        and exc.scope == "monetized_video"
        and isinstance(exc.decided_on, date)
        and not isinstance(exc.decided_on, datetime)
        and exc.decided_on <= today
        and tuple(sorted(exc.link_hashes)) == expected
        and len(expected) == len(LINKS)
    )


def evaluate(
    entry: EngineEntry,
    intent: Intent | None = None,
    *,
    today: date,
    max_verification_age_days: int | None = None,
) -> Decision:
    """Refus fail-closed : ``allowed`` seulement si zéro raison.

    ``today`` est explicite (déterminisme des tests). L'ancienneté
    maximale d'une vérification est un choix de l'appelant, pas une
    règle juridique inventée ici : ``None`` = pas de plafond imposé.
    """
    if not isinstance(today, date) or isinstance(today, datetime):
        raise ValueError("today doit être une date (pas datetime)")
    intent = intent if intent is not None else Intent()
    reasons: list[str] = []

    for flag in ("monetized", "attribution_will_be_shown", "restrictions_acknowledged", "cloud_consent"):
        if not isinstance(getattr(intent, flag), bool):
            reasons.append(f"intent.{flag}_not_bool")
    monetized = intent.monetized is True  # non-booléen => traité strict + raison

    if not isinstance(entry.engine_id, str) or not entry.engine_id.strip():
        reasons.append("engine_id_missing")
    if entry.function not in FUNCTIONS:
        reasons.append("function_unknown")
    if entry.distribution not in DISTRIBUTIONS:
        reasons.append("distribution_unknown")
    if not _pinned_version(entry.version):
        reasons.append("engine_version_not_pinned")
    if entry.distribution == "cloud_byok" and intent.cloud_consent is not True:
        reasons.append("cloud_consent_missing")

    names = [name for name, _ in entry.links]
    if sorted(names) != sorted(LINKS) or len(names) != len(set(names)):
        reasons.append("links_must_be_exactly_code_weights_data")
    links = {name: link for name, link in entry.links if name in LINKS}

    nc_links: set[str] = set()
    for name in LINKS:
        link = links.get(name)
        if link is None:
            continue
        p = f"{name}."
        if link.verified is not True:
            reasons.append(p + "licence_not_verified")
        norm = ""
        if not isinstance(link.licence_id, str) or not link.licence_id.strip():
            reasons.append(p + "licence_id_missing")
        elif not link.licence_id.isascii() or not _LICENCE_RE.match(link.licence_id.strip()):
            reasons.append(p + "licence_id_malformed")
        else:
            norm = _norm_licence(link.licence_id)
            if norm in {"UNKNOWN", "PROPRIETARY", "NONE", "UNLICENSED"}:
                reasons.append(p + "licence_id_unknown")
                norm = ""
        if not _valid_source(link.source_url):
            reasons.append(p + "source_url_not_official_https")
        if not isinstance(link.verified_on, date) or isinstance(link.verified_on, datetime):
            reasons.append(p + "verified_on_missing")
        elif link.verified_on > today:
            reasons.append(p + "verified_on_in_future")
        elif max_verification_age_days is not None and (today - link.verified_on).days > max_verification_age_days:
            reasons.append(p + "verification_stale")
        if not isinstance(link.commercial_video_use, CommercialUse):
            reasons.append(p + "commercial_use_not_enum")
        elif monetized and link.commercial_video_use is not CommercialUse.ALLOWED:
            reasons.append(p + f"commercial_video_use_{link.commercial_video_use.value}")
        if norm and _is_nc(norm):
            nc_links.add(name)
            if monetized:
                reasons.append(p + "licence_nc_excluded_by_default")
        if norm:
            tokens = _licence_tokens(norm)
            # ND/SA : compatibilité vidéo non tranchée ici => refus en
            # attente de revue (politique fail-closed de la simulation,
            # pas un avis juridique).
            if "ND" in tokens:
                reasons.append(p + "licence_nd_pending_review")
            if "SA" in tokens:
                reasons.append(p + "licence_sa_pending_review")
            if name == "code" and _is_copyleft(norm) and entry.distribution != "separate_process":
                reasons.append(p + "copyleft_requires_separate_process")
            if "BY" in tokens and link.attribution_required is False:
                reasons.append(p + "attribution_inconsistent_with_licence")
        if not isinstance(link.attribution_required, bool):
            reasons.append(p + "attribution_requirement_unknown")
        elif link.attribution_required:
            if not isinstance(link.attribution_text, str) or not link.attribution_text.strip():
                reasons.append(p + "attribution_text_missing")
            if intent.attribution_will_be_shown is not True:
                reasons.append(p + "attribution_not_shown")
        if link.restrictions is None or not isinstance(link.restrictions, tuple):
            reasons.append(p + "restrictions_unknown")
        elif any(not isinstance(r, str) or not r.strip() for r in link.restrictions):
            reasons.append(p + "restrictions_malformed")
        elif link.restrictions and intent.restrictions_acknowledged is not True:
            reasons.append(p + "restrictions_not_acknowledged")
        if not _pinned_version(link.version):
            reasons.append(p + "version_not_pinned")
        if not isinstance(link.sha256, str) or not _HASH_RE.match(link.sha256) or set(link.sha256) == {"0"}:
            reasons.append(p + "sha256_not_pinned")

    engine_norm = unicodedata.normalize("NFKC", entry.engine_id or "").lower()
    name_excluded = monetized and any(tok in engine_norm for tok in DEFAULT_EXCLUDED_NAME_TOKENS)
    if name_excluded:
        reasons.append("engine_excluded_by_default")

    if (nc_links or name_excluded) and _exception_valid(entry, links, today):
        # L'exception ne lève que NC/nom et le « forbidden » des maillons NC.
        waived = {"engine_excluded_by_default"}
        for name in nc_links:
            waived.add(f"{name}.licence_nc_excluded_by_default")
            waived.add(f"{name}.commercial_video_use_forbidden")
        reasons = [r for r in reasons if r not in waived]

    return Decision(
        engine_id=entry.engine_id if isinstance(entry.engine_id, str) else "",
        allowed=not reasons,
        reasons=tuple(reasons),
        entry_fingerprint=entry_fingerprint(entry),
    )


def evaluate_registry(
    entries: tuple[EngineEntry, ...],
    intent: Intent | None = None,
    *,
    today: date,
    max_verification_age_days: int | None = None,
) -> tuple[Decision, ...]:
    """Doublon d'``engine_id`` = refus des entrées concernées."""
    counts: dict[str, int] = {}
    for e in entries:
        counts[e.engine_id] = counts.get(e.engine_id, 0) + 1
    out = []
    for e in entries:
        d = evaluate(e, intent, today=today, max_verification_age_days=max_verification_age_days)
        if counts.get(e.engine_id, 0) > 1:
            d = Decision(d.engine_id, False, d.reasons + ("duplicate_engine_id",), d.entry_fingerprint)
        out.append(d)
    return tuple(out)


def verify_presented_hashes(entry: EngineEntry, presented: dict[str, str]) -> tuple[str, ...]:
    """Contrôle runtime simulé : hash présenté != épinglé => refus."""
    links = {name: link for name, link in entry.links}
    reasons = []
    for name in LINKS:
        pinned = links[name].sha256 if name in links else None
        if presented.get(name) != pinned or pinned is None:
            reasons.append(f"{name}.presented_hash_mismatch")
    if set(presented) - set(LINKS):
        reasons.append("presented_hash_unknown_link")
    return tuple(reasons)


def attribution_bundle(entry: EngineEntry) -> tuple[str, ...]:
    """Textes d'attribution dédupliqués/triés, pour UI/export."""
    texts = {
        link.attribution_text.strip()
        for _, link in entry.links
        if link.attribution_required is True
        and isinstance(link.attribution_text, str)
        and link.attribution_text.strip()
    }
    return tuple(sorted(texts))


def default_registry() -> tuple[EngineEntry, ...]:
    """Pistes de p1-ia-media, AUCUN statut inventé : tout inconnu/refusé.

    Les noms sont ceux cités comme candidats dans le document ; aucune
    licence, version ni hash n'est affirmé pour eux ici.
    """
    pistes = (
        ("argos-translate", "translate"),
        ("opus-mt", "translate"),
        ("nllb", "translate"),
        ("pexels-stock", "broll"),
        ("rembg", "background"),
        ("real-esrgan", "upscale"),
    )
    return tuple(
        EngineEntry(
            engine_id=engine_id,
            function=function,
            distribution="download",
            version=None,
            links=tuple((name, LicenceLink()) for name in LINKS),
        )
        for engine_id, function in pistes
    )
