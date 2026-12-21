"""Agent 045 — logique pure (stdlib) des surimpressions texte YourCut.

Couvre ids 388-396 : génériques, crédits, bandeaux, annotations, bulles de
dialogue, légendes, textes 2D, textes 3D (spec seulement, moteur séparé),
choix de police (liste blanche des polices embarquées vérifiées dans
craft/filmcraft/assets/fonts/). Aucun shell, aucun chemin libre : asset_id
seulement, aucun rendu ici — produit des specs typées validées pour le moteur.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

KINDS = ("generique", "credits", "bandeau", "annotation", "bulle",
         "legende", "texte_2d", "texte_3d")
# Polices réellement présentes (vérifié 2026-12-21) + licences OFL jointes.
FONTS = {
    "inter": "Inter", "inter-bold": "Inter Bold",
    "inter-medium": "Inter Medium", "inter-semibold": "Inter SemiBold",
    "inter-italic": "Inter Italic",
    "jetbrains-mono": "JetBrains Mono", "noto-serif": "Noto Serif",
}
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
MAX_TEXT = 5000  # générique/crédits longs ; rejet explicite au-delà, jamais tronqué


@dataclass(frozen=True)
class OverlaySpec:
    kind: str
    asset_id: str
    text: str
    start_ms: int
    end_ms: int
    font_id: str = "inter"
    x: float = 0.5          # ancre normalisée 0..1
    y: float = 0.85
    size_ratio: float = 0.04  # fraction de la hauteur
    anchor_asset_id: str | None = None  # bulle/annotation : cible pointée
    scroll: bool = False    # générique défilant

    def validate(self) -> "OverlaySpec":
        if self.kind not in KINDS:
            raise ValueError(f"kind inconnu: {self.kind}")
        if not _ID.match(self.asset_id):
            raise ValueError("asset_id invalide")
        if self.anchor_asset_id is not None and not _ID.match(self.anchor_asset_id):
            raise ValueError("anchor_asset_id invalide")
        if not self.text.strip() or len(self.text) > MAX_TEXT or "\x00" in self.text:
            raise ValueError("texte vide/trop long/invalide")
        if self.start_ms < 0 or self.end_ms <= self.start_ms:
            raise ValueError("fenêtre temporelle invalide")
        if self.font_id not in FONTS:
            raise ValueError(f"police hors liste blanche: {self.font_id}")
        if not (0.0 <= self.x <= 1.0 and 0.0 <= self.y <= 1.0):
            raise ValueError("position hors cadre")
        if not (0.01 <= self.size_ratio <= 0.25):
            raise ValueError("size_ratio hors bornes")
        if self.kind in ("bulle", "annotation") and not self.anchor_asset_id:
            raise ValueError(f"{self.kind}: anchor_asset_id requis (cible pointée)")
        if self.scroll and self.kind not in ("generique", "credits"):
            raise ValueError("défilement réservé générique/crédits")
        return self

    def to_dict(self) -> dict:
        d = asdict(self.validate())
        d["engine"] = "separate_3d" if self.kind == "texte_3d" else "filmcraft_text"
        d["font_family"] = FONTS[self.font_id]
        return d


def generique_roll(lines: list[str], start_ms: int, ms_per_line: int = 1200,
                   asset_id: str = "generique-1") -> dict:
    """Générique défilant : durée calculée, lignes bornées."""
    clean = [ln.strip() for ln in lines if ln.strip()]
    if not clean or len(clean) > 200 or ms_per_line < 200:
        raise ValueError("lignes ou rythme invalides")
    return OverlaySpec("generique", asset_id, "\n".join(clean),
                       start_ms, start_ms + ms_per_line * len(clean),
                       y=0.5, scroll=True).to_dict() | {"lines": clean,
                       "ms_per_line": ms_per_line}


def choose_font(font_id: str) -> dict:
    if font_id not in FONTS:
        raise ValueError(f"police hors liste blanche: {font_id}")
    return {"font_id": font_id, "font_family": FONTS[font_id],
            "license": "OFL (voir craft/filmcraft/assets/fonts/OFL-*.txt)"}
