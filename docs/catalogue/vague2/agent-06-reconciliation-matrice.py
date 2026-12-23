#!/usr/bin/env python3
"""Réconciliation matrice 1320 MD <-> JSON (vague 2, agent 6/15).

Constat (2026-12-23) : le flux prévu est JSON -> MD
(``docs/catalogue/build_matrix.py``, preuve tronquée à 160 caractères
dans le MD). Or 57 changements de statut ont été édités dans le MD
seul (23 ``codee_non_prouvee -> disponible_prouvee_ia``,
34 ``a_creer -> codee_non_prouvee``) : MD = 33/871/282,
JSON = 10/860/316. ``test_registry.py::lignes_matrice()`` lit le
JSON et verrouille donc l'ancienne matrice.

Ce script, par défaut en **dry-run** (aucune écriture) :
- parse MD + JSON, compte les statuts des deux sources ;
- liste les 57 écarts de statut par transition ;
- exécute ``registry.valider_matrice`` sur les deux sources
  (id 1010 inclus : ``render_create`` est branché depuis le commit
  3564f4c, ``declare_non_branche=0``) ;
- décrit la correction exacte.

``--apply`` (à lancer seulement avec la mise à jour simultanée de
``yourcut/mcp/tests/test_registry.py`` par son propriétaire, hors
zone preuves/matrice) : rétro-porte dans le JSON, pour les seules
lignes en écart, le statut/outil/prochaine action du MD et
**ajoute** la preuve MD à la preuve JSON existante (jamais
d'écrasement : le MD est tronqué, le JSON est la source complète),
puis régénère le MD via ``build_matrix.py``.

Aucune ligne n'est reclassée par ce script au-delà de ce que le MD
affirme déjà avec sa colonne preuve ; la décision d'appliquer
revient au coordinateur (preuve exécutée jointe par ligne promue).
"""
from __future__ import annotations

import argparse
import collections
import json
import pathlib
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))


def charger_json():
    fichiers, lignes = {}, {}
    for chemin in sorted(
            (REPO / "docs/catalogue/agents").glob("agent-*.json")):
        data = json.loads(chemin.read_text(encoding="utf-8"))
        rows = data if isinstance(data, list) else data.get(
            "features", data.get("entries", []))
        fichiers[chemin] = (data, rows)
        for row in rows:
            lignes[int(row["id"])] = row
    return fichiers, lignes


def charger_md():
    lignes = {}
    for line in (REPO / "docs/catalogue/MATRICE-1320.md").read_text(
            encoding="utf-8").splitlines():
        parts = [p.strip() for p in line.strip().strip("|").split("|")]
        if len(parts) == 7 and parts[0].isdigit():
            lignes[int(parts[0])] = {
                "id": int(parts[0]), "name": parts[1],
                "status": parts[2], "ai_tool": parts[3],
                "evidence": parts[4], "next_action": parts[5]}
    return lignes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="rétro-porter MD -> JSON puis régénérer MD")
    opts = ap.parse_args()
    from yourcut.mcp.registry import valider_matrice

    fichiers, json_lignes = charger_json()
    md_lignes = charger_md()
    ecarts = []
    for fid in sorted(md_lignes):
        j, m = json_lignes[fid], md_lignes[fid]
        if j["status"] != m["status"]:
            ecarts.append({
                "id": fid, "json": j["status"], "md": m["status"],
                "ai_tool_md": m["ai_tool"],
                "preuve_md": m["evidence"][:200]})
    rapport = {
        "lignes_json": len(json_lignes),
        "lignes_md": len(md_lignes),
        "statuts_json": dict(collections.Counter(
            r["status"] for r in json_lignes.values())),
        "statuts_md": dict(collections.Counter(
            r["status"] for r in md_lignes.values())),
        "ecarts_statut": len(ecarts),
        "transitions": dict(collections.Counter(
            f"{e['json']} -> {e['md']}" for e in ecarts)),
        "ids_promues_md": [e["id"] for e in ecarts
                           if e["md"] == "disponible_prouvee_ia"],
        "valider_json": {
            k: valider_matrice(list(json_lignes.values()))[k]
            for k in ("ok", "erreurs", "references_par_classe",
                      "noms_proposes_hors_registre")},
        "valider_md": {
            k: valider_matrice(list(md_lignes.values()))[k]
            for k in ("ok", "erreurs", "references_par_classe",
                      "noms_proposes_hors_registre")},
        "id_1010": {"json": json_lignes[1010]["status"],
                    "md": md_lignes[1010]["status"],
                    "ai_tool_md": md_lignes[1010]["ai_tool"]},
        "ecarts": ecarts,
    }
    print(json.dumps(rapport, ensure_ascii=False, indent=2))
    if not opts.apply:
        print("\nDRY-RUN : aucune écriture. Correction proposée :"
              " --apply (rétro-port 57 lignes MD -> JSON, preuve"
              " ajoutée sans écrasement) + régénération MD via"
              " build_matrix.py + mise à jour test_registry.py"
              " (33/871/282, ids prouvées) par son propriétaire,"
              " dans le même commit.")
        return 0
    modifies = set()
    for e in ecarts:
        j, m = json_lignes[e["id"]], md_lignes[e["id"]]
        j["status"] = m["status"]
        j["ai_tool"] = m["ai_tool"]
        j["next_action"] = m["next_action"]
        if m["evidence"] and m["evidence"] not in j.get(
                "evidence", ""):
            j["evidence"] = (j.get("evidence", "").rstrip()
                             + " | MD 2026-12-22: "
                             + m["evidence"]).strip(" |")
        modifies.add(e["id"])
    for chemin, (data, rows) in fichiers.items():
        if any(int(r["id"]) in modifies for r in rows):
            chemin.write_text(json.dumps(
                data, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8")
    subprocess.run([sys.executable, "docs/catalogue/build_matrix.py"],
                   cwd=REPO, check=True)
    print(f"APPLIQUÉ : {len(modifies)} lignes rétro-portées,"
          " MD régénéré. Reste test_registry.py à mettre à jour.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
