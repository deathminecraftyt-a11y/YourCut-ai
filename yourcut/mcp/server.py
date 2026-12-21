"""Serveur MCP local YourCut — stdio JSON-RPC minimal (tâche 33, vague 4).

Transport : **stdio uniquement**, JSON-RPC 2.0 délimité par lignes
(transport stdio MCP). Aucune exposition réseau : ce module n'importe
ni socket, ni HTTP, et n'écoute sur aucun port. stdout ne porte que le
protocole ; tout diagnostic va sur stderr, sans arguments ni chemins.

Méthodes : ``initialize``, ``notifications/initialized``, ``ping``,
``tools/list``, ``tools/call``. Tout le reste reçoit ``-32601``.

Scopes (``docs/audit-craft/etape8-mcp-scopes-guide.md`` §1-2) :

- ``quantum:yourcut:read`` : les 14 outils de lecture de
  ``yourcut.core.read_tools``, annotations readOnly exactes du tableau.
- ``quantum:yourcut:write`` : inclut read ; ajoute ``plan_preview`` et
  les 19 outils d'écriture du tableau, avec leurs annotations.
- ``quantum:full`` : inclut read + write.

Les scopes sont une **configuration côté serveur**, fixée au lancement
par l'utilisateur (``--scope`` / ``YOURCUT_MCP_SCOPES``), jamais par le
client : un champ ``scopes`` dans ``initialize`` est ignoré. Défaut sans
option : lecture seule. ``--scope ""`` : aucun scope (aucun outil).
Un scope inconnu fait échouer le lancement (fail-closed, pas de typo
silencieuse). ``tools/list`` est filtré par scopes et ``tools/call``
revérifie le scope de chaque outil (la liste n'est pas une barrière).

Écriture : **aucune écriture n'est branchée dans ce lot**. Tout appel
d'écriture est refusé, dans cet ordre : scope manquant
(``insufficient_scope``), champ d'auto-approbation ou argument interdit
(``invalid_argument``), plan absent/incomplet
(``plan_approval_required``), puis — même avec ``plan_id`` +
``plan_hash`` + ``expected_revision`` + ``idempotency_key`` bien formés
— ``plan_not_approved`` : ce serveur ne connaît aucun plan approuvé et
un hash fourni par l'appelant prouve l'identité d'un plan, pas le
consentement humain (étape 8 §4.4/§9.1). ``plan_preview`` lui-même
répond ``write_not_available`` tant que le moteur d'écriture et le
registre de plans approuvés ne sont pas branchés. Le refus est honnête
et typé ; rien n'est jamais écrit dans le bundle.

Usage :

.. code-block:: text

    python3 -m yourcut.mcp.server --root <dossier des bundles>
    python3 -m yourcut.mcp.server --root <dossier> \\
        --scope quantum:yourcut:write
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from pathlib import Path
from typing import Any, BinaryIO, Iterable, Optional

from yourcut.core.read_tools import ReadToolError, ReadTools, tool_specs
from yourcut.mcp.guard import is_raw_dispatch_name, raw_argument_key
from yourcut.mcp.scopes import (
    APPROVAL_ENHANCED,
    SCOPE_FULL,
    SCOPE_READ,
    SCOPE_WRITE,
    InsufficientScope,
    authorize_tool,
    expand_scopes,
    filter_tools_list,
    validate_scopes,
)

__all__ = [
    "SCOPE_READ",
    "SCOPE_WRITE",
    "SCOPE_FULL",
    "PROTOCOL_VERSIONS",
    "WRITE_TOOL_SPECS",
    "expand_scopes",
    "McpServer",
    "main",
]

SERVER_NAME = "yourcut-mcp-local"
SERVER_VERSION = "0.1.0"
# Versions du protocole MCP connues, de la plus récente à la plus ancienne.
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

_MAX_LINE_BYTES = 1_048_576  # 1 Mio par message, borne anti-abus locale

# Codes d'erreur JSON-RPC (protocole) ; les erreurs d'outil voyagent en
# résultat isError avec un code typé YourCut (convention MCP).
_ERR_PARSE = -32700
_ERR_INVALID_REQUEST = -32600
_ERR_METHOD_NOT_FOUND = -32601
_ERR_INVALID_PARAMS = -32602
_ERR_INTERNAL = -32603
_ERR_NOT_INITIALIZED = -32002


# ---------------------------------------------------------------------------
# Outils d'écriture : spécifications du tableau étape 8 §2, refusés à l'appel
# ---------------------------------------------------------------------------

_ID_SCHEMA = {"type": "string",
              "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$"}
_PLAN_PROPS = {
    "plan_id": {"type": "string", "minLength": 1, "maxLength": 256},
    "plan_hash": {"type": "string", "pattern": r"^sha256:[0-9a-f]{64}$"},
    "expected_revision": {"type": "integer", "minimum": 0},
    "idempotency_key": {"type": "string", "minLength": 1, "maxLength": 256},
}
_PLAN_REQUIRED = ["plan_id", "plan_hash", "expected_revision",
                  "idempotency_key"]
_REFUSAL_NOTE = (" Écriture non branchée dans ce serveur local : refusée "
                 "sans plan approuvé connu du serveur.")


def _write_spec(name: str, description: str, *, idempotent: bool,
                extra_props: Optional[dict[str, Any]] = None,
                extra_required: Optional[list[str]] = None,
                project: bool = True) -> dict[str, Any]:
    properties: dict[str, Any] = {}
    required: list[str] = []
    if project:
        properties["project_id"] = _ID_SCHEMA
        required.append("project_id")
    properties.update(extra_props or {})
    required.extend(extra_required or [])
    properties.update(_PLAN_PROPS)
    required.extend(_PLAN_REQUIRED)
    return {
        "name": name,
        "description": description + _REFUSAL_NOTE,
        "scope": SCOPE_WRITE,
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": idempotent,
            "openWorldHint": False,
        },
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
        "outputSchema": {"type": "object", "additionalProperties": True},
    }


WRITE_TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "yourcut.plan_preview",
        "description": (
            "Prépare un plan d'écriture (diff + hash d'approbation), "
            "sans rien modifier ; exige le scope write." + _REFUSAL_NOTE),
        "scope": SCOPE_WRITE,
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": _ID_SCHEMA,
                "expected_revision": {"type": "integer", "minimum": 0},
                "operations": {"type": "array", "minItems": 1,
                               "maxItems": 1000,
                               "items": {"type": "object"}},
                "summary_fr": {"type": "string", "maxLength": 500},
            },
            "required": ["project_id", "expected_revision", "operations"],
            "additionalProperties": False,
        },
        "outputSchema": {"type": "object", "additionalProperties": True},
    },
    _write_spec("yourcut.project_create", "Crée un projet YourCut.",
                idempotent=False, project=False,
                extra_props={"name": {"type": "string", "minLength": 1,
                                      "maxLength": 200}},
                extra_required=["name"]),
    _write_spec("yourcut.asset_import",
                "Importe un asset déjà chez l'utilisateur, par asset_id "
                "(jamais de chemin ni d'URL libre).",
                idempotent=False,
                extra_props={"asset_id": _ID_SCHEMA},
                extra_required=["asset_id"]),
    _write_spec("yourcut.timeline_apply_operations",
                "Applique un lot atomique d'opérations de timeline.",
                idempotent=True,
                extra_props={"operations": {"type": "array", "minItems": 1,
                                            "maxItems": 1000,
                                            "items": {"type": "object"}}},
                extra_required=["operations"]),
    _write_spec("yourcut.clip_split", "Coupe un clip en deux.",
                idempotent=False),
    _write_spec("yourcut.clip_trim", "Raccourcit/allonge un clip.",
                idempotent=False),
    _write_spec("yourcut.clip_move", "Déplace un clip sur la timeline.",
                idempotent=False),
    _write_spec("yourcut.transition_set", "Pose une transition entre clips.",
                idempotent=True),
    _write_spec("yourcut.effect_add", "Ajoute un effet à un clip.",
                idempotent=False),
    _write_spec("yourcut.effect_update", "Modifie un effet existant.",
                idempotent=True),
    _write_spec("yourcut.keyframe_set", "Pose une image-clé.",
                idempotent=True),
    _write_spec("yourcut.audio_mix_update", "Modifie le mixage audio.",
                idempotent=True),
    _write_spec("yourcut.captions_update", "Modifie les sous-titres.",
                idempotent=True),
    _write_spec("yourcut.color_update", "Modifie l'étalonnage couleur.",
                idempotent=True),
    _write_spec("yourcut.voice_generate", "Génère une voix (local d'abord).",
                idempotent=False),
    _write_spec("yourcut.render_create", "Lance un rendu local.",
                idempotent=False),
    _write_spec("yourcut.export_interchange",
                "Exporte un fichier d'échange (OTIO/EDL/XML).",
                idempotent=True),
    _write_spec("yourcut.history_undo", "Annule la dernière opération.",
                idempotent=False),
    _write_spec("yourcut.history_redo", "Refait l'opération annulée.",
                idempotent=False),
    _write_spec("yourcut.project_snapshot",
                "Crée un instantané du projet.", idempotent=False),
]

_WRITE_BY_NAME = {spec["name"]: spec for spec in WRITE_TOOL_SPECS}
_READ_BY_NAME = {spec["name"]: spec for spec in tool_specs()}

# Champs qu'un appelant ne peut jamais se donner : l'approbation est un
# fait côté utilisateur, pas un paramètre (étape 8 §4.4).
_FORBIDDEN_ARG_KEYS = {
    "approved", "approval", "consent", "user_approved",
    "path", "command", "shell", "url", "filtergraph",
}


def _public_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """Spécification au format MCP : champs standard + scope en _meta."""
    return {
        "name": spec["name"],
        "description": spec["description"],
        "inputSchema": copy.deepcopy(spec["inputSchema"]),
        "outputSchema": copy.deepcopy(spec["outputSchema"]),
        "annotations": dict(spec["annotations"]),
        "_meta": {"quantum/scope": spec["scope"]},
    }


class _ToolRefusal(Exception):
    """Refus typé d'un appel d'outil (résultat isError, pas erreur protocole)."""

    def __init__(self, code: str, message: str, **extra: Any):
        super().__init__(message)
        self.payload: dict[str, Any] = {"code": code, "message": message,
                                        **extra}


class McpServer:
    """Serveur MCP local sur un dossier de bundles, scopes fixés au lancement."""

    def __init__(self, root: str | Path, scopes: Iterable[str] = (SCOPE_READ,)):
        self._read_tools = ReadTools(root)
        # Table des scopes/approbations : yourcut.mcp.scopes (tâche 31).
        # validate_scopes refuse tout scope inconnu (fail-closed).
        self.granted_scopes = validate_scopes(
            [scope.strip() for scope in scopes if scope.strip()])
        self.scopes = expand_scopes(self.granted_scopes)
        self._initialized = False

    # -- outils visibles ---------------------------------------------------

    def _visible_specs(self) -> list[dict[str, Any]]:
        # Filtrage par la table canonique des scopes (tâche 31) : un
        # descripteur ne peut pas rétrograder une écriture en lecture.
        all_specs = list(_READ_BY_NAME.values()) + WRITE_TOOL_SPECS
        return filter_tools_list(all_specs, self.granted_scopes)

    # -- dispatch JSON-RPC ---------------------------------------------------

    def handle(self, message: Any) -> Optional[dict[str, Any]]:
        """Traite un message décodé ; None = pas de réponse (notification)."""
        if not isinstance(message, dict):
            return self._error(None, _ERR_INVALID_REQUEST,
                               "Requête JSON-RPC objet attendue "
                               "(les lots/batch ne sont pas acceptés).")
        msg_id = message.get("id")
        is_notification = "id" not in message
        if isinstance(msg_id, bool) or not isinstance(
                msg_id, (str, int, type(None))):
            return self._error(None, _ERR_INVALID_REQUEST,
                               "id JSON-RPC invalide.")
        if message.get("jsonrpc") != "2.0" \
                or not isinstance(message.get("method"), str):
            if is_notification:
                return None
            return self._error(msg_id, _ERR_INVALID_REQUEST,
                               "Requête JSON-RPC 2.0 avec method attendue.")
        method = message["method"]
        params = message.get("params")
        if params is not None and not isinstance(params, dict):
            if is_notification:
                return None
            return self._error(msg_id, _ERR_INVALID_PARAMS,
                               "params objet attendu.")
        params = params or {}

        if is_notification:
            # notifications/initialized et toute autre notification :
            # jamais de réponse, jamais d'effet de bord ici.
            return None
        if method == "ping":
            return self._result(msg_id, {})
        if method == "initialize":
            return self._initialize(msg_id, params)
        if not self._initialized:
            return self._error(msg_id, _ERR_NOT_INITIALIZED,
                               "initialize requis avant tout autre appel.")
        if method == "tools/list":
            return self._tools_list(msg_id, params)
        if method == "tools/call":
            return self._tools_call(msg_id, params)
        return self._error(msg_id, _ERR_METHOD_NOT_FOUND,
                           f"Méthode inconnue : {method}.")

    @staticmethod
    def _result(msg_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    @staticmethod
    def _error(msg_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id,
                "error": {"code": code, "message": message}}

    def _initialize(self, msg_id: Any,
                    params: dict[str, Any]) -> dict[str, Any]:
        if self._initialized:
            return self._error(msg_id, _ERR_INVALID_REQUEST,
                               "initialize déjà effectué pour cette session.")
        requested = params.get("protocolVersion")
        if not isinstance(requested, str) or not requested:
            return self._error(msg_id, _ERR_INVALID_PARAMS,
                               "protocolVersion (chaîne) requis.")
        # Négociation MCP : écho si connue, sinon la plus récente connue
        # (le client déconnecte si elle lui est incompatible).
        version = requested if requested in PROTOCOL_VERSIONS \
            else PROTOCOL_VERSIONS[0]
        # Les scopes éventuels du client sont ignorés : configuration
        # serveur uniquement (anti auto-élévation).
        self._initialized = True
        return self._result(msg_id, {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            "instructions": (
                "Serveur MCP local YourCut (stdio, aucun réseau). "
                "Lecture via les outils yourcut.* selon les scopes "
                "accordés au lancement. Aucune écriture n'est branchée "
                "dans ce lot : tout appel d'écriture est refusé sans "
                "plan approuvé connu du serveur ; un hash fourni par "
                "l'appelant ne vaut pas approbation de l'utilisateur."),
        })

    def _tools_list(self, msg_id: Any,
                    params: dict[str, Any]) -> dict[str, Any]:
        cursor = params.get("cursor")
        if cursor is not None:
            return self._error(msg_id, _ERR_INVALID_PARAMS,
                               "Pagination par curseur non supportée : "
                               "la liste complète tient en une réponse.")
        return self._result(msg_id, {
            "tools": [_public_spec(spec) for spec in self._visible_specs()],
        })

    # -- tools/call -----------------------------------------------------------

    def _tools_call(self, msg_id: Any,
                    params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        arguments = params.get("arguments", {})
        if not isinstance(name, str) or not name:
            return self._error(msg_id, _ERR_INVALID_PARAMS,
                               "name (chaîne) requis.")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return self._error(msg_id, _ERR_INVALID_PARAMS,
                               "arguments objet attendu.")
        # Garde allowlist (guard.py, docs/securite-command-run.md §2) :
        # command_run/ui_*/shell et alias refusés avant tout dispatch,
        # même non listés, même avec quantum:full. Message générique,
        # sans écho du nom (pas d'énumération de la table).
        if is_raw_dispatch_name(name):
            return self._error(msg_id, _ERR_INVALID_PARAMS,
                               "Outil refusé : exécution brute interdite "
                               "dans le profil YourCut.")
        if name in _READ_BY_NAME:
            return self._call_read(msg_id, name, arguments)
        if name in _WRITE_BY_NAME:
            return self._call_write(msg_id, name, arguments)
        return self._error(msg_id, _ERR_INVALID_PARAMS,
                           f"Outil inconnu : {name}.")

    def _tool_result(self, msg_id: Any, payload: dict[str, Any],
                     *, is_error: bool) -> dict[str, Any]:
        return self._result(msg_id, {
            "content": [{
                "type": "text",
                "text": json.dumps(payload, ensure_ascii=False,
                                   separators=(",", ":"), allow_nan=False),
            }],
            "structuredContent": payload,
            "isError": is_error,
        })

    def _tool_error(self, msg_id: Any, refusal: _ToolRefusal) -> dict[str, Any]:
        return self._tool_result(msg_id, {"error": refusal.payload},
                                 is_error=True)

    def _call_read(self, msg_id: Any, name: str,
                   arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            authorize_tool(name, self.granted_scopes)
        except InsufficientScope as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        # Clé d'exécution brute imbriquée dans les arguments : refusée
        # avant le dispatch lecture, pas seulement au premier niveau.
        if raw_argument_key(arguments) is not None:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                "Argument d'exécution brute refusé."))
        try:
            payload = self._read_tools.call(name, arguments)
        except ReadToolError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message))
        except Exception as exc:  # jamais de stack/chemin vers le client
            print(f"yourcut-mcp: erreur interne {type(exc).__name__}",
                  file=sys.stderr)
            return self._tool_error(msg_id, _ToolRefusal(
                "internal_error", "Erreur interne du serveur local."))
        return self._tool_result(msg_id, payload, is_error=False)

    def _call_write(self, msg_id: Any, name: str,
                    arguments: dict[str, Any]) -> dict[str, Any]:
        # 1. Scope d'abord : ne rien révéler d'autre à un client sans write.
        try:
            decision = authorize_tool(name, self.granted_scopes)
        except InsufficientScope as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        # 2. Aucune auto-approbation, aucun chemin/commande libre.
        forbidden = sorted(set(arguments) & _FORBIDDEN_ARG_KEYS)
        if forbidden:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                f"Argument(s) interdit(s) : {', '.join(forbidden)}. "
                "L'approbation ne se déclare pas en paramètre."))
        allowed = set(_WRITE_BY_NAME[name]["inputSchema"]["properties"])
        unknown = sorted(set(arguments) - allowed)
        if unknown:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                f"Argument(s) non autorisé(s) pour {name} : "
                f"{', '.join(unknown)}."))
        # Idem à toute profondeur : un {"operations": [{"params":
        # {"shell": …}}]} ne passe pas parce que le premier niveau est
        # propre (docs/securite-command-run.md §3.3).
        if raw_argument_key(arguments) is not None:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                "Argument d'exécution brute refusé, y compris imbriqué."))
        # 3. plan_preview ne modifie rien mais n'est pas branché non plus :
        #    pas de hash fabriqué sans moteur de plan réel.
        if name == "yourcut.plan_preview":
            return self._tool_error(msg_id, _ToolRefusal(
                "write_not_available",
                "plan_preview n'est pas branché dans ce serveur local : "
                "aucun plan ne peut être préparé ni approuvé ici."))
        # 4. Plan approuvé requis : champs présents et bien formés…
        missing = [key for key in _PLAN_REQUIRED
                   if arguments.get(key) in (None, "")]
        malformed = []
        plan_hash = arguments.get("plan_hash")
        if "plan_hash" not in missing and not (
                isinstance(plan_hash, str)
                and len(plan_hash) == 71
                and plan_hash.startswith("sha256:")
                and all(c in "0123456789abcdef" for c in plan_hash[7:])):
            malformed.append("plan_hash")
        revision = arguments.get("expected_revision")
        if "expected_revision" not in missing and (
                isinstance(revision, bool)
                or not isinstance(revision, int) or revision < 0):
            malformed.append("expected_revision")
        for key in ("plan_id", "idempotency_key"):
            if key not in missing and not isinstance(arguments.get(key), str):
                malformed.append(key)
        if missing or malformed:
            return self._tool_error(msg_id, _ToolRefusal(
                "plan_approval_required",
                "Écriture refusée sans plan approuvé : présenter un plan "
                "(plan_preview), obtenir l'approbation explicite de "
                "l'utilisateur, puis appeler avec plan_id, plan_hash, "
                "expected_revision et idempotency_key.",
                missing=missing, malformed=malformed,
                approval_level=decision.approval_level))
        # 5. …mais ce serveur ne connaît aucun plan approuvé : un hash
        #    fourni par l'appelant ne prouve pas le consentement.
        return self._tool_error(msg_id, _ToolRefusal(
            "plan_not_approved",
            "Écriture refusée : aucun plan approuvé connu de ce serveur "
            "local (moteur d'écriture non branché dans ce lot). Rien "
            "n'a été modifié."
            + (" Approbation renforcée distincte requise en plus pour "
               "cet outil." if decision.approval_level == APPROVAL_ENHANCED
               else ""),
            approval_level=decision.approval_level))

    # -- boucle stdio -----------------------------------------------------------

    def serve(self, stdin: BinaryIO, stdout: BinaryIO) -> int:
        """Lit des lignes JSON-RPC jusqu'à EOF ; une réponse par requête."""
        while True:
            line = _read_bounded_line(stdin)
            if line is None:  # EOF
                return 0
            if not line.strip():
                continue
            response = self._handle_line(line)
            if response is None:
                continue
            try:
                data = json.dumps(response, ensure_ascii=False,
                                  separators=(",", ":"),
                                  allow_nan=False).encode("utf-8") + b"\n"
            except (TypeError, ValueError):
                data = json.dumps(
                    self._error(response.get("id"), _ERR_INTERNAL,
                                "Réponse non sérialisable."),
                    separators=(",", ":")).encode("utf-8") + b"\n"
            try:
                stdout.write(data)
                stdout.flush()
            except BrokenPipeError:
                return 0

    def _handle_line(self, line: bytes) -> Optional[dict[str, Any]]:
        if len(line) > _MAX_LINE_BYTES:
            return self._error(None, _ERR_INVALID_REQUEST,
                               "Message trop volumineux (1 Mio max).")
        try:
            message = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return self._error(None, _ERR_PARSE, "JSON invalide.")
        try:
            return self.handle(message)
        except Exception as exc:  # le serveur ne meurt pas sur un message
            print(f"yourcut-mcp: erreur interne {type(exc).__name__}",
                  file=sys.stderr)
            msg_id = message.get("id") if isinstance(message, dict) else None
            if isinstance(msg_id, bool) or not isinstance(
                    msg_id, (str, int, type(None))):
                msg_id = None
            return self._error(msg_id, _ERR_INTERNAL,
                               "Erreur interne du serveur local.")


