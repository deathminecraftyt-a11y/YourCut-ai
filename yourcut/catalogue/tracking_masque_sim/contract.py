"""Contrat simulé « tracking / masque IA » — logique pure, aucun moteur.

But : définir ce qu'une IA doit déclarer, et ce qui doit être refusé,
avant qu'un suivi de sujet ou un masque IA (piste SAM 2, Apache-2.0,
à vérifier côté moteur) ne soit appliqué à un clip YourCut. Aucun
modèle n'est téléchargé, chargé ni exécuté ici ; aucun pixel, aucun
chemin de fichier et aucune donnée personnelle ne traversent le
contrat (clip et consentement référencés par hash SHA-256).

Règles fail-closed :
- points d'amorce (prompts), points suivis et polygones de masque
  bornés en nombre (par frame ET au total) et en coordonnées
  normalisées [0, 1] ; temps en millisecondes entières, strictement
  croissants pour les frames, non décroissants pour les prompts,
  toujours dans la durée déclarée du clip ;
- confiance déclarée par frame et par point suivi, dans [0, 1] :
  « safe » exige >= 0,75, « uncertain » exige >= 0,40, en dessous le
  statut doit être « lost » (masque null, aucun point). Présenter une
  confiance faible comme sûre — par frame, par point ou en statut
  global revendiqué — est refusé, jamais corrigé en silence ;
- modèle épinglé obligatoire : identifiant, version exacte (jamais
  « latest », « main », plage ou joker), hash SHA-256 des poids,
  licences du code ET des poids dans une liste fermée, vérification
  de licence affirmée, attribution. Un modèle non épinglé est refusé ;
- aperçu obligatoire avant application : le plan produit est toujours
  « preview_required » avec apply_allowed=False. L'aperçu doit couvrir
  la première frame, la dernière et la frame de plus faible confiance,
  montrer le masque ET la confiance. L'application n'est autorisée
  que par confirm_tracking_mask_preview, qui revalide la demande,
  exige l'empreinte exacte du plan, la preuve que toutes les frames
  d'aperçu ont été vues et une décision d'approbation explicite ;
- consentement obligatoire dès qu'un visage est signalé, au niveau du
  sujet OU d'une frame (un visage de frame ne peut pas être masqué par
  un contains_face=False au niveau sujet) : consentement accordé,
  périmètre exact « tracking_mask », référence par hash uniquement ;
- toute valeur NaN/Inf, booléenne là où un nombre est attendu, hors
  bornes, clé inconnue ou manquante (schéma fermé) = refus de toute
  la demande, avec code stable.

Voir docs/catalogue/tracking-masque-sim.md pour les limites exactes.
"""

from __future__ import annotations

import hashlib
import json
import math
import re

SCHEMA = "yourcut.tracking-mask/1"
CONFIRMATION_SCHEMA = "yourcut.tracking-mask-confirmation/1"

MAX_DURATION_MS = 3_600_000          # 1 h de clip déclaré au plus
MAX_FRAMES = 900
MAX_PROMPT_POINTS = 32
MAX_MASK_POINTS_PER_FRAME = 128
MAX_TOTAL_MASK_POINTS = 8192
MAX_TRACKED_POINTS_PER_FRAME = 32
MAX_TOTAL_TRACKED_POINTS = 8192
MAX_PREVIEW_FRAMES = 24
MIN_MASK_AREA = 1e-8                 # fraction du cadre, anti-dégénéré

SAFE_CONFIDENCE_MIN = 0.75
UNCERTAIN_CONFIDENCE_MIN = 0.40

STATUSES = ("safe", "uncertain", "lost")
_STATUS_RANK = {"lost": 0, "uncertain": 1, "safe": 2}
PROMPT_LABELS = ("positive", "negative")
PREVIEW_OVERLAYS = ("mask_outline", "mask_fill", "mask_outline_and_points")
CONSENT_SCOPE = "tracking_mask"

