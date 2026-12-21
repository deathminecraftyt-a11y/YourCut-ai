"""Garde assets libres musique/B-roll — prototype pur, fail-closed (simulation).

YourCut autorise la monétisation des vidéos produites : un asset musique
ou B-roll n'entre donc dans un export que si, **par asset**, sa licence,
sa source, sa date de vérification, son attribution et son hash sont
connus, cohérents et épinglés. Tout inconnu refuse.

Règles centrales :

- licence inconnue, non vérifiée ou incohérente => refus ;
- licence NC (NonCommercial) ou ND (NoDerivatives) => refus **sans
  décision explicite consignée** à portée exacte (asset + hash + licence
  + clauses levées exactement celles présentes). Politique prototype
  volontairement plus stricte que le droit : même un usage non monétisé
  ou non modifié exige la décision, pour qu'un simple drapeau d'intention
  ne contourne pas la garde ;
- usage commercial : l'intention par défaut est monétisée, l'asset doit
  déclarer l'usage commercial autorisé (une décision NC valide lève le
  seul blocage NC, jamais un usage commercial inconnu) ;
- hash SHA-256 épinglé dans le registre et, à l'export, hash présenté
  obligatoirement égal (comparaison à temps constant) ;
- crédit d'export généré **seulement si la licence l'exige**
  (``attribution_required is True``) ; aucun crédit YourCut n'est ajouté
  (mention YourCut dans le logiciel seulement, rien dans les vidéos).

Aucun asset réel n'est déclaré vérifié ici : le registre par défaut est
vide. Les entrées « vérifiées » n'existent que dans les tests, étiquetées
``sim-*`` avec des sources réservées (``example.invalid``), acceptées
uniquement quand ``simulation=True`` est passé explicitement.
Aucun téléchargement, aucun réseau, aucune lecture de fichier média.
L'authenticité d'une décision n'est pas prouvée (pas de signature) :
à brancher sur l'approbation signée avant tout usage réel.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from urllib.parse import urlparse

SCHEMA = "yourcut.assets-libres-gate-sim/1"
KINDS = ("music", "broll")
DECISION_SCOPE = "yourcut_video_export"
WAIVERS = ("nc", "nd")

_ASSET_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")
_LICENCE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+\-]*$")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_DECISION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{7,}$")
_FLOATING = {"latest", "stable", "current", "head", "main", "master", "*"}
_UNKNOWN_LICENCES = {
    "unknown", "inconnue", "inconnu", "none", "n/a", "na", "proprietary",
    "proprietaire", "all-rights-reserved", "tous-droits-reserves",
    "royalty-free", "libre-de-droits", "free", "gratuit",
}
_PLACEHOLDERS = {"unknown", "inconnu", "inconnue", "n/a", "na", "none", "-", "?"}
_RESERVED_SUFFIXES = (".invalid", ".test", ".localhost", ".example")
_RESERVED_HOSTS = {"example.com", "example.net", "example.org", "localhost"}


class CommercialUse(Enum):
    ALLOWED = "allowed"
    FORBIDDEN = "forbidden"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class LicenceProfile:
    """Sémantique générique connue d'une licence (contrôle de cohérence).

    Ce n'est pas un avis juridique et ne remplace pas la lecture de la
    licence réelle de l'asset, dans sa version et sa juridiction.
    """

    commercial_allowed: bool
    attribution_required: bool
    nc: bool = False
    nd: bool = False
    sa: bool = False


# Profils Creative Commons génériques. Une licence hors profil n'est pas
# refusée pour ce seul motif, mais elle doit alors tout déclarer et tout
# prouver (vérifiée, commerciale, attribution connue, restrictions
# accusées) ; les jetons NC/ND restent détectés dans son identifiant.
LICENCE_PROFILES: dict[str, LicenceProfile] = {
    "CC0-1.0": LicenceProfile(True, False),
    "CC-BY-4.0": LicenceProfile(True, True),
    "CC-BY-SA-4.0": LicenceProfile(True, True, sa=True),
    "CC-BY-NC-4.0": LicenceProfile(False, True, nc=True),
    "CC-BY-ND-4.0": LicenceProfile(True, True, nd=True),
    "CC-BY-NC-SA-4.0": LicenceProfile(False, True, nc=True, sa=True),
    "CC-BY-NC-ND-4.0": LicenceProfile(False, True, nc=True, nd=True),
}


@dataclass(frozen=True)
class AssetEntry:
    """Un asset musique/B-roll. Tout inconnu par défaut => refusé."""

    asset_id: str
    kind: str  # "music" | "broll"
    title: str | None = None
    creator: str | None = None
    licence_id: str | None = None            # ex. SPDX, jamais inventé ici
    licence_version: str | None = None       # épinglée, jamais flottante
    licence_verified: bool = False           # doit valoir exactement True
    source_url: str | None = None            # page officielle de la licence
    verified_on: date | None = None          # date de lecture de la source
    commercial_use: CommercialUse = CommercialUse.UNKNOWN
    attribution_required: bool | None = None  # None = inconnu => refus
    attribution_text: str | None = None
    restrictions: tuple[str, ...] | None = None  # None = inconnu => refus
    sha256: str | None = None                # hash épinglé du fichier asset


@dataclass(frozen=True)
class ExplicitDecision:
    """Décision explicite levant NC et/ou ND, à portée exacte.

    Ne lève jamais une licence inconnue/non vérifiée/incohérente, un
    usage commercial inconnu, une attribution manquante, des restrictions
    non accusées ou un hash absent/différent. En simulation, son
    authenticité n'est pas prouvée (pas de signature).
    """

    decision_id: str
    asset_id: str
    sha256: str
    licence_id: str
    waivers: tuple[str, ...]  # sous-ensemble non vide de ("nc", "nd")
    decided_on: date
    scope: str = DECISION_SCOPE


@dataclass(frozen=True)
class Intent:
    """Usage visé. Défauts = cas YourCut le plus exigeant."""

    monetized: bool = True
    modified: bool = True  # coupe/boucle/fondu/trim = dérivé présumé
    acknowledged_restrictions: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class Decision:
    asset_id: str
    allowed: bool
    reasons: tuple[str, ...] = ()
    credit_line: str | None = None  # seulement si licence exige attribution


@dataclass(frozen=True)
class ExportDecision:
    allowed: bool
    per_asset: tuple[Decision, ...] = ()
    bundle_reasons: tuple[str, ...] = ()
    credits: tuple[str, ...] = ()  # vide si refus ou si aucune licence ne l'exige


def default_registry() -> tuple[AssetEntry, ...]:
    """Aucun asset réel vérifié dans ce prototype : registre vide."""
    return ()


def _clean_text(value: object, max_len: int = 200) -> str | None:
    if not isinstance(value, str):
        return None
    text = unicodedata.normalize("NFC", value).strip()
    if not text or len(text) > max_len or text.casefold() in _PLACEHOLDERS:
        return None
    if any(unicodedata.category(ch) == "Cc" for ch in text):
        return None  # pas de saut de ligne : pas de crédit forgé
    return text


def _valid_date(value: object, today: date) -> bool:
    return (
        isinstance(value, date)
        and not isinstance(value, datetime)
        and value <= today
    )


def _pinned_version(value: object) -> bool:
    if not isinstance(value, str):
        return False
    version = value.strip()
    if not version or version.casefold() in _FLOATING:
        return False
    return not any(tok in version for tok in ("*", ">", "<", "=", "~", "^", " "))


def _valid_hash(value: object) -> bool:
    return (
        isinstance(value, str)
        and bool(_HASH_RE.match(value))
        and value != "0" * 64
        and len(set(value)) > 1
    )


def _source_ok(url: object, *, simulation: bool, asset_id: str) -> bool:
    if not isinstance(url, str) or not url.strip():
        return False
    if any(ch.isspace() or unicodedata.category(ch) == "Cc" for ch in url):
        return False
    try:
        parsed = urlparse(url.strip())
        _ = parsed.port  # lève si port mal formé
    except ValueError:
        return False
    if parsed.scheme != "https" or not parsed.hostname:
        return False
    if parsed.username or parsed.password or parsed.fragment:
        return False
    host = parsed.hostname.casefold()
    reserved = host in _RESERVED_HOSTS or host.endswith(_RESERVED_SUFFIXES)
    if reserved:
        # Sources réservées réservées aux fixtures sim-* explicites.
        return simulation and asset_id.startswith("sim-")
    return "." in host


def licence_flags(licence_id: str) -> tuple[bool, bool, bool]:
    """(nc, nd, sa) déduits du profil connu ou des jetons de l'identifiant."""
    profile = LICENCE_PROFILES.get(licence_id.upper())
    if profile is not None:
        return profile.nc, profile.nd, profile.sa
    upper = licence_id.upper().replace("_", "-")
    tokens = set(upper.split("-"))
    nc = "NC" in tokens or "NONCOMMERCIAL" in upper.replace("-", "")
    nd = "ND" in tokens or "NODERIVATIVES" in upper.replace("-", "")
    sa = "SA" in tokens or "SHAREALIKE" in upper.replace("-", "")
    return nc, nd, sa


