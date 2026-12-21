"""Contrat QC déclaratif d'une miniature déjà décrite — logique pure.

YourCut AI by Quantum, prototype catalogue. Contrôle qualité (QC) d'une
miniature **déjà décrite par l'hôte** : dimensions exactes, éléments bornés
(texte, sujet, décor) avec boîtes normalisées rationnelles et couleurs
déclarées composante par composante, taille d'affichage cible.

Aucun pixel n'est lu, aucun fichier n'est ouvert, aucune image n'est
générée ni modifiée, aucune correction n'est appliquée. La sortie est une
**proposition de revue seulement**, jamais appliquée. Aucune prédiction de
clics, de vues ou de performance n'est produite, et aucune ne peut être
demandée : les champs de génération/modification automatique, de chemin et
de prédiction garantie sont refusés par nom.

Confiance : « déclaré non vérifié ». Le contraste est **recalculé** ici
depuis les couleurs déclarées (formule WCAG sRGB) ; un contraste déclaré
par l'hôte, s'il est fourni, est seulement comparé au recalcul. Le verdict
ne dit jamais « conforme » ni « prêt à publier » : il signale des écarts
sur les valeurs déclarées, ou l'absence d'écart détecté sur ces valeurs.

Le texte déclaré n'est **jamais échoé**, ni dans la sortie ni dans les
messages d'erreur : seuls des comptages (mots, caractères) en sortent.

Contrat fail-closed : champs fermés à tous les niveaux, entiers stricts
(booléens déguisés et flottants refusés), rationnels exacts bornés,
rôles fermés, boîtes dans le cadre et non dupliquées. Tout écart lève
:class:`ThumbnailQcContractError` avec un code nommé ; aucun résultat
partiel n'est produit et l'entrée n'est jamais mutée.
"""

from __future__ import annotations

import re
import unicodedata
from fractions import Fraction

SCHEMA_VERSION = "thumbnail-qc-sim/1"
CONFIANCE = "declare_non_verifie"
MODE = "proposition_revue_seulement"
ESPACE_COULEUR = "srgb_8bit"  # seul espace fermé accepté (formule WCAG sRGB)

# --- Bornes anti-abus (refus nommé au-delà, jamais de troncature d'entrée) --
MAX_ELEMENTS = 24
MAX_ID_LEN = 64
MAX_TEXTE_LEN = 80
MAX_DIMENSION_PX = 7_680
MIN_DIMENSION_PX = 16
MAX_NUMERATEUR = 10_000
MAX_DENOMINATEUR = 10_000
MAX_DENOMINATEUR_CONTRASTE = 1_000
MAX_AVERTISSEMENTS_AFFICHES = 50
MAX_CHEVAUCHEMENTS_AFFICHES = 50
MAX_RECOMMANDATIONS = 10
MAX_PROFONDEUR_SCAN = 10
MAX_NOEUDS_SCAN = 5_000
MAX_CLE_LEN = 128

ROLES = ("texte", "sujet", "decor")
PROFILS = ("standard", "strict")

# Seuils documentés par profil fermé. Ce sont des seuils de revue
# déclarative, pas une certification d'accessibilité ni de performance.
SEUILS = {
    "standard": {
        "contraste_texte_min": Fraction(9, 2),        # 4.5 (WCAG AA texte)
        "mots_max_par_texte": 5,
        "caracteres_max_total": 60,
        "aire_texte_max": Fraction(2, 5),             # 40 % du cadre
        "chevauchement_texte_sujet_max": Fraction(1, 4),
        "hauteur_texte_affichage_min_px": 12,
        "marge_bord_min": Fraction(1, 50),            # 2 % du cadre
    },
    "strict": {
        "contraste_texte_min": Fraction(7, 1),        # 7 (WCAG AAA texte)
        "mots_max_par_texte": 3,
        "caracteres_max_total": 40,
        "aire_texte_max": Fraction(3, 10),            # 30 % du cadre
        "chevauchement_texte_sujet_max": Fraction(1, 10),
        "hauteur_texte_affichage_min_px": 16,
        "marge_bord_min": Fraction(1, 25),            # 4 % du cadre
    },
}

# Seuils fixes, indépendants du profil.
SEUIL_CONTRASTE_SUJET_FOND = Fraction(3, 2)
SEUIL_AIRE_SUJET_MIN = Fraction(1, 20)
SEUIL_MOT_LONG = 16
SEUIL_ECART_CONTRASTE_DECLARE = Fraction(1, 20)       # 0.05
SEUIL_ECART_CONTRASTE_DECLARE_MAJEUR = Fraction(1, 2)  # 0.5
SEUIL_DEFORMATION_MINEURE = Fraction(1, 100)          # 1 % d'écart de ratio
SEUIL_DEFORMATION_MAJEURE = Fraction(1, 10)           # 10 %
HAUTEUR_TEXTE_AFFICHAGE_CRITIQUE_PX = 8

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

