"""Prototype — champ ``tool`` au journal d'audit (G1, non câblé).

Contexte (``docs/catalogue/plan-corrections-qa-a1.md`` §4 G1) : le
payload journalisé ``timeline_apply`` de ``yourcut/mcp/write_path.py``
ne porte aucun outil ; le label générique
``Montage MCP (<n> opération(s))`` y est seul, et le
``label=f"Montage MCP ({name})"`` construit par ``server.py`` est reçu
puis jamais utilisé. L'option G1(a) recommandée ajoute le champ outil
d'écriture au journal + un test de journal. Ce module simule ce
contrat en logique pure, sans toucher au code produit.

Deux outils distincts, jamais confondus (c'est le cœur de G1/T1) :

- ``approval_tool`` : outil d'origine du plan approuvé, figé à
  ``yourcut.plan_preview``. C'est lui que les claims d'approbation
  lient ; un outil d'écriture (``clip.trim``…) dans les claims est
  refusé côté vérificateur (hors périmètre ici).
- ``tool`` : outil d'écriture réellement appliqué
  (``yourcut.clip_trim``, ``yourcut.timeline_apply_operations``…),
  journalisé pour l'audit. ``yourcut.plan_preview`` comme ``tool``
  d'un ``timeline_apply`` est refusé : un aperçu n'applique rien.

Contrat simulé :

1. ``tool`` en allowlist fermée (les 9 outils plan branchés de
   ``server.py:_PLAN_TOOLS``, recopiés ici : aucun import produit).
   Tout autre nom — lecture, action, job, renforcé non branché,
   inconnu, non-chaîne, chaîne porteuse d'un secret — est refusé
   sans jamais rééchoer la valeur fournie.
2. Aucun secret journalisé : scan récursif des clés (``token``,
   ``secret``, ``password``, ``api_key``, ``approval_key``,
   ``proof``, ``credential``…), à l'écriture comme à la relecture.
   Les empreintes ``*_hash`` restent admises (ce sont des hash, pas
   des clés). Le résumé IA n'a aucun paramètre d'entrée : il ne peut
   devenir ni label ni champ d'audit.
3. Label dérivé côté serveur uniquement :
   ``Montage MCP (<tool>, <n> opération(s))``. Un ``supplied_label``
   différent — résumé IA, autre outil, autre compte, texte libre —
   est refusé (``forged_label``) ; un label stocké incohérent avec
   ``tool``/opérations est refusé à la relecture de même.
4. ``plan_preview`` : ``build_plan_preview_record`` produit un
   enregistrement d'audit d'aperçu (``kind="plan_preview"``,
   ``tool="yourcut.plan_preview"``), jamais un ``timeline_apply``,
   sans résumé ni secret.
5. Rétrocompatibilité : une entrée legacy (sans ``tool`` ni
   ``audit_v``, label générique exact, compte cohérent avec les
   opérations) se relit avec ``tool=None``, ``legacy=True`` — aucun
   outil inventé. Une entrée partiellement migrée (``tool`` sans
   ``audit_v``, ou ``audit_v`` inconnu) est refusée fail-closed
   plutôt que devinée.

Aucun câblage : rien dans ``yourcut/mcp`` n'importe ce package, ce
module n'importe aucun code produit (stdlib seule).
"""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional

AUDIT_V = 1
PLAN_PREVIEW_TOOL = "yourcut.plan_preview"

# Miroir de server.py:_PLAN_TOOLS (outils d'écriture branchés sur un
# plan approuvé) au 2026-12-21. Allowlist fermée : brancher un nouvel
# outil plan (transition_set, keyframe_set…) exige d'ajouter son nom
# ici au branchement produit, sinon le journal refuse — fail-closed.
WRITE_TOOLS = frozenset({
    "yourcut.timeline_apply_operations", "yourcut.clip_split",
    "yourcut.clip_trim", "yourcut.clip_move", "yourcut.effect_add",
    "yourcut.effect_update", "yourcut.audio_mix_update",
    "yourcut.captions_update", "yourcut.color_update",
})

_MAX_OPERATIONS = 1000  # borne prototype, à aligner au branchement
_MAX_DEPTH = 32
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_LEGACY_LABEL_RE = re.compile(
    r"^Montage MCP \((\d{1,7}) opération\(s\)\)$")
# Clés interdites au journal (normalisées minuscules). Les champs
# d'empreinte *_hash sont exemptés explicitement avant ce scan.
_FORBIDDEN_KEY_PARTS = (
    "token", "secret", "password", "passwd", "api_key", "apikey",
    "approval_key", "private_key", "private", "credential",
    "authorization", "proof", "seed", "cookie", "session_key",
    # La clé d'idempotence brute ne se journalise pas (hash seul) ;
    # l'exemption *_hash ci-dessous laisse passer son empreinte.
    "idempotency_key",
)
# Champs que l'appelant ne peut pas fournir dans ``fields`` : ils sont
# dérivés/figés par ce module (sinon label ou outil forgé par alias).
_RESERVED_FIELDS = frozenset(
    {"kind", "tool", "approval_tool", "label", "audit_v",
     "operation_count", "operations", "summary", "summary_fr"})


