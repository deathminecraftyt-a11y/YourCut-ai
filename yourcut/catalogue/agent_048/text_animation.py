"""Logique pure (stdlib) animations de texte YourCut — agent 048.

Produit des plans d'animation typés (keyframes/schedules) consommables par un
moteur de rendu séparé (EffectCraft/Remotion/ffmpeg). Aucun rendu ici, aucun
shell, aucun chemin libre : asset_id uniquement côté appelant.
Style par défaut : bleu royal Quantum (#1D4ED8 clair / #3B82F6 sombre),
reduced_motion => fondu seul (skill quantum-royal-glass-style).
"""
from __future__ import annotations

ROYAL = {"light": "#1D4ED8", "dark": "#3B82F6"}


def _check_duration(duration_ms: int) -> None:
    if not isinstance(duration_ms, int) or duration_ms <= 0:
        raise ValueError("duration_ms: entier > 0 requis")


def progressive_reveal(text: str, duration_ms: int, steps: int = 10,
                       reduced_motion: bool = False) -> list[dict]:
    """414 Apparition progressive : opacité 0->1 (+ léger y si motion permis)."""
    _check_duration(duration_ms)
    if not text or steps < 2:
        raise ValueError("text non vide et steps >= 2 requis")
    frames = []
    for i in range(steps):
        t = i / (steps - 1)
        frames.append({"at_ms": round(duration_ms * t), "opacity": round(t, 4),
                       "offset_y_px": 0 if reduced_motion else round(12 * (1 - t), 2),
                       "text": text})
    return frames


def typewriter(text: str, chars_per_second: float = 18.0,
               cursor: str = "▌") -> list[dict]:
    """415 Machine à écrire : un événement par caractère visible."""
    if not text or chars_per_second <= 0:
        raise ValueError("text non vide et chars_per_second > 0 requis")
    step_ms = 1000.0 / chars_per_second
    return [{"at_ms": round(i * step_ms), "visible_text": text[:i + 1],
             "cursor": cursor} for i in range(len(text))]


def karaoke(words: list[dict]) -> list[dict]:
    """416 Karaoké : surlignage mot actif depuis timings voix (words.json).

    words: [{"word": str, "start_ms": int, "end_ms": int}] triés, sans chevauchement.
    """
    if not words:
        raise ValueError("words non vide requis")
    out, prev_end = [], -1
    for idx, w in enumerate(words):
        if not w.get("word") or w["end_ms"] <= w["start_ms"] or w["start_ms"] < prev_end:
            raise ValueError(f"timing invalide ou chevauchement au mot {idx}")
        prev_end = w["end_ms"]
        out.append({"active_index": idx, "word": w["word"],
                    "start_ms": w["start_ms"], "end_ms": w["end_ms"],
                    "highlight_color": ROYAL["dark"]})
    return out


def word_animation(text: str, duration_ms: int, stagger_ms: int = 90,
                   effect: str = "pop") -> list[dict]:
    """417 Animation de mots : entrée décalée (stagger) mot par mot."""
    _check_duration(duration_ms)
    if effect not in ("pop", "rise", "fade") or stagger_ms < 0:
        raise ValueError("effect pop|rise|fade et stagger_ms >= 0 requis")
    words = text.split()
    if not words:
        raise ValueError("text non vide requis")
    return [{"word": w, "index": i, "start_ms": i * stagger_ms,
             "end_ms": i * stagger_ms + duration_ms, "effect": effect}
            for i, w in enumerate(words)]


# 420 Préréglages personnalisés (texte) : schéma fermé, aucune couleur libre
# hors palette royale / neutres, aucune URL, aucun chemin.
_PRESET_KEYS = {"name", "effect", "duration_ms", "stagger_ms", "theme",
                "font_id", "reduced_motion"}
_EFFECTS = {"progressive", "typewriter", "karaoke", "word_pop", "word_rise", "fade"}


def validate_text_preset(preset: dict) -> dict:
    if not isinstance(preset, dict) or set(preset) - _PRESET_KEYS:
        raise ValueError("clés de préréglage hors schéma fermé")
    if not preset.get("name") or preset.get("effect") not in _EFFECTS:
        raise ValueError("name et effect valide requis")
    if preset.get("theme", "dark") not in ROYAL:
        raise ValueError("theme light|dark requis")
    _check_duration(preset.get("duration_ms", 600))
    font_id = preset.get("font_id", "system-inter")
    if not isinstance(font_id, str) or "/" in font_id or "://" in font_id:
        raise ValueError("font_id: identifiant seul, ni chemin ni URL")
    return {"name": preset["name"], "effect": preset["effect"],
            "duration_ms": preset.get("duration_ms", 600),
            "stagger_ms": preset.get("stagger_ms", 90),
            "theme": preset.get("theme", "dark"), "font_id": font_id,
            "accent": ROYAL[preset.get("theme", "dark")],
            "reduced_motion": bool(preset.get("reduced_motion", False))}


# 422 Positionnement automatique : ancres candidates dans la zone sûre,
# rejet de celles qui chevauchent une zone évitée (UI plateforme, visage…).
SAFE_ZONES = {  # (x, y, w, h) normalisés, cf. yourcut/templates/README.md
    "landscape_16_9": (0.05, 0.05, 0.90, 0.90),
    "portrait_9_16": (0.06, 0.10, 0.78, 0.62),
    "square_1_1": (0.06, 0.06, 0.88, 0.82),
}


def _overlap(a, b) -> bool:
    return not (a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0]
                or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1])


def auto_position(fmt: str, box_w: float, box_h: float,
                  avoid: list[tuple] | None = None,
                  anchor: str = "bottom_center") -> dict:
    if fmt not in SAFE_ZONES or not (0 < box_w <= 1 and 0 < box_h <= 1):
        raise ValueError("format inconnu ou boîte invalide")
    sx, sy, sw, sh = SAFE_ZONES[fmt]
    if box_w > sw or box_h > sh:
        raise ValueError("boîte plus grande que la zone sûre")
    cx = sx + (sw - box_w) / 2
    candidates = {
        "bottom_center": (cx, sy + sh - box_h),
        "top_center": (cx, sy),
        "center": (cx, sy + (sh - box_h) / 2),
        "bottom_left": (sx, sy + sh - box_h),
        "bottom_right": (sx + sw - box_w, sy + sh - box_h),
    }
    if anchor not in candidates:
        raise ValueError(f"anchor inconnu: {anchor}")
    order = [anchor] + [k for k in candidates if k != anchor]
    for name in order:
        x, y = candidates[name]
        if not any(_overlap((x, y, box_w, box_h), a) for a in (avoid or [])):
            return {"anchor": name, "x": round(x, 4), "y": round(y, 4),
                    "w": box_w, "h": box_h, "format": fmt}
    raise ValueError("aucune ancre libre dans la zone sûre")