# Fragments de clés interdites où qu'elles apparaissent (comparaison sur la
# clé en minuscules) : chemins/fichiers, génération ou modification
# automatique, prédiction de performance, identité, secrets. Refus nommé
# distinct du champ inconnu. Aucune clé légitime du contrat ne contient
# ces fragments.
FRAGMENTS_CLES_INTERDITES = (
    "path", "chemin", "file", "fichier", "filename", "url", "uri",
    "image", "pixel", "media", "generate", "generer", "generation",
    "modify", "modifier", "modification", "auto", "apply", "appliquer",
    "correction", "corriger", "fix", "ctr", "click", "clic", "vues",
    "views", "prediction", "predire", "garanti", "garantie", "secret",
    "token", "password", "mot_de_passe", "email", "identite", "identity",
    "visage", "face", "nom_complet", "adresse", "prenom", "personne",
    "performance", "score", "engagement", "audience", "upload",
    "download", "publish", "publier", "export", "creer", "render",
    "delete", "supprimer", "write", "ecrire",
)

# Motifs refusés dans la valeur texte (chemin, URL, secret) : le texte de
# miniature n'a pas à porter un chemin libre. Jamais échoé en erreur.
_MOTIFS_TEXTE_INTERDITS = (
    "://", "www.", "file:", "\\", "~/", "token=", "api_key", "apikey",
    "password", "secret=", "bearer ",
)

# Signal heuristique non exhaustif : promesse dans le texte déclaré.
# Ce n'est ni une modération ni une prédiction ; juste un point de revue.
_MOTS_PROMESSE = ("garanti", "garantie", "100%", "100 %", "assuré",
                  "assure", "certain", "miracle")


class ThumbnailQcContractError(ValueError):
    """Refus nommé du contrat. Aucun résultat partiel n'accompagne l'erreur."""

    def __init__(self, code: str, chemin: str, message: str) -> None:
        super().__init__(f"{code} [{chemin}] {message}")
        self.code = code
        self.chemin = chemin
        self.message = message


def _refus(code: str, chemin: str, message: str) -> None:
    raise ThumbnailQcContractError(code, chemin, message)


# --------------------------------------------------------------------------
# Validation primitive fail-closed
# --------------------------------------------------------------------------

def _scan_interdits(entree: object) -> None:
    """Balayage itératif borné : clés interdites et profondeur excessive.

    Itératif (pas de récursion) pour qu'une entrée profondément imbriquée
    soit refusée proprement au lieu de faire déborder la pile. La clé
    fautive n'est jamais échoée : elle pourrait elle-même porter un secret.
    """
    pile: list[tuple[object, int]] = [(entree, 0)]
    noeuds = 0
    while pile:
        noeud, profondeur = pile.pop()
        noeuds += 1
        if noeuds > MAX_NOEUDS_SCAN:
            _refus("LIMIT_EXCEEDED", "$", "trop de noeuds dans l'entrée")
        if profondeur > MAX_PROFONDEUR_SCAN:
            _refus("LIMIT_EXCEEDED", "$", "entrée trop profondément imbriquée")
        if type(noeud) is dict:
            if len(noeud) > MAX_NOEUDS_SCAN:
                _refus("LIMIT_EXCEEDED", "$", "objet trop grand")
            for cle, valeur in noeud.items():
                if type(cle) is not str:
                    _refus("TYPE_INVALID", "$", "clé non textuelle")
                if len(cle) > MAX_CLE_LEN:
                    _refus("UNKNOWN_FIELD", "$", "clé démesurée refusée")
                cle_min = cle.lower()
                if any(fragment in cle_min
                       for fragment in FRAGMENTS_CLES_INTERDITES):
                    _refus("FORBIDDEN_FIELD", "$",
                           "champ interdit (chemin, génération/modification "
                           "automatique, prédiction, identité ou secret)")
                pile.append((valeur, profondeur + 1))
        elif type(noeud) is list:
            if len(noeud) > MAX_NOEUDS_SCAN:
                _refus("LIMIT_EXCEEDED", "$", "liste trop grande")
            for valeur in noeud:
                pile.append((valeur, profondeur + 1))