def _decision_reasons(
    decision: ExplicitDecision | None,
    entry: AssetEntry,
    needed: tuple[str, ...],
    today: date,
) -> tuple[bool, list[str]]:
    """(décision valide ?, raisons). Sans clause NC/ND, décision = refus."""
    if not needed:
        if decision is not None:
            return False, ["decision_inutile_sans_nc_nd"]
        return False, []
    if decision is None:
        return False, [f"licence_{w}_sans_decision" for w in needed]
    reasons: list[str] = []
    if not isinstance(decision.decision_id, str) or not _DECISION_RE.match(
        decision.decision_id
    ):
        reasons.append("decision_id_mal_forme")
    if decision.asset_id != entry.asset_id:
        reasons.append("decision_autre_asset")
    if not _valid_hash(decision.sha256) or decision.sha256 != entry.sha256:
        reasons.append("decision_hash_different")
    if decision.licence_id != entry.licence_id:
        reasons.append("decision_licence_differente")
    waivers = decision.waivers
    if (
        not isinstance(waivers, tuple)
        or not waivers
        or len(set(waivers)) != len(waivers)
        or any(w not in WAIVERS for w in waivers)
    ):
        reasons.append("decision_clauses_mal_formees")
    elif tuple(sorted(waivers)) != tuple(sorted(needed)):
        reasons.append("decision_clauses_ne_couvrent_pas_exactement")
    if decision.scope != DECISION_SCOPE:
        reasons.append("decision_portee_inconnue")
    if not _valid_date(decision.decided_on, today):
        reasons.append("decision_date_invalide_ou_future")
    return not reasons, reasons


