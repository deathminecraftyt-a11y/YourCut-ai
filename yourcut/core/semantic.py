"""Règles sémantiques YourCut : outils ``yourcut.*`` → commandes Craft.

Ce module n'exécute rien. Il charge ``rules.toml`` (allowlist fermée des
commandes Craft, couple commande + paramètres) et ``semantic.toml``
(outils sémantiques lecture/écriture), vérifie leur cohérence, puis
autorise ou refuse la construction d'un descripteur d'appel interne
:class:`CraftCall` destiné à l'adaptateur moteur.

Garanties (docs/taches20/t15-b.md, etape8-mcp-mapping.md) :

- défaut = refus : commande inconnue, nouvelle (sync upstream) ou non
  citée par l'outil demandé → refus, sans exception d'approbation ;
- jamais de ``command_run``/``command_batch`` brut, d'outil ``ui_*``,
  de ``script.*``/``prefs.*``/``shortcuts.*``, ni d'alias d'une commande
  exclue (``export.quick``…) — même si un TOML modifié les réintroduit,
  le chargement échoue ;
- aucun motif d'allowlist par préfixe, aucun joker dans les ids ;
- l'appelant ne fournit jamais de chemin ni de paramètre dangereux
  (``path``, ``force``, ``deleteFiles``, ``all``, ``overwrite``…),
  y compris imbriqué dans un objet ou une liste ;
- les chemins ne sont résolus que côté serveur (``server_params``,
  argument séparé), uniquement pour les commandes qui les déclarent,
  et ne ressortent ni dans ``repr`` ni dans ``to_public_dict`` ;
- écriture = plan approuvé ; import/export/suppression/coût =
  approbation renforcée distincte ; cibles explicites par ID obligatoires
  (jamais la sélection courante par défaut).

Limite assumée : ce module autorise un appel, il ne prouve ni que l'id
existe dans le registre du binaire Craft compilé (catalogue généré,
t15-a), ni que le plan approuvé correspond au hash/révision courants
(vérifiés par la couche plan), ni la propriété d'un ``job_id`` d'export
(vérifiée par l'adaptateur). Les noms de paramètres sont ceux du côté
YourCut ; l'adaptateur les traduit vers le schéma du moteur.
"""

from __future__ import annotations

import math
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Optional

__all__ = [
    "CommandRule",
    "CraftCall",
    "Registry",
    "SemanticError",
    "ToolRule",
    "load_registry",
]

_HERE = Path(__file__).resolve().parent
_TOOL_NAME = re.compile(r"^yourcut\.[a-z][a-z0-9_]*$")
_COMMAND_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)*$")
_PARAM_NAME = re.compile(r"^[a-z][a-z0-9_]*$|^[a-z]+[A-Z][A-Za-z]*$")
_ENGINES = frozenset({"filmcraft", "effectcraft", "soundcraft"})
_ACCESSES = frozenset({"read", "write"})
_APPROVALS = frozenset({"none", "plan", "enhanced"})
# Interdits en dur dans le code : un TOML modifié ne peut pas les rouvrir.
_HARD_FORBIDDEN_EXACT = frozenset({
    "command_run", "command_batch", "engine.execute", "run_script",
    "execute_command", "app.quit", "history.clear",
    "history.deleteRedoable", "file.revert", "file.discardRecovery",
    "media.makeOffline", "export.quick",
})
_HARD_FORBIDDEN_PREFIXES = ("script.", "ui.", "ui_", "prefs.", "shortcuts.")
_HARD_NEVER_PARAMS = frozenset({
    "force", "deleteFiles", "all", "overwrite", "allowOffline",
})


class SemanticError(ValueError):
    """Refus sémantique ou configuration invalide. ``code`` est stable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str) -> SemanticError:
    return SemanticError(code, message)


@dataclass(frozen=True)
class CommandRule:
    engine: str
    id: str
    access: str
    approval: str
    allowed_params: tuple
    required_params: tuple
    server_params: tuple = ()


@dataclass(frozen=True)
class ToolRule:
    name: str
    access: str
    scope: str
    approval: str
    destructive: bool
    idempotent: bool
    description: str
    commands: tuple  # tuple[tuple[engine, id], ...]
    local: bool = False


@dataclass(frozen=True)
class CraftCall:
    """Descripteur d'appel interne autorisé (jamais exposé tel quel au MCP)."""

    tool: str
    engine: str
    command_id: str
    access: str
    approval: str
    caller_params: Mapping = field(default_factory=dict)
    _server_params: Mapping = field(default_factory=dict, repr=False)

    @property
    def params(self) -> dict:
        """Paramètres complets pour l'adaptateur moteur (copie)."""
        merged = dict(self.caller_params)
        merged.update(self._server_params)
        return merged

    @property
    def server_param_names(self) -> tuple:
        return tuple(sorted(self._server_params))

    def to_public_dict(self) -> dict:
        """Vue journalisable/MCP : aucun chemin résolu côté serveur."""
        return {
            "tool": self.tool,
            "engine": self.engine,
            "command_id": self.command_id,
            "access": self.access,
            "approval": self.approval,
            "caller_params": dict(self.caller_params),
            "server_params": list(self.server_param_names),
        }