# Licences acceptées pour le code ET pour les poids (deux champs
# distincts : la licence du code ne dit rien de celle des poids).
MODEL_LICENCES = ("Apache-2.0", "MIT", "BSD-3-Clause", "CC0-1.0")

_HASH_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
# Version épinglée : numérique exacte (2.1, v2.1.0, 1.0-rc1), aucun
# joker ni opérateur de plage, segments après point numériques
# seulement (« 2.x » et « sam2 » refusés). « latest »/« main » refusés
# explicitement en plus, par défense en profondeur.
_VERSION_RE = re.compile(r"^v?\d+(\.\d+)*([-+][A-Za-z0-9][A-Za-z0-9.-]*)?$")
_UNPINNED_VERSIONS = {"latest", "main", "master", "head", "stable",
                      "current", "dev", "nightly"}

_REQUEST_KEYS = {"schema", "clip_sha256", "duration_ms", "subject",
                 "model", "prompts", "frames", "preview", "consent",
                 "claimed_overall_status"}
_REQUEST_REQUIRED = _REQUEST_KEYS - {"consent", "claimed_overall_status"}
_SUBJECT_KEYS = {"subject_id", "contains_face"}
_MODEL_KEYS = {"model_id", "version", "weights_sha256", "code_licence",
               "weights_licence", "licence_verified", "attribution"}
_PROMPT_KEYS = {"t_ms", "x", "y", "label"}
_FRAME_KEYS = {"t_ms", "confidence", "status", "mask", "points",
               "face_flagged"}
_POINT_KEYS = {"point_id", "x", "y", "confidence"}
_PREVIEW_KEYS = {"required", "frame_times_ms", "overlay", "show_mask",
                 "show_confidence"}
_CONSENT_KEYS = {"granted", "scope", "consent_ref_sha256",
                 "covers_face_tracking"}
_CONFIRMATION_KEYS = {"schema", "plan_fingerprint", "preview_seen",
                      "preview_frame_times_ms", "decision",
                      "reviewer_ref"}


class TrackingMaskContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise TrackingMaskContractError(code, message)


def _round(value, digits=6):
    result = round(float(value), digits)
    return 0.0 if result == 0 else result  # normalise -0.0


def _check_keys(obj, allowed, required, what):
    if not isinstance(obj, dict):
        _refuse("request_invalid", f"{what}: objet attendu")
    unknown = set(obj) - allowed
    if unknown:
        _refuse("unknown_keys",
                f"{what}: clés inconnues {sorted(unknown, key=repr)}")
    missing = required - set(obj)
    if missing:
        _refuse("missing_keys",
                f"{what}: clés manquantes {sorted(missing, key=repr)}")


