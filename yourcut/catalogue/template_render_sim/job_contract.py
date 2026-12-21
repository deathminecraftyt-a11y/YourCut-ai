"""Contrat de job de rendu template Quantum — prototype pur (simulation).

Problème (docs/catalogue/synthese-p0-p1.md § Templates) : les 6 templates
Quantum de ``yourcut/templates/`` sont des JSON validés + un catalogue UI,
mais aucun moteur ne les consomme et aucun rendu n'est prouvé.
``p0_templates/contract.py`` fixe la demande de rendu bornée et la QA
frame. Ce module-ci simule la couche **job** au-dessus, toujours en
logique pure (aucun I/O, aucun moteur, aucune frame) :

- ``template_id`` + paramètres **typés et bornés** (texte/integer/number/
  boolean/enum) : hors bornes, mauvais type, inconnu ou requis absent =
  refus nommé. **Aucun clamp, aucune troncature, aucun strip silencieux** ;
  les défauts appliqués sont listés explicitement dans le job.
- **Idempotence** : même clé + mêmes paramètres normalisés = même job
  (``deduplicated=True``, aucun nouvel état) ; même clé + paramètres
  différents = conflit, job d'origine intact. Un refus de validation ne
  consomme pas la clé.
- **Aperçu obligatoire avant apply** : un job naît ``awaiting_preview`` ;
  ``apply`` y est refusé. L'aperçu doit porter l'empreinte exacte du job
  (un aperçu d'autres paramètres est refusé) et expire (TTL, horloge
  injectée ``now`` en secondes logiques).
- **Licence/attribution vérifiées** : descripteur de template à licence
  obligatoire ; les 6 templates Quantum originaux sont épinglés
  (``licence_note`` exacte des JSON, ``external_assets=False``) — un
  descripteur qui usurpe un id Quantum avec une licence modifiée est
  refusé. Usage commercial refusé si la licence l'interdit ; attribution
  requise = texte exact à acquitter à l'apply et embarqué au manifeste.
- **Template externe non signé = refus** : tout template d'origine non
  Quantum exige un signataire de confiance et une signature valide sur le
  descripteur canonique. Prototype : HMAC-SHA256 (clé partagée injectée
  par l'hôte) ; la production devra utiliser Ed25519 comme le contrat
  d'approbation P0 — non prouvé ici.

Non prouvé / hors périmètre : rendu EffectCraft réel, pont clip→comp,
persistance des jobs, concurrence réelle, signature Ed25519, résolution
des ``asset_id`` côté hôte. Voir docs/catalogue/template-render-sim.md.
"""
from __future__ import annotations

import copy
import hashlib
import hmac
import json
import math
import re
import threading

SCHEMA_JOB = "yourcut.template-render-job/1"
SCHEMA_DESCRIPTOR = "yourcut.template-descriptor/1"

PREVIEW_TTL_SECONDS = 900

_OPAQUE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_TEMPLATE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")

FORMATS = {
    "landscape_16_9": (1920, 1080),
    "portrait_9_16": (1080, 1920),
    "square_1_1": (1080, 1080),
}
FPS_SUPPORTED = (24, 25, 30, 60)

# Note de licence exacte des 6 JSON yourcut/templates/*.json (lue le
# 2026-12-21). Épinglée : toute déviation pour un id Quantum = refus.
QUANTUM_LICENCE_NOTE = (
    "Template original YourCut/Quantum : formes et typographie uniquement, "
    "aucun asset tiers, aucune image, aucun logo, aucune police embarquée."
)

