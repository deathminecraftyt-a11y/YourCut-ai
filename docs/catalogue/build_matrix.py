#!/usr/bin/env python3
"""Matrice couverture 1323 sans perte depuis docs/catalogue/agents/agent-*.json

ATTENTION (intégration wave6, 2026-12-28) : NE PAS régénérer MATRICE-1320.md
avec ce script sans réconciliation : il repart des JSON agents (compteur
prouvees_ia 1053, distinct de la parité MD 1262) et effacerait la formulation
manuelle, les notes de lots et les promotions MD-only des vagues précédentes.
1320 lignes du catalogue d'origine + 3 lignes Lottie 1321-1323 ajoutées
par décision D1b Nlox 2026-12-23 22:50 CET (voir agent-151.json)."""
import json, pathlib, collections, hashlib, sys, re
root = pathlib.Path(__file__).resolve().parents[2]
cat = root / "docs/catalogue"
src = cat / "catalogue-fonctionnalites-1320.md"
sha = hashlib.sha256(src.read_bytes()).hexdigest()
slices = json.loads((cat / "slices-150.json").read_text())
expected = {}
for s in slices:
    for f in s["features"]:
        expected[f["id"]] = {**f, "agent": s["agent"]}
entries = {}
invalid = []
for p in sorted((cat / "agents").glob("agent-*.json")):
    try:
        data = json.loads(p.read_text())
        rows = data if isinstance(data, list) else data.get("features", data.get("entries", []))
        for r in rows:
            entries[int(r["id"])] = r
    except Exception as e:
        invalid.append(f"{p.name}: {e}")
reserve44 = sorted(fid for fid, r in entries.items()
                   if r.get("status") == "disponible_prouvee_ia" and "NOT_WIRED" in str(r.get("evidence", "")))
reserve8 = sorted(fid for fid, r in entries.items()
                  if fid not in reserve44 and r.get("status") == "disponible_prouvee_ia"
                  and re.search(r"(?:puis|avant) disponible_prouvee_ia", str(r.get("next_action", ""))))
proven = sum(1 for r in entries.values() if r.get("status") == "disponible_prouvee_ia")
borne = proven - len(reserve44) - len(reserve8)
statuses = collections.Counter()
EXTRA = {1321: {"domain": "31. Lottie (ajout D1b 2026-12-23)", "name": "Importation d'animation Lottie (.json/.lottie).", "agent": 151},
         1322: {"domain": "31. Lottie (ajout D1b 2026-12-23)", "name": "Exportation Lottie (JSON / dotLottie).", "agent": 151},
         1323: {"domain": "31. Lottie (ajout D1b 2026-12-23)", "name": "Rendu d'une composition Lottie dans la timeline.", "agent": 151}}
expected.update(EXTRA)
lines = ["# Matrice de couverture YourCut — 1323 fonctionnalités", "",
         f"Source SHA256 `{sha}` — générée sans perte, une ligne par fonctionnalité.", "",
         f"> Formulation seule permise : « {proven}/1323 harnais local, réserve {len(reserve44)}+{len(reserve8)} incluse, non auditée ligne par ligne, borne extrême {borne} », jamais « utilisable par l'IA ».",
         f"> Réserve {len(reserve44)} (statut disponible_prouvee_ia mais evidence contient NOT_WIRED) : {', '.join(map(str, reserve44))}.",
         f"> Réserve {len(reserve8)} (next_action dit « puis/avant disponible_prouvee_ia », hors réserve précédente) : {', '.join(map(str, reserve8))}.",
         "> Signal textuel issu des JSON sources, pas un verdict ligne par ligne ; aucun verdict Claude consigné ici.", ""]
missing = []
by_domain = collections.defaultdict(list)
for fid in range(1, 1324):
    exp = expected[fid]
    r = entries.get(fid)
    if not r:
        missing.append(fid)
        status, evidence, tool, nxt = "en_attente_agent", "", "", "agent en cours"
    else:
        status = r.get("status", "inconnu")
        evidence = str(r.get("evidence", ""))[:160].replace("|", "/").replace("\n", " ")
        tool = str(r.get("ai_tool", "")).replace("|", "/")
        nxt = str(r.get("next_action", ""))[:160].replace("|", "/").replace("\n", " ")
    statuses[status] += 1
    by_domain[exp["domain"]].append(
        f"| {fid} | {exp['name'].replace('|','/')} | {status} | {tool} | {evidence} | {nxt} | agent {exp['agent']} |")
lines += ["## Totaux", ""] + [f"- {k} : {v}" for k, v in sorted(statuses.items())] + [""]
for domain in sorted(by_domain, key=lambda d: int(d.split('.')[0])):
    lines += [f"## {domain}", "", "| id | fonctionnalité | statut | outil IA | preuve | prochaine action | agent |",
              "|---|---|---|---|---|---|---|"] + by_domain[domain] + [""]
(cat / "MATRICE-1320.md").write_text("\n".join(lines))
print(json.dumps({"total": 1323, "classified": 1323 - len(missing), "missing": len(missing),
                  "invalid_files": invalid, "statuses": dict(statuses)}, ensure_ascii=False))
sys.exit(0 if not missing and not invalid else 2)
