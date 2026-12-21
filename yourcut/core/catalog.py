"""Catalogue de commandes Craft et allowlist fermée YourCut (tâche 26).

Pipeline (docs/taches20/t15-a.md + t15-b.md) :

1. **Génération** : le catalogue est généré depuis le JSON des CLI Craft
   (``filmcraft-cli commands --json`` et équivalents), jamais maintenu à la
   main. ``enabled`` et les raccourcis personnalisés sont de l'état
   utilisateur : ils sont exclus du catalogue généré.
2. **Classification défaut fermé** : une commande nouvelle ou non classée
   par une règle curatée est ``interne`` (invisible pour l'IA). Elle ne
   devient jamais exposable toute seule après un sync upstream.
3. **Niveau 0 jamais exposé** : ``command_run``/``command_batch``, les
   outils ``ui_*``, les scripts, ``prefs.*``, ``shortcuts.*``, la
   destruction d'historique, les téléchargements/publications, les imports
   et ouvertures/sauvegardes par chemin libre restent ``interdit`` —
   aucune règle curatée ni aucune allowlist ne peut les débloquer.
4. **Allowlist (commande, paramètres)** : seule une commande explicitement
   allowlistée, avec la liste exacte de ses paramètres transmissibles par
   l'IA, est appelable. Les paramètres dangereux (``path`` libre, ``force``,
   ``deleteFiles``, ``all``, ``overwrite``…) ne sont jamais transmissibles :
   ils sont résolus/forçés côté serveur YourCut, ou la commande passe par
   un outil sémantique ``yourcut.*`` en mode ``garde`` (niveau 1).

Aucune dépendance externe : bibliothèque standard uniquement.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

try:
    from . import durability
except ImportError:  # module chargé par fichier / top-level (tests)
    try:
        import durability  # type: ignore
    except ImportError:
        import importlib.util as _ilu_d
        import sys as _sys_d
        _spec_d = _ilu_d.spec_from_file_location(
            "_yourcut_core_durability",
            Path(__file__).resolve().parent / "durability.py")
        durability = _ilu_d.module_from_spec(_spec_d)
        _sys_d.modules.setdefault(_spec_d.name, durability)
        _spec_d.loader.exec_module(durability)

__all__ = [
    "Allowlist",
    "AllowlistEntry",
    "CallRefused",
    "Catalog",
    "CatalogError",
    "Classification",
    "Command",
    "ParamSpec",
    "Rules",
    "build_allowlist",
    "classify",
    "generate_catalog",
    "is_dangerous_param",
    "main",
    "niveau0_reason",
    "parse_params_doc",
]

SCHEMA = "yourcut.catalog/1"


class CatalogError(ValueError):
    """Catalogue, règles ou allowlist invalides (génération refusée)."""


class CallRefused(CatalogError):
    """Appel de commande refusé par l'allowlist (défaut fermé)."""


class Classification(str, Enum):
    """Classification curatée d'une commande Craft.

    - ``INTERDIT`` : niveau 0, jamais exposé à l'IA, aucune approbation
      ne le débloque.
    - ``INTERNE`` : défaut fermé ; utilisable par le serveur YourCut
      lui-même, invisible pour l'IA.
    - ``READ`` / ``WRITE`` : exposable uniquement via l'allowlist exacte.
    - ``GARDE`` : niveau 1 ; seulement via un outil sémantique
      ``yourcut.*`` avec approbation renforcée (plan + hash), cibles
      explicites et chemins résolus côté serveur.
    """

    INTERDIT = "interdit"
    INTERNE = "interne"
    READ = "read"
    WRITE = "write"
    GARDE = "garde"

    @classmethod
    def parse(cls, value: Any) -> "Classification":
        if isinstance(value, cls):
            return value
        aliases = {
            "interdit": cls.INTERDIT, "forbidden": cls.INTERDIT,
            "niveau0": cls.INTERDIT, "niveau-0": cls.INTERDIT,
            "interne": cls.INTERNE, "internal": cls.INTERNE,
            "read": cls.READ, "lecture": cls.READ,
            "write": cls.WRITE, "ecriture": cls.WRITE, "écriture": cls.WRITE,
            "garde": cls.GARDE, "guarded": cls.GARDE, "gardé": cls.GARDE,
            "niveau1": cls.GARDE, "niveau-1": cls.GARDE,
            "semantic": cls.GARDE, "sémantique": cls.GARDE,
        }
        key = str(value).strip().lower()
        if key not in aliases:
            raise CatalogError(f"classification inconnue : {value!r}")
        return aliases[key]


# ---------------------------------------------------------------------------
# Paramètres dangereux : jamais transmissibles par l'IA (t15-b).
# Comparaison sur le nom normalisé (minuscules, alphanumérique seul), donc
# ``deleteFiles``, ``delete_files`` et ``DELETEFILES`` sont équivalents.
# ---------------------------------------------------------------------------

def _norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


_DANGEROUS_PARAMS = frozenset({
    # Chemins libres : résolus côté serveur depuis un asset_id / une racine.
    "path", "paths", "folder", "dir", "directory", "filename",
    "filepath", "outputpath", "inputpath", "url", "uri", "href",
    # Drapeaux destructeurs ou contournements.
    "force", "deletefiles", "all", "overwrite", "replace", "activate",
    "allowoffline", "allow_offline",
    # Cible implicite = sélection courante de l'utilisateur.
    "selection", "useselection", "selected",
})


def is_dangerous_param(name: str) -> bool:
    """Vrai si ce paramètre ne doit jamais être transmis par l'IA."""
    norm = _norm_name(name)
    if norm in _DANGEROUS_PARAMS:
        return True
    # Toute variante de chemin libre : templatePath, scratchDiskPaths, …
    return norm.endswith("path") or norm.endswith("paths")


