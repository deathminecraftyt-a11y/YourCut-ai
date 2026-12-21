"""Prototype — champ ``tool`` du payload journal ``timeline_apply``.

Logique pure, aucun import produit, aucun câblage. Contrat simulé :

- À l'écriture, ``tool`` est l'outil d'écriture réellement appliqué,
  en allowlist fermée (les 9 outils plan branchés, recopiés de
  ``server.py:_PLAN_TOOLS`` au 2026-12-21). Le label journalisé est
  dérivé côté serveur de ``tool`` + nombre d'opérations, jamais fourni
  par l'appelant.
- À la restauration (relecture journal), le payload est validé avant
  tout rejeu : ``tool`` présent doit être dans l'allowlist et le label
  stocké doit être exactement le label dérivé, sinon refus forgé.
  Le label rejoué est re-dérivé, jamais repris tel quel du journal.
- Legacy : un payload d'avant ce champ n'a **pas** de clé ``tool``.
  Il est relu avec ``tool=None`` (aucun outil inventé, même si les
  opérations suggèrent un outil) à condition que son label soit
  exactement le label générique historique cohérent avec le compte
  d'opérations. Un ``tool: null`` explicite n'est pas du legacy :
  refus (migration partielle / forgé ambigu, fail-closed).

Les refus ne rééchoent jamais la valeur fournie : un ``tool`` ou un
label forgé peut porter un secret.
"""
from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

# Recopiée à la main depuis server.py:_PLAN_TOOLS (2026-12-21).
# Aucun import produit : brancher un nouvel outil plan exigera
# d'étendre cette liste au branchement (fail-closed).
WRITE_TOOLS = frozenset({
    "yourcut.timeline_apply_operations",
    "yourcut.clip_split",
    "yourcut.clip_trim",
    "yourcut.clip_move",
    "yourcut.effect_add",
    "yourcut.effect_update",
    "yourcut.audio_mix_update",
    "yourcut.captions_update",
    "yourcut.color_update",
})

# Outil d'origine du plan approuvé : un aperçu n'applique rien, il ne
# peut donc jamais être le ``tool`` d'un timeline_apply.
PLAN_PREVIEW_TOOL = "yourcut.plan_preview"

MAX_OPERATIONS = 1000  # borne prototype, à aligner au branchement

_RESERVED_KEYS = frozenset({"kind", "tool", "label", "operations"})


