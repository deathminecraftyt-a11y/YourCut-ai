"""Prototype résolveur d'approbation par appel — dry-run, non câblé.

Combine, en logique pure catalogue, les deux prototypes existants :

- ``approval_policy`` : niveau ``none|plan|enhanced`` fonction de
  (outil, arguments, état, plan), hash liant, refus fail-closed ;
- ``approval_scopes`` : scope requis par outil, bornes
  ``approval_min``/``approval_max``, plafond statique = ``approval_max``.

Chaîne simulée par appel (ordre produit relu dans ``yourcut/mcp/scopes.py``,
lecture seule : scope -> plan -> hash -> révision) :

1. inscription exacte de l'outil (joker/inconnu/alias refusés) ;
2. scope accordé validé et couvrant (write couvre read, ``quantum:full``
   couvre les deux ; tout autre scope — joker, autre service, scope
   ``enhanced`` inventé — refusé) **avant** toute résolution ;
3. résolution dynamique du niveau par ``approval_policy.resolve`` ;
4. bornage du niveau résolu dans ``[approval_min, approval_max]``
   (défense en profondeur via ``authorize_dry_run``) : sous le minimum =
   rétrogradation refusée, au-dessus du maximum = dérive refusée ;
5. décision dry-run : elle dit quelle approbation serait requise, elle
   n'approuve rien. **Le scope ne donne jamais l'approbation**, même
   ``quantum:full`` : ``approved`` et ``scope_grants_approval`` sont
   toujours faux, aucune preuve n'est émise (aucun mint).

Plafond fail-closed : si la résolution échoue, est indisponible ou rend
un résultat incohérent, l'appel est refusé et l'exigence retombe sur le
**plafond statique** (``enhanced`` pour les 8 outils dynamiques et les 2
renforcés fixes, ``none`` pour les lectures) — jamais rétrogradée à
``plan``. Le plafond est porté par le refus (``static_ceiling``).

État changé : ``revalidate_before_execute`` ré-résout sur l'état courant
et compare révision + niveau + hash liant, et re-vérifie le scope
(révocation entre approbation et exécution = refus). Toute divergence
refuse ; la décision d'origine n'est jamais crue sur parole (outil,
scope requis, bornes, plafond et version sont re-dérivés).
``SimulatedExecutor`` tient relecture d'état + revalidation + effet sous
un même verrou, comme ``SimulatedRevisionStore`` côté policy : cela
prouve le contrat en simulation, pas le magasin durable réel.

Aucun câblage MCP/produit : aucun import de ``yourcut.mcp`` ni de
``yourcut.core``, aucun enregistrement d'outil, aucun mint, aucun
réseau, aucun secret. Skill : ``vibe-coding-security-audit``
(autorisation par ressource, validation serveur, fail-closed).
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from yourcut.catalogue.approval_policy.policy import (
    LEVELS, POLICIES, POLICY_VERSION, Decision, PolicyRefusal, resolve,
    validate_registry,
)
from yourcut.catalogue.approval_scopes.inscription import (
    INSCRIPTION_VERSION, SCOPE_FULL, SCOPE_READ, SCOPE_WRITE, Inscription,
    InscriptionRefusal, authorize_dry_run, inscription_for,
    validate_inscriptions,
)

RESOLVER_SIM_VERSION = "approval-resolver-sim/1"

_GRANTABLE_SCOPES = frozenset({SCOPE_READ, SCOPE_WRITE, SCOPE_FULL})
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")

# Seam de test uniquement : un résolveur injecté doit rendre un Decision
# cohérent et borné, sinon refus. Le défaut est le vrai prototype policy.
Resolver = Callable[[Any, Any, Any, Any], Decision]


class ResolverRefusal(Exception):
    """Refus fail-closed, codé, sans donnée sensible dans le message.

    ``static_ceiling`` : niveau qui serait exigé si l'on devait trancher
    sans résolution par appel — le plafond, jamais une rétrogradation.
    ``None`` quand l'outil lui-même est inconnu (aucun plafond connu).
    """

    def __init__(self, code: str, *, tool: str | None = None,
                 static_ceiling: str | None = None):
        super().__init__(code)
        self.code = code
        self.tool = tool
        self.static_ceiling = static_ceiling

    @property
    def approval_required_at_ceiling(self) -> bool:
        return self.static_ceiling not in (None, "none")


@dataclass(frozen=True)
class CallDecision:
    """Résultat dry-run d'un appel : exigence d'approbation, pas approbation."""

    tool: str
    mcp_name: str
    required_scope: str
    approval_level: str        # niveau résolu dynamiquement, borné [min, max]
    approval_min: str
    approval_max: str
    static_ceiling: str        # plafond statique (= approval_max)
    dynamic: bool
    binding_hash: str          # hash policy liant outil+niveau+args+état+plan
    state_revision: int | None
    reasons: tuple[str, ...]
    policy_version: str
    inscription_version: str
    resolver_version: str = RESOLVER_SIM_VERSION

    @property
    def approval_required(self) -> bool:
        return self.approval_level != "none"

    @property
    def approved(self) -> bool:
        # Par construction : ce prototype n'approuve jamais rien, quel
        # que soit le scope accordé. L'approbation réelle (preuve
        # signée, mint côté approbateur) est hors périmètre.
        return False

    @property
    def scope_grants_approval(self) -> bool:
        return False

    @property
    def dry_run(self) -> bool:
        return True


def _validate_registries() -> None:
    """Dérive policy/inscription = refus avant tout appel."""
    try:
        validate_registry()
        validate_inscriptions(POLICIES.keys())
    except (PolicyRefusal, InscriptionRefusal) as exc:
        raise ResolverRefusal("registry_drift:" + exc.code) from None


def _inscription(tool: Any) -> Inscription:
    try:
        return inscription_for(tool)
    except InscriptionRefusal as exc:
        raise ResolverRefusal(exc.code) from None


def static_ceiling(tool: Any) -> str:
    """Plafond statique d'un outil : exigence fail-closed sans résolveur.

    ``enhanced`` pour les outils dynamiques plan–enhanced et les
    renforcés fixes ; ``none`` pour les lectures. Jamais ``plan`` :
    poser ``plan`` dans une table statique rétrograderait les cas
    renforcés (fail-open).
    """
    _validate_registries()
    return _inscription(tool).static_approval


def _validate_granted(granted_scopes: Any, row: Inscription) -> frozenset:
    if isinstance(granted_scopes, (str, bytes, Mapping)) \
            or granted_scopes is None:
        raise ResolverRefusal("granted_scopes_must_be_iterable",
                              tool=row.tool, static_ceiling=row.static_approval)
    granted = set()
    try:
        iterator = iter(granted_scopes)
    except TypeError:
        raise ResolverRefusal("granted_scopes_must_be_iterable",
                              tool=row.tool,
                              static_ceiling=row.static_approval) from None
    for scope in iterator:
        if not isinstance(scope, str) or scope not in _GRANTABLE_SCOPES:
            # Joker, autre service, scope "enhanced" inventé, casse :
            # refusés, jamais interprétés comme un élargissement.
            raise ResolverRefusal("unknown_or_wildcard_scope",
                                  tool=row.tool,
                                  static_ceiling=row.static_approval)
        granted.add(scope)
    covered = (
        SCOPE_FULL in granted
        or row.required_scope in granted
        or (row.required_scope == SCOPE_READ and SCOPE_WRITE in granted)
    )
    if not covered:
        raise ResolverRefusal("insufficient_scope", tool=row.tool,
                              static_ceiling=row.static_approval)
    return frozenset(granted)


def _check_decision(decision: Any, row: Inscription) -> Decision:
    """Un résultat de résolveur incohérent = refus au plafond."""
    ceiling = row.static_approval

    def refuse(code: str) -> ResolverRefusal:
        return ResolverRefusal(code, tool=row.tool, static_ceiling=ceiling)

    if not isinstance(decision, Decision):
        raise refuse("resolver_returned_invalid_decision")
    if decision.tool != row.tool:
        raise refuse("resolver_tool_mismatch")
    if decision.policy_version != POLICY_VERSION:
        raise refuse("resolver_policy_version_mismatch")
    if decision.level not in LEVELS:
        raise refuse("resolver_invalid_level")
    if not isinstance(decision.binding_hash, str) \
            or not _HASH_RE.match(decision.binding_hash):
        raise refuse("resolver_invalid_binding_hash")
    if not isinstance(decision.reasons, tuple) or not decision.reasons \
            or not all(isinstance(r, str)
                       and re.fullmatch(r"[a-z0-9_]{1,64}", r)
                       for r in decision.reasons):
        raise refuse("resolver_invalid_reasons")
    rev = decision.state_revision
    if rev is not None and (not isinstance(rev, int)
                            or isinstance(rev, bool) or rev < 0):
        raise refuse("resolver_invalid_state_revision")
    return decision


def resolve_call(tool: Any, granted_scopes: Any, arguments: Any,
                 state: Any, plan: Any,
                 resolver: Resolver | None = None) -> CallDecision:
    """Simule la résolution d'approbation d'un appel, ou refuse fermé.

    Scope d'abord, résolution dynamique ensuite, bornage [min, max]
    enfin. Tout échec de résolution refuse l'appel avec le plafond
    statique en exigence de repli — jamais un niveau rétrogradé.
    """
    _validate_registries()
    row = _inscription(tool)
    granted = _validate_granted(granted_scopes, row)

    fn = resolve if resolver is None else resolver
    try:
        raw = fn(row.tool, arguments, state, plan)
    except PolicyRefusal as exc:
        # Cas inconnu/incomplet côté policy : refus, plafond en repli.
        raise ResolverRefusal(exc.code, tool=row.tool,
                              static_ceiling=row.static_approval) from None
    except Exception:
        # Résolveur indisponible/en panne : fail-closed au plafond.
        raise ResolverRefusal("resolver_unavailable_fail_closed",
                              tool=row.tool,
                              static_ceiling=row.static_approval) from None
    decision = _check_decision(raw, row)

    # Bornage [min, max] + re-contrôle scope, défense en profondeur.
    try:
        authorize_dry_run(row.tool, granted, decision.level)
    except InscriptionRefusal as exc:
        raise ResolverRefusal(exc.code, tool=row.tool,
                              static_ceiling=row.static_approval) from None

    return CallDecision(
        tool=row.tool,
        mcp_name=row.mcp_name,
        required_scope=row.required_scope,
        approval_level=decision.level,
        approval_min=row.approval_min,
        approval_max=row.approval_max,
        static_ceiling=row.static_approval,
        dynamic=row.dynamic,
        binding_hash=decision.binding_hash,
        state_revision=decision.state_revision,
        reasons=tuple(decision.reasons),
        policy_version=decision.policy_version,
        inscription_version=INSCRIPTION_VERSION,
    )


def _check_claimed(claimed: Any) -> Inscription:
    """Re-dérive l'inscription ; la décision présentée n'est pas crue."""
    if not isinstance(claimed, CallDecision):
        raise ResolverRefusal("invalid_claimed_decision")
    row = _inscription(claimed.tool)
    ceiling = row.static_approval

    def refuse(code: str) -> ResolverRefusal:
        return ResolverRefusal(code, tool=row.tool, static_ceiling=ceiling)

    if claimed.mcp_name != row.mcp_name \
            or claimed.required_scope != row.required_scope \
            or claimed.approval_min != row.approval_min \
            or claimed.approval_max != row.approval_max \
            or claimed.static_ceiling != ceiling \
            or claimed.dynamic != row.dynamic:
        raise refuse("claimed_decision_inscription_mismatch")
    if claimed.policy_version != POLICY_VERSION \
            or claimed.inscription_version != INSCRIPTION_VERSION \
            or claimed.resolver_version != RESOLVER_SIM_VERSION:
        raise refuse("claimed_decision_version_mismatch")
    if claimed.approval_level not in LEVELS:
        raise refuse("claimed_decision_invalid_level")
    rank = {name: i for i, name in enumerate(LEVELS)}
    if not (rank[row.approval_min] <= rank[claimed.approval_level]
            <= rank[row.approval_max]):
        # Ex. décision forgée publish_cancel en plan : hors bornes.
        raise refuse("resolved_level_outside_inscribed_range")
    if not isinstance(claimed.binding_hash, str) \
            or not _HASH_RE.match(claimed.binding_hash):
        raise refuse("claimed_decision_invalid_binding_hash")
    rev = claimed.state_revision
    if rev is not None and (not isinstance(rev, int)
                            or isinstance(rev, bool) or rev < 0):
        raise refuse("claimed_decision_invalid_state_revision")
    return row


def revalidate_before_execute(claimed: Any, granted_scopes: Any,
                              arguments: Any, current_state: Any,
                              plan: Any,
                              resolver: Resolver | None = None) -> CallDecision:
    """Re-résout sur l'état courant ; tout changement = refus, sans effet.

    Refuse si : scope révoqué/insuffisant depuis la décision, révision
    changée, niveau réévalué différent (ex. brouillon devenu public :
    plan -> enhanced), ou hash liant différent (arguments, état ou plan
    modifiés, même à niveau égal). Rend la décision fraîche, identique
    à celle présentée, si rien n'a bougé.
    """
    row = _check_claimed(claimed)
    fresh = resolve_call(row.tool, granted_scopes, arguments,
                         current_state, plan, resolver=resolver)
    ceiling = row.static_approval
    if claimed.state_revision is not None \
            and fresh.state_revision != claimed.state_revision:
        raise ResolverRefusal("state_revision_changed", tool=row.tool,
                              static_ceiling=ceiling)
    if fresh.approval_level != claimed.approval_level:
        raise ResolverRefusal("level_changed_on_reevaluation",
                              tool=row.tool, static_ceiling=ceiling)
    if fresh.binding_hash != claimed.binding_hash:
        raise ResolverRefusal("binding_hash_changed_state_or_arguments",
                              tool=row.tool, static_ceiling=ceiling)
    return fresh


class SimulatedExecutor:
    """Simulation d'exécution : relecture + revalidation + effet sous verrou.

    ``state_provider`` est relu sous le verrou à chaque exécution, donc
    un changement d'état concurrent ne peut pas s'intercaler entre la
    revalidation et l'effet — dans la simulation. L'effet est un
    callable de l'appelant (aucun effet produit ici) ; s'il lève,
    l'exception est propagée telle quelle. Ne pas rappeler
    ``execute`` depuis l'effet (verrou non réentrant, simulation).
    """

    def __init__(self, state_provider: Callable[[], Mapping]):
        if not callable(state_provider):
            raise ResolverRefusal("state_provider_must_be_callable")
        self._state_provider = state_provider
        self._lock = threading.Lock()

    def execute(self, claimed: Any, granted_scopes: Any, arguments: Any,
                plan: Any, effect: Callable[[CallDecision], Any],
                resolver: Resolver | None = None) -> Any:
        if not callable(effect):
            raise ResolverRefusal("effect_must_be_callable")
        with self._lock:
            current_state = self._state_provider()
            fresh = revalidate_before_execute(
                claimed, granted_scopes, arguments, current_state, plan,
                resolver=resolver)
            return effect(fresh)