# ---------------------------------------------------------------------------
# Niveau 0 : jamais exposé, prioritaire sur toute règle/allowlist (t15-b).
# ---------------------------------------------------------------------------

_FORBIDDEN_EXACT = frozenset({
    # Porte totale et contournement.
    "command_run", "command_batch", "command.run", "command.batch",
    "engine.execute", "engine_execute", "app.quit", "app.exit",
    "file.closeallprojects", "file.closeallotherprojects",
    # Destruction d'historique et de récupération.
    "history.clear", "history.deleteredoable",
    "file.revert", "file.discardrecovery", "file.recover",
    "mediacache.clean",
    "sequence.deleterenderfiles", "sequence.deleterenderfilesintoout",
    # Réglages et chemins de travail.
    "file.projectsettings.scratchdisks", "file.projectmanager",
    # Fichiers par chemin libre (lecture/écriture arbitraires).
    "file.open", "file.save", "file.saveas", "file.savecopy",
    "file.saveastemplate", "file.reveal",
    "mediabrowser.openinsource",
    # Médias sources : suppression / relink hors contrôle.
    "media.replacefootage", "media.linkmedia", "media.relink",
    "media.autorelink", "media.makeoffline", "media.offlineall",
    "media.detachproxies",
})

_FORBIDDEN_EXACT_NORM = frozenset(
    re.sub(r"[^a-z0-9]", "", x) for x in _FORBIDDEN_EXACT)

_FORBIDDEN_FIRST_SEGMENTS = frozenset({
    "ui",          # ui_click, ui.set, … contournent les garde-fous moteur
    "script", "scripts", "extendscript",
    "prefs", "preferences",
    "shortcuts",
    "plugin", "plugins",
})

# Segments signalant réseau / exécution, où qu'ils apparaissent dans l'id.
# « send »/« share » seuls ou en envoi explicite : un bus audio
# ``mixer.sendLevel`` n'est pas un envoi réseau.
_FORBIDDEN_SEGMENT_PREFIXES = (
    "download", "upload", "publish",
    "sendto", "sendfile", "shareto", "sharelink", "sharefile",
    "import",       # import = surface d'attaque ; passe par asset_import
    "loadplugin", "installplugin", "runscript", "executescript",
)
_FORBIDDEN_SEGMENTS = frozenset({"send", "share"})


def _segments(command_id: str) -> list:
    return [s for s in re.split(r"[._\-]+", command_id.lower()) if s]


def niveau0_reason(command_id: str) -> Optional[str]:
    """Raison niveau 0 si la commande est interdite d'exposition, sinon None.

    Le contrôle est insensible à la casse et aux séparateurs : un alias
    ``UI.Click`` ou ``script_importText`` hérite de l'exclusion.
    """
    cid = str(command_id).strip()
    low = cid.lower()
    if low in _FORBIDDEN_EXACT or _norm_name(cid) in _FORBIDDEN_EXACT_NORM:
        return "niveau0: commande interdite (t15-b)"
    segs = _segments(cid)
    if not segs:
        return "niveau0: id vide"
    if segs[0] in _FORBIDDEN_FIRST_SEGMENTS:
        return f"niveau0: famille {segs[0]}.* jamais exposée"
    if low.startswith(("ui_", "ui.", "ui-")):
        return "niveau0: outil ui_* jamais exposé"
    for seg in segs:
        if seg in _FORBIDDEN_SEGMENTS:
            return f"niveau0: segment {seg} (réseau/publication)"
        if seg in ("script", "scripts", "extendscript", "ui"):
            return f"niveau0: segment {seg} jamais exposé"
        for prefix in _FORBIDDEN_SEGMENT_PREFIXES:
            if seg.startswith(prefix):
                return f"niveau0: segment {seg} (réseau/import/script)"
    return None


# ---------------------------------------------------------------------------
# Documentation des paramètres CLI -> ParamSpec.
# FilmCraft/SoundCraft : chaîne descriptive JSON-ish, ex.
#   {"name":str,"width":u32=1920,"mix":"Stereo|Mono|5.1|Adaptive"?}
# EffectCraft : JSON Schema (cmd/schema.rs). Les deux sont acceptés.
# Un doc non parsable est une erreur de génération, jamais un schéma vide
# silencieux (t15-a §3.3).
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ParamSpec:
    name: str
    type: str = "string"
    required: bool = True
    default: Any = None
    choices: tuple = ()

    @property
    def dangerous(self) -> bool:
        return is_dangerous_param(self.name)

    def json_schema(self) -> dict:
        mapping = {
            "str": "string", "string": "string", "text": "string",
            "bool": "boolean", "boolean": "boolean",
            "int": "integer", "i8": "integer", "i16": "integer",
            "i32": "integer", "i64": "integer", "u8": "integer",
            "u16": "integer", "u32": "integer", "u64": "integer",
            "usize": "integer", "isize": "integer",
            "float": "number", "f32": "number", "f64": "number",
            "double": "number", "number": "number", "time": "number",
            "array": "array", "list": "array", "vec": "array",
            "object": "object", "dict": "object", "map": "object",
        }
        schema: dict = {"type": mapping.get(self.type.lower(), "string")}
        if self.choices:
            schema["enum"] = list(self.choices)
        if self.default is not None:
            schema["default"] = self.default
        return schema


def _split_top_level(text: str, sep: str = ",") -> list:
    parts, depth, quote, current = [], 0, None, []
    for ch in text:
        if quote:
            current.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            current.append(ch)
        elif ch in "[{(":
            depth += 1
            current.append(ch)
        elif ch in "]})":
            depth -= 1
            current.append(ch)
        elif ch == sep and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(ch)
    if current or text.strip():
        parts.append("".join(current))
    return [p.strip() for p in parts if p.strip()]


