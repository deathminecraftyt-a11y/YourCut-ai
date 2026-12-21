"""Contrat QC déclaratif de densité de texte à l'écran (prototype pur).

Aucun pixel n'est lu, aucun média n'est ouvert, aucun texte n'est réécrit
ni supprimé. L'entrée décrit des blocs déjà connus (boîte normalisée,
instants exacts en millisecondes, rôle fermé, texte brut borné OU
métriques déclarées). La sortie est une proposition de revue seulement,
jamais appliquée.

Tous les calculs d'aire et de taux sont exacts (``fractions.Fraction``) :
les flottants sont refusés comme ambigus, les booléens déguisés en
entiers aussi. Le texte brut n'est jamais échoé, ni dans la sortie ni
dans les erreurs (codes nommés seuls).
"""

from __future__ import annotations

import re
import unicodedata
from fractions import Fraction

# ---------------------------------------------------------------- bornes
MAX_BLOCS = 512
MAX_TEXTE_CARACTERES = 500
MAX_MOTS_BLOC = 10_000
MAX_CARACTERES_BLOC = 100_000
MAX_DUREE_TOTALE_MS = 86_400_000  # 24 h
MAX_RATIONNEL = 1_000_000
MAX_AVERTISSEMENTS = 32
MAX_DEPASSEMENTS = 32

ROLES = frozenset(
    {"titre", "sous_titre", "legende", "etiquette", "bandeau", "avertissement"}
)
POLITIQUES_CHEVAUCHEMENT = frozenset(
    {"autorise", "interdit_meme_role", "interdit_tout"}
)

_CLES_REQUETE = {"duree_totale_ms", "politique", "blocs"}
_CLES_POLITIQUE = {
    "aire_bloc_max",
    "aire_simultanee_max",
    "mots_par_seconde_max",
    "blocs_simultanes_max",
    "chevauchement",
    "seuil_avertissement",
}
_CLES_BLOC_BASE = {"id", "role", "debut_ms", "fin_ms", "boite"}
_CLES_BOITE = {"x", "y", "largeur", "hauteur"}
_CLES_RATIONNEL = {"numerateur", "denominateur"}
_CLES_METRIQUES = {"mots", "caracteres"}

# Champs interdits par nature : chemins libres et correction automatique.
_CLES_CHEMIN = {"chemin", "path", "fichier", "file", "url", "source", "dossier"}
_CLES_CORRECTION = {
    "correction_auto",
    "auto_fix",
    "autofix",
    "reecrire",
    "rewrite",
    "supprimer",
    "delete",
    "corriger",
    "appliquer",
    "apply",
}

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_CHEMIN_TEXTE_RE = re.compile(r"(^(/|~/|[A-Za-z]:[\\/]))|(\.\.[\\/])")