class JournalAuditRefusal(Exception):
    """Refus fail-closed codé. Ne rééchoe jamais la valeur refusée
    (un ``tool``/label forgé peut porter un secret)."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(code + (f" {message}" if message else ""))
        self.code = code


@dataclass(frozen=True)
class AuditView:
    """Vue d'audit relue et validée d'une entrée de journal."""

    kind: str
    tool: Optional[str]            # None seulement en legacy
    approval_tool: Optional[str]   # None seulement en legacy
    label: str                     # label de confiance (dérivé/validé)
    operation_count: int
    legacy: bool


def derive_label(tool: str, operation_count: int) -> str:
    """Label canonique nouveau format, dérivé serveur uniquement."""
    _check_write_tool(tool)
    _check_operation_count(operation_count)
    return f"Montage MCP ({tool}, {operation_count} opération(s))"


def legacy_label(operation_count: int) -> str:
    """Label générique historique (write_path.py, avant G1(a))."""
    _check_operation_count(operation_count)
    return f"Montage MCP ({operation_count} opération(s))"


def build_timeline_apply_entry(
        *, tool: Any, operations: Any,
        fields: Mapping[str, Any],
        approval_tool: Any = PLAN_PREVIEW_TOOL,
        supplied_label: Any = None) -> dict[str, Any]:
    """Construit le payload ``timeline_apply`` nouveau format.

    ``fields`` porte le reste du payload produit (project_id,
    actor_id, plan_id, plan_hash, révisions, hash divers…) ; les
    champs réservés y sont refusés. ``supplied_label`` n'est accepté
    que s'il égale déjà le label dérivé (compatibilité d'appel), et
    il est alors ignoré au profit du label re-dérivé.
    """
    _check_write_tool(tool)
    if approval_tool != PLAN_PREVIEW_TOOL:
        raise JournalAuditRefusal(
            "approval_tool_not_plan_preview",
            "l'outil d'origine du plan approuvé est figé à "
            "yourcut.plan_preview")
    ops = _check_operations(operations)
    label = derive_label(tool, len(ops))
    if supplied_label is not None and supplied_label != label:
        raise JournalAuditRefusal(
            "forged_label",
            "label fourni différent du label dérivé serveur")
    clean = _check_fields(fields)
    entry = {
        "kind": "timeline_apply",
        "audit_v": AUDIT_V,
        "tool": tool,
        "approval_tool": PLAN_PREVIEW_TOOL,
        "label": label,
        "operation_count": len(ops),
        "operations": ops,
        **clean,
    }
    _check_no_secret(entry)
    _check_json(entry)
    return entry


def build_plan_preview_record(
        *, plan_id: Any, project_id: Any, actor_id: Any,
        operations: Any) -> dict[str, Any]:
    """Enregistrement d'audit d'un aperçu ``plan_preview``.

    Un aperçu ne modifie rien : ``kind="plan_preview"`` (jamais
    ``timeline_apply``), ``tool`` figé, aucun résumé IA journalisé
    (non fiable, hors hash), aucun secret.
    """
    for name, value in (("plan_id", plan_id),
                        ("project_id", project_id),
                        ("actor_id", actor_id)):
        if not isinstance(value, str) or not _ID_RE.fullmatch(value):
            raise JournalAuditRefusal(
                "invalid_argument", f"{name} : identifiant attendu")
    ops = _check_operations(operations)
    record = {
        "kind": "plan_preview",
        "audit_v": AUDIT_V,
        "tool": PLAN_PREVIEW_TOOL,
        "label": f"Montage MCP ({PLAN_PREVIEW_TOOL}, "
                 f"{len(ops)} opération(s))",
        "plan_id": plan_id,
        "project_id": project_id,
        "actor_id": actor_id,
        "operation_count": len(ops),
    }
    _check_no_secret(record)
    _check_json(record)
    return record


def read_entry(payload: Any) -> AuditView:
    """Relit et valide une entrée ``timeline_apply`` journalisée.

    Nouveau format : ``tool``/``approval_tool``/label/compte doivent
    être mutuellement cohérents, sinon refus (label forgé ou entrée
    altérée). Legacy : sans ``tool`` ni ``audit_v``, label générique
    exact et compte cohérent exigés, ``tool=None`` rendu tel quel.
    """
    if not isinstance(payload, Mapping):
        raise JournalAuditRefusal(
            "journal_inconsistent", "entrée de journal non-objet")
    _check_no_secret(payload)
    if payload.get("kind") != "timeline_apply":
        raise JournalAuditRefusal(
            "journal_inconsistent", "kind timeline_apply attendu")
    ops = _check_operations(payload.get("operations"))
    has_tool = "tool" in payload
    has_audit_v = "audit_v" in payload
    if not has_tool and not has_audit_v:
        return _read_legacy(payload, len(ops))
    if not has_tool or not has_audit_v:
        raise JournalAuditRefusal(
            "journal_inconsistent",
            "entrée partiellement migrée (tool/audit_v) refusée")
    if payload.get("audit_v") != AUDIT_V or \
            type(payload.get("audit_v")) is not int:
        raise JournalAuditRefusal(
            "journal_inconsistent", "audit_v inconnu refusé")
    tool = payload.get("tool")
    _check_write_tool(tool)
    if payload.get("approval_tool") != PLAN_PREVIEW_TOOL:
        raise JournalAuditRefusal(
            "approval_tool_not_plan_preview",
            "approval_tool journalisé différent de "
            "yourcut.plan_preview")
    if payload.get("operation_count") != len(ops) or \
            type(payload.get("operation_count")) is not int:
        raise JournalAuditRefusal(
            "journal_inconsistent",
            "operation_count incohérent avec les opérations")
    label = derive_label(tool, len(ops))
    if payload.get("label") != label:
        raise JournalAuditRefusal(
            "forged_label",
            "label journalisé différent du label dérivé de tool")
    return AuditView(
        kind="timeline_apply", tool=tool,
        approval_tool=PLAN_PREVIEW_TOOL, label=label,
        operation_count=len(ops), legacy=False)


def _read_legacy(payload: Mapping[str, Any],
                 operation_count: int) -> AuditView:
    if "approval_tool" in payload or "operation_count" in payload:
        raise JournalAuditRefusal(
            "journal_inconsistent",
            "entrée legacy avec champs nouveau format refusée")
    stored = payload.get("label")
    match = _LEGACY_LABEL_RE.fullmatch(stored) \
        if isinstance(stored, str) else None
    if match is None or int(match.group(1)) != operation_count:
        raise JournalAuditRefusal(
            "forged_label",
            "label legacy non générique ou compte incohérent")
    return AuditView(
        kind="timeline_apply", tool=None, approval_tool=None,
        label=legacy_label(operation_count),
        operation_count=operation_count, legacy=True)


def _check_write_tool(tool: Any) -> None:
    if tool == PLAN_PREVIEW_TOOL:
        raise JournalAuditRefusal(
            "tool_not_write",
            "yourcut.plan_preview est l'outil d'approbation, "
            "pas l'outil d'écriture journalisé")
    if not isinstance(tool, str) or tool not in WRITE_TOOLS:
        raise JournalAuditRefusal(
            "unknown_write_tool",
            "outil d'écriture hors allowlist du journal")


def _check_operation_count(count: Any) -> None:
    if type(count) is not int or not 1 <= count <= _MAX_OPERATIONS:
        raise JournalAuditRefusal(
            "invalid_argument", "nombre d'opérations hors bornes")


def _check_operations(operations: Any) -> list:
    if not isinstance(operations, list):
        raise JournalAuditRefusal(
            "journal_inconsistent", "operations : liste attendue")
    _check_operation_count(len(operations))
    return copy.deepcopy(operations)


def _check_fields(fields: Any) -> dict[str, Any]:
    if not isinstance(fields, Mapping):
        raise JournalAuditRefusal(
            "invalid_argument", "fields : objet attendu")
    for key in fields:
        if not isinstance(key, str) \
                or key.lower() in _RESERVED_FIELDS:
            raise JournalAuditRefusal(
                "invalid_argument",
                "champ réservé ou non-chaîne dans fields")
    return copy.deepcopy(dict(fields))


def _check_no_secret(value: Any, depth: int = 0) -> None:
    if depth > _MAX_DEPTH:
        raise JournalAuditRefusal(
            "journal_inconsistent", "entrée trop profonde")
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise JournalAuditRefusal(
                    "journal_inconsistent", "clé non-chaîne au journal")
            lowered = key.lower()
            if not lowered.endswith("_hash") and any(
                    part in lowered for part in _FORBIDDEN_KEY_PARTS):
                raise JournalAuditRefusal(
                    "secret_in_journal",
                    "champ secret interdit au journal d'audit")
            _check_no_secret(item, depth + 1)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _check_no_secret(item, depth + 1)


def _check_json(entry: Mapping[str, Any]) -> None:
    try:
        json.dumps(entry, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise JournalAuditRefusal(
            "invalid_argument",
            "entrée non sérialisable en JSON") from exc
