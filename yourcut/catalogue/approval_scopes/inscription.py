"""Prototype d'inscription scopes des 16 outils approval_policy — dry-run.

Sources lues (lecture seule, aucun câblage) :
- ``docs/catalogue/approval-policy-prototype.md`` + ``approval_policy/policy.py``
  : 16 noms concrets, niveau ``none|plan|enhanced`` fonction de
  (outil, arguments, état), fail-closed, jokers refusés.
- ``yourcut/mcp/scopes.py`` (produit, non touché) : scopes
  ``quantum:yourcut:read`` / ``quantum:yourcut:write`` (write inclut read),
  ``quantum:full`` inclut tout ; **scope ≠ approbation** — ``enhanced``
  n'est PAS un scope, c'est un niveau d'approbation orthogonal
  (``TOOL_APPROVAL``). Ce prototype n'invente donc aucun scope
  ``quantum:yourcut:enhanced`` : l'inscrire élargirait le modèle de
  consentement produit sans décision.
- ``docs/catalogue/plan-gel-noms-outils.md`` : aucun enregistrement par
  ce prototype ; ``template_list`` y est le canonique gelé proposé
  (lecture), les familles archive/automatisation/``template_apply``
  restent hors paliers 50/72/85 — les inscrire ici ne les gèle pas.

Problème central : 8 des 16 outils sont **dynamiques** (``plan`` ou
``enhanced`` selon arguments/état). La table produit ``TOOL_APPROVAL``
est statique (un niveau par outil). Y inscrire ``plan`` rétrograderait
les cas ``enhanced`` (fail-open) ; y inscrire ``enhanced`` est
fail-closed mais sur-exige pour les cas ``plan``. L'inscription
proposée porte donc ``approval_min``/``approval_max`` et le dry-run
pose le **plafond** (``approval_max``) dans la table statique simulée,
en signalant ``dynamic_requires_resolver`` : au branchement réel, le
résolveur approval_policy devra trancher par appel, jamais la seule
table statique.

Logique pure : aucun import du code produit (``yourcut.mcp``), aucun
réseau, aucun secret, aucune mutation des entrées. Tout inconnu,
joker, divergence ou tentative d'élargissement est refusé.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Iterable, Mapping

INSCRIPTION_VERSION = "approval-scopes/1"

SCOPE_READ = "quantum:yourcut:read"
SCOPE_WRITE = "quantum:yourcut:write"
SCOPE_FULL = "quantum:full"  # accordable côté produit, jamais proposé ici

LEVELS = ("none", "plan", "enhanced")
_LEVEL_RANK = {name: i for i, name in enumerate(LEVELS)}

_MCP_NAME_RE = re.compile(r"^yourcut\.[a-z][a-z0-9_]*$")
# Scopes qu'un client peut présenter pour YourCut. Tout autre scope
# (autre service, joker, casse différente) est refusé, pas ignoré :
# on ne devine pas ce qu'un scope étranger vaudrait ici.
_GRANTABLE_SCOPES = frozenset({SCOPE_READ, SCOPE_WRITE, SCOPE_FULL})
# Scope requis inscriptible pour un outil : jamais full (élargissement).
_REQUIRED_SCOPES = frozenset({SCOPE_READ, SCOPE_WRITE})


class InscriptionRefusal(Exception):
    """Refus fail-closed, codé, sans donnée sensible dans le message."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Inscription:
    """Ligne d'inscription proposée pour un outil policy concret."""

    tool: str            # nom nu approval_policy, ex. "publish_create"
    mcp_name: str        # nom MCP proposé, ex. "yourcut.publish_create"
    required_scope: str  # SCOPE_READ | SCOPE_WRITE, jamais full/enhanced
    approval_min: str    # niveau le plus bas que le résolveur peut rendre
    approval_max: str    # plafond ; posé tel quel dans la table statique
    rationale: str

    @property
    def dynamic(self) -> bool:
        """Vrai si le niveau dépend des arguments/état (plan ou enhanced)."""
        return self.approval_min != self.approval_max

    @property
    def static_approval(self) -> str:
        """Niveau à poser dans un TOOL_APPROVAL statique : le plafond."""
        return self.approval_max


