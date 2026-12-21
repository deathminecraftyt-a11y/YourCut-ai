"""Logique pure agent 145 — productivité créateurs (ids 1268-1276).

Lieux, ressources, tâches de production, checklists avant montage /
publication, modèles de workflows, réutilisation projet/intro/outro.
Aucun effet de bord : ni fichier, ni réseau, ni shell, ni chemin libre.
Skills : evidence-based-completion (une checklist n'est « prête » qu'avec
preuves pour chaque point requis ; inconnu = non prêt, jamais supposé) ;
browser-qa-audit (la checklist publication exige l'audit réel des
contrôles/tailles, pas une simple présence d'icônes).
"""
from __future__ import annotations
import copy, math, re
from typing import Any, Mapping, Sequence
__all__ = ["plan_locations","plan_resources","plan_tasks","checklist",
           "instantiate_workflow","reuse_plan"]
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_SECRET = re.compile(r"(token|secret|password|api[_-]?key|credential)", re.I)

def _id(v, name):
    if not isinstance(v, str) or not _ID.match(v):
        raise ValueError(f"{name}: identifiant [A-Za-z0-9_-] requis")
    return v
def _txt(v, name, maxlen=200):
    if not isinstance(v, str) or not v.strip() or len(v) > maxlen:
        raise ValueError(f"{name}: texte 1..{maxlen} requis")
    return v.strip()
def _seq(v, name, maxlen=256):
    if not isinstance(v, Sequence) or isinstance(v, (str, bytes)) or len(v) > maxlen:
        raise ValueError(f"{name}: liste max {maxlen} requise")
    return list(v)
