"""Backend local YourCut derrière le MCP Quantum UNIQUE.

Ce n'est PAS un serveur à connecter : l'utilisateur connecte seulement
https://quantum-mcp-nlox.vercel.app/mcp (une auth pour tout
l'écosystème). Ce relais local s'appaire au compte Quantum
(yourcut.pairing_start -> code), puis poll les commandes yourcut.*
dispatchées par le MCP unique, les exécute localement
(read_tools / write_path) et poste les résultats. Token appareil lu
depuis l'environnement, jamais journalisé.

Durcissement (revue T1c) : base HTTPS imposée (http seulement en
local), redirections refusées (urllib recopie l'en-tête Authorization
vers l'hôte de destination, y compris en http), réponses bornées et
validées, aucune exécution sans command_id corrélable, code d'erreur
assaini avant envoi.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from yourcut.mcp.guard import is_raw_dispatch_name, raw_argument_key

CAPABILITIES = ["project_list", "project_get", "timeline_get", "asset_list",
                "history_list", "render_status", "qa_report",
                "plan_preview", "plan_apply"]

_MAX_RESPONSE_BYTES = 8 * 1024 * 1024
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_ERROR_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


class RelayError(Exception):
    """Refus typé du relais ; ``code`` stable, sans secret ni chemin."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _validate_base(raw):
    """Base du MCP : https partout, http seulement en boucle locale.

    Refuse identifiants dans l'URL, query et fragment : le token
    appareil et le code d'appairage ne doivent partir qu'en TLS vers
    l'hôte configuré. La valeur refusée n'est jamais réaffichée.
    """
    if not isinstance(raw, str) or not raw.strip():
        raise RelayError("invalid_base")
    base = raw.strip().rstrip("/")
    if any(ord(ch) < 0x20 or ch == " " for ch in base):
        raise RelayError("invalid_base")
    parts = urllib.parse.urlsplit(base)
    if (parts.username or parts.password or parts.query or parts.fragment
            or not parts.hostname):
        raise RelayError("invalid_base")
    if parts.scheme == "https":
        return base
    if parts.scheme == "http" and parts.hostname in _LOCAL_HOSTS:
        return base
    raise RelayError("invalid_base")


BASE = _validate_base(
    os.environ.get("YOURCUT_MCP_BASE", "https://quantum-mcp-nlox.vercel.app"))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse toute redirection : l'API répond en direct ou échoue.

    Sans ceci, urllib suit 301/302/303 en recopiant Authorization
    (seuls Content-* sont retirés) vers n'importe quel hôte http(s),
    ce qui livrerait le token appareil à un tiers.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(
            req.full_url, code, "redirect_refused", headers, fp)


_DEFAULT_OPENER = urllib.request.build_opener(_NoRedirect())


def _check_text(value, max_len):
    return (isinstance(value, str) and bool(value.strip())
            and len(value) <= max_len
            and not any(ord(ch) < 0x20 for ch in value))


def _post(path, payload, token=None, opener=None):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})},
        method="POST")
    open_fn = opener or _DEFAULT_OPENER.open
    with open_fn(req, timeout=30) as resp:
        raw = resp.read(_MAX_RESPONSE_BYTES + 1)
    if len(raw) > _MAX_RESPONSE_BYTES:
        raise RelayError("response_too_large")
    try:
        data = json.loads(raw.decode())
    except (ValueError, UnicodeDecodeError):
        raise RelayError("invalid_response") from None
    if not isinstance(data, dict):
        raise RelayError("invalid_response")
    return data


def claim(code, device_name="YourCut local", opener=None):
    if not _check_text(code, 128) or not _check_text(device_name, 128):
        raise RelayError("invalid_argument")
    return _post("/yourcut/pair/claim",
                 {"code": code, "device_name": device_name,
                  "capabilities": CAPABILITIES}, opener=opener)


def _safe_error_code(exc):
    code = getattr(exc, "code", None)
    if isinstance(code, str) and _ERROR_CODE_RE.match(code):
        return code
    return "backend_error"


def poll_once(device_id, token, execute, opener=None):
    """Un cycle: poll -> exécute au plus une commande -> poste résultat."""
    if not _check_text(device_id, 128) or not _check_text(token, 4096):
        raise RelayError("invalid_argument")
    data = _post("/yourcut/device/poll", {"device_id": device_id,
                                          "capabilities": CAPABILITIES},
                 token=token, opener=opener)
    cmd = data.get("command")
    if cmd is None:
        commands = data.get("commands")
        if commands is None:
            return {"status": "idle"}
        if not isinstance(commands, list):
            return {"status": "failed", "error": "invalid_command"}
        cmd = commands[0] if commands else None
        if cmd is None:
            return {"status": "idle"}
    if not isinstance(cmd, dict):
        return {"status": "failed", "error": "invalid_command"}
    command_id = cmd.get("command_id") or cmd.get("id")
    if not _check_text(command_id, 128):
        # Sans id corrélable, exécuter (plan_apply !) puis ne pas
        # pouvoir poster le résultat exposerait à une réémission et
        # donc à une double exécution. On n'exécute rien.
        return {"status": "failed", "error": "invalid_command"}
    action = cmd.get("action")
    tool = cmd.get("tool")
    if not isinstance(action, str) or not action:
        action = tool.removeprefix("yourcut.") if isinstance(tool, str) else ""
    args = cmd.get("args") or {}
    # Garde allowlist (guard.py) : command_run/ui_*/shell et alias
    # refusés avant l'exécuteur, y compris via le champ tool quand
    # l'action paraît légitime (dispatch incohérent = refus).
    if is_raw_dispatch_name(action) or is_raw_dispatch_name(tool):
        result, ok = {"error": {"code": "raw_command_refused"}}, False
    elif action not in CAPABILITIES:
        result, ok = {"error": {"code": "unsupported_action"}}, False
    elif isinstance(args, dict) and raw_argument_key(args) is not None:
        result, ok = {"error": {"code": "raw_command_refused"}}, False
    elif not isinstance(args, dict):
        result, ok = {"error": {"code": "invalid_argument"}}, False
    else:
        try:
            result, ok = execute(action, args), True
        except Exception as exc:  # erreur typée, jamais de traceback/chemin
            result, ok = {"error": {"code": _safe_error_code(exc)}}, False
        else:
            # Un résultat non sérialisable/énorme empêcherait de poster
            # l'issue d'une action déjà exécutée : on poste une erreur
            # typée à la place plutôt que de planter sans résultat.
            try:
                if len(json.dumps(result).encode()) > _MAX_RESPONSE_BYTES:
                    raise ValueError("result_too_large")
            except (TypeError, ValueError):
                result, ok = {"error": {"code": "invalid_result"}}, False
    _post("/yourcut/device/result",
          {"device_id": device_id, "command_id": command_id,
           "ok": ok, "result": result}, token=token, opener=opener)
    return {"status": "done" if ok else "failed", "action": action}