def _row(tool: str, scope: str, lo: str, hi: str, why: str) -> Inscription:
    return Inscription(tool, "yourcut." + tool, scope, lo, hi, why)


# Matrice des 16 noms approval_policy (ordre du registre policy).
# Lecture (scope read, approbation none) : aucune mutation.
# Écriture dynamique (write, plan..enhanced) : le résolveur tranche.
# Écriture renforcée fixe (write, enhanced) : destruction/restauration.
_ROWS = (
    _row("publish_create", SCOPE_WRITE, "plan", "enhanced",
         "brouillon privé=plan ; programmé/unlisted/public=enhanced"),
    _row("publish_update", SCOPE_WRITE, "plan", "enhanced",
         "métadonnées brouillon=plan ; transition/déjà exposé=enhanced"),
    _row("publish_cancel", SCOPE_WRITE, "enhanced", "enhanced",
         "destruction externe, toujours renforcée"),
    _row("publish_list", SCOPE_READ, "none", "none", "lecture seule"),
    _row("thumbnail_generate", SCOPE_WRITE, "plan", "enhanced",
         "modèle local installé=plan ; externe/téléchargé=enhanced"),
    _row("publish_metadata_generate", SCOPE_WRITE, "plan", "enhanced",
         "modèle local installé=plan ; externe/téléchargé=enhanced"),
    _row("job_priority_set", SCOPE_WRITE, "plan", "enhanced",
         "son job/projet courant=plan ; autre propriétaire/projet=enhanced"),
    _row("qa_file_check", SCOPE_READ, "none", "none",
         "contrôle borné d'un asset du projet, empreinte liée, sans mutation"),
    _row("template_apply", SCOPE_WRITE, "plan", "enhanced",
         "définition interne=plan ; source externe embarquée=enhanced"),
    _row("template_list", SCOPE_READ, "none", "none",
         "lecture seule ; canonique gelé proposé (plan-gel §2 n°7)"),
    _row("automation_rule_create", SCOPE_WRITE, "plan", "enhanced",
         "niveau = max des actions énumérées de la règle"),
    _row("automation_rule_list", SCOPE_READ, "none", "none", "lecture seule"),
    _row("automation_rule_check", SCOPE_READ, "none", "none", "lecture seule"),
    _row("project_archive_create", SCOPE_WRITE, "plan", "enhanced",
         "destination interne=plan ; externe=enhanced"),
    _row("project_archive_list", SCOPE_READ, "none", "none", "lecture seule"),
    _row("project_archive_restore", SCOPE_WRITE, "enhanced", "enhanced",
         "restauration d'archive écrasant l'état, toujours renforcée"),
)

INSCRIPTIONS: Mapping[str, Inscription] = MappingProxyType(
    {row.tool: row for row in _ROWS})


def validate_inscriptions(declared_policy_names: Iterable[Any] | None = None) -> None:
    """Invariants de la matrice ; échec fermé sur toute dérive.

    Si ``declared_policy_names`` est fourni (ex. clés de ``POLICIES``
    côté appelant), l'ensemble doit égaler exactement les 16 noms :
    un outil policy sans inscription, ou une inscription sans outil
    policy, bloque — on n'inscrit jamais un outil non classé et on
    n'oublie jamais un outil classé. Aucun import du prototype
    approval_policy ici : la comparaison est injectée par l'appelant.
    """
    if len(INSCRIPTIONS) != 16 or len(_ROWS) != 16:
        raise InscriptionRefusal("inscription_count_not_16")
    for row in _ROWS:
        if "*" in row.tool or "?" in row.tool or row.mcp_name != "yourcut." + row.tool:
            raise InscriptionRefusal("wildcard_or_mismatched_name")
        if not _MCP_NAME_RE.match(row.mcp_name):
            raise InscriptionRefusal("invalid_mcp_name")
        if row.required_scope not in _REQUIRED_SCOPES:
            raise InscriptionRefusal("required_scope_not_read_or_write")
        if row.approval_min not in LEVELS or row.approval_max not in LEVELS:
            raise InscriptionRefusal("invalid_approval_level")
        if _LEVEL_RANK[row.approval_min] > _LEVEL_RANK[row.approval_max]:
            raise InscriptionRefusal("approval_min_above_max")
        # Cohérence scope/approbation : lecture = aucune approbation ;
        # écriture = au moins plan (scope ≠ approbation, jamais l'inverse).
        if row.required_scope == SCOPE_READ and row.approval_max != "none":
            raise InscriptionRefusal("read_tool_with_approval")
        if row.required_scope == SCOPE_WRITE and row.approval_min == "none":
            raise InscriptionRefusal("write_tool_without_approval")
    if declared_policy_names is not None:
        if isinstance(declared_policy_names, (str, bytes)):
            raise InscriptionRefusal("declared_names_must_be_iterable")
        declared = list(declared_policy_names)
        for name in declared:
            if not isinstance(name, str) or "*" in name or "?" in name:
                raise InscriptionRefusal("wildcard_tool_name")
        if len(declared) != len(set(declared)):
            raise InscriptionRefusal("duplicate_declared_tool_name")
        if set(declared) != set(INSCRIPTIONS):
            raise InscriptionRefusal("policy_inscription_mismatch")


