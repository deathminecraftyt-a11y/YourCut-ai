"""Classification et filtrage de licences d'assets stock (ressources §4).

Règles non négociables (skill ``stock-assets`` + liste corrigée
2026-12-22) :

- **CC0 / domaine public** : libre, commercial inclus, aucun crédit.
- **CC BY** : libre + commercial, crédit obligatoire — accepté
  seulement si l'appelant l'autorise explicitement (``allow_ccby``).
- **CC BY-SA** : partage à l'identique — refusé par défaut, accepté
  seulement sur accord explicite (``allow_sa``).
- **NC / ND** (toute combinaison) : **toujours refusés** (vidéos
  monétisées et modifiées).
- Licence inconnue, propriétaire non reconnue, GFDL, « Restricted » :
  refusée. Aucun asset sans licence claire ne passe.

La classification est volontairement stricte : on normalise le nom
court renvoyé par la source (Openverse : ``cc0``/``by``/``by-nc-sa``… ;
Wikimedia ``LicenseShortName`` : ``CC BY-SA 4.0``, ``Public domain``…)
et tout ce qui n'est pas reconnu exactement est refusé.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

__all__ = ["LicenceVerdict", "classify_licence", "credit_line"]

# Codes canoniques internes.
CC0 = "cc0"
PUBLIC_DOMAIN = "public-domain"
BY = "cc-by"
BY_SA = "cc-by-sa"

_FREE_NO_CREDIT = {CC0, PUBLIC_DOMAIN}

# Noms courts Wikimedia / formes longues -> code canonique.
_ALIASES = {
    "cc0": CC0,
    "cc0 1.0": CC0,
    "cc-zero": CC0,
    "public domain": PUBLIC_DOMAIN,
    "pdm": PUBLIC_DOMAIN,
    "pd": PUBLIC_DOMAIN,
    "pd-us": PUBLIC_DOMAIN,
    "pd-old": PUBLIC_DOMAIN,
    "pd-self": PUBLIC_DOMAIN,
    "pd-art": PUBLIC_DOMAIN,
    "pd-ineligible": PUBLIC_DOMAIN,
    "by": BY,
    "cc by": BY,
    "by-sa": BY_SA,
    "cc by-sa": BY_SA,
}
_VERSION_RE = re.compile(r"\s+\d+(\.\d+)?\s*$")
_CC_RE = re.compile(r"^cc[ -](by(?:-(?:nc|nd|sa))*)$")


@dataclass(frozen=True)
class LicenceVerdict:
    """Résultat de classification d'une licence d'asset."""

    raw: Optional[str]          # nom court tel que renvoyé par la source
    code: Optional[str]         # code canonique, None si refusée/inconnue
    allowed: bool
    credit_required: bool
    reason_fr: str

    def to_dict(self) -> dict:
        return {
            "raw": self.raw,
            "code": self.code,
            "allowed": self.allowed,
            "credit_required": self.credit_required,
            "reason_fr": self.reason_fr,
        }


def _normalize(raw: str) -> str:
    text = " ".join(raw.strip().lower().replace("_", "-").split())
    text = _VERSION_RE.sub("", text).strip()
    return text


def classify_licence(raw: Optional[str], *, allow_ccby: bool = False,
                     allow_sa: bool = False) -> LicenceVerdict:
    """Classe une licence ; refus explicite et motivé si non conforme."""
    if not raw or not isinstance(raw, str) or not raw.strip():
        return LicenceVerdict(raw, None, False, False,
                              "Licence absente : refusé (aucun asset "
                              "sans licence claire).")
    norm = _normalize(raw)
    # NC / ND : refus absolu, quelle que soit la combinaison.
    parts = set(re.split(r"[ -]", norm))
    if "nc" in parts:
        return LicenceVerdict(raw, None, False, False,
                              "Licence NC (non commerciale) : refusée "
                              "pour des vidéos monétisées.")
    if "nd" in parts:
        return LicenceVerdict(raw, None, False, False,
                              "Licence ND (pas de modification) : "
                              "refusée pour du montage.")
    code = _ALIASES.get(norm)
    if code is None:
        match = _CC_RE.match(norm)
        if match:  # ex. « cc-by-sa » déjà couvert, formes résiduelles
            code = _ALIASES.get(match.group(1))
    if code is None:
        return LicenceVerdict(raw, None, False, False,
                              f"Licence non reconnue ({raw!r}) : "
                              "refusée par prudence.")
    if code in _FREE_NO_CREDIT:
        return LicenceVerdict(raw, code, True, False,
                              "CC0/domaine public : libre, commercial "
                              "inclus, aucun crédit requis.")
    if code == BY:
        if allow_ccby:
            return LicenceVerdict(raw, code, True, True,
                                  "CC BY : libre et commercial, crédit "
                                  "obligatoire (généré dans la preuve).")
        return LicenceVerdict(raw, code, False, True,
                              "CC BY : crédit obligatoire, non autorisé "
                              "sans allow_ccby explicite.")
    if code == BY_SA:
        if allow_sa:
            return LicenceVerdict(raw, code, True, True,
                                  "CC BY-SA acceptée sur accord "
                                  "explicite : partage à l'identique "
                                  "et crédit obligatoires.")
        return LicenceVerdict(raw, code, False, True,
                              "CC BY-SA (partage à l'identique) : "
                              "refusée sans accord explicite.")
    return LicenceVerdict(raw, None, False, False,
                          f"Licence non gérée ({raw!r}) : refusée.")


def credit_line(*, title: Optional[str], creator: Optional[str],
                licence_raw: Optional[str],
                licence_url: Optional[str],
                landing_url: Optional[str]) -> str:
    """Ligne de crédit à publier (titre, créateur, licence, source)."""
    bits = []
    if title:
        bits.append(f"« {title.strip()} »")
    if creator:
        bits.append(f"par {creator.strip()}")
    if licence_raw:
        bits.append(f"licence {licence_raw.strip()}")
    line = " ".join(bits) if bits else "Asset libre de droits"
    links = [u for u in (landing_url, licence_url) if u]
    if links:
        line += " — " + " · ".join(links)
    return line
