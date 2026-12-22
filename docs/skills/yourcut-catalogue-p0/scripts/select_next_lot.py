#!/usr/bin/env python3
"""Sélecteur déterministe du lot catalogue P0 suivant, sans doublon.

Lecture seule, aucune écriture. Croise trois sources réelles du dépôt :

1. ``docs/catalogue/MATRICE-1320.md`` — les 1 320 fonctionnalités et
   leur statut (``a_creer`` = à créer) ;
2. ``yourcut.mcp.registry`` — le registre gelé : les canoniques du
   cœur 72 pas encore branchés sont les lots P0 restants, dans
   l'ordre du registre ;
3. l'arbre de travail git — un lot dont le nom canonique apparaît
   déjà dans les lignes ajoutées du diff (staged ou non) ou dans un
   fichier non suivi de ``yourcut/`` est **revendiqué** par un autre
   agent : le recoder serait un doublon, on le saute.

Les doublons du catalogue (même fonctionnalité sous deux noms
proposés, ex. ids 876 ``job_set_priority`` et 997
``jobs_set_priority``) sont regroupés par signature de jetons
(singulier/pluriel et ordre effacés, même règle que
``registry.valider_registre``) : un seul outil canonique les couvre.

Sortie JSON sur stdout. Code de retour 0 si un lot libre existe,
3 si tous les canoniques restants sont revendiqués ou bloqués
(``next_lot: null`` + raison exacte, jamais un faux lot inventé).

Usage : ``python3 select_next_lot.py [--repo CHEMIN] [--help]``
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

_ROW_RE = re.compile(
    r"^\|\s*(\d+)\s*\|([^|]*)\|\s*([a-z_]+)\s*\|([^|]*)\|")
_TOOL_RE = re.compile(r"yourcut\.([a-z][a-z0-9_.]*)")

# Bloquants connus des canoniques restants (raison exacte, pas un
# contournement) : publier exige un connecteur plateforme injecté
# par l'hôte, absent du serveur local.
_BLOCKED_PREFIXES = {
    "publish_": "aucun connecteur plateforme injecté côté hôte "
                "(compte/OAuth de l'utilisateur requis) ; ne pas "
                "simuler une publication",
}


def parse_matrix(text: str) -> list[dict]:
    """Lignes de la matrice : id, nom, statut, outils cités."""
    rows = []
    for line in text.splitlines():
        match = _ROW_RE.match(line)
        if not match:
            continue
        fid, name, status, tool_cell = match.groups()
        rows.append({
            "id": int(fid),
            "name": name.strip(),
            "status": status,
            "tools": [t.rstrip(".") for t in _TOOL_RE.findall(tool_cell)],
        })
    return rows


def _singulier(token: str) -> str:
    return token[:-1] if token.endswith("s") and len(token) > 3 else token


def tool_signature(tool: str) -> tuple:
    """Signature anti-doublon : jetons singuliers triés.

    ``job_set_priority`` et ``jobs_set_priority`` ont la même
    signature ; ``job_priority_set`` aussi (ordre effacé) — c'est
    exactement le regroupement voulu : un seul canonique.
    """
    return tuple(sorted(_singulier(t) for t in tool.split("_")))


def duplicate_groups(rows: list[dict]) -> list[dict]:
    """Groupes ``a_creer`` couverts par un même outil (signature)."""
    by_sig: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        if row["status"] != "a_creer":
            continue
        for tool in row["tools"]:
            by_sig[tool_signature(tool)].append(
                {"id": row["id"], "tool": tool})
    groups = []
    for sig, entries in by_sig.items():
        ids = sorted({e["id"] for e in entries})
        if len(ids) > 1:
            groups.append({
                "signature": "_".join(sig),
                "ids": ids,
                "tools": sorted({e["tool"] for e in entries}),
            })
    return sorted(groups, key=lambda g: g["ids"][0])


def claimed_names(repo: Path, names: list[str]) -> dict[str, str]:
    """Noms déjà revendiqués dans l'arbre de travail git.

    Cherche chaque nom dans les lignes ajoutées du diff (staged +
    non staged) et dans les fichiers non suivis sous ``yourcut/``.
    Renvoie ``{nom: preuve}`` ; un nom absent n'est pas revendiqué.
    """
    claimed: dict[str, str] = {}
    if not names:
        return claimed
    try:
        diff = subprocess.run(
            ["git", "-C", str(repo), "diff", "HEAD", "--unified=0",
             "--", "yourcut", "docs"],
            capture_output=True, text=True, timeout=60).stdout
        untracked = subprocess.run(
            ["git", "-C", str(repo), "ls-files", "--others",
             "--exclude-standard", "--", "yourcut"],
            capture_output=True, text=True, timeout=60).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        return claimed
    added = "\n".join(line for line in diff.splitlines()
                      if line.startswith("+")
                      and not line.startswith("+++"))
    for name in names:
        if name in added:
            claimed[name] = "présent dans les lignes ajoutées du diff git"
    for rel in untracked:
        path = repo / rel
        try:
            if path.is_file() and path.stat().st_size < 2_000_000:
                content = path.read_text(errors="ignore")
            else:
                continue
        except OSError:
            continue
        for name in names:
            if name not in claimed and name in content:
                claimed[name] = f"présent dans le fichier non suivi {rel}"
    return claimed


def select(repo: Path) -> dict:
    matrix_path = repo / "docs/catalogue/MATRICE-1320.md"
    rows = parse_matrix(matrix_path.read_text(encoding="utf-8"))
    counts = Counter(r["status"] for r in rows)

    sys.path.insert(0, str(repo))
    try:
        from yourcut.mcp import registry
    finally:
        sys.path.pop(0)
    remaining = [e.nom for e in registry.ENTREES
                 if e.statut == "canonique"]
    claimed = claimed_names(repo, remaining)

    lots = []
    for name in remaining:
        blocked = next((reason for prefix, reason
                        in _BLOCKED_PREFIXES.items()
                        if name.startswith(prefix)), None)
        lots.append({
            "tool": f"yourcut.{name}",
            "claimed": claimed.get(name),
            "blocked": blocked,
            "catalogue_ids_a_creer": sorted({
                r["id"] for r in rows if r["status"] == "a_creer"
                and any(tool_signature(t) == tool_signature(name)
                        for t in r["tools"])}),
        })
    free = [lot for lot in lots
            if not lot["claimed"] and not lot["blocked"]]
    return {
        "matrix_rows": len(rows),
        "matrix_status_counts": dict(sorted(counts.items())),
        "canonical_branched": len(registry.BRANCHES_CANONIQUES),
        "canonical_remaining": lots,
        "duplicate_groups_a_creer": duplicate_groups(rows),
        "next_lot": free[0] if free else None,
        "next_lot_reason_fr": (
            "Premier canonique P0 ni revendiqué dans l'arbre de "
            "travail ni bloqué, dans l'ordre du registre gelé."
            if free else
            "Aucun canonique P0 libre : tous les restants sont "
            "revendiqués par un autre agent ou bloqués (voir "
            "canonical_remaining). Ne pas recoder un lot revendiqué ; "
            "prendre un lot a_creer hors canonique seulement après "
            "réservation de zone, ou attendre l'intégration."),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Lot catalogue P0 suivant sans doublon (JSON).")
    parser.add_argument("--repo", default=".",
                        help="racine du dépôt YourCut (défaut : .)")
    args = parser.parse_args(argv)
    repo = Path(args.repo).resolve()
    if not (repo / "docs/catalogue/MATRICE-1320.md").is_file():
        print(json.dumps({"error": "matrice introuvable sous --repo"},
                         ensure_ascii=False))
        return 2
    report = select(repo)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["next_lot"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
