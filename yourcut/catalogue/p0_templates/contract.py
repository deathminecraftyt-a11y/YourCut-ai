"""Contrat de rendu des templates Quantum Effets (P0) — logique pure.

Problème (docs/parite/effets.md, P0) : les 6 templates de
``yourcut/templates/`` sont des descriptions JSON validées, mais aucun
moteur ne les rend. Ce module ne rend rien non plus : il fixe le contrat
que le futur branchement Effets (EffectCraft) devra honorer, de façon
testable sans moteur, sans fichier et sans shell.

Règles du contrat :
- l'IA ne fournit que des ``asset_id`` (entrée optionnelle, sortie et
  frames QA allouées par l'hôte) — jamais un chemin, une URL ou un filtre ;
- les paramètres (props) sont validés contre le catalogue ci-dessous,
  miroir des 6 JSON existants (id, catégorie, durée @30 fps, props
  requises/max_chars) : prop inconnue, requise absente/vide ou trop
  longue = refus fermé, avant tout rendu ;
- format/fps/durée sont bornés aux valeurs des templates, la durée est
  convertie de la référence 30 fps vers le fps demandé ;
- chaque demande embarque un plan de frames QA (storyboard) et les
  seuils QA ; un résultat n'est accepté que si ``validate_render_result``
  le prouve (dimensions, fps, nombre de frames, frames QA présentes,
  densité/contraste/texte mesurés). Mesure absente = échec, jamais un
  succès par défaut ;
- ``spring_progress`` traduit un ressort (damping/stiffness/mass des
  JSON) en progression échantillonnable par un moteur à keyframes
  (Effets n'a pas de type spring natif) : overshoot conservé.

Aucun I/O ici : l'hôte résout les asset_id, rend, mesure, puis soumet
le résultat à validation.
"""
from __future__ import annotations

import hashlib
import json
import math
import re

SCHEMA_REQUEST = "yourcut.template-render-request/1"
SCHEMA_RESULT = "yourcut.template-render-result/1"

_ASSET_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_TEMPLATE_ID = re.compile(r"^[a-z0-9-]+$")

FPS_SUPPORTED = (24, 25, 30, 60)
REFERENCE_FPS = 30

# Canvas des 3 formats déclarés par chaque template JSON.
FORMATS = {
    "landscape_16_9": (1920, 1080),
    "portrait_9_16": (1080, 1920),
    "square_1_1": (1080, 1080),
}

# Miroir de yourcut/templates/index.json + props/durées des 6 JSON.
# props : nom -> (required, max_chars). Ne pas éditer sans relire les JSON.
TEMPLATES = {
    "title-royal-center": {
        "category": "title", "version": "1.0.0",
        "duration_frames_at_30fps": {"default": 105, "min": 75, "max": 120},
        "props": {"eyebrow": (False, 32), "title": (True, 48),
                  "subtitle": (False, 72)},
    },
    "title-royal-chapter": {
        "category": "title", "version": "1.0.0",
        "duration_frames_at_30fps": {"default": 105, "min": 75, "max": 120},
        "props": {"chapter": (True, 6), "title": (True, 48),
                  "subtitle": (False, 72)},
    },
    "lower-third-royal-glass": {
        "category": "lower-third", "version": "1.0.0",
        "duration_frames_at_30fps": {"default": 120, "min": 90, "max": 150},
        "props": {"name": (True, 40), "role": (False, 56)},
    },
    "lower-third-royal-pill": {
        "category": "lower-third", "version": "1.0.0",
        "duration_frames_at_30fps": {"default": 105, "min": 75, "max": 135},
        "props": {"name": (True, 32), "role": (False, 44)},
    },
    "outro-royal-cta": {
        "category": "outro", "version": "1.0.0",
        "duration_frames_at_30fps": {"default": 150, "min": 105, "max": 150},
        "props": {"title": (True, 48), "cta": (True, 28),
                  "subtitle": (False, 56)},
    },
    "outro-royal-credits": {
        "category": "outro", "version": "1.0.0",
        "duration_frames_at_30fps": {"default": 150, "min": 105, "max": 150},
        "props": {"brand": (True, 40), "credits": (False, 120),
                  "subtitle": (False, 40)},
    },
}