def _finite_number(value, code, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _refuse(code, f"{what}: nombre attendu, reçu {type(value).__name__}")
    try:
        number = float(value)
    except (OverflowError, ValueError):
        _refuse(code, f"{what}: valeur non représentable")
    if not math.isfinite(number):
        _refuse("nan_or_inf", f"{what}: NaN/Inf refusé")
    return 0.0 if number == 0 else number


def _unit(value, code, what):
    number = _finite_number(value, code, what)
    if not 0.0 <= number <= 1.0:
        _refuse("coordinate_out_of_bounds", f"{what}: {number} hors [0, 1]")
    return number


def _confidence(value, what):
    number = _finite_number(value, "confidence_invalid", what)
    if not 0.0 <= number <= 1.0:
        _refuse("confidence_invalid", f"{what}: {number} hors [0, 1]")
    return number


def _time_ms(value, duration_ms, what):
    if isinstance(value, bool) or not isinstance(value, int):
        _refuse("time_invalid", f"{what}: entier ms attendu")
    if not 0 <= value <= duration_ms:
        _refuse("time_out_of_bounds",
                f"{what}: {value} hors [0, {duration_ms}]")
    return value


def _strict_bool(value, code, what):
    if not isinstance(value, bool):
        _refuse(code, f"{what}: booléen strict attendu")
    return value


def _bounded_text(value, code, what, max_len=200):
    if (not isinstance(value, str) or not value.strip()
            or len(value) > max_len
            or any(ord(c) < 32 for c in value)):
        _refuse(code, f"{what}: texte borné non vide attendu")
    return value.strip()


def _hash(value, code, what):
    if not isinstance(value, str) or not _HASH_RE.match(value):
        _refuse(code, f"{what}: 64 hexadécimaux SHA-256 attendus")
    return value.lower()


def _validate_model(model):
    _check_keys(model, _MODEL_KEYS, _MODEL_KEYS, "model")
    model_id = model["model_id"]
    if not isinstance(model_id, str) or not _SLUG_RE.match(model_id):
        _refuse("model_unpinned", "model.model_id: identifiant borné attendu")
    version = model["version"]
    if (not isinstance(version, str) or len(version) > 64
            or not _VERSION_RE.match(version)
            or version.lower() in _UNPINNED_VERSIONS):
        _refuse("model_unpinned",
                f"model.version non épinglée: {version!r} "
                "(version exacte chiffrée exigée, jamais latest/main/plage)")
    weights_sha256 = _hash(model["weights_sha256"], "model_unpinned",
                           "model.weights_sha256")
    for field in ("code_licence", "weights_licence"):
        if model[field] not in MODEL_LICENCES:
            _refuse("model_unlicensed",
                    f"model.{field} inconnue/non acceptée: {model[field]!r}")
    if model["licence_verified"] is not True:
        _refuse("model_unlicensed",
                "model: licence non vérifiée (licence_verified != true)")
    attribution = model["attribution"]
    if attribution is not None:
        attribution = _bounded_text(attribution, "model_unlicensed",
                                    "model.attribution")
    if (model["code_licence"] != "CC0-1.0"
            or model["weights_licence"] != "CC0-1.0") and not attribution:
        _refuse("model_unlicensed",
                "model.attribution: obligatoire hors CC0-1.0 (code et poids)")
    return {"model_id": model_id, "version": version,
            "weights_sha256": weights_sha256,
            "code_licence": model["code_licence"],
            "weights_licence": model["weights_licence"],
            "licence_verified": True, "attribution": attribution}


def _validate_prompts(prompts, duration_ms):
    if not isinstance(prompts, (list, tuple)) or not prompts:
        _refuse("prompts_invalid", "prompts: au moins un point d'amorce")
    if len(prompts) > MAX_PROMPT_POINTS:
        _refuse("too_many_points",
                f"prompts: {len(prompts)} > {MAX_PROMPT_POINTS}")
    clean, previous_t, positives = [], None, 0
    for i, prompt in enumerate(prompts):
        _check_keys(prompt, _PROMPT_KEYS, _PROMPT_KEYS, f"prompts[{i}]")
        t_ms = _time_ms(prompt["t_ms"], duration_ms, f"prompts[{i}].t_ms")
        if previous_t is not None and t_ms < previous_t:
            _refuse("time_not_monotone",
                    f"prompts[{i}].t_ms {t_ms} < {previous_t}")
        previous_t = t_ms
        if prompt["label"] not in PROMPT_LABELS:
            _refuse("prompts_invalid",
                    f"prompts[{i}].label doit être dans {PROMPT_LABELS}")
        positives += prompt["label"] == "positive"
        clean.append({"t_ms": t_ms,
                      "x": _unit(prompt["x"], "prompts_invalid",
                                 f"prompts[{i}].x"),
                      "y": _unit(prompt["y"], "prompts_invalid",
                                 f"prompts[{i}].y"),
                      "label": prompt["label"]})
    if positives == 0:
        _refuse("prompts_invalid",
                "prompts: au moins un point positif exigé")
    return clean


def _segments_cross(a, b, c, d):
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    def on_segment(p, q, r):  # q colinéaire entre p et r
        return (min(p[0], r[0]) <= q[0] <= max(p[0], r[0])
                and min(p[1], r[1]) <= q[1] <= max(p[1], r[1]))

    o1, o2, o3, o4 = (orient(a, b, c), orient(a, b, d),
                      orient(c, d, a), orient(c, d, b))
    if ((o1 > 0) != (o2 > 0) and o1 and o2
            and (o3 > 0) != (o4 > 0) and o3 and o4):
        return True
    return ((o1 == 0 and on_segment(a, c, b))
            or (o2 == 0 and on_segment(a, d, b))
            or (o3 == 0 and on_segment(c, a, d))
            or (o4 == 0 and on_segment(c, b, d)))


def _validate_mask(mask, what):
    """Polygone normalisé fermé implicitement (dernier != premier)."""
    if not isinstance(mask, (list, tuple)):
        _refuse("mask_invalid", f"{what}: polygone ou null attendu")
    if not 3 <= len(mask) <= MAX_MASK_POINTS_PER_FRAME:
        _refuse("mask_invalid",
                f"{what}: 3..{MAX_MASK_POINTS_PER_FRAME} sommets attendus, "
                f"reçu {len(mask)}")
    points = []
    for j, vertex in enumerate(mask):
        if not isinstance(vertex, (list, tuple)) or len(vertex) != 2:
            _refuse("mask_invalid", f"{what}[{j}]: paire [x, y] attendue")
        points.append((_unit(vertex[0], "mask_invalid", f"{what}[{j}].x"),
                       _unit(vertex[1], "mask_invalid", f"{what}[{j}].y")))
    for j, point in enumerate(points):
        if point == points[(j + 1) % len(points)]:
            _refuse("mask_invalid",
                    f"{what}: sommet dupliqué consécutif (fermeture "
                    "implicite, ne pas répéter le premier sommet)")
    # Auto-intersection AVANT l'aire : l'aire signée d'un nœud papillon
    # s'annule et serait sinon rapportée « dégénérée » à tort.
    n = len(points)
    for i in range(n):
        a, b = points[i], points[(i + 1) % n]
        for k in range(i + 1, n):
            if k == i + 1 or (i == 0 and k == n - 1):
                continue  # segments adjacents : sommet commun légitime
            if _segments_cross(a, b, points[k], points[(k + 1) % n]):
                _refuse("mask_self_intersecting",
                        f"{what}: polygone auto-intersectant")
    area2 = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2)
                in zip(points, points[1:] + points[:1]))
    if abs(area2) / 2.0 < MIN_MASK_AREA:
        _refuse("mask_degenerate", f"{what}: aire quasi nulle")
    return {"points": [[x, y] for x, y in points],
            "area_fraction": _round(abs(area2) / 2.0),
            "bbox": [_round(min(p[0] for p in points)),
                     _round(min(p[1] for p in points)),
                     _round(max(p[0] for p in points)),
                     _round(max(p[1] for p in points))]}


