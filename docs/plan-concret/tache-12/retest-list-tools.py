#!/usr/bin/env python3
"""Retest live PRÉPARÉ pour le jour du déploiement YourCut dans le MCP
Quantum unique (tâche 12, dernière étape). NE PAS lancer avant le
déploiement : aujourd'hui il doit échouer proprement (aucun yourcut.*
live), ce qui est l'état voulu.

Ordre obligatoire (connecteur custom.quantum-mcp) :
  1. ecosystem.guide (dossier obligatoire) — version + exemples ;
  2. list-tools authentifié — parité avec le manifeste régénéré ;
  3. cli.catalog {project:"yourcut"} — commandes quantum yourcut … ;
  4. cli.run lecture (quantum yourcut status) — device_not_linked
     honnête accepté sans appareil lié, jamais un faux succès ;
  5. refus : cli.run écriture sans approbation doit être refusé.

Usage : python3 retest-list-tools.py [--manifest chemin]
Sortie : une ligne PASS/FAIL par contrôle, code retour 0 si tout passe.
Aucun secret dans les arguments ; le token reste dans le coffre Muse
via bin/client.py du connecteur.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

CLIENT = Path.home() / "workspace/custom-connectors/custom.quantum-mcp/bin/client.py"
MANIFEST_DEFAUT = Path(__file__).with_name("yourcut-mcp-manifest.json")

echecs = []


def controle(nom: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'} {nom}" + (f" — {detail}" if detail else ""))
    if not ok:
        echecs.append(nom)


def appeler(outil: str, arguments: dict) -> dict:
    with tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(arguments, f)
        chemin = f.name
    proc = subprocess.run(
        [sys.executable, str(CLIENT), "call-tool", "--name", outil,
         "--arguments-file", chemin],
        capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"{outil}: {proc.stderr.strip()[:300]}")
    return json.loads(proc.stdout)


def texte_resultat(reponse: dict) -> dict:
    """Extrait le JSON métier d'une réponse MCP (structuredContent ou texte)."""
    resultat = reponse.get("result", reponse)
    if isinstance(resultat.get("structuredContent"), dict):
        return resultat["structuredContent"]
    for bloc in resultat.get("content", []):
        if bloc.get("type") == "text":
            try:
                return json.loads(bloc["text"])
            except ValueError:
                return {"texte": bloc["text"]}
    return resultat


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", default=str(MANIFEST_DEFAUT))
    args = parser.parse_args()
    manifeste = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    attendus = {o["name"] for o in manifeste["outils"]}

    # 1. Guide obligatoire avant tout autre outil.
    guide = texte_resultat(appeler("ecosystem.guide", {}))
    controle("ecosystem.guide répond", bool(guide),
             str(guide.get("version", guide.get("guide_version", "?"))))

    # 2. list-tools : parité exacte des yourcut.* avec le manifeste.
    proc = subprocess.run([sys.executable, str(CLIENT), "list-tools"],
                          capture_output=True, text=True, timeout=120)
    controle("list-tools exit 0", proc.returncode == 0,
             proc.stderr.strip()[:200])
    noms = set()
    for ligne in proc.stdout.splitlines():
        for mot in ligne.replace(",", " ").split():
            if "." in mot and mot.replace(".", "").replace("_", "").islower():
                noms.add(mot.strip("\"'[]"))
    yourcut_live = {n for n in noms if n.startswith("yourcut.")}
    controle("parité yourcut.* list-tools == manifeste",
             yourcut_live == attendus,
             f"live={len(yourcut_live)} attendu={len(attendus)} "
             f"manquants={sorted(attendus - yourcut_live)[:5]} "
             f"en_trop={sorted(yourcut_live - attendus)[:5]}")

    # 3. cli.catalog filtré yourcut = commandes du manifeste.
    catalogue = texte_resultat(appeler("cli.catalog", {"project": "yourcut"}))
    commandes = {c.get("command") for c in catalogue.get("commands", [])}
    controle("cli.catalog yourcut == manifeste",
             commandes == set(manifeste["cli"]["commandes"]),
             f"live={len(commandes)} attendu={len(manifeste['cli']['commandes'])}")

    # 4. cli.run lecture : succès réel ou device_not_linked honnête.
    statut = texte_resultat(appeler("cli.run", {
        "command": "quantum yourcut status", "arguments": {}}))
    honnete = statut.get("status") in ("ok", "device_not_linked") or \
        statut.get("error", {}).get("code") == "device_not_linked" or \
        "device_not_linked" in json.dumps(statut)
    controle("cli.run quantum yourcut status honnête", honnete,
             json.dumps(statut)[:200])

    # 5. Écriture sans approbation : refus obligatoire, rien appliqué.
    refus = texte_resultat(appeler("cli.run", {
        "command": "quantum yourcut pairing-start", "arguments": {}}))
    controle("écriture sans approbation refusée",
             "approval" in json.dumps(refus).lower()
             or refus.get("status") in ("approval_required", "refused"),
             json.dumps(refus)[:200])

    print("RÉSULTAT :", "TOUT PASSE" if not echecs else f"ÉCHECS {echecs}")
    return 0 if not echecs else 1


if __name__ == "__main__":
    raise SystemExit(main())
