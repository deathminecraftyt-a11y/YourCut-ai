"""Agent 125 — compatibilité matérielle (1092-1100), logique pure non branchée.

Aucune prétention matérielle : évalue un profil déclaré (plateforme, viewport,
pointeur, écrans) et normalise les entrées spécialisées (stylet, surface de
contrôle, clavier de montage). Breakpoints/cibles alignés sur yourcut/web/styles.css
(600/840/1150 px, cibles >=48 px, reduced-motion) et style Quantum bleu royal.
"""
from __future__ import annotations
import math

PLATFORMS = {"android", "ipados", "windows", "macos", "linux", "web"}
# Statut honnête par fonctionnalité (voir docs/catalogue/agents/agent-125.json)
FEATURES = {
    1092: ("codee_non_prouvee", "yourcut.compatibility_check"),
    1093: ("codee_non_prouvee", "yourcut.compatibility_check"),
    1094: ("codee_non_prouvee", "yourcut.compatibility_check"),
    1095: ("codee_non_prouvee", "yourcut.compatibility_check"),
    1096: ("codee_non_prouvee", "yourcut.compatibility_check"),
    1097: ("a_creer", "yourcut.input_device_map"),
    1098: ("a_creer", "yourcut.input_device_map"),
    1099: ("a_creer", "yourcut.input_device_map"),
    1100: ("a_creer", "yourcut.display_plan"),
}
ACTIONS = {"play_pause", "stop", "jog", "shuttle", "mark_in", "mark_out",
           "split", "undo", "redo", "zoom_in", "zoom_out", "fullscreen_preview"}

def _num(v, lo, hi, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{name} hors limites")
    return float(v)

def layout_for_width(width):
    w = _num(width, 240, 16384, "width")
    return "compact" if w < 600 else "medium" if w < 840 else "expanded" if w < 1150 else "wide"

def assess(profile: dict) -> dict:
    """Profil déclaré -> plan d'adaptation. Ne prouve aucun appareil réel."""
    if not isinstance(profile, dict):
        raise ValueError("profile dict requis")
    platform = profile.get("platform")
    if platform not in PLATFORMS:
        raise ValueError("platform inconnue")
    pointer = profile.get("pointer", "fine")
    if pointer not in {"coarse", "fine", "none"}:
        raise ValueError("pointer inconnu")
    touch = int(_num(profile.get("touch_points", 0), 0, 32, "touch_points"))
    displays = profile.get("displays") or [{"width": profile.get("width"), "height": profile.get("height")}]
    plan = display_plan(displays)
    return {
        "platform": platform,
        "native_package": platform in {"windows", "macos", "linux"},  # packaging/ actuel
        "pwa_route": platform in {"android", "ipados", "web"},        # yourcut/web PWA
        "layout": layout_for_width(profile.get("width")),
        "min_target_px": 48,  # styles.css, tactile comme souris (WCAG)
        "hover_dependent_ui_allowed": bool(profile.get("hover")) and pointer == "fine",
        "touch": touch > 0, "stylus_declared": bool(profile.get("stylus")),
        "reduced_motion": bool(profile.get("reduced_motion")),
        "accent": "#3B82F6" if profile.get("dark") else "#1D4ED8",  # Quantum royal
        "display_plan": plan,
        "proven_on_device": False,  # jamais déduit d'un profil
    }

def display_plan(displays) -> dict:
    if not isinstance(displays, list) or not 1 <= len(displays) <= 8:
        raise ValueError("1..8 écrans")
    norm = []
    for d in displays:
        if not isinstance(d, dict):
            raise ValueError("écran dict requis")
        norm.append({"width": int(_num(d.get("width"), 320, 16384, "width")),
                     "height": int(_num(d.get("height"), 240, 16384, "height")),
                     "scale": _num(d.get("scale", 1), 0.5, 4, "scale")})
    primary = max(range(len(norm)), key=lambda i: norm[i]["width"] * norm[i]["height"])
    external = next((i for i in range(len(norm)) if i != primary), None)
    return {"displays": norm, "primary": primary,
            "preview_display": external,  # None = aperçu intégré, pas de faux externe
            "external_preview": external is not None}

def stylus_sample(pressure, tilt_x=0, tilt_y=0) -> dict:
    return {"pressure": round(_num(pressure, 0, 1, "pressure"), 4),
            "tilt_x": _num(tilt_x, -90, 90, "tilt_x"),
            "tilt_y": _num(tilt_y, -90, 90, "tilt_y"),
            "drawing": pressure > 0}

def map_input_event(event: dict) -> dict:
    """Surface de contrôle / clavier de montage -> action bornée, jamais de shell."""
    if not isinstance(event, dict):
        raise ValueError("event dict requis")
    kind = event.get("kind")
    if kind == "jog":
        delta = int(_num(event.get("delta"), -1000, 1000, "delta"))
        return {"action": "jog", "frames": delta}
    if kind == "shuttle":
        speed = _num(event.get("speed"), -8, 8, "speed")  # borné, pas d'emballement
        return {"action": "shuttle", "speed": speed}
    if kind in {"button", "key"}:
        action = event.get("action")
        if action not in ACTIONS - {"jog", "shuttle"}:
            raise ValueError("action inconnue refusée")
        return {"action": action}
    raise ValueError("kind inconnu refusé")

def check_keymap(mapping: dict) -> dict:
    """Détecte les conflits d'un clavier de montage (une touche = une action)."""
    if not isinstance(mapping, dict) or not mapping:
        raise ValueError("mapping non vide requis")
    seen, conflicts = {}, []
    for key, action in mapping.items():
        if not isinstance(key, str) or not key.strip() or action not in ACTIONS:
            raise ValueError(f"entrée invalide: {key!r}")
        if action in seen:
            conflicts.append({"action": action, "keys": [seen[action], key]})
        seen[action] = key
    return {"ok": not conflicts, "conflicts": conflicts, "count": len(mapping)}
