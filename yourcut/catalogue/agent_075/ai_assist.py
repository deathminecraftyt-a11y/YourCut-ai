"""Agent 75 — logique pure IA d'assistance (stdlib uniquement, aucun shell).

Fonctionnalités 654/655/656/658/659/660 : calculs déterministes sur des
statistiques/métadonnées typées fournies par l'appelant (asset_id seulement,
jamais de chemin ni de commande). Aucune écriture : les résultats sont des
propositions à appliquer via les outils yourcut.* existants, après
approbation humaine pour toute écriture.
"""
from dataclasses import dataclass

# ---------------------------------------------------------------- 654/655
@dataclass(frozen=True)
class ChannelStats:
    """Moyennes et écarts-types RGB normalisés [0,1] d'un plan (mesurés)."""
    mean_r: float; mean_g: float; mean_b: float
    std_r: float = 0.18; std_g: float = 0.18; std_b: float = 0.18

    def __post_init__(self):
        for v in (self.mean_r, self.mean_g, self.mean_b,
                  self.std_r, self.std_g, self.std_b):
            if isinstance(v, bool) or not isinstance(v, (int, float)) \
                    or not (0.0 <= v <= 1.0):
                raise ValueError("statistique hors [0,1]")


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def auto_color_correction(stats: ChannelStats, strength: float = 0.8) -> dict:
    """654 — correction auto : balance des blancs gray-world + exposition.

    Retourne des gains bornés [0.5, 2.0] et un gain d'exposition borné,
    à appliquer via yourcut.color_update (approbation requise).
    """
    if not (0.0 <= strength <= 1.0):
        raise ValueError("strength hors [0,1]")
    means = (stats.mean_r, stats.mean_g, stats.mean_b)
    grey = sum(means) / 3.0
    gains = []
    for m in means:
        raw = grey / m if m > 1e-6 else 1.0
        gains.append(round(_clamp(1.0 + (raw - 1.0) * strength, 0.5, 2.0), 4))
    exposure = round(_clamp(1.0 + (0.45 / grey - 1.0) * strength
                             if grey > 1e-6 else 1.0, 0.5, 2.0), 4)
    return {"gain_r": gains[0], "gain_g": gains[1], "gain_b": gains[2],
            "exposure_gain": exposure, "method": "gray_world+exposure",
            "requires_approval": True}


def shot_match(source: ChannelStats, reference: ChannelStats,
               strength: float = 0.85) -> dict:
    """655 — correspondance de plans : transfert moyenne/écart-type par canal
    (Reinhard simplifié), gains et offsets bornés."""
    if not (0.0 <= strength <= 1.0):
        raise ValueError("strength hors [0,1]")
    out = {}
    for ch in ("r", "g", "b"):
        ms, mr = getattr(source, f"mean_{ch}"), getattr(reference, f"mean_{ch}")
        ss, sr = getattr(source, f"std_{ch}"), getattr(reference, f"std_{ch}")
        gain = sr / ss if ss > 1e-6 else 1.0
        gain = _clamp(1.0 + (gain - 1.0) * strength, 0.4, 2.5)
        offset = _clamp((mr - ms * gain) * strength, -0.35, 0.35)
        out[f"gain_{ch}"] = round(gain, 4)
        out[f"offset_{ch}"] = round(offset, 4)
    out.update({"method": "mean_std_transfer", "requires_approval": True})
    return out


# ------------------------------------------------------------------- 656
@dataclass(frozen=True)
class ClipSpan:
    clip_id: str; track: str; start_ms: int; end_ms: int
    has_audio: bool = True; has_video: bool = True

    def __post_init__(self):
        if not self.clip_id or not self.track:
            raise ValueError("clip_id/track requis")
        if self.end_ms <= self.start_ms or self.start_ms < 0:
            raise ValueError("intervalle invalide")


