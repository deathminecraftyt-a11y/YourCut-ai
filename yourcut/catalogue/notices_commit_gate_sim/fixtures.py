"""Stagings SIMULÉS pour tests et démo — aucun index git réel.

Chaque fonction fabrique une liste d'entrées (chemin, sha256) telle
qu'un appelant la fournirait à la garde. Rien ici ne lit le disque ni
ne prouve l'état réel du dépôt.
"""
from __future__ import annotations

from typing import List, Tuple

from .gate import DECLARED_LOT

Entry = Tuple[str, str]


def exact_staging() -> List[Entry]:
    """Le lot déclaré, rien de plus, rien de moins."""
    return list(DECLARED_LOT)


def staging_with_extra() -> List[Entry]:
    """Lot complet + un fichier étranger glissé dans le commit."""
    return exact_staging() + [("README.md", "a" * 64)]


def staging_missing_one() -> List[Entry]:
    """Lot auquel il manque le dernier fichier déclaré."""
    return exact_staging()[:-1]


def staging_tampered_hash() -> List[Entry]:
    """Lot complet mais un contenu modifié (hash différent)."""
    entries = exact_staging()
    path, _ = entries[0]
    entries[0] = (path, "0" * 64)
    return entries


def staging_case_variant() -> List[Entry]:
    """Un chemin en casse différente : refusé, pas normalisé."""
    entries = exact_staging()
    path, digest = entries[0]
    entries[0] = (path.lower(), digest)
    return entries


def staging_dot_slash() -> List[Entry]:
    """Un chemin préfixé './' : refusé, pas normalisé."""
    entries = exact_staging()
    path, digest = entries[0]
    entries[0] = ("./" + path, digest)
    return entries


def staging_duplicate() -> List[Entry]:
    """Lot complet + un doublon du premier fichier."""
    entries = exact_staging()
    return entries + [entries[0]]


def staging_empty() -> List[Entry]:
    """Rien de stagé : les 9 fichiers manquent."""
    return []