def _validate_points(points, frame_status, what):
    if not isinstance(points, (list, tuple)):
        _refuse("points_invalid", f"{what}: liste attendue")
    if len(points) > MAX_TRACKED_POINTS_PER_FRAME:
        _refuse("too_many_points",
                f"{what}: {len(points)} > {MAX_TRACKED_POINTS_PER_FRAME}")
    clean, seen = [], set()
    for j, point in enumerate(points):
        _check_keys(point, _POINT_KEYS, _POINT_KEYS, f"{what}[{j}]")
        point_id = point["point_id"]
        if not isinstance(point_id, str) or not _SLUG_RE.match(point_id):
            _refuse("points_invalid", f"{what}[{j}].point_id borné attendu")
        if point_id in seen:
            _refuse("points_invalid", f"{what}: point_id dupliqué {point_id}")
        seen.add(point_id)
        confidence = _confidence(point["confidence"],
                                 f"{what}[{j}].confidence")
        if confidence < UNCERTAIN_CONFIDENCE_MIN:
            _refuse("low_confidence_presented_safe",
                    f"{what}[{j}]: confiance {confidence} < "
                    f"{UNCERTAIN_CONFIDENCE_MIN}, point à omettre ou "
                    "frame à déclarer lost")
        if frame_status == "safe" and confidence < SAFE_CONFIDENCE_MIN:
            _refuse("low_confidence_presented_safe",
                    f"{what}[{j}]: confiance {confidence} < "
                    f"{SAFE_CONFIDENCE_MIN} dans une frame présentée safe")
        clean.append({"point_id": point_id,
                      "x": _unit(point["x"], "points_invalid",
                                 f"{what}[{j}].x"),
                      "y": _unit(point["y"], "points_invalid",
                                 f"{what}[{j}].y"),
                      "confidence": confidence})
    return clean


