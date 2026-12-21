"""Simulation mémoire du renommage ``animation.2d/3d`` (option A audit).

Prototype de l'option A de ``docs/catalogue/audit-animation-alias.md`` :
renommer, **en mémoire seulement**, les deux seuls segments commençant
par un chiffre du corpus — id 342 ``yourcut.animation.2d`` →
``yourcut.animation_2d`` et id 343 ``yourcut.animation.3d`` →
``yourcut.animation_3d`` (les ids 337/338, ``animation.image`` /
``animation.video``, sont sains et ne sont jamais touchés) — avec
alias consigné (ancien nom → nouveau nom, table ``alias_outils``,
jamais exposé au MCP) et raw préservé côté rapports
(``ai_tool_raw`` = ancien nom, inséré après ``ai_tool``).

Surfaces simulées, synchronisées ou refusées ensemble (le lien
rapport ↔ spec de l'agent 039 ne tient que par le nom, aucun
``feature_id`` dans la spec) :

- les 1320 lignes des rapports ``docs/catalogue/agents/*.json`` :
  seules les cellules ``ai_tool`` des ids 342/343 changent ;
  mapping v2 (``ai_tool_mapping_v2``) 1318/1320 ``ok`` avant →
  1320/1320 après, aucune autre ligne modifiée au mapping ;
- les 149 ``spec.json`` (1151 outils) : seuls
  ``agent_039/spec.json`` ``tools[7]``/``tools[8]`` changent de nom ;
  normaliseur v2 (``spec_normalizer_v2``) 1149/1151 noms canoniques
  avant (2 sans nom ``a_trancher``) → 1151/1151 après, idempotent.
  La spec simulée ne porte **pas** ``ai_tool_raw`` = ancien nom :
  le normaliseur v2 le refuse (``SpecConflictError``, raw incohérent
  avec le nouveau nom — prouvé par test) ; l'ancien nom y reste
  consigné par la table d'alias et par le ``ai_tool_raw`` du rapport.
  Trancher ce point (amender le normaliseur ou accepter l'alias
  externe) reste une décision d'intégration, pas de ce prototype.

Garde-fous fail-closed (``SimulationRefusee``, code stable) : totaux
1320/1151, ids 342/343 uniques et porteurs des anciens noms (ou de
l'état déjà simulé conforme, alors no-op), aucune collision (nouveaux
noms absents des ``ai_tool``, des outils/mentions du mapping et des
noms/raw normalisés des spec avant renommage), aucune occurrence des
anciens/nouveaux noms hors des 4 emplacements attendus, état partiel
ou désynchronisé rapport/spec refusé, ``ai_tool_raw`` préexistant sur
une ligne cible refusé (le rollback ne saurait pas le distinguer du
champ ajouté). Rollback depuis le seul état simulé : restauration
exacte (valeurs et ordre des clés) des lignes et des spec d'origine.

**Mémoire seulement** : aucune écriture, aucun JSON ni code existant
modifié, aucune matrice régénérée, aucun commit. Cette simulation ne
vaut pas décision : les plans exigent une validation humaine avant
tout ``--apply`` (audit §4).
"""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from yourcut.catalogue.ai_tool_mapping_v2 import map_ai_tool
from yourcut.catalogue.alias_outils import build_alias_table, mcp_tool_names
from yourcut.catalogue.spec_normalizer_v2 import normalize_spec

RACINE = Path(__file__).resolve().parents[3]
RAPPORTS_DIR = RACINE / "docs" / "catalogue" / "agents"
CATALOGUE_DIR = RACINE / "yourcut" / "catalogue"
SPEC_039 = "yourcut/catalogue/agent_039/spec.json"
TOTAL_RAPPORTS = 1320
TOTAL_OUTILS_SPEC = 1151


@dataclass(frozen=True)
class Renommage:
    """Un renommage simulé : id rapport, ancien nom, nouveau nom,
    indice dans ``agent_039/spec.json`` ``tools``."""

    feature_id: int
    ancien: str
    nouveau: str
    spec_index: int


RENOMMAGES: Tuple[Renommage, ...] = (
    Renommage(342, "yourcut.animation.2d", "yourcut.animation_2d", 7),
    Renommage(343, "yourcut.animation.3d", "yourcut.animation_3d", 8),
)
# Alias consigné : ancien nom (jamais exposé MCP) -> nom canonique.
ALIAS: Dict[str, str] = {r.ancien: r.nouveau for r in RENOMMAGES}
_ANCIENS = frozenset(r.ancien for r in RENOMMAGES)
_NOUVEAUX = frozenset(r.nouveau for r in RENOMMAGES)
_NOUVEAUX_NUS = frozenset(n[len("yourcut."):] for n in _NOUVEAUX)


