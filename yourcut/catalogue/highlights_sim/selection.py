"""Prototype — contrat sélection des meilleurs moments IA (logique pure).

Sélection *déclarative* de moments/highlights à partir de segments déjà
scorés par l'hôte, pour préparer un Short ou un extrait. Aucun média
réel n'est lu, aucun score n'est calculé depuis un fichier, aucune
coupe n'est appliquée, aucune timeline n'est modifiée, rien n'est
publié ni supprimé. La sortie est une proposition seulement : toute
insertion future exige plan exact + aperçu + approbation humaine.

Contrat fail-closed (toute violation lève ``HighlightsRefusal`` avec un
``code`` nommé, aucun résultat partiel) :

- Entrées déclarées par l'hôte seulement : ``asset_id`` opaque, durée
  totale exacte, segments bornés (début/fin ou début/durée), scores
  déclarés bornés par dimension fermée (``interet``, ``clarte``,
  ``emotion``, ``action`` ; entiers 0..1000), signaux fermés
  optionnels (``silence``, ``visage``, ``texte``, ``beat``) sans
  identité ni biométrie. Confiance : « déclaré non vérifié ».
- Temps exacts uniquement : ``{"ms": entier}`` ou
  ``{"num": entier, "den": entier}`` (secondes rationnelles). Les
  flottants sont refusés partout (décisions sans ambiguïté), de même
  que les booléens déguisés en nombres.
- Demande fermée : durée cible exacte ou profil fermé, nombre max de
  moments, durée min/max par moment, écart minimal, ordre de sortie
  fermé (``chronologique`` ou ``score``), pondérations optionnelles
  par dimension fermée. Champs inconnus, chemins, application
  automatique, publication, suppression : refus nommés.
- Segments chevauchants refusés sauf déclaration explicite
  ``autoriser_candidats_chevauchants`` (candidats alternatifs ; la
  sélection reste non chevauchante). Hors durée totale, scores hors
  bornes, identifiants dupliqués : refus.
- Algorithme glouton déterministe documenté : les segments éligibles
  (durée dans [min, max], score pondéré > 0) sont classés par densité
  de score pondéré par seconde décroissante (rationnel exact),
  départagés par score pondéré décroissant, début croissant, fin
  croissante, puis ``segment_id`` croissant. Parcours dans cet ordre :
  un segment est retenu s'il respecte le nombre max, le non-
  chevauchement et l'écart minimal vis-à-vis des déjà retenus, et s'il
  tient dans la durée cible restante (jamais de dépassement
  silencieux). La sélection finale est maximale au sens de
  l'inclusion pour cet ordre de parcours, mais le glouton ne prouve
  pas l'optimalité globale ni l'impossibilité d'atteindre la cible :
  si la cible n'est pas atteinte, la sortie le dit honnêtement avec
  la durée réellement sélectionnée, sans inventer de contenu.
- Chaque segment non retenu est compté dans exactement un motif fermé
  (précédence déterministe : durée hors bornes, score nul, limite de
  nombre, chevauchement, écart minimal, dépasse la durée restante).
- Bornes anti-abus : segments, labels, raisons, avertissements,
  taille JSON ; les détails tronqués sont signalés avec le total réel.
- Idempotence et non-mutation des entrées.

Aucun câblage produit/MCP : rien n'importe ce package hors de sa zone.
"""
from __future__ import annotations

import json
import re
from fractions import Fraction

MAX_SEGMENTS = 500
MAX_MOMENTS = 50
MAX_LABEL_CHARS = 80
MAX_RAISONS = 6
MAX_AVERTISSEMENTS = 10
MAX_DETAILS_ECARTES = 100
MAX_JSON_BYTES = 262_144
MAX_DEPTH = 10
MAX_TOTAL_SECONDS = 7 * 24 * 3600          # 7 jours
MAX_MS = MAX_TOTAL_SECONDS * 1000
MAX_NUM = 10 ** 12
MAX_DEN = 10 ** 6
SCORE_MAX = 1000
POIDS_MAX = 1000
SEUIL_DIMENSION_FORTE = 750