_PARAM_RE = re.compile(
    r'^"?([A-Za-z_][A-Za-z0-9_]*(?:\|[A-Za-z_][A-Za-z0-9_]*)*)"?\s*(\?)?\s*:\s*(.+)$', re.DOTALL)


def _parse_param_expr(name: str, expr: str, optional: bool) -> ParamSpec:
    expr = expr.strip()
    # Human note in parentheses after the type.
    if " (" in expr and expr.endswith(")"):
        expr = expr.split(" (", 1)[0].strip()
    if expr.endswith("?"):
        optional = True
        expr = expr[:-1].strip()
    default = None
    # Valeur par défaut après le premier '='.
    if "=" in expr:
        head, _, tail = expr.partition("=")
        # Ne pas confondre avec un choix contenant '=' entre guillemets.
        if head.count('"') % 2 == 0:
            expr = head.strip()
            raw_default = tail.strip().strip('"').strip("'")
            default = _coerce_default(raw_default)
    choices: tuple = ()
    ptype = expr
    if len(expr) >= 2 and expr[0] in "\"'" and expr[-1] == expr[0]:
        inner = expr[1:-1]
        if "|" in inner:
            choices = tuple(c.strip() for c in inner.split("|") if c.strip())
            ptype = "string"
        else:
            ptype = inner
    elif "|" in expr:
        alts = [a.strip() for a in expr.split("|") if a.strip()]
        non_null = [a for a in alts if a.lower() not in ("null", "none")]
        if len(non_null) != len(alts):
            optional = True
        if len(non_null) == 1:
            ptype = non_null[0]
        elif non_null and all(
                re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", a) for a in non_null) \
                and not any(a.lower() in _TYPE_NAMES for a in non_null):
            choices = tuple(non_null)
            ptype = "string"
        else:
            ptype = non_null[0] if non_null else "string"
    ptype = ptype.strip().strip("[]").strip() or "string"
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_<>\[\]]*", ptype):
        # Real Craft docs contain shapes like [..], 1..16, [x,y]:
        # keep the parameter as opaque (never allowlistable by type)
        # instead of failing the whole catalog generation.
        if (any(c.isalnum() for c in expr) or ".." in expr or "…" in expr) and all(ord(c) >= 32 for c in expr):
            ptype = "opaque"
        else:
            raise CatalogError(
                f"paramètre {name!r} : type non parsable {expr!r}")
    return ParamSpec(name=name, type=ptype, required=not optional,
                     default=default, choices=choices)


_TYPE_NAMES = frozenset({
    "str", "string", "bool", "boolean", "int", "float", "double",
    "number", "array", "list", "object", "dict", "time",
    "i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64",
})


def _coerce_default(raw: str) -> Any:
    if raw.lower() in ("true", "false"):
        return raw.lower() == "true"
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        return raw


def parse_params_doc(doc: Any) -> tuple:
    """Parse le champ ``params`` d'une commande CLI en ``ParamSpec``.

    Accepte la chaîne descriptive Film/SoundCraft, un JSON Schema
    EffectCraft, un dict nom->type ou une liste de dicts. Toute forme non
    reconnue lève ``CatalogError`` : pas de schéma vide silencieux.
    """
    if doc is None or doc == "" or doc == "{}" or doc == {} or doc == []:
        return ()
    specs: list = []
    if isinstance(doc, Mapping):
        props = doc.get("properties")
        if isinstance(props, Mapping):
            required = set(doc.get("required") or ())
            for name, sub in props.items():
                sub = sub if isinstance(sub, Mapping) else {}
                specs.append(ParamSpec(
                    name=str(name),
                    type=str(sub.get("type") or "string"),
                    required=str(name) in required,
                    default=sub.get("default"),
                    choices=tuple(sub.get("enum") or ()),
                ))
        else:
            for name, expr in doc.items():
                if isinstance(expr, Mapping):
                    specs.append(ParamSpec(
                        name=str(name),
                        type=str(expr.get("type") or "string"),
                        required=bool(expr.get("required", True)),
                        default=expr.get("default"),
                        choices=tuple(expr.get("enum") or ()),
                    ))
                else:
                    specs.append(_parse_param_expr(
                        str(name), str(expr), optional=False))
    elif isinstance(doc, (list, tuple)):
        for item in doc:
            if isinstance(item, Mapping) and "name" in item:
                specs.append(ParamSpec(
                    name=str(item["name"]),
                    type=str(item.get("type") or "string"),
                    required=bool(item.get("required", True)),
                    default=item.get("default"),
                    choices=tuple(item.get("enum") or item.get("choices")
                                  or ()),
                ))
            elif isinstance(item, str):
                specs.append(_parse_param_expr(item, "string", False))
            else:
                raise CatalogError(f"paramètre non parsable : {item!r}")
    elif isinstance(doc, str):
        text = doc.strip()
        if not text.startswith("{"):
            return ()
        if text.startswith("{"):
            # Trailing human notes after the closing brace are ignored.
            depth = 0
            for i, ch in enumerate(text):
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        text = text[1:i].strip()
                        break
        if not text:
            return ()
        for part in _split_top_level(text):
            if part.strip().startswith("…"):
                continue
            match = _PARAM_RE.match(part)
            if not match:
                raise CatalogError(
                    f"documentation params non parsable : {part!r} "
                    f"(dans {doc!r})")
            name, opt_mark, expr = match.groups()
            # "a|b|c": … alternatives: first name kept, opaque type.
            specs.append(_parse_param_expr(name.split("|")[0], expr, bool(opt_mark)))
    else:
        raise CatalogError(f"documentation params non parsable : {doc!r}")
    names = [s.name for s in specs]
    if len(names) != len(set(names)):
        raise CatalogError(f"paramètres en double : {names}")
    for spec in specs:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", spec.name):
            raise CatalogError(f"nom de paramètre invalide : {spec.name!r}")
    return tuple(specs)