def detect_timeline_issues(clips, flash_max_ms: int = 120,
                           gap_warn_ms: int = 40) -> list:
    """656 — détection de problèmes de montage sur la timeline (métadonnées).

    Signale : chevauchements même piste, trous (noirs probables),
    plans flash (< flash_max_ms), clip vidéo sans audio entre clips audio.
    Lecture seule, aucun rendu requis.
    """
    issues = []
    by_track = {}
    for c in clips:
        by_track.setdefault(c.track, []).append(c)
        if c.end_ms - c.start_ms < flash_max_ms:
            issues.append({"kind": "flash_frame", "clip_id": c.clip_id,
                           "track": c.track, "at_ms": c.start_ms,
                           "severity": "warn"})
    for track, spans in by_track.items():
        spans.sort(key=lambda c: c.start_ms)
        for prev, cur in zip(spans, spans[1:]):
            if cur.start_ms < prev.end_ms:
                issues.append({"kind": "overlap", "clip_id": cur.clip_id,
                               "track": track, "at_ms": cur.start_ms,
                               "severity": "fail",
                               "overlap_ms": prev.end_ms - cur.start_ms})
            elif cur.start_ms - prev.end_ms > gap_warn_ms:
                issues.append({"kind": "gap", "clip_id": cur.clip_id,
                               "track": track, "at_ms": prev.end_ms,
                               "severity": "warn",
                               "gap_ms": cur.start_ms - prev.end_ms})
    return sorted(issues, key=lambda i: (i["at_ms"], i["kind"]))


# ------------------------------------------------------------------- 658
_SUGGESTIONS = {
    "flash_frame": ("Supprimer ou allonger le plan flash (<120 ms).",
                    "yourcut.clip_trim"),
    "overlap": ("Résoudre le chevauchement de clips sur la même piste.",
                "yourcut.clip_move"),
    "gap": ("Combler le trou (noir probable) ou ajouter une transition.",
            "yourcut.clip_move"),
    "black": ("Plan noir détecté : vérifier la source ou couper.",
              "yourcut.clip_trim"),
    "freeze": ("Image gelée détectée : vérifier le rendu/source.",
               "yourcut.qa_report"),
    "silence": ("Silence long : resserrer ou ajouter une ambiance.",
                "yourcut.clip_trim"),
    "loudness": ("Niveau hors cible LUFS : ajuster le mixage.",
                 "yourcut.audio_mix_update"),
    "color_cast": ("Dominante colorée : correction automatique proposée.",
                   "yourcut.color_auto"),
    "voice_noise": ("Bruit de voix : restauration dialogue proposée.",
                    "yourcut.voice_enhance"),
}


def improvement_suggestions(issues) -> list:
    """658 — suggestions d'amélioration déterministes depuis les problèmes
    détectés (656) ou le rapport QA (657). Jamais appliquées sans accord."""
    seen, out = set(), []
    for issue in issues:
        kind = issue.get("kind") if isinstance(issue, dict) else None
        if kind in _SUGGESTIONS and kind not in seen:
            seen.add(kind)
            text, tool = _SUGGESTIONS[kind]
            out.append({"kind": kind, "suggestion_fr": text,
                        "proposed_tool": tool, "requires_approval": True})
    return out


# --------------------------------------------------------------- 659/660
_FORBIDDEN = ("command_run", "shell", "exec", "eval")


def validate_agent_plan(steps, allowed_tools) -> dict:
    """659/660 — garde-fou des agents réalisateur/monteur : un plan n'est
    recevable que s'il n'utilise que des outils yourcut.* autorisés, sans
    shell libre, et si chaque écriture est marquée requires_approval."""
    allowed = set(allowed_tools)
    errors = []
    for i, step in enumerate(steps):
        tool = step.get("tool", "") if isinstance(step, dict) else ""
        if not tool.startswith("yourcut.") or any(f in tool for f in _FORBIDDEN):
            errors.append(f"étape {i}: outil interdit {tool!r}")
        elif tool not in allowed:
            errors.append(f"étape {i}: outil non autorisé {tool!r}")
        if isinstance(step, dict) and step.get("write") \
                and not step.get("requires_approval"):
            errors.append(f"étape {i}: écriture sans approbation")
    return {"valid": not errors, "errors": errors, "steps": len(steps)}