class Registry:
    """Allowlist + mapping sémantique validés, immuables après chargement."""

    def __init__(self, rules: Mapping, semantic: Mapping) -> None:
        policy = rules.get("policy") or {}
        if policy.get("default") != "deny":
            raise _fail("config", "policy.default doit valoir 'deny'")
        if policy.get("raw_command_run") is not False:
            raise _fail("config", "policy.raw_command_run doit valoir false")
        if policy.get("allowlist_prefix_patterns") is not False:
            raise _fail("config", "allowlist par préfixe interdite")

        self._forbidden_caller = frozenset(policy.get("forbidden_caller_params") or ())
        self._never = frozenset(policy.get("never_params") or ()) | _HARD_NEVER_PARAMS
        self._server_resolvable = frozenset(policy.get("server_resolved_params") or ())
        if not self._forbidden_caller:
            raise _fail("config", "forbidden_caller_params vide")
        if self._server_resolvable & self._never:
            raise _fail("config", "un paramètre 'never' ne peut pas être résolu")
        if not self._server_resolvable <= self._forbidden_caller:
            raise _fail("config", "tout paramètre serveur doit être interdit à l'appelant")

        limits = rules.get("limits") or {}
        self._max_params = self._positive_int(limits, "max_caller_params")
        self._max_string = self._positive_int(limits, "max_string_length")
        self._max_list = self._positive_int(limits, "max_list_length")
        self._max_depth = self._positive_int(limits, "max_nested_depth")

        forbidden = rules.get("forbidden") or {}
        self._forbidden_exact = (
            frozenset(forbidden.get("exact") or ()) | _HARD_FORBIDDEN_EXACT
        )
        prefixes = tuple(forbidden.get("prefixes") or ())
        for prefix in prefixes:
            if not isinstance(prefix, str) or not prefix or "*" in prefix:
                raise _fail("config", "préfixe d'interdiction invalide: %r" % (prefix,))
        self._forbidden_prefixes = prefixes + _HARD_FORBIDDEN_PREFIXES

        self._commands = {}
        for entry in rules.get("command") or ():
            rule = self._parse_command(entry)
            key = (rule.engine, rule.id)
            if key in self._commands:
                raise _fail("config", "commande en double: %s/%s" % key)
            self._commands[key] = rule
        if not self._commands:
            raise _fail("config", "aucune commande allowlistée")

        self._tools = {}
        cited = set()
        for entry in semantic.get("tool") or ():
            tool = self._parse_tool(entry)
            if tool.name in self._tools:
                raise _fail("config", "outil en double: %s" % tool.name)
            for key in tool.commands:
                rule = self._commands.get(key)
                if rule is None:
                    raise _fail(
                        "config",
                        "%s cite une commande non allowlistée: %s/%s"
                        % (tool.name, key[0], key[1]),
                    )
                if rule.access != tool.access or rule.approval != tool.approval:
                    raise _fail(
                        "config",
                        "%s (%s/%s) cite %s (%s/%s) incompatible"
                        % (tool.name, tool.access, tool.approval,
                           rule.id, rule.access, rule.approval),
                    )
                cited.add(key)
            self._tools[tool.name] = tool
        if not self._tools:
            raise _fail("config", "aucun outil sémantique")
        orphans = sorted(set(self._commands) - cited)
        if orphans:
            # Une commande allowlistée mais citée par aucun outil élargirait
            # la surface sans usage sémantique : refus de charger.
            raise _fail("config", "commandes orphelines (aucun outil): %r" % (orphans,))

    # -- chargement ---------------------------------------------------------
    @staticmethod
    def _positive_int(mapping: Mapping, key: str) -> int:
        value = mapping.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise _fail("config", "limits.%s doit être un entier > 0" % key)
        return value

    def _is_forbidden_id(self, command_id: str) -> bool:
        return command_id in self._forbidden_exact or command_id.startswith(
            self._forbidden_prefixes
        )

    def _parse_params(self, entry: Mapping, key: str, owner: str) -> tuple:
        raw = entry.get(key) or ()
        if not isinstance(raw, (list, tuple)):
            raise _fail("config", "%s: %s doit être une liste" % (owner, key))
        params = tuple(raw)
        if len(set(params)) != len(params):
            raise _fail("config", "%s: %s contient un doublon" % (owner, key))
        for param in params:
            if not isinstance(param, str) or not _PARAM_NAME.match(param):
                raise _fail("config", "%s: paramètre invalide %r" % (owner, param))
        return params

    def _parse_command(self, entry: Mapping) -> CommandRule:
        if not isinstance(entry, Mapping):
            raise _fail("config", "entrée [[command]] invalide")
        engine, cid = entry.get("engine"), entry.get("id")
        access, approval = entry.get("access"), entry.get("approval")
        if engine not in _ENGINES:
            raise _fail("config", "moteur inconnu: %r" % (engine,))
        if not isinstance(cid, str) or not _COMMAND_ID.match(cid) or "*" in cid:
            raise _fail("config", "id de commande invalide (joker interdit): %r" % (cid,))
        if self._is_forbidden_id(cid):
            raise _fail("config", "commande interdite dans l'allowlist: %s" % cid)
        if access not in _ACCESSES or approval not in _APPROVALS:
            raise _fail("config", "%s: access/approval invalide" % cid)
        if access == "read" and approval != "none":
            raise _fail("config", "%s: une lecture ne demande pas d'approbation" % cid)
        if access == "write" and approval == "none":
            raise _fail("config", "%s: une écriture exige plan ou enhanced" % cid)
        allowed = self._parse_params(entry, "allowed_params", cid)
        required = self._parse_params(entry, "required_params", cid)
        server = self._parse_params(entry, "server_params", cid)
        if set(allowed) & self._forbidden_caller:
            raise _fail("config", "%s: paramètre appelant interdit autorisé" % cid)
        if not set(required) <= set(allowed):
            raise _fail("config", "%s: required_params hors allowed_params" % cid)
        if set(server) & set(allowed):
            raise _fail("config", "%s: paramètre à la fois appelant et serveur" % cid)
        if not set(server) <= self._server_resolvable:
            raise _fail("config", "%s: server_params non résolvable" % cid)
        if server and approval != "enhanced":
            raise _fail("config", "%s: chemin serveur = approbation renforcée" % cid)
        return CommandRule(engine, cid, access, approval, allowed, required, server)

    def _parse_tool(self, entry: Mapping) -> ToolRule:
        if not isinstance(entry, Mapping):
            raise _fail("config", "entrée [[tool]] invalide")
        name = entry.get("name")
        access, approval = entry.get("access"), entry.get("approval")
        if not isinstance(name, str) or not _TOOL_NAME.match(name):
            raise _fail("config", "nom d'outil invalide: %r" % (name,))
        if access not in _ACCESSES or approval not in _APPROVALS:
            raise _fail("config", "%s: access/approval invalide" % name)
        expected_scope = "quantum:yourcut:%s" % access
        if entry.get("scope") != expected_scope:
            raise _fail("config", "%s: scope attendu %s" % (name, expected_scope))
        if access == "read" and approval != "none":
            raise _fail("config", "%s: lecture sans approbation" % name)
        if access == "write" and approval == "none":
            raise _fail("config", "%s: écriture sans approbation" % name)
        destructive = entry.get("destructive")
        idempotent = entry.get("idempotent")
        local = entry.get("local", False)
        if not all(isinstance(v, bool) for v in (destructive, idempotent, local)):
            raise _fail("config", "%s: destructive/idempotent/local booléens" % name)
        if destructive and not (access == "write" and approval == "enhanced"):
            raise _fail("config", "%s: destructif = écriture renforcée" % name)
        raw_commands = entry.get("commands") or ()
        if not isinstance(raw_commands, (list, tuple)):
            raise _fail("config", "%s: commands doit être une liste" % name)
        commands = []
        for ref in raw_commands:
            if not isinstance(ref, Mapping):
                raise _fail("config", "%s: référence de commande invalide" % name)
            engine, cid = ref.get("engine"), ref.get("id")
            if engine not in _ENGINES or not isinstance(cid, str):
                raise _fail("config", "%s: référence moteur/id invalide" % name)
            if self._is_forbidden_id(cid):
                raise _fail("config", "%s cite une commande interdite: %s" % (name, cid))
            commands.append((engine, cid))
        if len(set(commands)) != len(commands):
            raise _fail("config", "%s: commande citée en double" % name)
        if local and commands:
            raise _fail("config", "%s: un outil local n'émet aucune commande" % name)
        if not local and not commands:
            raise _fail("config", "%s: outil sans commande ni local=true" % name)
        if local and access != "read":
            raise _fail("config", "%s: un outil local est en lecture seule" % name)
        return ToolRule(
            name=name, access=access, scope=expected_scope, approval=approval,
            destructive=destructive, idempotent=idempotent,
            description=str(entry.get("description") or ""),
            commands=tuple(commands), local=local,
        )

    # -- consultation -------------------------------------------------------
    def tools(self, access: Optional[str] = None) -> tuple:
        """Outils sémantiques triés, filtrés par accès si demandé."""
        if access is not None and access not in _ACCESSES:
            raise _fail("bad_access", "access inconnu: %r" % (access,))
        return tuple(
            tool for _name, tool in sorted(self._tools.items())
            if access is None or tool.access == access
        )

    def get_tool(self, name: str) -> ToolRule:
        tool = self._tools.get(name) if isinstance(name, str) else None
        if tool is None:
            raise _fail("unknown_tool", "outil inconnu (refus par défaut): %r" % (name,))
        return tool

    def classify(self, engine: str, command_id: str) -> str:
        """``read``/``write`` si allowlistée, sinon ``deny`` (défaut fermé)."""
        if not isinstance(command_id, str) or not isinstance(engine, str):
            return "deny"
        if self._is_forbidden_id(command_id):
            return "deny"
        rule = self._commands.get((engine, command_id))
        return rule.access if rule else "deny"

    def unknown_commands(self, engine: str, command_ids: Iterable[str]) -> tuple:
        """Ids d'un catalogue moteur non allowlistés (diff de sync upstream).

        Ils restent refusés jusqu'à revue ; cette liste sert au rapport
        de diff, jamais à activer quoi que ce soit automatiquement.
        """
        return tuple(sorted({
            cid for cid in command_ids
            if self.classify(engine, cid) == "deny"
        }))

    # -- validation des paramètres ------------------------------------------
    def _check_value(self, value: Any, depth: int, where: str) -> None:
        if depth > self._max_depth:
            raise _fail("param_too_deep", "%s: imbrication trop profonde" % where)
        if value is None or isinstance(value, bool):
            return
        if isinstance(value, int):
            return
        if isinstance(value, float):
            if not math.isfinite(value):
                raise _fail("bad_param", "%s: nombre non fini" % where)
            return
        if isinstance(value, str):
            if len(value) > self._max_string:
                raise _fail("param_too_long", "%s: chaîne trop longue" % where)
            return
        if isinstance(value, (list, tuple)):
            if len(value) > self._max_list:
                raise _fail("param_too_long", "%s: liste trop longue" % where)
            for item in value:
                self._check_value(item, depth + 1, where)
            return
        if isinstance(value, Mapping):
            for key, item in value.items():
                if not isinstance(key, str):
                    raise _fail("bad_param", "%s: clé non textuelle" % where)
                if key in self._forbidden_caller or key in self._never:
                    raise _fail(
                        "forbidden_param",
                        "%s: paramètre interdit imbriqué %r" % (where, key),
                    )
                self._check_value(item, depth + 1, where)
            return
        raise _fail("bad_param", "%s: type non JSON %s" % (where, type(value).__name__))

    # -- construction d'appel -------------------------------------------------
    def build_call(
        self,
        tool_name: str,
        engine: str,
        command_id: str,
        caller_params: Optional[Mapping] = None,
        server_params: Optional[Mapping] = None,
        *,
        approved: bool = False,
        enhanced_approval: bool = False,
    ) -> CraftCall:
        """Autorise un appel sémantique ou lève :class:`SemanticError`.

        ``approved`` atteste l'approbation du plan exact (hash/révision
        vérifiés par la couche plan) ; ``enhanced_approval`` atteste en
        plus l'approbation renforcée nommant la cible exacte. Aucune des
        deux ne débloque une commande interdite ou inconnue.
        """
        tool = self.get_tool(tool_name)
        if tool.local:
            raise _fail("local_tool", "%s est local : aucune commande Craft" % tool_name)
        if not isinstance(command_id, str) or self._is_forbidden_id(command_id):
            raise _fail("forbidden_command", "commande interdite: %r" % (command_id,))
        if (engine, command_id) not in tool.commands:
            raise _fail(
                "not_allowlisted",
                "%s ne peut pas émettre %s/%s (allowlist fermée)"
                % (tool_name, engine, command_id),
            )
        rule = self._commands[(engine, command_id)]

        if rule.approval in ("plan", "enhanced") and approved is not True:
            raise _fail("approval_required", "%s exige un plan approuvé" % tool_name)
        if rule.approval == "enhanced" and enhanced_approval is not True:
            raise _fail(
                "enhanced_approval_required",
                "%s exige une approbation renforcée nommant la cible" % tool_name,
            )

        if caller_params is not None and not isinstance(caller_params, Mapping):
            raise _fail("bad_param", "caller_params doit être un objet")
        if server_params is not None and not isinstance(server_params, Mapping):
            raise _fail("bad_param", "server_params doit être un objet")
        caller = dict(caller_params or {})
        server = dict(server_params or {})
        if len(caller) > self._max_params:
            raise _fail("too_many_params", "trop de paramètres appelant")
        for key in caller:
            if not isinstance(key, str):
                raise _fail("bad_param", "clé de paramètre non textuelle")
            if key in self._forbidden_caller or key in self._never:
                raise _fail("forbidden_param", "paramètre appelant interdit: %r" % key)
            if key not in rule.allowed_params:
                raise _fail(
                    "unknown_param",
                    "%s: paramètre non autorisé %r" % (command_id, key),
                )
        missing = [
            p for p in rule.required_params
            if p not in caller or caller[p] is None
            or caller[p] == "" or caller[p] == [] or caller[p] == {}
        ]
        if missing:
            raise _fail(
                "missing_target",
                "%s: cible/paramètre explicite manquant %r "
                "(jamais la sélection par défaut)" % (command_id, missing),
            )
        for key, value in caller.items():
            self._check_value(value, 0, key)
        # Bornes évidentes seulement ; les plafonds métier (résolution,
        # bitrate, durée de rendu) relèvent des presets du plan approuvé.
        for key in ("width", "height", "fps_num", "fps_den", "duration_seconds"):
            value = caller.get(key)
            if value is not None and (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or value <= 0
            ):
                raise _fail("bad_param", "%s doit être un nombre > 0" % key)
        start, end = caller.get("start_seconds"), caller.get("end_seconds")
        if isinstance(start, (int, float)) and isinstance(end, (int, float)):
            if end <= start:
                raise _fail("bad_param", "end_seconds doit suivre start_seconds")

        for key, value in server.items():
            if key in self._never:
                raise _fail("forbidden_param", "paramètre jamais autorisé: %r" % key)
            if key not in rule.server_params:
                raise _fail(
                    "unknown_server_param",
                    "%s: paramètre serveur non déclaré %r" % (command_id, key),
                )
            values = value if isinstance(value, (list, tuple)) else (value,)
            if not values or not all(isinstance(v, str) and v for v in values):
                raise _fail("bad_server_param", "%s: chemin serveur invalide" % key)
        missing_server = [p for p in rule.server_params if p not in server]
        if missing_server:
            raise _fail(
                "missing_server_param",
                "%s: résolution serveur manquante %r" % (command_id, missing_server),
            )

        return CraftCall(
            tool=tool_name, engine=engine, command_id=command_id,
            access=rule.access, approval=rule.approval,
            caller_params=MappingProxyType(caller),
            _server_params=MappingProxyType(server),
        )


def load_registry(
    rules_path: Optional[Path] = None,
    semantic_path: Optional[Path] = None,
) -> Registry:
    """Charge et valide rules.toml + semantic.toml (défaut : à côté du module)."""
    rules_file = Path(rules_path) if rules_path else _HERE / "rules.toml"
    semantic_file = Path(semantic_path) if semantic_path else _HERE / "semantic.toml"
    try:
        with rules_file.open("rb") as handle:
            rules = tomllib.load(handle)
        with semantic_file.open("rb") as handle:
            semantic = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise _fail("config", "chargement TOML impossible: %s" % exc) from exc
    return Registry(rules, semantic)