def _read_bounded_line(stdin: BinaryIO) -> Optional[bytes]:
    """Une ligne, bornée : au-delà de la limite, le reste est drainé.

    Retourne la ligne (éventuellement tronquée à limite+1 octets, ce que
    ``_handle_line`` rejette) ou None à EOF sans données.
    """
    chunk = stdin.readline(_MAX_LINE_BYTES + 2)
    if not chunk:
        return None
    if len(chunk) > _MAX_LINE_BYTES + 1 and not chunk.endswith(b"\n"):
        # Drainer jusqu'à la fin de ligne sans tout charger en mémoire.
        while True:
            rest = stdin.readline(65536)
            if not rest or rest.endswith(b"\n"):
                break
    return chunk


def _parse_scopes(values: Optional[list[str]]) -> list[str]:
    scopes: list[str] = []
    for value in values or []:
        scopes.extend(part for part in value.split(","))
    return scopes


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="yourcut-mcp-local",
        description="Serveur MCP local YourCut (stdio uniquement, "
                    "aucune exposition réseau).")
    parser.add_argument(
        "--root", default=os.environ.get("YOURCUT_ROOT", "."),
        help="Dossier des bundles *.yourcut (défaut : $YOURCUT_ROOT ou .)")
    parser.add_argument(
        "--scope", action="append", default=None, metavar="SCOPE",
        help="Scope accordé au lancement (répétable, virgules acceptées) : "
             "quantum:yourcut:read, quantum:yourcut:write ou quantum:full. "
             "Défaut : $YOURCUT_MCP_SCOPES, sinon lecture seule. "
             "--scope \"\" : aucun scope.")
    args = parser.parse_args(argv)

    if args.scope is not None:
        raw_scopes = _parse_scopes(args.scope)
    elif os.environ.get("YOURCUT_MCP_SCOPES") is not None:
        raw_scopes = _parse_scopes([os.environ["YOURCUT_MCP_SCOPES"]])
    else:
        raw_scopes = [SCOPE_READ]
    try:
        server = McpServer(args.root, raw_scopes)
    except ValueError as exc:
        parser.error(str(exc))  # exit 2, rien sur stdout
    return server.serve(sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    raise SystemExit(main())