def _validate_frames(frames, duration_ms):
    if not isinstance(frames, (list, tuple)) or not frames:
        _refuse("frames_invalid", "frames: au moins une frame")
    if len(frames) > MAX_FRAMES:
        _refuse("too_many_frames", f"frames: {len(frames)} > {MAX_FRAMES}")
    clean, previous_t = [], None
    total_mask_points = total_tracked_points = 0
    for i, frame in enumerate(frames):
        _check_keys(frame, _FRAME_KEYS, _FRAME_KEYS, f"frames[{i}]")
        t_ms = _time_ms(frame["t_ms"], duration_ms, f"frames[{i}].t_ms")
        if previous_t is not None and t_ms <= previous_t:
            _refuse("time_not_monotone",
                    f"frames[{i}].t_ms {t_ms} <= {previous_t} "
                    "(strictement croissant exigé)")
        previous_t = t_ms
        status = frame["status"]
        if status not in STATUSES:
            _refuse("status_invalid",
                    f"frames[{i}].status doit être dans {STATUSES}")
        confidence = _confidence(frame["confidence"],
                                 f"frames[{i}].confidence")
        if status == "safe" and confidence < SAFE_CONFIDENCE_MIN:
            _refuse("low_confidence_presented_safe",
                    f"frames[{i}]: confiance {confidence} < "
                    f"{SAFE_CONFIDENCE_MIN} présentée safe")
        if status == "uncertain" and confidence < UNCERTAIN_CONFIDENCE_MIN:
            _refuse("low_confidence_presented_safe",
                    f"frames[{i}]: confiance {confidence} < "
                    f"{UNCERTAIN_CONFIDENCE_MIN} présentée uncertain, "
                    "déclarer lost")
        if status == "lost" and confidence >= UNCERTAIN_CONFIDENCE_MIN:
            _refuse("status_inconsistent",
                    f"frames[{i}]: lost avec confiance {confidence} >= "
                    f"{UNCERTAIN_CONFIDENCE_MIN}")
        face_flagged = _strict_bool(frame["face_flagged"], "frames_invalid",
                                    f"frames[{i}].face_flagged")
        if status == "lost":
            if (frame["mask"] is not None
                    or not isinstance(frame["points"], (list, tuple))
                    or frame["points"]):
                _refuse("status_inconsistent",
                        f"frames[{i}]: lost exige mask=null et points=[]")
            mask, points = None, []
        else:
            if frame["mask"] is None:
                _refuse("mask_invalid",
                        f"frames[{i}]: masque obligatoire hors lost")
            mask = _validate_mask(frame["mask"], f"frames[{i}].mask")
            points = _validate_points(frame["points"], status,
                                      f"frames[{i}].points")
        total_mask_points += len(mask["points"]) if mask else 0
        total_tracked_points += len(points)
        if total_mask_points > MAX_TOTAL_MASK_POINTS:
            _refuse("too_many_points",
                    f"masques: total > {MAX_TOTAL_MASK_POINTS} sommets")
        if total_tracked_points > MAX_TOTAL_TRACKED_POINTS:
            _refuse("too_many_points",
                    f"points suivis: total > {MAX_TOTAL_TRACKED_POINTS}")
        clean.append({"t_ms": t_ms, "confidence": confidence,
                      "status": status, "mask": mask, "points": points,
                      "face_flagged": face_flagged})
    return clean


