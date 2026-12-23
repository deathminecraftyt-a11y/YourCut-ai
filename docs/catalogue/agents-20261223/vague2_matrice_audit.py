#!/usr/bin/env python3
"""Vague2 agent-10 : audit matrice 1320 vs registre 83 + modules vague2.
Lecture seule : ne modifie ni MATRICE-1320.md ni aucun code partagé.
Sortie JSON sur stdout. Lancer depuis ~/workspace/YourCut-ai.
"""
import collections, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from yourcut.mcp import registry  # noqa: E402

rows, section = [], None
for line in (ROOT / "docs/catalogue/MATRICE-1320.md").read_text(encoding="utf-8").splitlines():
    if line.startswith("## ") and not line.startswith("## Totaux"):
        section = line[3:].strip()
    m = re.match(r"\| (\d+) \| (.*?) \| (\w+) \| (.*?) \| (.*?) \| (.*?) \|", line)
    if m:
        rows.append(dict(id=int(m.group(1)), nom=m.group(2), statut=m.group(3),
                         outil=m.group(4), preuve=m.group(5), action=m.group(6),
                         section=section))

classes = collections.Counter(r["statut"] for r in rows)
ids = [r["id"] for r in rows]
branches = {e.nom for e in registry.ENTREES if e.statut == "branche"}
val = registry.valider_matrice(
    [{"id": r["id"], "status": r["statut"], "ai_tool": r["outil"]} for r in rows])

def outils(r):
    return re.findall(r"yourcut\.([a-z][a-z0-9_.]*)", r["outil"])

par_statut_branche = {}
for st in classes:
    sel = [r for r in rows if r["statut"] == st]
    par_statut_branche[st] = {
        "total": len(sel),
        "cite_au_moins_un_branche": sum(1 for r in sel if set(outils(r)) & branches),
        "tous_outils_branches": sum(1 for r in sel if outils(r) and set(outils(r)) <= branches),
        "aucun_outil_branche": sum(1 for r in sel if not (set(outils(r)) & branches)),
    }

prouvees = [r for r in rows if r["statut"] == "disponible_prouvee_ia"]
manifeste = json.loads((ROOT / "docs/mcp-quantum/manifeste.json").read_text(encoding="utf-8"))

# Modules vague2 disjoints : références hors module+tests = branchement ?
modules = {}
for nom in ["soundcraft_session_ops", "soundcraft_mixer_ops", "soundcraft_midi_ops",
            "soundcraft_bounce_qa", "filmcraft_timeline_ops"]:
    refs = [str(p.relative_to(ROOT)) for p in (ROOT / "yourcut").rglob("*.py")
            if nom in p.read_text(encoding="utf-8", errors="ignore")
            and p.name != f"{nom}.py" and "tests" not in p.parts]
    tests = list((ROOT / "yourcut/mcp/tests").glob(f"test_*{nom}*.py")) + \
        list((ROOT / "yourcut/mcp/tests").glob("test_filmcraft_timeline_vague2.py")) \
        if nom == "filmcraft_timeline_ops" else \
        list((ROOT / "yourcut/mcp/tests").glob(f"test_*{nom}*.py"))
    modules[nom] = {
        "lignes": len((ROOT / f"yourcut/mcp/{nom}.py").read_text(encoding="utf-8").splitlines()),
        "refs_hors_module_et_tests": refs,
        "tests": {t.name: t.read_text(encoding="utf-8").count("def test") for t in tests},
    }

# Divergence JSON (source lue par test_registry) vs MD
json_classes = collections.Counter()
for f in sorted((ROOT / "docs/catalogue/agents").glob("agent-*.json")):
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        continue
    items = data if isinstance(data, list) else data.get("features", data.get("entries", []))
    for it in items if isinstance(items, list) else []:
        if isinstance(it, dict) and it.get("status"):
            json_classes[it["status"]] += 1

print(json.dumps({
    "matrice": {"lignes": len(rows), "ids_min_max": [min(ids), max(ids)],
                "ids_uniques": len(set(ids)), "classes": dict(classes),
                "sections": len({r["section"] for r in rows})},
    "registre_compteur": registry.compteur(),
    "manifeste_counts": manifeste.get("counts", {}),
    "valider_matrice": val,
    "croisement_par_statut": par_statut_branche,
    "prouvees": {"lignes": len(prouvees),
                 "outils_distincts": sorted({o for r in prouvees for o in outils(r)}),
                 "id1010": next((r for r in rows if r["id"] == 1010), None)},
    "codee_citant_branche_ids": [r["id"] for r in rows
        if r["statut"] == "codee_non_prouvee" and set(outils(r)) & branches],
    "a_creer_citant_branche_ids": [r["id"] for r in rows
        if r["statut"] == "a_creer" and set(outils(r)) & branches],
    "a_creer_citant_branche_detail": [
        {"id": r["id"], "nom": r["nom"], "outil": r["outil"], "preuve": r["preuve"][:160]}
        for r in rows if r["statut"] == "a_creer" and set(outils(r)) & branches],
    "outils_branches_jamais_cites": sorted(
        branches - {o for r in rows for o in outils(r)}),
    "mentions_perimees": {
        "mcp_non_deploye": [r["id"] for r in rows if "non deploy" in r["action"].lower()
                            or "non déploy" in r["action"].lower()],
        "not_wired_preuve": [r["id"] for r in rows if "_NOT_WIRED" in r["preuve"]],
    },
    "json_agents_classes": dict(json_classes),
    "modules_vague2": modules,
}, ensure_ascii=False, indent=1, default=str))
