"""Garde simulée thème clair / FR / identité — logique pure, fail-closed.

Prototype catalogue (voir ``docs/catalogue/theme-clair-gate-sim.md``) : un
validateur qui juge un *instantané simulé* de l'interface YourCut (tokens
clair/sombre, voile de lisibilité sur fond modifiable, persistance du choix
de thème, catalogue FR, chaînes visibles, moniteur/scopes) sans toucher à
``craft/``, ``web/``, au disque, au réseau ni à une GUI.

Contexte : le thème clair Montage est prouvé cassé/non persisté sur Linux
(synthèse P0/P1, section Interface : ``light`` persisté mais rendu sombre,
deux sources de vérité pref/store), l'UI est 100 % anglaise en pratique et
du branding Craft résiduel reste visible. Cette garde est le contrat que
le correctif réel devra passer ; elle ne prouve aucun rendu.

Règles jugées, chacune en contrôle nommé et indépendant :

1. ``contrastes_aa`` — ratios WCAG calculés exactement sur les tokens des
   deux variantes (clair et sombre), seuil AA 4,5:1 ; la variante claire
   doit être vraiment claire, la sombre vraiment sombre.
2. ``voile_fond`` — fond modifiable translucide (style Quantum bleu royal) :
   opacité du voile de lisibilité >= 0,45 dans chaque variante, et contraste
   AA du texte primaire/secondaire sur la surface verre composée au-dessus
   de fonds pires cas (noir, blanc, bleu royal, rouge, vert, jaune saturés).
3. ``persistance_theme`` — le choix de thème survit à un aller-retour
   sérialisation/relecture (redémarrage simulé), et la valeur appliquée
   égale la valeur persistée : toute divergence pref/store est refusée
   (c'est le bug Montage connu).
4. ``chaines_fr`` — chaque clé requise est présente en FR, non vide,
   placeholders préservés, et différente de la source EN (hors clés
   invariantes déclarées). Clé manquante = refus.
5. ``identite_visible`` — aucun branding Craft/Discord (ni ``storytold``,
   ni extensions projet amont) dans les chaînes visibles simulées. Seul
   le contexte ``attribution`` (licences/À propos) peut citer les noms
   Craft ; Discord n'est jamais exempté. Un flux vide est refusé :
   pas de preuve, pas de passe.
6. ``moniteur_scopes`` — moniteur et scopes opaques (alpha = 1) et neutres
   (pas de teinte bleue verre) dans les deux variantes : l'image jugée
   ne doit pas être teintée par le thème.

Fail-closed : toute entrée malformée (type faux, NaN, hex invalide, clé
absente…) fait échouer le contrôle concerné avec une raison, sans lever
d'exception vers l'appelant.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Mapping

# --- Seuils du contrat -----------------------------------------------------

SEUIL_AA = 4.5                 # WCAG AA, texte normal
VOILE_ALPHA_MIN = 0.45         # opacité minimale du voile de lisibilité
LUMINANCE_FOND_CLAIR_MIN = 0.5
LUMINANCE_FOND_SOMBRE_MAX = 0.05
NEUTRE_ECART_MAX = 8           # écart max entre canaux RVB d'une surface neutre
NEUTRE_CANAL_MAX = 48          # moniteur/scopes : fond neutre sombre
CHOIX_THEME_VALIDES = ("light", "dark", "system")
CLE_MAGASIN_THEME = "yourcut.theme"

# Paires (texte, fond) qui doivent tenir AA dans chaque variante.
PAIRES_AA = (
    ("text.normal", "surface.background"),
    ("text.normal", "surface.panel"),
    ("text.muted", "surface.panel"),
    ("text.faint", "surface.panel"),
    ("accent.text", "surface.panel"),
    ("text.on_accent", "accent.solid"),
)

# Fonds personnalisés pires cas sous le verre translucide.
FONDS_PIRES_CAS = {
    "noir": (0, 0, 0),
    "blanc": (255, 255, 255),
    "bleu_royal": (0x1D, 0x4E, 0xD8),
    "rouge_sature": (255, 0, 0),
    "vert_sature": (0, 255, 0),
    "jaune_sature": (255, 255, 0),
}

# Branding interdit dans le visible. ``craft`` seul est visé aussi : aucun
# mot français/anglais d'interface légitime ne le contient dans YourCut.
MOTIF_BRANDING = re.compile(
    r"filmcraft|effectcraft|soundcraft|discord|storytold|"
    r"\.(?:fcproj|ecproj|scproj)\b|\bcraft\b",
    re.IGNORECASE,
)
# En contexte attribution, seuls les noms Craft sont tolérés (notice de
# licence) ; Discord/storytold/extensions restent interdits partout.
MOTIF_BRANDING_ATTRIBUTION = re.compile(
    r"discord|storytold|\.(?:fcproj|ecproj|scproj)\b", re.IGNORECASE)


# --- Couleur / contraste WCAG exact ----------------------------------------

def analyser_hex(valeur) -> tuple[int, int, int]:
    """``#rrggbb`` -> (r, g, b). Lève ValueError sinon (usage interne)."""
    if not isinstance(valeur, str):
        raise ValueError(f"couleur non textuelle: {valeur!r}")
    s = valeur.strip()
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", s):
        raise ValueError(f"couleur hex invalide: {valeur!r}")
    return int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16)