def _validate_preview(preview, frames, duration_ms):
    if preview is None:
        _refuse("preview_required",
                "preview: aperçu obligatoire avant application")
    _check_keys(preview, _PREVIEW_KEYS, _PREVIEW_KEYS, "preview")
    if preview["required"] is not True:
        _refuse("preview_required", "preview.required doit valoir true")
    if preview["show_mask"] is not True:
        _refuse("preview_required", "preview.show_mask doit valoir true")
    if preview["show_confidence"] is not True:
        _refuse("preview_required",
                "preview.show_confidence doit valoir true "
                "(la confiance faible doit être visible)")
    if preview["overlay"] not in PREVIEW_OVERLAYS:
        _refuse("preview_invalid",
                f"preview.overlay doit être dans {PREVIEW_OVERLAYS}")
    times = preview["frame_times_ms"]
    if not isinstance(times, (list, tuple)) or not times:
        _refuse("preview_required", "preview.frame_times_ms non vide exigé")
    if len(times) > MAX_PREVIEW_FRAMES:
        _refuse("preview_invalid",
                f"preview: {len(times)} > {MAX_PREVIEW_FRAMES} frames")
    clean, previous_t = [], None
    for i, value in enumerate(times):
        t_ms = _time_ms(value, duration_ms, f"preview.frame_times_ms[{i}]")
        if previous_t is not None and t_ms <= previous_t:
            _refuse("time_not_monotone",
                    "preview.frame_times_ms strictement croissant exigé")
        previous_t = t_ms
        clean.append(t_ms)
    frame_times = {f["t_ms"] for f in frames}
    if not set(clean) <= frame_times:
        _refuse("preview_invalid",
                "preview: chaque temps doit être celui d'une frame déclarée")
    worst = min(frames, key=lambda f: f["confidence"])
    mandatory = {frames[0]["t_ms"], frames[-1]["t_ms"], worst["t_ms"]}
    if not mandatory <= set(clean):
        _refuse("preview_incomplete",
                "preview: doit couvrir première frame, dernière frame et "
                f"frame de plus faible confiance ({worst['t_ms']} ms)")
    return {"required": True, "frame_times_ms": clean,
            "overlay": preview["overlay"], "show_mask": True,
            "show_confidence": True,
            "worst_frame_t_ms": worst["t_ms"]}


def _validate_consent(consent, face_flagged):
    if not face_flagged:
        if consent is None:
            return None
        # Consentement fourni sans visage : validé quand même (forme),
        # jamais ignoré en silence s'il est mal formé.
    elif consent is None:
        _refuse("face_consent_required",
                "visage signalé: consentement obligatoire")
    _check_keys(consent, _CONSENT_KEYS, _CONSENT_KEYS, "consent")
    if consent["granted"] is not True:
        _refuse("face_consent_required", "consent.granted doit valoir true")
    if consent["covers_face_tracking"] is not True:
        _refuse("face_consent_required",
                "consent.covers_face_tracking doit valoir true")
    if consent["scope"] != CONSENT_SCOPE:
        _refuse("face_consent_required",
                f"consent.scope doit valoir {CONSENT_SCOPE!r}")
    return {"granted": True, "scope": CONSENT_SCOPE,
            "consent_ref_sha256": _hash(consent["consent_ref_sha256"],
                                         "face_consent_required",
                                         "consent.consent_ref_sha256"),
            "covers_face_tracking": True}