# ---------------------------------------------------------------------------
# Règles curatées de classification.
# Priorité : niveau 0 > exception exacte > préfixe le plus long > interne.
# Un préfixe classe, il n'allowliste jamais (allowlist = ids exacts).
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Rules:
    exact: Mapping = None
    prefixes: Mapping = None

    def __post_init__(self):
        object.__setattr__(self, "exact", dict(self.exact or {}))
        object.__setattr__(self, "prefixes", dict(self.prefixes or {}))
        for prefix in self.prefixes:
            bare = prefix.split(":", 1)[-1]
            if not bare.endswith((".", "_")) or "*" in bare:
                raise CatalogError(
                    f"préfixe de règle invalide {prefix!r} : doit finir "
                    "par '.' ou '_' et ne contenir aucun joker")

    @classmethod
    def from_dict(cls, data: Any) -> "Rules":
        if data is None:
            return cls()
        if isinstance(data, Rules):
            return data
        if not isinstance(data, Mapping):
            raise CatalogError(f"règles invalides : {data!r}")
        if "exact" in data or "prefixes" in data:
            return cls(exact=data.get("exact") or {},
                       prefixes=data.get("prefixes") or {})
        return cls(exact=dict(data))

    def lookup(self, engine: str, command_id: str):
        """Retourne (Classification, 'exact'|'prefix') ou (None, None)."""
        for key in (f"{engine}:{command_id}", command_id):
            if key in self.exact:
                return Classification.parse(self.exact[key]), "exact"
        best = None
        for prefix, value in self.prefixes.items():
            if ":" in prefix:
                eng, bare = prefix.split(":", 1)
                if eng != engine:
                    continue
            else:
                bare = prefix
            if command_id.startswith(bare) and (
                    best is None or len(bare) > len(best[0])):
                best = (bare, value)
        if best is not None:
            return Classification.parse(best[1]), "prefix"
        return None, None


def classify(engine: str, command_id: str, params: Sequence = (),
             journal: Optional[bool] = None,
             rules: Optional[Rules] = None):
    """Classification défaut fermé d'une commande. Retourne (classe, raisons).

    - Niveau 0 : prioritaire, aucune règle ne le débloque.
    - Sans règle curatée : ``interne``.
    - ``read`` par préfixe exige ``journal=False`` prouvé (t15-a : les deux
      conditions) ; ``read`` exact curaté est accepté si le journal est
      inconnu, refusé s'il contredit (``journal=True``).
    - ``write`` par préfixe exige ``journal=True`` prouvé ; symétrique.
    - Une commande ``read``/``write`` acceptant un paramètre dangereux
      (chemin libre, ``force``, ``all``…) est rétrogradée ``garde`` :
      elle ne passe que par un outil sémantique qui résout/force ces
      paramètres côté serveur.
    """
    reason0 = niveau0_reason(command_id)
    if reason0:
        return Classification.INTERDIT, (reason0,)
    rules = Rules.from_dict(rules)
    wanted, kind = rules.lookup(engine, command_id)
    if wanted is None:
        return Classification.INTERNE, ("défaut fermé : aucune règle",)
    if wanted is Classification.INTERDIT:
        return wanted, (f"interdit par règle {kind}",)
    if wanted is Classification.INTERNE:
        return wanted, (f"interne par règle {kind}",)
    if wanted is Classification.READ:
        if journal is True:
            return Classification.INTERNE, (
                "read contredit par journal=true : défaut fermé",)
        if journal is None and kind == "prefix":
            return Classification.INTERNE, (
                "read par préfixe sans journal=false prouvé : fermé",)
    if wanted is Classification.WRITE:
        if journal is False:
            return Classification.INTERNE, (
                "write contredit par journal=false : défaut fermé",)
        if journal is None and kind == "prefix":
            return Classification.INTERNE, (
                "write par préfixe sans journal=true prouvé : fermé",)
    reasons = [f"{wanted.value} par règle {kind}"]
    dangerous = [p.name for p in params if p.dangerous]
    if dangerous and wanted in (Classification.READ, Classification.WRITE):
        reasons.append(
            "paramètres dangereux "
            + ", ".join(sorted(dangerous))
            + " : rétrogradé garde (résolus côté serveur)")
        return Classification.GARDE, tuple(reasons)
    return wanted, tuple(reasons)


# ---------------------------------------------------------------------------
# Commande et catalogue généré.
# ---------------------------------------------------------------------------

_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.\-]*$")
_ENGINE_RE = re.compile(r"^[a-z][a-z0-9\-]*$")