class SimulationRefusee(ValueError):
    """Refus fail-closed de la simulation ; ``code`` stable et nommé."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class ResultatSimulation:
    """État simulé (copies profondes) + preuves avant/après."""

    lignes: List[dict]
    specs: Dict[str, dict]
    changements: Tuple[dict, ...]
    alias: Tuple[dict, ...]
    stats: dict
    deja_migre: bool = False

    def to_dict(self) -> dict:
        """Résumé JSON strict (sans le corpus) : alias, changements, stats."""
        return {
            "alias": [dict(a) for a in self.alias],
            "changements": [dict(c) for c in self.changements],
            "deja_migre": self.deja_migre,
            "stats": copy.deepcopy(self.stats),
        }


def empreinte(objet: Any) -> str:
    """SHA-256 du JSON canonique (clés triées, strict) d'un objet."""
    texte = json.dumps(objet, ensure_ascii=False, sort_keys=True,
                       allow_nan=False)
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def charger_corpus(racine: Path = RACINE) -> Tuple[List[dict], Dict[str, dict]]:
    """Lit rapports (150) et spec (149) en lecture seule, copies profondes.

    Retourne ``(lignes, specs)`` : lignes dans l'ordre des fichiers,
    specs indexées par chemin relatif à la racine (posix).
    """
    racine = Path(racine)
    lignes: List[dict] = []
    for path in sorted((racine / "docs/catalogue/agents").glob("agent-*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise SimulationRefusee(
                "forme_rapport", f"{path.name} : liste attendue")
        lignes.extend(copy.deepcopy(data))
    specs: Dict[str, dict] = {}
    for path in sorted(racine.glob("yourcut/catalogue/agent_*/spec.json")):
        specs[path.relative_to(racine).as_posix()] = copy.deepcopy(
            json.loads(path.read_text(encoding="utf-8")))
    return lignes, specs


def _stats_mapping(lignes: Sequence[dict]) -> dict:
    mappings = [map_ai_tool(l["ai_tool"]) for l in lignes]
    return {
        "total": len(lignes),
        "ok": sum(1 for m in mappings if m.ok),
        "non_ok_ids": [l["id"] for l, m in zip(lignes, mappings) if not m.ok],
    }


def _stats_depuis_normalisees(normalisees: Dict[str, dict]) -> dict:
    total = nommes = 0
    sans_nom: List[dict] = []
    for chemin in sorted(normalisees):
        for outil in normalisees[chemin]["tools"]:
            total += 1
            if outil["name"]:
                nommes += 1
            else:
                sans_nom.append({"spec": chemin,
                                 "ai_tool_raw": outil["ai_tool_raw"]})
    return {"specs": len(normalisees), "total": total, "nommes": nommes,
            "sans_nom": sans_nom}


def _stats_spec(specs: Dict[str, dict]) -> Tuple[dict, Dict[str, dict]]:
    """Normalise chaque spec (v2) ; retourne stats + sorties normalisées."""
    normalisees = {chemin: normalize_spec(copy.deepcopy(specs[chemin]))
                   for chemin in sorted(specs)}
    return _stats_depuis_normalisees(normalisees), normalisees


def _etat_lignes(lignes: Any, total_attendu: int) -> bool:
    """Valide les lignes ; retourne True si déjà migrées conformes."""
    if not isinstance(lignes, list) or len(lignes) != total_attendu:
        raise SimulationRefusee(
            "total_rapports",
            f"{total_attendu} lignes attendues, "
            f"{len(lignes) if isinstance(lignes, list) else type(lignes).__name__} reçu")
    ids = []
    for ligne in lignes:
        if (not isinstance(ligne, dict)
                or not isinstance(ligne.get("id"), int)
                or isinstance(ligne.get("id"), bool)
                or not isinstance(ligne.get("ai_tool"), str)):
            raise SimulationRefusee(
                "forme_ligne", "chaque ligne : dict, id int, ai_tool str")
        ids.append(ligne["id"])
    if len(set(ids)) != len(ids):
        raise SimulationRefusee("id_duplique", "ids de rapports non uniques")

    etats = set()
    for r in RENOMMAGES:
        cibles = [l for l in lignes if l["id"] == r.feature_id]
        if len(cibles) != 1:
            raise SimulationRefusee(
                "cible_absente", f"id {r.feature_id} : {len(cibles)} ligne(s)")
        ligne = cibles[0]
        if ligne["ai_tool"] == r.ancien and "ai_tool_raw" not in ligne:
            etats.add("origine")
        elif (ligne["ai_tool"] == r.nouveau
              and ligne.get("ai_tool_raw") == r.ancien):
            etats.add("migre")
        elif ligne["ai_tool"] == r.ancien:
            raise SimulationRefusee(
                "raw_preexistant",
                f"id {r.feature_id} : ai_tool_raw déjà présent, rollback "
                "ambigu refusé")
        else:
            raise SimulationRefusee(
                "cible_inattendue",
                f"id {r.feature_id} : ai_tool={ligne['ai_tool']!r}, attendu "
                f"{r.ancien!r} (ou état simulé {r.nouveau!r}) — ne pas "
                "cibler 337/338, sains")
    if len(etats) != 1:
        raise SimulationRefusee(
            "etat_partiel", "une cible migrée, l'autre non : refusé")
    deja_migre = etats == {"migre"}

    # Occurrences/collisions hors cibles : anciens noms nulle part
    # ailleurs, nouveaux noms absents avant renommage (collision),
    # y compris via les outils/mentions développés du mapping v2.
    for ligne in lignes:
        if ligne["id"] in {r.feature_id for r in RENOMMAGES}:
            continue
        if ligne["ai_tool"] in _ANCIENS:
            raise SimulationRefusee(
                "occurrence_inattendue",
                f"id {ligne['id']} porte un ancien nom animation.2d/3d")
        if ligne["ai_tool"] in _NOUVEAUX:
            raise SimulationRefusee(
                "collision",
                f"id {ligne['id']} porte déjà un nouveau nom "
                "animation_2d/3d")
        mapping = map_ai_tool(ligne["ai_tool"])
        if _NOUVEAUX_NUS & (set(mapping.tools)
                            | set(mapping.mentioned_tools)):
            raise SimulationRefusee(
                "collision",
                f"id {ligne['id']} : animation_2d/3d déjà cité au mapping")
    return deja_migre


def _etat_specs(specs: Any, total_attendu: int,
                deja_migre: bool) -> Dict[str, dict]:
    """Valide les spec ; retourne les sorties normalisées d'entrée."""
    if not isinstance(specs, dict) or SPEC_039 not in specs:
        raise SimulationRefusee(
            "spec_039_absente", f"{SPEC_039} attendue dans les spec")
    spec039 = specs[SPEC_039]
    outils = spec039.get("tools") if isinstance(spec039, dict) else None
    if not isinstance(outils, list):
        raise SimulationRefusee("forme_spec", "agent_039 : tools liste attendue")
    for r in RENOMMAGES:
        attendu = r.nouveau if deja_migre else r.ancien
        item = outils[r.spec_index] if r.spec_index < len(outils) else None
        if not isinstance(item, dict) or item.get("name") != attendu:
            raise SimulationRefusee(
                "spec_desynchronisee",
                f"agent_039 tools[{r.spec_index}].name attendu {attendu!r} "
                "(rapport et spec se renomment ensemble, lien par le nom)")
    # Aucune occurrence ancien/nouveau hors tools[7]/[8] de l'agent 039,
    # en noms bruts comme en noms/raw normalisés.
    for chemin, spec in specs.items():
        items = spec.get("tools") if isinstance(spec, dict) else None
        if isinstance(items, list):
            for i, item in enumerate(items):
                if chemin == SPEC_039 and i in {r.spec_index
                                                for r in RENOMMAGES}:
                    continue
                if isinstance(item, dict) and item.get("name") in (
                        _ANCIENS | _NOUVEAUX):
                    raise SimulationRefusee(
                        "collision" if item["name"] in _NOUVEAUX
                        else "occurrence_inattendue",
                        f"{chemin} tools[{i}] porte {item['name']!r}")
    stats, normalisees = _stats_spec(specs)
    if stats["total"] != total_attendu:
        raise SimulationRefusee(
            "total_spec",
            f"{total_attendu} outils spec attendus, {stats['total']} reçus")
    for chemin, sortie in normalisees.items():
        for outil in sortie["tools"]:
            noms = {outil["name"], outil["ai_tool_raw"]} - {None}
            if chemin == SPEC_039:
                continue
            if noms & (_ANCIENS | _NOUVEAUX):
                raise SimulationRefusee(
                    "collision" if noms & _NOUVEAUX
                    else "occurrence_inattendue",
                    f"{chemin} : nom/raw normalisé {sorted(noms)!r}")
    return normalisees


def _table_alias() -> Tuple[dict, ...]:
    """Alias consigné, validé par le prototype ``alias_outils``.

    Ancien nom résolu vers le nouveau, nouveau nom identité, seuls les
    nouveaux noms exposables au MCP (l'alias ne l'est jamais).
    """
    entrees = [{"alias": r.ancien, "target": r.nouveau} for r in RENOMMAGES]
    table = build_alias_table(entrees, canonical_names=sorted(_NOUVEAUX),
                              mcp_exposed=sorted(_NOUVEAUX))
    if not table.ok:
        raise SimulationRefusee(
            "alias_invalide",
            f"table d'alias refusée : {list(table.codes)!r}")
    if set(mcp_tool_names(table)) != set(_NOUVEAUX_NUS):
        raise SimulationRefusee(
            "alias_expose_mcp", "seuls animation_2d/3d doivent être exposés")
    consignes = []
    for r in RENOMMAGES:
        resolu = table.resolve(r.ancien)
        identite = table.resolve(r.nouveau)
        if (not resolu.ok or not resolu.is_alias
                or resolu.canonical_name != r.nouveau[len("yourcut."):]
                or not identite.ok or identite.is_alias):
            raise SimulationRefusee(
                "alias_invalide", f"résolution {r.ancien!r} non conforme")
        consignes.append({"feature_id": r.feature_id, "alias": r.ancien,
                          "canonique": r.nouveau, "expose_mcp": False})
    return tuple(consignes)


def simuler(lignes: List[dict], specs: Dict[str, dict], *,
            total_rapports: int = TOTAL_RAPPORTS,
            total_outils_spec: int = TOTAL_OUTILS_SPEC) -> ResultatSimulation:
    """Simule le renommage en mémoire ; entrées jamais mutées.

    État d'origine → état simulé (4 changements : 2 rapports, 2 spec).
    État déjà simulé conforme → no-op (``deja_migre``, 0 changement).
    Tout autre état : ``SimulationRefusee``.
    """
    deja_migre = _etat_lignes(lignes, total_rapports)
    normalisees_entree = _etat_specs(specs, total_outils_spec, deja_migre)
    alias = _table_alias()

    stats = {
        "mapping_avant": _stats_mapping(lignes),
        "spec_avant": _stats_depuis_normalisees(normalisees_entree),
        "empreinte_avant": empreinte({"lignes": lignes, "specs": specs}),
    }

    lignes_sim = copy.deepcopy(lignes)
    specs_sim = copy.deepcopy(specs)
    changements: List[dict] = []
    if not deja_migre:
        for r in RENOMMAGES:
            for ligne in lignes_sim:
                if ligne["id"] == r.feature_id:
                    # ai_tool_raw (ancien nom) inséré juste après ai_tool,
                    # ordre des autres clés inchangé : rollback exact.
                    reconstruite = {}
                    for cle, valeur in ligne.items():
                        reconstruite[cle] = (r.nouveau if cle == "ai_tool"
                                             else valeur)
                        if cle == "ai_tool":
                            reconstruite["ai_tool_raw"] = r.ancien
                    ligne.clear()
                    ligne.update(reconstruite)
                    changements.append({
                        "surface": "rapport", "feature_id": r.feature_id,
                        "ancien": r.ancien, "nouveau": r.nouveau})
            item = specs_sim[SPEC_039]["tools"][r.spec_index]
            item["name"] = r.nouveau
            changements.append({
                "surface": "spec", "spec": SPEC_039,
                "index": r.spec_index, "feature_id": r.feature_id,
                "ancien": r.ancien, "nouveau": r.nouveau})

    stats["mapping_apres"] = _stats_mapping(lignes_sim)
    stats_apres, normalisees_apres = _stats_spec(specs_sim)
    stats["spec_apres"] = stats_apres
    # Idempotence du normaliseur sur l'état simulé, spec par spec.
    stats["spec_idempotente"] = all(
        normalize_spec(copy.deepcopy(sortie)) == sortie
        for sortie in normalisees_apres.values())
    stats["empreinte_apres"] = empreinte(
        {"lignes": lignes_sim, "specs": specs_sim})
    if stats["mapping_apres"]["ok"] != total_rapports:
        raise SimulationRefusee(
            "mapping_incomplet",
            f"mapping après : {stats['mapping_apres']['ok']}/"
            f"{total_rapports} ok")
    if stats_apres["nommes"] != total_outils_spec:
        raise SimulationRefusee(
            "spec_incomplete",
            f"spec après : {stats_apres['nommes']}/{total_outils_spec} "
            "noms canoniques")
    return ResultatSimulation(lignes_sim, specs_sim, tuple(changements),
                              alias, stats, deja_migre)


def restaurer(lignes_sim: List[dict],
              specs_sim: Dict[str, dict]) -> Tuple[List[dict], Dict[str, dict]]:
    """Rollback depuis le seul état simulé : origine exacte restaurée.

    Rapports : ``ai_tool`` restauré depuis ``ai_tool_raw`` (vérifié =
    ancien nom consigné), champ ajouté retiré, ordre des clés
    d'origine retrouvé. Spec : ``tools[7]/[8]`` renommés en sens
    inverse via l'alias. État incohérent : ``SimulationRefusee``.
    """
    lignes = copy.deepcopy(lignes_sim)
    specs = copy.deepcopy(specs_sim)
    if not isinstance(lignes, list) or not isinstance(specs, dict) \
            or SPEC_039 not in specs:
        raise SimulationRefusee("forme_corpus", "état simulé illisible")
    for r in RENOMMAGES:
        cibles = [l for l in lignes
                  if isinstance(l, dict) and l.get("id") == r.feature_id]
        if len(cibles) != 1:
            raise SimulationRefusee(
                "cible_absente", f"id {r.feature_id} : {len(cibles)} ligne(s)")
        ligne = cibles[0]
        if (ligne.get("ai_tool") != r.nouveau
                or ligne.get("ai_tool_raw") != r.ancien):
            raise SimulationRefusee(
                "rollback_incoherent",
                f"id {r.feature_id} : ai_tool/ai_tool_raw ne correspondent "
                "pas à l'alias consigné, rollback refusé")
        ligne["ai_tool"] = r.ancien
        del ligne["ai_tool_raw"]
        outils = specs[SPEC_039].get("tools")
        item = (outils[r.spec_index]
                if isinstance(outils, list) and r.spec_index < len(outils)
                else None)
        if not isinstance(item, dict) or item.get("name") != r.nouveau:
            raise SimulationRefusee(
                "rollback_incoherent",
                f"agent_039 tools[{r.spec_index}] != {r.nouveau!r}")
        item["name"] = r.ancien
    return lignes, specs


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Preuve rejouable sur le corpus réel, lecture seule, sans écriture."""
    lignes, specs = charger_corpus()
    resultat = simuler(lignes, specs)
    lignes_rb, specs_rb = restaurer(resultat.lignes, resultat.specs)
    rollback_exact = (lignes_rb == lignes and specs_rb == specs)
    s = resultat.stats
    print(f"alias consigné : {dict(ALIAS)}")
    print(f"changements simulés : {len(resultat.changements)} "
          f"(rapports ids 342/343 + agent_039 tools[7]/[8])")
    print(f"mapping v2 : {s['mapping_avant']['ok']}/{TOTAL_RAPPORTS} ok "
          f"avant (non-ok ids {s['mapping_avant']['non_ok_ids']}) -> "
          f"{s['mapping_apres']['ok']}/{TOTAL_RAPPORTS} après")
    print(f"spec v2 : {s['spec_avant']['nommes']}/{TOTAL_OUTILS_SPEC} noms "
          f"avant (sans nom {len(s['spec_avant']['sans_nom'])}) -> "
          f"{s['spec_apres']['nommes']}/{TOTAL_OUTILS_SPEC} après, "
          f"idempotente={s['spec_idempotente']}")
    print(f"collision : aucune (nouveaux noms absents avant, vérifié)")
    print(f"rollback exact : {rollback_exact} "
          f"(empreinte avant={s['empreinte_avant'][:16]}… "
          f"après={s['empreinte_apres'][:16]}… "
          f"rollback={empreinte({'lignes': lignes_rb, 'specs': specs_rb})[:16]}…)")
    print("aucun fichier écrit, aucun JSON/code modifié")
    ok = (rollback_exact and s["spec_idempotente"]
          and len(resultat.changements) == 4)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
