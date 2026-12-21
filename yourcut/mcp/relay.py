"""Backend local YourCut derrière le MCP Quantum UNIQUE.

Ce n'est PAS un serveur à connecter : l'utilisateur connecte seulement
https://quantum-mcp-nlox.vercel.app/mcp (une auth pour tout
l'écosystème). Ce relais local s'appaire au compte Quantum
(yourcut.pairing_start -> code), puis poll les commandes yourcut.*
dispatchées par le MCP unique, les exécute localement
(read_tools / write_path) et poste les résultats. Token appareil lu
depuis l'environnement, jamais journalisé.
"""
from __future__ import annotations

import json
import os
import urllib.request

BASE = os.environ.get("YOURCUT_MCP_BASE", "https://quantum-mcp-nlox.vercel.app")
CAPABILITIES = ["project_list", "project_get", "timeline_get", "asset_list",
                "history_list", "render_status", "qa_report",
                "plan_preview", "plan_apply"]


def _post(path, payload, token=None, opener=None):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})},
        method="POST")
    open_fn = opener or urllib.request.urlopen
    with open_fn(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def claim(code, device_name="YourCut local", opener=None):
    return _post("/yourcut/pair/claim",
                 {"code": code, "device_name": device_name,
                  "capabilities": CAPABILITIES}, opener=opener)


def poll_once(device_id, token, execute, opener=None):
    """Un cycle: poll -> exécute au plus une commande -> poste résultat."""
    data = _post("/yourcut/device/poll", {"device_id": device_id,
                                          "capabilities": CAPABILITIES},
                 token=token, opener=opener)
    cmd = data.get("command") or (data.get("commands") or [None])[0]
    if not cmd:
        return {"status": "idle"}
    action = cmd.get("action") or cmd.get("tool", "").removeprefix("yourcut.")
    if action not in CAPABILITIES:
        result, ok = {"error": {"code": "unsupported_action"}}, False
    else:
        try:
            result, ok = execute(action, cmd.get("args") or {}), True
        except Exception as exc:  # erreur typée, jamais de traceback/chemin
            result, ok = {"error": {"code": getattr(exc, "code", "backend_error")}}, False
    _post("/yourcut/device/result",
          {"device_id": device_id, "command_id": cmd.get("command_id") or cmd.get("id"),
           "ok": ok, "result": result}, token=token, opener=opener)
    return {"status": "done" if ok else "failed", "action": action}