@dataclass(frozen=True)
class Command:
    engine: str
    id: str
    label: str = ""
    menu: str = ""
    params_doc: Optional[str] = None
    params: tuple = ()
    journal: Optional[bool] = None
    shortcut: Optional[str] = None
    classification: Classification = Classification.INTERNE
    reasons: tuple = ()

    @property
    def key(self) -> str:
        return f"{self.engine}:{self.id}"

    @property
    def param_names(self) -> tuple:
        return tuple(p.name for p in self.params)

    def param(self, name: str) -> Optional[ParamSpec]:
        for spec in self.params:
            if spec.name == name:
                return spec
        return None

    @property
    def dangerous_params(self) -> tuple:
        return tuple(p.name for p in self.params if p.dangerous)

    def params_schema(self, only: Optional[Iterable] = None) -> dict:
        """JSON Schema des paramètres (``only`` = sous-ensemble allowlisté)."""
        allowed = None if only is None else set(only)
        props, required = {}, []
        for spec in self.params:
            if allowed is not None and spec.name not in allowed:
                continue
            props[spec.name] = spec.json_schema()
            if spec.required:
                required.append(spec.name)
        schema: dict = {
            "type": "object",
            "properties": props,
            "additionalProperties": False,
        }
        if required:
            schema["required"] = required
        return schema

    def to_dict(self) -> dict:
        return {
            "engine": self.engine,
            "id": self.id,
            "label": self.label,
            "menu": self.menu,
            "params_doc": self.params_doc,
            "params_schema": self.params_schema(),
            "dangerous_params": list(self.dangerous_params),
            "journal": self.journal,
            "shortcut": self.shortcut,
            "classification": self.classification.value,
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True)
class Catalog:
    """Catalogue généré, trié et déterministe (deux générations = même hash)."""

    commands: tuple = ()

    def __iter__(self):
        return iter(self.commands)

    def __len__(self) -> int:
        return len(self.commands)

    def get(self, engine: str, command_id: str) -> Optional[Command]:
        for cmd in self.commands:
            if cmd.engine == engine and cmd.id == command_id:
                return cmd
        return None

    def require(self, engine: str, command_id: str) -> Command:
        cmd = self.get(engine, command_id)
        if cmd is None:
            raise CatalogError(f"commande inconnue : {engine}:{command_id}")
        return cmd

    def counts(self) -> dict:
        result = {c.value: 0 for c in Classification}
        for cmd in self.commands:
            result[cmd.classification.value] += 1
        result["total"] = len(self.commands)
        return result

    def _canonical(self) -> str:
        return json.dumps(
            [c.to_dict() for c in self.commands],
            sort_keys=True, ensure_ascii=False, separators=(",", ":"))

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self._canonical().encode("utf-8")).hexdigest()

    def to_dict(self) -> dict:
        return {
            "schema": SCHEMA,
            "generated": "ne pas éditer : régénérer depuis les CLI Craft",
            "sha256": self.sha256,
            "counts": self.counts(),
            "commands": [c.to_dict() for c in self.commands],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True,
                          ensure_ascii=False, indent=2) + "\n"

    @classmethod
    def from_dict(cls, data: Mapping) -> "Catalog":
        """Recharge un catalogue généré, en re-vérifiant le niveau 0.

        Un catalogue trafiqué qui classerait ``script.*`` en ``read`` est
        re-fermé à la lecture : le niveau 0 ne dépend pas du fichier.
        """
        if not isinstance(data, Mapping) or \
                not isinstance(data.get("commands"), list):
            raise CatalogError("catalogue généré invalide : 'commands' absent")
        commands = []
        seen = set()
        for entry in data["commands"]:
            engine, cid = str(entry.get("engine", "")), str(entry.get("id", ""))
            if (engine, cid) in seen:
                raise CatalogError(f"commande en double : {engine}:{cid}")
            seen.add((engine, cid))
            params = parse_params_doc(
                entry.get("params_doc") or entry.get("params_schema"))
            stored = Classification.parse(
                entry.get("classification", "interne"))
            reason0 = niveau0_reason(cid)
            if reason0:
                stored, reasons = Classification.INTERDIT, (reason0,)
            else:
                reasons = tuple(entry.get("reasons") or ())
            commands.append(Command(
                engine=engine, id=cid,
                label=str(entry.get("label") or ""),
                menu=str(entry.get("menu") or ""),
                params_doc=entry.get("params_doc"),
                params=params,
                journal=entry.get("journal"),
                shortcut=entry.get("shortcut"),
                classification=stored, reasons=reasons))
        commands.sort(key=lambda c: (c.engine, c.id))
        catalog = cls(commands=tuple(commands))
        declared = data.get("sha256")
        if declared and declared != catalog.sha256:
            raise CatalogError(
                "catalogue généré trafiqué ou périmé : hash déclaré "
                f"{declared} != hash recalculé {catalog.sha256}")
        return catalog

    def diff(self, other: "Catalog") -> dict:
        """Diff vs un catalogue plus récent (signal de sync upstream)."""
        mine = {c.key: c.to_dict() for c in self.commands}
        theirs = {c.key: c.to_dict() for c in other.commands}
        return {
            "added": sorted(set(theirs) - set(mine)),
            "removed": sorted(set(mine) - set(theirs)),
            "changed": sorted(
                k for k in set(mine) & set(theirs)
                if mine[k] != theirs[k]),
        }


def _payload_commands(engine: str, payload: Any) -> list:
    if isinstance(payload, (str, bytes)):
        try:
            payload = json.loads(payload)
        except (ValueError, UnicodeDecodeError) as exc:
            raise CatalogError(
                f"{engine} : JSON commandes CLI illisible : {exc}") from exc
    if isinstance(payload, Mapping):
        for key in ("commands", "items", "results"):
            if isinstance(payload.get(key), list):
                return payload[key]
        if "id" in payload:
            return [payload]
        raise CatalogError(
            f"{engine} : payload sans liste de commandes "
            f"(clés : {sorted(payload)})")
    if isinstance(payload, (list, tuple)):
        return list(payload)
    raise CatalogError(f"{engine} : payload commandes invalide : "
                       f"{type(payload).__name__}")