def _num(v, name, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{name}: nombre fini dans [{lo},{hi}] requis")
    return float(v)

def plan_locations(locations):
    """1268 : valide lieux + conflits d'horaire même lieu; autorisation
    requise signalée, jamais supposée accordée. Adresse précise refusée
    (ville/zone seulement, vie privée)."""
    out, seen = [], set()
    for i, loc in enumerate(_seq(locations, "locations", 128)):
        if not isinstance(loc, Mapping): raise ValueError(f"locations[{i}]: objet requis")
        if "address" in loc or "adresse" in loc:
            raise ValueError(f"locations[{i}]: adresse precise refusee, utiliser zone")
        lid = _id(loc.get("id"), f"locations[{i}].id")
        if lid in seen: raise ValueError(f"locations[{i}]: id duplique {lid}")
        seen.add(lid)
        start = _num(loc.get("start_min"), "start_min", 0, 10080)
        end = _num(loc.get("end_min"), "end_min", 0, 10080)
        if end <= start: raise ValueError(f"locations[{i}]: end_min > start_min requis")
        permit = loc.get("permit_required", False)
        if not isinstance(permit, bool): raise ValueError("permit_required: booleen requis")
        out.append({"id": lid, "name": _txt(loc.get("name"), "name"),
                    "zone": _txt(loc.get("zone"), "zone", 100),
                    "start_min": start, "end_min": end,
                    "capacity": int(_num(loc.get("capacity", 1), "capacity", 1, 100000)),
                    "permit_required": permit,
                    "permit_obtained": loc.get("permit_obtained") is True})
    conflicts = []
    for a in range(len(out)):
        for b in range(a+1, len(out)):
            x, y = out[a], out[b]
            if x["name"].lower() == y["name"].lower() and x["start_min"] < y["end_min"] and y["start_min"] < x["end_min"]:
                conflicts.append({"a": x["id"], "b": y["id"], "reason_fr": "Meme lieu, horaires qui se chevauchent"})
    blockers = [l["id"] for l in out if l["permit_required"] and not l["permit_obtained"]]
    return {"locations": out, "conflicts": conflicts, "permit_blockers": blockers,
            "ready": not conflicts and not blockers}

def plan_resources(required, available):
    """1269 : manques exacts; quantité négative/booléenne refusée."""
    def norm(items, name):
        d = {}
        for i, r in enumerate(_seq(items, name, 512)):
            if not isinstance(r, Mapping): raise ValueError(f"{name}[{i}]: objet requis")
            rid = _id(r.get("id"), f"{name}[{i}].id")
            qty = _num(r.get("quantity"), "quantity", 0, 1e6)
            d[rid] = d.get(rid, 0) + qty
        return d
    req, av = norm(required, "required"), norm(available, "available")
    shortages = [{"id": k, "required": v, "available": av.get(k, 0),
                  "missing": v - av.get(k, 0)} for k, v in sorted(req.items()) if av.get(k, 0) < v]
    return {"shortages": shortages, "ready": not shortages,
            "surplus_ids": sorted(k for k in av if k not in req)}

def plan_tasks(tasks, now_min=0):
    """1270 : tri topologique (dépendances), cycle refusé, bloquées/retard."""
    now = _num(now_min, "now_min", 0, 1e7)
    items = {}
    for i, t in enumerate(_seq(tasks, "tasks", 512)):
        if not isinstance(t, Mapping): raise ValueError(f"tasks[{i}]: objet requis")
        tid = _id(t.get("id"), "id")
        if tid in items: raise ValueError(f"id duplique {tid}")
        status = t.get("status", "a_faire")
        if status not in {"a_faire", "en_cours", "termine", "bloque"}:
            raise ValueError(f"tasks[{i}].status invalide")
        deps = [_id(d, "depends_on") for d in _seq(t.get("depends_on", []), "depends_on", 64)]
        items[tid] = {"id": tid, "title": _txt(t.get("title"), "title"),
                      "status": status, "depends_on": deps,
                      "due_min": _num(t["due_min"], "due_min", 0, 1e7) if "due_min" in t else None}
    for t in items.values():
        for d in t["depends_on"]:
            if d not in items: raise ValueError(f"dependance inconnue {d}")
    order, state = [], {}
    def visit(tid, stack):
        if state.get(tid) == 2: return
        if state.get(tid) == 1: raise ValueError("cycle de dependances: " + "->".join(stack+[tid]))
        state[tid] = 1
        for d in items[tid]["depends_on"]: visit(d, stack+[tid])
        state[tid] = 2; order.append(tid)
    for tid in items: visit(tid, [])
    blocked = [tid for tid in order if items[tid]["status"] != "termine"
               and any(items[d]["status"] != "termine" for d in items[tid]["depends_on"])]
    overdue = [tid for tid in order if items[tid]["status"] != "termine"
               and items[tid]["due_min"] is not None and items[tid]["due_min"] < now]
    ready = [tid for tid in order if items[tid]["status"] == "a_faire" and tid not in blocked]
    return {"order": order, "ready": ready, "blocked": blocked, "overdue": overdue,
            "done": sum(1 for t in items.values() if t["status"] == "termine"),
            "total": len(items)}

_CHECKLISTS = {
 "avant_montage": ["medias_importes","droits_verifies","sauvegarde_projet",
                   "format_cible_choisi","audio_reference"],
 "avant_publication": ["qa_export_ok","sous_titres_verifies","miniature",
                       "titre_description","droits_musique","audit_controles_tailles"],
}
def checklist(stage, answers):
    """1271/1272 : prêt seulement si chaque point requis est True AVEC
    preuve textuelle (evidence-based) ; absent/inconnu = non prêt."""
    if stage not in _CHECKLISTS: raise ValueError(f"stage inconnu: {stage}")
    if not isinstance(answers, Mapping): raise ValueError("answers: objet requis")
    items, missing = [], []
    for key in _CHECKLISTS[stage]:
        a = answers.get(key)
        ok = isinstance(a, Mapping) and a.get("done") is True \
             and isinstance(a.get("evidence"), str) and bool(a["evidence"].strip())
        items.append({"id": key, "done": ok,
                      "evidence": a["evidence"].strip()[:300] if ok else None})
        if not ok: missing.append(key)
    unknown = sorted(set(answers) - set(_CHECKLISTS[stage]))
    return {"stage": stage, "items": items, "missing": missing,
            "unknown_keys": unknown, "ready": not missing,
            "message_fr": "Pret, preuves fournies." if not missing
                          else f"Non pret: {len(missing)} point(s) sans preuve."}

def instantiate_workflow(template, params=None):
    """1273 : instancie un modèle d'étapes borné; aucune étape shell/libre,
    paramètres substitués seulement dans les champs déclarés."""
    if not isinstance(template, Mapping): raise ValueError("template: objet requis")
    tid = _id(template.get("id"), "template.id")
    declared = [_id(p, "params") for p in _seq(template.get("params", []), "template.params", 32)]
    params = params or {}
    if not isinstance(params, Mapping): raise ValueError("params: objet requis")
    extra = sorted(set(params) - set(declared))
    if extra: raise ValueError(f"parametres non declares: {extra}")
    missing = [p for p in declared if p not in params]
    if missing: raise ValueError(f"parametres manquants: {missing}")
    steps = []
    for i, s in enumerate(_seq(template.get("steps"), "steps", 128)):
        if not isinstance(s, Mapping): raise ValueError(f"steps[{i}]: objet requis")
        action = s.get("action")
        if action not in {"importer","monter","sous_titrer","qa","exporter","publier","verifier"}:
            raise ValueError(f"steps[{i}].action non autorisee: {action!r}")
        title = _txt(s.get("title"), "title")
        for p in declared:
            title = title.replace("{"+p+"}", _txt(str(params[p]), p, 100))
        if "{" in title: raise ValueError(f"steps[{i}]: placeholder non resolu")
        steps.append({"index": i, "action": action, "title": title,
                      "requires_approval": action in {"exporter", "publier"}})
    if not steps: raise ValueError("steps: au moins une etape requise")
    return {"template_id": tid, "steps": steps,
            "approval_steps": [s["index"] for s in steps if s["requires_approval"]]}

def reuse_plan(kind, source, target_format=None):
    """1274-1276 : plan de copie profonde — nouveaux ids, secrets/chemins
    retirés, jamais d'écrasement de la source. Intro: aucun template intro
    au catalogue actuel (titres seulement) -> avertissement explicite."""
    if kind not in {"projet", "intro", "outro"}: raise ValueError(f"kind inconnu: {kind}")
    if not isinstance(source, Mapping): raise ValueError("source: objet requis")
    sid = _id(source.get("id"), "source.id")
    if target_format is not None and target_format not in {"16:9", "9:16", "1:1"}:
        raise ValueError("target_format: 16:9, 9:16 ou 1:1")
    removed, id_map = [], {}
    def clean(obj, path=""):
        if isinstance(obj, Mapping):
            out = {}
            for k, v in obj.items():
                if _SECRET.search(str(k)) or str(k) in {"path", "chemin", "url"}:
                    removed.append(f"{path}{k}"); continue
                if k == "id" and isinstance(v, str) and _ID.match(v):
                    id_map[v] = v + "-copie"; out[k] = id_map[v]
                else:
                    out[k] = clean(v, path + str(k) + ".")
            return out
        if isinstance(obj, list): return [clean(v, path) for v in obj[:1024]]
        return copy.deepcopy(obj)
    copied = clean(source)
    warnings = []
    if kind == "intro":
        warnings.append("Aucun template intro au catalogue (titres/outros seulement): creer/valider l'intro avant reuse.")
    if kind == "outro" and source.get("category") not in (None, "outro"):
        warnings.append("Source non categorisee outro: verifier avant application.")
    if target_format and source.get("format") not in (None, target_format):
        warnings.append(f"Adaptation format {source.get('format')} -> {target_format} a verifier visuellement.")
    return {"kind": kind, "source_id": sid, "copy": copied, "id_map": id_map,
            "removed_fields": sorted(removed), "target_format": target_format,
            "warnings_fr": warnings, "overwrites_source": False,
            "requires_approval": True}