def _dict_ferme(valeur: object, chemin: str, cles: frozenset[str],
                optionnelles: frozenset[str] = frozenset()) -> dict:
    if type(valeur) is not dict:
        _refus("TYPE_INVALID", chemin, "objet attendu")
    inconnues = set(valeur) - cles - optionnelles
    if inconnues:
        # La clé inconnue n'est pas échoée (elle peut porter un secret).
        _refus("UNKNOWN_FIELD", chemin, "champ inconnu refusé")
    manquantes = sorted(cles - set(valeur))
    if manquantes:
        _refus("MISSING_FIELD", f"{chemin}.{manquantes[0]}",
               f"champ manquant : {manquantes[0]}")
    return valeur


def _entier_strict(valeur: object, chemin: str, mini: int, maxi: int,
                   code_borne: str) -> int:
    # bool est un sous-type d'int en Python : refus explicite des booléens
    # déguisés, des flottants (même entiers) et des chaînes numériques.
    if type(valeur) is bool:
        _refus("BOOLEAN_NOT_ALLOWED", chemin, "booléen déguisé refusé")
    if type(valeur) is float:
        _refus("FLOAT_NOT_ALLOWED", chemin,
               "flottant ambigu refusé pour une décision")
    if type(valeur) is not int:
        _refus("TYPE_INVALID", chemin, "entier strict attendu")
    if not mini <= valeur <= maxi:
        _refus(code_borne, chemin, f"valeur hors bornes [{mini}, {maxi}]")
    return valeur


def _rationnel(valeur: object, chemin: str, *, mini: Fraction,
               maxi: Fraction,
               denominateur_max: int = MAX_DENOMINATEUR) -> Fraction:
    """Rationnel exact {numerator, denominator}, borné avant construction."""
    d = _dict_ferme(valeur, chemin, frozenset({"numerator", "denominator"}))
    num = _entier_strict(d["numerator"], f"{chemin}.numerator",
                         0, MAX_NUMERATEUR, "RATIONAL_OUT_OF_RANGE")
    den = _entier_strict(d["denominator"], f"{chemin}.denominator",
                         1, denominateur_max, "RATIONAL_OUT_OF_RANGE")
    fraction = Fraction(num, den)
    if not mini <= fraction <= maxi:
        _refus("RATIONAL_OUT_OF_RANGE", chemin,
               "rationnel hors des bornes documentées")
    return fraction


def _chaine_fermee(valeur: object, chemin: str, valeurs: tuple[str, ...],
                   code: str) -> str:
    if type(valeur) is not str:
        _refus("TYPE_INVALID", chemin, "chaîne attendue")
    if valeur not in valeurs:
        _refus(code, chemin, "valeur hors de l'ensemble fermé documenté")
    return valeur


def _id_opaque(valeur: object, chemin: str) -> str:
    if type(valeur) is not str:
        _refus("TYPE_INVALID", chemin, "identifiant textuel attendu")
    if len(valeur) > MAX_ID_LEN:
        _refus("ID_INVALID", chemin, "identifiant trop long")
    if "/" in valeur or "\\" in valeur or valeur in (".", "..") \
            or ".." in valeur:
        _refus("PATH_LIKE_ID", chemin,
               "identifiant ressemblant à un chemin refusé")
    if not _ID_RE.match(valeur):
        _refus("ID_INVALID", chemin,
               "identifiant opaque ASCII [A-Za-z0-9._-], 1 à 64 caractères")
    return valeur


def _couleur(valeur: object, chemin: str) -> tuple[int, int, int]:
    """Couleur déclarée {r, g, b}, composantes entières 0..255 (srgb_8bit)."""
    d = _dict_ferme(valeur, chemin, frozenset({"r", "g", "b"}))
    return tuple(
        _entier_strict(d[canal], f"{chemin}.{canal}", 0, 255,
                       "COMPONENT_OUT_OF_RANGE")
        for canal in ("r", "g", "b")
    )  # type: ignore[return-value]


def _texte_borne(valeur: object, chemin: str) -> str:
    """Texte déclaré borné. Jamais échoé, ni ici ni ailleurs."""
    if type(valeur) is not str:
        _refus("TYPE_INVALID", chemin, "texte attendu")
    if len(valeur) == 0:
        _refus("TEXT_EMPTY", chemin, "texte vide refusé")
    if len(valeur) > MAX_TEXTE_LEN:
        _refus("TEXT_TOO_LONG", chemin,
               f"texte de plus de {MAX_TEXTE_LEN} caractères refusé")
    for caractere in valeur:
        if unicodedata.category(caractere) in ("Cc", "Cf"):
            _refus("TEXT_CONTROL_CHAR", chemin,
                   "caractère de contrôle ou invisible refusé")
    if valeur != valeur.strip() or "  " in valeur:
        _refus("TEXT_FORMAT", chemin,
               "espaces de bord ou doubles espaces refusés")
    bas = valeur.lower()
    if valeur.startswith(("/", "~")) or any(
            motif in bas for motif in _MOTIFS_TEXTE_INTERDITS):
        _refus("TEXT_FORBIDDEN_PATTERN", chemin,
               "motif de chemin, d'URL ou de secret refusé dans le texte")
    return valeur