def generate_catalog(sources: Any, rules: Any = None) -> Catalog:
    """Génère le catalogue depuis les JSON des CLI Craft.

    ``sources`` : mapping ``moteur -> payload`` (liste, dict avec
    ``commands``, ou texte JSON) tel que produit par
    ``<moteur>-cli commands --json``. ``enabled`` et les raccourcis
    personnalisés sont ignorés (état utilisateur, jamais figés).
    Ids en double par moteur et docs params non parsables = erreurs.
    """
    if isinstance(sources, Mapping):
        items = list(sources.items())
    else:
        items = list(sources)
    rules = Rules.from_dict(rules)
    commands: list = []
    seen: set = set()
    duplicates: list = []
    for engine, payload in items:
        engine = str(engine).strip().lower()
        if not _ENGINE_RE.match(engine):
            raise CatalogError(f"nom de moteur invalide : {engine!r}")
        for entry in _payload_commands(engine, payload):
            if not isinstance(entry, Mapping):
                raise CatalogError(
                    f"{engine} : entrée commande invalide : {entry!r}")
            cid = entry.get("id")
            if not isinstance(cid, str) or not _ID_RE.match(cid.strip()):
                raise CatalogError(
                    f"{engine} : id de commande invalide : {cid!r}")
            cid = cid.strip()
            if (engine, cid) in seen:
                duplicates.append(f"{engine}:{cid}")
                continue
            seen.add((engine, cid))
            raw_params = entry.get("params")
            if raw_params is None:
                raw_params = entry.get("params_doc")
            if raw_params is None:
                raw_params = entry.get("params_schema",
                                       entry.get("schema"))
            try:
                params = parse_params_doc(raw_params)
            except CatalogError as exc:
                raise CatalogError(f"{engine}:{cid} : {exc}") from exc
            journal = entry.get("journal")
            if journal is not None and not isinstance(journal, bool):
                raise CatalogError(
                    f"{engine}:{cid} : journal doit être booléen ou absent")
            classification, reasons = classify(
                engine, cid, params, journal, rules)
            shortcut = entry.get("shortcut") or entry.get("defaultShortcut")
            commands.append(Command(
                engine=engine, id=cid,
                label=str(entry.get("label") or ""),
                menu=str(entry.get("menu") or ""),
                params_doc=raw_params if isinstance(raw_params, str)
                else None,
                params=params, journal=journal,
                shortcut=str(shortcut) if shortcut else None,
                classification=classification, reasons=reasons))
    if duplicates:
        raise CatalogError(
            "ids de commandes en double : " + ", ".join(sorted(duplicates)))
    commands.sort(key=lambda c: (c.engine, c.id))
    return Catalog(commands=tuple(commands))


# ---------------------------------------------------------------------------
# Allowlist exacte (commande + paramètres transmissibles).
# ---------------------------------------------------------------------------

_TOOL_RE = re.compile(r"^yourcut\.[a-z][a-z0-9_]*$")

# Modes d'appel autorisés par classification. Interne/interdit : aucun.
_MODES_BY_CLASS = {
    Classification.READ: frozenset({"read"}),
    Classification.WRITE: frozenset({"write", "garde"}),
    Classification.GARDE: frozenset({"garde"}),
    Classification.INTERNE: frozenset(),
    Classification.INTERDIT: frozenset(),
}
_MODE_ALIASES = {"read": "read", "lecture": "read", "write": "write",
                 "ecriture": "write", "garde": "garde",
                 "guarded": "garde", "niveau1": "garde"}


@dataclass(frozen=True)
class AllowlistEntry:
    engine: str
    command_id: str
    allowed_params: tuple = ()
    required_params: tuple = ()
    mode: Optional[str] = None      # déduit de la classification si absent
    tool: Optional[str] = None      # outil sémantique yourcut.* porteur

    @property
    def key(self) -> str:
        return f"{self.engine}:{self.command_id}"


@dataclass(frozen=True)
class Allowlist:
    catalog: Catalog
    entries: tuple = ()

    def get(self, engine: str, command_id: str) -> Optional[AllowlistEntry]:
        for entry in self.entries:
            if entry.engine == engine and entry.command_id == command_id:
                return entry
        return None

    def __contains__(self, key) -> bool:
        engine, command_id = key
        return self.get(engine, command_id) is not None

    def to_dict(self) -> dict:
        out = []
        for entry in self.entries:
            cmd = self.catalog.require(entry.engine, entry.command_id)
            out.append({
                "engine": entry.engine,
                "id": entry.command_id,
                "mode": entry.mode,
                "tool": entry.tool,
                "allowed_params": list(entry.allowed_params),
                "required_params": list(entry.required_params),
                "params_schema": cmd.params_schema(entry.allowed_params),
            })
        return {"schema": "yourcut.allowlist/1", "entries": out}

    # -- Validation d'appel -------------------------------------------------
    def validate_call(self, engine: str, command_id: str,
                      params: Optional[Mapping] = None,
                      tool: Optional[str] = None) -> dict:
        """Valide un appel IA et retourne les paramètres assainis (copie).

        Refus (``CallRefused``) si : commande absente de l'allowlist
        (inconnue, nouvelle upstream, interne ou niveau 0), outil
        sémantique différent, paramètre non allowlisté ou dangereux
        (chemin libre, ``force``, ``deleteFiles``…), paramètre requis
        manquant, cible explicite absente en écriture (jamais la
        sélection courante par défaut), type ou choix invalide.
        """
        params = {} if params is None else params
        if not isinstance(params, Mapping):
            raise CallRefused(f"{engine}:{command_id} : paramètres non-objet")
        entry = self.get(engine, command_id)
        if entry is None:
            cmd = self.catalog.get(engine, command_id)
            if cmd is not None and \
                    cmd.classification is Classification.INTERDIT:
                raise CallRefused(
                    f"{engine}:{command_id} : niveau 0, jamais exposé")
            raise CallRefused(
                f"{engine}:{command_id} : hors allowlist (défaut fermé)")
        if entry.tool is not None and tool != entry.tool:
            raise CallRefused(
                f"{engine}:{command_id} : réservé à l'outil {entry.tool}")
        cmd = self.catalog.require(engine, command_id)
        allowed = set(entry.allowed_params)
        for name in params:
            if not isinstance(name, str):
                raise CallRefused(
                    f"{engine}:{command_id} : nom de paramètre invalide")
            if is_dangerous_param(name):
                raise CallRefused(
                    f"{engine}:{command_id} : paramètre dangereux "
                    f"{name!r} jamais transmissible (résolu côté serveur)")
            if name not in allowed:
                raise CallRefused(
                    f"{engine}:{command_id} : paramètre {name!r} "
                    "hors allowlist")
        required = set(entry.required_params)
        required.update(
            p.name for p in cmd.params
            if p.required and p.name in allowed)
        # Cibles explicites obligatoires en écriture : un paramètre *Id
        # allowlisté ne peut pas être omis (sinon = sélection courante).
        if entry.mode in ("write", "garde"):
            required.update(
                name for name in allowed
                if _norm_name(name).endswith(("id", "ids")))
        missing = sorted(n for n in required if n not in params)
        if missing:
            raise CallRefused(
                f"{engine}:{command_id} : paramètres requis manquants : "
                + ", ".join(missing))
        for name, value in params.items():
            if name in required and value in ([], {}, ""):
                raise CallRefused(
                    f"{engine}:{command_id} : cible/paramètre requis "
                    f"{name!r} vide (cible explicite obligatoire)")
            _check_value(cmd, cmd.param(name), value)
        return copy.deepcopy(dict(params))


