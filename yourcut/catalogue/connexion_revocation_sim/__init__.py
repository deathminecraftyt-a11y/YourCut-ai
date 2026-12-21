"""Prototype pur révocation + appairage QR (voir simulateur.py)."""

from .simulateur import (
    ALPHABET_CODE,
    ROLE_ADMIN,
    ROLE_MEMBRE,
    SCOPE_ECRITURE,
    SCOPE_LECTURE,
    AppairageReussi,
    Autorisation,
    OffreAppairage,
    RefusConnexion,
    ResultatRevocation,
    SimulateurConnexion,
    extraire_code_qr,
    normaliser_code,
)

__all__ = [
    "ALPHABET_CODE",
    "ROLE_ADMIN",
    "ROLE_MEMBRE",
    "SCOPE_ECRITURE",
    "SCOPE_LECTURE",
    "AppairageReussi",
    "Autorisation",
    "OffreAppairage",
    "RefusConnexion",
    "ResultatRevocation",
    "SimulateurConnexion",
    "extraire_code_qr",
    "normaliser_code",
]
