"""Agent 133 (1162-1170): broadcast/cinéma, logique pure non branchée UI/MCP/matériel.

Aucune sortie SDI/HDMI, aucun encodage Dolby Vision n'est simulé: les fonctions
valident des plans/manifestes et refusent explicitement ce qui exige matériel,
pilote ou licence absents.
"""
from __future__ import annotations
import math, re

_ROUTES = {
    "reference_monitor": {"needs": ["transmit_device", "calibrated_display", "clean_feed"]},
    "sdi": {"needs": ["sdi_device", "driver", "clean_feed"]},
    "hdmi": {"needs": ["hdmi_device", "driver", "clean_feed"]},
}

def output_route_plan(kind, *, device_present=False, driver_ok=False,
                      clean_feed=False, calibrated=False, width=1920, height=1080, fps=25.0):
    """Plan de sortie vidéo externe; bloqué tant que matériel/pilote absents."""
    if kind not in _ROUTES: raise ValueError(f"route inconnue: {kind!r}")
    if width <= 0 or height <= 0 or not math.isfinite(fps) or fps <= 0:
        raise ValueError("format de sortie invalide")
    have = {"transmit_device": device_present, "sdi_device": device_present,
            "hdmi_device": device_present, "driver": driver_ok,
            "clean_feed": clean_feed, "calibrated_display": calibrated}
    missing = [n for n in _ROUTES[kind]["needs"] if not have[n]]
    return {"kind": kind, "ready": not missing, "missing": missing,
            "format": {"width": width, "height": height, "fps": fps},
            "note": "aperçu écran OS != sortie propre (clean feed) broadcast"}

def monitoring_lut_plan(lut_id, *, target="reference_monitor", bypass=False,
                        bake_into_export=False):
    """LUT de monitoring: affichage seulement, jamais gravée dans l'export."""
    if not lut_id or not isinstance(lut_id, str): raise ValueError("lut_id requis")
    if target not in ("reference_monitor", "program_monitor", "sdi", "hdmi"):
        raise ValueError(f"cible monitoring inconnue: {target!r}")
    if bake_into_export:
        raise ValueError("une LUT de monitoring ne doit pas être gravée dans l'export")
    return {"lut_id": lut_id, "target": target, "enabled": not bypass,
            "scope": "display_only", "bake_into_export": False}

def hdr10_metadata(*, max_cll=0, max_fall=0, mastering_max_nits=1000.0,
                   mastering_min_nits=0.0001, primaries="BT.2020", white="D65"):
    """Métadonnées HDR10 statiques; 0 = inconnu (état actuel FilmCraft), signalé."""
    for v in (max_cll, max_fall):
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 65535:
            raise ValueError("MaxCLL/MaxFALL: entier 0..65535")
    if max_fall > max_cll and max_cll != 0:
        raise ValueError("MaxFALL ne peut pas dépasser MaxCLL mesuré")
    if not (0 < mastering_min_nits < mastering_max_nits <= 10000):
        raise ValueError("luminances mastering invalides")
    warnings = []
    if max_cll == 0: warnings.append("max_cll_inconnu_0_non_mesure")
    if max_fall == 0: warnings.append("max_fall_inconnu_0_non_mesure")
    return {"primaries": primaries, "white": white,
            "mastering_max_nits": mastering_max_nits,
            "mastering_min_nits": mastering_min_nits,
            "max_cll": max_cll, "max_fall": max_fall,
            "measured": not warnings, "warnings": warnings}

def dolby_vision_gate(*, profile, mode="read", licensed=False):
    """Lecture du résumé DV possible; écriture/encodage = licence requise."""
    if profile not in (4, 5, 7, 8): raise ValueError(f"profil DV inconnu: {profile!r}")
    if mode not in ("read", "apply", "encode"): raise ValueError(f"mode inconnu: {mode!r}")
    if profile == 5 and mode == "read":
        return {"allowed": False, "reason": "profil_5_sans_couche_base_refuse_import"}
    if mode != "read" and not licensed:
        return {"allowed": False, "reason": "licence_dolby_vision_requise"}
    return {"allowed": True, "reason": "lecture_resume_seulement" if mode == "read" else "licence_declaree_a_verifier"}

