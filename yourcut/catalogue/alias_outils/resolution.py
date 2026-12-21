"""Table d'alias des outils ``yourcut.*`` — résolution pure (plan §7).

Chaque ancien nom proposé non canonique reçoit une ligne
``ancien nom -> outil canonique + arguments imposés``
(ex. ``export.mp4 -> render_create{container:mp4}``,
``qc_montage -> qa_check{kind:edit}``,
``jobs_set_priority -> job_priority_set``).

Règles dures implémentées ici, sans aucune E/S :

- un alias n'est **jamais** un outil MCP enregistré : exposer un alias au
  MCP est refusé (``alias_exposed_mcp``), et la liste MCP ne contient que
  les noms canoniques ;
- un alias ne peut pas porter le nom d'un outil canonique
  (``alias_shadow``, ombre) ;
- un alias pointe **directement** vers un outil canonique existant :
  cible alias (``alias_target_is_alias``), cible inconnue
  (``alias_target_unknown``) et cycles (``alias_cycle``) sont refusés ;
  la résolution ne crée jamais d'outil nouveau (nom inconnu =
  ``unknown_tool``, ensemble canonique immuable) ;
- un alias dont un discriminant exigé est absent de la fonctionnalité
  d'origine est ``alias_incomplet`` et bloque la résolution — on ne
  devine pas (plan §7). Idem si, après fusion des arguments de l'appel
  et des arguments imposés, un discriminant requis du canonique
  (``REQUIRED_DISCRIMINANTS`` du prototype registre) ou un argument
  requis déclaré par la ligne d'alias reste absent ;
- les arguments imposés font partie de l'identité de l'alias : un appel
  qui fournit la même clé avec une autre valeur est refusé
  (``forced_argument_conflict``), jamais écrasé en silence.

Prototype de logique pure : aucun enregistrement MCP, aucun commit,
``server.py`` non touché. Plan : ``docs/catalogue/plan-registre-outils.md``
§7 ; prototype registre : ``yourcut/catalogue/registre_outils/``.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field

from yourcut.catalogue.registre_outils.validation import (
    REQUIRED_DISCRIMINANTS, normalize_name,
)

__all__ = [
    "AliasEntry", "AliasIssue", "AliasTable", "ExposureResult",
    "ResolutionResult", "build_alias_table", "mcp_tool_names",
    "normalize_alias_name", "resolve_alias", "validate_mcp_exposure",
]

PREFIX = "yourcut."
# Un ancien nom peut être non plat (``export.mp4``, ``collab.comment_create``)
# ou un mot seul (``checklist``) : segments minuscules séparés par ``_``/``.``.
# Texte libre, slash, paramètres, espaces = refusés.
ALIAS_RE = re.compile(r"^[a-z][a-z0-9]*([_.][a-z0-9]+)*$")
# Un nom canonique est plat, au moins objet_verbe (plan §2).
CANONICAL_RE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)+$")
ARGUMENT_RE = re.compile(r"^[a-z][a-z0-9_]*$")
RESERVED_ALIASES = frozenset({"ui_only"})


@dataclass(frozen=True)
class AliasIssue:
    code: str
    message: str
    alias: str = ""        # ancien nom concerné ("" = problème global)
    suggestion: str = ""


@dataclass(frozen=True)
class AliasEntry:
    """Une ligne de la table : ancien nom -> canonique + arguments imposés.

    ``target`` peut être ``None`` uniquement pour un alias incomplet dont
    la cible elle-même est ambiguë (ex. ``render_estimate`` scindé en
    taille/temps, P0.1) ; ``incomplete_reason`` doit alors l'expliquer.
    ``required_arguments`` : arguments que l'appel doit fournir faute de
    valeur imposée devinable (ex. ``format`` srt|vtt pour
    ``captions_export``).
    """
    alias: object
    target: object = None
    forced_arguments: tuple = ()     # tuple de paires (clé, valeur)
    required_arguments: tuple = ()
    incomplete_reason: str = ""

    @property
    def forced(self):
        return {k: copy.deepcopy(v) for k, v in self.forced_arguments}

    @property
    def is_incomplete(self):
        return bool(str(self.incomplete_reason or "").strip())


@dataclass
class ResolutionResult:
    """Résultat d'une résolution. ``arguments`` n'est rempli que si
    ``ok`` : un échec ne rend jamais un appel utilisable par accident."""
    name: object
    ok: bool = False
    is_alias: bool = False
    alias: str = ""                  # ancien nom normalisé, si alias
    canonical_name: str = ""         # outil canonique résolu (nom nu)
    arguments: dict = field(default_factory=dict)
    forced_arguments: dict = field(default_factory=dict)
    errors: tuple = ()
    warnings: tuple = ()

    @property
    def codes(self):
        return tuple(i.code for i in self.errors)


@dataclass
class ExposureResult:
    ok: bool = False
    errors: tuple = ()
    exposed: tuple = ()              # noms nus exposés, dédupliqués

    @property
    def codes(self):
        return tuple(i.code for i in self.errors)


def normalize_alias_name(name):
    """Ancien nom normalisé : minuscules, préfixe ``yourcut.`` retiré une
    fois, points internes conservés (``export.mp4`` reste ``export.mp4``).
    ``""`` si inexploitable."""
    if not isinstance(name, str):
        return ""
    n = name.strip().lower()
    return n[len(PREFIX):] if n.startswith(PREFIX) else n


def _name_collection(names):
    """Itérable de noms ; une chaîne seule vaut un seul nom."""
    if names is None:
        return ()
    if isinstance(names, str):
        return (names,)
    try:
        return tuple(names)
    except TypeError:
        return (names,)


def _parse_entry(raw, alias_hint=None):
    """Normalise une ligne d'entrée en ``AliasEntry`` ou ``AliasIssue``.

    Formes acceptées : ``AliasEntry``, dict
    ``{alias|ancien|name, target|canonique|tool, arguments|forced_arguments,
    required_arguments, incomplete|alias_incomplet|incomplete_reason}``,
    tuple ``(ancien, canonique[, arguments_imposés])``.
    """
    if isinstance(raw, AliasEntry):
        alias, target = raw.alias, raw.target
        if _is_pairs(raw.forced_arguments):
            keys = [k for k, _ in raw.forced_arguments]
            if len(set(map(str, keys))) != len(keys):
                return AliasIssue(
                    "invalid_forced_arguments",
                    f"argument imposé déclaré deux fois pour "
                    f"'{normalize_alias_name(alias)}'",
                    normalize_alias_name(alias))
            forced = dict(raw.forced_arguments)
        else:
            forced = raw.forced_arguments
        required, reason = raw.required_arguments, raw.incomplete_reason
    elif isinstance(raw, dict):
        unknown_keys = set(raw) - {
            "alias", "ancien", "name", "old_name", "target", "canonique",
            "canonical", "tool", "outil", "forced_arguments",
            "arguments_imposes", "arguments", "args", "required_arguments",
            "arguments_requis", "required", "incomplete_reason",
            "incomplete", "alias_incomplet"}
        if unknown_keys:
            # Une clé typo (« argumets ») ne doit pas faire disparaître
            # les arguments imposés en silence.
            return AliasIssue(
                "invalid_alias_entry",
                f"clés inconnues dans la ligne d'alias : "
                f"{sorted(map(str, unknown_keys))}",
                normalize_alias_name(_first(
                    raw, ("alias", "ancien", "name", "old_name"),
                    alias_hint)))
        alias = _first(raw, ("alias", "ancien", "name", "old_name"),
                       alias_hint)
        target = _first(raw, ("target", "canonique", "canonical", "tool",
                              "outil"))
        forced = _first(raw, ("forced_arguments", "arguments_imposes",
                              "arguments", "args"), {})
        required = _first(raw, ("required_arguments", "arguments_requis",
                                "required"), ())
        incomplete = _first(raw, ("incomplete_reason", "incomplete",
                                  "alias_incomplet"), "")
        reason = incomplete if isinstance(incomplete, str) else (
            "alias_incomplet déclaré sans précision" if incomplete else "")
    elif isinstance(raw, (tuple, list)) and 2 <= len(raw) <= 3:
        alias = alias_hint if alias_hint is not None else raw[0]
        target = raw[1] if alias_hint is None else raw[0]
        forced = raw[2] if len(raw) == 3 else {}
        if alias_hint is not None and len(raw) == 2:
            forced = raw[1]
        required, reason = (), ""
    elif isinstance(raw, str) and alias_hint is not None:
        alias, target, forced, required, reason = alias_hint, raw, {}, (), ""
    else:
        return AliasIssue("invalid_alias_entry",
                          f"ligne d'alias illisible : {raw!r}",
                          normalize_alias_name(alias_hint))

    alias_norm = normalize_alias_name(alias)
    if not alias_norm or not ALIAS_RE.match(alias_norm):
        return AliasIssue(
            "invalid_alias_name",
            f"ancien nom illisible ou en texte libre : {alias!r}",
            alias_norm,
            "un nom nu, segments minuscules séparés par _ ou .")
    if alias_norm in RESERVED_ALIASES:
        return AliasIssue("reserved_alias_name",
                          f"'{alias_norm}' est réservé, pas un alias",
                          alias_norm)
    if forced is None:
        forced = {}
    if not isinstance(forced, dict) or any(
            not isinstance(k, str) or not ARGUMENT_RE.match(k)
            for k in forced):
        return AliasIssue(
            "invalid_forced_arguments",
            f"arguments imposés illisibles pour '{alias_norm}' : {forced!r}",
            alias_norm, "dict {argument_snake_case: valeur}")
    if isinstance(required, str) or not _is_str_iterable(required):
        return AliasIssue(
            "invalid_forced_arguments",
            f"arguments requis illisibles pour '{alias_norm}' : {required!r}",
            alias_norm, "tuple de noms d'arguments")
    required = tuple(dict.fromkeys(required))
    if any(not ARGUMENT_RE.match(k) for k in required):
        return AliasIssue(
            "invalid_forced_arguments",
            f"argument requis mal formé pour '{alias_norm}' : {required!r}",
            alias_norm)
    if target is not None and not isinstance(target, str):
        return AliasIssue(
            "invalid_alias_entry",
            f"cible d'alias illisible pour '{alias_norm}' : {target!r}",
            alias_norm)
    target_norm = normalize_name(target) if target is not None else ""
    reason = str(reason or "").strip()
    if not target_norm and not reason:
        return AliasIssue(
            "alias_target_unknown",
            f"alias '{alias_norm}' sans outil canonique cible",
            alias_norm,
            "pointer vers un canonique existant, ou marquer alias_incomplet")
    return AliasEntry(
        alias=alias_norm,
        target=target_norm or None,
        forced_arguments=tuple((k, copy.deepcopy(v))
                                for k, v in forced.items()),
        required_arguments=required,
        incomplete_reason=reason,
    )


def _first(mapping, keys, default=None):
    for key in keys:
        if key in mapping:
            return mapping[key]
    return default


def _is_pairs(value):
    return isinstance(value, (tuple, list)) and all(
        isinstance(p, (tuple, list)) and len(p) == 2 for p in value)


def _is_str_iterable(value):
    return isinstance(value, (tuple, list, set, frozenset)) and all(
        isinstance(v, str) for v in value)


class AliasTable:
    """Table d'alias validée contre un ensemble de noms canoniques.

    La construction ne lève pas sur entrée illisible : elle collecte
    ``errors``/``warnings`` (``AliasIssue`` avec l'ancien nom concerné).
    ``resolve`` refuse tout alias entaché d'une erreur qui le concerne ;
    les autres lignes restent résolubles. Un alias incomplet est un
    avertissement de table (état connu, bloquant à la résolution), pas
    une incohérence de la table.
    """

    def __init__(self, entries=(), canonical_names=(), mcp_exposed=()):
        errors, warnings = [], []

        canonical = set()
        for name in _name_collection(canonical_names):
            bare = normalize_name(name)
            if not bare or not CANONICAL_RE.match(bare):
                errors.append(AliasIssue(
                    "invalid_canonical_name",
                    f"nom canonique illisible ou non plat : {name!r}", bare,
                    "forme yourcut.<objet>_<verbe>, un seul point"))
            else:
                canonical.add(bare)
        self.canonical_names = frozenset(canonical)

        parsed = []
        if isinstance(entries, dict) and not (
                {"alias", "ancien", "target", "canonique"} & set(entries)):
            # Mapping {ancien: canonique | {target, arguments}} ; un dict
            # portant alias/target est une ligne unique, pas un mapping.
            for alias_hint, raw in entries.items():
                parsed.append(_parse_entry(raw, alias_hint=alias_hint))
        elif isinstance(entries, (str, AliasEntry, dict)) or (
                isinstance(entries, tuple) and 2 <= len(entries) <= 3
                and isinstance(entries[0], str)
                and (entries[1] is None or isinstance(entries[1], str))):
            parsed.append(_parse_entry(entries))
        else:
            for raw in tuple(entries or ()):
                parsed.append(_parse_entry(raw))

        self._by_alias = {}
        kept = []
        for item in parsed:
            if isinstance(item, AliasIssue):
                errors.append(item)
                continue
            if item.alias in self._by_alias:
                errors.append(AliasIssue(
                    "duplicate_alias",
                    f"ancien nom '{item.alias}' déclaré deux fois : "
                    "une seule ligne par alias", item.alias))
                continue
            self._by_alias[item.alias] = item
            kept.append(item)
        self.entries = tuple(kept)

        for entry in kept:
            if entry.alias in self.canonical_names:
                errors.append(AliasIssue(
                    "alias_shadow",
                    f"l'alias '{entry.alias}' porte le nom d'un outil "
                    "canonique : ombre interdite", entry.alias,
                    "renommer l'ancien nom ou retirer la ligne"))
            if entry.target is not None \
                    and entry.target not in self.canonical_names \
                    and entry.target not in self._by_alias:
                errors.append(AliasIssue(
                    "alias_target_unknown",
                    f"l'alias '{entry.alias}' pointe vers "
                    f"'{entry.target}', absent du registre canonique : "
                    "un alias ne crée jamais d'outil nouveau",
                    entry.alias,
                    "pointer vers un canonique existant ou marquer "
                    "alias_incomplet"))
            if entry.is_incomplete:
                warnings.append(AliasIssue(
                    "alias_incomplet",
                    f"alias '{entry.alias}' incomplet : "
                    f"{entry.incomplete_reason}", entry.alias,
                    "préciser le discriminant/la cible avant tout usage"))

        errors += self._cycle_and_chain_issues()
        errors += validate_mcp_exposure(mcp_exposed, self).errors

        self.errors = tuple(errors)
        self.warnings = tuple(warnings)

    @property
    def ok(self):
        return not self.errors

    @property
    def codes(self):
        return tuple(i.code for i in self.errors)

    @property
    def alias_names(self):
        return frozenset(self._by_alias)

    def _cycle_and_chain_issues(self):
        """Cycles (a->b->a, a->a) et chaînes (a->b->canonique) refusés :
        le plan §7 exige une cible canonique directe."""
        issues = []
        graph = {e.alias: e.target for e in self.entries
                 if e.target in self._by_alias}
        in_cycle = set()
        state = {}  # alias -> 1 en cours | 2 terminé
        # DFS itératif : une chaîne de milliers d'alias (catalogue ~1 157
        # noms proposés) ne doit pas exploser la pile Python.
        for root in graph:
            if state.get(root) is not None:
                continue
            stack = [root]
            state[root] = 1
            while stack:
                node = stack[-1]
                nxt = graph.get(node)
                if nxt is not None and state.get(nxt) is None:
                    state[nxt] = 1
                    stack.append(nxt)
                    continue
                if nxt is not None and state.get(nxt) == 1:
                    cycle = stack[stack.index(nxt):]
                    for member in cycle:
                        if member not in in_cycle:
                            in_cycle.add(member)
                            issues.append(AliasIssue(
                                "alias_cycle",
                                "cycle d'alias : "
                                + " -> ".join(cycle + [nxt]), member,
                                "chaque alias pointe directement vers "
                                "un outil canonique"))
                state[node] = 2
                stack.pop()
        for alias, target in graph.items():
            if alias not in in_cycle:
                issues.append(AliasIssue(
                    "alias_target_is_alias",
                    f"l'alias '{alias}' pointe vers l'alias '{target}' : "
                    "cible canonique directe exigée (§7)", alias,
                    f"pointer '{alias}' directement vers le canonique "
                    f"de '{target}', arguments imposés fusionnés"))
        return issues

    def _blocking_errors(self, alias):
        return tuple(i for i in self.errors if i.alias == alias)

    def resolve(self, name, arguments=None):
        """Résout un nom (canonique ou alias) + arguments d'appel.

        Canonique : identité. Alias : canonique cible + arguments imposés
        fusionnés (conflit de valeur = refus). Inconnu : refus, jamais
        d'outil nouveau. Alias incomplet ou discriminant requis absent
        après fusion : refus ``alias_incomplet``.
        """
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict) or any(
                not isinstance(k, str) or not k for k in arguments):
            return ResolutionResult(name, errors=(AliasIssue(
                "invalid_arguments",
                f"arguments d'appel illisibles : {arguments!r}",
                normalize_alias_name(name), "dict {argument: valeur}"),))
        caller = {k: copy.deepcopy(v) for k, v in arguments.items()}
        bare_alias = normalize_alias_name(name)
        bare = normalize_name(name)

        entry = self._by_alias.get(bare_alias)
        if entry is None:
            if bare in self.canonical_names:
                blocking = self._blocking_errors(bare)
                if blocking:
                    return ResolutionResult(name, canonical_name=bare,
                                            errors=blocking)
                return ResolutionResult(name, ok=True, canonical_name=bare,
                                        arguments=caller)
            return ResolutionResult(name, errors=(AliasIssue(
                "unknown_tool",
                f"'{name}' absent du registre canonique et de la table "
                "d'alias : aucun outil nouveau n'est créé", bare_alias,
                "utiliser un nom canonique, un alias déclaré, ou ui_only"),))

        blocking = self._blocking_errors(entry.alias)
        if blocking:
            return ResolutionResult(
                name, is_alias=True, alias=entry.alias,
                canonical_name=entry.target or "",
                forced_arguments=entry.forced, errors=blocking)
        if entry.is_incomplete:
            return ResolutionResult(
                name, is_alias=True, alias=entry.alias,
                canonical_name=entry.target or "",
                forced_arguments=entry.forced,
                errors=(AliasIssue(
                    "alias_incomplet",
                    f"alias '{entry.alias}' incomplet, résolution bloquée : "
                    f"{entry.incomplete_reason}", entry.alias,
                    "préciser la fonctionnalité d'origine, ne pas deviner"),))

        errors = []
        merged = dict(caller)
        for key, value in entry.forced_arguments:
            if key in caller and caller[key] != value:
                errors.append(AliasIssue(
                    "forced_argument_conflict",
                    f"'{entry.alias}' impose {key}={value!r}, l'appel "
                    f"fournit {key}={caller[key]!r} : refus, pas "
                    "d'écrasement silencieux", entry.alias,
                    f"appeler {entry.target} directement pour un autre "
                    f"{key}"))
            merged[key] = copy.deepcopy(value)

        discriminants = REQUIRED_DISCRIMINANTS.get(entry.target, {})
        required = tuple(dict.fromkeys(
            list(entry.required_arguments) + list(discriminants)))
        for key in required:
            value = merged.get(key)
            if value is None or value == "":
                errors.append(AliasIssue(
                    "alias_incomplet",
                    f"'{entry.alias}' -> {entry.target} exige l'argument "
                    f"'{key}', ni imposé par l'alias ni fourni par "
                    "l'appel : on ne devine pas", entry.alias,
                    f"fournir {key} à l'appel ou l'imposer dans la ligne "
                    "d'alias"))
            elif discriminants.get(key) and value not in discriminants[key]:
                errors.append(AliasIssue(
                    "invalid_discriminant",
                    f"{key}={value!r} hors énumération "
                    f"{'|'.join(discriminants[key])} pour {entry.target}",
                    entry.alias))

        if errors:
            return ResolutionResult(
                name, is_alias=True, alias=entry.alias,
                canonical_name=entry.target or "",
                forced_arguments=entry.forced, errors=tuple(errors))
        return ResolutionResult(
            name, ok=True, is_alias=True, alias=entry.alias,
            canonical_name=entry.target, arguments=merged,
            forced_arguments=entry.forced,
            warnings=(AliasIssue(
                "alias_resolved",
                f"alias '{entry.alias}' résolu vers {entry.target} "
                "(jamais exposé au MCP, écart à signaler dans la matrice)",
                entry.alias),))


def build_alias_table(entries=(), canonical_names=(), mcp_exposed=()):
    """Construit et valide une ``AliasTable`` (voir la classe)."""
    return AliasTable(entries, canonical_names, mcp_exposed)


def resolve_alias(table, name, arguments=None):
    """Forme fonctionnelle de ``AliasTable.resolve``."""
    return table.resolve(name, arguments)


def mcp_tool_names(table):
    """Noms exposables au MCP : les canoniques seuls, jamais un alias."""
    return tuple(sorted(table.canonical_names))


def validate_mcp_exposure(exposed_names, table):
    """Refuse toute exposition MCP d'un alias ou d'un nom non canonique.

    Une IA ne voit que les noms canoniques (plan §7) : exposer un alias
    (``alias_exposed_mcp``) ou un nom absent du registre
    (``mcp_tool_not_canonical``, outil nouveau déguisé) est une erreur.
    """
    errors, seen = [], []
    for name in _name_collection(exposed_names):
        bare = normalize_name(name)
        alias_form = normalize_alias_name(name)
        if alias_form in table.alias_names \
                and alias_form not in table.canonical_names:
            errors.append(AliasIssue(
                "alias_exposed_mcp",
                f"l'alias '{alias_form}' est exposé comme outil MCP : "
                "interdit, une IA ne voit que les noms canoniques (§7)",
                alias_form, "retirer l'alias de l'enregistrement MCP"))
        elif bare not in table.canonical_names:
            errors.append(AliasIssue(
                "mcp_tool_not_canonical",
                f"'{name}' exposé au MCP mais absent du registre "
                "canonique : aucun outil nouveau par exposition",
                alias_form,
                "enregistrer d'abord le canonique au registre, avec "
                "justification"))
        elif bare in seen:
            errors.append(AliasIssue(
                "duplicate_mcp_tool",
                f"outil canonique '{bare}' exposé deux fois au MCP", bare))
        else:
            seen.append(bare)
    return ExposureResult(ok=not errors, errors=tuple(errors),
                          exposed=tuple(seen))
