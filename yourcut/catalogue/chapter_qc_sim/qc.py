"""Contrat QC déclaratif « chapitres IA » — logique pure, revue seulement.

Une IA déclare une liste de chapitres déjà décrite (débuts exacts,
fins optionnelles, titres en texte borné OU en métriques) et des
règles QC explicites. Ce prototype calcule exactement : durées,
couverture, trous, chapitres trop courts/longs, titres trop longs,
titres doublons après normalisation déclarée, et un verdict.

Il ne lit aucun média, n'ouvre aucun fichier, ne modifie ni ne
publie rien : la sortie est une proposition de revue
(``applied=False``, ``published=False``). Aucun titre n'est échoé,
ni dans la sortie ni dans les erreurs (indices et métriques
seulement).

Temps rationnels ``{"num": int, "den": int}`` (secondes), jamais de
flottant : les calculs sont exacts (``Fraction``), la couverture
est une fraction réduite, pas un pourcentage arrondi.

Normalisation des titres pour doublons (déclarée, mécanique, sans
aucune prétention d'analyse linguistique) : NFC, ``casefold``,
retrait des ZWJ/ZWNJ, ponctuation et symboles remplacés par des
espaces, espaces multiples réduits, bords retirés. Deux titres
égaux après cette normalisation sont déclarés doublons ; deux
titres proches mais différents ne le sont pas.

Fail-closed : schéma fermé à tous les niveaux, champs inconnus /
chemins / publication automatique refusés nommément, booléens
déguisés et flottants ambigus refusés, débuts strictement
croissants, chevauchements et hors-durée refusés en bloc (jamais
corrigés en silence). Les écarts aux règles déclarées (trop court,
trou, doublon de titre…) ne sont pas des refus : ce sont des
constats bornés qui déterminent le verdict.

Voir docs/catalogue/chapter-qc-sim.md.
"""

from __future__ import annotations

import unicodedata
from fractions import Fraction

SCHEMA = "yourcut.chapter-qc/1"
RESULT_SCHEMA = "yourcut.chapter-qc-result/1"

MAX_TOTAL_S = 43200            # 12 h
MAX_CHAPTERS = 500
MAX_DENOMINATOR = 1_000_000
MAX_NUMERATOR = 10 ** 12
MAX_TITLE_CHARS = 200          # plafond dur, règles déclarées en dessous
MAX_CONSTATS = 100             # constats listés (total toujours déclaré)
MAX_TROUS = 100                # trous listés (total toujours déclaré)

_REQUEST_KEYS = {"schema", "duree_totale", "regles", "chapitres"}
_RULE_KEYS = {"duree_min_chapitre", "duree_max_chapitre",
              "couverture_min", "debut_zero_requis",
              "titre_max_caracteres", "nombre_min_chapitres"}
_CHAPTER_KEYS = {"debut", "fin", "titre", "titre_metriques"}
_RATIONAL_KEYS = {"num", "den"}
_METRIC_KEYS = {"caracteres", "mots"}
# Clés refusées nommément où qu'elles apparaissent (avant le refus
# générique « champ inconnu ») : aucun chemin libre, aucune
# publication/modification automatique.
_FORBIDDEN_KEYS = {
    "path": "chemin_interdit", "chemin": "chemin_interdit",
    "file": "chemin_interdit", "fichier": "chemin_interdit",
    "url": "chemin_interdit", "uri": "chemin_interdit",
    "publish": "publication_automatique_interdite",
    "publier": "publication_automatique_interdite",
    "auto_publish": "publication_automatique_interdite",
    "publication_automatique": "publication_automatique_interdite",
    "apply": "modification_automatique_interdite",
    "appliquer": "modification_automatique_interdite",
    "auto_apply": "modification_automatique_interdite",
}
_BIDI_CONTROLS = frozenset(
    [0x061C, 0x200E, 0x200F] + list(range(0x202A, 0x202F))
    + list(range(0x2066, 0x206A)))
_ALLOWED_FORMAT = frozenset([0x200C, 0x200D])  # ZWNJ, ZWJ