def inscription_for(tool: Any) -> Inscription:
    """Ligne d'un nom nu exact ; tout le reste est refusé.

    Refusés : non-str, joker (``automation_rule_*``, ``*``), nom déjà
    préfixé ``yourcut.`` (pas d'alias, pas de double préfixe), casse ou
    espaces différents, nom concret non énuméré
    (``automation_rule_delete``). Aucune normalisation bienveillante.
    """
    if not isinstance(tool, str) or "*" in tool or "?" in tool:
        raise InscriptionRefusal("wildcard_tool_name")
    row = INSCRIPTIONS.get(tool)
    if row is None:
        raise InscriptionRefusal("unknown_tool_not_enumerated")
    return row


def matrix() -> tuple[dict[str, Any], ...]:
    """Matrice lisible (docs/tests), copies neuves à chaque appel."""
    return tuple({
        "tool": row.tool,
        "mcp_name": row.mcp_name,
        "required_scope": row.required_scope,
        "approval_min": row.approval_min,
        "approval_max": row.approval_max,
        "dynamic": row.dynamic,
        "static_approval": row.static_approval,
        "rationale": row.rationale,
    } for row in _ROWS)


# ------------------------------------------------------------------ dry-run
@dataclass(frozen=True)
class DryRunReport:
    """Résultat simulé d'inscription ; les entrées ne sont pas mutées."""

    version: str
    added: tuple[str, ...]               # noms MCP nouvellement inscrits
    already_present: tuple[str, ...]     # déjà inscrits à l'identique
    dynamic_requires_resolver: tuple[str, ...]  # plafond statique posé
    proposed_tool_scopes: Mapping[str, str]
    proposed_tool_approval: Mapping[str, str]


def _validate_existing(tool_scopes: Any, tool_approval: Any) -> tuple[dict, dict]:
    if not isinstance(tool_scopes, Mapping) or not isinstance(tool_approval, Mapping):
        raise InscriptionRefusal("existing_tables_must_be_mappings")
    scopes, approval = dict(tool_scopes), dict(tool_approval)
    for name, scope in scopes.items():
        if not isinstance(name, str) or "*" in name or "?" in name:
            raise InscriptionRefusal("wildcard_tool_name")
        if not _MCP_NAME_RE.match(name):
            raise InscriptionRefusal("invalid_existing_tool_name")
        if scope not in _REQUIRED_SCOPES:
            # Inclut quantum:full et un éventuel scope "enhanced" :
            # un scope requis hors read/write élargirait le modèle.
            raise InscriptionRefusal("invalid_existing_required_scope")
    if set(approval) != set(scopes):
        raise InscriptionRefusal("existing_scope_approval_key_mismatch")
    for level in approval.values():
        if level not in LEVELS:
            raise InscriptionRefusal("invalid_existing_approval_level")
    return scopes, approval