DIMENSIONS = ("interet", "clarte", "emotion", "action")
SIGNAUX = ("silence", "visage", "texte", "beat")
PROFILS = {
    "short_15s": Fraction(15),
    "short_30s": Fraction(30),
    "short_60s": Fraction(60),
    "extrait_90s": Fraction(90),
    "extrait_180s": Fraction(180),
}
ORDRES = ("chronologique", "score")
MOTIFS_ECART = (
    "duree_hors_bornes",
    "score_pondere_nul",
    "limite_nombre_moments",
    "chevauchement_avec_selection",
    "ecart_minimal_insuffisant",
    "depasse_duree_restante",
)

_CLES_INTERDITES = frozenset({
    "path", "chemin", "fichier", "file", "url", "uri", "commande",
    "command", "appliquer", "apply", "auto_apply",
    "application_automatique", "publier", "publish", "publication",
    "supprimer", "delete", "suppression", "suppression_automatique",
    "timeline", "secret", "token", "mot_de_passe", "password",
    "identite", "identity", "biometrie", "biometric", "visage_id",
    "face_id", "personne", "person_id",
})
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")


class HighlightsRefusal(ValueError):
    """Refus nommé du contrat (fail-closed, aucun résultat partiel)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _refus(code: str, message: str) -> HighlightsRefusal:
    return HighlightsRefusal(code, message)


# ---------------------------------------------------------------- validation

def _scan_types(entree: object) -> None:
    """Types JSON stricts seulement ; flottants refusés partout."""
    pile = [(entree, 0)]
    while pile:
        valeur, profondeur = pile.pop()
        if profondeur > MAX_DEPTH:
            raise _refus("PROFONDEUR_EXCESSIVE", "imbrication trop profonde")
        if isinstance(valeur, bool) or valeur is None:
            continue
        if isinstance(valeur, str):
            if len(valeur) > 1024:
                raise _refus("TAILLE_JSON_EXCESSIVE",
                             "chaîne déclarée trop longue (> 1024)")
            continue
        if isinstance(valeur, float):
            raise _refus("FLOTTANT_REFUSE",
                         "flottant ambigu refusé : utiliser ms entières "
                         "ou rationnel num/den")
        if isinstance(valeur, int):
            if abs(valeur) > 10 ** 15:
                raise _refus("ENTIER_HORS_BORNES",
                             "entier déclaré démesuré refusé avant bornage")
            continue
        if isinstance(valeur, dict):
            for cle, sous in valeur.items():
                if not isinstance(cle, str):
                    raise _refus("CLE_NON_TEXTE", "clé d'objet non textuelle")
                if cle.lower() in _CLES_INTERDITES:
                    raise _refus("CHAMP_INTERDIT",
                                 f"champ interdit dans le contrat : {cle!r}")
                pile.append((sous, profondeur + 1))
            continue
        if isinstance(valeur, list):
            pile.extend((sous, profondeur + 1) for sous in valeur)
            continue
        raise _refus("TYPE_REFUSE",
                     f"type non déclaré refusé : {type(valeur).__name__}")


def _cles_exactes(objet: object, autorisees: set, requises: set,
                  contexte: str) -> dict:
    if not isinstance(objet, dict):
        raise _refus("OBJET_ATTENDU", f"{contexte} doit être un objet")
    inconnues = set(objet) - autorisees
    if inconnues:
        raise _refus("CHAMP_INCONNU",
                     f"{contexte} : champ(s) inconnu(s) {sorted(inconnues)}")
    manquantes = requises - set(objet)
    if manquantes:
        raise _refus("CHAMP_MANQUANT",
                     f"{contexte} : champ(s) manquant(s) {sorted(manquantes)}")
    return objet


def _entier_strict(valeur: object, contexte: str, mini: int, maxi: int) -> int:
    if isinstance(valeur, bool) or not isinstance(valeur, int):
        raise _refus("ENTIER_STRICT_REQUIS",
                     f"{contexte} doit être un entier strict "
                     f"(ni booléen ni flottant ni texte)")
    if not mini <= valeur <= maxi:
        raise _refus("ENTIER_HORS_BORNES",
                     f"{contexte}={valeur} hors [{mini}, {maxi}]")
    return valeur


def _temps_exact(valeur: object, contexte: str) -> Fraction:
    """Secondes exactes depuis {"ms": int} ou {"num": int, "den": int}."""
    if not isinstance(valeur, dict):
        raise _refus("TEMPS_EXACT_REQUIS",
                     f"{contexte} doit être {{\"ms\": entier}} ou "
                     f"{{\"num\": entier, \"den\": entier}}")
    cles = set(valeur)
    if cles == {"ms"}:
        ms = _entier_strict(valeur["ms"], f"{contexte}.ms", 0, MAX_MS)
        return Fraction(ms, 1000)
    if cles == {"num", "den"}:
        num = _entier_strict(valeur["num"], f"{contexte}.num", 0, MAX_NUM)
        den = _entier_strict(valeur["den"], f"{contexte}.den", 1, MAX_DEN)
        secondes = Fraction(num, den)
        if secondes > MAX_TOTAL_SECONDS:
            raise _refus("TEMPS_HORS_BORNES",
                         f"{contexte} dépasse la borne de 7 jours")
        return secondes
    raise _refus("TEMPS_EXACT_REQUIS",
                 f"{contexte} : forme de temps non fermée {sorted(cles)}")


def _identifiant(valeur: object, contexte: str) -> str:
    if not isinstance(valeur, str) or not _ID_RE.match(valeur):
        raise _refus("IDENTIFIANT_INVALIDE",
                     f"{contexte} doit être un identifiant opaque "
                     f"(lettres/chiffres/_.:- , 128 max, aucun chemin)")
    return valeur


def _label(valeur: object, contexte: str) -> str:
    if not isinstance(valeur, str) or not valeur.strip():
        raise _refus("LABEL_INVALIDE", f"{contexte} doit être un texte non vide")
    if len(valeur) > MAX_LABEL_CHARS:
        raise _refus("LABEL_TROP_LONG",
                     f"{contexte} dépasse {MAX_LABEL_CHARS} caractères")
    if any(ord(c) < 32 or ord(c) == 127 for c in valeur) \
            or "/" in valeur or "\\" in valeur or ".." in valeur:
        raise _refus("LABEL_INVALIDE",
                     f"{contexte} : caractère de contrôle ou chemin refusé")
    return valeur


def _scores(valeur: object, contexte: str) -> dict:
    if not isinstance(valeur, dict) or not valeur:
        raise _refus("SCORES_REQUIS",
                     f"{contexte} doit déclarer au moins une dimension")
    inconnues = set(valeur) - set(DIMENSIONS)
    if inconnues:
        raise _refus("DIMENSION_INCONNUE",
                     f"{contexte} : dimension(s) inconnue(s) "
                     f"{sorted(inconnues)} (fermées : {list(DIMENSIONS)})")
    return {dim: _entier_strict(valeur[dim], f"{contexte}.{dim}",
                                 0, SCORE_MAX)
            for dim in DIMENSIONS if dim in valeur}


def _ponderations(valeur: object) -> dict:
    if valeur is None:
        return {dim: 1 for dim in DIMENSIONS}
    if not isinstance(valeur, dict) or not valeur:
        raise _refus("PONDERATIONS_INVALIDES",
                     "demande.ponderations doit être un objet non vide")
    inconnues = set(valeur) - set(DIMENSIONS)
    if inconnues:
        raise _refus("DIMENSION_INCONNUE",
                     f"demande.ponderations : {sorted(inconnues)}")
    poids = {dim: _entier_strict(valeur.get(dim, 0),
                                  f"demande.ponderations.{dim}", 0, POIDS_MAX)
             for dim in DIMENSIONS}
    if sum(poids.values()) == 0:
        raise _refus("PONDERATIONS_INVALIDES",
                     "au moins une pondération doit être > 0")
    return poids


# ------------------------------------------------------------------- sortie

def _fraction_json(valeur: Fraction) -> dict:
    return {"num": valeur.numerator, "den": valeur.denominator}


def _temps_json(secondes: Fraction) -> dict:
    ms = secondes * 1000
    return {
        "secondes": _fraction_json(secondes),
        "ms_exact": ms.numerator if ms.denominator == 1 else None,
    }


# ---------------------------------------------------------------- sélection

def select_highlights(entree: object) -> dict:
    """Proposition de meilleurs moments (voir docstring du module).

    Lève ``HighlightsRefusal`` (avec ``.code``) sur toute violation du
    contrat ; ne mute jamais ``entree`` ; même entrée, même sortie.
    """
    _scan_types(entree)
    try:
        taille = len(json.dumps(entree, ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError) as exc:  # pragma: no cover - scan avant
        raise _refus("ENTREE_NON_JSON", str(exc)) from exc
    if taille > MAX_JSON_BYTES:
        raise _refus("TAILLE_JSON_EXCESSIVE",
                     f"entrée de {taille} octets > {MAX_JSON_BYTES}")

    racine = _cles_exactes(entree, {"actif", "segments", "demande"},
                            {"actif", "segments", "demande"}, "entrée")

    # -- actif ------------------------------------------------------------
    actif = _cles_exactes(racine["actif"], {"asset_id", "duree_totale"},
                          {"asset_id", "duree_totale"}, "actif")
    asset_id = _identifiant(actif["asset_id"], "actif.asset_id")
    duree_totale = _temps_exact(actif["duree_totale"], "actif.duree_totale")
    if duree_totale <= 0:
        raise _refus("DUREE_TOTALE_INVALIDE", "duree_totale doit être > 0")

    # -- demande ----------------------------------------------------------
    demande = _cles_exactes(
        racine["demande"],
        {"duree_cible", "profil", "nombre_max_moments",
         "duree_min_moment", "duree_max_moment", "ecart_minimal",
         "ordre_sortie", "ponderations",
         "autoriser_candidats_chevauchants"},
        {"nombre_max_moments", "duree_min_moment", "duree_max_moment",
         "ecart_minimal", "ordre_sortie"},
        "demande")
    a_cible, a_profil = "duree_cible" in demande, "profil" in demande
    if a_cible == a_profil:
        raise _refus("CIBLE_AMBIGUE",
                     "exactement un de duree_cible / profil est requis")
    profil = None
    if a_profil:
        profil = demande["profil"]
        if not isinstance(profil, str) or profil not in PROFILS:
            raise _refus("PROFIL_INCONNU",
                         f"profil fermé requis : {sorted(PROFILS)}")
        cible = PROFILS[profil]
    else:
        cible = _temps_exact(demande["duree_cible"], "demande.duree_cible")
    if cible <= 0:
        raise _refus("CIBLE_INVALIDE", "la durée cible doit être > 0")
    if cible > duree_totale:
        raise _refus("CIBLE_SUPERIEURE_DUREE_TOTALE",
                     "la durée cible dépasse la durée totale déclarée")
    nombre_max = _entier_strict(demande["nombre_max_moments"],
                                 "demande.nombre_max_moments", 1, MAX_MOMENTS)
    duree_min = _temps_exact(demande["duree_min_moment"],
                              "demande.duree_min_moment")
    duree_max = _temps_exact(demande["duree_max_moment"],
                              "demande.duree_max_moment")
    ecart_min = _temps_exact(demande["ecart_minimal"],
                              "demande.ecart_minimal")
    if duree_min <= 0 or duree_max < duree_min:
        raise _refus("BORNES_MOMENT_INCOHERENTES",
                     "il faut 0 < duree_min_moment <= duree_max_moment")
    if duree_min > cible:
        raise _refus("BORNES_MOMENT_INCOHERENTES",
                     "duree_min_moment dépasse la durée cible : "
                     "aucun moment ne pourrait tenir")
    ordre = demande["ordre_sortie"]
    if ordre not in ORDRES:
        raise _refus("ORDRE_INCONNU", f"ordre fermé requis : {list(ORDRES)}")
    poids = _ponderations(demande.get("ponderations"))
    somme_poids = sum(poids.values())
    autoriser_chev = demande.get("autoriser_candidats_chevauchants", False)
    if not isinstance(autoriser_chev, bool):
        raise _refus("BOOLEEN_REQUIS",
                     "demande.autoriser_candidats_chevauchants doit être "
                     "un booléen strict")

    # -- segments ---------------------------------------------------------
    segments_bruts = racine["segments"]
    if not isinstance(segments_bruts, list) or not segments_bruts:
        raise _refus("SEGMENTS_REQUIS", "au moins un segment déclaré requis")
    if len(segments_bruts) > MAX_SEGMENTS:
        raise _refus("TROP_DE_SEGMENTS",
                     f"{len(segments_bruts)} segments > {MAX_SEGMENTS}")

    segments = []
    vus = set()
    for i, brut in enumerate(segments_bruts):
        ctx = f"segments[{i}]"
        seg = _cles_exactes(
            brut,
            {"segment_id", "debut", "fin", "duree", "scores", "signaux",
             "label"},
            {"segment_id", "debut", "scores"}, ctx)
        segment_id = _identifiant(seg["segment_id"], f"{ctx}.segment_id")
        if segment_id in vus:
            raise _refus("SEGMENT_ID_DUPLIQUE",
                         f"segment_id dupliqué : {segment_id!r}")
        vus.add(segment_id)
        debut = _temps_exact(seg["debut"], f"{ctx}.debut")
        a_fin, a_duree = "fin" in seg, "duree" in seg
        if a_fin == a_duree:
            raise _refus("FIN_OU_DUREE_AMBIGU",
                         f"{ctx} : exactement un de fin / duree est requis")
        if a_fin:
            fin = _temps_exact(seg["fin"], f"{ctx}.fin")
        else:
            fin = debut + _temps_exact(seg["duree"], f"{ctx}.duree")
        if fin <= debut:
            raise _refus("SEGMENT_VIDE",
                         f"{ctx} : fin doit être strictement après debut")
        if fin > duree_totale:
            raise _refus("SEGMENT_HORS_DUREE",
                         f"{ctx} dépasse la durée totale déclarée")
        scores = _scores(seg["scores"], f"{ctx}.scores")
        signaux_bruts = seg.get("signaux", [])
        if not isinstance(signaux_bruts, list) \
                or len(signaux_bruts) > len(SIGNAUX):
            raise _refus("SIGNAUX_INVALIDES",
                         f"{ctx}.signaux doit être une liste fermée")
        signaux = []
        for signal in signaux_bruts:
            if signal not in SIGNAUX:
                raise _refus("SIGNAL_INCONNU",
                             f"{ctx}.signaux : {signal!r} hors "
                             f"{list(SIGNAUX)}")
            if signal in signaux:
                raise _refus("SIGNAL_DUPLIQUE",
                             f"{ctx}.signaux : {signal!r} en double")
            signaux.append(signal)
        label = _label(seg["label"], f"{ctx}.label") if "label" in seg else None
        # Dimension absente = 0 déclaré implicite (jamais renormalisé :
        # ne pas récompenser une déclaration partielle).
        score_pondere = Fraction(
            sum(poids[d] * scores.get(d, 0) for d in DIMENSIONS),
            somme_poids)
        segments.append({
            "segment_id": segment_id, "debut": debut, "fin": fin,
            "duree": fin - debut, "scores": scores, "signaux": signaux,
            "label": label, "score_pondere": score_pondere,
            "densite": score_pondere / (fin - debut),
        })

    # Chevauchements entre candidats : refus sauf déclaration explicite.
    par_debut = sorted(segments,
                        key=lambda s: (s["debut"], s["fin"], s["segment_id"]))
    fin_max, chevauche = Fraction(-1), False
    for seg in par_debut:
        if seg["debut"] < fin_max:
            chevauche = True
            break
        fin_max = max(fin_max, seg["fin"])
    if chevauche and not autoriser_chev:
        raise _refus("SEGMENTS_CHEVAUCHANTS_NON_DECLARES",
                     "segments candidats chevauchants sans "
                     "autoriser_candidats_chevauchants=true")

    # -- glouton déterministe ---------------------------------------------
    motifs = {motif: 0 for motif in MOTIFS_ECART}
    details_ecartes = []

    def ecarter(seg: dict, motif: str) -> None:
        motifs[motif] += 1
        details_ecartes.append({"segment_id": seg["segment_id"],
                                 "motif": motif})

    eligibles = []
    for seg in segments:
        if not duree_min <= seg["duree"] <= duree_max:
            ecarter(seg, "duree_hors_bornes")
        elif seg["score_pondere"] <= 0:
            ecarter(seg, "score_pondere_nul")
        else:
            eligibles.append(seg)
    eligibles.sort(key=lambda s: (-s["densite"], -s["score_pondere"],
                                   s["debut"], s["fin"], s["segment_id"]))
    for rang, seg in enumerate(eligibles, start=1):
        seg["rang_densite"] = rang

    retenus: list = []
    duree_retenue = Fraction(0)
    for seg in eligibles:
        if len(retenus) >= nombre_max:
            ecarter(seg, "limite_nombre_moments")
            continue
        if any(seg["debut"] < r["fin"] and r["debut"] < seg["fin"]
               for r in retenus):
            ecarter(seg, "chevauchement_avec_selection")
            continue
        if any(not (seg["fin"] + ecart_min <= r["debut"]
                    or r["fin"] + ecart_min <= seg["debut"])
               for r in retenus):
            ecarter(seg, "ecart_minimal_insuffisant")
            continue
        if duree_retenue + seg["duree"] > cible:
            ecarter(seg, "depasse_duree_restante")
            continue
        retenus.append(seg)
        duree_retenue += seg["duree"]

    # -- sortie proposition seulement --------------------------------------
    if ordre == "chronologique":
        ordonnes = sorted(retenus, key=lambda s: (s["debut"], s["fin"],
                                                   s["segment_id"]))
    else:
        ordonnes = sorted(retenus, key=lambda s: (-s["score_pondere"],
                                                   s["debut"], s["fin"],
                                                   s["segment_id"]))
    moments = []
    for seg in ordonnes:
        fortes = sorted(
            (d for d in DIMENSIONS
             if seg["scores"].get(d, 0) >= SEUIL_DIMENSION_FORTE),
            key=lambda d: (-seg["scores"][d], d))[:2]
        raisons = [f"{d}_eleve_declare" for d in fortes]
        raisons += [f"signal_{s}_declare" for s in SIGNAUX
                    if s in seg["signaux"]]
        if not raisons:
            raisons = ["score_pondere_declare"]
        moment = {
            "segment_id": seg["segment_id"],
            "debut": _temps_json(seg["debut"]),
            "fin": _temps_json(seg["fin"]),
            "duree": _temps_json(seg["duree"]),
            "scores_declares": dict(seg["scores"]),
            "signaux_declares": [s for s in SIGNAUX if s in seg["signaux"]],
            "score_pondere": _fraction_json(seg["score_pondere"]),
            "densite_score_par_seconde": _fraction_json(seg["densite"]),
            "rang_densite": seg["rang_densite"],
            "raisons": raisons[:MAX_RAISONS],
        }
        if seg["label"] is not None:
            moment["label"] = seg["label"]
        moments.append(moment)

    details_ecartes.sort(key=lambda d: d["segment_id"])
    avertissements = []
    if chevauche:
        avertissements.append("candidats_chevauchants_declares")
    if motifs["duree_hors_bornes"] or motifs["score_pondere_nul"]:
        avertissements.append("segments_ineligibles_ecartes")
    cible_atteinte = duree_retenue == cible
    if not cible_atteinte:
        avertissements.append("cible_non_atteinte_par_algorithme_glouton")

    return {
        "statut": "proposition",
        "confiance": "declare_non_verifie",
        "asset_id": asset_id,
        "profil": profil,
        "ordre_sortie": ordre,
        "algorithme": "glouton_densite_score_exact",
        "duree_cible": _temps_json(cible),
        "duree_totale_selectionnee": _temps_json(duree_retenue),
        "ecart_cible": _temps_json(cible - duree_retenue),
        "cible_atteinte": cible_atteinte,
        "note_cible": (
            "cible atteinte exactement" if cible_atteinte else
            "cible non atteinte par l'algorithme glouton ; durée "
            "réellement sélectionnée ci-dessus, aucune impossibilité "
            "globale n'est prouvée et aucun contenu n'est inventé"),
        "nombre_moments": len(moments),
        "score_total_pondere": _fraction_json(
            sum((s["score_pondere"] for s in retenus), Fraction(0))),
        "moments": moments,
        "ecartes": {
            "total": sum(motifs.values()),
            "par_motif": motifs,
            "details": details_ecartes[:MAX_DETAILS_ECARTES],
            "details_total": len(details_ecartes),
            "details_tronques": len(details_ecartes) > MAX_DETAILS_ECARTES,
        },
        "avertissements": avertissements[:MAX_AVERTISSEMENTS],
        "manifeste": {
            "type": "manifeste_proposition_non_rendu",
            "rendu": False,
            "timeline_modifiee": False,
            "application_automatique": False,
            "publication": False,
            "suppression_automatique": False,
            "exige_avant_insertion": ["plan_exact", "apercu",
                                       "approbation_humaine"],
        },
    }