def luminance_relative(rgb) -> float:
    """Luminance relative WCAG 2.x ; canaux entiers ou flottants 0..255."""
    def canal(c: float) -> float:
        x = c / 255.0
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4
    r, g, b = (canal(float(c)) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio_contraste(rgb_a, rgb_b) -> float:
    """Ratio de contraste WCAG entre deux couleurs RVB (>= 1,0)."""
    la, lb = luminance_relative(rgb_a), luminance_relative(rgb_b)
    haut, bas = max(la, lb), min(la, lb)
    return (haut + 0.05) / (bas + 0.05)


def contraste_hex(a: str, b: str) -> float:
    return ratio_contraste(analyser_hex(a), analyser_hex(b))


def composer(rgba, fond_rgb) -> tuple[float, float, float]:
    """Composition alpha ``rgba`` (r, g, b, a) sur fond opaque, en flottant."""
    r, g, b, a = rgba
    return tuple(a * c + (1.0 - a) * f for c, f in zip((r, g, b), fond_rgb))


def _nombre_fini(valeur) -> bool:
    """Nombre réel fini ; booléens et chaînes refusés (piège ``True == 1``)."""
    return (isinstance(valeur, (int, float)) and not isinstance(valeur, bool)
            and math.isfinite(valeur))


def _analyser_rgba(valeur, nom: str) -> tuple[float, float, float, float]:
    """``[r, g, b, a]`` validé, ou ValueError avec le nom du champ."""
    if not isinstance(valeur, (list, tuple)) or len(valeur) != 4:
        raise ValueError(f"{nom}: rgba [r, g, b, a] attendu, reçu {valeur!r}")
    r, g, b, a = valeur
    for canal in (r, g, b):
        if not _nombre_fini(canal) or not 0 <= canal <= 255:
            raise ValueError(f"{nom}: canal hors 0..255: {canal!r}")
    if not _nombre_fini(a) or not 0.0 <= a <= 1.0:
        raise ValueError(f"{nom}: alpha hors 0..1: {a!r}")
    return float(r), float(g), float(b), float(a)


# --- Résultat --------------------------------------------------------------

@dataclass(frozen=True)
class Controle:
    nom: str
    ok: bool
    raisons: tuple[str, ...] = ()


@dataclass(frozen=True)
class Verdict:
    ok: bool
    controles: tuple[Controle, ...]

    def controle(self, nom: str) -> Controle:
        for c in self.controles:
            if c.nom == nom:
                return c
        raise KeyError(nom)

    @property
    def raisons(self) -> tuple[str, ...]:
        return tuple(f"[{c.nom}] {r}" for c in self.controles for r in c.raisons)


# --- Persistance simulée du choix de thème ---------------------------------

def enregistrer_choix(choix: str, magasin: dict) -> None:
    """Écrit le choix sérialisé dans le magasin simulé (dict en mémoire)."""
    if choix not in CHOIX_THEME_VALIDES:
        raise ValueError(f"choix de thème invalide: {choix!r}")
    magasin[CLE_MAGASIN_THEME] = json.dumps({"theme": choix})


def relire_choix(magasin: Mapping) -> str | None:
    """Relit le choix après redémarrage simulé ; None si absent/corrompu."""
    brut = magasin.get(CLE_MAGASIN_THEME) if isinstance(magasin, Mapping) else None
    if not isinstance(brut, str):
        return None
    try:
        donnees = json.loads(brut)
    except (ValueError, TypeError):
        return None
    choix = donnees.get("theme") if isinstance(donnees, dict) else None
    return choix if choix in CHOIX_THEME_VALIDES else None


# --- Contrôles -------------------------------------------------------------

def _variantes(instantane: Mapping) -> dict:
    variantes = instantane.get("variantes") if isinstance(instantane, Mapping) else None
    return variantes if isinstance(variantes, dict) else {}


def _controle_contrastes(instantane: Mapping) -> Controle:
    raisons: list[str] = []
    variantes = _variantes(instantane)
    for nom in ("light", "dark"):
        variante = variantes.get(nom)
        tokens = variante.get("tokens") if isinstance(variante, dict) else None
        if not isinstance(tokens, dict):
            raisons.append(f"{nom}: tokens absents")
            continue
        for texte, fond in PAIRES_AA:
            if texte not in tokens or fond not in tokens:
                manquant = texte if texte not in tokens else fond
                raisons.append(f"{nom}: token manquant {manquant}")
                continue
            try:
                ratio = contraste_hex(tokens[texte], tokens[fond])
            except ValueError as exc:
                raisons.append(f"{nom}: {exc}")
                continue
            if ratio < SEUIL_AA:
                raisons.append(
                    f"{nom}: {texte} sur {fond} = {ratio:.4f}:1 < AA {SEUIL_AA}")
        try:
            lum_fond = luminance_relative(analyser_hex(tokens["surface.background"]))
        except (KeyError, ValueError):
            continue  # déjà signalé ci-dessus
        if nom == "light" and lum_fond <= LUMINANCE_FOND_CLAIR_MIN:
            raisons.append(
                f"light: fond non clair (luminance {lum_fond:.4f} "
                f"<= {LUMINANCE_FOND_CLAIR_MIN})")
        if nom == "dark" and lum_fond >= LUMINANCE_FOND_SOMBRE_MAX:
            raisons.append(
                f"dark: fond non sombre (luminance {lum_fond:.4f} "
                f">= {LUMINANCE_FOND_SOMBRE_MAX})")
    return Controle("contrastes_aa", not raisons, tuple(raisons))


def _controle_voile(instantane: Mapping) -> Controle:
    raisons: list[str] = []
    variantes = _variantes(instantane)
    for nom in ("light", "dark"):
        variante = variantes.get(nom)
        if not isinstance(variante, dict):
            raisons.append(f"{nom}: variante absente")
            continue
        try:
            voile = _analyser_rgba(variante.get("voile"), f"{nom}.voile")
            surface = _analyser_rgba(variante.get("surface_verre"),
                                     f"{nom}.surface_verre")
            tokens = variante.get("tokens") or {}
            textes = {cle: analyser_hex(tokens[cle])
                      for cle in ("text.normal", "text.muted")}
        except (ValueError, KeyError, TypeError) as exc:
            raisons.append(str(exc))
            continue
        if voile[3] < VOILE_ALPHA_MIN:
            raisons.append(
                f"{nom}: voile alpha {voile[3]:.4f} < {VOILE_ALPHA_MIN} "
                "(lisibilité sur fond modifiable non garantie)")
        for nom_fond, fond in FONDS_PIRES_CAS.items():
            effectif = composer(surface, composer(voile, fond))
            for cle, rgb_texte in textes.items():
                ratio = ratio_contraste(rgb_texte, effectif)
                if ratio < SEUIL_AA:
                    raisons.append(
                        f"{nom}: {cle} sur verre+voile/fond {nom_fond} "
                        f"= {ratio:.4f}:1 < AA {SEUIL_AA}")
    return Controle("voile_fond", not raisons, tuple(raisons))


def _controle_persistance(instantane: Mapping) -> Controle:
    raisons: list[str] = []
    persistance = instantane.get("persistance") if isinstance(instantane, Mapping) else None
    if not isinstance(persistance, dict):
        return Controle("persistance_theme", False, ("persistance absente",))
    choix = persistance.get("choix")
    applique = persistance.get("applique")
    magasin = persistance.get("magasin")
    if choix not in CHOIX_THEME_VALIDES:
        raisons.append(f"choix invalide: {choix!r}")
    relu = relire_choix(magasin) if isinstance(magasin, dict) else None
    if relu is None:
        raisons.append("choix non relu après redémarrage simulé "
                       "(magasin absent, corrompu ou valeur inconnue)")
    elif choix in CHOIX_THEME_VALIDES and relu != choix:
        raisons.append(f"choix persisté {relu!r} != choix demandé {choix!r}")
    # Le bug Montage : pref dit clair, store/rendu dit sombre.
    pref, store = persistance.get("pref"), persistance.get("store")
    if pref is not None or store is not None:
        if pref != store:
            raisons.append(
                f"deux sources de vérité divergentes: pref={pref!r} store={store!r}")
        elif relu is not None and pref != relu:
            raisons.append(f"source unique {pref!r} != choix persisté {relu!r}")
    if choix == "system":
        if applique not in ("light", "dark"):
            raisons.append(f"choix system appliqué en {applique!r}, light/dark attendu")
    elif choix in CHOIX_THEME_VALIDES and applique != choix:
        raisons.append(
            f"thème appliqué {applique!r} != choix persisté {choix!r} "
            "(persisté mais non appliqué)")
    return Controle("persistance_theme", not raisons, tuple(raisons))


def _controle_fr(instantane: Mapping) -> Controle:
    raisons: list[str] = []
    i18n = instantane.get("i18n") if isinstance(instantane, Mapping) else None
    if not isinstance(i18n, dict):
        return Controle("chaines_fr", False, ("catalogue i18n absent",))
    requises = i18n.get("cles_requises")
    fr, en = i18n.get("fr"), i18n.get("en")
    invariantes = set(i18n.get("cles_invariantes") or ())
    if not isinstance(requises, (list, tuple)) or not requises:
        return Controle("chaines_fr", False, ("aucune clé requise déclarée",))
    if not isinstance(fr, dict) or not isinstance(en, dict):
        return Controle("chaines_fr", False, ("catalogues fr/en absents",))
    for cle in requises:
        if cle not in en:
            raisons.append(f"{cle}: source EN absente du catalogue")
            continue
        if cle not in fr:
            raisons.append(f"{cle}: clé FR manquante")
            continue
        valeur_fr, valeur_en = fr[cle], en[cle]
        if not isinstance(valeur_fr, str) or not valeur_fr.strip():
            raisons.append(f"{cle}: chaîne FR vide ou non textuelle")
            continue
        if not isinstance(valeur_en, str):
            raisons.append(f"{cle}: source EN non textuelle")
            continue
        placeholders_en = set(re.findall(r"\{[^}]+\}", valeur_en))
        placeholders_fr = set(re.findall(r"\{[^}]+\}", valeur_fr))
        if placeholders_en != placeholders_fr:
            raisons.append(
                f"{cle}: placeholders FR {sorted(placeholders_fr)} "
                f"!= EN {sorted(placeholders_en)}")
        if (cle not in invariantes
                and valeur_fr.strip().casefold() == valeur_en.strip().casefold()):
            raisons.append(f"{cle}: FR identique à l'EN (non traduit)")
    return Controle("chaines_fr", not raisons, tuple(raisons))


def _controle_identite(instantane: Mapping) -> Controle:
    raisons: list[str] = []
    visibles = instantane.get("chaines_visibles") if isinstance(instantane, Mapping) else None
    if not isinstance(visibles, (list, tuple)) or not visibles:
        return Controle("identite_visible", False,
                        ("aucune chaîne visible fournie : identité non prouvée",))
    for entree in visibles:
        if isinstance(entree, str):
            contexte, texte = "ui", entree
        elif isinstance(entree, dict):
            contexte, texte = entree.get("contexte", "ui"), entree.get("texte")
        else:
            raisons.append(f"entrée visible malformée: {entree!r}")
            continue
        if not isinstance(texte, str):
            raisons.append(f"chaîne visible non textuelle: {texte!r}")
            continue
        motif = (MOTIF_BRANDING_ATTRIBUTION if contexte == "attribution"
                 else MOTIF_BRANDING)
        trouve = motif.search(texte)
        if trouve:
            raisons.append(
                f"branding interdit ({trouve.group(0)!r}) en contexte "
                f"{contexte!r}: {texte!r}")
    return Controle("identite_visible", not raisons, tuple(raisons))


def _controle_moniteur_scopes(instantane: Mapping) -> Controle:
    raisons: list[str] = []
    variantes = _variantes(instantane)
    for nom in ("light", "dark"):
        variante = variantes.get(nom)
        surfaces = variante.get("surfaces_neutres") if isinstance(variante, dict) else None
        if not isinstance(surfaces, dict):
            raisons.append(f"{nom}: surfaces_neutres absentes")
            continue
        for surface_nom in ("moniteur", "scopes"):
            surface = surfaces.get(surface_nom)
            if not isinstance(surface, dict):
                raisons.append(f"{nom}.{surface_nom}: absent")
                continue
            alpha = surface.get("alpha")
            if not _nombre_fini(alpha) or alpha != 1.0:
                raisons.append(
                    f"{nom}.{surface_nom}: alpha {alpha!r} != 1 (doit être opaque)")
            try:
                rgb = analyser_hex(surface.get("couleur"))
            except ValueError as exc:
                raisons.append(f"{nom}.{surface_nom}: {exc}")
                continue
            if max(rgb) - min(rgb) > NEUTRE_ECART_MAX:
                raisons.append(
                    f"{nom}.{surface_nom}: couleur {surface.get('couleur')} teintée "
                    f"(écart canaux {max(rgb) - min(rgb)} > {NEUTRE_ECART_MAX})")
            if max(rgb) > NEUTRE_CANAL_MAX:
                raisons.append(
                    f"{nom}.{surface_nom}: fond trop clair "
                    f"(canal max {max(rgb)} > {NEUTRE_CANAL_MAX})")
    return Controle("moniteur_scopes", not raisons, tuple(raisons))


def valider_instantane(instantane) -> Verdict:
    """Verdict complet ; n'élève jamais sur entrée malformée (fail-closed)."""
    if not isinstance(instantane, Mapping):
        instantane = {}
    controles = (
        _controle_contrastes(instantane),
        _controle_voile(instantane),
        _controle_persistance(instantane),
        _controle_fr(instantane),
        _controle_identite(instantane),
        _controle_moniteur_scopes(instantane),
    )
    return Verdict(ok=all(c.ok for c in controles), controles=controles)
