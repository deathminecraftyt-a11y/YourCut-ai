#!/usr/bin/env python3
"""Gestionnaire file catalogue : 10 managers logiques, zones 15 agents chacun.
Checkpoint sans perte : état par agent, manquants réattribués en tête de file."""
import json, pathlib, collections
root = pathlib.Path(__file__).resolve().parents[2]
cat = root / "docs/catalogue"
slices = json.loads((cat / "slices-150.json").read_text())
managers = []
for m in range(10):
    zone = slices[m*15:(m+1)*15]
    done, missing, invalid = [], [], []
    for s in zone:
        p = cat / "agents" / f"agent-{s['agent']:03d}.json"
        if not p.exists():
            missing.append(s["agent"]); continue
        try:
            data = json.loads(p.read_text())
            rows = data if isinstance(data, list) else data.get("features", data.get("entries", []))
            ids = sorted(int(r["id"]) for r in rows)
            want = sorted(f["id"] for f in s["features"])
            (done if ids == want else invalid).append(s["agent"])
        except Exception:
            invalid.append(s["agent"])
    managers.append({"manager": m+1, "zone_agents": [zone[0]["agent"], zone[-1]["agent"]],
                     "done": done, "missing_reassigned_next": missing, "invalid_to_fix": invalid,
                     "next_task": "audit qualité" if not missing and not invalid else "relancer agents manquants/invalides"})
out = {"managers": managers,
       "agents_done": sum(len(m["done"]) for m in managers),
       "agents_missing": sum(len(m["missing_reassigned_next"]) for m in managers),
       "agents_invalid": sum(len(m["invalid_to_fix"]) for m in managers)}
(cat / "managers").mkdir(exist_ok=True)
(cat / "managers" / "queue.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
print(json.dumps({k: out[k] for k in ("agents_done", "agents_missing", "agents_invalid")}))