def _boite(valeur: object, chemin: str) -> tuple[Fraction, Fraction,
                                                  Fraction, Fraction]:
    """Boîte normalisée (x, y, largeur, hauteur), rationnels exacts.

    x, y dans [0, 1] ; largeur, hauteur dans (0, 1] ; la boîte entière
    doit tenir dans le cadre (x + largeur <= 1, y + hauteur <= 1).
    """
    d = _dict_ferme(valeur, chemin,
                    frozenset({"x", "y", "largeur", "hauteur"}))
    x = _rationnel(d["x"], f"{chemin}.x", mini=Fraction(0), maxi=Fraction(1))
    y = _rationnel(d["y"], f"{chemin}.y", mini=Fraction(0), maxi=Fraction(1))
    largeur = _rationnel(d["largeur"], f"{chemin}.largeur",
                         mini=Fraction(0), maxi=Fraction(1))
    hauteur = _rationnel(d["hauteur"], f"{chemin}.hauteur",
                         mini=Fraction(0), maxi=Fraction(1))
    if largeur == 0 or hauteur == 0:
        _refus("BOX_DEGENERATE", chemin,
               "boîte dégénérée (largeur ou hauteur nulle)")
    if x + largeur > 1 or y + hauteur > 1:
        _refus("BOX_OUT_OF_FRAME", chemin, "boîte hors du cadre normalisé")
    return (x, y, largeur, hauteur)


def _dimensions(valeur: object, chemin: str) -> tuple[int, int]:
    d = _dict_ferme(valeur, chemin, frozenset({"largeur_px", "hauteur_px"}))
    largeur = _entier_strict(d["largeur_px"], f"{chemin}.largeur_px",
                             MIN_DIMENSION_PX, MAX_DIMENSION_PX,
                             "DIMENSION_OUT_OF_RANGE")
    hauteur = _entier_strict(d["hauteur_px"], f"{chemin}.hauteur_px",
                             MIN_DIMENSION_PX, MAX_DIMENSION_PX,
                             "DIMENSION_OUT_OF_RANGE")
    return (largeur, hauteur)


# --------------------------------------------------------------------------
# Calculs déterministes documentés
# --------------------------------------------------------------------------

def _lineariser(composante: int) -> float:
    """Linéarisation sRGB WCAG : c/255, seuil 0.03928, exposant 2.4."""
    c = composante / 255.0
    if c <= 0.03928:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def luminance_relative(r: int, g: int, b: int) -> float:
    """Luminance relative WCAG recalculée depuis les composantes déclarées."""
    return (0.2126 * _lineariser(r) + 0.7152 * _lineariser(g)
            + 0.0722 * _lineariser(b))


def contraste_recalcule(couleur_a: tuple[int, int, int],
                        couleur_b: tuple[int, int, int]) -> Fraction:
    """Ratio de contraste WCAG recalculé, arrondi à 4 décimales.

    L'arrondi (bancaire, formatage Python) est converti en rationnel exact
    via sa représentation décimale : aucune comparaison de flottants bruts
    ne décide d'un avertissement ou du verdict.
    """
    la = luminance_relative(*couleur_a)
    lb = luminance_relative(*couleur_b)
    clair, sombre = max(la, lb), min(la, lb)
    ratio = (clair + 0.05) / (sombre + 0.05)
    return Fraction(f"{ratio:.4f}")


def _fraction_texte(fraction: Fraction) -> str:
    return f"{fraction.numerator}/{fraction.denominator}"


def _chevauchement(a: tuple[Fraction, Fraction, Fraction, Fraction],
                   b: tuple[Fraction, Fraction, Fraction, Fraction]
                   ) -> Fraction:
    """Aire d'intersection exacte de deux boîtes normalisées (0 si disjoint
    ou simplement tangent)."""
    dx = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    dy = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    if dx <= 0 or dy <= 0:
        return Fraction(0)
    return dx * dy


def _tronquer(liste: list, maximum: int) -> tuple[list, int, bool]:
    """Troncature de sortie toujours signalée : (affichés, total, tronqué)."""
    return liste[:maximum], len(liste), len(liste) > maximum


