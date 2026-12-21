#!/usr/bin/env python3
"""Génère le manifeste d'intégration YourCut -> MCP Quantum unique.

Source de vérité : le serveur local réel (yourcut.mcp.server, tools/list
avec scope write) croisé avec le registre gelé (yourcut.mcp.registry)
et la table des scopes/approbations (yourcut.mcp.scopes). Aucun outil
n'est inventé ici : tout écart entre les trois sources fait échouer la
génération (fail-closed), pour que le patch MCP préparé ne puisse pas
annoncer un outil que le backend local ne connaît pas.

Sortie : yourcut-mcp-manifest.json à côté de ce script. Le manifeste
décrit ce que le patch MCP Quantum doit exposer le jour du déploiement
(dernière étape, décision Nlox) : outils yourcut.* enregistrés,
scopes quantum:yourcut:read|write, mapping CLI « quantum yourcut … »
pour cli.catalog/cli.run, et la liste des canoniques NON exposés tant
qu'ils ne sont pas branchés (refus honnête, jamais simulés).

Usage : python3 docs/plan-concret/tache-12/generer-manifest.py [--check]
  --check : ne réécrit rien, échoue si le manifeste commité diffère.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RACINE))

from yourcut.mcp import registry, scopes  # noqa: E402
from yourcut.mcp.guard import is_raw_dispatch_name  # noqa: E402
from yourcut.mcp.server import McpServer  # noqa: E402

SORTIE = Path(__file__).with_name("yourcut-mcp-manifest.json")

# Outils de service du relais (pas des outils de montage du registre) :
# même contrat que search.* (status/device_status/pairing_start).
# Ils n'existent que côté MCP Quantum + relais local appairé.
OUTILS_SERVICE = [
    {"name": "yourcut.status", "scope": scopes.SCOPE_READ,
     "read_only": True, "approval": scopes.APPROVAL_NONE,
     "role": "État du service et de l'appareil lié ; device_not_linked "
             "honnête sans appareil, jamais de projet inventé."},
    {"name": "yourcut.device_status", "scope": scopes.SCOPE_READ,
     "read_only": True, "approval": scopes.APPROVAL_NONE,
     "role": "Appareil(s) YourCut lié(s) au compte Quantum, état en ligne."},
    {"name": "yourcut.pairing_start", "scope": scopes.SCOPE_WRITE,
     "read_only": False, "approval": scopes.APPROVAL_PLAN,
     "role": "Code d'appairage usage unique 10 min (+ QR) à confirmer "
             "dans YourCut ; approbation explicite avant l'appel."},
]


def commande_cli(nom_outil: str) -> str:
    """yourcut.project_list -> « quantum yourcut project-list ».

    Même règle que cli-bridge.js du MCP Quantum (underscore -> tiret),
    pour que cli.catalog/cli.run dérivent les commandes sans table
    parallèle : ajouter « yourcut » à CLI_PROJECTS suffit.
    """
    projet, _, reste = nom_outil.partition(".")
    return f"quantum {projet} {reste.replace('_', '-')}"


def construire() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        serveur = McpServer(tmp, scopes=[scopes.SCOPE_WRITE])
        serveur.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                        "params": {"protocolVersion": "2025-06-18",
                                   "clientInfo": {"name": "manifest-t12"}}})
        reponse = serveur.handle(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        serveur.close()
    specs = {s["name"]: s for s in reponse["result"]["tools"]}

    entrees = {e.nom_complet: e for e in registry.ENTREES if e.coeur}
    enregistrees = {n for n, e in entrees.items() if e.registered}
    erreurs = []
    if set(specs) != enregistrees:
        erreurs.append(
            f"tools/list != registre enregistré : "
            f"en trop={sorted(set(specs) - enregistrees)} "
            f"manquants={sorted(enregistrees - set(specs))}")
    if set(scopes.TOOL_SCOPES) != enregistrees:
        erreurs.append("table scopes.TOOL_SCOPES != registre enregistré")
    for nom, spec in specs.items():
        if is_raw_dispatch_name(nom):
            erreurs.append(f"outil brut interdit exposé : {nom}")
        if spec["_meta"]["quantum/scope"] != scopes.TOOL_SCOPES[nom]:
            erreurs.append(f"scope incohérent pour {nom}")
        if entrees[nom].scope != scopes.TOOL_SCOPES[nom]:
            erreurs.append(f"scope registre incohérent pour {nom}")
    if erreurs:
        raise SystemExit("MANIFESTE REFUSÉ :\n- " + "\n- ".join(erreurs))

    outils = []
    for nom in sorted(specs):
        spec, entree = specs[nom], entrees[nom]
        outils.append({
            "name": nom,
            "statut": entree.statut,  # branche | declare_non_branche
            "scope": scopes.TOOL_SCOPES[nom],
            "approval": scopes.TOOL_APPROVAL[nom],
            "read_only": bool(spec["annotations"].get("readOnlyHint")),
            "cli_command": commande_cli(nom),
            "description": spec["description"],
            "inputSchema": spec["inputSchema"],
            "outputSchema": spec["outputSchema"],
            "annotations": spec["annotations"],
        })
    for service in OUTILS_SERVICE:
        outils.append({**service, "statut": "service_relais",
                       "cli_command": commande_cli(service["name"])})
    outils.sort(key=lambda o: o["name"])

    canoniques = sorted(n for n, e in entrees.items()
                        if e.statut == "canonique")
    compteur = registry.compteur()
    return {
        "format": "yourcut-mcp-manifest/1",
        "etat": "preparation_locale_non_deployee",
        "mcp_unique": "https://quantum-mcp-nlox.vercel.app/mcp",
        "regle": "Aucun outil yourcut.* live avant la dernière étape "
                 "(tout fini et prouvé) ; ce manifeste est la source du "
                 "patch préparé, régénéré le jour du déploiement.",
        "scopes": {
            scopes.SCOPE_READ: scopes.CONSENT_LABELS_FR["yourcut"]["read"],
            scopes.SCOPE_WRITE: scopes.CONSENT_LABELS_FR["yourcut"]["write"],
            "quantum:full": "inclut yourcut (write inclut read)",
            "scope_ne_vaut_pas_approbation": True,
        },
        "compteur_registre": compteur,
        "totaux": {
            "outils_exposes_patch": len(outils),
            "branche": sum(1 for o in outils if o["statut"] == "branche"),
            "declare_non_branche_refus_type": sum(
                1 for o in outils if o["statut"] == "declare_non_branche"),
            "service_relais": len(OUTILS_SERVICE),
            "canonique_non_expose": len(canoniques),
            "lecture": sum(1 for o in outils
                           if o["scope"] == scopes.SCOPE_READ),
            "ecriture": sum(1 for o in outils
                            if o["scope"] == scopes.SCOPE_WRITE),
        },
        "cli": {
            "catalog": "cli.catalog {project:\"yourcut\"} dérive une "
                       "commande par outil exposé (cli-bridge), filtrée "
                       "par scopes ; exige quantum:ecosystem:read.",
            "run": "cli.run {command:\"quantum yourcut <commande>\", "
                   "arguments:{…}} re-contrôle le scope cible et les "
                   "approbations ; aucun shell, aucune récursion cli.*.",
            "commandes": [o["cli_command"] for o in outils],
        },
        "outils": outils,
        "canoniques_non_exposes": canoniques,
        "erreurs_honnetes": [
            "insufficient_scope", "device_not_linked",
            "approval_required", "write_not_available",
            "not_registered_yet (CLI locale, canoniques)",
            "revision_conflict", "bundle_diverged",
        ],
    }


def main() -> int:
    manifeste = construire()
    texte = json.dumps(manifeste, ensure_ascii=False, indent=2,
                       sort_keys=False) + "\n"
    if "--check" in sys.argv[1:]:
        actuel = SORTIE.read_text(encoding="utf-8") if SORTIE.exists() else ""
        if actuel != texte:
            print("ÉCHEC : manifeste commité différent du registre réel ; "
                  "régénérer avec generer-manifest.py")
            return 1
        print(f"OK manifeste à jour : {manifeste['totaux']}")
        return 0
    SORTIE.write_text(texte, encoding="utf-8")
    print(f"Écrit {SORTIE} : {manifeste['totaux']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
