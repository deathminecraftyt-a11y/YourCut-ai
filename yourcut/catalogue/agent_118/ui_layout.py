"""Agent 118 - Interface et ergonomie (ids 1030-1038).

Pure stdlib logic for the YourCut workspace UI state: panel sizes, window
organisation, tab navigation, global/settings search, context menus,
drag-and-drop validation, customisable toolbar and buttons.
No shell, no paths: assets are referenced by asset_id only. The web UI
(yourcut/web) renders this state; AI tools (spec.json) mutate it through
typed, approval-gated operations.
"""
from __future__ import annotations
import re, unicodedata
from dataclasses import dataclass, field

def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower().strip()

# 1030 - panel sizes: ratios clamped, always summing to 1.0
@dataclass
class PanelLayout:
    ratios: dict[str, float]
    min_ratio: float = 0.08
    def resize(self, panel: str, ratio: float) -> dict[str, float]:
        if panel not in self.ratios: raise KeyError(panel)
        others = [p for p in self.ratios if p != panel]
        ratio = max(self.min_ratio, min(ratio, 1.0 - self.min_ratio * len(others)))
        rest = 1.0 - ratio
        old = sum(self.ratios[p] for p in others) or 1.0
        self.ratios = {panel: ratio, **{p: max(self.min_ratio, rest * self.ratios[p] / old) for p in others}}
        total = sum(self.ratios.values())
        self.ratios = {p: v / total for p, v in self.ratios.items()}
        return dict(self.ratios)

# 1031/1032 - windows organised in tab groups; one active tab per group
@dataclass
class WindowOrganisation:
    groups: dict[str, list[str]] = field(default_factory=dict)  # group -> window ids (tabs)
    active: dict[str, str] = field(default_factory=dict)
    floating: set[str] = field(default_factory=set)
    def add_tab(self, group: str, window: str) -> None:
        tabs = self.groups.setdefault(group, [])
        if window not in tabs: tabs.append(window)
        self.active.setdefault(group, window)
    def activate(self, group: str, window: str) -> str:  # 1032 tab navigation
        if window not in self.groups.get(group, []): raise KeyError(window)
        self.active[group] = window; return window
    def move(self, window: str, to_group: str) -> None:
        for g, tabs in self.groups.items():
            if window in tabs:
                tabs.remove(window)
                if self.active.get(g) == window and tabs: self.active[g] = tabs[0]
        self.floating.discard(window); self.add_tab(to_group, window)
    def float_window(self, window: str) -> None:
        for tabs in self.groups.values():
            if window in tabs: tabs.remove(window)
        self.floating.add(window)
    def close(self, window: str) -> None:
        self.floating.discard(window)
        for g, tabs in self.groups.items():
            if window in tabs:
                tabs.remove(window)
                if self.active.get(g) == window:
                    self.active[g] = tabs[0] if tabs else ""

# 1033/1034 - global & settings search: accent-insensitive ranked matching
def search(items: list[dict], query: str, fields=("title", "keywords")) -> list[dict]:
    q = _norm(query)
    if not q: return list(items)
    scored = []
    for it in items:
        hay = [_norm(str(it.get(f, ""))) for f in fields]
        score = 0
        for h in hay:
            if h == q: score = max(score, 3)
            elif h.startswith(q): score = max(score, 2)
            elif q in h: score = max(score, 1)
        if score: scored.append((-score, _norm(str(it.get(fields[0], ""))), it))
    return [it for _, _, it in sorted(scored, key=lambda t: (t[0], t[1]))]

# 1035 - context menus: typed actions filtered by context, never raw commands
@dataclass(frozen=True)
class MenuAction:
    action_id: str; label: str; contexts: frozenset; requires_approval: bool = False
def context_menu(actions: list[MenuAction], context: str) -> list[dict]:
    return [{"action_id": a.action_id, "label": a.label, "requires_approval": a.requires_approval}
            for a in actions if context in a.contexts]

# 1036 - drag & drop: typed payload (asset_id only) validated against target kinds
@dataclass(frozen=True)
class DropTarget:
    target_id: str; accepts: frozenset  # e.g. {"video","audio","image","text"}
def validate_drop(payload: dict, target: DropTarget) -> dict:
    kind, asset = payload.get("kind"), payload.get("asset_id")
    if not asset or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", str(asset)):
        return {"ok": False, "reason": "asset_id invalide ou absent"}
    if kind not in target.accepts:
        return {"ok": False, "reason": f"type {kind!r} refusé par {target.target_id}"}
    return {"ok": True, "asset_id": asset, "target_id": target.target_id, "kind": kind}

# 1037/1038 - customisable toolbar & buttons: ordered known action ids only
@dataclass
class Toolbar:
    available: dict[str, str]          # action_id -> label
    buttons: list[str] = field(default_factory=list)
    def set_buttons(self, action_ids: list[str]) -> list[str]:
        unknown = [a for a in action_ids if a not in self.available]
        if unknown: raise ValueError(f"actions inconnues: {unknown}")
        self.buttons = list(dict.fromkeys(action_ids))  # dedupe, keep order
        return list(self.buttons)
    def move_button(self, action_id: str, index: int) -> list[str]:
        self.buttons.remove(action_id)
        self.buttons.insert(max(0, min(index, len(self.buttons))), action_id)
        return list(self.buttons)
