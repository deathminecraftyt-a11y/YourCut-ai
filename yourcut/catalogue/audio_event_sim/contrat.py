"""Contrat declaratif d'evenements audio deja detectes (prototype logique pure).

YourCut AI by Quantum -- zone catalogue ``audio_event_sim``.

Ce module ne lit aucun fichier, n'analyse aucun audio et ne detecte rien.
Il recoit de l'hote des candidats d'evenements *declares* (simules ou
declares par un futur moteur separe), les valide de facon fail-closed,
applique une demande fermee de l'IA (filtres, fusion explicite,
politique de chevauchements) et rend une *proposition* de revue :
evenements retenus tries, compteurs, couverture exacte, marqueurs
proposes jamais appliques, apercu de manifeste non rendu.

Aucune emotion, aucune identite, aucune transcription, aucun chemin,
aucune coupe ni suppression automatique. La confiance est toujours
« declaree non verifiee ». Toute insertion future exige un plan exact,
un apercu et une approbation humaine (hors de ce prototype).

Tous les temps et confiances sont des rationnels exacts canoniques
``{"num": int, "den": int}`` (den > 0, fraction reduite, zero = 0/1).
Les flottants et les booleens deguises en entiers sont refuses.
"""

from __future__ import annotations

import re
from fractions import Fraction
from math import gcd

# --- Vocabulaire ferme -------------------------------------------------------

TYPES_EVENEMENTS = (
    "applaudissements",
    "rires_collectifs",
    "musique",
    "parole",
    "silence",
    "alarme_sonnerie_declaree",
)
ORIGINES = ("simulee", "declaree")
POLITIQUES_CHEVAUCHEMENT = ("signaler", "refuser", "resoudre_confiance")
MOTIFS_FILTRE = (
    "type_non_inclus",
    "confiance_insuffisante",
    "duree_trop_courte",
    "duree_trop_longue",
)

# --- Bornes anti-abus --------------------------------------------------------

MAX_CANDIDATS = 500
MAX_DUREE_ASSET = Fraction(86_400)  # 24 h en secondes
MAX_ECART_FUSION = Fraction(86_400)
MAX_NUM = 1_000_000_000
MAX_DEN = 1_000_000
MAX_PAIRES_RETOURNEES = 100
MAX_EXEMPLES_AVERTISSEMENT = 20
MAX_IDS_ECARTES_RETOURNES = 100

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_LICENCE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+-]{0,63}$")

_CHAMPS_INTERDITS = frozenset(
    {
        "chemin", "path", "fichier", "file", "url", "uri",
        "identite", "identity", "personne", "person", "locuteur",
        "speaker", "emotion", "transcription", "transcript", "texte",
        "text", "paroles", "lyrics", "supprimer", "delete", "coupe",
        "cut", "secret", "token", "cle", "key", "mot_de_passe",
        "password",
    }
)

_CHAMPS_HOTE = frozenset({"asset_id", "duree", "candidats", "modele"})
_CHAMPS_CANDIDAT = frozenset(
    {"id", "type", "debut", "fin", "confiance", "origine"}
)
_CHAMPS_MODELE = frozenset(
    {"identifiant", "version", "sha256", "licence_code", "licence_poids"}
)
_CHAMPS_DEMANDE = frozenset(
    {
        "types_inclus",
        "confiance_minimale",
        "duree_min_par_evenement",
        "duree_max_par_evenement",
        "politique_chevauchements",
        "fusion",
        "limite_resultats",
    }
)
_CHAMPS_FUSION = frozenset({"ecart_max"})


class RefusContrat(ValueError):
    """Refus nomme, fail-closed : aucun resultat partiel n'est produit."""

    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


def _refus(code: str, message: str, **details) -> RefusContrat:
    return RefusContrat(code, message, details)


# --- Validation structurelle -------------------------------------------------


