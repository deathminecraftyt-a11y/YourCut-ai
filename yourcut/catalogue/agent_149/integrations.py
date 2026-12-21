"""Logique pure agent 149 : plans d'integration externe, fail-closed.

Aucun reseau, aucun secret, aucun fournisseur reel branche ici : ce module
valide seulement qu'un plan d'integration est admissible (consentement,
licence verifiee pour les banques, cout assume pour le cloud/BYOK,
approbation liee au hash pour la publication, storyboard valide avant
generation motion). Style panneau : bleu royal Quantum (#1D4ED8 clair /
#3B82F6 sombre), verre depoli, reduced-motion respecte.
"""
from __future__ import annotations

import re

FEATURES = {
    1303: {"name": "Intégration avec des générateurs IA.",
           "status": "materiel_cloud_licence",
           "tool": "yourcut.integration_ai_generator",
           "modes": ("local", "byok_cloud")},
    1304: {"name": "Intégration avec des fournisseurs de voix IA.",
           "status": "codee_non_prouvee",
           "tool": "yourcut.integration_voice_provider",
           "modes": ("local", "byok_cloud")},
    1305: {"name": "Intégration avec des fournisseurs de transcription.",
           "status": "codee_non_prouvee",
           "tool": "yourcut.integration_transcription",
           "modes": ("local", "byok_cloud")},
    1306: {"name": "Intégration avec des banques de musiques.",
           "status": "materiel_cloud_licence",
           "tool": "yourcut.integration_stock_music",
           "modes": ("stock_licence",)},
    1307: {"name": "Intégration avec des banques de vidéos.",
           "status": "materiel_cloud_licence",
           "tool": "yourcut.integration_stock_video",
           "modes": ("stock_licence",)},
    1308: {"name": "Intégration avec des banques d'images.",
           "status": "materiel_cloud_licence",
           "tool": "yourcut.integration_stock_image",
           "modes": ("stock_licence",)},
    1309: {"name": "Intégration avec des services de stockage.",
           "status": "materiel_cloud_licence",
           "tool": "yourcut.integration_storage",
           "modes": ("byok_cloud",)},
    1310: {"name": "Intégration avec des services de publication.",
           "status": "codee_non_prouvee",
           "tool": "yourcut.integration_publish",
           "modes": ("byok_cloud",)},
    1311: {"name": "Intégration avec des outils de gestion de projet.",
           "status": "a_creer",
           "tool": "yourcut.integration_project_mgmt",
           "modes": ("byok_cloud",)},
}

STOCK = (1306, 1307, 1308)
LANGUAGES = ("fr", "en", "es", "de", "it", "pt", "nl")
OUTPUT_KINDS = ("video", "image", "audio")
SECRET_KEYS = {"api_key", "apikey", "token", "secret", "password",
               "authorization", "access_token", "refresh_token"}
ALLOWED_KEYS = {"mode", "consent", "cost_ack", "licence_verified",
                "licence_id", "language", "output_kind", "prompt",
                "storyboard_validated", "approval_hash", "approver",
                "voice_consent"}
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _scan_secrets(node):
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(k, str) and k.lower() in SECRET_KEYS:
                raise ValueError(f"secret interdit dans le plan: {k}")
            _scan_secrets(v)
    elif isinstance(node, (list, tuple)):
        for v in node:
            _scan_secrets(v)


def validate_integration_plan(feature_id, plan):
    """Retourne un resume normalise ou leve ValueError (fail-closed)."""
    if feature_id not in FEATURES:
        raise ValueError(f"feature inconnue: {feature_id!r}")
    if not isinstance(plan, dict):
        raise ValueError("plan: objet requis")
    _scan_secrets(plan)
    unknown = set(plan) - ALLOWED_KEYS
    if unknown:
        raise ValueError(f"cles inconnues: {sorted(unknown)}")
    feat = FEATURES[feature_id]
    mode = plan.get("mode")
    if mode not in feat["modes"]:
        raise ValueError(f"mode {mode!r} non autorise pour {feature_id}")
    external = mode != "local"
    if external and plan.get("consent") is not True:
        raise ValueError("consentement explicite requis (envoi externe)")
    if mode == "byok_cloud" and plan.get("cost_ack") is not True:
        raise ValueError("cout/credits du fournisseur a assumer (cost_ack)")
    if feature_id in STOCK:
        if plan.get("licence_verified") is not True:
            raise ValueError("licence de l'asset a verifier avant import")
        lid = plan.get("licence_id")
        if not isinstance(lid, str) or not lid.strip() or len(lid) > 200:
            raise ValueError("licence_id requis (<=200 caracteres)")
    if feature_id in (1304, 1305):
        if plan.get("language") not in LANGUAGES:
            raise ValueError(f"language fermee requise {LANGUAGES}")
    if feature_id == 1304 and mode == "byok_cloud" \
            and plan.get("voice_consent") is not True:
        raise ValueError("consentement voix requis (fournisseur externe)")
    if feature_id == 1303:
        if plan.get("output_kind") not in OUTPUT_KINDS:
            raise ValueError(f"output_kind ferme requis {OUTPUT_KINDS}")
        prompt = plan.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip() \
                or len(prompt) > 2000:
            raise ValueError("prompt requis (<=2000 caracteres)")
        if plan.get("storyboard_validated") is not True:
            raise ValueError("storyboard valide requis avant generation")
    if feature_id == 1310:
        h = plan.get("approval_hash")
        if not isinstance(h, str) or not _SHA256.match(h):
            raise ValueError("approval_hash SHA-256 requis (publication)")
        approver = plan.get("approver")
        if not isinstance(approver, str) or not approver.strip():
            raise ValueError("approver requis (qui approuve la publication)")
    return {"feature_id": feature_id, "tool": feat["tool"],
            "status": feat["status"], "mode": mode,
            "external": external, "ready": True}


# Panneau d'integration au style Quantum (skill quantum-royal-glass-style).
PANEL_STYLE = {"accent_light": "#1D4ED8", "accent_dark": "#3B82F6",
               "glass_blur_px": 16, "reduced_motion": True,
               "mascot": False, "neon": False}


def validate_panel_style(style):
    if not isinstance(style, dict) or set(style) != set(PANEL_STYLE):
        raise ValueError("style panneau: cles exactes requises")
    if style["accent_light"] != "#1D4ED8" or style["accent_dark"] != "#3B82F6":
        raise ValueError("accent bleu royal Quantum requis")
    if not isinstance(style["glass_blur_px"], int) \
            or not 12 <= style["glass_blur_px"] <= 24:
        raise ValueError("glass blur 12-24px requis")
    if style["reduced_motion"] is not True:
        raise ValueError("prefers-reduced-motion a respecter")
    if style["mascot"] or style["neon"]:
        raise ValueError("aucune mascotte ni neon (style Quantum)")
    return True