# Miroir des 6 JSON : id -> (catégorie, durée @30fps, props).
# props : nom -> (required, max_chars, multiline). ``credits`` est
# multiline car son libellé JSON dit « une ligne par rôle » et son défaut
# contient un saut de ligne ; les autres props refusent tout contrôle.
_QUANTUM_TEMPLATES = {
    "title-royal-center": ("title", {"default": 105, "min": 75, "max": 120}, {
        "eyebrow": (False, 32, False), "title": (True, 48, False),
        "subtitle": (False, 72, False)}),
    "title-royal-chapter": ("title", {"default": 105, "min": 75, "max": 120}, {
        "chapter": (True, 6, False), "title": (True, 48, False),
        "subtitle": (False, 72, False)}),
    "lower-third-royal-glass": ("lower-third",
                                {"default": 120, "min": 90, "max": 150}, {
        "name": (True, 40, False), "role": (False, 56, False)}),
    "lower-third-royal-pill": ("lower-third",
                               {"default": 105, "min": 75, "max": 135}, {
        "name": (True, 32, False), "role": (False, 44, False)}),
    "outro-royal-cta": ("outro", {"default": 150, "min": 105, "max": 150}, {
        "title": (True, 48, False), "cta": (True, 28, False),
        "subtitle": (False, 56, False)}),
    "outro-royal-credits": ("outro", {"default": 150, "min": 105, "max": 150}, {
        "brand": (True, 40, False), "credits": (False, 120, True),
        "subtitle": (False, 40, False)}),
}

_PARAM_TYPES = ("text", "integer", "number", "boolean", "enum")
_DESCRIPTOR_KEYS = {
    "schema", "id", "version", "category", "origin", "external_assets",
    "licence", "params", "duration_frames_at_30fps", "signer_id",
    "signature",
}
_LICENCE_KEYS = {"licence_id", "licence_note", "attribution_text",
                 "commercial_use"}
_PARAM_SPEC_KEYS = {
    "name", "type", "required", "default", "max_chars", "multiline",
    "max_lines", "min", "max", "choices",
}
# Paramètres de rendu standard, ajoutés à chaque template (bornes des JSON).
_STANDARD_PARAMS = ("format_id", "fps", "duration_frames_at_30fps",
                    "reduced_motion")