def _verifier_champs(objet, champs_attendus, contexte: str) -> None:
    if type(objet) is not dict:
        raise _refus(
            f"{contexte}_type_invalide",
            f"{contexte} doit etre un objet (dict), recu {type(objet).__name__}.",
        )
    for cle in objet:
        if type(cle) is not str:
            raise _refus(
                f"{contexte}_cle_invalide",
                f"{contexte} : cle non textuelle refusee.",
            )
        if len(cle) > 64:
            # Ne jamais re-emettre une cle demesuree dans l'erreur.
            raise _refus(
                "champ_trop_long",
                f"{contexte} : nom de champ de plus de 64 caracteres refuse.",
                contexte=contexte,
            )
        if cle in _CHAMPS_INTERDITS:
            raise _refus(
                "champ_interdit",
                f"{contexte} : champ interdit {cle!r} "
                "(chemin/identite/emotion/transcription/secret/action).",
                champ=cle,
                contexte=contexte,
            )
        if cle not in champs_attendus:
            raise _refus(
                "champ_inconnu",
                f"{contexte} : champ inconnu {cle!r}.",
                champ=cle,
                contexte=contexte,
            )
    manquants = sorted(champs_attendus - set(objet))
    if manquants:
        raise _refus(
            "champ_manquant",
            f"{contexte} : champs manquants {manquants}.",
            champs=manquants,
            contexte=contexte,
        )


def _rationnel(valeur, contexte: str) -> Fraction:
    """Rationnel exact canonique ; flottants/booleens/non reduits refuses."""
    _verifier_champs(valeur, frozenset({"num", "den"}), contexte)
    num, den = valeur["num"], valeur["den"]
    if type(num) is not int or type(den) is not int:
        raise _refus(
            f"{contexte}_non_entier",
            f"{contexte} : num/den doivent etre des entiers exacts "
            "(flottant ou booleen refuse).",
        )
    if den <= 0:
        raise _refus(
            f"{contexte}_denominateur_invalide",
            f"{contexte} : den doit etre > 0.",
        )
    if abs(num) > MAX_NUM or den > MAX_DEN:
        raise _refus(
            f"{contexte}_hors_bornes",
            f"{contexte} : |num| <= {MAX_NUM} et den <= {MAX_DEN} exiges.",
        )
    if num == 0:
        if den != 1:
            raise _refus(
                f"{contexte}_non_canonique",
                f"{contexte} : zero doit s'ecrire 0/1.",
            )
    elif gcd(abs(num), den) != 1:
        raise _refus(
            f"{contexte}_non_canonique",
            f"{contexte} : fraction non reduite refusee (forme canonique exigee).",
        )
    return Fraction(num, den)


def _id_opaque(valeur, contexte: str) -> str:
    if type(valeur) is not str or not _ID_RE.match(valeur):
        raise _refus(
            f"{contexte}_invalide",
            f"{contexte} : identifiant opaque [A-Za-z0-9_-]{{1,64}} exige "
            "(aucun chemin, aucun separateur).",
        )
    return valeur


def _rat(frac: Fraction) -> dict:
    return {"num": frac.numerator, "den": frac.denominator}


# --- Validation hote ---------------------------------------------------------


def _valider_modele(modele):
    if modele is None:
        return None
    _verifier_champs(modele, _CHAMPS_MODELE, "modele")
    identifiant = _id_opaque(modele["identifiant"], "modele_identifiant")
    version = modele["version"]
    if type(version) is not str or not _VERSION_RE.match(version):
        raise _refus("modele_version_invalide", "modele.version invalide.")
    sha = modele["sha256"]
    if type(sha) is not str or not _SHA256_RE.match(sha):
        raise _refus(
            "modele_sha256_invalide",
            "modele.sha256 : 64 caracteres hexadecimaux minuscules exiges.",
        )
    for champ in ("licence_code", "licence_poids"):
        valeur = modele[champ]
        if type(valeur) is not str or not _LICENCE_RE.match(valeur):
            raise _refus(
                f"modele_{champ}_invalide",
                f"modele.{champ} : identifiant de licence type SPDX "
                "(ASCII, sans espace ni chemin) exige.",
            )
    return {
        "identifiant": identifiant,
        "version": version,
        "sha256": sha,
        "licence_code": modele["licence_code"],
        "licence_poids": modele["licence_poids"],
        "statut": "declare_non_verifie",
    }


