"""Contrat d'analyse déclarative de palette couleurs pour IA — logique pure.

YourCut AI by Quantum, prototype catalogue. Analyse uniquement une palette
**déjà extraite et déclarée par l'hôte** : aucun pixel n'est lu, aucun
fichier n'est ouvert, aucune palette n'est réellement extraite, aucun grade
n'est appliqué ni corrigé automatiquement. La sortie est une proposition de
revue ; tout grade futur exige plan exact + aperçu + approbation humaine.

Confiance : « déclaré non vérifié ». Le verdict ne revendique jamais
« safe » : il dit seulement si les seuils déclarés sont respectés par les
valeurs déclarées, recalculées ici.

Contrat fail-closed : champs fermés à tous les niveaux, composantes
entières strictes bornées dans l'espace fermé ``srgb_8bit``, proportions
rationnelles exactes sommant à 1 par plan, rôles fermés, seuils exacts
(rationnels) ou profil fermé. Tout écart lève :class:`PaletteContractError`
avec un code nommé ; aucun résultat partiel n'est produit.
"""

from __future__ import annotations

import re
from fractions import Fraction
from math import sqrt

SCHEMA_VERSION = "color-palette-sim/1"
CONFIANCE = "declare_non_verifie"

# --- Bornes anti-abus (refus nommé au-delà, jamais de troncature d'entrée) ---
MAX_PLANS = 32
MAX_COULEURS_PAR_PLAN = 16
MAX_COULEURS_TOTAL = 256
MAX_PAIRES = 64
MAX_ID_LEN = 64
MAX_NUMERATEUR = 10_000
MAX_DENOMINATEUR = 10_000
MAX_DENOMINATEUR_SEUIL = 1_000
MAX_ALERTES_AFFICHEES = 50
MAX_RECOMMANDATIONS = 10
MAX_PROFONDEUR_SCAN = 10
MAX_NOEUDS_SCAN = 5_000

ESPACE_COULEUR = "srgb_8bit"  # seul espace fermé accepté (formule WCAG sRGB)
ROLES = ("dominante", "accent", "texte", "fond")

# Profils fermés -> seuil de contraste exact (rationnel). Ce sont des seuils
# déclarés de référence WCAG, pas une certification d'accessibilité.
PROFILS = {
    "wcag_aa_grand_texte": Fraction(3, 1),
    "wcag_aa": Fraction(9, 2),   # 4.5
    "wcag_aaa": Fraction(7, 1),
}
PROFIL_SEUILS_EXACTS = "seuils_exacts"

# Seuil documenté d'achromaticité déclarative : max-min <= 12 (sur 255).
SEUIL_ACHROMATIQUE = 12
# Au-delà de ce nombre de familles chromatiques dans un plan : avertissement
# descriptif d'harmonie (aucun jugement esthétique automatisé).
MAX_FAMILLES_SANS_AVERTISSEMENT = 4

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

# Clés interdites où qu'elles apparaissent : chemins/fichiers, grade ou
# correction automatique, LUT. Refus nommé distinct du champ inconnu.
CLES_INTERDITES = frozenset({
    "path", "chemin", "file", "fichier", "filename", "url", "uri",
    "grade", "auto_grade", "grade_auto", "apply", "appliquer",
    "correction", "corriger", "auto_correction", "lut", "pixel",
    "pixels", "image", "media", "secret", "token", "password",
})


class PaletteContractError(ValueError):
    """Refus nommé du contrat. Aucun résultat partiel n'accompagne l'erreur."""

    def __init__(self, code: str, chemin: str, message: str) -> None:
        super().__init__(f"{code} [{chemin}] {message}")
        self.code = code
        self.chemin = chemin
        self.message = message


def _refus(code: str, chemin: str, message: str) -> None:
    raise PaletteContractError(code, chemin, message)


# --------------------------------------------------------------------------
# Validation primitive fail-closed
# --------------------------------------------------------------------------

