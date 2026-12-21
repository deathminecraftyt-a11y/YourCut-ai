"""Simulation mémoire seule de la migration ``ai_tool`` (porte B, dry-run).

Prototype de l'étape 1 de ``docs/catalogue/plan-ai-tool-96.md`` corrigée
par F3/F4/F6/F8 et G3/G4/G6/G7, à partir du golden nominatif
``yourcut.catalogue.ai_tool_golden96`` (source unique, G6) :

- les 96 lignes non canoniques reçoivent exactement les champs du
  golden (``ai_tool`` = premier appel, ``ai_tools``, catégorie,
  ``ai_tool_calls``, ``alias_incomplet``), ``ai_tool_raw`` verbatim ;
- les 1224 lignes canoniques reçoivent l'enrichissement proposé :
  catégorie ``canonique``, ``ai_tool`` inchangé, ``ai_tool_raw``
  verbatim, ``ai_tools=[ai_tool]``, un appel aux défauts G3d,
  ``alias_incomplet=None`` ;
- diff de matrice simulé sous le rendu gardé G6 (``ai_tools`` joints
  par `` + `` si liste non vide de chaînes, sinon ``ai_tool`` ;
  échappement actuel de ``build_matrix.py`` : ``|`` → ``/``,
  saut de ligne → espace). Le diff est **borné aux 96 cellules
  cibles** ; textuellement, 93 cellules changent et 3 (ids 10, 96,
  107, dont le raw est déjà en forme jointe ``a + b``) rendent le
  même texte avant/après — écart au critère G6 « diff = 96 cellules »
  signalé, pas masqué (voir ``docs/catalogue/ai-tool-migration-sim.md``) ;
- refus fail-closed si les empreintes du corpus (F8/G7) diffèrent,
  si la sélection regex ne correspond pas au golden, si l'état est
  partiellement migré ou si un état migré diverge du golden ;
- rollback depuis les seules lignes migrées (``ai_tool`` restauré
  depuis ``ai_tool_raw``, champs ajoutés retirés, ordre des champs
  d'origine restauré) et idempotence : un second passage sur l'état
  migré conforme est un no-op au diff vide.

**Mémoire seulement** : aucune écriture, aucun JSON source modifié,
aucune matrice régénérée, aucun commit. Le builder v2
(``matrix_builder_v2``) n'est pas le rendu simulé ici : son
échappement réversible et sa colonne ``created_files`` changeraient
le format entier, lot séparé à coordonner.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from yourcut.catalogue.ai_tool_golden96 import (
    CALL_FIELDS, CANONICAL_RE, EXPECTED_HASH_1320, EXPECTED_HASH_96,
    GOLDEN_PATH, build_golden, corpus_hash,
)
from yourcut.catalogue.ai_tool_golden96.golden import DEFAULT_REPORTS_DIR

# Champs ajoutés par la migration, insérés après ``ai_tool``.
CHAMPS_AJOUTES = ("ai_tool_raw", "ai_tools", "ai_tool_category",
                  "ai_tool_calls", "alias_incomplet")
CATEGORIE_CANONIQUE = "canonique"
TOTAL_ATTENDU = 1320


class MigrationRefusee(ValueError):
    """Refus fail-closed de la simulation ; ``code`` stable et nommé."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def appel_canonique(nom: str) -> dict:
    """Appel d'une ligne canonique : défauts G3d, aucun champ inventé."""
    return {
        "name": nom,
        "params": {},
        "param_names": [],
        "required_params": [],
        "free_params": [],
        "interpreted_params": [],
        "residual": None,
        "outputs": [],
        "note": None,
        "relation": None,
    }