def _valider_hote(hote):
    _verifier_champs(hote, _CHAMPS_HOTE, "hote")
    asset_id = _id_opaque(hote["asset_id"], "asset_id")
    duree = _rationnel(hote["duree"], "duree")
    if duree <= 0 or duree > MAX_DUREE_ASSET:
        raise _refus(
            "duree_hors_bornes",
            "duree : strictement positive et <= 86400 s exigee.",
        )
    modele = _valider_modele(hote["modele"])

    candidats_bruts = hote["candidats"]
    if type(candidats_bruts) is not list:
        raise _refus(
            "candidats_type_invalide", "candidats doit etre une liste."
        )
    if len(candidats_bruts) > MAX_CANDIDATS:
        raise _refus(
            "trop_de_candidats",
            f"candidats : {MAX_CANDIDATS} maximum.",
            total=len(candidats_bruts),
        )

    candidats = []
    ids_vus = set()
    signatures_vues = set()
    for index, brut in enumerate(candidats_bruts):
        contexte = f"candidat[{index}]"
        _verifier_champs(brut, _CHAMPS_CANDIDAT, contexte)
        cid = _id_opaque(brut["id"], f"{contexte}_id")
        if cid in ids_vus:
            raise _refus(
                "candidat_id_duplique",
                f"{contexte} : id {cid!r} duplique.",
                id=cid,
            )
        ids_vus.add(cid)
        type_ev = brut["type"]
        if type(type_ev) is not str or type_ev not in TYPES_EVENEMENTS:
            raise _refus(
                "candidat_type_ferme_invalide",
                f"{contexte} : type hors vocabulaire ferme {TYPES_EVENEMENTS}.",
                id=cid,
            )
        origine = brut["origine"]
        if type(origine) is not str or origine not in ORIGINES:
            raise _refus(
                "candidat_origine_invalide",
                f"{contexte} : origine 'simulee' ou 'declaree' explicite exigee.",
                id=cid,
            )
        debut = _rationnel(brut["debut"], f"{contexte}_debut")
        fin = _rationnel(brut["fin"], f"{contexte}_fin")
        confiance = _rationnel(brut["confiance"], f"{contexte}_confiance")
        if confiance < 0 or confiance > 1:
            raise _refus(
                "confiance_hors_bornes",
                f"{contexte} : confiance dans [0, 1] exigee.",
                id=cid,
            )
        if debut < 0 or fin > duree:
            raise _refus(
                "evenement_hors_duree",
                f"{contexte} : [debut, fin] doit tenir dans [0, duree].",
                id=cid,
            )
        if fin <= debut:
            raise _refus(
                "evenement_inverse_ou_vide",
                f"{contexte} : fin strictement superieure a debut exigee.",
                id=cid,
            )
        signature = (type_ev, debut, fin, confiance, origine)
        if signature in signatures_vues:
            raise _refus(
                "candidat_doublon_exact",
                f"{contexte} : doublon exact (type/debut/fin/confiance/origine).",
                id=cid,
            )
        signatures_vues.add(signature)
        candidats.append(
            {
                "id": cid,
                "type": type_ev,
                "debut": debut,
                "fin": fin,
                "confiance": confiance,
                "origine": origine,
            }
        )
    return asset_id, duree, modele, candidats


# --- Validation demande IA ---------------------------------------------------


def _valider_demande(demande):
    _verifier_champs(demande, _CHAMPS_DEMANDE, "demande")

    types = demande["types_inclus"]
    if type(types) is not list or not types:
        raise _refus(
            "types_inclus_invalides",
            "types_inclus : liste non vide de types fermes exigee.",
        )
    if len(types) > len(TYPES_EVENEMENTS):
        raise _refus("types_inclus_trop_nombreux", "types_inclus trop longue.")
    for t in types:
        if type(t) is not str or t not in TYPES_EVENEMENTS:
            raise _refus(
                "types_inclus_ferme_invalide",
                "types_inclus : valeur hors vocabulaire ferme refusee.",
            )
    if len(set(types)) != len(types):
        raise _refus("types_inclus_dupliques", "types_inclus : doublon refuse.")

    confiance_min = _rationnel(
        demande["confiance_minimale"], "confiance_minimale"
    )
    if confiance_min < 0 or confiance_min > 1:
        raise _refus(
            "confiance_minimale_hors_bornes",
            "confiance_minimale dans [0, 1] exigee.",
        )
    duree_min = _rationnel(
        demande["duree_min_par_evenement"], "duree_min_par_evenement"
    )
    duree_max = _rationnel(
        demande["duree_max_par_evenement"], "duree_max_par_evenement"
    )
    if duree_min < 0 or duree_max <= 0 or duree_min > duree_max:
        raise _refus(
            "durees_par_evenement_incoherentes",
            "Exige 0 <= duree_min <= duree_max et duree_max > 0.",
        )
    if duree_max > MAX_DUREE_ASSET:
        raise _refus(
            "duree_max_hors_bornes", "duree_max_par_evenement <= 86400 s."
        )

    politique = demande["politique_chevauchements"]
    if type(politique) is not str or politique not in POLITIQUES_CHEVAUCHEMENT:
        raise _refus(
            "politique_chevauchements_invalide",
            f"politique_chevauchements dans {POLITIQUES_CHEVAUCHEMENT} exigee.",
        )

    fusion = demande["fusion"]
    ecart_max = None
    if fusion is not None:
        _verifier_champs(fusion, _CHAMPS_FUSION, "fusion")
        ecart_max = _rationnel(fusion["ecart_max"], "fusion_ecart_max")
        if ecart_max < 0 or ecart_max > MAX_ECART_FUSION:
            raise _refus(
                "fusion_ecart_max_hors_bornes",
                "fusion.ecart_max dans [0, 86400] s exige.",
            )

    limite = demande["limite_resultats"]
    if type(limite) is not int or not (1 <= limite <= MAX_CANDIDATS):
        raise _refus(
            "limite_resultats_invalide",
            f"limite_resultats : entier dans [1, {MAX_CANDIDATS}] exige "
            "(booleen refuse).",
        )

    return {
        "types_inclus": list(types),
        "confiance_minimale": confiance_min,
        "duree_min": duree_min,
        "duree_max": duree_max,
        "politique": politique,
        "ecart_max_fusion": ecart_max,
        "limite": limite,
    }


