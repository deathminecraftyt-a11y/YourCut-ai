#!/usr/bin/env bash
# YourCut AI by Quantum — test négatif P0-2 : portes Craft brutes fermées
# dans les binaires livrés (release). Pour chaque CLI helper privé fourni,
# lance son MCP headless AVEC l'ancien opt-in env posé
# (YOURCUT_CRAFT_RAW_COMMANDS=1) et prouve que :
#   1. tools/list ne contient aucun outil brut (command_run, batch,
#      execute*, run_script, control, ui_* mutant, click/drag/key…) ;
#   2. tools/call direct sur chaque nom brut est rejeté (erreur) ;
#   3. un outil typé d'inspection répond toujours.
# Usage : scripts/test-craft-raw-doors.sh CHEMIN_CLI [CHEMIN_CLI...]
#   (filmcraft/effectcraft/soundcraft CLI, noms internes ou visibles ;
#    l'app est déduite du nom de fichier : *montage*|*film*,
#    *effets*|*effect*, *audio*|*sound*)
# Sortie non nulle au premier échec. Aucun fichier projet n'est créé :
# les appels bruts rejetés n'ont aucun effet.
set -euo pipefail

[ $# -ge 1 ] || { echo "usage: $0 CHEMIN_CLI [CHEMIN_CLI...]" >&2; exit 2; }
command -v python3 >/dev/null || { echo "python3 requis" >&2; exit 2; }

for cli in "$@"; do
  [ -x "$cli" ] || { echo "ERREUR: CLI non exécutable: $cli" >&2; exit 1; }
  base="$(basename "$cli")"
  case "$base" in
    *montage*|*film*) app=film ;;
    *effets*|*effect*) app=effect ;;
    *audio*|*sound*) app=sound ;;
    *) echo "ERREUR: app indéductible du nom $base (montage/effets/audio)" >&2; exit 1 ;;
  esac
  echo "== $app : $cli (opt-in env posé, doit rester fermé)"
  YOURCUT_CRAFT_RAW_COMMANDS=1 python3 - "$cli" "$app" <<'PY'
import json, subprocess, sys

cli, app = sys.argv[1], sys.argv[2]
RAW = {
    "film": ["command_run", "command_batch", "ui_click", "ui_drag", "ui_key", "ui_type", "ui_control"],
    "effect": ["execute_command", "command_run", "batch", "command_batch", "run_script",
               "control", "script_ui", "ui_click", "ui_drag", "ui_key", "ui_type", "ui_set"],
    "sound": ["execute", "batch", "ui_set", "menu_invoke", "click", "drag", "key"],
}[app]
TYPED = {"film": "doc_inspect", "effect": "doc_inspect", "sound": "inspect_session"}[app]

msgs = [
    {"jsonrpc": "2.0", "id": 0, "method": "initialize",
     "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "test-craft-raw-doors", "version": "1"}}},
    {"jsonrpc": "2.0", "method": "notifications/initialized"},
    {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
]
for i, name in enumerate(RAW):
    msgs.append({"jsonrpc": "2.0", "id": 10 + i, "method": "tools/call",
                 "params": {"name": name, "arguments": {}}})
msgs.append({"jsonrpc": "2.0", "id": 99, "method": "tools/call",
             "params": {"name": TYPED, "arguments": {}}})
payload = "".join(json.dumps(m) + "\n" for m in msgs)

proc = subprocess.run([cli, "mcp", "--headless"], input=payload,
                      capture_output=True, text=True, timeout=120)
replies = {}
for line in proc.stdout.splitlines():
    line = line.strip()
    if not line.startswith("{"):
        continue
    try:
        r = json.loads(line)
    except json.JSONDecodeError:
        continue
    if isinstance(r.get("id"), int):
        replies[r["id"]] = r

def fail(msg):
    print(f"ÉCHEC {app}: {msg}", file=sys.stderr)
    print(proc.stdout[-2000:], file=sys.stderr)
    print(proc.stderr[-2000:], file=sys.stderr)
    sys.exit(1)

if 1 not in replies:
    fail("pas de réponse tools/list")
tools = replies[1].get("result", {}).get("tools", [])
names = [t.get("name") for t in tools]
leaked = [n for n in RAW if n in names]
if leaked:
    fail(f"outils bruts listés malgré fermeture: {leaked}")
print(f"   tools/list: {len(names)} outils, 0 brut ({', '.join(RAW)} absents)")

for i, name in enumerate(RAW):
    r = replies.get(10 + i)
    if r is None:
        fail(f"pas de réponse pour tools/call {name}")
    result = r.get("result") or {}
    if "error" not in r and result.get("isError") is not True:
        fail(f"tools/call {name} accepté: {r}")
print(f"   tools/call: {len(RAW)}/{len(RAW)} noms bruts rejetés")

r = replies.get(99)
if r is None or "error" in r or (r.get("result") or {}).get("isError") is True:
    fail(f"outil typé {TYPED} cassé: {r}")
print(f"   outil typé {TYPED}: répond")
PY
done
echo "OK portes Craft brutes fermées (list+call, opt-in env sans effet)"