def _check_value(cmd: Command, spec: Optional[ParamSpec], value: Any):
    if spec is None:  # ne devrait pas arriver après le contrôle allowlist
        raise CallRefused(f"{cmd.key} : paramètre inconnu")
    where = f"{cmd.key} : paramètre {spec.name!r}"
    if spec.choices and value not in spec.choices:
        raise CallRefused(
            f"{where} hors choix {list(spec.choices)} : {value!r}")
    ptype = spec.type.lower()
    if ptype in ("bool", "boolean"):
        if not isinstance(value, bool):
            raise CallRefused(f"{where} doit être booléen")
    elif ptype in ("int", "i8", "i16", "i32", "i64", "u8", "u16", "u32",
                   "u64", "usize", "isize", "integer"):
        if isinstance(value, bool) or not isinstance(value, int):
            raise CallRefused(f"{where} doit être un entier")
        if ptype.startswith("u") and value < 0:
            raise CallRefused(f"{where} doit être >= 0")
        bits = {"i8": 8, "i16": 16, "i32": 32, "i64": 64,
                "u8": 8, "u16": 16, "u32": 32, "u64": 64}.get(ptype)
        if bits is not None:
            low = 0 if ptype.startswith("u") else -(2 ** (bits - 1))
            high = 2 ** bits - 1 if ptype.startswith("u") \
                else 2 ** (bits - 1) - 1
            if not low <= value <= high:
                raise CallRefused(
                    f"{where} hors bornes {ptype} [{low}, {high}]")
    elif ptype in ("float", "f32", "f64", "double", "number", "time"):
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(value):
            raise CallRefused(f"{where} doit être un nombre fini")
        if ptype == "time" and value < 0:
            raise CallRefused(f"{where} doit être >= 0")
    elif ptype in ("array", "list", "vec"):
        if not isinstance(value, list):
            raise CallRefused(f"{where} doit être une liste")
        if any(isinstance(v, str) and "\x00" in v for v in value):
            raise CallRefused(f"{where} contient un caractère NUL")
    elif ptype in ("object", "dict", "map"):
        if not isinstance(value, Mapping):
            raise CallRefused(f"{where} doit être un objet")
    elif ptype in ("str", "string", "text"):
        if not isinstance(value, str) or "\x00" in value:
            raise CallRefused(f"{where} doit être une chaîne sans NUL")
        if len(value) > 100_000:
            raise CallRefused(f"{where} trop long")
    else:
        # Type métier (itemId, clipId, binId…) : identifiant scalaire
        # YourCut, jamais un objet/chemin structuré transmis tel quel.
        if isinstance(value, bool) or not isinstance(value, (str, int)) \
                or (isinstance(value, str)
                    and (not value.strip() or "\x00" in value)):
            raise CallRefused(
                f"{where} doit être un identifiant scalaire non vide")


def _entry_from_spec(spec: Any) -> AllowlistEntry:
    if isinstance(spec, AllowlistEntry):
        return spec
    if not isinstance(spec, Mapping):
        raise CatalogError(f"entrée allowlist invalide : {spec!r}")
    return AllowlistEntry(
        engine=str(spec.get("engine") or ""),
        command_id=str(spec.get("id") or spec.get("command_id") or ""),
        allowed_params=tuple(spec.get("allowed_params")
                             or spec.get("params") or ()),
        required_params=tuple(spec.get("required_params") or ()),
        mode=spec.get("mode"),
        tool=spec.get("tool"),
    )