_RECOMMANDATIONS = {
    "CONTRASTE_TEXTE_FAIBLE":
        "Revoir le couple couleur de texte / fond local déclaré pour "
        "atteindre le seuil du profil, puis re-déclarer et re-contrôler.",
    "ECART_CONTRASTE_DECLARE":
        "Le contraste déclaré par l'hôte diffère du recalcul : corriger "
        "la déclaration à la source, ne pas se fier à la valeur déclarée.",
    "CHEVAUCHEMENT_TEXTE_TEXTE":
        "Séparer les boîtes de texte qui se recouvrent avant revue humaine.",
    "CHEVAUCHEMENT_TEXTE_SUJET":
        "Réduire le recouvrement texte/sujet déclaré ou l'assumer en "
        "revue humaine.",
    "TEXTE_PETIT_AFFICHAGE":
        "À la taille d'affichage cible, la hauteur de boîte de texte est "
        "faible : envisager un texte plus grand ou plus court.",
    "TROP_DE_MOTS":
        "Raccourcir le texte déclaré (nombre de mots au-delà du profil).",
    "TROP_DE_CARACTERES":
        "Raccourcir l'ensemble des textes déclarés.",
    "AIRE_TEXTE_ELEVEE":
        "Le texte occupe une part élevée du cadre déclaré : revue humaine "
        "de l'équilibre texte/sujet.",
    "TEXTE_PROCHE_BORD":
        "Éloigner la boîte de texte du bord du cadre déclaré.",
    "SUJET_PETIT":
        "Le sujet déclaré occupe une faible part du cadre : vérifier "
        "qu'il reste identifiable à la taille cible.",
    "CONTRASTE_SUJET_FOND_FAIBLE":
        "La couleur dominante du sujet se détache peu du fond déclaré.",
    "DEFORMATION_RATIO":
        "Le ratio d'affichage cible diffère du ratio source déclaré : "
        "risque de déformation, à trancher en revue humaine.",
    "AGRANDISSEMENT_AFFICHAGE":
        "La taille cible dépasse la source déclarée : agrandissement "
        "sans gain de détail.",
    "PROMESSE_DANS_TEXTE":
        "Le texte déclaré contient un mot de promesse : revue éditoriale "
        "humaine, aucune performance n'est prédite ici.",
}


# --------------------------------------------------------------------------
# Point d'entrée
# --------------------------------------------------------------------------

