#!/usr/bin/env python3
"""Bibliothèques créatives YourCut (agent 081) — logique pure stdlib.

Registre typé et validé pour : modèles vidéo, compositions, génériques,
logos, formes, icônes, stickers, emojis. Aucun asset tiers embarqué :
formes/icônes sont des tracés SVG originaux générés en code, logos et
stickers référencent uniquement des ``asset_id`` du projet (jamais de
chemin libre, jamais d'URL), emojis = points de code Unicode validés
(rendu couleur = police du moteur, hors de ce module).
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field

CATEGORIES = ("video_template", "composition", "credits", "logo",
              "shape", "icon", "sticker", "emoji")
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")
_ASSET_RE = re.compile(r"^asset_[A-Za-z0-9_-]{4,64}$")
_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class LibraryError(ValueError):
    pass


@dataclass(frozen=True)
class Entry:
    id: str
    category: str
    name_fr: str
    tags: tuple[str, ...] = ()
    asset_id: str | None = None      # logo/sticker/modèle importé
    svg_path: str | None = None      # forme/icône originale
    codepoints: tuple[int, ...] = ()  # emoji
    licence: str = "original-yourcut"
    props: dict = field(default_factory=dict)

    def validate(self) -> None:
        if not _ID_RE.match(self.id):
            raise LibraryError(f"id invalide: {self.id!r}")
        if self.category not in CATEGORIES:
            raise LibraryError(f"catégorie inconnue: {self.category!r}")
        if not self.name_fr.strip():
            raise LibraryError("name_fr vide")
        if self.asset_id is not None and not _ASSET_RE.match(self.asset_id):
            raise LibraryError("asset_id invalide (chemin/URL interdits)")
        if self.category in ("logo", "sticker") and not self.asset_id:
            raise LibraryError(f"{self.category}: asset_id obligatoire")
        if self.category in ("shape", "icon") and not self.svg_path:
            raise LibraryError(f"{self.category}: svg_path obligatoire")
        if self.category == "emoji":
            if not self.codepoints:
                raise LibraryError("emoji: codepoints obligatoires")
            for cp in self.codepoints:
                if not (0x1F000 <= cp <= 0x1FAFF or 0x2600 <= cp <= 0x27BF or 0x2B00 <= cp <= 0x2BFF
                        or cp in (0xFE0F, 0x200D)):
                    raise LibraryError(f"codepoint non-emoji: {cp:#x}")
        if "fill" in self.props and not _HEX_RE.match(str(self.props["fill"])):
            raise LibraryError("props.fill doit être #RRGGBB")


class Library:
    def __init__(self) -> None:
        self._entries: dict[str, Entry] = {}

    def add(self, entry: Entry) -> Entry:
        entry.validate()
        if entry.id in self._entries:
            raise LibraryError(f"doublon: {entry.id}")
        self._entries[entry.id] = entry
        return entry

    def get(self, entry_id: str) -> Entry:
        try:
            return self._entries[entry_id]
        except KeyError:
            raise LibraryError(f"introuvable: {entry_id}") from None

    def list(self, category: str | None = None) -> list[Entry]:
        if category is not None and category not in CATEGORIES:
            raise LibraryError(f"catégorie inconnue: {category!r}")
        return sorted((e for e in self._entries.values()
                       if category is None or e.category == category),
                      key=lambda e: e.id)

    def search(self, query: str, category: str | None = None) -> list[Entry]:
        q = _fold(query)
        if not q:
            return self.list(category)
        return [e for e in self.list(category)
                if q in _fold(e.name_fr) or any(q in _fold(t) for t in e.tags)]


def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower())
                   if not unicodedata.combining(c))


def shape_path(kind: str, size: float = 100.0, points: int = 5) -> str:
    """Tracé SVG original (viewBox 0 0 size size) pour les formes de base."""
    if size <= 0:
        raise LibraryError("size > 0 requis")
    c = r = size / 2
    if kind == "circle":
        return (f"M {c-r:.2f} {c:.2f} a {r:.2f} {r:.2f} 0 1 0 {2*r:.2f} 0 "
                f"a {r:.2f} {r:.2f} 0 1 0 {-2*r:.2f} 0 Z")
    if kind == "rect":
        return f"M 0 0 H {size:.2f} V {size:.2f} H 0 Z"
    if kind == "triangle":
        return f"M {c:.2f} 0 L {size:.2f} {size:.2f} L 0 {size:.2f} Z"
    if kind in ("polygon", "star"):
        if points < 3:
            raise LibraryError("points >= 3 requis")
        n = points * 2 if kind == "star" else points
        pts = []
        for i in range(n):
            rad = r if (kind == "polygon" or i % 2 == 0) else r * 0.45
            a = -math.pi / 2 + i * 2 * math.pi / n
            pts.append(f"{c + rad*math.cos(a):.2f} {c + rad*math.sin(a):.2f}")
        return "M " + " L ".join(pts) + " Z"
    raise LibraryError(f"forme inconnue: {kind!r}")


# Icônes originales minimales (tracés maison, viewBox 0 0 24 24).
ICONS = {
    "play": "M8 5 L19 12 L8 19 Z",
    "pause": "M7 5 H10 V19 H7 Z M14 5 H17 V19 H14 Z",
    "check": "M4 12 L10 18 L20 6",
    "plus": "M12 4 V20 M4 12 H20",
    "arrow-right": "M4 12 H20 M14 6 L20 12 L14 18",
    "star": shape_path("star", 24, 5),
    "heart": "M12 20 C6 15 3 12 3 8.5 C3 5.5 5.5 3.5 8 3.5 "
             "C10 3.5 11.5 4.5 12 6 C12.5 4.5 14 3.5 16 3.5 "
             "C18.5 3.5 21 5.5 21 8.5 C21 12 18 15 12 20 Z",
}

EMOJIS = {  # nom_fr: codepoints (Unicode, rendu par la police du moteur)
    "feu": (0x1F525,), "etoile": (0x2B50,), "coeur": (0x2764, 0xFE0F),
    "pouce-leve": (0x1F44D,), "fete": (0x1F389,), "eclair": (0x26A1,),
    "musique": (0x1F3B5,), "camera": (0x1F3A5,),
}


def default_library() -> Library:
    lib = Library()
    for kind, fr in (("circle", "Cercle"), ("rect", "Rectangle"),
                     ("triangle", "Triangle"), ("polygon", "Polygone"),
                     ("star", "Étoile")):
        lib.add(Entry(f"shape-{kind}", "shape", fr, ("forme",),
                      svg_path=shape_path(kind)))
    for name, path in ICONS.items():
        lib.add(Entry(f"icon-{name}", "icon", name, ("icône",),
                      svg_path=path))
    for name, cps in EMOJIS.items():
        lib.add(Entry(f"emoji-{name}", "emoji", name, ("emoji",),
                      codepoints=cps, licence="unicode"))
    return lib