def evaluate(
    entry: AssetEntry,
    intent: Intent | None = None,
    decision: ExplicitDecision | None = None,
    *,
    presented_sha256: str | None = None,
    require_presented_hash: bool = False,
    simulation: bool = False,
    today: date | None = None,
) -> Decision:
    """Évalue un asset. Collecte toutes les raisons de refus (fail-closed)."""
    today = today if today is not None else date.today()
    reasons: list[str] = []
    if not isinstance(entry, AssetEntry):
        return Decision(asset_id="", allowed=False, reasons=("asset_mal_forme",))
    if intent is None:
        intent = Intent()
    if (
        not isinstance(intent, Intent)
        or not isinstance(intent.monetized, bool)
        or not isinstance(intent.modified, bool)
        or not isinstance(intent.acknowledged_restrictions, (frozenset, set))
        or any(not isinstance(r, str) for r in intent.acknowledged_restrictions)
    ):
        # Intention illisible => cas le plus exigeant, et refus explicite.
        reasons.append("intention_mal_formee")
        intent = Intent()
    if decision is not None and not isinstance(decision, ExplicitDecision):
        reasons.append("decision_mal_formee")
        decision = None

    asset_id = entry.asset_id if isinstance(entry.asset_id, str) else ""
    if not _ASSET_ID_RE.match(asset_id):
        reasons.append("asset_id_mal_forme")
    if entry.kind not in KINDS:
        reasons.append("type_asset_inconnu")
    if _clean_text(entry.title) is None:
        reasons.append("titre_manquant_ou_placeholder")
    if _clean_text(entry.creator) is None:
        reasons.append("createur_manquant_ou_placeholder")

    # Licence : inconnue, non vérifiée ou mal formée => refus.
    licence_id = entry.licence_id.strip() if isinstance(entry.licence_id, str) else ""
    licence_known = (
        bool(licence_id)
        and bool(_LICENCE_RE.match(licence_id))
        and licence_id.casefold() not in _UNKNOWN_LICENCES
    )
    if not licence_known:
        reasons.append("licence_inconnue")
    if entry.licence_verified is not True:  # 1 / "yes" ne comptent pas
        reasons.append("licence_non_verifiee")
    if not _pinned_version(entry.licence_version):
        reasons.append("version_licence_non_epinglee")
    profile = LICENCE_PROFILES.get(licence_id.upper()) if licence_known else None
    if profile is not None and isinstance(entry.licence_version, str):
        expected = licence_id.rsplit("-", 1)[-1]
        if entry.licence_version.strip() != expected:
            reasons.append("version_licence_incoherente_avec_id")

    if not _source_ok(entry.source_url, simulation=simulation, asset_id=asset_id):
        reasons.append("source_licence_absente_ou_non_https")
    if not _valid_date(entry.verified_on, today):
        reasons.append("date_verification_absente_invalide_ou_future")

    # Cohérence avec le profil connu : une déclaration fausse refuse,
    # même avec décision (la décision lève une clause, pas un mensonge).
    nc = nd = sa = False
    if licence_known:
        nc, nd, sa = licence_flags(licence_id)
    if profile is not None:
        if entry.commercial_use is CommercialUse.ALLOWED and not profile.commercial_allowed:
            reasons.append("usage_commercial_incoherent_avec_licence")
        if entry.commercial_use is CommercialUse.FORBIDDEN and profile.commercial_allowed:
            reasons.append("usage_commercial_incoherent_avec_licence")
        if (
            isinstance(entry.attribution_required, bool)
            and entry.attribution_required is not profile.attribution_required
        ):
            reasons.append("attribution_incoherente_avec_licence")

    needed = tuple(w for w, present in (("nc", nc), ("nd", nd)) if present)
    decision_valid, decision_reasons = _decision_reasons(
        decision, entry, needed, today
    )
    reasons.extend(decision_reasons)

    # Usage commercial : inconnu jamais levé ; interdit levé uniquement
    # par une décision NC valide quand l'usage visé est monétisé.
    if intent.monetized:
        if entry.commercial_use is CommercialUse.UNKNOWN or not isinstance(
            entry.commercial_use, CommercialUse
        ):
            reasons.append("usage_commercial_inconnu")
        elif entry.commercial_use is CommercialUse.FORBIDDEN and not (
            decision_valid and nc
        ):
            reasons.append("usage_commercial_interdit")

    # Attribution : inconnue refuse ; exigée => texte propre obligatoire ;
    # non exigée => aucun crédit, même si un texte traîne dans le registre.
    attribution_text = _clean_text(entry.attribution_text, max_len=500)
    if not isinstance(entry.attribution_required, bool):
        reasons.append("attribution_requise_inconnue")
    elif entry.attribution_required and attribution_text is None:
        reasons.append("texte_attribution_manquant_ou_invalide")

    # Restrictions : inconnues refusent ; déclarées => accusé exact requis.
    restrictions = entry.restrictions
    if restrictions is None or not isinstance(restrictions, tuple):
        reasons.append("restrictions_inconnues")
    else:
        cleaned = [_clean_text(r) for r in restrictions]
        if any(c is None for c in cleaned) or len(set(cleaned)) != len(cleaned):
            reasons.append("restrictions_mal_formees")
        else:
            missing = [c for c in cleaned if c not in intent.acknowledged_restrictions]
            if missing:
                reasons.append("restrictions_non_accusees")
            if sa and not cleaned:
                reasons.append("partage_a_l_identique_non_declare_en_restriction")

    # Hash épinglé, et à l'export hash présenté obligatoirement égal.
    if not _valid_hash(entry.sha256):
        reasons.append("hash_non_epingle_ou_mal_forme")
    if require_presented_hash and presented_sha256 is None:
        reasons.append("hash_presente_absent_a_l_export")
    elif presented_sha256 is not None:
        if not _valid_hash(presented_sha256):
            reasons.append("hash_presente_mal_forme")
        elif _valid_hash(entry.sha256) and not hmac.compare_digest(
            presented_sha256, entry.sha256  # type: ignore[arg-type]
        ):
            reasons.append("hash_presente_different_du_hash_epingle")

    allowed = not reasons
    credit_line = None
    if allowed and entry.attribution_required is True:
        credit_line = (
            f"{attribution_text} — {licence_id} — {entry.source_url.strip()}"  # type: ignore[union-attr]
        )
    return Decision(
        asset_id=asset_id,
        allowed=allowed,
        reasons=tuple(dict.fromkeys(reasons)),
        credit_line=credit_line,
    )


