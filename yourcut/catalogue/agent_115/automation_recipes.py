"""Agent 115 — recettes d'automatisation typées (logique pure, stdlib).

Remplace les « scripts Python/JavaScript » libres (bloqués par
``yourcut/mcp/guard.py`` : command_run/shell/script interdits) par des
recettes déclaratives validées : étapes = outils ``yourcut.*`` en liste
blanche, ``asset_id`` uniquement, aucun chemin/URL/commande/secret.
Ne lance aucun processus : produit un plan ordonné à approuver.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

ALLOWED_TOOLS = frozenset({
    "yourcut.project_create", "yourcut.project_list", "yourcut.project_get",
    "yourcut.project_snapshot", "yourcut.asset_import", "yourcut.asset_list",
    "yourcut.asset_probe", "yourcut.timeline_apply_operations",
    "yourcut.captions_get", "yourcut.captions_update",
    "yourcut.render_create", "yourcut.render_status",
    "yourcut.export_interchange", "yourcut.job_start", "yourcut.job_status",
    "yourcut.job_cancel", "yourcut.qa_report",
    # proposés par ce catalogue (spec.json), pas encore branchés :
    "yourcut.automation_recipe_validate", "yourcut.automation_recipe_run",
    "yourcut.conversion_batch_create", "yourcut.subtitles_automate",
    "yourcut.script_recipe_import",
})
READ_TOOLS = frozenset({
    "yourcut.project_list", "yourcut.project_get", "yourcut.asset_list",
    "yourcut.asset_probe", "yourcut.captions_get", "yourcut.render_status",
    "yourcut.job_status", "yourcut.qa_report",
    "yourcut.automation_recipe_validate",
})
FORBIDDEN_KEYS = frozenset({
    "path", "command", "shell", "script", "code", "url", "filtergraph",
    "approved", "approval", "consent", "secret", "token", "password",
})
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
MAX_STEPS = 64


class RecipeError(ValueError):
    pass


@dataclass(frozen=True)
class Step:
    step_id: str
    tool: str
    params: dict = field(default_factory=dict)
    depends_on: tuple = ()

    @property
    def approval(self) -> str:
        return "none_read" if self.tool in READ_TOOLS else "approval_request_id"


def _check_value(key, value):
    if key in FORBIDDEN_KEYS:
        raise RecipeError(f"clé interdite: {key}")
    if key.endswith("_id") or key == "asset_id":
        if not isinstance(value, str) or not _ID.match(value):
            raise RecipeError(f"identifiant invalide: {key}={value!r}")
    elif isinstance(value, dict):
        for k, v in value.items():
            _check_value(k, v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _check_value(key, v)
    elif isinstance(value, str) and ("://" in value or value.startswith("/")):
        raise RecipeError(f"valeur chemin/URL interdite pour {key}")


def validate_recipe(recipe: dict) -> list[Step]:
    """Valide et retourne les étapes en ordre topologique stable."""
    if not isinstance(recipe, dict) or not isinstance(recipe.get("steps"), list):
        raise RecipeError("recette: {steps: [...]} requis")
    raw = recipe["steps"]
    if not 1 <= len(raw) <= MAX_STEPS:
        raise RecipeError(f"1..{MAX_STEPS} étapes requises")
    steps, seen = [], set()
    for item in raw:
        if not isinstance(item, dict):
            raise RecipeError("étape non-objet")
        sid, tool = item.get("step_id"), item.get("tool")
        params, deps = item.get("params", {}), tuple(item.get("depends_on", ()))
        if not isinstance(sid, str) or not _ID.match(sid) or sid in seen:
            raise RecipeError(f"step_id invalide/dupliqué: {sid!r}")
        if tool not in ALLOWED_TOOLS:
            raise RecipeError(f"outil hors liste blanche: {tool!r}")
        if not isinstance(params, dict):
            raise RecipeError("params doit être un objet")
        for k, v in params.items():
            _check_value(k, v)
        if any(d not in seen and d not in {s.get('step_id') for s in raw if isinstance(s, dict)} for d in deps):
            raise RecipeError(f"dépendance inconnue pour {sid}")
        seen.add(sid)
        steps.append(Step(sid, tool, dict(params), deps))
    # Tri topologique (Kahn, stable) + détection de cycle
    ordered, done, pending = [], set(), list(steps)
    while pending:
        ready = [s for s in pending if set(s.depends_on) <= done]
        if not ready:
            raise RecipeError("cycle de dépendances")
        for s in ready:
            ordered.append(s); done.add(s.step_id); pending.remove(s)
    return ordered


def expand_batch(kind: str, asset_ids: list, preset_id: str) -> dict:
    """Recette d'automatisation rendus/conversions/sous-titres en lot."""
    tool = {"render": "yourcut.render_create",
            "conversion": "yourcut.conversion_batch_create",
            "subtitles": "yourcut.subtitles_automate"}.get(kind)
    if tool is None:
        raise RecipeError(f"kind inconnu: {kind!r}")
    if not _ID.match(preset_id or ""):
        raise RecipeError("preset_id invalide")
    steps = [{"step_id": f"{kind}-{i+1}", "tool": tool,
              "params": {"asset_id": a, "preset_id": preset_id}}
             for i, a in enumerate(asset_ids)]
    steps.append({"step_id": "qa", "tool": "yourcut.qa_report",
                  "params": {}, "depends_on": [s["step_id"] for s in steps]})
    validate_recipe({"steps": steps})  # réutilise toutes les gardes
    return {"kind": kind, "preset_id": preset_id, "steps": steps,
            "approval": "approval_request_id"}