# --- Traitement deterministe -------------------------------------------------


def _cle_tri(ev):
    return (ev["debut"], ev["fin"], ev["type"], ev["id"])


def _filtrer(candidats, demande):
    """Chaque candidat filtre compte une fois, premier motif dans l'ordre
    documente : type, confiance, duree trop courte, duree trop longue."""
    compteurs = {motif: 0 for motif in MOTIFS_FILTRE}
    retenus = []
    types = set(demande["types_inclus"])
    for cand in candidats:
        duree_ev = cand["fin"] - cand["debut"]
        if cand["type"] not in types:
            compteurs["type_non_inclus"] += 1
        elif cand["confiance"] < demande["confiance_minimale"]:
            compteurs["confiance_insuffisante"] += 1
        elif duree_ev < demande["duree_min"]:
            compteurs["duree_trop_courte"] += 1
        elif duree_ev > demande["duree_max"]:
            compteurs["duree_trop_longue"] += 1
        else:
            retenus.append(
                {
                    "id": cand["id"],
                    "type": cand["type"],
                    "debut": cand["debut"],
                    "fin": cand["fin"],
                    "confiance": cand["confiance"],
                    "origines": [cand["origine"]],
                    "sources": [cand["id"]],
                }
            )
    return retenus, compteurs


def _fusionner(evenements, ecart_max):
    """Fusion transitive, meme type seulement, ecart <= ecart_max.

    Confiance fusionnee = minimum des sources (conservateur, exact).
    Les ids fusionnes portent un ':' impossible dans un id candidat,
    donc aucune collision avec un evenement non fusionne.
    """
    par_type = {}
    for ev in evenements:
        par_type.setdefault(ev["type"], []).append(ev)
    groupes = []
    for type_ev in sorted(par_type):
        tries = sorted(par_type[type_ev], key=_cle_tri)
        courant = [tries[0]]
        fin_courante = tries[0]["fin"]
        for ev in tries[1:]:
            if ev["debut"] - fin_courante <= ecart_max:
                courant.append(ev)
                fin_courante = max(fin_courante, ev["fin"])
            else:
                groupes.append(courant)
                courant = [ev]
                fin_courante = ev["fin"]
        groupes.append(courant)

    resultat = []
    nb_groupes_fusion = 0
    nb_sources_absorbees = 0
    # Numerotation deterministe independante de l'ordre d'entree.
    groupes_tries = sorted(
        groupes,
        key=lambda g: (
            min(e["debut"] for e in g),
            max(e["fin"] for e in g),
            g[0]["type"],
            sorted(e["id"] for e in g)[0],
        ),
    )
    for groupe in groupes_tries:
        if len(groupe) == 1:
            resultat.append(groupe[0])
            continue
        nb_groupes_fusion += 1
        nb_sources_absorbees += len(groupe) - 1
        resultat.append(
            {
                "id": f"fusion:{nb_groupes_fusion}",
                "type": groupe[0]["type"],
                "debut": min(e["debut"] for e in groupe),
                "fin": max(e["fin"] for e in groupe),
                "confiance": min(e["confiance"] for e in groupe),
                "origines": sorted({o for e in groupe for o in e["origines"]}),
                "sources": sorted(e["id"] for e in groupe),
            }
        )
    return resultat, nb_groupes_fusion, nb_sources_absorbees