# Seuils QA (docs/parite/effets.md § QA par template + README templates).
QA_THRESHOLDS = {
    "median_frame_diff_min": 0.3,        # densité de mouvement
    "frozen_frame_ratio_max": 0.25,      # frames figées ≤ 25 %
    "longest_frozen_s_max": 0.5,         # aucun figé ≥ 0,5 s
    "min_contrast_ratio": 4.5,           # WCAG AA
    "min_secondary_text_px_1080": 40,    # lisible sur téléphone
}
# En reduced-motion (fade-only), la densité est inapplicable par design :
# ces trois mesures sont dispensées explicitement, jamais silencieusement.
_QA_WAIVED_REDUCED_MOTION = (
    "median_frame_diff", "frozen_frame_ratio", "longest_frozen_s")


class TemplateContractError(ValueError):
    """Demande invalide : rien ne doit être rendu."""


def validate_asset_id(value, field="asset_id"):
    """asset_id opaque uniquement : rejette chemins, URL, '..', espaces."""
    if not isinstance(value, str) or not _ASSET_ID.match(value):
        raise TemplateContractError(f"invalid {field}")
    return value


def _validate_props(template_id, props):
    spec = TEMPLATES[template_id]["props"]
    if not isinstance(props, dict):
        raise TemplateContractError("props must be an object")
    unknown = sorted(set(props) - set(spec))
    if unknown:
        raise TemplateContractError(f"unknown props: {', '.join(unknown)}")
    normalized = {}
    for name, (required, max_chars) in spec.items():
        raw = props.get(name)
        if raw is None:
            if required:
                raise TemplateContractError(f"missing required prop: {name}")
            continue
        if not isinstance(raw, str):
            raise TemplateContractError(f"prop {name} must be text")
        if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in raw):
            raise TemplateContractError(f"prop {name}: control characters")
        value = raw.strip()
        if required and not value:
            raise TemplateContractError(f"empty required prop: {name}")
        if len(value) > max_chars:
            raise TemplateContractError(
                f"prop {name} too long: {len(value)} > {max_chars} chars")
        if value:
            normalized[name] = value
    omitted = [name for name in spec if name not in normalized]
    return normalized, omitted