class ChapterQcError(ValueError):
    """Refus du contrat, code stable, jamais de titre échoé."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise ChapterQcError(code, message)


def _check_keys(obj, allowed, what):
    if not isinstance(obj, dict):
        _refuse("type_invalide", f"{what}: objet attendu")
    for key in obj:
        if not isinstance(key, str):
            _refuse("cle_invalide", f"{what}: clés chaînes uniquement")
        if key in _FORBIDDEN_KEYS:
            _refuse(_FORBIDDEN_KEYS[key],
                    f"{what}: champ « {key} » interdit dans ce contrat")
        if key not in allowed:
            _refuse("champ_inconnu", f"{what}: champ inconnu « {key} »")
    missing = allowed - set(obj)
    return missing


def _strict_int(value, what, minimum, maximum):
    if isinstance(value, bool) or not isinstance(value, int):
        _refuse("entier_invalide",
                f"{what}: entier exact attendu (ni booléen, ni flottant, "
                "ni chaîne)")
    if not minimum <= value <= maximum:
        _refuse("entier_hors_bornes",
                f"{what}: hors bornes [{minimum}, {maximum}]")
    return value


def _rational(value, what):
    """``{"num","den"}`` -> Fraction réduite >= 0, refus sinon."""
    missing = _check_keys(value, _RATIONAL_KEYS, what)
    if missing:
        _refuse("champ_manquant", f"{what}: num et den requis")
    num = _strict_int(value["num"], f"{what}.num", 0, MAX_NUMERATOR)
    den = _strict_int(value["den"], f"{what}.den", 1, MAX_DENOMINATOR)
    return Fraction(num, den)


def _out_rational(fr: Fraction) -> dict:
    return {"num": fr.numerator, "den": fr.denominator}


def _validate_title_text(title, index):
    what = f"chapitres[{index}].titre"
    if not isinstance(title, str):
        _refuse("titre_invalide", f"{what}: chaîne attendue")
    if len(title) > MAX_TITLE_CHARS:
        _refuse("titre_trop_long_absolu",
                f"{what}: plus de {MAX_TITLE_CHARS} caractères")
    if not title.strip():
        _refuse("titre_vide", f"{what}: titre vide ou espaces seulement")
    for ch in title:
        code = ord(ch)
        cat = unicodedata.category(ch)
        if code in _BIDI_CONTROLS or cat in ("Cc", "Cs") or (
                cat == "Cf" and code not in _ALLOWED_FORMAT):
            _refuse("titre_caractere_interdit",
                    f"{what}: caractère de contrôle/format interdit")
    normalized = _normalize_title(title)
    if not normalized:
        _refuse("titre_sans_texte",
                f"{what}: aucun caractère significatif après "
                "normalisation déclarée")
    return unicodedata.normalize("NFC", title), normalized


def _normalize_title(title: str) -> str:
    """Normalisation mécanique déclarée (voir docstring du module)."""
    text = unicodedata.normalize("NFC", title).casefold()
    chars = []
    for ch in text:
        if ord(ch) in _ALLOWED_FORMAT:
            continue
        cat = unicodedata.category(ch)
        chars.append(" " if cat[0] in ("P", "S", "Z") or cat == "Cf"
                     else ch)
    return " ".join("".join(chars).split())


def _validate_metrics(metrics, index):
    what = f"chapitres[{index}].titre_metriques"
    missing = _check_keys(metrics, _METRIC_KEYS, what)
    if "caracteres" in missing:
        _refuse("champ_manquant", f"{what}: caracteres requis")
    caracteres = _strict_int(metrics["caracteres"],
                             f"{what}.caracteres", 1, MAX_TITLE_CHARS)
    mots = None
    if "mots" in metrics:
        mots = _strict_int(metrics["mots"], f"{what}.mots",
                           0, MAX_TITLE_CHARS)
        if mots > caracteres:
            _refuse("metriques_incoherentes",
                    f"{what}: mots > caracteres")
    return caracteres, mots


def _validate_rules(regles):
    missing = _check_keys(regles, _RULE_KEYS, "regles")
    if missing:
        _refuse("champ_manquant",
                "regles: toutes les règles doivent être déclarées "
                f"(manquant: {', '.join(sorted(missing))})")
    duree_min = _rational(regles["duree_min_chapitre"],
                          "regles.duree_min_chapitre")
    duree_max = _rational(regles["duree_max_chapitre"],
                          "regles.duree_max_chapitre")
    couverture_min = _rational(regles["couverture_min"],
                               "regles.couverture_min")
    if duree_min <= 0 or duree_max <= 0:
        _refuse("regles_incoherentes",
                "regles: durées min/max strictement positives requises")
    if duree_min > duree_max:
        _refuse("regles_incoherentes",
                "regles: duree_min_chapitre > duree_max_chapitre")
    if couverture_min > 1:
        _refuse("regles_incoherentes",
                "regles: couverture_min est une fraction entre 0 et 1")
    debut_zero = regles["debut_zero_requis"]
    if not isinstance(debut_zero, bool):
        _refuse("booleen_invalide",
                "regles.debut_zero_requis: booléen exact attendu "
                "(ni 0/1, ni chaîne)")
    titre_max = _strict_int(regles["titre_max_caracteres"],
                            "regles.titre_max_caracteres",
                            1, MAX_TITLE_CHARS)
    nombre_min = _strict_int(regles["nombre_min_chapitres"],
                             "regles.nombre_min_chapitres",
                             1, MAX_CHAPTERS)
    return {
        "duree_min": duree_min, "duree_max": duree_max,
        "couverture_min": couverture_min, "debut_zero": debut_zero,
        "titre_max": titre_max, "nombre_min": nombre_min,
    }


def evaluer_qc_chapitres(request):
    """Évalue le QC déclaré. Retourne une proposition de revue.

    Lève ``ChapterQcError`` (code stable) sur toute entrée hors
    contrat. Ne mute jamais ``request`` ; déterministe et idempotent.
    """
    missing = _check_keys(request, _REQUEST_KEYS, "requete")
    if missing:
        _refuse("champ_manquant",
                f"requete: champ(s) manquant(s): "
                f"{', '.join(sorted(missing))}")
    if request["schema"] != SCHEMA:
        _refuse("schema_invalide", f"schema: « {SCHEMA} » attendu")
    total = _rational(request["duree_totale"], "duree_totale")
    if total <= 0 or total > MAX_TOTAL_S:
        _refuse("duree_totale_hors_bornes",
                f"duree_totale: entre 0 exclu et {MAX_TOTAL_S} s")
    rules = _validate_rules(request["regles"])

    chapitres = request["chapitres"]
    if not isinstance(chapitres, list):
        _refuse("type_invalide", "chapitres: liste attendue")
    if not chapitres:
        _refuse("chapitres_vides", "chapitres: au moins un chapitre")
    if len(chapitres) > MAX_CHAPTERS:
        _refuse("trop_de_chapitres",
                f"chapitres: plus de {MAX_CHAPTERS} chapitres")

    parsed = []
    for i, chap in enumerate(chapitres):
        what = f"chapitres[{i}]"
        missing = _check_keys(chap, _CHAPTER_KEYS, what)
        if "debut" in missing:
            _refuse("champ_manquant", f"{what}: debut requis")
        has_text = "titre" in chap
        has_metrics = "titre_metriques" in chap
        if has_text == has_metrics:
            _refuse("titre_ambigu",
                    f"{what}: exactement un de titre / titre_metriques")
        debut = _rational(chap["debut"], f"{what}.debut")
        fin = (_rational(chap["fin"], f"{what}.fin")
               if "fin" in chap else None)
        if debut >= total:
            _refuse("chapitre_hors_duree",
                    f"{what}: debut >= duree_totale")
        if fin is not None:
            if fin <= debut:
                _refuse("fin_invalide", f"{what}: fin <= debut")
            if fin > total:
                _refuse("chapitre_hors_duree",
                        f"{what}: fin > duree_totale")
        if has_text:
            text, normalized = _validate_title_text(chap["titre"], i)
            caracteres = len(text)
            mots = len(text.split())
            espaces_bords = text != text.strip()
        else:
            caracteres, mots = _validate_metrics(
                chap["titre_metriques"], i)
            normalized = None
            espaces_bords = False
        parsed.append({"index": i, "debut": debut, "fin": fin,
                       "caracteres": caracteres, "mots": mots,
                       "normalized": normalized,
                       "espaces_bords": espaces_bords,
                       "metriques": has_metrics})

    for prev, cur in zip(parsed, parsed[1:]):
        if cur["debut"] == prev["debut"]:
            _refuse("debut_doublon",
                    f"chapitres[{cur['index']}]: début identique au "
                    "chapitre précédent")
        if cur["debut"] < prev["debut"]:
            _refuse("ordre_invalide",
                    f"chapitres[{cur['index']}]: débuts non croissants "
                    "(jamais retriés en silence)")
        if prev["fin"] is not None and prev["fin"] > cur["debut"]:
            _refuse("chevauchement",
                    f"chapitres[{prev['index']}]: fin explicite après "
                    "le début du chapitre suivant")

    # Fins effectives : explicite, sinon début suivant, sinon total.
    for i, chap in enumerate(parsed):
        if chap["fin"] is None:
            chap["fin_effective"] = (parsed[i + 1]["debut"]
                                     if i + 1 < len(parsed) else total)
            chap["fin_implicite"] = True
        else:
            chap["fin_effective"] = chap["fin"]
            chap["fin_implicite"] = False
        chap["duree"] = chap["fin_effective"] - chap["debut"]

    # Trous exacts : avant le premier, entre fin explicite et début
    # suivant, après une fin explicite du dernier chapitre.
    trous = []
    if parsed[0]["debut"] > 0:
        trous.append((Fraction(0), parsed[0]["debut"]))
    for prev, cur in zip(parsed, parsed[1:]):
        if prev["fin_effective"] < cur["debut"]:
            trous.append((prev["fin_effective"], cur["debut"]))
    if parsed[-1]["fin_effective"] < total:
        trous.append((parsed[-1]["fin_effective"], total))

    couverture_duree = sum((c["duree"] for c in parsed), Fraction(0))
    couverture = couverture_duree / total

    constats = []

    def constat(code, index=None, detail=None):
        entry = {"code": code}
        if index is not None:
            entry["chapitre"] = index
        if detail:
            entry.update(detail)
        constats.append(entry)

    if len(parsed) < rules["nombre_min"]:
        constat("nombre_chapitres_insuffisant",
                detail={"declare": len(parsed),
                        "minimum": rules["nombre_min"]})
    if rules["debut_zero"] and parsed[0]["debut"] != 0:
        constat("premier_chapitre_pas_a_zero", index=0,
                detail={"debut": _out_rational(parsed[0]["debut"])})
    if couverture < rules["couverture_min"]:
        constat("couverture_insuffisante",
                detail={"couverture": _out_rational(couverture),
                        "minimum": _out_rational(rules["couverture_min"])})
    # Les trous sont toujours listés (champ ``trous``) ; ils ne
    # deviennent des constats que si la couverture déclarée n'est
    # pas atteinte — un trou toléré par les règles ne bloque pas.
    for debut_trou, fin_trou in (trous if couverture
                                 < rules["couverture_min"] else []):
        constat("trou_couverture",
                detail={"debut": _out_rational(debut_trou),
                        "fin": _out_rational(fin_trou),
                        "duree": _out_rational(fin_trou - debut_trou)})
    for chap in parsed:
        if chap["duree"] < rules["duree_min"]:
            constat("chapitre_trop_court", index=chap["index"],
                    detail={"duree": _out_rational(chap["duree"]),
                            "minimum": _out_rational(rules["duree_min"])})
        if chap["duree"] > rules["duree_max"]:
            constat("chapitre_trop_long", index=chap["index"],
                    detail={"duree": _out_rational(chap["duree"]),
                            "maximum": _out_rational(rules["duree_max"])})
        if chap["caracteres"] > rules["titre_max"]:
            constat("titre_trop_long", index=chap["index"],
                    detail={"caracteres": chap["caracteres"],
                            "maximum": rules["titre_max"]})
        if chap["espaces_bords"]:
            constat("titre_espaces_bords", index=chap["index"])

    # Doublons de titres normalisés : indices seulement, jamais le texte.
    groupes = {}
    for chap in parsed:
        if chap["normalized"] is not None:
            groupes.setdefault(chap["normalized"], []).append(chap["index"])
    doublons = sorted((idxs for idxs in groupes.values() if len(idxs) > 1),
                      key=lambda idxs: idxs[0])
    for idxs in doublons:
        constat("titre_doublon", detail={"chapitres": idxs})

    non_verifiables = []
    if any(c["metriques"] for c in parsed):
        non_verifiables.append("titres_doublons_metriques")

    verdict = "conforme_a_revue" if not constats else "a_revoir"
    return {
        "schema": RESULT_SCHEMA,
        "verdict": verdict,
        "verdict_complet": not non_verifiables,
        "controles_non_verifiables": non_verifiables,
        "action": "proposition_revue_seulement",
        "applied": False,
        "published": False,
        "duree_totale": _out_rational(total),
        "nombre_chapitres": len(parsed),
        "couverture": _out_rational(couverture),
        "couverture_duree": _out_rational(couverture_duree),
        "chapitres": [
            {"index": c["index"],
             "debut": _out_rational(c["debut"]),
             "fin_effective": _out_rational(c["fin_effective"]),
             "fin_implicite": c["fin_implicite"],
             "duree": _out_rational(c["duree"]),
             "titre_caracteres": c["caracteres"],
             "titre_mots": c["mots"],
             "titre_source": "metriques" if c["metriques"] else "texte"}
            for c in parsed
        ],
        "trous": [{"debut": _out_rational(d), "fin": _out_rational(f),
                   "duree": _out_rational(f - d)}
                  for d, f in trous[:MAX_TROUS]],
        "trous_total": len(trous),
        "trous_tronques": len(trous) > MAX_TROUS,
        "constats": constats[:MAX_CONSTATS],
        "constats_total": len(constats),
        "constats_tronques": len(constats) > MAX_CONSTATS,
    }