def _scan_interdits(entree: object) -> None:
    """Balayage itératif borné : clés interdites et profondeur excessive.

    Itératif (pas de récursion) pour qu'une entrée profondément imbriquée
    soit refusée proprement au lieu de faire déborder la pile.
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
                if len(cle) > 128:
                    _refus("UNKNOWN_FIELD", "$", "clé démesurée refusée")
                if cle.lower() in CLES_INTERDITES:
                    _refus("FORBIDDEN_FIELD", f"$.{cle}",
                           "champ interdit (chemin, grade auto ou secret)")
                pile.append((valeur, profondeur + 1))
        elif type(noeud) is list:
            if len(noeud) > MAX_NOEUDS_SCAN:
                _refus("LIMIT_EXCEEDED", "$", "liste trop grande")
            for valeur in noeud:
                pile.append((valeur, profondeur + 1))


def _dict_ferme(valeur: object, chemin: str, cles: frozenset[str]) -> dict:
    if type(valeur) is not dict:
        _refus("TYPE_INVALID", chemin, "objet attendu")
    inconnues = sorted(set(valeur) - cles)
    if inconnues:
        _refus("UNKNOWN_FIELD", f"{chemin}.{inconnues[0]}",
               f"champ inconnu : {inconnues[0]}")
    manquantes = sorted(cles - set(valeur))
    if manquantes:
        _refus("MISSING_FIELD", f"{chemin}.{manquantes[0]}",
               f"champ manquant : {manquantes[0]}")
    return valeur


def _liste(valeur: object, chemin: str, mini: int, maxi: int) -> list:
    if type(valeur) is not list:
        _refus("TYPE_INVALID", chemin, "liste attendue")
    if len(valeur) < mini:
        _refus("EMPTY_LIST", chemin, f"au moins {mini} élément(s) requis")
    if len(valeur) > maxi:
        _refus("LIMIT_EXCEEDED", chemin, f"maximum {maxi} éléments")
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


def _entier_strict(valeur: object, chemin: str, mini: int, maxi: int,
                   code_borne: str = "COMPONENT_OUT_OF_RANGE") -> int:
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
               maxi: Fraction, denominateur_max: int = MAX_DENOMINATEUR,
               numerateur_min: int = 0) -> Fraction:
    """Rationnel exact {numerator, denominator}, borné avant construction."""
    d = _dict_ferme(valeur, chemin, frozenset({"numerator", "denominator"}))
    num = _entier_strict(d["numerator"], f"{chemin}.numerator",
                         numerateur_min, MAX_NUMERATEUR,
                         "RATIONAL_OUT_OF_RANGE")
    den = _entier_strict(d["denominator"], f"{chemin}.denominator",
                         1, denominateur_max, "RATIONAL_OUT_OF_RANGE")
    fraction = Fraction(num, den)
    if not mini <= fraction <= maxi:
        _refus("RATIONAL_OUT_OF_RANGE", chemin,
               f"rationnel hors bornes [{mini}, {maxi}]")
    return fraction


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


def contraste_arrondi(couleur_a: tuple[int, int, int],
                      couleur_b: tuple[int, int, int]) -> Fraction:
    """Ratio de contraste WCAG arrondi à 4 décimales (arrondi bancaire).

    La décision compare ce ratio arrondi, converti en rationnel exact via
    sa représentation décimale, au seuil exact : aucune comparaison de
    flottants bruts ne décide du verdict.
    """
    la = luminance_relative(*couleur_a)
    lb = luminance_relative(*couleur_b)
    clair, sombre = max(la, lb), min(la, lb)
    ratio = (clair + 0.05) / (sombre + 0.05)
    return Fraction(f"{ratio:.4f}")


def teinte_exacte(r: int, g: int, b: int) -> Fraction | None:
    """Teinte en degrés [0, 360) en arithmétique rationnelle exacte.

    ``None`` si la couleur est achromatique au seuil documenté
    (max-min <= 12). Formule hexagonale standard, sans flottant.
    """
    haut, bas = max(r, g, b), min(r, g, b)
    delta = haut - bas
    if delta <= SEUIL_ACHROMATIQUE:
        return None
    if haut == r:
        secteur = Fraction(g - b, delta) % 6
    elif haut == g:
        secteur = Fraction(b - r, delta) + 2
    else:
        secteur = Fraction(r - g, delta) + 4
    return secteur * 60


def famille_teinte(teinte: Fraction | None) -> str:
    """Famille descriptive de teinte (bornes en degrés, incluses à gauche)."""
    if teinte is None:
        return "achromatique"
    bornes = [
        (Fraction(15), "rouge"), (Fraction(45), "orange"),
        (Fraction(75), "jaune"), (Fraction(165), "vert"),
        (Fraction(195), "cyan"), (Fraction(255), "bleu"),
        (Fraction(345), "magenta"),
    ]
    for limite, nom in bornes:
        if teinte < limite:
            return nom
    return "rouge"


def _distance_normalisee(a: tuple[Fraction, Fraction, Fraction],
                         b: tuple[Fraction, Fraction, Fraction]) -> Fraction:
    """Distance euclidienne RGB normalisée dans [0, 1], arrondie 6 décimales.

    Ce n'est **pas** un Delta E perceptuel : simple écart géométrique borné
    entre centroïdes déclarés, documenté comme tel.
    """
    somme = sum((float(x - y)) ** 2 for x, y in zip(a, b))
    distance = sqrt(somme) / (255.0 * sqrt(3.0))
    return Fraction(f"{distance:.6f}")


def _fraction_texte(fraction: Fraction) -> str:
    return f"{fraction.numerator}/{fraction.denominator}"


# --------------------------------------------------------------------------
# Analyse du contrat
# --------------------------------------------------------------------------

def analyser_palette(entree: object) -> dict:
    """Analyse une palette déclarée et retourne une proposition de revue.

    Lève :class:`PaletteContractError` (code nommé) sur tout écart ; ne
    mute jamais l'entrée ; deux appels sur la même entrée donnent un
    résultat identique (idempotence).
    """
    _scan_interdits(entree)
    racine = _dict_ferme(entree, "$",
                         frozenset({"schema_version", "shots", "request"}))
    if racine["schema_version"] != SCHEMA_VERSION \
            or type(racine["schema_version"]) is not str:
        _refus("SCHEMA_VERSION_INVALID", "$.schema_version",
               f"version attendue : {SCHEMA_VERSION}")

    plans_bruts = _liste(racine["shots"], "$.shots", 1, MAX_PLANS)
    demande = racine["request"]
    if type(demande) is not dict:
        _refus("TYPE_INVALID", "$.request", "objet attendu")
    if "profile" not in demande:
        _refus("MISSING_FIELD", "$.request.profile", "champ manquant : profile")
    profil = demande["profile"]
    if type(profil) is not str or (
            profil not in PROFILS and profil != PROFIL_SEUILS_EXACTS):
        _refus("PROFILE_INVALID", "$.request.profile",
               "profil fermé inconnu")
    cles_demande = {"profile", "contrast_pairs", "coherence_tolerance"}
    if profil == PROFIL_SEUILS_EXACTS:
        cles_demande.add("seuils")
    demande = _dict_ferme(demande, "$.request", frozenset(cles_demande))

    if profil == PROFIL_SEUILS_EXACTS:
        seuils = _dict_ferme(demande["seuils"], "$.request.seuils",
                             frozenset({"contraste_min"}))
        seuil_contraste = _rationnel(
            seuils["contraste_min"], "$.request.seuils.contraste_min",
            mini=Fraction(1), maxi=Fraction(21),
            denominateur_max=MAX_DENOMINATEUR_SEUIL, numerateur_min=1)
    else:
        seuil_contraste = PROFILS[profil]
    tolerance = _rationnel(demande["coherence_tolerance"],
                           "$.request.coherence_tolerance",
                           mini=Fraction(0), maxi=Fraction(1),
                           denominateur_max=MAX_DENOMINATEUR_SEUIL)

    # --- Plans et couleurs déclarés ---
    plans: list[dict] = []
    par_plan: dict[str, dict] = {}
    total_couleurs = 0
    for i, plan_brut in enumerate(plans_bruts):
        chemin = f"$.shots[{i}]"
        plan = _dict_ferme(plan_brut, chemin, frozenset(
            {"shot_id", "asset_id", "color_space", "colors"}))
        shot_id = _id_opaque(plan["shot_id"], f"{chemin}.shot_id")
        asset_id = _id_opaque(plan["asset_id"], f"{chemin}.asset_id")
        if shot_id in par_plan:
            _refus("DUPLICATE_SHOT_ID", f"{chemin}.shot_id",
                   f"plan dupliqué : {shot_id}")
        if plan["color_space"] != ESPACE_COULEUR \
                or type(plan["color_space"]) is not str:
            _refus("UNSUPPORTED_COLOR_SPACE", f"{chemin}.color_space",
                   f"seul l'espace fermé {ESPACE_COULEUR} est accepté ; "
                   "aucune conversion n'est prétendue")
        couleurs_brutes = _liste(plan["colors"], f"{chemin}.colors",
                                 1, MAX_COULEURS_PAR_PLAN)
        total_couleurs += len(couleurs_brutes)
        if total_couleurs > MAX_COULEURS_TOTAL:
            _refus("LIMIT_EXCEEDED", "$.shots",
                   f"maximum {MAX_COULEURS_TOTAL} couleurs au total")

        couleurs: list[dict] = []
        ids_vus: set[str] = set()
        composantes_vues: set[tuple[int, int, int]] = set()
        somme = Fraction(0)
        for j, couleur_brute in enumerate(couleurs_brutes):
            cchemin = f"{chemin}.colors[{j}]"
            couleur = _dict_ferme(couleur_brute, cchemin, frozenset(
                {"color_id", "role", "components", "proportion"}))
            color_id = _id_opaque(couleur["color_id"],
                                  f"{cchemin}.color_id")
            if color_id in ids_vus:
                _refus("DUPLICATE_COLOR_ID", f"{cchemin}.color_id",
                       f"couleur dupliquée dans le plan : {color_id}")
            ids_vus.add(color_id)
            role = couleur["role"]
            if type(role) is not str or role not in ROLES:
                _refus("ROLE_INVALID", f"{cchemin}.role",
                       f"rôle fermé attendu parmi {list(ROLES)}")
            comp = _dict_ferme(couleur["components"],
                               f"{cchemin}.components",
                               frozenset({"r", "g", "b"}))
            rgb = tuple(_entier_strict(comp[canal],
                                       f"{cchemin}.components.{canal}",
                                       0, 255)
                        for canal in ("r", "g", "b"))
            if rgb in composantes_vues:
                _refus("DUPLICATE_COLOR_COMPONENTS", cchemin,
                       "mêmes composantes déclarées deux fois dans le plan "
                       "(doublon non déclaré)")
            composantes_vues.add(rgb)
            proportion = _rationnel(couleur["proportion"],
                                    f"{cchemin}.proportion",
                                    mini=Fraction(0), maxi=Fraction(1),
                                    numerateur_min=1)
            somme += proportion
            couleurs.append({"color_id": color_id, "role": role,
                             "rgb": rgb, "proportion": proportion})
        if somme != 1:
            _refus("PROPORTION_SUM_MISMATCH", f"{chemin}.colors",
                   f"les proportions somment à {_fraction_texte(somme)}, "
                   "exactement 1 requis")
        if not any(c["role"] == "dominante" for c in couleurs):
            _refus("NO_DOMINANTE", f"{chemin}.colors",
                   "au moins une couleur de rôle dominante requise par plan")
        entree_plan = {"shot_id": shot_id, "asset_id": asset_id,
                       "couleurs": couleurs}
        plans.append(entree_plan)
        par_plan[shot_id] = entree_plan

    # --- Paires texte/fond déclarées ---
    paires_brutes = _liste(demande["contrast_pairs"],
                           "$.request.contrast_pairs", 0, MAX_PAIRES)
    paires: list[dict] = []
    paires_vues: set[tuple[str, str, str]] = set()
    for k, paire_brute in enumerate(paires_brutes):
        pchemin = f"$.request.contrast_pairs[{k}]"
        paire = _dict_ferme(paire_brute, pchemin, frozenset(
            {"shot_id", "texte_color_id", "fond_color_id"}))
        shot_id = _id_opaque(paire["shot_id"], f"{pchemin}.shot_id")
        texte_id = _id_opaque(paire["texte_color_id"],
                              f"{pchemin}.texte_color_id")
        fond_id = _id_opaque(paire["fond_color_id"],
                             f"{pchemin}.fond_color_id")
        cle = (shot_id, texte_id, fond_id)
        if cle in paires_vues:
            _refus("DUPLICATE_CONTRAST_PAIR", pchemin, "paire dupliquée")
        paires_vues.add(cle)
        if shot_id not in par_plan:
            _refus("UNKNOWN_SHOT_REFERENCE", f"{pchemin}.shot_id",
                   f"plan inconnu : {shot_id}")
        couleurs_plan = {c["color_id"]: c
                         for c in par_plan[shot_id]["couleurs"]}
        for champ, cid, role_attendu in (
                ("texte_color_id", texte_id, "texte"),
                ("fond_color_id", fond_id, "fond")):
            if cid not in couleurs_plan:
                _refus("UNKNOWN_COLOR_REFERENCE", f"{pchemin}.{champ}",
                       f"couleur inconnue dans ce plan : {cid}")
            if couleurs_plan[cid]["role"] != role_attendu:
                _refus("ROLE_MISMATCH", f"{pchemin}.{champ}",
                       f"rôle {role_attendu} requis, "
                       f"{couleurs_plan[cid]['role']} déclaré")
        paires.append({"shot_id": shot_id, "texte": texte_id,
                       "fond": fond_id,
                       "rgb_texte": couleurs_plan[texte_id]["rgb"],
                       "rgb_fond": couleurs_plan[fond_id]["rgb"]})

    # --- Calculs et manifeste normalisé ---
    alertes: list[dict] = []

    def alerte(code: str, severite: str, shot_id: str, detail: str) -> None:
        alertes.append({"code": code, "severite": severite,
                        "shot_id": shot_id, "detail": detail})

    manifeste_plans: list[dict] = []
    centroides: list[tuple[str, tuple[Fraction, Fraction, Fraction]]] = []
    familles_globales: set[str] = set()
    for plan in plans:
        couleurs_triees = sorted(
            plan["couleurs"],
            key=lambda c: (-c["proportion"], c["color_id"]))
        centroide = tuple(
            sum(c["proportion"] * c["rgb"][canal] for c in plan["couleurs"])
            for canal in range(3))
        centroides.append((plan["shot_id"], centroide))  # type: ignore[arg-type]
        familles: set[str] = set()
        manifeste_couleurs = []
        for couleur in couleurs_triees:
            teinte = teinte_exacte(*couleur["rgb"])
            famille = famille_teinte(teinte)
            if famille != "achromatique":
                familles.add(famille)
                familles_globales.add(famille)
            manifeste_couleurs.append({
                "color_id": couleur["color_id"],
                "role": couleur["role"],
                "components": {"r": couleur["rgb"][0],
                               "g": couleur["rgb"][1],
                               "b": couleur["rgb"][2]},
                "proportion": _fraction_texte(couleur["proportion"]),
                "proportion_pourcent": round(
                    float(couleur["proportion"]) * 100, 2),
                "luminance_relative": round(
                    luminance_relative(*couleur["rgb"]), 6),
                "teinte_degres": (None if teinte is None
                                  else round(float(teinte), 1)),
                "famille_teinte": famille,
            })
        dominante_max = max(c["proportion"] for c in plan["couleurs"]
                            if c["role"] == "dominante")
        if any(c["proportion"] > dominante_max
               for c in plan["couleurs"] if c["role"] != "dominante"):
            alerte("DOMINANTE_NOT_LARGEST", "avertissement",
                   plan["shot_id"],
                   "une couleur non dominante dépasse la plus grande "
                   "dominante déclarée")
        if len(familles) > MAX_FAMILLES_SANS_AVERTISSEMENT:
            alerte("PALETTE_FAMILIES_MANY", "avertissement",
                   plan["shot_id"],
                   f"{len(familles)} familles chromatiques déclarées "
                   f"(seuil descriptif {MAX_FAMILLES_SANS_AVERTISSEMENT})")
        manifeste_plans.append({
            "shot_id": plan["shot_id"],
            "asset_id": plan["asset_id"],
            "color_space": ESPACE_COULEUR,
            "centroide": [round(float(v), 2) for v in centroide],
            "familles_chromatiques": sorted(familles),
            "couleurs": manifeste_couleurs,
        })

    # --- Contrastes déclarés ---
    resultats_contraste = []
    for paire in sorted(paires,
                        key=lambda p: (p["shot_id"], p["texte"], p["fond"])):
        ratio = contraste_arrondi(paire["rgb_texte"], paire["rgb_fond"])
        passe = ratio >= seuil_contraste
        resultats_contraste.append({
            "shot_id": paire["shot_id"],
            "texte_color_id": paire["texte"],
            "fond_color_id": paire["fond"],
            "ratio": float(ratio),
            "seuil": _fraction_texte(seuil_contraste),
            "passe": passe,
        })
        if not passe:
            alerte("CONTRAST_BELOW_THRESHOLD", "alerte", paire["shot_id"],
                   f"{paire['texte']} sur {paire['fond']} : ratio "
                   f"{float(ratio)} < seuil "
                   f"{_fraction_texte(seuil_contraste)}")
    if not paires:
        alerte("NO_CONTRAST_PAIR_DECLARED", "avertissement", "",
               "aucune paire texte/fond déclarée : contraste non évalué")

    # --- Cohérence entre plans consécutifs (ordre déclaré) ---
    resultats_coherence = []
    for (id_a, cent_a), (id_b, cent_b) in zip(centroides, centroides[1:]):
        distance = _distance_normalisee(cent_a, cent_b)
        passe = distance <= tolerance
        resultats_coherence.append({
            "de": id_a, "vers": id_b,
            "ecart_centroide": float(distance),
            "tolerance": _fraction_texte(tolerance),
            "passe": passe,
        })
        if not passe:
            alerte("COHERENCE_ECART", "alerte", id_b,
                   f"écart centroïde {id_a} -> {id_b} : "
                   f"{float(distance)} > tolérance "
                   f"{_fraction_texte(tolerance)}")
    if len(plans) == 1:
        alerte("COHERENCE_NON_EVALUABLE_UN_SEUL_PLAN", "avertissement",
               plans[0]["shot_id"],
               "un seul plan déclaré : cohérence entre plans non évaluée")

    alertes_triees = sorted(
        alertes, key=lambda a: (a["code"], a["shot_id"], a["detail"]))
    alertes_affichees = alertes_triees[:MAX_ALERTES_AFFICHEES]

    recommandations = sorted({
        _RECOMMANDATIONS[a["code"]] for a in alertes_triees
    })[:MAX_RECOMMANDATIONS]

    if any(a["severite"] == "alerte" for a in alertes_triees):
        verdict = "alertes_a_revoir"
    elif not paires:
        verdict = "incomplet_sans_paire_contraste"
    elif alertes_triees:
        verdict = "conforme_aux_seuils_declares_avec_avertissements"
    else:
        verdict = "conforme_aux_seuils_declares"

    return {
        "schema_version": SCHEMA_VERSION,
        "confiance": CONFIANCE,
        "proposition_seulement": True,
        "grade_applique": False,
        "verdict": verdict,
        "profil": profil,
        "seuil_contraste": _fraction_texte(seuil_contraste),
        "tolerance_coherence": _fraction_texte(tolerance),
        "harmonie_familles_globales": sorted(familles_globales),
        "plans": manifeste_plans,
        "contrastes": resultats_contraste,
        "coherence": resultats_coherence,
        "alertes": alertes_affichees,
        "alertes_totaux": {
            "total": len(alertes_triees),
            "affiches": len(alertes_affichees),
            "tronque": len(alertes_triees) > len(alertes_affichees),
        },
        "recommandations_revue": recommandations,
        "etape_suivante_grade": {
            "statut": "non_applique",
            "requis": ["plan_exact", "apercu", "approbation_humaine"],
        },
    }


_RECOMMANDATIONS = {
    "CONTRAST_BELOW_THRESHOLD":
        "revue_humaine : vérifier la paire texte/fond sur aperçu réel "
        "avant tout grade",
    "COHERENCE_ECART":
        "revue_humaine : comparer les plans consécutifs sur aperçu réel "
        "avant tout grade",
    "DOMINANTE_NOT_LARGEST":
        "revue_humaine : confirmer les rôles dominante/accent déclarés",
    "PALETTE_FAMILIES_MANY":
        "revue_humaine : confirmer l'harmonie visée sur aperçu réel",
    "NO_CONTRAST_PAIR_DECLARED":
        "revue_humaine : déclarer les paires texte/fond à contrôler",
    "COHERENCE_NON_EVALUABLE_UN_SEUL_PLAN":
        "revue_humaine : déclarer les plans voisins pour la cohérence",
}
