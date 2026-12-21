"""Fixtures déterministes de la garde accessibilité (données figées).

Écran mobile d'éditeur YourCut au style Quantum (bleu royal #1D4ED8,
cibles 48 px, mobile d'abord) censé passer la garde, et écran cassé
portant exactement une violation de chaque famille pour la démonstration
documentaire. Aucune donnée réelle, aucune mesure GUI : ce sont des
déclarations à confronter à la vraie interface.
"""
from __future__ import annotations

from .gate import Animation, Screen, UIElement

ROYAL = "#1D4ED8"      # bleu royal Quantum
WHITE = "#FFFFFF"
INK = "#111827"
SECONDARY = "#374151"


def quantum_editor_screen() -> Screen:
    """Écran éditeur mobile conforme (doit passer sans violation)."""
    return Screen("editeur-mobile-quantum", (
        UIElement("titre-projet", "heading", label="Projet : Démo",
                  foreground=INK, background=WHITE, font_size_pt=18, bold=True),
        UIElement("btn-lecture", "button", label="Lecture", icon_only=True,
                  focusable=True, width_px=48, height_px=48,
                  foreground=WHITE, background=ROYAL),
        UIElement("btn-couper", "button", label="Couper au curseur",
                  focusable=True, width_px=120, height_px=48,
                  foreground=WHITE, background=ROYAL,
                  animations=(Animation("fondu-panneau", 180,
                                        respects_reduced_motion=True),)),
        UIElement("btn-annuler", "button", label="Annuler", icon_only=True,
                  focusable=True, width_px=48, height_px=48,
                  foreground=ROYAL, background=WHITE),
        UIElement("curseur-volume", "slider", label="Volume de la piste 1",
                  focusable=True, width_px=160, height_px=44,
                  foreground=SECONDARY, background=WHITE),
        UIElement("onglet-video", "tab", label="Vidéo", focusable=True,
                  tab_index=0, roving_group="onglets",
                  width_px=88, height_px=48,
                  foreground=WHITE, background=ROYAL),
        UIElement("onglet-audio", "tab", label="Audio", focusable=True,
                  tab_index=-1, roving_group="onglets",
                  width_px=88, height_px=48,
                  foreground=ROYAL, background=WHITE),
        UIElement("onglet-texte", "tab", label="Texte", focusable=True,
                  tab_index=-1, roving_group="onglets",
                  width_px=88, height_px=48,
                  foreground=ROYAL, background=WHITE),
    ))


def broken_screen() -> Screen:
    """Écran cassé : une violation par famille (démonstration/doc)."""
    return Screen("ecran-casse-demo", (
        # Icône sans nom + cible trop petite.
        UIElement("btn-mystere", "button", label=None, icon_only=True,
                  focusable=True, width_px=32, height_px=32,
                  foreground=WHITE, background=ROYAL),
        # Label dupliqué (casse/espaces) + contraste insuffisant.
        UIElement("btn-export-a", "button", label="Exporter",
                  focusable=True, width_px=120, height_px=48,
                  foreground="#9CA3AF", background=WHITE),
        UIElement("btn-export-b", "button", label="  exporter ",
                  focusable=True, width_px=120, height_px=48,
                  foreground=WHITE, background=ROYAL),
        # Animation sans variante reduced-motion + piège de focus.
        UIElement("btn-boucle", "button", label="Relancer l'aperçu",
                  focusable=True, width_px=140, height_px=48,
                  foreground=WHITE, background=ROYAL,
                  focus_next="btn-mystere",
                  animations=(Animation("pulsation", 900, iterations=None),)),
        # Jamais atteint : le saut explicite ci-dessus boucle avant lui.
        UIElement("btn-fin", "button", label="Terminer",
                  focusable=True, width_px=120, height_px=48,
                  foreground=WHITE, background=ROYAL),
    ))
