#!/usr/bin/env python3
"""Matrice couverture 1320 sans perte depuis docs/catalogue/agents/agent-*.json"""
import json, pathlib, collections, hashlib, sys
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
statuses = collections.Counter()
lines = ["# Matrice de couverture YourCut — 1320 fonctionnalités", "",
         f"Source SHA256 `{sha}` — générée sans perte, une ligne par fonctionnalité.", ""]
missing = []
by_domain = collections.defaultdict(list)
for fid in range(1, 1321):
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
print(json.dumps({"total": 1320, "classified": 1320 - len(missing), "missing": len(missing),
                  "invalid_files": invalid, "statuses": dict(statuses)}, ensure_ascii=False))
sys.exit(0 if not missing and not invalid else 2)