def plan_qa_frames(frame_count, fps):
    """Storyboard QA : entrée visible, milieu, stabilisé, dernière frame.

    Indices déterministes dans [0, frame_count-1], dédupliqués en gardant
    l'ordre des labels. La frame 0 (souvent vide) n'est jamais exigée.
    """
    if not isinstance(frame_count, int) or isinstance(frame_count, bool) \
            or frame_count < 1:
        raise TemplateContractError("frame_count must be a positive integer")
    if fps not in FPS_SUPPORTED:
        raise TemplateContractError(f"unsupported fps: {fps!r}")
    last = frame_count - 1
    candidates = [
        ("entrance", min(last, round(0.3 * fps))),
        ("mid", frame_count // 2),
        ("settle", round(0.75 * last)),
        ("exit", last),
    ]
    plan, seen = [], set()
    for label, index in candidates:
        index = max(0, min(last, index))
        if index in seen:
            continue
        seen.add(index)
        plan.append({"label": label, "frame_index": index,
                     "time_s": round(index / fps, 3)})
    return plan


def build_render_request(*, template_id, props, output_asset_id,
                         input_asset_id=None, format_id="landscape_16_9",
                         fps=30, duration_frames_at_30fps=None,
                         reduced_motion=False, idempotency_key=None):
    """Construit (et valide) une demande de rendu. Ne rend rien.

    ``output_asset_id`` est alloué par l'hôte ; ``input_asset_id``
    (optionnel) est le fond vidéo à composer dessous. Sans entrée, un
    lower-third se rend en overlay alpha, titre/outro en autonome.
    """
    if not isinstance(template_id, str) or not _TEMPLATE_ID.match(template_id) \
            or template_id not in TEMPLATES:
        raise TemplateContractError("unknown template_id")
    if format_id not in FORMATS:
        raise TemplateContractError(f"unknown format_id: {format_id!r}")
    if fps not in FPS_SUPPORTED or isinstance(fps, bool):
        raise TemplateContractError(f"unsupported fps: {fps!r}")
    if not isinstance(reduced_motion, bool):
        raise TemplateContractError("reduced_motion must be a boolean")
    validate_asset_id(output_asset_id, "output_asset_id")
    if input_asset_id is not None:
        validate_asset_id(input_asset_id, "input_asset_id")
        if input_asset_id == output_asset_id:
            raise TemplateContractError(
                "output_asset_id must differ from input_asset_id")
    if idempotency_key is not None:
        validate_asset_id(idempotency_key, "idempotency_key")

    template = TEMPLATES[template_id]
    bounds = template["duration_frames_at_30fps"]
    duration30 = bounds["default"] if duration_frames_at_30fps is None \
        else duration_frames_at_30fps
    if not isinstance(duration30, int) or isinstance(duration30, bool) \
            or not bounds["min"] <= duration30 <= bounds["max"]:
        raise TemplateContractError(
            f"duration_frames_at_30fps out of range "
            f"[{bounds['min']}, {bounds['max']}] for {template_id}")
    normalized_props, omitted = _validate_props(template_id, props)

    frame_count = max(1, round(duration30 * fps / REFERENCE_FPS))
    width, height = FORMATS[format_id]
    if input_asset_id is not None:
        compositing = "composite_over_input"
    elif template["category"] == "lower-third":
        compositing = "overlay_alpha"
    else:
        compositing = "standalone"

    request = {
        "schema": SCHEMA_REQUEST,
        "status": "contract_only_not_rendered",
        "target_engine": "effectcraft",
        "template_id": template_id,
        "template_version": template["version"],
        "category": template["category"],
        "input_asset_id": input_asset_id,
        "output_asset_id": output_asset_id,
        "compositing": compositing,
        "props": normalized_props,
        "omitted_optional_props": omitted,
        "format_id": format_id,
        "canvas_px": [width, height],
        "fps": fps,
        "duration_frames_at_30fps": duration30,
        "frame_count": frame_count,
        "duration_s": round(frame_count / fps, 3),
        "reduced_motion": reduced_motion,
        "idempotency_key": idempotency_key,
        "qa_frames": plan_qa_frames(frame_count, fps),
        "qa_thresholds": dict(QA_THRESHOLDS),
    }
    canonical = json.dumps(request, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"))
    request["fingerprint"] = hashlib.sha256(
        canonical.encode("utf-8")).hexdigest()
    return request


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) \
        and math.isfinite(value)


def validate_render_result(request, result):
    """Valide le résultat annoncé par le moteur. Échec fermé.

    Retourne ``{"ok": bool, "failures": [...], "waived": [...]}``.
    Toute mesure absente/non finie, frame QA manquante ou asset_id
    invalide est un échec nommé — jamais un succès par défaut.
    """
    failures, waived = [], []
    if not isinstance(request, dict) or request.get("schema") != SCHEMA_REQUEST:
        return {"ok": False, "failures": ["invalid request"], "waived": []}
    if not isinstance(result, dict):
        return {"ok": False, "failures": ["result must be an object"],
                "waived": []}
    if result.get("schema") != SCHEMA_RESULT:
        failures.append("invalid result schema")
    if result.get("output_asset_id") != request["output_asset_id"]:
        failures.append("output_asset_id mismatch")
    if result.get("fingerprint") != request.get("fingerprint"):
        failures.append("fingerprint mismatch (stale or foreign render)")
    width, height = request["canvas_px"]
    if result.get("width") != width or result.get("height") != height:
        failures.append(f"canvas mismatch: expected {width}x{height}")
    if result.get("fps") != request["fps"]:
        failures.append("fps mismatch")
    if result.get("frame_count") != request["frame_count"]:
        failures.append(
            f"frame_count mismatch: expected {request['frame_count']}")

    # Frames QA : chaque label planifié, au bon index, asset_id propre
    # et distinct de la sortie (une frame n'est pas la vidéo).
    planned = {q["label"]: q["frame_index"] for q in request["qa_frames"]}
    delivered = result.get("qa_frames")
    if not isinstance(delivered, list):
        failures.append("qa_frames missing")
        delivered = []
    seen_labels, seen_assets = set(), set()
    for frame in delivered:
        if not isinstance(frame, dict):
            failures.append("qa frame must be an object")
            continue
        label = frame.get("label")
        if label not in planned:
            failures.append(f"unexpected qa frame label: {label!r}")
            continue
        if label in seen_labels:
            failures.append(f"duplicate qa frame: {label}")
        seen_labels.add(label)
        if frame.get("frame_index") != planned[label]:
            failures.append(
                f"qa frame {label}: index {frame.get('frame_index')!r} "
                f"!= planned {planned[label]}")
        try:
            asset_id = validate_asset_id(frame.get("asset_id"),
                                         "qa frame asset_id")
        except TemplateContractError:
            failures.append(f"qa frame {label}: invalid asset_id")
            continue
        if asset_id == request["output_asset_id"] or asset_id in seen_assets:
            failures.append(f"qa frame {label}: asset_id not distinct")
        seen_assets.add(asset_id)
    for label in planned:
        if label not in seen_labels:
            failures.append(f"missing qa frame: {label}")

    measurements = result.get("measurements")
    if not isinstance(measurements, dict):
        failures.append("measurements missing")
        measurements = {}
    checks = [
        ("median_frame_diff", lambda v: v >= QA_THRESHOLDS["median_frame_diff_min"],
         f"median_frame_diff < {QA_THRESHOLDS['median_frame_diff_min']}"),
        ("frozen_frame_ratio", lambda v: v <= QA_THRESHOLDS["frozen_frame_ratio_max"],
         f"frozen_frame_ratio > {QA_THRESHOLDS['frozen_frame_ratio_max']}"),
        ("longest_frozen_s", lambda v: v < QA_THRESHOLDS["longest_frozen_s_max"],
         f"longest_frozen_s >= {QA_THRESHOLDS['longest_frozen_s_max']}"),
        ("min_contrast_ratio", lambda v: v >= QA_THRESHOLDS["min_contrast_ratio"],
         f"min_contrast_ratio < {QA_THRESHOLDS['min_contrast_ratio']}"),
        ("min_secondary_text_px_1080",
         lambda v: v >= QA_THRESHOLDS["min_secondary_text_px_1080"],
         f"min_secondary_text_px_1080 < "
         f"{QA_THRESHOLDS['min_secondary_text_px_1080']}"),
    ]
    for name, passes, message in checks:
        if request.get("reduced_motion") and name in _QA_WAIVED_REDUCED_MOTION:
            waived.append(name)
            continue
        value = measurements.get(name)
        if not _is_number(value):
            failures.append(f"measurement missing or invalid: {name}")
        elif not passes(value):
            failures.append(message)
    return {"ok": not failures, "failures": failures, "waived": waived}


def spring_progress(*, damping, stiffness, mass=1.0, frame, fps=30,
                    delay_frames=0):
    """Progression 0→1 d'un ressort des JSON, échantillonnée par frame.

    Oscillateur amorti analytique (sous-amorti pour damping 8–13 /
    stiffness 160–220 / mass 1 des templates) : l'overshoot > 1 est
    conservé, c'est la signature motion Quantum. Avant le délai : 0.
    Un moteur à keyframes (Effets) échantillonne cette courbe au lieu
    d'un easing linéaire/Bezier approximatif.
    """
    for name, value in (("damping", damping), ("stiffness", stiffness),
                        ("mass", mass)):
        if not _is_number(value) or value <= 0:
            raise TemplateContractError(f"{name} must be a positive number")
    if fps not in FPS_SUPPORTED:
        raise TemplateContractError(f"unsupported fps: {fps!r}")
    if not _is_number(frame) or not _is_number(delay_frames) \
            or frame < 0 or delay_frames < 0:
        raise TemplateContractError("frame/delay_frames must be >= 0")
    # delay_frames est exprimé à la référence 30 fps des JSON.
    elapsed = frame / fps - delay_frames / REFERENCE_FPS
    if elapsed <= 0:
        return 0.0
    omega = math.sqrt(stiffness / mass)
    zeta = damping / (2.0 * math.sqrt(stiffness * mass))
    if zeta >= 1.0:  # sur-amorti : pas d'oscillation, formule réelle
        root = omega * math.sqrt(zeta * zeta - 1.0)
        return 1.0 - math.exp(-zeta * omega * elapsed) * (
            math.cosh(root * elapsed)
            + (zeta * omega / root) * math.sinh(root * elapsed))
    damped = omega * math.sqrt(1.0 - zeta * zeta)
    return 1.0 - math.exp(-zeta * omega * elapsed) * (
        math.cos(damped * elapsed)
        + (zeta / math.sqrt(1.0 - zeta * zeta)) * math.sin(damped * elapsed))