def evaluate_export(
    entries: tuple[AssetEntry, ...] | list[AssetEntry],
    presented_hashes: dict[str, str],
    intent: Intent | None = None,
    decisions: dict[str, ExplicitDecision] | None = None,
    *,
    simulation: bool = False,
    today: date | None = None,
) -> ExportDecision:
    """Garde d'export : tout asset refusé refuse l'export entier.

    Les crédits ne contiennent que les assets dont la licence exige
    l'attribution, triés par ``asset_id``, dédupliqués à ligne exacte.
    Un export sans asset est permis avec zéro crédit.
    """
    entries = tuple(entries)
    if not isinstance(presented_hashes, dict) or (
        decisions is not None and not isinstance(decisions, dict)
    ):
        return ExportDecision(
            allowed=False, bundle_reasons=("export_mal_forme",)
        )
    decisions = decisions or {}
    bundle_reasons: list[str] = []
    ids = [e.asset_id for e in entries]
    if len(set(ids)) != len(ids):
        bundle_reasons.append("asset_id_en_double")
    hashes = [e.sha256 for e in entries if _valid_hash(e.sha256)]
    if len(set(hashes)) != len(hashes):
        bundle_reasons.append("hash_en_double_entre_assets")
    unknown_presented = set(presented_hashes) - set(ids)
    if unknown_presented:
        bundle_reasons.append("hash_presente_pour_asset_inconnu")
    unknown_decisions = set(decisions) - set(ids)
    if unknown_decisions:
        bundle_reasons.append("decision_pour_asset_inconnu")

    per_asset = tuple(
        evaluate(
            entry,
            intent,
            decisions.get(entry.asset_id),
            presented_sha256=presented_hashes.get(entry.asset_id),
            require_presented_hash=True,
            simulation=simulation,
            today=today,
        )
        for entry in entries
    )
    allowed = not bundle_reasons and all(d.allowed for d in per_asset)
    credits: tuple[str, ...] = ()
    if allowed:
        lines = [
            d.credit_line
            for d in sorted(per_asset, key=lambda d: d.asset_id)
            if d.credit_line is not None
        ]
        credits = tuple(dict.fromkeys(lines))
    return ExportDecision(
        allowed=allowed,
        per_asset=per_asset,
        bundle_reasons=tuple(bundle_reasons),
        credits=credits,
    )


def entry_fingerprint(entry: AssetEntry) -> str:
    """Empreinte stable de l'entrée registre (preuve, pas une signature)."""
    payload = {
        "schema": SCHEMA,
        "asset_id": entry.asset_id,
        "kind": entry.kind,
        "title": entry.title,
        "creator": entry.creator,
        "licence_id": entry.licence_id,
        "licence_version": entry.licence_version,
        "licence_verified": entry.licence_verified is True,
        "source_url": entry.source_url,
        "verified_on": entry.verified_on.isoformat()
        if isinstance(entry.verified_on, date)
        else None,
        "commercial_use": entry.commercial_use.value
        if isinstance(entry.commercial_use, CommercialUse)
        else None,
        "attribution_required": entry.attribution_required,
        "attribution_text": entry.attribution_text,
        "restrictions": list(entry.restrictions)
        if isinstance(entry.restrictions, tuple)
        else None,
        "sha256": entry.sha256,
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()