def _validate_request(request):
    _check_keys(request, _REQUEST_KEYS, _REQUEST_REQUIRED, "demande")
    if request["schema"] != SCHEMA:
        _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")
    clip_sha256 = _hash(request["clip_sha256"], "clip_invalid",
                        "clip_sha256")
    duration_ms = request["duration_ms"]
    if (isinstance(duration_ms, bool) or not isinstance(duration_ms, int)
            or not 1 <= duration_ms <= MAX_DURATION_MS):
        _refuse("duration_invalid",
                f"duration_ms: entier dans [1, {MAX_DURATION_MS}]")
    subject = request["subject"]
    _check_keys(subject, _SUBJECT_KEYS, _SUBJECT_KEYS, "subject")
    subject_id = subject["subject_id"]
    if not isinstance(subject_id, str) or not _SLUG_RE.match(subject_id):
        _refuse("subject_invalid", "subject.subject_id borné attendu")
    contains_face = _strict_bool(subject["contains_face"],
                                 "subject_invalid", "subject.contains_face")
    frames = _validate_frames(request["frames"], duration_ms)
    face_flagged = contains_face or any(f["face_flagged"] for f in frames)
    claimed = request.get("claimed_overall_status")
    if claimed is not None and claimed not in STATUSES:
        _refuse("status_invalid",
                f"claimed_overall_status doit être dans {STATUSES}")
    derived = min((f["status"] for f in frames),
                  key=lambda s: _STATUS_RANK[s])
    if claimed is not None and _STATUS_RANK[claimed] > _STATUS_RANK[derived]:
        _refuse("low_confidence_presented_safe",
                f"statut global revendiqué {claimed!r} alors que le pire "
                f"statut de frame est {derived!r}")
    return {
        "schema": SCHEMA, "clip_sha256": clip_sha256,
        "duration_ms": duration_ms,
        "subject": {"subject_id": subject_id,
                    "contains_face": contains_face},
        "face_flagged": face_flagged,
        "model": _validate_model(request["model"]),
        "prompts": _validate_prompts(request["prompts"], duration_ms),
        "frames": frames,
        "preview": _validate_preview(request["preview"], frames,
                                     duration_ms),
        "consent": _validate_consent(request.get("consent"), face_flagged),
        "claimed_overall_status": claimed,
        "derived_overall_status": derived,
    }