def rendre_cellule_outil(ligne: dict) -> str:
    """Rendu gardé G6 de la cellule « outil IA ».

    ``ai_tools`` joints par `` + `` si c'est une liste non vide de
    chaînes, sinon ``ai_tool`` ; échappement actuel conservé sur le
    résultat (``|`` → ``/``, saut de ligne → espace). Une liste vide
    ou fautive ne rend jamais une cellule vide.
    """
    outils = ligne.get("ai_tools")
    if (isinstance(outils, list) and outils
            and all(isinstance(o, str) and o for o in outils)):
        texte = " + ".join(outils)
    else:
        texte = str(ligne.get("ai_tool", ""))
    return texte.replace("|", "/").replace("\n", " ")


def charger_lignes(reports_dir: Path = DEFAULT_REPORTS_DIR) -> List[dict]:
    """Lit les rapports agents en lecture seule, ordre des fichiers."""
    lignes: List[dict] = []
    for path in sorted(Path(reports_dir).glob("agent-*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise MigrationRefusee(
                "forme_rapport", f"{path.name} : liste attendue")
        lignes.extend(copy.deepcopy(data))
    return lignes


def _empreintes(lignes: Sequence[dict], champ: str) -> Tuple[str, str]:
    """Empreintes F8/G7 sur ``champ`` : sélection regex, puis total."""
    paires = [(l["id"], l[champ]) for l in lignes]
    selection = [(i, a) for i, a in paires if not CANONICAL_RE.match(a)]
    return corpus_hash(selection), corpus_hash(paires)


def _valider_structure(lignes: Any, total_attendu: int) -> List[dict]:
    if not isinstance(lignes, list):
        raise MigrationRefusee("forme_corpus", "liste de lignes attendue")
    if len(lignes) != total_attendu:
        raise MigrationRefusee(
            "total_lignes",
            f"{len(lignes)} lignes != {total_attendu} attendues")
    ids = []
    for ligne in lignes:
        if not isinstance(ligne, dict):
            raise MigrationRefusee("forme_ligne", "ligne non-objet")
        if type(ligne.get("id")) is not int:
            raise MigrationRefusee(
                "id_invalide", f"id non entier : {ligne.get('id')!r}")
        if not isinstance(ligne.get("ai_tool"), str) \
                or not ligne["ai_tool"]:
            raise MigrationRefusee(
                "ai_tool_invalide", f"id {ligne['id']} : ai_tool vide")
        ids.append(ligne["id"])
    if sorted(ids) != list(range(1, total_attendu + 1)):
        raise MigrationRefusee(
            "ids_incomplets",
            "ids != 1..%d uniques" % total_attendu)
    return lignes


def _valider_golden(golden: dict) -> Dict[int, dict]:
    entrees = golden.get("entries") if isinstance(golden, dict) else None
    if not isinstance(entrees, list) or not entrees:
        raise MigrationRefusee("golden_vide", "golden sans entrées")
    par_id: Dict[int, dict] = {}
    for entree in entrees:
        for champ in ("id", "ai_tool_raw", "ai_tool", "ai_tools",
                      "ai_tool_category", "ai_tool_calls",
                      "alias_incomplet"):
            if champ not in entree:
                raise MigrationRefusee(
                    "golden_incomplet",
                    f"entrée {entree.get('id')} : champ {champ} absent")
        appels = entree["ai_tool_calls"]
        if not appels or entree["ai_tool"] != appels[0]["name"] \
                or entree["ai_tools"] != [c["name"] for c in appels]:
            raise MigrationRefusee(
                "golden_incoherent",
                f"id {entree['id']} : ai_tool/ai_tools != appels")
        for appel in appels:
            if tuple(appel) != CALL_FIELDS \
                    or not CANONICAL_RE.match(appel["name"]):
                raise MigrationRefusee(
                    "golden_incoherent",
                    f"id {entree['id']} : appel hors schéma F3+G3")
        if entree["id"] in par_id:
            raise MigrationRefusee(
                "golden_incoherent", f"id {entree['id']} dupliqué")
        par_id[entree["id"]] = entree
    return par_id


def _golden_reel() -> dict:
    """Golden généré, comparé au fichier versionné (source unique G6)."""
    golden = build_golden()
    sur_disque = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    if sur_disque != golden:
        raise MigrationRefusee(
            "golden_perime",
            "golden96.json versionné != génération : régénérer/relire")
    return golden


def _inserer_apres_ai_tool(ligne: dict, ajouts: Dict[str, Any]) -> dict:
    """Copie de la ligne, champs ajoutés insérés après ``ai_tool``."""
    resultat: Dict[str, Any] = {}
    for cle, valeur in ligne.items():
        resultat[cle] = copy.deepcopy(valeur)
        if cle == "ai_tool":
            for nom in CHAMPS_AJOUTES:
                resultat[nom] = copy.deepcopy(ajouts[nom])
    return resultat


@dataclass
class ResultatSimulation:
    """Résultat mémoire seule ; rien n'a été écrit nulle part."""

    lignes_migrees: List[dict]
    lignes_originales: List[dict]
    diff_cellules: List[dict]          # changements textuels seulement
    cellules_cibles: List[int]         # les 96 ids du golden
    cellules_cibles_inchangees: List[int]
    comptes: Dict[str, Any]
    empreintes: Dict[str, str]
    deja_migre: bool = False
    _golden: Optional[dict] = field(default=None, repr=False)
    _empreintes_attendues: Tuple[str, str] = field(
        default=(EXPECTED_HASH_96, EXPECTED_HASH_1320), repr=False)
    _total_attendu: int = field(default=TOTAL_ATTENDU, repr=False)

    def rollback(self) -> List[dict]:
        """Restaure l'original depuis les seules lignes migrées."""
        return restaurer(
            self.lignes_migrees, golden=self._golden,
            empreintes_attendues=self._empreintes_attendues,
            total_attendu=self._total_attendu)

    def resume(self) -> dict:
        """Résumé JSON déterministe (comptes et empreintes exacts)."""
        return {
            "dry_run": True,
            "ecriture": None,
            "deja_migre": self.deja_migre,
            "empreintes_corpus": dict(self.empreintes),
            "comptes": copy.deepcopy(self.comptes),
            "cellules_cibles": list(self.cellules_cibles),
            "cellules_textuellement_modifiees":
                [d["id"] for d in self.diff_cellules],
            "cellules_cibles_inchangees":
                list(self.cellules_cibles_inchangees),
        }


def _migrer_pristine(lignes: List[dict], par_id: Dict[int, dict],
                     empreintes_attendues: Tuple[str, str],
                     total_attendu: int) -> List[dict]:
    """Applique golden + enrichissement canonique, en mémoire."""
    hash_selection, hash_total = _empreintes(lignes, "ai_tool")
    if (hash_selection, hash_total) != tuple(empreintes_attendues):
        raise MigrationRefusee(
            "empreinte_corpus",
            "empreintes corpus différentes du plan (golden périmé, "
            "régénérer les tables) : sélection=%s total=%s, "
            "attendues=%s/%s" % (hash_selection, hash_total,
                                 empreintes_attendues[0],
                                 empreintes_attendues[1]))
    selection = sorted(l["id"] for l in lignes
                       if not CANONICAL_RE.match(l["ai_tool"]))
    if selection != sorted(par_id):
        raise MigrationRefusee(
            "selection_golden",
            f"sélection regex {selection} != ids du golden "
            f"{sorted(par_id)}")

    migrees: List[dict] = []
    for ligne in lignes:
        raw = ligne["ai_tool"]
        entree = par_id.get(ligne["id"])
        if entree is not None:
            if raw != entree["ai_tool_raw"]:
                raise MigrationRefusee(
                    "raw_divergent",
                    f"id {ligne['id']} : ai_tool != ai_tool_raw golden")
            base = dict(ligne, ai_tool=entree["ai_tool"])
            ajouts = {
                "ai_tool_raw": raw,
                "ai_tools": entree["ai_tools"],
                "ai_tool_category": entree["ai_tool_category"],
                "ai_tool_calls": entree["ai_tool_calls"],
                "alias_incomplet": entree["alias_incomplet"],
            }
        else:
            base = dict(ligne)  # ai_tool canonique inchangé
            ajouts = {
                "ai_tool_raw": raw,
                "ai_tools": [raw],
                "ai_tool_category": CATEGORIE_CANONIQUE,
                "ai_tool_calls": [appel_canonique(raw)],
                "alias_incomplet": None,
            }
        migrees.append(_inserer_apres_ai_tool(base, ajouts))
    return migrees


def _comptes(originales: List[dict], migrees: List[dict],
             par_id: Dict[int, dict]) -> Tuple[dict, List[dict], List[int]]:
    avant = {l["id"]: l for l in originales}
    diff: List[dict] = []
    cibles_inchangees: List[int] = []
    for ligne in migrees:
        cellule_avant = rendre_cellule_outil(avant[ligne["id"]])
        cellule_apres = rendre_cellule_outil(ligne)
        if cellule_avant != cellule_apres:
            diff.append({"id": ligne["id"], "avant": cellule_avant,
                         "apres": cellule_apres})
        elif ligne["id"] in par_id:
            cibles_inchangees.append(ligne["id"])
    diff.sort(key=lambda d: d["id"])
    # Le diff doit rester borné aux cellules cibles, zéro canonique.
    hors_cible = [d["id"] for d in diff if d["id"] not in par_id]
    if hors_cible:
        raise MigrationRefusee(
            "diff_hors_cible",
            f"cellules modifiées hors golden : {hors_cible}")

    appels = [c for l in migrees for c in l["ai_tool_calls"]]
    categories: Dict[str, int] = {}
    for ligne in migrees:
        cat = ligne["ai_tool_category"]
        categories[cat] = categories.get(cat, 0) + 1
    comptes = {
        "lignes": len(migrees),
        "lignes_golden": len(par_id),
        "lignes_canoniques": len(migrees) - len(par_id),
        "appels_golden": sum(len(e["ai_tool_calls"])
                             for e in par_id.values()),
        "appels_canoniques": len(migrees) - len(par_id),
        "appels_total": len(appels),
        "noms_distincts_golden": len(
            {c["name"] for e in par_id.values()
             for c in e["ai_tool_calls"]}),
        "noms_distincts_total": len({c["name"] for c in appels}),
        "alias_incomplet": sum(1 for l in migrees
                               if l["alias_incomplet"]),
        "categories": dict(sorted(categories.items())),
        "lignes_multi_noms": sum(1 for l in migrees
                                 if len(l["ai_tools"]) > 1),
        "ai_tool_champ_modifie": sum(
            1 for l in migrees
            if l["ai_tool"] != avant[l["id"]]["ai_tool"]),
        "ai_tool_raw_verbatim": sum(
            1 for l in migrees
            if l["ai_tool_raw"] == avant[l["id"]]["ai_tool"]),
        "autres_champs_modifies": sum(
            1 for l in migrees for cle, valeur in avant[l["id"]].items()
            if cle != "ai_tool" and l[cle] != valeur),
        "cellules_cibles": len(par_id),
        "cellules_textuellement_modifiees": len(diff),
        "cellules_cibles_inchangees": len(cibles_inchangees),
        "cellules_canoniques_modifiees": len(hors_cible),
    }
    return comptes, diff, sorted(cibles_inchangees)


def _verifier_migrees(originales: List[dict], migrees: List[dict],
                      par_id: Dict[int, dict]) -> None:
    """Postconditions porte B, fail-closed (G2/G3/G6)."""
    avant = {l["id"]: l for l in originales}
    for ligne in migrees:
        origine = avant[ligne["id"]]
        if not CANONICAL_RE.match(ligne["ai_tool"]):
            raise MigrationRefusee(
                "postcondition",
                f"id {ligne['id']} : ai_tool migré non canonique")
        if ligne["ai_tool_raw"] != origine["ai_tool"]:
            raise MigrationRefusee(
                "postcondition",
                f"id {ligne['id']} : ai_tool_raw non verbatim")
        for cle, valeur in origine.items():
            if cle != "ai_tool" and ligne[cle] != valeur:
                raise MigrationRefusee(
                    "postcondition",
                    f"id {ligne['id']} : champ {cle} modifié")
        entree = par_id.get(ligne["id"])
        if entree is not None:
            for champ in ("ai_tool", "ai_tools", "ai_tool_category",
                          "ai_tool_calls", "alias_incomplet"):
                if ligne[champ] != entree[champ]:
                    raise MigrationRefusee(
                        "postcondition",
                        f"id {ligne['id']} : {champ} != golden")
        else:
            if ligne["ai_tool"] != origine["ai_tool"] \
                    or ligne["ai_tools"] != [origine["ai_tool"]] \
                    or ligne["ai_tool_category"] != CATEGORIE_CANONIQUE \
                    or ligne["ai_tool_calls"] != [
                        appel_canonique(origine["ai_tool"])] \
                    or ligne["alias_incomplet"] is not None:
                raise MigrationRefusee(
                    "postcondition",
                    f"id {ligne['id']} : enrichissement canonique faux")


def simuler_migration(
        lignes: List[dict], golden: Optional[dict] = None,
        empreintes_attendues: Tuple[str, str] = (
            EXPECTED_HASH_96, EXPECTED_HASH_1320),
        total_attendu: int = TOTAL_ATTENDU) -> ResultatSimulation:
    """Simule la passe étape 1 en mémoire ; n'écrit jamais rien.

    Refuse (``MigrationRefusee``) si les empreintes du corpus ont
    changé, si la sélection regex diverge du golden, ou si l'état
    d'entrée est partiellement migré / migré mais divergent. Un état
    déjà migré conforme retourne un résultat ``deja_migre`` au diff
    vide (idempotence G3/G7). L'entrée n'est jamais mutée.
    """
    lignes = _valider_structure(copy.deepcopy(lignes), total_attendu)
    golden = _golden_reel() if golden is None else golden
    par_id = _valider_golden(golden)

    presence = [sum(1 for c in CHAMPS_AJOUTES if c in l) for l in lignes]
    if any(0 < n < len(CHAMPS_AJOUTES) for n in presence) or \
            (any(presence) and not all(presence)):
        raise MigrationRefusee(
            "etat_partiel",
            "état partiellement migré : simulation refusée")

    if all(presence):
        # Second passage : empreintes sur les raws, conformité exacte
        # à la migration reconstruite, sinon refus.
        hash_selection, hash_total = _empreintes(lignes, "ai_tool_raw")
        if (hash_selection, hash_total) != tuple(empreintes_attendues):
            raise MigrationRefusee(
                "empreinte_corpus",
                "empreintes des ai_tool_raw différentes du plan : "
                f"sélection={hash_selection} total={hash_total}")
        originales = restaurer(
            lignes, golden=golden,
            empreintes_attendues=empreintes_attendues,
            total_attendu=total_attendu, _verifier=False)
        reconstruites = _migrer_pristine(
            originales, par_id, empreintes_attendues, total_attendu)
        if reconstruites != lignes:
            raise MigrationRefusee(
                "etat_migre_divergent",
                "état migré != migration du golden : refus")
        comptes, _, inchangees = _comptes(originales, lignes, par_id)
        return ResultatSimulation(
            lignes_migrees=copy.deepcopy(lignes),
            lignes_originales=originales,
            diff_cellules=[],
            cellules_cibles=sorted(par_id),
            cellules_cibles_inchangees=inchangees,
            comptes=comptes,
            empreintes={"selection_96": hash_selection,
                        "total_1320": hash_total},
            deja_migre=True, _golden=golden,
            _empreintes_attendues=tuple(empreintes_attendues),
            _total_attendu=total_attendu)

    migrees = _migrer_pristine(
        lignes, par_id, empreintes_attendues, total_attendu)
    _verifier_migrees(lignes, migrees, par_id)
    comptes, diff, inchangees = _comptes(lignes, migrees, par_id)
    hash_selection, hash_total = _empreintes(lignes, "ai_tool")
    return ResultatSimulation(
        lignes_migrees=migrees,
        lignes_originales=copy.deepcopy(lignes),
        diff_cellules=diff,
        cellules_cibles=sorted(par_id),
        cellules_cibles_inchangees=inchangees,
        comptes=comptes,
        empreintes={"selection_96": hash_selection,
                    "total_1320": hash_total},
        deja_migre=False, _golden=golden,
        _empreintes_attendues=tuple(empreintes_attendues),
        _total_attendu=total_attendu)


def restaurer(lignes_migrees: List[dict], golden: Optional[dict] = None,
              empreintes_attendues: Tuple[str, str] = (
                  EXPECTED_HASH_96, EXPECTED_HASH_1320),
              total_attendu: int = TOTAL_ATTENDU,
              _verifier: bool = True) -> List[dict]:
    """Rollback : original exact depuis les seules lignes migrées.

    ``ai_tool`` restauré depuis ``ai_tool_raw`` verbatim, champs
    ajoutés retirés ; l'ordre des champs d'origine est conservé
    (les ajouts avaient été insérés après ``ai_tool``). Refuse un
    état non migré, partiel, ou dont les empreintes divergent.
    """
    lignes = _valider_structure(
        copy.deepcopy(lignes_migrees), total_attendu)
    for ligne in lignes:
        manquants = [c for c in CHAMPS_AJOUTES if c not in ligne]
        if manquants:
            raise MigrationRefusee(
                "rollback_impossible",
                f"id {ligne['id']} : champs {manquants} absents, "
                "rollback sans ai_tool_raw refusé")
        if not isinstance(ligne["ai_tool_raw"], str) \
                or not ligne["ai_tool_raw"]:
            raise MigrationRefusee(
                "rollback_impossible",
                f"id {ligne['id']} : ai_tool_raw invalide")
    if _verifier:
        # Conformité complète avant rollback : empreintes des raws et
        # égalité à la migration reconstruite (via simuler_migration).
        golden = _golden_reel() if golden is None else golden
        simuler_migration(
            lignes, golden=golden,
            empreintes_attendues=empreintes_attendues,
            total_attendu=total_attendu)
    originales: List[dict] = []
    for ligne in lignes:
        originale: Dict[str, Any] = {}
        for cle, valeur in ligne.items():
            if cle in CHAMPS_AJOUTES:
                continue
            originale[cle] = (ligne["ai_tool_raw"] if cle == "ai_tool"
                              else copy.deepcopy(valeur))
        originales.append(originale)
    return originales


def main(argv: Optional[List[str]] = None) -> int:
    """CLI dry-run : résumé JSON, aucune option d'écriture."""
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description="Simulation migration ai_tool (porte B, mémoire "
                    "seule, rien écrit)")
    parser.add_argument(
        "--afficher-diff", action="store_true",
        help="inclure les cellules textuellement modifiées "
             "(avant/après) dans le résumé")
    args = parser.parse_args(argv)
    try:
        resultat = simuler_migration(charger_lignes())
    except MigrationRefusee as erreur:
        print(json.dumps({"refus": erreur.code,
                          "message": str(erreur)},
                         ensure_ascii=False), file=sys.stderr)
        return 2
    resume = resultat.resume()
    if args.afficher_diff:
        resume["diff_cellules"] = resultat.diff_cellules
    print(json.dumps(resume, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
