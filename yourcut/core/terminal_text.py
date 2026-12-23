"""Texte sûr pour un terminal humain (anti-injection ANSI/bidi).

Toute chaîne non fiable imprimée sur stdout/stderr (approbation
locale, CLI, logs relais) passe ici : un ESC/CR/OSC, un C1
(U+009B), un override bidi ou un saut de ligne forgé ne doit
jamais recomposer l'écran de l'humain qui approuve ou lit un log.
Remplacement VISIBLE (<U+001B>), jamais suppression silencieuse :
la tentative reste lisible comme preuve. Même jeu de catégories
que catalogue/p1_connexion check_label.
"""
from __future__ import annotations

import unicodedata
from typing import Any

_FORBIDDEN = frozenset({"Cc", "Cf", "Cs", "Co", "Zl", "Zp"})

__all__ = ["has_terminal_controls", "sanitize_terminal_text"]


def has_terminal_controls(value: Any) -> bool:
    """True si la chaîne contient un contrôle/bidi interdit."""
    return isinstance(value, str) and any(
        unicodedata.category(ch) in _FORBIDDEN for ch in value)


def sanitize_terminal_text(value: Any, *,
                           allow_newlines: bool = False) -> str:
    """Chaîne imprimable : contrôles remplacés par <U+XXXX>.

    allow_newlines=True uniquement pour un texte multi-lignes déjà
    structuré (markdown, bloc JSON) ; jamais pour un champ
    mono-ligne (résumé, id, hash) où \n forgerait une fausse ligne.
    """
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    out = []
    for ch in value:
        if allow_newlines and ch in "\n\t":
            out.append(ch)
        elif unicodedata.category(ch) in _FORBIDDEN:
            out.append(f"<U+{ord(ch):04X}>")
        else:
            out.append(ch)
    return "".join(out)