def _paires_chevauchement(evenements):
    """Paires (a, b, debut, fin) triees ; bornes qui se touchent != chevauchement."""
    tries = sorted(evenements, key=_cle_tri)
    paires = []
    for i, a in enumerate(tries):
        for b in tries[i + 1 :]:
            if b["debut"] >= a["fin"]:
                break
            debut = max(a["debut"], b["debut"])
            fin = min(a["fin"], b["fin"])
            if debut < fin:
                paires.append((a["id"], b["id"], debut, fin))
    paires.sort(key=lambda p: (p[2], p[3], p[0], p[1]))
    return paires


def _resoudre_confiance(evenements):
    """Glouton deterministe : confiance decroissante, puis debut/fin/type/id.
    Les ecartes sont listes, jamais perdus en silence. Pas d'optimalite
    de couverture revendiquee."""
    ordre = sorted(
        evenements,
        key=lambda e: (-e["confiance"], e["debut"], e["fin"], e["type"], e["id"]),
    )
    acceptes, ecartes = [], []
    for ev in ordre:
        if any(
            ev["debut"] < a["fin"] and a["debut"] < ev["fin"] for a in acceptes
        ):
            ecartes.append(ev)
        else:
            acceptes.append(ev)
    return acceptes, ecartes


def _duree_union(intervalles) -> Fraction:
    if not intervalles:
        return Fraction(0)
    tries = sorted(intervalles)
    total = Fraction(0)
    debut, fin = tries[0]
    for d, f in tries[1:]:
        if d <= fin:
            fin = max(fin, f)
        else:
            total += fin - debut
            debut, fin = d, f
    return total + (fin - debut)


def _evenement_sortie(ev):
    return {
        "id": ev["id"],
        "type": ev["type"],
        "debut": _rat(ev["debut"]),
        "fin": _rat(ev["fin"]),
        "duree": _rat(ev["fin"] - ev["debut"]),
        "confiance": _rat(ev["confiance"]),
        "confiance_statut": "declaree_non_verifiee",
        "origines": list(ev["origines"]),
        "sources": list(ev["sources"]),
    }


# --- Point d'entree ----------------------------------------------------------