_CAPTION_FORMATS = {"scc": "CEA-608", "mcc": "CEA-708", "stl": "EBU Teletext",
                    "ttml": "TTML", "srt": "SRT (non broadcast)", "vtt": "WebVTT (non broadcast)"}

def broadcast_caption_plan(fmt, *, language="fr", fps=25.0, drop_frame=False):
    if fmt not in _CAPTION_FORMATS: raise ValueError(f"format sous-titres inconnu: {fmt!r}")
    if not re.fullmatch(r"[a-z]{2,3}(-[A-Z]{2})?", language or ""):
        raise ValueError("code langue BCP47 simplifié requis (ex. fr, pt-BR)")
    if not math.isfinite(fps) or fps <= 0: raise ValueError("fps invalide")
    broadcast = fmt in ("scc", "mcc", "stl", "ttml")
    warnings = [] if broadcast else ["format_sidecar_non_broadcast"]
    if fmt == "scc": warnings.append("jeu_caracteres_cea608_limite")
    if drop_frame and abs(fps - 29.97) > 0.01: warnings.append("drop_frame_hors_29_97")
    return {"format": fmt, "standard": _CAPTION_FORMATS[fmt], "language": language,
            "fps": fps, "drop_frame": drop_frame, "broadcast": broadcast, "warnings": warnings}

_ROLES = {"full_mix", "m_and_e", "dialogue", "music", "effects", "dub"}

def intl_audio_manifest(tracks):
    """Pistes internationales: rôles/langues uniques, M&E requis pour doublage."""
    issues, seen = [], set()
    for t in tracks or []:
        role, lang = t.get("role"), t.get("language", "und")
        if role not in _ROLES: issues.append(f"role_inconnu:{role}"); continue
        key = (role, lang)
        if key in seen: issues.append(f"doublon:{role}:{lang}")
        seen.add(key)
        if t.get("channels") not in (1, 2, 6, 8): issues.append(f"canaux_invalides:{role}:{lang}")
        if t.get("sample_rate", 48000) != 48000: issues.append(f"sample_rate_non_broadcast:{role}:{lang}")
    roles = {r for r, _ in seen}
    if "full_mix" not in roles: issues.append("full_mix_manquant")
    if "dub" in roles and "m_and_e" not in roles: issues.append("m_and_e_requis_pour_doublage")
    return {"ok": not issues, "issues": issues, "track_count": len(seen),
            "languages": sorted({l for _, l in seen})}

def version_variant_plan(base_duration_s, cuts, *, variant="censored"):
    """Variante censurée/non censurée: coupes bornées, original préservé."""
    if variant not in ("censored", "uncensored"): raise ValueError(f"variante inconnue: {variant!r}")
    if not math.isfinite(base_duration_s) or base_duration_s <= 0:
        raise ValueError("durée de base invalide")
    spans = []
    for c in cuts or []:
        s, e = c.get("start_s"), c.get("end_s")
        if s is None or e is None or not (0 <= s < e <= base_duration_s):
            raise ValueError(f"coupe hors bornes: {c!r}")
        if not c.get("reason"): raise ValueError("motif de coupe requis (traçabilité)")
        spans.append((float(s), float(e)))
    spans.sort()
    for (_, e1), (s2, _) in zip(spans, spans[1:]):
        if s2 < e1: raise ValueError("coupes chevauchantes")
    removed = round(sum(e - s for s, e in spans), 3)
    if variant == "uncensored" and spans:
        raise ValueError("la version non censurée ne porte aucune coupe")
    return {"variant": variant, "base_duration_s": base_duration_s,
            "removed_s": removed, "duration_s": round(base_duration_s - removed, 3),
            "cuts": len(spans), "original_preserved": True}