def dry_run_inscribe(existing_tool_scopes: Any,
                     existing_tool_approval: Any) -> DryRunReport:
    """Simule l'ajout des 16 lignes à des copies de TOOL_SCOPES/APPROVAL.

    Aucun élargissement, aucune rétrogradation, aucun écrasement :
    - nom absent -> ajouté avec son scope et son plafond d'approbation ;
    - nom présent à l'identique (scope + plafond) -> déjà présent, no-op ;
    - nom présent divergent -> refus, dans les deux sens : un scope
      ``read`` existant pour une écriture laisserait un client lecture
      seule appeler l'écriture, et passer une lecture existante de
      ``write`` à ``read`` élargirait son audience ; une approbation
      existante sous le plafond rétrograderait les cas renforcés.
    Les tables d'entrée ne sont jamais mutées, même en cas de refus.
    """
    validate_inscriptions()
    scopes, approval = _validate_existing(existing_tool_scopes,
                                          existing_tool_approval)
    added, already, dynamic = [], [], []
    for row in _ROWS:
        if row.dynamic:
            dynamic.append(row.mcp_name)
        if row.mcp_name not in scopes:
            scopes[row.mcp_name] = row.required_scope
            approval[row.mcp_name] = row.static_approval
            added.append(row.mcp_name)
            continue
        if scopes[row.mcp_name] != row.required_scope:
            raise InscriptionRefusal("existing_scope_diverges_no_widening")
        if approval[row.mcp_name] != row.static_approval:
            raise InscriptionRefusal("existing_approval_diverges_no_downgrade")
        already.append(row.mcp_name)
    return DryRunReport(
        version=INSCRIPTION_VERSION,
        added=tuple(added),
        already_present=tuple(already),
        dynamic_requires_resolver=tuple(dynamic),
        proposed_tool_scopes=MappingProxyType(scopes),
        proposed_tool_approval=MappingProxyType(approval),
    )


# ------------------------------------------------------- autorisation simulée
@dataclass(frozen=True)
class DryRunDecision:
    """Scope accordé + niveau résolu cohérent ; jamais une approbation."""

    tool: str
    mcp_name: str
    required_scope: str
    approval_level: str  # niveau rendu par le résolveur, borné [min, max]

    @property
    def approval_required(self) -> bool:
        return self.approval_level != "none"

    @property
    def scope_grants_approval(self) -> bool:
        # Par construction, comme dans scopes.py : même quantum:full
        # ne vaut jamais approbation d'une écriture.
        return False


def _validate_granted(granted_scopes: Any) -> frozenset:
    if isinstance(granted_scopes, (str, bytes)) or granted_scopes is None:
        raise InscriptionRefusal("granted_scopes_must_be_iterable")
    granted = set()
    for scope in granted_scopes:
        if not isinstance(scope, str) or scope not in _GRANTABLE_SCOPES:
            # Joker, autre service, scope "enhanced" inventé, casse :
            # refusés, jamais interprétés comme un élargissement.
            raise InscriptionRefusal("unknown_or_wildcard_scope")
        granted.add(scope)
    return frozenset(granted)


def authorize_dry_run(tool: Any, granted_scopes: Any,
                      resolved_level: Any) -> DryRunDecision:
    """Vérifie scope accordé + niveau résolu, sans rien autoriser pour de vrai.

    - write accordé couvre read ; ``quantum:full`` couvre les deux
      (sémantique produit relue, réimplémentée ici en pur) ;
    - ``resolved_level`` doit tomber dans ``[approval_min, approval_max]``
      de la ligne : sous le minimum = rétrogradation refusée
      (``publish_cancel`` en ``plan``), au-dessus du maximum = dérive
      du résolveur refusée (``publish_list`` en ``enhanced``) ;
    - le scope ne dispense jamais de l'approbation du niveau résolu.
    """
    row = inscription_for(tool)
    granted = _validate_granted(granted_scopes)
    if resolved_level not in LEVELS:
        raise InscriptionRefusal("invalid_resolved_level")
    if not (_LEVEL_RANK[row.approval_min]
            <= _LEVEL_RANK[resolved_level]
            <= _LEVEL_RANK[row.approval_max]):
        raise InscriptionRefusal("resolved_level_outside_inscribed_range")
    covered = (
        SCOPE_FULL in granted
        or row.required_scope in granted
        or (row.required_scope == SCOPE_READ and SCOPE_WRITE in granted)
    )
    if not covered:
        raise InscriptionRefusal("insufficient_scope")
    return DryRunDecision(row.tool, row.mcp_name, row.required_scope,
                          resolved_level)