def controler_miniature(entree: object) -> dict:
    """QC déclaratif d'une miniature décrite. Proposition de revue seulement.

    Lève :class:`ThumbnailQcContractError` (code nommé) sur tout écart au
    contrat. Ne mute jamais l'entrée, ne produit aucun résultat partiel,
    n'applique rien et ne prédit aucune performance.
    """
    _scan_interdits(entree)
    racine = _dict_ferme(entree, "$", frozenset({
        "schema_version", "espace_couleur", "profil", "dimensions",
        "affichage_cible", "fond", "elements",
    }))

    if type(racine["schema_version"]) is not str:
        _refus("TYPE_INVALID", "$.schema_version", "chaîne attendue")
    if racine["schema_version"] != SCHEMA_VERSION:
        _refus("SCHEMA_VERSION_UNSUPPORTED", "$.schema_version",
               "version de schéma non prise en charge")
    _chaine_fermee(racine["espace_couleur"], "$.espace_couleur",
                   (ESPACE_COULEUR,), "COLOR_SPACE_UNSUPPORTED")
    profil = _chaine_fermee(racine["profil"], "$.profil", PROFILS,
                            "PROFILE_UNKNOWN")
    seuils = SEUILS[profil]

    largeur_px, hauteur_px = _dimensions(racine["dimensions"], "$.dimensions")
    cible_l, cible_h = _dimensions(racine["affichage_cible"],
                                   "$.affichage_cible")

    fond_d = _dict_ferme(racine["fond"], "$.fond", frozenset({"couleur"}))
    couleur_fond = _couleur(fond_d["couleur"], "$.fond.couleur")

    elements_bruts = racine["elements"]
    if type(elements_bruts) is not list:
        _refus("TYPE_INVALID", "$.elements", "liste attendue")
    if len(elements_bruts) == 0:
        _refus("EMPTY_LIST", "$.elements", "au moins un élément requis")
    if len(elements_bruts) > MAX_ELEMENTS:
        _refus("LIMIT_EXCEEDED", "$.elements",
               f"maximum {MAX_ELEMENTS} éléments")

    # --- Validation des éléments (rôles fermés, champs selon le rôle) -----
    elements: list[dict] = []
    ids_vus: set[str] = set()
    boites_vues: set[tuple[Fraction, Fraction, Fraction, Fraction]] = set()
    for i, brut in enumerate(elements_bruts):
        chemin = f"$.elements[{i}]"
        if type(brut) is not dict:
            _refus("TYPE_INVALID", chemin, "objet attendu")
        if "role" not in brut:
            _refus("MISSING_FIELD", f"{chemin}.role", "champ manquant : role")
        role = _chaine_fermee(brut["role"], f"{chemin}.role", ROLES,
                              "ROLE_UNKNOWN")
        if role == "texte":
            d = _dict_ferme(
                brut, chemin,
                frozenset({"id", "role", "boite", "texte", "couleur_texte",
                           "couleur_fond_local"}),
                optionnelles=frozenset({"contraste_declare"}))
        else:
            d = _dict_ferme(
                brut, chemin,
                frozenset({"id", "role", "boite", "couleur_dominante"}))
        identifiant = _id_opaque(d["id"], f"{chemin}.id")
        if identifiant in ids_vus:
            _refus("DUPLICATE_ID", f"{chemin}.id",
                   "identifiant d'élément dupliqué")
        ids_vus.add(identifiant)
        boite = _boite(d["boite"], f"{chemin}.boite")
        if boite in boites_vues:
            _refus("DUPLICATE_BOX", f"{chemin}.boite",
                   "boîte strictement identique à un autre élément")
        boites_vues.add(boite)

        element: dict = {"id": identifiant, "role": role, "boite": boite,
                         "aire": boite[2] * boite[3]}
        if role == "texte":
            element["texte"] = _texte_borne(d["texte"], f"{chemin}.texte")
            element["couleur_texte"] = _couleur(
                d["couleur_texte"], f"{chemin}.couleur_texte")
            element["couleur_fond_local"] = _couleur(
                d["couleur_fond_local"], f"{chemin}.couleur_fond_local")
            if "contraste_declare" in d:
                element["contraste_declare"] = _rationnel(
                    d["contraste_declare"], f"{chemin}.contraste_declare",
                    mini=Fraction(1), maxi=Fraction(21),
                    denominateur_max=MAX_DENOMINATEUR_CONTRASTE)
        else:
            element["couleur_dominante"] = _couleur(
                d["couleur_dominante"], f"{chemin}.couleur_dominante")
        elements.append(element)

    # --- Calculs et avertissements bornés ---------------------------------
    avertissements: list[dict] = []

    def avertir(code: str, niveau: str, element_id: str | None) -> None:
        avertissements.append({"code": code, "niveau": niveau,
                               "element_id": element_id})

    ratio_source = Fraction(largeur_px, hauteur_px)
    ratio_cible = Fraction(cible_l, cible_h)
    ecart_ratio = abs(ratio_cible - ratio_source) / ratio_source
    if ecart_ratio > SEUIL_DEFORMATION_MAJEURE:
        avertir("DEFORMATION_RATIO", "majeur", None)
    elif ecart_ratio > SEUIL_DEFORMATION_MINEURE:
        avertir("DEFORMATION_RATIO", "mineur", None)
    if cible_l > largeur_px or cible_h > hauteur_px:
        avertir("AGRANDISSEMENT_AFFICHAGE", "mineur", None)

    aire_par_role = {role: Fraction(0) for role in ROLES}
    nombre_par_role = {role: 0 for role in ROLES}
    mots_total = 0
    caracteres_total = 0
    textes_vus: set[str] = set()
    sortie_elements: list[dict] = []

    for element in elements:
        role = element["role"]
        x, y, bl, bh = element["boite"]
        aire_par_role[role] += element["aire"]
        nombre_par_role[role] += 1
        sortie: dict = {
            "id": element["id"],
            "role": role,
            "aire": _fraction_texte(element["aire"]),
            "boite_px_source": {
                "x": _fraction_texte(x * largeur_px),
                "y": _fraction_texte(y * hauteur_px),
                "largeur": _fraction_texte(bl * largeur_px),
                "hauteur": _fraction_texte(bh * hauteur_px),
            },
            "taille_affichage_px": {
                "largeur": _fraction_texte(bl * cible_l),
                "hauteur": _fraction_texte(bh * cible_h),
            },
        }
        if role == "texte":
            texte = element["texte"]
            mots = texte.split(" ")
            caracteres = len(texte)
            mots_total += len(mots)
            caracteres_total += caracteres
            contraste = contraste_recalcule(element["couleur_texte"],
                                           element["couleur_fond_local"])
            seuil_contraste = seuils["contraste_texte_min"]
            contraste_ok = contraste >= seuil_contraste
            if not contraste_ok:
                avertir("CONTRASTE_TEXTE_FAIBLE", "majeur", element["id"])
            declare = element.get("contraste_declare")
            ecart_declare = (abs(declare - contraste)
                             if declare is not None else None)
            if ecart_declare is not None:
                if ecart_declare > SEUIL_ECART_CONTRASTE_DECLARE_MAJEUR:
                    avertir("ECART_CONTRASTE_DECLARE", "majeur", element["id"])
                elif ecart_declare > SEUIL_ECART_CONTRASTE_DECLARE:
                    avertir("ECART_CONTRASTE_DECLARE", "mineur", element["id"])
            if len(mots) > seuils["mots_max_par_texte"]:
                avertir("TROP_DE_MOTS", "mineur", element["id"])
            if max(len(mot) for mot in mots) > SEUIL_MOT_LONG:
                avertir("MOT_TRES_LONG", "mineur", element["id"])
            hauteur_affichage = bh * cible_h
            if hauteur_affichage < HAUTEUR_TEXTE_AFFICHAGE_CRITIQUE_PX:
                avertir("TEXTE_PETIT_AFFICHAGE", "majeur", element["id"])
            elif hauteur_affichage < seuils["hauteur_texte_affichage_min_px"]:
                avertir("TEXTE_PETIT_AFFICHAGE", "mineur", element["id"])
            marge = min(x, y, 1 - (x + bl), 1 - (y + bh))
            if marge < seuils["marge_bord_min"]:
                avertir("TEXTE_PROCHE_BORD", "mineur", element["id"])
            bas = texte.lower()
            if any(mot in bas for mot in _MOTS_PROMESSE):
                avertir("PROMESSE_DANS_TEXTE", "mineur", element["id"])
            if texte in textes_vus:
                avertir("TEXTE_DUPLIQUE", "info", element["id"])
            textes_vus.add(texte)
            sortie["texte_stats"] = {
                "mots": len(mots),
                "caracteres": caracteres,
                "caracteres_sans_espaces": caracteres - (len(mots) - 1),
                "mot_plus_long": max(len(mot) for mot in mots),
            }
            sortie["contraste"] = {
                "recalcule": _fraction_texte(contraste),
                "declare": (_fraction_texte(declare)
                            if declare is not None else None),
                "ecart_declare": (_fraction_texte(ecart_declare)
                                  if ecart_declare is not None else None),
                "seuil_profil": _fraction_texte(seuil_contraste),
                "seuil_atteint": contraste_ok,
            }
        elif role == "sujet":
            contraste_sujet = contraste_recalcule(
                element["couleur_dominante"], couleur_fond)
            if contraste_sujet < SEUIL_CONTRASTE_SUJET_FOND:
                avertir("CONTRASTE_SUJET_FOND_FAIBLE", "mineur", element["id"])
            if element["aire"] < SEUIL_AIRE_SUJET_MIN:
                avertir("SUJET_PETIT", "mineur", element["id"])
            sortie["contraste_sujet_fond_recalcule"] = _fraction_texte(
                contraste_sujet)
        sortie_elements.append(sortie)

    if nombre_par_role["texte"] == 0:
        avertir("AUCUN_TEXTE_DECLARE", "info", None)
    if nombre_par_role["sujet"] == 0:
        avertir("AUCUN_SUJET_DECLARE", "info", None)
    if caracteres_total > seuils["caracteres_max_total"]:
        avertir("TROP_DE_CARACTERES", "mineur", None)
    if aire_par_role["texte"] > seuils["aire_texte_max"]:
        avertir("AIRE_TEXTE_ELEVEE", "mineur", None)

    # Chevauchements : toutes les paires (borné par MAX_ELEMENTS), tri
    # déterministe par identifiants, liste affichée bornée et signalée.
    chevauchements: list[dict] = []
    for i in range(len(elements)):
        for j in range(i + 1, len(elements)):
            a, b = elements[i], elements[j]
            aire = _chevauchement(a["boite"], b["boite"])
            if aire == 0:
                continue
            premier, second = sorted((a, b), key=lambda e: e["id"])
            ratio = aire / min(a["aire"], b["aire"])
            chevauchements.append({
                "a": premier["id"], "b": second["id"],
                "roles": sorted((a["role"], b["role"])),
                "aire": _fraction_texte(aire),
                "ratio_plus_petite_boite": _fraction_texte(ratio),
                "_ratio": ratio, "_aire": aire,
                "_roles": frozenset((a["role"], b["role"])),
                "_ids": (a["id"], b["id"]),
            })
    chevauchements.sort(key=lambda c: (c["a"], c["b"]))

    for chev in chevauchements:
        roles = chev["_roles"]
        if roles == frozenset({"texte"}):
            avertir("CHEVAUCHEMENT_TEXTE_TEXTE", "majeur", chev["_ids"][0])
        elif roles == frozenset({"texte", "sujet"}):
            # Ratio rapporté à la boîte de texte, pas à la plus petite.
            texte_el = next(e for e in elements
                            if e["id"] in chev["_ids"]
                            and e["role"] == "texte")
            ratio_texte = chev["_aire"] / texte_el["aire"]
            if ratio_texte > seuils["chevauchement_texte_sujet_max"]:
                avertir("CHEVAUCHEMENT_TEXTE_SUJET", "majeur",
                        texte_el["id"])
            else:
                avertir("CHEVAUCHEMENT_TEXTE_SUJET_FAIBLE", "info",
                        texte_el["id"])
        elif roles == frozenset({"sujet"}):
            avertir("CHEVAUCHEMENT_SUJET_SUJET", "mineur", chev["_ids"][0])
        # Les recouvrements impliquant le décor sont listés sans
        # avertissement : un fond décoratif sous le texte/sujet est normal.

    for chev in chevauchements:
        del chev["_ratio"], chev["_aire"], chev["_roles"], chev["_ids"]

    ordre_niveau = {"majeur": 0, "mineur": 1, "info": 2}
    avertissements.sort(key=lambda a: (ordre_niveau[a["niveau"]], a["code"],
                                       a["element_id"] or ""))

    if any(a["niveau"] == "majeur" for a in avertissements):
        verdict = "revue_recommandee"
    elif any(a["niveau"] == "mineur" for a in avertissements):
        verdict = "a_verifier"
    else:
        verdict = "aucun_ecart_detecte_sur_valeurs_declarees"

    recommandations: list[str] = []
    for a in avertissements:
        texte_reco = _RECOMMANDATIONS.get(a["code"])
        if texte_reco and texte_reco not in recommandations:
            recommandations.append(texte_reco)

    avert_affiches, avert_total, avert_tronque = _tronquer(
        avertissements, MAX_AVERTISSEMENTS_AFFICHES)
    chev_affiches, chev_total, chev_tronque = _tronquer(
        chevauchements, MAX_CHEVAUCHEMENTS_AFFICHES)
    reco_affichees, reco_total, reco_tronque = _tronquer(
        recommandations, MAX_RECOMMANDATIONS)

    return {
        "schema_version": SCHEMA_VERSION,
        "confiance": CONFIANCE,
        "mode": MODE,
        "applique": False,
        "prediction_performance": "aucune",
        "profil": profil,
        "dimensions": {
            "largeur_px": largeur_px,
            "hauteur_px": hauteur_px,
            "ratio": _fraction_texte(ratio_source),
        },
        "affichage_cible": {
            "largeur_px": cible_l,
            "hauteur_px": cible_h,
            "ratio": _fraction_texte(ratio_cible),
            "echelle_largeur": _fraction_texte(
                Fraction(cible_l, largeur_px)),
            "echelle_hauteur": _fraction_texte(
                Fraction(cible_h, hauteur_px)),
            "ecart_ratio_relatif": _fraction_texte(ecart_ratio),
        },
        "elements": sortie_elements,
        "totaux": {
            "aire_texte": _fraction_texte(aire_par_role["texte"]),
            "aire_sujet": _fraction_texte(aire_par_role["sujet"]),
            "aire_decor": _fraction_texte(aire_par_role["decor"]),
            "elements_par_role": dict(nombre_par_role),
            "mots_total": mots_total,
            "caracteres_total": caracteres_total,
        },
        "chevauchements": {
            "total": chev_total,
            "affiches": len(chev_affiches),
            "tronque": chev_tronque,
            "liste": chev_affiches,
        },
        "avertissements": {
            "total": avert_total,
            "affiches": len(avert_affiches),
            "tronque": avert_tronque,
            "liste": avert_affiches,
        },
        "verdict": {
            "code": verdict,
            "raisons": sorted({a["code"] for a in avertissements
                               if a["niveau"] in ("majeur", "mineur")}),
        },
        "recommandations_revue": {
            "total": reco_total,
            "affiches": len(reco_affichees),
            "tronque": reco_tronque,
            "liste": reco_affichees,
        },
    }
