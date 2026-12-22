#!/usr/bin/env python3
"""Prépare (sans déployer) le payload create_deployment Vercel de yourcut/web.

État vérifié le 2026-12-22 via le connecteur Vercel : connecté, équipe
« Nlox » (slug nlox), 2 projets (quantum-mcp, quantum-search), AUCUN projet
YourCut. Le connecteur exige une approbation interactive pour tout
changement : ce script ne déploie rien, il génère les arguments exacts.

Usage :
    python3 docs/qa-captures-2026-12-22/ajouts-fix/preparer-deploiement-vercel.py
    # puis, après approbation de Nlox, la commande affichée par le script.
"""
import base64
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
WEB = REPO / "yourcut" / "web"
OUT = Path("/tmp/yourcut-vercel-deployment-args.json")
TEAM_ID = "team_M9C3GLAAkaXWd1c7Ticho7DA"  # équipe « Nlox », list_teams 2026-12-22
PROJECT = "yourcut-web"

# Fichiers servis au navigateur uniquement (miroir de yourcut/web/.vercelignore).
EXCLUDE_DIRS = {"tests", "__pycache__"}
EXCLUDE_FILES = {"README.md", ".vercelignore", "icons/generate_icons.py"}


def collect():
    files = []
    for path in sorted(WEB.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(WEB).as_posix()
        if EXCLUDE_DIRS & set(path.relative_to(WEB).parts) or rel in EXCLUDE_FILES:
            continue
        files.append({
            "file": rel,
            "data": base64.b64encode(path.read_bytes()).decode("ascii"),
            "encoding": "base64",
        })
    return files


def main():
    files = collect()
    assert any(f["file"] == "index.html" for f in files), "index.html absent"
    assert any(f["file"] == "vercel.json" for f in files), "vercel.json absent"
    args = {
        "teamId": TEAM_ID,
        "requestBody": {
            "name": PROJECT,
            "target": "production",
            "projectSettings": {
                "framework": None,
                "buildCommand": None,
                "installCommand": None,
                "outputDirectory": None,
                "rootDirectory": None,
            },
            "files": files,
        },
    }
    OUT.write_text(json.dumps(args), encoding="utf-8")
    total = sum(len(base64.b64decode(f["data"])) for f in files)
    print(f"{len(files)} fichiers, {total} octets -> {OUT}")
    for f in files:
        print("  " + f["file"])
    print("\nCommande de déploiement (approbation interactive du connecteur requise) :")
    print(f'/opt/hatch/bin/vercel call-tool --name create_deployment '
          f'--arguments-json "$(cat {OUT})"')
    print("\nAlternative CLI Vercel officielle (si installée et connectée par Nlox) :")
    print("cd ~/workspace/YourCut-ai/yourcut/web && vercel deploy --prod "
          "--name yourcut-web --yes")
    print("\nVérification après déploiement :")
    print("curl -sI https://yourcut-web.vercel.app/ | head -5")
    print("curl -s https://yourcut-web.vercel.app/ | grep -o '<title>[^<]*</title>'")
    print("curl -sI https://yourcut-web.vercel.app/service-worker.js | grep -i cache-control")


if __name__ == "__main__":
    main()