class TextDensityQcError(ValueError):
    """Refus nommé, fail-closed. Le message est le code seul : aucune
    valeur d'entrée (et surtout aucun texte brut) n'y est échoée."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def _refus(code: str) -> None:
    raise TextDensityQcError(code)


# ------------------------------------------------------------ validation
def _scan_cles_interdites(obj: object, profondeur: int = 0) -> None:
    """Refuse chemins et correction automatique où qu'ils se cachent.
    Profondeur bornée : une entrée profondément imbriquée est un refus
    nommé, jamais un débordement de pile."""
    if profondeur > 32:
        _refus("imbrication_excessive")
    if isinstance(obj, dict):
        for cle, valeur in obj.items():
            if not isinstance(cle, str):
                _refus("cle_non_texte")
            if cle in _CLES_CHEMIN:
                _refus("chemin_interdit")
            if cle in _CLES_CORRECTION:
                _refus("correction_automatique_interdite")
            _scan_cles_interdites(valeur, profondeur + 1)
    elif isinstance(obj, list):
        for valeur in obj:
            _scan_cles_interdites(valeur, profondeur + 1)


def _dict_exact(obj: object, cles: set, code: str) -> dict:
    if not isinstance(obj, dict):
        _refus(code)
    if set(obj) - cles:
        _refus("champ_inconnu")
    if cles - set(obj):
        _refus("champ_manquant")
    return obj


def _entier(obj: object, code: str, minimum: int, maximum: int) -> int:
    if isinstance(obj, bool):
        _refus("booleen_deguise_interdit")
    if isinstance(obj, float):
        _refus("flottant_ambigu_interdit")
    if not isinstance(obj, int):
        _refus(code)
    if not minimum <= obj <= maximum:
        _refus(code)
    return obj


def _rationnel(obj: object, code: str) -> Fraction:
    """Rationnel exact ``{numerateur, denominateur}`` ; jamais un flottant,
    jamais une chaîne libre."""
    if isinstance(obj, bool):
        _refus("booleen_deguise_interdit")
    if isinstance(obj, float):
        _refus("flottant_ambigu_interdit")
    d = _dict_exact(obj, _CLES_RATIONNEL, code)
    num = _entier(d["numerateur"], code, -MAX_RATIONNEL, MAX_RATIONNEL)
    den = _entier(d["denominateur"], code, 1, MAX_RATIONNEL)
    return Fraction(num, den)


def _rationnel_borne(
    obj: object, code: str, bas: Fraction, haut: Fraction, bas_inclus: bool
) -> Fraction:
    valeur = _rationnel(obj, code)
    if valeur > haut or (valeur < bas if bas_inclus else valeur <= bas):
        _refus(code)
    return valeur


def _texte_metriques(texte: object) -> tuple[int, int, str]:
    """(mots, caractères, forme normalisée pour doublons). Le texte
    lui-même ne sort jamais de cette fonction vers la sortie/erreurs."""
    if not isinstance(texte, str):
        _refus("texte_invalide")
    if not 1 <= len(texte) <= MAX_TEXTE_CARACTERES:
        _refus("texte_hors_bornes")
    if any(
        ord(c) < 0x20
        or ord(c) == 0x7F
        or 0xD800 <= ord(c) <= 0xDFFF  # surrogates isolés
        or unicodedata.category(c) == "Cf"  # format invisible (zero-width…)
        for c in texte
    ):
        _refus("texte_controle_interdit")
    if _CHEMIN_TEXTE_RE.search(texte.strip()):
        _refus("chemin_interdit")
    mots = texte.split()
    if not mots:
        _refus("texte_vide")
    if len(mots) > MAX_MOTS_BLOC:
        _refus("texte_hors_bornes")
    normalise = " ".join(texte.split()).casefold()
    return len(mots), len(texte), normalise


def _valider_bloc(brut: object, duree_totale_ms: int) -> dict:
    if not isinstance(brut, dict):
        _refus("bloc_invalide")
    cles = set(brut)
    avec_texte = _CLES_BLOC_BASE | {"texte"}
    avec_metriques = _CLES_BLOC_BASE | {"metriques"}
    if cles == avec_texte | {"metriques"}:
        _refus("texte_et_metriques_ambigus")
    if cles not in (avec_texte, avec_metriques):
        if cles - avec_texte - {"metriques"}:
            _refus("champ_inconnu")
        _refus("champ_manquant")

    identifiant = brut["id"]
    if not isinstance(identifiant, str):
        _refus("id_invalide")
    if "/" in identifiant or "\\" in identifiant or ".." in identifiant:
        _refus("chemin_interdit")
    if not _ID_RE.match(identifiant):
        _refus("id_invalide")

    role = brut["role"]
    if not isinstance(role, str) or role not in ROLES:
        _refus("role_inconnu")

    debut = _entier(brut["debut_ms"], "instant_invalide", 0, MAX_DUREE_TOTALE_MS)
    fin = _entier(brut["fin_ms"], "instant_invalide", 0, MAX_DUREE_TOTALE_MS)
    if fin <= debut:
        _refus("duree_bloc_invalide")
    if fin > duree_totale_ms:
        _refus("bloc_hors_duree")

    boite_brute = _dict_exact(brut["boite"], _CLES_BOITE, "boite_invalide")
    x = _rationnel_borne(boite_brute["x"], "boite_invalide", Fraction(0), Fraction(1), True)
    y = _rationnel_borne(boite_brute["y"], "boite_invalide", Fraction(0), Fraction(1), True)
    largeur = _rationnel_borne(
        boite_brute["largeur"], "boite_invalide", Fraction(0), Fraction(1), False
    )
    hauteur = _rationnel_borne(
        boite_brute["hauteur"], "boite_invalide", Fraction(0), Fraction(1), False
    )
    if x + largeur > 1 or y + hauteur > 1:
        _refus("boite_hors_ecran")

    if "texte" in brut:
        mots, caracteres, empreinte = _texte_metriques(brut["texte"])
    else:
        metriques = _dict_exact(brut["metriques"], _CLES_METRIQUES, "metriques_invalides")
        mots = _entier(metriques["mots"], "metriques_invalides", 1, MAX_MOTS_BLOC)
        caracteres = _entier(
            metriques["caracteres"], "metriques_invalides", 1, MAX_CARACTERES_BLOC
        )
        # Caractères déclarés = total espaces compris : au minimum
        # 1 caractère par mot + 1 espace entre mots.
        if caracteres < 2 * mots - 1:
            _refus("metriques_incoherentes")
        empreinte = f"metriques:{mots}:{caracteres}"

    duree_ms = fin - debut
    return {
        "id": identifiant,
        "role": role,
        "debut_ms": debut,
        "fin_ms": fin,
        "duree_ms": duree_ms,
        "aire": largeur * hauteur,
        "mots": mots,
        "caracteres": caracteres,
        "mots_par_seconde": Fraction(mots * 1000, duree_ms),
        "_empreinte": (role, debut, fin, x, y, largeur, hauteur, empreinte),
    }


def _valider_politique(brut: object) -> dict:
    p = _dict_exact(brut, _CLES_POLITIQUE, "politique_invalide")
    chevauchement = p["chevauchement"]
    if not isinstance(chevauchement, str) or chevauchement not in POLITIQUES_CHEVAUCHEMENT:
        _refus("politique_chevauchement_inconnue")
    return {
        "aire_bloc_max": _rationnel_borne(
            p["aire_bloc_max"], "politique_invalide", Fraction(0), Fraction(1), False
        ),
        "aire_simultanee_max": _rationnel_borne(
            p["aire_simultanee_max"], "politique_invalide", Fraction(0), Fraction(1), False
        ),
        "mots_par_seconde_max": _rationnel_borne(
            p["mots_par_seconde_max"], "politique_invalide", Fraction(0), Fraction(100), False
        ),
        "blocs_simultanes_max": _entier(
            p["blocs_simultanes_max"], "politique_invalide", 1, MAX_BLOCS
        ),
        "chevauchement": chevauchement,
        "seuil_avertissement": _rationnel_borne(
            p["seuil_avertissement"], "politique_invalide", Fraction(0), Fraction(1), False
        ),
    }


# ---------------------------------------------------------------- calcul
def _fmt(valeur: Fraction) -> dict:
    return {
        "numerateur": valeur.numerator,
        "denominateur": valeur.denominator,
        "texte": f"{valeur.numerator}/{valeur.denominator}",
    }


def _segments(blocs: list[dict]) -> list[dict]:
    """Balayage exact sur les instants d'événements, intervalles
    semi-ouverts [debut, fin) : deux blocs qui se touchent ne sont
    jamais simultanés."""
    points = sorted({b["debut_ms"] for b in blocs} | {b["fin_ms"] for b in blocs})
    segments = []
    for debut, fin in zip(points, points[1:]):
        actifs = [b for b in blocs if b["debut_ms"] <= debut < b["fin_ms"]]
        if not actifs:
            continue
        segments.append(
            {
                "debut_ms": debut,
                "fin_ms": fin,
                "ids": sorted(b["id"] for b in actifs),
                "blocs": len(actifs),
                "aire": sum((b["aire"] for b in actifs), Fraction(0)),
                "mots_par_seconde": sum(
                    (b["mots_par_seconde"] for b in actifs), Fraction(0)
                ),
            }
        )
    return segments


def evaluer_densite_texte(requete: object) -> dict:
    """Évalue la densité déclarée. Ne mute pas l'entrée, est idempotente,
    et ne produit qu'une proposition de revue (``appliquee: False``)."""
    _scan_cles_interdites(requete)
    req = _dict_exact(requete, _CLES_REQUETE, "requete_invalide")
    duree_totale = _entier(
        req["duree_totale_ms"], "duree_totale_invalide", 1, MAX_DUREE_TOTALE_MS
    )
    politique = _valider_politique(req["politique"])

    bruts = req["blocs"]
    if isinstance(bruts, bool) or not isinstance(bruts, list):
        _refus("blocs_invalides")
    if len(bruts) > MAX_BLOCS:
        _refus("trop_de_blocs")
    blocs = [_valider_bloc(b, duree_totale) for b in bruts]

    ids = [b["id"] for b in blocs]
    if len(set(ids)) != len(ids):
        _refus("id_duplique")
    empreintes = [b["_empreinte"] for b in blocs]
    if len(set(empreintes)) != len(empreintes):
        _refus("bloc_duplique")

    # Chevauchements temporels selon la politique déclarée.
    if politique["chevauchement"] != "autorise":
        for i, a in enumerate(blocs):
            for b in blocs[i + 1 :]:
                if a["debut_ms"] < b["fin_ms"] and b["debut_ms"] < a["fin_ms"]:
                    if politique["chevauchement"] == "interdit_tout" or (
                        a["role"] == b["role"]
                    ):
                        _refus("chevauchement_temporel_interdit")

    segments = _segments(blocs)
    seuil = politique["seuil_avertissement"]
    depassements: list[dict] = []
    avertissements: list[dict] = []

    def controler(code, mesure: Fraction, limite: Fraction, contexte: dict) -> None:
        entree = {
            "code": code,
            "mesure": _fmt(mesure),
            "limite": _fmt(limite),
            **contexte,
        }
        if mesure > limite:
            depassements.append(entree)
        elif mesure > seuil * limite:
            avertissements.append(entree)

    for b in sorted(blocs, key=lambda b: b["id"]):
        controler(
            "aire_bloc", b["aire"], politique["aire_bloc_max"], {"bloc": b["id"]}
        )
        controler(
            "mots_par_seconde_bloc",
            b["mots_par_seconde"],
            politique["mots_par_seconde_max"],
            {"bloc": b["id"]},
        )

    pire_segment = None
    if segments:
        # Pire segment : aire simultanée d'abord, puis nombre de blocs,
        # puis taux, puis instant le plus tôt (déterministe).
        pire_segment = max(
            segments,
            key=lambda s: (s["aire"], s["blocs"], s["mots_par_seconde"], -s["debut_ms"]),
        )
        pire_blocs = max(segments, key=lambda s: (s["blocs"], -s["debut_ms"]))
        pire_taux = max(
            segments, key=lambda s: (s["mots_par_seconde"], -s["debut_ms"])
        )
        contexte = lambda s: {  # noqa: E731 - petit contexte local borné
            "segment": {"debut_ms": s["debut_ms"], "fin_ms": s["fin_ms"]},
            "blocs": s["ids"][:MAX_BLOCS],
        }
        controler(
            "aire_simultanee",
            pire_segment["aire"],
            politique["aire_simultanee_max"],
            contexte(pire_segment),
        )
        controler(
            "blocs_simultanes",
            Fraction(pire_blocs["blocs"]),
            Fraction(politique["blocs_simultanes_max"]),
            contexte(pire_blocs),
        )
        controler(
            "mots_par_seconde_simultane",
            pire_taux["mots_par_seconde"],
            politique["mots_par_seconde_max"],
            contexte(pire_taux),
        )

    if depassements:
        verdict = "non_conforme"
    elif avertissements:
        verdict = "a_revoir"
    else:
        verdict = "conforme"

    aire_totale = sum((b["aire"] for b in blocs), Fraction(0))
    couverture_ms = sum(s["fin_ms"] - s["debut_ms"] for s in segments)

    return {
        "verdict": verdict,
        "proposition_revue": {
            "type": "proposition_revue",
            "appliquee": False,
            "action": "revue_humaine_ou_ia",
            "note": (
                "Aucun texte réécrit, supprimé ou déplacé : "
                "densité déclarée à relire seulement."
            ),
        },
        "mesures": {
            "blocs": len(blocs),
            "mots_total": sum(b["mots"] for b in blocs),
            "caracteres_total": sum(b["caracteres"] for b in blocs),
            "aire_totale": _fmt(aire_totale),
            "aire_simultanee_max": _fmt(
                pire_segment["aire"] if pire_segment else Fraction(0)
            ),
            "blocs_simultanes_max": max((s["blocs"] for s in segments), default=0),
            "mots_par_seconde_bloc_max": _fmt(
                max((b["mots_par_seconde"] for b in blocs), default=Fraction(0))
            ),
            "mots_par_seconde_simultane_max": _fmt(
                max((s["mots_par_seconde"] for s in segments), default=Fraction(0))
            ),
            "couverture_ms": couverture_ms,
            "duree_totale_ms": duree_totale,
        },
        "pire_segment": (
            {
                "debut_ms": pire_segment["debut_ms"],
                "fin_ms": pire_segment["fin_ms"],
                "blocs": pire_segment["ids"],
                "aire_simultanee": _fmt(pire_segment["aire"]),
                "mots_par_seconde_simultane": _fmt(pire_segment["mots_par_seconde"]),
            }
            if pire_segment
            else None
        ),
        "depassements": depassements[:MAX_DEPASSEMENTS],
        "depassements_total": len(depassements),
        "depassements_tronques": len(depassements) > MAX_DEPASSEMENTS,
        "avertissements": avertissements[:MAX_AVERTISSEMENTS],
        "avertissements_total": len(avertissements),
        "avertissements_tronques": len(avertissements) > MAX_AVERTISSEMENTS,
    }
