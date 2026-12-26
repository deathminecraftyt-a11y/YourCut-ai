#!/usr/bin/env python3
"""Génère le manifeste CLI/MCP des 7 modes depuis le registre.

Source unique : ``yourcut/registry/features.json``. Le manifeste
``cli_manifest.json`` liste, pour chaque fonctionnalité branchée,
la commande CLI générée, l'outil MCP, la commande web et les
paramètres — de quoi brancher CLI et MCP Quantum unique sans
audit complet à chaque actualisation.

    python3 yourcut/registry/generate_cli_manifest.py           # écrit
    python3 yourcut/registry/generate_cli_manifest.py --check   # vérifie
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
REGISTRE = ICI / "features.json"
SORTIE = ICI / "cli_manifest.json"


def construire() -> dict:
    registre = json.loads(REGISTRE.read_text(encoding="utf-8"))
    commandes = []
    for f in registre["features"]:
        commandes.append({
            "id": f["id"],
            "mode": f["mode"],
            "description_fr": f["description_fr"],
            "cli_command": f["cli_command"],
            "cli_status": f["cli_status"],
            "mcp_tool": f["mcp_tool"],
            "mcp_status": f["mcp_status"],
            "web_command": f["web_command"],
            "status": f["status"],
            "parameters": [
                {"name": p["name"], "type": p["type"],
                 "required": p["required"],
                 "default": p["default"],
                 **({"values": p["values"]}
                    if "values" in p else {})}
                for p in f["parameters"]],
            "export": f["export"],
        })
    return {
        "schema": "yourcut.cli-manifest/1",
        "generated_from": "yourcut/registry/features.json",
        "updated": registre["updated"],
        "counts": {
            "features": len(commandes),
            "mcp_tools_wired": len({
                c["mcp_tool"] for c in commandes
                if c["mcp_tool"]
                and c["mcp_status"] == "branche_prouve"}),
            "cli_commands": sum(
                1 for c in commandes if c["cli_command"]),
        },
        "commands": commandes,
    }


def main(argv: list[str]) -> int:
    manifeste = construire()
    texte = json.dumps(manifeste, ensure_ascii=False, indent=2) + "\n"
    if "--check" in argv:
        actuel = (SORTIE.read_text(encoding="utf-8")
                  if SORTIE.is_file() else "")
        if actuel != texte:
            print("DÉRIVE : cli_manifest.json != features.json. "
                  "Régénérer : python3 "
                  "yourcut/registry/generate_cli_manifest.py")
            return 1
        print(f"OK manifeste CLI à jour : "
              f"{manifeste['counts']['features']} entrées")
        return 0
    SORTIE.write_text(texte, encoding="utf-8")
    print(f"écrit {SORTIE.name} : "
          f"{manifeste['counts']['features']} entrées, "
          f"{manifeste['counts']['cli_commands']} commandes CLI")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
