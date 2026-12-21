"""Agent 148 — intégrations écosystème (ids 1294-1302), logique pure fermée.

Aucune intégration propriétaire n'est annoncée « compatible » sans ouverture
réelle dans l'application cible (README yourcut/export : OTIO/EDL/FCPXML non
vérifiés dans Premiere/Resolve/Final Cut). Blender est le seul moteur séparé
réel (processus GPL isolé, templates allowlistés). Skills : design-premium
(feedback immédiat, annulation, écran pire-moment app absente -> repli clair,
une seule famille d'icônes) et video-sound-design (stems séparés, LUFS
mesuré, crête <= -1 dBFS, jamais d'extrait tiers copié).
"""
from __future__ import annotations

# statut: codee_non_prouvee | a_creer | moteur_separe
INTEGRATIONS = {
    "audition":      {"id": 1294, "status": "codee_non_prouvee", "routes": ("wav_stems", "edl"), "licence": "adobe_proprietaire", "proven_in_app": False},
    "media_encoder": {"id": 1295, "status": "a_creer",           "routes": ("delivery_presets",), "licence": "adobe_proprietaire", "proven_in_app": False},
    "fusion":        {"id": 1296, "status": "codee_non_prouvee", "routes": ("otio", "edl", "fcpxml"), "licence": "resolve_gratuit_ou_studio", "proven_in_app": False},
    "fairlight":     {"id": 1297, "status": "codee_non_prouvee", "routes": ("otio", "edl", "wav_stems"), "licence": "resolve_gratuit_ou_studio", "proven_in_app": False},
    "pro_tools":     {"id": 1298, "status": "a_creer",           "routes": ("wav_stems",), "licence": "avid_proprietaire", "proven_in_app": False},
    "logic_pro":     {"id": 1299, "status": "a_creer",           "routes": ("wav_stems",), "licence": "apple_proprietaire_macos", "proven_in_app": False},
    "blender":       {"id": 1300, "status": "moteur_separe",     "routes": ("bpy_template_allowlist",), "licence": "gpl_processus_separe", "proven_in_app": True},
    "cinema_4d":     {"id": 1301, "status": "a_creer",           "routes": (), "licence": "maxon_proprietaire", "proven_in_app": False},
    "unreal":        {"id": 1302, "status": "a_creer",           "routes": (), "licence": "epic_licence_propre", "proven_in_app": False},
}
LOSS_REPORT_ROUTES = frozenset({"edl", "fcpxml"})  # rapport de pertes obligatoire
BLENDER_TEMPLATES = frozenset({"title-3d-alpha", "lower-third-alpha"})


def assess_integration(app: str) -> dict:
    """Fail-closed : app inconnue -> ValueError, jamais de compatibilité inventée."""
    if app not in INTEGRATIONS:
        raise ValueError(f"intégration inconnue: {app!r}")
    e = INTEGRATIONS[app]
    return {**e, "app": app, "routes": list(e["routes"]),
            "announceable_as_compatible": bool(e["proven_in_app"])}


def validate_handoff(app: str, route: str, *, loss_report_shown: bool = False,
                     sample_rate_hz: int = 48000, template: str | None = None) -> dict:
    """Valide un plan de remise vers l'app cible. Aucun chemin/shell libre."""
    info = assess_integration(app)
    if route not in info["routes"]:
        raise ValueError(f"{app}: route {route!r} non supportée (fermé: {info['routes']})")
    if route in LOSS_REPORT_ROUTES and not loss_report_shown:
        raise ValueError(f"{app}/{route}: rapport de pertes obligatoire avant export")
    if route == "wav_stems" and sample_rate_hz != 48000:
        raise ValueError("stems audio: 48000 Hz requis (presets livraison/ducking)")
    if app == "blender" and template not in BLENDER_TEMPLATES:
        raise ValueError(f"blender: template hors allowlist: {template!r}")
    return {"app": app, "route": route, "status": info["status"],
            "proven_in_app": info["proven_in_app"],
            "approval": "approbation_explicite",
            "fallback_if_app_absent": "erreur claire + repli export fichier (design-premium pire-moment)",
            "undo": "export non destructif, timeline YourCut inchangée"}