def _fingerprint(valid):
    canonical = json.dumps(valid, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _review_times(frames):
    """Frames à revoir : statut non safe ou saut spatial brutal."""
    times = {f["t_ms"] for f in frames if f["status"] != "safe"}
    for previous, current in zip(frames, frames[1:]):
        if previous["mask"] and current["mask"]:
            pb, cb = previous["mask"]["bbox"], current["mask"]["bbox"]
            jump = math.hypot((cb[0] + cb[2] - pb[0] - pb[2]) / 2.0,
                              (cb[1] + cb[3] - pb[1] - pb[3]) / 2.0)
            if jump > 0.5:
                times.add(current["t_ms"])
    return sorted(times)


def build_tracking_mask_plan(request):
    """Valide la demande et produit un plan en attente d'aperçu.

    Le plan n'autorise jamais l'application à lui seul :
    status="preview_required", apply_allowed=False, toujours.
    """
    valid = _validate_request(request)
    frames = valid["frames"]
    counts = {status: sum(f["status"] == status for f in frames)
              for status in STATUSES}
    confidences = [f["confidence"] for f in frames]
    # Saut spatial brutal entre frames masquées consécutives : perte ou
    # échange d'identité possible malgré une confiance élevée déclarée.
    # Revue obligatoire, pas refus (un cut peut l'expliquer).
    review_times = _review_times(frames)
    non_safe_times = {f["t_ms"] for f in frames if f["status"] != "safe"}
    warnings = []
    if set(review_times) - non_safe_times:
        warnings.append("large_mask_jump_between_frames")
    if counts["uncertain"]:
        warnings.append("uncertain_frames_present")
    if counts["lost"]:
        warnings.append("lost_frames_present")
    if valid["face_flagged"]:
        warnings.append("face_flagged_consent_asserted")
    return {
        "schema": SCHEMA,
        "status": "preview_required",
        "apply_allowed": False,
        "plan_fingerprint": _fingerprint(valid),
        "clip_sha256": valid["clip_sha256"],
        "duration_ms": valid["duration_ms"],
        "subject": valid["subject"],
        "face_flagged": valid["face_flagged"],
        "consent_asserted": valid["consent"] is not None,
        "model": valid["model"],
        "prompt_count": len(valid["prompts"]),
        "frame_count": len(frames),
        "time_range_ms": [frames[0]["t_ms"], frames[-1]["t_ms"]],
        "derived_overall_status": valid["derived_overall_status"],
        "confidence": {
            "min": _round(min(confidences)),
            "mean": _round(sum(confidences) / len(confidences)),
            "safe_min_threshold": SAFE_CONFIDENCE_MIN,
            "uncertain_min_threshold": UNCERTAIN_CONFIDENCE_MIN,
            "counts": counts,
            "safe_fraction": _round(counts["safe"] / len(frames)),
        },
        "mask_point_total": sum(len(f["mask"]["points"])
                                for f in frames if f["mask"]),
        "tracked_point_total": sum(len(f["points"]) for f in frames),
        "preview": valid["preview"],
        "review_required": bool(review_times),
        "review_frame_times_ms": review_times,
        "warnings": warnings,
    }


def confirm_tracking_mask_preview(request, confirmation):
    """Autorise l'application après aperçu vu et approuvé.

    Revalide entièrement la demande (un plan forgé ne suffit pas),
    exige l'empreinte exacte du plan, preview_seen=true, la liste
    exacte des frames d'aperçu vues et decision="approve".
    decision="reject" produit un refus propre, pas une erreur.
    """
    valid = _validate_request(request)
    _check_keys(confirmation, _CONFIRMATION_KEYS, _CONFIRMATION_KEYS,
                "confirmation")
    if confirmation["schema"] != CONFIRMATION_SCHEMA:
        _refuse("schema_invalid",
                f"confirmation.schema doit valoir {CONFIRMATION_SCHEMA!r}")
    fingerprint = _fingerprint(valid)
    claimed = confirmation["plan_fingerprint"]
    if not isinstance(claimed, str) or claimed.lower() != fingerprint:
        _refuse("preview_fingerprint_mismatch",
                "confirmation: empreinte différente du plan revalidé "
                "(demande modifiée après aperçu ?)")
    if confirmation["preview_seen"] is not True:
        _refuse("preview_required",
                "confirmation.preview_seen doit valoir true")
    seen = confirmation["preview_frame_times_ms"]
    if (not isinstance(seen, (list, tuple))
            or any(isinstance(t, bool) or not isinstance(t, int)
                   for t in seen)
            or list(seen) != valid["preview"]["frame_times_ms"]):
        _refuse("preview_incomplete",
                "confirmation: toutes les frames d'aperçu du plan "
                "doivent avoir été vues, dans l'ordre")
    reviewer_ref = _bounded_text(confirmation["reviewer_ref"],
                                 "confirmation_invalid",
                                 "confirmation.reviewer_ref", max_len=64)
    decision = confirmation["decision"]
    if decision not in ("approve", "reject"):
        _refuse("confirmation_invalid",
                "confirmation.decision doit être approve ou reject")
    approved = decision == "approve"
    return {
        "schema": CONFIRMATION_SCHEMA,
        "status": "approved_for_apply" if approved else "rejected",
        "apply_allowed": approved,
        "plan_fingerprint": fingerprint,
        "derived_overall_status": valid["derived_overall_status"],
        "review_required": bool(_review_times(valid["frames"])),
        "face_flagged": valid["face_flagged"],
        "reviewer_ref": reviewer_ref,
    }