class TemplateRenderError(ValueError):
    """Refus nommé du contrat ; ``code`` est stable et testable."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise TemplateRenderError(code, message)


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _fingerprint(obj):
    return hashlib.sha256(_canonical(obj)).hexdigest()


def sign_descriptor(descriptor, key):
    """Signature prototype HMAC-SHA256 du descripteur sans ``signature``.

    Outil d'hôte/test uniquement ; la production doit signer en Ed25519.
    """
    if not isinstance(key, (bytes, bytearray)) or not key:
        _refuse("bad_signer_key", "clé de signature absente ou non-bytes")
    payload = {k: v for k, v in descriptor.items() if k != "signature"}
    return hmac.new(bytes(key), _canonical(payload),
                    hashlib.sha256).hexdigest()


def _validate_param_spec(spec, template_id):
    if not isinstance(spec, dict) or set(spec) - _PARAM_SPEC_KEYS:
        _refuse("bad_param_spec",
                f"{template_id}: spec de paramètre invalide ou clé inconnue")
    name, ptype = spec.get("name"), spec.get("type")
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", name):
        _refuse("bad_param_spec", f"{template_id}: nom de paramètre invalide")
    if ptype not in _PARAM_TYPES:
        _refuse("bad_param_spec", f"{template_id}.{name}: type {ptype!r} inconnu")
    if name in _STANDARD_PARAMS:
        _refuse("bad_param_spec",
                f"{template_id}.{name}: nom réservé aux paramètres de rendu")
    if not isinstance(spec.get("required"), bool):
        _refuse("bad_param_spec", f"{template_id}.{name}: required doit être bool")
    relevant = {"name", "type", "required", "default"} | {
        "text": {"max_chars", "multiline", "max_lines"},
        "integer": {"min", "max"}, "number": {"min", "max"},
        "boolean": set(), "enum": {"choices"},
    }[ptype]
    if set(spec) - relevant:
        _refuse("bad_param_spec",
                f"{template_id}.{name}: clés hors type {ptype}: "
                f"{sorted(set(spec) - relevant)}")
    if ptype == "text":
        if not _is_int(spec.get("max_chars")) \
                or not 0 < spec["max_chars"] <= 10000:
            _refuse("bad_param_spec",
                    f"{template_id}.{name}: max_chars entier > 0 requis")
        for flag in ("multiline",):
            if flag in spec and not isinstance(spec[flag], bool):
                _refuse("bad_param_spec", f"{template_id}.{name}: {flag} bool requis")
        if "max_lines" in spec and (not _is_int(spec["max_lines"])
                                    or spec["max_lines"] <= 0):
            _refuse("bad_param_spec", f"{template_id}.{name}: max_lines > 0 requis")
    elif ptype in ("integer", "number"):
        lo, hi = spec.get("min"), spec.get("max")
        ok = (_is_int(lo) and _is_int(hi)) if ptype == "integer" else \
            (_is_number(lo) and _is_number(hi))
        if not ok or lo > hi:
            _refuse("bad_param_spec",
                    f"{template_id}.{name}: bornes min<=max requises")
    elif ptype == "enum":
        choices = spec.get("choices")
        if (not isinstance(choices, list) or not choices
                or len(set(map(repr, choices))) != len(choices)
                or len(choices) > 64
            or not all(isinstance(c, str) and c for c in choices)):
            _refuse("bad_param_spec",
                    f"{template_id}.{name}: choices chaînes uniques non vides")
    if "default" in spec:
        # Le défaut doit lui-même passer la validation bornée ; un défaut
        # invalide est une spec invalide, pas une erreur d'appelant.
        try:
            _validate_value(spec, spec["default"], template_id)
        except TemplateRenderError as exc:
            _refuse("bad_param_spec",
                    f"{template_id}.{name}: défaut invalide ({exc})")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _validate_value(spec, value, template_id):
    """Valide une valeur contre sa spec ; retourne la valeur normalisée.

    Normalisation = identité, sauf number -> float (-0.0 -> 0.0) pour une
    empreinte stable. Jamais de clamp/troncature/strip.
    """
    name, ptype = spec["name"], spec["type"]
    where = f"{template_id}.{name}"
    if ptype == "text":
        if not isinstance(value, str):
            _refuse("param_type", f"{where}: texte requis, reçu {type(value).__name__}")
        if spec["required"] and not value.strip():
            _refuse("param_missing", f"{where}: texte requis vide")
        if len(value) > spec["max_chars"]:
            _refuse("param_too_long",
                    f"{where}: {len(value)} caractères > max {spec['max_chars']} "
                    "(refusé, pas tronqué)")
        multiline = spec.get("multiline", False)
        for ch in value:
            if ord(ch) == 0x7F or (ord(ch) < 0x20 and not (multiline and ch == "\n")):
                _refuse("param_type", f"{where}: caractère de contrôle refusé")
        if multiline and "max_lines" in spec \
                and value.count("\n") + 1 > spec["max_lines"]:
            _refuse("param_out_of_bounds",
                    f"{where}: plus de {spec['max_lines']} lignes (refusé)")
        return value
    if ptype == "boolean":
        if not isinstance(value, bool):
            _refuse("param_type", f"{where}: booléen requis, reçu {value!r}")
        return value
    if ptype == "integer":
        if not _is_int(value):
            _refuse("param_type", f"{where}: entier requis, reçu {value!r}")
        if not spec["min"] <= value <= spec["max"]:
            _refuse("param_out_of_bounds",
                    f"{where}: {value} hors [{spec['min']}, {spec['max']}] "
                    "(refusé, pas clampé)")
        return value
    if ptype == "number":
        if not _is_number(value):
            _refuse("param_type", f"{where}: nombre fini requis, reçu {value!r}")
        if not spec["min"] <= value <= spec["max"]:
            _refuse("param_out_of_bounds",
                    f"{where}: {value} hors [{spec['min']}, {spec['max']}] "
                    "(refusé, pas clampé)")
        return float(value) + 0.0  # -0.0 -> 0.0
    # enum
    if value not in spec["choices"]:
        _refuse("param_out_of_bounds",
                f"{where}: {value!r} hors {spec['choices']} (refusé)")
    return value


def quantum_descriptors():
    """Descripteurs des 6 templates Quantum, miroir des JSON existants."""
    out = []
    for tid, (category, duration, props) in _QUANTUM_TEMPLATES.items():
        out.append({
            "schema": SCHEMA_DESCRIPTOR,
            "id": tid,
            "version": "1.0.0",
            "category": category,
            "origin": "quantum_original",
            "external_assets": False,
            "licence": {
                "licence_id": "yourcut-quantum-original",
                "licence_note": QUANTUM_LICENCE_NOTE,
                "attribution_text": None,
                "commercial_use": True,
            },
            "params": [
                {"name": name, "type": "text", "required": req,
                 "max_chars": max_chars, "multiline": multiline}
                for name, (req, max_chars, multiline) in props.items()
            ],
            "duration_frames_at_30fps": duration,
        })
    return out


class TemplateRegistry:
    """Registre fermé de descripteurs vérifiés (licence + signature)."""

    def __init__(self, trusted_signers=None):
        # signer_id -> clé HMAC bytes (prototype ; Ed25519 en production)
        self._signers = dict(trusted_signers or {})
        self._templates = {}   # id -> descripteur vérifié (copie profonde)
        self._durations = {}   # id -> bornes durée @30fps

    def register_quantum_templates(self):
        for descriptor in quantum_descriptors():
            self.register(descriptor)
        return self

    def register(self, descriptor):
        if not isinstance(descriptor, dict):
            _refuse("bad_descriptor", "descripteur non-objet refusé")
        descriptor = copy.deepcopy(descriptor)
        duration = descriptor.get("duration_frames_at_30fps")
        if set(descriptor) - _DESCRIPTOR_KEYS:
            _refuse("bad_descriptor",
                    f"clés inconnues: {sorted(set(descriptor) - _DESCRIPTOR_KEYS)}")
        if descriptor.get("schema") != SCHEMA_DESCRIPTOR:
            _refuse("bad_descriptor", "schema de descripteur inconnu")
        tid = descriptor.get("id")
        if not isinstance(tid, str) or not _TEMPLATE_ID.fullmatch(tid):
            _refuse("bad_descriptor", f"template_id invalide: {tid!r}")
        if tid in self._templates:
            _refuse("duplicate_template", f"{tid}: déjà enregistré")
        if not isinstance(descriptor.get("version"), str) \
                or not descriptor["version"]:
            _refuse("bad_descriptor", f"{tid}: version requise")
        if not isinstance(descriptor.get("external_assets"), bool):
            _refuse("bad_descriptor", f"{tid}: external_assets bool requis")
        licence = descriptor.get("licence")
        if not isinstance(licence, dict) or set(licence) != _LICENCE_KEYS:
            _refuse("licence_missing",
                    f"{tid}: licence complète requise {sorted(_LICENCE_KEYS)}")
        if not isinstance(licence["licence_id"], str) or not licence["licence_id"]:
            _refuse("licence_missing", f"{tid}: licence_id requis")
        if not isinstance(licence["licence_note"], str) \
                or not licence["licence_note"].strip():
            _refuse("licence_missing", f"{tid}: licence_note requise")
        attribution = licence["attribution_text"]
        if attribution is not None and (not isinstance(attribution, str)
                                        or not attribution.strip()):
            _refuse("licence_missing",
                    f"{tid}: attribution_text vide refusée (None ou texte exact)")
        if not isinstance(licence["commercial_use"], bool):
            _refuse("licence_missing", f"{tid}: commercial_use bool requis")
        params = descriptor.get("params")
        if not isinstance(params, list) or len(params) > 64:
            _refuse("bad_descriptor", f"{tid}: params liste requise")
        names = [p.get("name") if isinstance(p, dict) else None for p in params]
        if len(set(names)) != len(names):
            _refuse("bad_param_spec", f"{tid}: paramètre en double")
        for spec in params:
            _validate_param_spec(spec, tid)
        if not isinstance(duration, dict) \
                or not all(_is_int(duration.get(k))
                           for k in ("default", "min", "max")) \
                or not 1 <= duration["min"] <= duration["default"] \
                <= duration["max"] <= 1800:
            _refuse("bad_descriptor",
                    f"{tid}: bornes de durée @30fps requises (min<=default<=max)")

        origin = descriptor.get("origin")
        if tid in _QUANTUM_TEMPLATES:
            self._check_quantum_pin(descriptor, duration)
        elif origin == "quantum_original":
            _refuse("licence_pin_mismatch",
                    f"{tid}: origine quantum_original réservée aux 6 ids épinglés")
        else:
            self._check_external_signature(descriptor)
        self._templates[tid] = descriptor
        self._durations[tid] = dict(duration)
        return tid

    def _check_quantum_pin(self, descriptor, duration):
        tid = descriptor["id"]
        category, want_duration, want_props = _QUANTUM_TEMPLATES[tid]
        licence = descriptor["licence"]
        pinned = (
            descriptor.get("origin") == "quantum_original"
            and descriptor.get("category") == category
            and descriptor.get("version") == "1.0.0"
            and descriptor.get("external_assets") is False
            and licence["licence_note"] == QUANTUM_LICENCE_NOTE
            and licence["attribution_text"] is None
            and "signer_id" not in descriptor
            and "signature" not in descriptor
            and duration == want_duration
            and {p["name"]: (p["required"], p["max_chars"],
                             p.get("multiline", False))
                 for p in descriptor["params"]} == want_props
            and all(p["type"] == "text" for p in descriptor["params"])
        )
        if not pinned:
            _refuse("licence_pin_mismatch",
                    f"{tid}: descripteur différent du template Quantum épinglé "
                    "(licence/props/durée/origine) — refusé")

    def _check_external_signature(self, descriptor):
        tid = descriptor["id"]
        signer_id = descriptor.get("signer_id")
        signature = descriptor.get("signature")
        if not signer_id or not signature:
            _refuse("unsigned_external",
                    f"{tid}: template externe non signé refusé")
        key = self._signers.get(signer_id)
        if key is None:
            _refuse("unknown_signer",
                    f"{tid}: signataire {signer_id!r} non approuvé")
        expected = sign_descriptor(descriptor, key)
        if not isinstance(signature, str) \
                or not hmac.compare_digest(signature, expected):
            _refuse("bad_signature",
                    f"{tid}: signature invalide (descripteur modifié après "
                    "signature ?)")

    def get(self, template_id):
        if template_id not in self._templates:
            _refuse("unknown_template", f"template inconnu: {template_id!r}")
        return copy.deepcopy(self._templates[template_id])

    def duration_bounds(self, template_id):
        if template_id not in self._durations:
            _refuse("unknown_template", f"template inconnu: {template_id!r}")
        return dict(self._durations[template_id])

    def ids(self):
        return sorted(self._templates)


def _effective_specs(registry, descriptor):
    duration = registry.duration_bounds(descriptor["id"])
    specs = {p["name"]: p for p in descriptor["params"]}
    specs["format_id"] = {"name": "format_id", "type": "enum",
                          "required": False, "choices": sorted(FORMATS),
                          "default": "landscape_16_9"}
    specs["fps"] = {"name": "fps", "type": "integer", "required": False,
                    "min": min(FPS_SUPPORTED), "max": max(FPS_SUPPORTED),
                    "default": 30}
    specs["duration_frames_at_30fps"] = {
        "name": "duration_frames_at_30fps", "type": "integer",
        "required": False, "min": duration["min"], "max": duration["max"],
        "default": duration["default"]}
    specs["reduced_motion"] = {"name": "reduced_motion", "type": "boolean",
                               "required": False, "default": False}
    return specs


def _normalize_params(registry, descriptor, params):
    if not isinstance(params, dict) \
            or not all(isinstance(k, str) for k in params):
        _refuse("param_type", "params objet à clés chaînes requis")
    specs = _effective_specs(registry, descriptor)
    unknown = sorted(set(params) - set(specs))
    if unknown:
        _refuse("param_unknown",
                f"{descriptor['id']}: paramètres inconnus {unknown} (refusés)")
    normalized, defaults_applied = {}, []
    for name, spec in specs.items():
        if name in params:
            value = _validate_value(spec, params[name], descriptor["id"])
            if name == "fps" and value not in FPS_SUPPORTED:
                _refuse("param_out_of_bounds",
                        f"{descriptor['id']}.fps: {value} hors {FPS_SUPPORTED} "
                        "(refusé, pas arrondi)")
            normalized[name] = value
        elif spec["required"]:
            _refuse("param_missing",
                    f"{descriptor['id']}.{name}: paramètre requis absent")
        elif "default" in spec:
            normalized[name] = copy.deepcopy(spec["default"])
            defaults_applied.append(name)
        # optionnel sans défaut : absent de la forme normalisée, pas None
    return normalized, sorted(defaults_applied)


class RenderJobStore:
    """Jobs simulés en mémoire : idempotence, aperçu, apply.

    Aucune persistance, aucun rendu : ``record_preview``/``apply``
    enregistrent des preuves fournies par l'hôte, ils ne produisent rien.
    """

    def __init__(self, registry):
        self._registry = registry
        self._jobs = {}        # job_id -> job (interne, jamais exposé tel quel)
        self._by_key = {}      # idempotency_key -> job_id
        self._lock = threading.Lock()

    def submit(self, *, idempotency_key, template_id, params):
        if not isinstance(idempotency_key, str) \
                or not _OPAQUE_ID.fullmatch(idempotency_key):
            _refuse("invalid_key",
                    "idempotency_key opaque requise "
                    "(^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$)")
        descriptor = self._registry.get(template_id)
        normalized, defaults_applied = _normalize_params(
            self._registry, descriptor, params)
        fingerprint = _fingerprint({
            "template_id": template_id,
            "template_version": descriptor["version"],
            "params": normalized,
            "licence": descriptor["licence"],
        })
        with self._lock:
            existing_id = self._by_key.get(idempotency_key)
            if existing_id is not None:
                existing = self._jobs[existing_id]
                if existing["fingerprint"] != fingerprint:
                    _refuse("idempotency_conflict",
                            f"clé {idempotency_key!r} déjà utilisée avec "
                            "d'autres paramètres/template — job d'origine intact")
                replay = copy.deepcopy(existing)
                replay["deduplicated"] = True
                return replay
            job_id = "job_" + hashlib.sha256(
                _canonical({"key": idempotency_key,
                            "fingerprint": fingerprint})).hexdigest()[:24]
            width, height = FORMATS[normalized["format_id"]]
            job = {
                "schema": SCHEMA_JOB,
                "job_id": job_id,
                "idempotency_key": idempotency_key,
                "template_id": template_id,
                "template_version": descriptor["version"],
                "origin": descriptor["origin"],
                "params": normalized,
                "defaults_applied": defaults_applied,
                "fingerprint": fingerprint,
                "licence": copy.deepcopy(descriptor["licence"]),
                "width": width, "height": height,
                "frame_count": round(
                    normalized["duration_frames_at_30fps"]
                    * normalized["fps"] / 30),
                "state": "awaiting_preview",
                "preview": None,
                "applied": None,
                "deduplicated": False,
                "status": "simulated_not_rendered",
            }
            self._jobs[job_id] = job
            self._by_key[idempotency_key] = job_id
            return copy.deepcopy(job)

    def _job(self, job_id):
        job = self._jobs.get(job_id)
        if job is None:
            _refuse("unknown_job", f"job inconnu: {job_id!r}")
        return job

    def get(self, job_id):
        with self._lock:
            return copy.deepcopy(self._job(job_id))

    def record_preview(self, job_id, *, preview_asset_id, fingerprint,
                       width, height, frame_count, now):
        """Enregistre l'aperçu produit par l'hôte (jamais produit ici)."""
        with self._lock:
            job = self._job(job_id)
            if job["state"] == "applied":
                _refuse("invalid_state", f"{job_id}: déjà appliqué, aperçu refusé")
            if job["state"] == "cancelled":
                _refuse("invalid_state", f"{job_id}: annulé, aperçu refusé")
            if not isinstance(preview_asset_id, str) \
                    or not _OPAQUE_ID.fullmatch(preview_asset_id):
                _refuse("invalid_asset_id",
                        "preview_asset_id opaque requis (pas un chemin/URL)")
            if fingerprint != job["fingerprint"]:
                _refuse("preview_mismatch",
                        "aperçu d'autres paramètres/template refusé "
                        "(empreinte différente du job)")
            if (width, height, frame_count) != \
                    (job["width"], job["height"], job["frame_count"]):
                _refuse("preview_mismatch",
                        f"aperçu {width}x{height}/{frame_count} frames != "
                        f"job {job['width']}x{job['height']}/"
                        f"{job['frame_count']} frames")
            if not _is_int(now):
                _refuse("param_type", "now entier (secondes logiques) requis")
            job["preview"] = {
                "preview_asset_id": preview_asset_id,
                "fingerprint": fingerprint,
                "recorded_at": now,
                "expires_at": now + PREVIEW_TTL_SECONDS,
            }
            job["state"] = "preview_ready"
            return copy.deepcopy(job)

    def apply(self, job_id, *, target_clip_id, now, commercial_use=False,
              attribution_ack=None):
        """Applique le job aperçu à un clip cible (enregistrement simulé)."""
        with self._lock:
            job = self._job(job_id)
            if not isinstance(target_clip_id, str) \
                    or not _OPAQUE_ID.fullmatch(target_clip_id):
                _refuse("invalid_asset_id",
                        "target_clip_id opaque requis (pas un chemin/URL)")
            if not _is_int(now):
                _refuse("param_type", "now entier (secondes logiques) requis")
            if not isinstance(commercial_use, bool):
                _refuse("param_type", "commercial_use booléen requis")
            if job["state"] == "applied":
                if job["applied"]["target_clip_id"] == target_clip_id:
                    replay = copy.deepcopy(job)
                    replay["deduplicated"] = True
                    return replay
                _refuse("already_applied_conflict",
                        f"{job_id}: déjà appliqué à "
                        f"{job['applied']['target_clip_id']!r}, autre cible refusée")
            if job["state"] == "cancelled":
                _refuse("invalid_state", f"{job_id}: annulé, apply refusé")
            if job["state"] != "preview_ready" or job["preview"] is None:
                _refuse("preview_required",
                        f"{job_id}: aperçu obligatoire avant apply "
                        f"(état {job['state']})")
            if now < job["preview"]["recorded_at"]:
                _refuse("preview_mismatch",
                        f"{job_id}: horloge à rebours (now={now} < aperçu "
                        f"à {job['preview']['recorded_at']}) refusée")
            if now > job["preview"]["expires_at"]:
                job["state"] = "awaiting_preview"
                job["preview"] = None
                _refuse("preview_expired",
                        f"{job_id}: aperçu expiré, nouvel aperçu requis")
            licence = job["licence"]
            if commercial_use and not licence["commercial_use"]:
                _refuse("commercial_use_forbidden",
                        f"{job['template_id']}: licence "
                        f"{licence['licence_id']} interdit l'usage commercial")
            attribution = licence["attribution_text"]
            if attribution is not None and attribution_ack != attribution:
                _refuse("attribution_required",
                        f"{job['template_id']}: attribution exacte à acquitter "
                        f"et embarquer: {attribution!r}")
            job["applied"] = {
                "target_clip_id": target_clip_id,
                "applied_at": now,
                "commercial_use": bool(commercial_use),
                "manifest": {
                    "template_id": job["template_id"],
                    "template_version": job["template_version"],
                    "fingerprint": job["fingerprint"],
                    "licence_id": licence["licence_id"],
                    "licence_note": licence["licence_note"],
                    "attribution_text": attribution,
                    "preview_asset_id": job["preview"]["preview_asset_id"],
                },
            }
            job["state"] = "applied"
            return copy.deepcopy(job)

    def cancel(self, job_id):
        with self._lock:
            job = self._job(job_id)
            if job["state"] == "applied":
                _refuse("invalid_state", f"{job_id}: appliqué, annulation refusée")
            job["state"] = "cancelled"
            job["preview"] = None
            return copy.deepcopy(job)
