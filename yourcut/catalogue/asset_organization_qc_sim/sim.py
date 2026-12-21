"""Prototype pur « contrat QC organisation assets IA ».

YourCut AI by Quantum — simulation mémoire seulement, aucun branchement
produit, aucun MCP. L'entrée est une description **déclarative** d'assets
déjà décrits par l'hôte : id opaque, ``kind``, nom déclaré, catégorie
(ou ``None``), licence déclarée (ou ``None``), étiquettes. Ce prototype
ne lit aucun fichier, ne vérifie ni l'existence ni le contenu d'un média,
et ne renomme, ne déplace et ne supprime **rien** : la sortie est un
rapport QC et une proposition de revue humaine, ``appliquee`` toujours
``False``.

Contrat fail-closed :

- ensembles fermés : ``kind``, catégorie, licence et étiquettes viennent
  de vocabulaires fermés ; toute autre valeur est refusée, jamais devinée ;
- champs inconnus, champs de chemin et champs d'action automatique
  refusés sous des codes nommés distincts, à tous les niveaux ;
- booléens déguisés et sous-classes refusés (types exacts exigés :
  ``True`` n'est pas un entier de limite, ``1`` n'est pas une chaîne) ;
  limites entières strictes et bornées ;
- ids opaques bornés et uniques ; étiquettes bornées et sans doublon ;
- nom déclaré borné, jamais un chemin, **jamais échoé** : ni dans les
  erreurs (code seul), ni dans la sortie (les groupes de doublons ne
  portent que des ids) ;
- calculs déterministes : compteurs par catégorie/licence/kind/
  étiquette, assets sans catégorie/licence, groupes de noms déclarés
  dupliqués après normalisation (NFKC + casefold + espaces réduits),
  verdict calculé, avertissements et propositions bornés avec
  troncatures signalées et totaux réels ;
- entrée jamais mutée, résultat identique à entrée égale, insensible à
  l'ordre des assets et des étiquettes.

Limites assumées : la normalisation ne détecte pas les homoglyphes
(ex. « а » cyrillique vs « a » latin) ni les différences d'accents ;
les caractères de format Unicode (ZWSP, ZWJ, contrôles bidi…) sont
refusés dans le nom déclaré, ce qui exclut certains noms à emoji
composés — choix fail-closed documenté.
Contrat : ``docs/catalogue/asset-organization-qc-sim.md``.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

MAX_ASSETS = 5000
MAX_NOM = 80
MAX_ETIQUETTES = 8
LIMITE_LISTE_DEFAUT = 50
LIMITE_LISTE_MAX = 200

_ASSET_ID_RE = re.compile(r"asset_[a-z0-9][a-z0-9_-]{1,62}[a-z0-9]")

KINDS = ("video", "audio", "image", "graphique", "sous_titre", "police")
CATEGORIES = (
    "rush", "b_roll", "musique", "voix", "effet_sonore", "graphique",
    "titre", "sous_titre", "miniature", "reference", "archive",
)
LICENCES = (
    "cc0", "domaine_public", "cc_by", "cc_by_sa", "libre",
    "sous_licence", "proprietaire", "usage_interne", "inconnue",
)
ETIQUETTES = (
    "hero", "valide", "brouillon", "final", "temporaire",
    "a_verifier", "client", "interne", "externe", "prioritaire",
)
VERDICTS = ("conforme", "a_revoir", "non_conforme")

# Cohérence déclarée kind -> catégories plausibles. Une incohérence est
# un avertissement de revue, pas un refus : la déclaration peut être
# volontaire, l'hôte tranche.
_CATEGORIES_PAR_KIND = {
    "video": frozenset({"rush", "b_roll", "reference", "archive"}),
    "audio": frozenset({"musique", "voix", "effet_sonore", "reference",
                        "archive"}),
    "image": frozenset({"miniature", "reference", "archive", "b_roll"}),
    "graphique": frozenset({"graphique", "titre", "miniature",
                            "reference", "archive"}),
    "sous_titre": frozenset({"sous_titre", "reference", "archive"}),
    "police": frozenset({"titre", "graphique", "reference", "archive"}),
}

_CHAMPS_PAYLOAD = frozenset({"assets", "limite_liste"})
_CHAMPS_ASSET = frozenset({
    "asset_id", "kind", "nom_declare", "categorie", "licence",
    "etiquettes",
})
_CHAMPS_CHEMIN = frozenset({
    "path", "filepath", "file_path", "chemin", "source", "source_path",
    "url", "uri", "filename", "file_name", "nom_fichier", "dossier",
    "repertoire", "directory", "folder", "location", "emplacement",
    "destination", "cible",
})
_CHAMPS_ACTION = frozenset({
    "renommer", "rename", "deplacer", "move", "supprimer", "delete",
    "remove", "effacer", "appliquer", "apply", "action",
    "action_automatique", "auto", "automatique", "corriger", "fix",
    "nettoyer", "cleanup", "classer_automatiquement", "organiser",
})


class RefusOrganisation(ValueError):
    """Refus fail-closed nommé. Le message est le code seul : aucune
    valeur d'entrée (nom, clé inconnue, id) n'est jamais échoée."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _refus(code: str) -> RefusOrganisation:
    return RefusOrganisation(code)