def build_allowlist(catalog: Catalog, specs: Iterable) -> Allowlist:
    """Construit et vérifie l'allowlist contre le catalogue.

    Toutes les violations sont collectées puis levées ensemble. Refusés :
    jokers/préfixes (ids exacts seulement), commandes inconnues, internes
    ou niveau 0, mode incompatible avec la classification (un outil read
    ne cite jamais une commande write/garde), paramètres inconnus ou
    dangereux dans l'allowlist, paramètres requis non couverts.
    """
    errors: list = []
    entries: list = []
    seen: set = set()
    for raw in specs:
        try:
            entry = _entry_from_spec(raw)
        except CatalogError as exc:
            errors.append(str(exc))
            continue
        label = entry.key or repr(raw)
        if "*" in entry.command_id or entry.command_id.endswith((".", "_")) \
                or not _ID_RE.match(entry.command_id or ""):
            errors.append(
                f"{label} : id exact requis, joker/préfixe interdit")
            continue
        if entry.key in seen:
            errors.append(f"{label} : entrée allowlist en double")
            continue
        seen.add(entry.key)
        cmd = catalog.get(entry.engine, entry.command_id)
        if cmd is None:
            errors.append(f"{label} : commande inconnue du catalogue")
            continue
        if niveau0_reason(entry.command_id) or \
                cmd.classification is Classification.INTERDIT:
            errors.append(f"{label} : niveau 0, jamais allowlistable")
            continue
        mode = entry.mode
        if mode is not None:
            mode = _MODE_ALIASES.get(str(mode).strip().lower())
            if mode is None:
                errors.append(f"{label} : mode inconnu {entry.mode!r}")
                continue
        else:
            mode = {Classification.READ: "read",
                    Classification.WRITE: "write",
                    Classification.GARDE: "garde"}.get(cmd.classification)
        if mode not in _MODES_BY_CLASS[cmd.classification]:
            errors.append(
                f"{label} : mode {mode!r} incompatible avec la "
                f"classification {cmd.classification.value!r} "
                "(défaut fermé : classer d'abord, allowlister ensuite)")
            continue
        if entry.tool is not None and not _TOOL_RE.match(str(entry.tool)):
            errors.append(
                f"{label} : outil sémantique invalide {entry.tool!r} "
                "(attendu yourcut.<nom>)")
            continue
        allowed = list(entry.allowed_params)
        if len(allowed) != len(set(allowed)):
            errors.append(f"{label} : paramètres allowlistés en double")
            continue
        bad = False
        for name in allowed:
            if is_dangerous_param(str(name)):
                errors.append(
                    f"{label} : paramètre dangereux {name!r} jamais "
                    "allowlistable (chemin libre/force/deleteFiles…)")
                bad = True
            elif cmd.param(str(name)) is None:
                errors.append(
                    f"{label} : paramètre {name!r} absent de la commande")
                bad = True
        for name in entry.required_params:
            if name not in allowed:
                errors.append(
                    f"{label} : paramètre requis {name!r} hors allowlist")
                bad = True
        # Un paramètre requis par la commande doit être soit allowlisté,
        # soit dangereux donc résolu côté serveur en mode garde ; sinon
        # l'appel ne pourra jamais aboutir.
        for spec in cmd.params:
            if not spec.required or spec.name in allowed:
                continue
            if spec.dangerous and mode == "garde":
                continue
            errors.append(
                f"{label} : paramètre requis {spec.name!r} ni allowlisté "
                "ni résolu côté serveur (mode garde)")
            bad = True
        if bad:
            continue
        entries.append(AllowlistEntry(
            engine=entry.engine, command_id=entry.command_id,
            allowed_params=tuple(str(n) for n in allowed),
            required_params=tuple(str(n) for n in entry.required_params),
            mode=mode, tool=entry.tool))
    if errors:
        raise CatalogError(
            "allowlist refusée :\n- " + "\n- ".join(errors))
    entries.sort(key=lambda e: e.key)
    return Allowlist(catalog=catalog, entries=tuple(entries))


# ---------------------------------------------------------------------------
# CLI de génération : python -m yourcut.core.catalog filmcraft=cmds.json …
# ---------------------------------------------------------------------------

def _atomic_write_out(path: Path, text: str) -> None:
    """Écriture du catalogue généré : temporaire même dossier, fsync
    du contenu, replace, fsync du dossier et de son parent. Jamais de
    catalogue tronqué présenté comme généré après une coupure."""
    parent = path.parent if str(path.parent) else Path(".")
    fd, tmp_name = tempfile.mkstemp(dir=parent, prefix=f".{path.name}.",
                                    suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(text.encode("utf-8"))
            handle.flush()
            durability.fsync_fd(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    durability.fsync_chain(parent.absolute(),
                           stop=parent.absolute().parent)


def main(argv: Optional[Sequence] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="yourcut-catalog",
        description="Génère le catalogue de commandes YourCut depuis "
                    "les JSON des CLI Craft (défaut fermé).")
    parser.add_argument(
        "sources", nargs="+", metavar="MOTEUR=FICHIER.json",
        help="sortie de `<moteur>-cli commands --json`")
    parser.add_argument("--rules", metavar="FICHIER.json",
                        help='règles curatées {"exact": {...}, '
                             '"prefixes": {...}}')
    parser.add_argument("--out", metavar="FICHIER.json",
                        help="catalogue généré (défaut : stdout)")
    args = parser.parse_args(argv)
    try:
        sources = {}
        for item in args.sources:
            engine, sep, path = item.partition("=")
            if not sep or not engine or not path:
                raise CatalogError(
                    f"source invalide {item!r} (attendu MOTEUR=FICHIER)")
            sources[engine] = Path(path).read_text(encoding="utf-8")
        rules = None
        if args.rules:
            rules = json.loads(Path(args.rules).read_text(encoding="utf-8"))
        catalog = generate_catalog(sources, rules)
    except (CatalogError, OSError, ValueError) as exc:
        print(f"yourcut-catalog: {exc}", file=sys.stderr)
        return 2
    text = catalog.to_json()
    try:
        if args.out:
            _atomic_write_out(Path(args.out), text)
        else:
            sys.stdout.write(text)
    except OSError as exc:
        print(f"yourcut-catalog: {exc}", file=sys.stderr)
        return 2
    counts = catalog.counts()
    print(f"yourcut-catalog: {counts['total']} commandes "
          f"(interdit={counts['interdit']} interne={counts['interne']} "
          f"read={counts['read']} write={counts['write']} "
          f"garde={counts['garde']}) sha256={catalog.sha256}",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
