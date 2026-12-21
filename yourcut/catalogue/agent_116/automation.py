"""Agent 116 - automatisation YourCut (logique pure, stdlib).

Planificateur seulement : aucune execution, aucun shell, aucune commande
libre. Les actions sont une liste blanche d'outils yourcut.* types,
references par asset_id uniquement. L'execution reelle passe par le
moteur/MCP avec approbation selon l'action.
"""
from __future__ import annotations
import hashlib, json, re
from dataclasses import dataclass, field

ALLOWED_ACTIONS = {
    "yourcut.captions_transcribe": "moteur_separe",   # faster-whisper
    "yourcut.asset_organize": "core",
    "yourcut.publish_enqueue": "cloud_compte",
    "yourcut.snapshot_create": "core",
    "yourcut.export_enqueue": "core",
    "yourcut.asset_probe": "core",
}
APPROVAL_REQUIRED = {"yourcut.publish_enqueue"}
_ASSET = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")
_EVENTS = {"asset_imported", "export_done", "schedule", "project_opened", "transcription_done"}

class AutomationError(ValueError): pass

def _check_asset(a):
    if not isinstance(a, str) or not _ASSET.match(a):
        raise AutomationError(f"asset_id invalide: {a!r}")

@dataclass(frozen=True)
class Step:
    step_id: str
    action: str
    asset_ids: tuple = ()
    depends_on: tuple = ()
    params: dict = field(default_factory=dict)
    def validate(self):
        if self.action not in ALLOWED_ACTIONS:
            raise AutomationError(f"action non autorisee: {self.action}")
        for a in self.asset_ids: _check_asset(a)
        for k, v in self.params.items():
            if not isinstance(v, (str, int, float, bool)) or (isinstance(v, str) and any(c in v for c in ";|&$`\n")):
                raise AutomationError(f"parametre refuse: {k}")
        return self
    @property
    def approval(self): return self.action in APPROVAL_REQUIRED
    @property
    def engine(self): return ALLOWED_ACTIONS[self.action]

def workflow_order(steps):
    """Tri topologique deterministe; cycle -> erreur. (1020 workflows, 1017 taches)"""
    steps = [s.validate() for s in steps]
    ids = [s.step_id for s in steps]
    if len(set(ids)) != len(ids): raise AutomationError("step_id en double")
    known = set(ids); done, out, pending = set(), [], list(steps)
    for s in steps:
        unknown = set(s.depends_on) - known
        if unknown: raise AutomationError(f"dependances inconnues: {sorted(unknown)}")
    while pending:
        ready = sorted([s for s in pending if set(s.depends_on) <= done], key=lambda s: s.step_id)
        if not ready: raise AutomationError("cycle dans le workflow")
        for s in ready: out.append(s); done.add(s.step_id); pending.remove(s)
    return out

def batch_plan(action, asset_ids, chunk_size=20):
    """Traitement par lots (1019): dedup, chunks, cle d'idempotence par lot."""
    if chunk_size < 1: raise AutomationError("chunk_size >= 1")
    uniq = list(dict.fromkeys(asset_ids))
    for a in uniq: _check_asset(a)
    lots = []
    for i in range(0, len(uniq), chunk_size):
        chunk = uniq[i:i+chunk_size]
        step = Step(f"lot-{i//chunk_size+1}", action, tuple(chunk)).validate()
        key = hashlib.sha256(json.dumps([action, chunk], sort_keys=True).encode()).hexdigest()[:16]
        lots.append({"step": step.step_id, "asset_ids": chunk, "idempotency_key": key,
                     "approval_required": step.approval, "engine": step.engine})
    return lots

def trigger_matches(rule, event):
    """Declencheurs (1018): type d'evenement + conditions egalite sur champs types."""
    if rule.get("event") not in _EVENTS: raise AutomationError("evenement inconnu")
    if event.get("type") != rule["event"]: return False
    return all(event.get(k) == v for k, v in rule.get("conditions", {}).items())

def organize_plan(assets):
    """Organisation medias (1014): dossier cible deterministe par type/mois, sans deplacement."""
    plan = []
    for a in assets:
        _check_asset(a["asset_id"])
        kind = re.sub(r"[^a-z0-9_-]", "", str(a.get("kind", "autre")).lower()) or "autre"
        month = str(a.get("created_month", "sans-date"))
        if not re.match(r"^(\d{4}-\d{2}|sans-date)$", month): raise AutomationError("created_month AAAA-MM")
        plan.append({"asset_id": a["asset_id"], "target_folder": f"{kind}/{month}",
                     "tags": sorted({str(t).lower() for t in a.get("tags", [])})})
    return sorted(plan, key=lambda p: (p["target_folder"], p["asset_id"]))

def backup_retention(snapshots, keep_last=5, keep_named=True):
    """Sauvegardes (1016): plan de retention, ne supprime rien."""
    if keep_last < 0: raise AutomationError("keep_last >= 0")
    ordered = sorted(snapshots, key=lambda s: s["created_at"], reverse=True)
    keep, drop = [], []
    for i, s in enumerate(ordered):
        (keep if i < keep_last or (keep_named and s.get("named")) else drop).append(s["snapshot_id"])
    return {"keep": keep, "drop_candidates": drop, "approval_required": bool(drop)}

def publish_queue(items):
    """Publications (1015): file planifiee, approbation toujours requise, compte cloud."""
    out = []
    for it in items:
        _check_asset(it["asset_id"])
        out.append({"asset_id": it["asset_id"], "platform": str(it["platform"]),
                    "scheduled_at": str(it["scheduled_at"]), "approval_required": True,
                    "engine": "cloud_compte"})
    return sorted(out, key=lambda x: x["scheduled_at"])

def next_runs(start_epoch, interval_s, count):
    """Taches repetitives (1017): prochaines occurrences, sans horloge systeme."""
    if interval_s <= 0 or count < 0: raise AutomationError("intervalle/count invalides")
    return [start_epoch + interval_s * (i + 1) for i in range(count)]