def _verifier_champs(obj: dict, autorises: frozenset) -> None:
    for cle in obj:
        if type(cle) is not str:
            raise _refus("champ_inconnu")
        if cle in _CHAMPS_CHEMIN:
            raise _refus("chemin_interdit")
        if cle in _CHAMPS_ACTION:
            raise _refus("action_automatique_interdite")
        if cle not in autorises:
            raise _refus("champ_inconnu")


def _chaine_fermee(valeur: object, vocabulaire: tuple, code: str) -> str:
    if type(valeur) is not str:
        raise _refus("type_invalide")
    if valeur not in vocabulaire:
        raise _refus(code)
    return valeur


def _normaliser_nom(nom: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", nom).casefold().split())


def _valider_nom(valeur: object) -> str:
    if type(valeur) is not str:
        raise _refus("type_invalide")
    if not 1 <= len(valeur) <= MAX_NOM:
        raise _refus("nom_declare_invalide")
    if valeur != valeur.strip() or valeur in (".", ".."):
        raise _refus("nom_declare_invalide")
    for ch in valeur:
        # Séparateurs de chemin et caractères interdits Windows/URL :
        # un nom déclaré n'est jamais un chemin.
        if ch in '/\\:*?"<>|':
            raise _refus("nom_declare_interdit")
        # Contrôles et caractères de format (ZWSP, ZWJ, bidi…) : refusés
        # pour empêcher les doublons visuellement identiques.
        if unicodedata.category(ch) in ("Cc", "Cf", "Cs"):
            raise _refus("nom_declare_interdit")
    if not _normaliser_nom(valeur):
        raise _refus("nom_declare_invalide")
    return valeur


@dataclass(frozen=True)
class AssetDeclare:
    asset_id: str
    kind: str
    nom_declare: str
    categorie: str | None
    licence: str | None
    etiquettes: tuple


def _parser_asset(brut: object) -> AssetDeclare:
    if type(brut) is not dict:
        raise _refus("type_invalide")
    _verifier_champs(brut, _CHAMPS_ASSET)
    if set(brut) != _CHAMPS_ASSET:
        raise _refus("champ_manquant")

    asset_id = brut["asset_id"]
    if type(asset_id) is not str:
        raise _refus("type_invalide")
    if not _ASSET_ID_RE.fullmatch(asset_id):
        raise _refus("asset_id_invalide")

    kind = _chaine_fermee(brut["kind"], KINDS, "kind_inconnu")
    nom = _valider_nom(brut["nom_declare"])

    categorie = brut["categorie"]
    if categorie is not None:
        categorie = _chaine_fermee(categorie, CATEGORIES,
                                   "categorie_inconnue")
    licence = brut["licence"]
    if licence is not None:
        licence = _chaine_fermee(licence, LICENCES, "licence_inconnue")

    etiquettes = brut["etiquettes"]
    if type(etiquettes) is not list:
        raise _refus("type_invalide")
    if len(etiquettes) > MAX_ETIQUETTES:
        raise _refus("trop_etiquettes")
    vues = []
    for etiquette in etiquettes:
        valeur = _chaine_fermee(etiquette, ETIQUETTES,
                                "etiquette_inconnue")
        if valeur in vues:
            raise _refus("etiquette_dupliquee")
        vues.append(valeur)

    return AssetDeclare(asset_id, kind, nom, categorie, licence,
                        tuple(sorted(vues)))


def _liste_bornee(ids: list, limite: int) -> dict:
    return {
        "asset_ids": ids[:limite],
        "total": len(ids),
        "tronque": len(ids) > limite,
    }


def evaluer_organisation(payload: object) -> dict:
    """Évalue le QC d'organisation. Lève ``RefusOrganisation`` (code
    nommé, sans écho) sur toute entrée hors contrat. Ne mute pas
    ``payload`` et n'applique rien."""
    if type(payload) is not dict:
        raise _refus("type_invalide")
    _verifier_champs(payload, _CHAMPS_PAYLOAD)
    if "assets" not in payload:
        raise _refus("champ_manquant")

    limite = payload.get("limite_liste", LIMITE_LISTE_DEFAUT)
    if type(limite) is not int:
        raise _refus("type_invalide")
    if not 1 <= limite <= LIMITE_LISTE_MAX:
        raise _refus("limite_invalide")

    bruts = payload["assets"]
    if type(bruts) is not list:
        raise _refus("type_invalide")
    if len(bruts) > MAX_ASSETS:
        raise _refus("trop_assets")

    assets = [_parser_asset(brut) for brut in bruts]
    ids = [a.asset_id for a in assets]
    if len(set(ids)) != len(ids):
        raise _refus("asset_id_duplique")
    assets.sort(key=lambda a: a.asset_id)

    par_kind = Counter(a.kind for a in assets)
    par_categorie = Counter(a.categorie for a in assets
                            if a.categorie is not None)
    par_licence = Counter(a.licence for a in assets
                          if a.licence is not None)
    par_etiquette = Counter(e for a in assets for e in a.etiquettes)

    sans_categorie = [a.asset_id for a in assets if a.categorie is None]
    sans_licence = [a.asset_id for a in assets if a.licence is None]
    licence_inconnue = [a.asset_id for a in assets
                        if a.licence == "inconnue"]

    # Doublons de noms déclarés normalisés : ids seulement en sortie.
    par_nom: dict[str, list] = {}
    for a in assets:
        par_nom.setdefault(_normaliser_nom(a.nom_declare), []).append(a)
    groupes = [sorted(membres, key=lambda a: a.asset_id)
               for membres in par_nom.values() if len(membres) > 1]
    groupes.sort(key=lambda membres: membres[0].asset_id)
    ids_doublons = sorted(a.asset_id for membres in groupes
                          for a in membres)

    avertissements = []
    if not assets:
        avertissements.append({"code": "aucun_asset", "asset_id": None})
    for a in assets:
        if a.categorie is None:
            avertissements.append({"code": "sans_categorie",
                                   "asset_id": a.asset_id})
        elif a.categorie not in _CATEGORIES_PAR_KIND[a.kind]:
            avertissements.append(
                {"code": "categorie_kind_incoherente",
                 "asset_id": a.asset_id})
        if a.licence is None:
            avertissements.append({"code": "sans_licence",
                                   "asset_id": a.asset_id})
        elif a.licence == "inconnue":
            avertissements.append({"code": "licence_inconnue",
                                   "asset_id": a.asset_id})
        if not a.etiquettes:
            avertissements.append({"code": "sans_etiquette",
                                   "asset_id": a.asset_id})
        if "a_verifier" in a.etiquettes:
            avertissements.append({"code": "etiquette_a_verifier",
                                   "asset_id": a.asset_id})
    for asset_id in ids_doublons:
        avertissements.append({"code": "nom_declare_duplique",
                               "asset_id": asset_id})
    avertissements.sort(key=lambda x: (x["code"], x["asset_id"] or ""))

    # Proposition de revue seulement : aucun renommage/déplacement/
    # classement proposé avec valeur inventée, rien n'est appliqué.
    propositions = []
    if sans_categorie:
        propositions.append({
            "type": "classer_categorie_a_revoir",
            **_liste_bornee(sans_categorie, limite),
        })
    if sans_licence or licence_inconnue:
        propositions.append({
            "type": "declarer_licence_a_revoir",
            **_liste_bornee(sorted(sans_licence + licence_inconnue),
                            limite),
        })
    if groupes:
        propositions.append({
            "type": "verifier_doublons_nom_a_revoir",
            **_liste_bornee(ids_doublons, limite),
        })
    for proposition in propositions:
        proposition["appliquee"] = False
        proposition["action_automatique"] = False

    if sans_licence or licence_inconnue or groupes:
        verdict = "non_conforme"
    elif avertissements:
        verdict = "a_revoir"
    else:
        verdict = "conforme"

    groupes_sortie = [{
        "asset_ids": [a.asset_id for a in membres][:limite],
        "total_membres": len(membres),
        "tronque": len(membres) > limite,
        "kinds": sorted({a.kind for a in membres}),
    } for membres in groupes[:limite]]

    return {
        "verdict": verdict,
        "total_assets": len(assets),
        "compteurs": {
            "par_kind": {k: par_kind.get(k, 0) for k in KINDS},
            "par_categorie": {
                **{c: par_categorie.get(c, 0) for c in CATEGORIES},
                "sans_categorie": len(sans_categorie),
            },
            "par_licence": {
                **{lic: par_licence.get(lic, 0) for lic in LICENCES},
                "sans_licence": len(sans_licence),
            },
            "par_etiquette": {e: par_etiquette.get(e, 0)
                              for e in ETIQUETTES},
        },
        "sans_categorie": _liste_bornee(sans_categorie, limite),
        "sans_licence": _liste_bornee(sans_licence, limite),
        "licence_inconnue": _liste_bornee(licence_inconnue, limite),
        "doublons_nom_declare": {
            "groupes": groupes_sortie,
            "total_groupes": len(groupes),
            "tronque": len(groupes) > limite,
        },
        "avertissements": avertissements[:limite],
        "total_avertissements": len(avertissements),
        "avertissements_tronques": len(avertissements) > limite,
        "propositions_revue": propositions,
        "appliquee": False,
        "action_automatique": False,
        "recommandation": "revue_humaine_uniquement",
    }


def _demo() -> dict:
    return evaluer_organisation({
        "assets": [
            {"asset_id": "asset_a01", "kind": "video",
             "nom_declare": "Plan ouverture", "categorie": "rush",
             "licence": "proprietaire", "etiquettes": ["hero"]},
            {"asset_id": "asset_a02", "kind": "audio",
             "nom_declare": "plan  OUVERTURE", "categorie": None,
             "licence": None, "etiquettes": []},
            {"asset_id": "asset_a03", "kind": "image",
             "nom_declare": "Miniature finale",
             "categorie": "miniature", "licence": "cc_by",
             "etiquettes": ["final", "valide"]},
        ],
    })


def main() -> None:
    print(json.dumps(_demo(), ensure_ascii=False, indent=2,
                     sort_keys=True))


if __name__ == "__main__":
    main()
