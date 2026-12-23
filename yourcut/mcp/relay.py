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

Capacités : dérivées de la table des scopes
(``scopes.TOOL_SCOPES`` ; 92 outils au 2026-12-23 (L15 proxies +
L16 multicam + L18 Lottie, 85 -> 88 -> 90 -> 92) : 42 lecture +
50 écriture, canoniques
34/34, manifeste
``docs/mcp-quantum/manifeste.json`` régénéré et ``--check`` vert),
jamais recopiées à la main — un outil qui entre/sort de la table
entre/sort du relais dans le même lot. Aucun ``plan_apply``
inventé : l'écriture distante passe par les outils réels
(``plan_preview`` puis outil d'écriture avec plan approuvé
localement, ou ``approval_request_id``), voir ``relay_service``.
Les 17 candidats hors cœur ne sont **pas** annoncés : fail-closed
tant que l'alignement registre/scopes/serveur n'est pas cohérent.
Publication via relais = paquet local approuvé localement
(``publish_create``, aucun envoi) ou refus sans connecteur.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from yourcut.mcp.guard import is_raw_dispatch_name, raw_argument_key
from yourcut.mcp.scopes import TOOL_SCOPES

# Actions dispatchables = outils enregistrés sûrs de la table des
# scopes, préfixe yourcut. retiré (format d'action du relais).
CAPABILITIES = [name.removeprefix("yourcut.") for name in TOOL_SCOPES]

_MAX_RESPONSE_BYTES = 8 * 1024 * 1024
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_ERROR_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


class RelayError(Exception):
    """Refus typé du relais ; ``code`` stable, sans secret ni chemin.

    ``details`` (optionnel) porte uniquement les métadonnées
    d'approbation nécessaires au flux distant — ``approval_request_id``
    à réémettre après approbation locale, niveau, champs manquants —
    assainies par :func:`_safe_error_details` avant tout envoi.
    """

    def __init__(self, code, details=None):
        super().__init__(code)
        self.code = code
        self.details = details if isinstance(details, dict) else {}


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


# Codes d'erreur serveur relayables tels quels (contrat tâche 12c,
# docs/plan-concret/tache-12c-revocation.md). Tout autre code/corps
# d'erreur HTTP devient ``http_error`` : jamais de message serveur,
# chemin ou secret recopié dans une exception locale/journal.
_SERVER_ERROR_CODES = frozenset({
    "device_revoked", "device_not_linked", "device_paused",
    "pairing_code_invalid", "pairing_code_expired",
    "pairing_code_used", "pairing_rate_limited",
    "unauthorized", "forbidden", "invalid_argument",
    "command_not_found", "command_expired",
})


def _http_error_code(exc):
    """Code typé d'une réponse HTTP d'erreur, corps borné + allowlist."""
    try:
        raw = exc.read(_MAX_RESPONSE_BYTES + 1)
        data = json.loads(raw.decode()) if len(raw) <= _MAX_RESPONSE_BYTES \
            else {}
    except Exception:
        data = {}
    code = None
    if isinstance(data, dict):
        error = data.get("error")
        code = error.get("code") if isinstance(error, dict) else data.get("code")
    if isinstance(code, str) and code in _SERVER_ERROR_CODES:
        return code
    if getattr(exc, "code", None) in (401, 403) and code is None:
        return "unauthorized"
    return "http_error"


def _post(path, payload, token=None, opener=None):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})},
        method="POST")
    open_fn = opener or _DEFAULT_OPENER.open
    try:
        with open_fn(req, timeout=30) as resp:
            raw = resp.read(_MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        # Réponse d'erreur du serveur (dont révocation 401/403/410) :
        # code typé assaini, jamais le corps brut.
        raise RelayError(_http_error_code(exc)) from None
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


def revoke(device_id, token, opener=None):
    """Révocation serveur par l'appareil lui-même (contrat 12c).

    POST /yourcut/device/revoke authentifié par le jeton d'appareil :
    le serveur pose un tombstone, invalide le jeton, annule les
    commandes en file. Idempotent côté serveur : un appareil déjà
    révoqué/inconnu répond ``device_revoked``/``device_not_linked``
    typé, que l'appelant traite comme « déjà révoqué », pas un succès
    inventé. N'efface rien localement (voir RelayService.revoke).
    """
    if not _check_text(device_id, 128) or not _check_text(token, 4096):
        raise RelayError("invalid_argument")
    return _post("/yourcut/device/revoke", {"device_id": device_id},
                 token=token, opener=opener)


def _safe_error_code(exc):
    code = getattr(exc, "code", None)
    if isinstance(code, str) and _ERROR_CODE_RE.match(code):
        return code
    return "backend_error"


_ID_DETAIL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
_SCOPE_DETAIL_RE = re.compile(r"^quantum:[a-z][a-z0-9_]*:(read|write)$")
_APPROVAL_LEVELS = frozenset({"none", "plan", "enhanced"})


def _safe_error_details(exc):
    """Métadonnées d'erreur postables : allowlist stricte, rien d'autre.

    Sans ``approval_request_id``, le flux d'écriture distante serait
    une impasse (demande déposée localement, jamais réémissible) ;
    avec un passage libre, un message/chemin local fuirait. On ne
    laisse donc passer que des identifiants/niveaux/champs bornés.
    """
    raw = getattr(exc, "details", None)
    if not isinstance(raw, dict):
        return {}
    safe = {}
    request_id = raw.get("approval_request_id")
    if isinstance(request_id, str) and _ID_DETAIL_RE.match(request_id):
        safe["approval_request_id"] = request_id
    level = raw.get("approval_level")
    if level in _APPROVAL_LEVELS:
        safe["approval_level"] = level
    action = raw.get("action")
    if action in CAPABILITIES:
        safe["action"] = action
    scope = raw.get("missing_scope")
    if isinstance(scope, str) and _SCOPE_DETAIL_RE.match(scope):
        safe["missing_scope"] = scope
    for key in ("missing", "malformed"):
        values = raw.get(key)
        if isinstance(values, list) and len(values) <= 16 and all(
                isinstance(v, str) and _ERROR_CODE_RE.match(v)
                for v in values):
            safe[key] = list(values)
    return safe


def poll_once(device_id, token, execute, opener=None):
    """Un cycle: poll -> exécute au plus une commande -> poste résultat."""
    if not _check_text(device_id, 128) or not _check_text(token, 4096):
        raise RelayError("invalid_argument")
    data = _post("/yourcut/device/poll", {"device_id": device_id,
                                          "capabilities": CAPABILITIES},
                 token=token, opener=opener)
    if data.get("revoked") is True or data.get("status") == "revoked":
        # Révocation signalée dans le corps (variante 200 du contrat) :
        # terminal, aucune commande — même présente — n'est exécutée.
        raise RelayError("device_revoked")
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
    elif isinstance(args, dict) and raw_argument_key(args) is not None:
        # Brut imbriqué refusé en priorité, même si l'action est par
        # ailleurs inconnue (ex. ancien plan_apply) : le code posté
        # nomme le vrai motif.
        result, ok = {"error": {"code": "raw_command_refused"}}, False
    elif action not in CAPABILITIES:
        result, ok = {"error": {"code": "unsupported_action"}}, False
    elif not isinstance(args, dict):
        result, ok = {"error": {"code": "invalid_argument"}}, False
    else:
        try:
            result, ok = execute(action, args), True
        except Exception as exc:  # erreur typée, jamais de traceback/chemin
            result, ok = {"error": {"code": _safe_error_code(exc),
                                    **_safe_error_details(exc)}}, False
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
