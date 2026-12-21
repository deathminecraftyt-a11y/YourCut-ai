"""Prototype pur « cohérence scopes × tools/list » — simulation, non câblé.

Sources : ``docs/catalogue/plan-gel-noms-outils.md`` (38 outils actuels,
paliers conditionnels 50/72/85, plafond dur 120, alias jamais exposés au
MCP, ``publish_metric_get`` singulier) et
``docs/catalogue/approval-scopes-prototype.md`` (scopes réels
``quantum:yourcut:read``/``write``, ``quantum:full`` jamais requis,
``enhanced`` = niveau d'approbation orthogonal, jamais un scope).

Ce module ne lit ni n'écrit le code produit, n'enregistre aucun outil et
n'importe ni ``yourcut.mcp`` ni ``yourcut.core``. Il valide, sur des
données injectées, la cohérence entre quatre ensembles simulés :

- le registre déclaré (nom, effet lecture/écriture, branché ou non,
  niveau d'approbation) ;
- la table des scopes requis (outil -> scope) ;
- la liste exposée simulée (``tools/list``) ;
- la table d'alias de migration (ancien nom nu -> canonique nu).

Invariants vérifiés (fail-closed, erreurs codées, jamais d'exception
pour une donnée invalide) :

1. tout outil listé a exactement un scope requis déclaré ;
2. tout scope déclaré couvre au moins un outil listé (pas d'orphelin),
   et aucune entrée de scope ne vise un outil inconnu, un alias ou un
   outil non listé (pas de promesse fantôme) ;
3. lecture != écriture : effet ``read`` <=> scope ``read`` et
   approbation ``none`` ; effet ``write`` <=> scope ``write`` et
   approbation au moins ``plan`` ;
4. ``enhanced`` jamais implicite : niveau d'approbation seulement,
   explicite par outil ; refusé comme scope requis ou déclaré, et
   ``quantum:full`` n'est jamais un scope requis ;
5. un alias n'est jamais exposé dans ``tools/list`` (forme nue ou
   préfixée), ne masque aucun canonique, ne chaîne pas, et sa cible
   canonique doit être déclarée (branchée ou future non branchée) ;
6. un outil inconnu ou non branché est absent de la liste : lister
   l'un ou l'autre est refusé (aucune promesse non tenue) ;
7. plafond de noms respecté, avec compteur toujours rapporté (listés,
   uniques, plafond, restant, dépassement), même en cas de refus.

Décision assumée : un outil branché mais absent de la liste et sans
scope n'est pas refusé (déploiement par vagues) ; il est compté dans
``wired_unlisted_count``. Dès qu'il reçoit un scope sans être listé,
c'est refusé (invariant 2).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Mapping, Sequence

SCOPE_READ = "quantum:yourcut:read"
SCOPE_WRITE = "quantum:yourcut:write"
SCOPE_FULL = "quantum:full"
# Inventé par erreur dans certains brouillons : toujours refusé.
SCOPE_ENHANCED_FORBIDDEN = "quantum:yourcut:enhanced"

REQUIRED_SCOPES = (SCOPE_READ, SCOPE_WRITE)
EFFECTS = ("read", "write")
APPROVAL_LEVELS = ("none", "plan", "enhanced")
# Plafond dur du plan-gel §5 (maturité ~103, paliers 50/72/85 non
# tranchés : le plafond est un paramètre, 120 n'est que le défaut dur).
DEFAULT_CEILING = 120

_NAME_RE = re.compile(r"^yourcut\.[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")
_BARE_RE = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")


@dataclass(frozen=True)
class ToolDecl:
    """Déclaration simulée d'un outil du registre.

    ``wired`` = handler branché côté serveur (simulé). ``approval`` est
    le niveau d'approbation déclaré ; ``enhanced`` exige
    ``approval_explicit=True`` (jamais déduit d'un scope).
    """

    name: str
    effect: str  # "read" | "write"
    wired: bool
    approval: str = "none"  # "none" | "plan" | "enhanced"
    approval_explicit: bool = False


@dataclass(frozen=True)
class CoherenceReport:
    ok: bool
    errors: tuple[str, ...]
    listed_count: int
    unique_count: int
    ceiling: int
    remaining: int
    over_by: int
    read_count: int
    write_count: int
    scope_coverage: Mapping[str, int] = field(default_factory=dict)
    wired_unlisted_count: int = 0


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_coherence(
    decls: Sequence[ToolDecl],
    scope_table: Mapping[str, str],
    tools_list: Sequence[str],
    aliases: Mapping[str, str] | None = None,
    declared_scopes: Sequence[str] = REQUIRED_SCOPES,
    ceiling: int = DEFAULT_CEILING,
) -> CoherenceReport:
    """Valide la cohérence scopes × tools/list sur données injectées.

    Ne mute aucune entrée. Retourne toujours un rapport avec compteur,
    même si les entrées sont invalides (erreurs codées ``code:détail``).
    """
    errors: list[str] = []
    aliases = dict(aliases) if isinstance(aliases, Mapping) else (
        {} if aliases is None else _bad(errors, "invalid_aliases_type", aliases)
    )

    # --- plafond / compteur (toujours calculés) ---
    if not _is_int(ceiling) or ceiling <= 0:
        errors.append(f"invalid_ceiling:{ceiling!r}")
        ceiling = DEFAULT_CEILING
    raw_list = list(tools_list) if isinstance(tools_list, (list, tuple)) else []
    if not isinstance(tools_list, (list, tuple)):
        errors.append(f"invalid_tools_list_type:{type(tools_list).__name__}")
    listed_names = [n for n in raw_list if isinstance(n, str)]
    for entry in raw_list:
        if not isinstance(entry, str):
            errors.append(f"invalid_listed_name_type:{entry!r}")
    unique_listed = sorted(set(listed_names))
    over_by = max(0, len(unique_listed) - ceiling)
    if over_by:
        errors.append(
            f"ceiling_exceeded:{len(unique_listed)}>{ceiling}"
        )
    if not listed_names:
        errors.append("empty_tools_list")

    # --- registre déclaré ---
    registry: dict[str, ToolDecl] = {}
    if not isinstance(decls, (list, tuple)):
        errors.append(f"invalid_decls_type:{type(decls).__name__}")
        decls = ()
    for decl in decls:
        if not isinstance(decl, ToolDecl):
            errors.append(f"invalid_decl_type:{decl!r}")
            continue
        if not isinstance(decl.name, str) or not _NAME_RE.match(decl.name):
            errors.append(f"invalid_tool_name:{decl.name!r}")
            continue
        if decl.name in registry:
            errors.append(f"duplicate_decl:{decl.name}")
            continue
        registry[decl.name] = decl
        if decl.effect not in EFFECTS:
            errors.append(f"invalid_effect:{decl.name}={decl.effect!r}")
        if not isinstance(decl.wired, bool):
            errors.append(f"invalid_wired:{decl.name}={decl.wired!r}")
        if decl.approval not in APPROVAL_LEVELS:
            errors.append(f"invalid_approval:{decl.name}={decl.approval!r}")
        # lecture != écriture, côté approbation
        if decl.effect == "read" and decl.approval != "none":
            errors.append(
                f"read_with_approval:{decl.name}={decl.approval}"
            )
        if decl.effect == "write" and decl.approval == "none":
            errors.append(f"write_without_approval:{decl.name}")
        # enhanced jamais implicite
        if decl.approval == "enhanced" and decl.approval_explicit is not True:
            errors.append(f"enhanced_implicit:{decl.name}")

    # --- alias : forme, ombre, chaîne, cible ---
    alias_bare: dict[str, str] = {}
    for alias, target in aliases.items():
        if not isinstance(alias, str) or not _BARE_RE.match(alias):
            errors.append(f"invalid_alias_name:{alias!r}")
            continue
        if not isinstance(target, str) or not _BARE_RE.match(target):
            errors.append(f"invalid_alias_target:{alias}->{target!r}")
            continue
        if alias == target:
            errors.append(f"alias_self:{alias}")
            continue
        alias_bare[alias] = target
    for alias, target in alias_bare.items():
        if f"yourcut.{alias}" in registry:
            errors.append(f"alias_shadow:yourcut.{alias}")
        if target in alias_bare:
            errors.append(f"alias_chain:{alias}->{target}")
        elif f"yourcut.{target}" not in registry:
            errors.append(f"alias_target_unknown:{alias}->{target}")

    # --- scopes déclarés ---
    declared: list[str] = []
    if not isinstance(declared_scopes, (list, tuple)):
        errors.append(
            f"invalid_declared_scopes_type:{type(declared_scopes).__name__}"
        )
    else:
        for scope in declared_scopes:
            if scope == SCOPE_ENHANCED_FORBIDDEN or (
                isinstance(scope, str) and scope.endswith(":enhanced")
            ):
                errors.append(f"enhanced_is_not_a_scope:{scope}")
            elif scope == SCOPE_FULL:
                errors.append(f"full_scope_declared:{scope}")
            elif scope not in REQUIRED_SCOPES:
                errors.append(f"unknown_declared_scope:{scope!r}")
            elif scope in declared:
                errors.append(f"duplicate_declared_scope:{scope}")
            else:
                declared.append(scope)

    # --- tools/list : doublons, alias, inconnu, non branché, scope ---
    seen: set[str] = set()
    for name in listed_names:
        if name in seen:
            errors.append(f"duplicate_listed:{name}")
        seen.add(name)
    read_count = write_count = 0
    for name in unique_listed:
        bare = name[len("yourcut."):] if name.startswith("yourcut.") else name
        if bare in alias_bare:
            errors.append(f"alias_exposed:{name}")
            continue
        if not _NAME_RE.match(name):
            errors.append(f"invalid_listed_name:{name!r}")
            continue
        decl = registry.get(name)
        if decl is None:
            errors.append(f"unknown_tool_listed:{name}")
            continue
        if decl.wired is not True:
            errors.append(f"unwired_tool_listed:{name}")
        if decl.effect == "read":
            read_count += 1
        elif decl.effect == "write":
            write_count += 1

    # --- table des scopes ---
    coverage: dict[str, int] = {scope: 0 for scope in declared}
    if not isinstance(scope_table, Mapping):
        errors.append(f"invalid_scope_table_type:{type(scope_table).__name__}")
        scope_table = {}
    for name, scope in scope_table.items():
        if not isinstance(name, str):
            errors.append(f"invalid_scoped_name_type:{name!r}")
            continue
        bare = name[len("yourcut."):] if name.startswith("yourcut.") else name
        if bare in alias_bare:
            errors.append(f"alias_scoped:{name}")
            continue
        if scope == SCOPE_ENHANCED_FORBIDDEN or (
            isinstance(scope, str) and scope.endswith(":enhanced")
        ):
            errors.append(f"enhanced_is_not_a_scope:{name}={scope}")
            continue
        if scope == SCOPE_FULL:
            errors.append(f"full_scope_required:{name}")
            continue
        if scope not in REQUIRED_SCOPES:
            errors.append(f"unknown_required_scope:{name}={scope!r}")
            continue
        if scope not in declared:
            errors.append(f"undeclared_scope:{name}={scope}")
        decl = registry.get(name)
        if decl is None:
            errors.append(f"scoped_unknown_tool:{name}")
            continue
        if name not in seen:
            errors.append(f"scoped_but_unlisted:{name}")
            continue
        coverage[scope] = coverage.get(scope, 0) + 1
        # lecture != écriture, côté scope
        expected = SCOPE_READ if decl.effect == "read" else (
            SCOPE_WRITE if decl.effect == "write" else None
        )
        if expected is not None and scope != expected:
            errors.append(
                f"effect_scope_mismatch:{name} effect={decl.effect} scope={scope}"
            )

    # tout outil listé (connu, non-alias) a un scope
    for name in unique_listed:
        bare = name[len("yourcut."):] if name.startswith("yourcut.") else name
        if bare in alias_bare or not _NAME_RE.match(name):
            continue
        if name in registry and name not in scope_table:
            errors.append(f"listed_without_scope:{name}")

    # tout scope déclaré couvre >= 1 outil listé
    for scope in declared:
        if coverage.get(scope, 0) == 0:
            errors.append(f"orphan_scope:{scope}")

    wired_unlisted = sum(
        1
        for decl in registry.values()
        if decl.wired is True and decl.name not in seen
    )

    return CoherenceReport(
        ok=not errors,
        errors=tuple(errors),
        listed_count=len(listed_names),
        unique_count=len(unique_listed),
        ceiling=ceiling,
        remaining=ceiling - len(unique_listed),
        over_by=over_by,
        read_count=read_count,
        write_count=write_count,
        scope_coverage=dict(coverage),
        wired_unlisted_count=wired_unlisted,
    )


def _bad(errors: list[str], code: str, value: object) -> dict:
    errors.append(f"{code}:{type(value).__name__}")
    return {}


# ---------------------------------------------------------------------------
# Fixtures simulées
# ---------------------------------------------------------------------------

# Les 9 alias de migration du plan-gel §6 (ancien -> canonique), jamais
# exposés. Les canoniques sont déclarés non branchés dans la fixture :
# ils ne doivent apparaître ni dans tools/list ni dans la table scopes.
PLAN_GEL_ALIASES: Mapping[str, str] = {
    "scope_read": "color_scope_list",
    "lut_compare": "lut_diff_get",
    "color_match_shots": "color_match_apply",
    "audio_meters_read": "audio_meter_list",
    "audio_ducking": "audio_ducking_create",
    "audio_dialogue_restore": "audio_dialogue_restore_create",
    "template_catalog": "template_list",
    "template_render": "template_render_create",
    "publish_metrics_get": "publish_metric_get",  # singulier gelé (§3)
}

# Effets des 9 canoniques futurs (plan-gel §2 + §3), non branchés.
_FUTURE_CANONICALS: tuple[tuple[str, str], ...] = (
    ("color_scope_list", "read"),
    ("lut_diff_get", "read"),
    ("color_match_apply", "write"),
    ("audio_meter_list", "read"),
    ("audio_ducking_create", "write"),
    ("audio_dialogue_restore_create", "write"),
    ("template_list", "read"),
    ("template_render_create", "write"),
    ("publish_metric_get", "read"),
)

SIMULATED_CURRENT_COUNT = 38
_SIMULATED_READ = 19  # répartition simulée, pas mesurée sur scopes.py
_SIMULATED_ENHANCED = 4  # écritures enhanced explicites simulées


@dataclass(frozen=True)
class SimulatedFixture:
    decls: tuple[ToolDecl, ...]
    scope_table: Mapping[str, str]
    tools_list: tuple[str, ...]
    aliases: Mapping[str, str]
    declared_scopes: tuple[str, ...] = REQUIRED_SCOPES


def simulated_current_38() -> SimulatedFixture:
    """Fixture des 38 actuels **simulés** (noms synthétiques).

    Les noms réels des 38 n'ont pas été relus dans ``scopes.py`` pour
    cette tâche (sources = plan-gel + approval-scopes) : la fixture
    prouve la mécanique du validateur au compteur 38, pas l'état réel
    du serveur. 19 lectures / 19 écritures, dont 4 ``enhanced``
    explicites ; plus les 9 canoniques futurs non branchés et leurs
    9 alias, absents de la liste et des scopes.
    """
    decls: list[ToolDecl] = []
    scope_table: dict[str, str] = {}
    tools_list: list[str] = []
    for index in range(1, SIMULATED_CURRENT_COUNT + 1):
        if index <= _SIMULATED_READ:
            name = f"yourcut.simulated_tool_{index:02d}_get"
            decls.append(ToolDecl(name, "read", True, "none"))
            scope_table[name] = SCOPE_READ
        else:
            name = f"yourcut.simulated_tool_{index:02d}_update"
            enhanced = index > SIMULATED_CURRENT_COUNT - _SIMULATED_ENHANCED
            decls.append(
                ToolDecl(
                    name,
                    "write",
                    True,
                    "enhanced" if enhanced else "plan",
                    approval_explicit=enhanced,
                )
            )
            scope_table[name] = SCOPE_WRITE
        tools_list.append(name)
    for bare, effect in _FUTURE_CANONICALS:
        decls.append(
            ToolDecl(
                f"yourcut.{bare}",
                effect,
                False,  # non branché : absent de la liste, sans scope
                "none" if effect == "read" else "plan",
            )
        )
    return SimulatedFixture(
        decls=tuple(decls),
        scope_table=scope_table,
        tools_list=tuple(tools_list),
        aliases=dict(PLAN_GEL_ALIASES),
    )