class JournalToolRefusal(ValueError):
    """Refus fail-closed. ``code`` stable, message sans valeur fournie."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class RestoreView:
    """Résultat de validation avant rejeu à la restauration."""

    tool: str | None      # None = legacy, outil inconnu, jamais inventé
    legacy: bool
    label: str            # re-dérivé serveur, jamais le label stocké
    operation_count: int


def derive_label(tool: str, operation_count: int) -> str:
    return f"Montage MCP ({tool}, {operation_count} opération(s))"


def legacy_label(operation_count: int) -> str:
    return f"Montage MCP ({operation_count} opération(s))"


def _check_tool(tool: Any) -> str:
    if isinstance(tool, str) and tool == PLAN_PREVIEW_TOOL:
        raise JournalToolRefusal("tool_not_write")
    # Comparaison exacte : casse, espaces ou homoglyphe = inconnu.
    if not isinstance(tool, str) or tool not in WRITE_TOOLS:
        raise JournalToolRefusal("unknown_write_tool")
    return tool


def _check_operations(operations: Any) -> int:
    """Forme journalisée seulement : [{op: str, params: {...}}, ...]."""
    if not isinstance(operations, list) or not operations:
        raise JournalToolRefusal("malformed_operations")
    if len(operations) > MAX_OPERATIONS:
        raise JournalToolRefusal("too_many_operations")
    for item in operations:
        if not isinstance(item, Mapping):
            raise JournalToolRefusal("malformed_operations")
        op = item.get("op")
        if not isinstance(op, str) or not op:
            raise JournalToolRefusal("malformed_operations")
        if not isinstance(item.get("params"), Mapping):
            raise JournalToolRefusal("malformed_operations")
    return len(operations)


def build_timeline_apply_payload(
    tool: Any,
    operations: Any,
    base_fields: Mapping[str, Any] | None = None,
) -> dict:
    """Payload ``timeline_apply`` à journaliser (écriture).

    ``base_fields`` porte les autres champs produit (project_id,
    plan_hash, …) ; les champs réservés y sont refusés, y compris en
    variante de casse, pour qu'aucun appelant ne puisse écraser
    ``tool``/``label`` après dérivation.
    """
    checked_tool = _check_tool(tool)
    count = _check_operations(operations)
    payload: dict[str, Any] = {}
    if base_fields is not None:
        if not isinstance(base_fields, Mapping):
            raise JournalToolRefusal("malformed_base_fields")
        for key, value in base_fields.items():
            if not isinstance(key, str) or key.lower() in _RESERVED_KEYS:
                raise JournalToolRefusal("reserved_field")
            payload[key] = copy.deepcopy(value)
    payload["kind"] = "timeline_apply"
    payload["tool"] = checked_tool
    payload["label"] = derive_label(checked_tool, count)
    payload["operations"] = copy.deepcopy(operations)
    return payload


def validate_for_restore(payload: Any) -> RestoreView:
    """Valide un payload journalisé avant rejeu (restauration).

    Ne valide que le contrat ``tool``/``label``/forme des opérations ;
    les contrôles produit existants (hash d'état, révision, décodage
    sémantique des opérations) restent nécessaires et inchangés.
    """
    if not isinstance(payload, Mapping):
        raise JournalToolRefusal("malformed_payload")
    if payload.get("kind") != "timeline_apply":
        raise JournalToolRefusal("wrong_kind")
    # Variante de casse de la clé (``Tool``, ``TOOL``…) : ambiguïté
    # forgée ou migration partielle, jamais interprétée.
    for key in payload:
        if isinstance(key, str) and key != "tool" \
                and key.lower() == "tool":
            raise JournalToolRefusal("ambiguous_tool_key")
    count = _check_operations(payload.get("operations"))
    label = payload.get("label")
    if not isinstance(label, str):
        raise JournalToolRefusal("forged_label")

    if "tool" not in payload:
        # Legacy : label générique historique exact, compte cohérent.
        # Un label legacy nommant un outil est un forgé : l'historique
        # ne doit pas acquérir d'outil après coup.
        if label != legacy_label(count):
            raise JournalToolRefusal("forged_label")
        return RestoreView(tool=None, legacy=True,
                           label=legacy_label(count),
                           operation_count=count)

    tool = payload["tool"]
    if tool is None:
        # Null explicite ≠ clé absente : refus fail-closed.
        raise JournalToolRefusal("tool_null_not_legacy")
    checked_tool = _check_tool(tool)
    if label != derive_label(checked_tool, count):
        # Label d'un autre outil, d'un autre compte, format legacy ou
        # format ``Montage MCP (<name>)`` actuel : forgé/incohérent.
        raise JournalToolRefusal("forged_label")
    return RestoreView(tool=checked_tool, legacy=False,
                       label=derive_label(checked_tool, count),
                       operation_count=count)


def demo() -> None:
    ops = [{"op": "clip.trim", "params": {"clip_id": "c1"}}]
    payload = build_timeline_apply_payload(
        "yourcut.clip_trim", ops, {"project_id": "p1"})
    print("nouveau :", payload["tool"], "|", payload["label"])
    print("restore :", validate_for_restore(payload))

    legacy = {"kind": "timeline_apply", "label": legacy_label(1),
              "operations": ops}
    print("legacy  :", validate_for_restore(legacy))

    forged = dict(payload, label=derive_label("yourcut.clip_move", 1))
    for name, bad in [
        ("label forgé", forged),
        ("tool forgé", dict(payload, tool="yourcut.render_create")),
        ("plan_preview", dict(payload, tool=PLAN_PREVIEW_TOOL)),
        ("tool null", dict(payload, tool=None)),
        ("legacy nommé", dict(legacy, label="Montage MCP "
                              "(yourcut.clip_trim)")),
    ]:
        try:
            validate_for_restore(bad)
            print(name, ": ACCEPTÉ (BUG)")
        except JournalToolRefusal as exc:
            print(name, ": refusé", exc.code)


if __name__ == "__main__":
    demo()
