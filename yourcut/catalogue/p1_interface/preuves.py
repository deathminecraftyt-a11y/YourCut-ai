"""Preuves pures P1 interface — aucun accès disque, réseau ni GUI.

Ces fonctions sont le *gate* du plan ``docs/catalogue/p1-interface.md`` :
elles jugent des mesures (pixels, tokens, catalogue FR, chaînes visibles)
sans dépendre de ``craft/`` ni de ``web/``. L'équipe qui corrige les apps
branche ses captures/sorties réelles dessus ; ici, seuls des tests purs
prouvent que le gate attrape le bug connu et laisse passer un vrai clair.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# --- Couleurs / contraste WCAG -------------------------------------------

def hex_rgb(valeur: str) -> tuple[int, int, int]:
    """``#rrggbb`` (ou ``rrggbb``) -> (r, g, b). Lève ValueError sinon."""
    s = valeur.strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", s):
        raise ValueError(f"couleur hex invalide: {valeur!r}")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def luminance_relative(rgb: tuple[int, int, int]) -> float:
    """Luminance relative WCAG 2.x, 0.0 (noir) .. 1.0 (blanc)."""
    def canal(c: int) -> float:
        x = c / 255.0
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4
    r, g, b = (canal(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste(a: str, b: str) -> float:
    """Ratio de contraste WCAG entre deux couleurs hex (>= 1.0)."""
    la, lb = luminance_relative(hex_rgb(a)), luminance_relative(hex_rgb(b))
    haut, bas = max(la, lb), min(la, lb)
    return (haut + 0.05) / (bas + 0.05)


def luminance_pixel(rgb: tuple[int, int, int]) -> float:
    """Luminance d'écran 0..255 (Rec. 601) — l'échelle du rapport QA captures."""
    r, g, b = rgb
    return 0.299 * r + 0.587 * g + 0.114 * b


# --- Gate pixel clair/sombre ----------------------------------------------

# Seuils du plan §4 : Δ luminance >= 30 (rapport QA 2026-12-21) et part de
# pixels clairs substantielle en mode clair (Effets 79,9 %, Audio 86,4 % ;
# Montage cassé : 2,2 %). 40 % laisse la place aux moniteurs/timeline sombres
# légitimes sans laisser passer un thème sombre déguisé.
DELTA_LUMINANCE_MIN = 30.0
PART_PIXELS_CLAIRS_MIN = 40.0  # % de pixels de luminance > 180, capture claire
SEUIL_PIXEL_CLAIR = 180.0


@dataclass(frozen=True)
class MesureCapture:
    """Mesures d'une capture plein écran (produites par l'outil de capture)."""
    luminance_moyenne: float          # 0..255
    part_pixels_clairs: float         # % de pixels > SEUIL_PIXEL_CLAIR
    sha256: str                       # empreinte du fichier PNG


@dataclass(frozen=True)
class VerdictTheme:
    ok: bool
    raisons: tuple[str, ...]


def mesurer_pixels(pixels) -> tuple[float, float]:
    """(luminance moyenne, % pixels clairs) d'un itérable de (r, g, b). Pur."""
    total, somme, clairs = 0, 0.0, 0
    for rgb in pixels:
        lum = luminance_pixel(rgb)
        somme += lum
        clairs += lum > SEUIL_PIXEL_CLAIR
        total += 1
    if total == 0:
        raise ValueError("aucun pixel")
    return somme / total, 100.0 * clairs / total


def verdict_clair_sombre(sombre: MesureCapture, clair: MesureCapture) -> VerdictTheme:
    """Le mode clair est-il *visiblement* clair, pas juste persisté ?

    Échoue si : captures identiques (hash), Δ luminance < 30, ou capture
    claire sans vraie surface claire (< 40 % de pixels > 180).
    """
    raisons = []
    if sombre.sha256 == clair.sha256:
        raisons.append("captures clair et sombre identiques (même SHA256)")
    delta = clair.luminance_moyenne - sombre.luminance_moyenne
    if delta < DELTA_LUMINANCE_MIN:
        raisons.append(f"Δ luminance {delta:+.1f} < {DELTA_LUMINANCE_MIN:.0f} : clair non appliqué")
    if clair.part_pixels_clairs < PART_PIXELS_CLAIRS_MIN:
        raisons.append(
            f"pixels clairs {clair.part_pixels_clairs:.1f} % < {PART_PIXELS_CLAIRS_MIN:.0f} % : surface restée sombre")
    return VerdictTheme(ok=not raisons, raisons=tuple(raisons))


def verdict_retour_sombre(clair: MesureCapture, sombre_apres: MesureCapture) -> VerdictTheme:
    """Après retour au sombre, la capture doit redevenir sombre (aller-retour)."""
    raisons = []
    if clair.sha256 == sombre_apres.sha256:
        raisons.append("retour sombre identique au clair (même SHA256)")
    delta = clair.luminance_moyenne - sombre_apres.luminance_moyenne
    if delta < DELTA_LUMINANCE_MIN:
        raisons.append(f"Δ luminance clair→sombre {delta:+.1f} < {DELTA_LUMINANCE_MIN:.0f} : retour non appliqué")
    return VerdictTheme(ok=not raisons, raisons=tuple(raisons))


def pixel_proche(rgb: tuple[int, int, int], cible_hex: str, tolerance: int = 24) -> bool:
    """Échantillon pixel proche d'un token attendu (fond/panneau), par canal."""
    cible = hex_rgb(cible_hex)
    return all(abs(a - b) <= tolerance for a, b in zip(rgb, cible))


# --- Tokens de thème -------------------------------------------------------

# Paires texte/fond qui doivent tenir AA (4,5:1) dans chaque variante.
PAIRES_AA = (
    ("text.normal", "surface.background"),
    ("text.normal", "surface.panel"),
    ("text.muted", "surface.panel"),
    ("text.faint", "surface.panel"),
)


def problemes_tokens(variante: dict, nom: str) -> list[str]:
    """Contrôles purs d'une variante (light/dark) du thème quantum.royal."""
    problemes = []
    for texte, fond in PAIRES_AA:
        if texte not in variante or fond not in variante:
            problemes.append(f"{nom}: token manquant {texte if texte not in variante else fond}")
            continue
        ratio = contraste(variante[texte], variante[fond])
        if ratio < 4.5:
            problemes.append(f"{nom}: {texte} sur {fond} = {ratio:.2f}:1 < AA 4.5")
    return problemes


def variante_vraiment_claire(light: dict, dark: dict) -> bool:
    """Le fond clair est clair et le fond sombre est sombre (pas d'inversion)."""
    fond_clair = luminance_relative(hex_rgb(light["surface.background"]))
    fond_sombre = luminance_relative(hex_rgb(dark["surface.background"]))
    return fond_clair > 0.5 and fond_sombre < 0.05


# --- Catalogue FR ----------------------------------------------------------

@dataclass(frozen=True)
class BilanCatalogue:
    entrees: int
    vides: int                 # traduction vide
    identiques_source: int     # traduction == source EN (suspect, pas toujours faux)
    doublons: int              # même (contexte, source) répété


def bilan_tsv(texte: str) -> BilanCatalogue:
    """Bilan d'un catalogue ``contexte<TAB>source<TAB>traduction`` (format fr.tsv).

    Ignore commentaires ``#`` et lignes ``@id``. Une ligne mal formée compte
    comme vide : un catalogue cassé ne doit pas passer en silence.
    """
    entrees = vides = identiques = doublons = 0
    vus: set[tuple[str, str]] = set()
    for ligne in texte.splitlines():
        if not ligne.strip() or ligne.startswith("#") or ligne.startswith("@"):
            continue
        champs = ligne.split("\t")
        entrees += 1
        if len(champs) < 3 or not champs[2].strip():
            vides += 1
            continue
        contexte, source, traduction = champs[0], champs[1], champs[2]
        if (contexte, source) in vus:
            doublons += 1
        vus.add((contexte, source))
        if traduction.strip() == source.strip():
            identiques += 1
    return BilanCatalogue(entrees, vides, identiques, doublons)


def langue_effective(pref: str, locale_systeme: str | None) -> str:
    """Langue d'interface résultante : pref explicite, sinon locale, sinon EN.

    Modèle pur du comportement attendu (plan §5) : ``system`` + locale
    ``fr_BE.UTF-8`` -> ``fr`` ; ``system`` sans locale -> ``en`` (le cas QA
    du rapport, attendu et non un bug) ; pref ``fr`` -> ``fr`` toujours.
    """
    if pref and pref != "system":
        return pref.lower().split("_")[0].split("-")[0]
    if locale_systeme:
        code = re.split(r"[._@-]", locale_systeme.strip().lower())[0]
        if code and code not in ("c", "posix"):
            return code
    return "en"


# --- Identité visible ------------------------------------------------------

# Chaînes amont interdites dans le visible (plan §6). La liste blanche couvre
# l'attribution licence/À propos et les dépendances, jamais l'usage courant.
INTERDITS_IDENTITE = (
    "storytold/", "FilmCraft", "EffectCraft", "SoundCraft",
    ".fcproj", "FILMCRAFT_", "EFFECTCRAFT_", "SOUNDCRAFT_",
)
LISTE_BLANCHE_IDENTITE = ("basé sur", "based on", "licence", "license", "attribution", "copyright")


def fuites_identite(lignes) -> list[str]:
    """Lignes visibles portant une marque amont hors liste blanche."""
    fuites = []
    for ligne in lignes:
        bas = ligne.lower()
        if any(marqueur in bas for marqueur in LISTE_BLANCHE_IDENTITE):
            continue
        if any(interdit in ligne for interdit in INTERDITS_IDENTITE):
            fuites.append(ligne)
    return fuites


def version_coherente(sorties_version, version_release: str) -> bool:
    """Toutes les sorties ``--version`` citent la version YourCut de la release."""
    return bool(sorties_version) and all(version_release in s for s in sorties_version)