def proposer_evenements_audio(hote, demande) -> dict:
    """Valide, filtre, fusionne si demande, traite les chevauchements
    selon la politique fermee, et rend une proposition non appliquee.

    Leve RefusContrat (code nomme) sans aucun resultat partiel si
    l'entree viole le contrat. Ne mute ni ``hote`` ni ``demande``.
    Deterministe et idempotent, independant de l'ordre des candidats.
    """
    asset_id, duree, modele, candidats = _valider_hote(hote)
    dem = _valider_demande(demande)

    retenus, compteurs_filtre = _filtrer(candidats, dem)

    nb_groupes_fusion = 0
    nb_sources_absorbees = 0
    if dem["ecart_max_fusion"] is not None and retenus:
        retenus, nb_groupes_fusion, nb_sources_absorbees = _fusionner(
            retenus, dem["ecart_max_fusion"]
        )

    paires = _paires_chevauchement(retenus)
    ecartes = []
    if paires and dem["politique"] == "refuser":
        raise _refus(
            "chevauchement_refuse",
            "Politique 'refuser' : chevauchements presents, aucun resultat partiel.",
            total_paires=len(paires),
        )
    if dem["politique"] == "resoudre_confiance" and retenus:
        retenus, ecartes = _resoudre_confiance(retenus)
        paires_apres = _paires_chevauchement(retenus)
        assert not paires_apres  # invariant interne, jamais une entree utilisateur

    retenus_tries = sorted(retenus, key=_cle_tri)
    total_retenus = len(retenus_tries)
    retournes = retenus_tries[: dem["limite"]]
    omis = total_retenus - len(retournes)

    # Couverture exacte sur l'ensemble retenu complet, avant troncature
    # d'affichage (documente) : la troncature ne fausse pas les totaux.
    couverture_par_type = {}
    for type_ev in dem["types_inclus"]:
        du_type = [e for e in retenus_tries if e["type"] == type_ev]
        union = _duree_union([(e["debut"], e["fin"]) for e in du_type])
        couverture_par_type[type_ev] = {
            "nombre": len(du_type),
            "duree_union": _rat(union),
            "ratio": _rat(union / duree),
        }
    union_totale = _duree_union(
        [(e["debut"], e["fin"]) for e in retenus_tries]
    )

    avertissements = []

    def avertir(code, total, exemples):
        if total:
            avertissements.append(
                {
                    "code": code,
                    "total": total,
                    "exemples": exemples[:MAX_EXEMPLES_AVERTISSEMENT],
                    "tronque": total > MAX_EXEMPLES_AVERTISSEMENT,
                }
            )

    if dem["politique"] == "signaler":
        avertir(
            "chevauchements_signales",
            len(paires),
            [f"{a}|{b}" for a, b, _, _ in paires[:MAX_EXEMPLES_AVERTISSEMENT]],
        )
    if ecartes:
        avertir(
            "evenements_ecartes_chevauchement",
            len(ecartes),
            sorted(e["id"] for e in ecartes),
        )
    depassent = [
        e["id"]
        for e in retenus_tries
        if len(e["sources"]) > 1
        and (e["fin"] - e["debut"]) > dem["duree_max"]
    ]
    avertir("fusion_depasse_duree_max", len(depassent), sorted(depassent))
    nulles = [e["id"] for e in retenus_tries if e["confiance"] == 0]
    avertir("confiance_nulle_retenue", len(nulles), sorted(nulles))
    if omis:
        avertir("resultats_tronques", omis, [e["id"] for e in retenus_tries[dem["limite"]:]])
    declarees = [c["id"] for c in candidats if c["origine"] == "declaree"]
    if declarees and modele is None:
        avertir("origine_declaree_sans_modele", len(declarees), sorted(declarees))
    if modele is not None and not declarees:
        avertir("modele_reference_sans_origine_declaree", 1, [modele["identifiant"]])
    avertissements.sort(key=lambda a: a["code"])

    paires_retournees = paires[:MAX_PAIRES_RETOURNEES]
    ids_ecartes = sorted(e["id"] for e in ecartes)

    marqueurs = [
        {
            "evenement_id": e["id"],
            "position": _rat(e["debut"]),
            "type": e["type"],
            "libelle": f"revue:{e['type']}",
            "applique": False,
        }
        for e in retournes
    ]

    recommandations = ["verifier_evenements_retenus"]
    if paires and dem["politique"] == "signaler":
        recommandations.append("arbitrer_chevauchements_signales")
    if ecartes:
        recommandations.append("verifier_evenements_ecartes")
    if omis:
        recommandations.append("augmenter_limite_ou_affiner_demande")
    recommandations.append("approbation_humaine_requise_avant_insertion")

    return {
        "statut": "proposition_non_appliquee",
        "asset_id": asset_id,
        "duree": _rat(duree),
        "confiance_statut": "declaree_non_verifiee",
        "modele": modele,
        "politique_chevauchements": dem["politique"],
        "fusion_demandee": dem["ecart_max_fusion"] is not None,
        "evenements": [_evenement_sortie(e) for e in retournes],
        "compteurs": {
            "candidats_recus": len(candidats),
            "filtres_par_motif": compteurs_filtre,
            "groupes_fusion": nb_groupes_fusion,
            "sources_absorbees_par_fusion": nb_sources_absorbees,
            "ecartes_chevauchement": len(ecartes),
            "retenus_avant_troncature": total_retenus,
            "retournes": len(retournes),
            "omis_troncature": omis,
        },
        "chevauchements": {
            "total_paires": len(paires),
            "paires": [
                {
                    "a": a,
                    "b": b,
                    "debut": _rat(d),
                    "fin": _rat(f),
                    "duree": _rat(f - d),
                }
                for a, b, d, f in paires_retournees
            ],
            "tronque": len(paires) > MAX_PAIRES_RETOURNEES,
        },
        "ids_ecartes_chevauchement": {
            "total": len(ids_ecartes),
            "ids": ids_ecartes[:MAX_IDS_ECARTES_RETOURNES],
            "tronque": len(ids_ecartes) > MAX_IDS_ECARTES_RETOURNES,
        },
        "couverture_par_type": couverture_par_type,
        "couverture_totale": {
            "duree_union": _rat(union_totale),
            "ratio": _rat(union_totale / duree),
        },
        "avertissements": avertissements,
        "marqueurs_proposes": marqueurs,
        "manifeste_apercu": {
            "rendu": False,
            "applique": False,
            "total_lignes": total_retenus,
            "lignes": [
                f"{e['id']} {e['type']} "
                f"[{e['debut'].numerator}/{e['debut'].denominator}, "
                f"{e['fin'].numerator}/{e['fin'].denominator})"
                for e in retournes
            ],
            "tronque": omis > 0,
        },
        "recommandations_revue": recommandations,
        "insertion_future": {
            "autorisee": False,
            "exige": ["plan_exact", "apercu", "approbation_humaine"],
        },
        "suppression_automatique": False,
    }
