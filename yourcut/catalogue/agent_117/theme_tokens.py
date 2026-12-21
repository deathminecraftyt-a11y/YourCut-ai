"""Thèmes clair/sombre et couleurs personnalisées — logique pure.

Valide des tokens couleur hex, fusionne une personnalisation sur une base
(sans muter la base) et vérifie le contraste WCAG texte/fond (>= 4.5).
"""
from __future__ import annotations
import copy, re

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
REQUIRED = ("surface.background", "surface.panel", "text.normal", "text.muted", "accent.solid")
MODES = ("light", "dark")

class ThemeError(ValueError):
    pass

def _rgb(h: str):
    if not isinstance(h, str) or not _HEX.match(h):
        raise ThemeError(f"couleur hex #rrggbb requise: {h!r}")
    return tuple(int(h[i:i+2], 16) / 255 for i in (1, 3, 5))

def _luminance(h: str) -> float:
    def f(c): return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (f(c) for c in _rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b

def contrast_ratio(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)

def validate_theme(theme: dict, *, min_contrast: float = 4.5) -> dict:
    """theme = {'light': {token: hex}, 'dark': {...}} ; retourne les ratios."""
    if not isinstance(theme, dict) or set(theme) != set(MODES):
        raise ThemeError("thème: modes light et dark requis, eux seuls")
    ratios = {}
    for mode in MODES:
        tokens = theme[mode]
        if not isinstance(tokens, dict):
            raise ThemeError(f"{mode}: objet requis")
        missing = [t for t in REQUIRED if t not in tokens]
        if missing:
            raise ThemeError(f"{mode}: tokens manquants {missing}")
        for k, v in tokens.items():
            _rgb(v)  # valide chaque couleur
        r = contrast_ratio(tokens["text.normal"], tokens["surface.background"])
        ratios[mode] = round(r, 2)
        if r < min_contrast:
            raise ThemeError(f"{mode}: contraste texte/fond {r:.2f} < {min_contrast}")
    return ratios

def customize(base: dict, overrides: dict) -> dict:
    """Fusionne overrides {mode:{token:hex}} sur une copie, puis valide."""
    out = copy.deepcopy(base)
    if not isinstance(overrides, dict):
        raise ThemeError("overrides: objet requis")
    for mode, tokens in overrides.items():
        if mode not in MODES or not isinstance(tokens, dict):
            raise ThemeError(f"override invalide: {mode!r}")
        for k, v in tokens.items():
            _rgb(v)
            out[mode][k] = v.lower()
    validate_theme(out)
    return out
