"""Lot wave2-z14 : hôte déclaratif local sûr (IDs 62/290/291).

Un plugin importé est un manifeste JSON fermé
``yourcut.declarative-plugin/1`` : identité, compatibilité déclarée
(third_party=290, vst_video/openfx=291), licence, droits déclarés
et 1..8 effets du catalogue fermé ci-dessous, paramètres bornés.
Aucun code tiers n'est jamais chargé ni exécuté : pas de binaire
.vst/.vst3/.aex/.ofx, pas de clé code/script/url/path, pas
d'opération hors catalogue. L'exécution est locale, sur des
pixels/échantillons fournis par l'appelant, et mesurée (sortie,
changements, moyennes/RMS, hash). Le natif VST/OpenFX n'est pas
promu par ce lot ; seul le déclaratif validé+exécuté+mesuré l'est.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any, Mapping

SCHEMA = "yourcut.declarative-plugin/1"
MAX_MANIFEST_BYTES = 64 * 1024
MAX_EFFECTS = 8
MAX_PIXELS = 4096
MAX_SAMPLES = 16384
COMPATIBILITIES = ("third_party", "vst_video", "openfx")
LICENSES = ("CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "MIT",
            "Apache-2.0", "BSD-3-Clause", "GPL-3.0-only",
            "LGPL-3.0-only")
# opération -> (domaine, {param: (min, max, défaut, entier?)})
OPERATIONS: dict[str, tuple[str, dict[str, tuple]]] = {
    "invert": ("visual", {"amount": (0.0, 1.0, 1.0, False)}),
    "brightness_contrast": ("visual", {
        "brightness": (-1.0, 1.0, 0.0, False),
        "contrast": (0.0, 3.0, 1.0, False)}),
    "saturation": ("visual", {"amount": (0.0, 3.0, 1.0, False)}),
    "posterize": ("visual", {"levels": (2, 16, 4, True)}),
    "gain": ("audio", {"gain_db": (-24.0, 24.0, 0.0, False)}),
    "soft_clip": ("audio", {"drive": (1.0, 10.0, 2.0, False)}),
    "lowpass": ("audio", {"alpha": (0.0, 1.0, 0.5, False)}),
}
_TOP_KEYS = {"schema", "id", "version", "name_fr", "vendor",
             "compatibility", "license", "rights_declared",
             "effects"}
_EFFECT_KEYS = {"effect_id", "domain", "operation", "params"}
_FORBIDDEN_KEYS = {
    "script", "code", "exec", "command", "cmd", "shell", "url",
    "href", "src", "path", "file", "wasm", "html", "js", "python",
    "eval", "import", "binary", "executable", "download",
    "entrypoint", "library", "dll", "so",
}
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{2,63}$")
_SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


class DeclarativePluginError(ValueError):
    """Manifeste/exécution invalide : rien n'est importé ni exécuté."""


def _scan_forbidden(obj: Any, where: str = "") -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            if str(key).lower() in _FORBIDDEN_KEYS:
                raise DeclarativePluginError(
                    f"clé interdite {key!r} ({where or 'racine'}) : "
                    "déclaratif uniquement, jamais de code tiers")
            _scan_forbidden(value, f"{where}.{key}" if where
                            else str(key))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            _scan_forbidden(value, f"{where}[{index}]")
    elif isinstance(obj, str):
        low = obj.lower()
        if any(bad in low for bad in
               ("http://", "https://", "javascript:", "<script",
                "../", "..\\", ".vst", ".aex", ".aax", ".ofx", ".dll",
                ".so")):
            raise DeclarativePluginError(
                f"contenu interdit ({where}) : déclaratif "
                "uniquement, aucun binaire ni URL")


def _text(value: Any, field: str, lo: int, hi: int) -> str:
    if not isinstance(value, str) or not lo <= len(
            value.strip()) <= hi:
        raise DeclarativePluginError(
            f"{field}: texte de {lo} à {hi} caractères requis")
    if any(ord(c) < 32 for c in value):
        raise DeclarativePluginError(
            f"{field}: caractères de contrôle interdits")
    return value.strip()


def _clean_params(operation: str, params: Any) -> dict[str, Any]:
    domain, specs = OPERATIONS[operation]
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise DeclarativePluginError(
            f"{operation}: params objet requis")
    unknown = sorted(set(params) - set(specs))
    if unknown:
        raise DeclarativePluginError(
            f"{operation}: paramètre(s) inconnu(s) {unknown} "
            f"(autorisés : {sorted(specs)})")
    clean: dict[str, Any] = {}
    for name, (lo, hi, default, is_int) in specs.items():
        value = params.get(name, default)
        if isinstance(value, bool) or not isinstance(
                value, (int, float)) or not math.isfinite(value):
            raise DeclarativePluginError(
                f"{operation}.{name}: nombre fini requis")
        if is_int and int(value) != value:
            raise DeclarativePluginError(
                f"{operation}.{name}: entier requis")
        if not lo <= value <= hi:
            raise DeclarativePluginError(
                f"{operation}.{name}: {value} hors [{lo}, {hi}]")
        clean[name] = int(value) if is_int else float(value)
    return clean


def validate_manifest(doc: Any) -> dict[str, Any]:
    """Valide le manifeste fermé ; retourne une copie normalisée."""
    if not isinstance(doc, dict):
        raise DeclarativePluginError("manifeste: objet JSON requis")
    raw = json.dumps(doc, ensure_ascii=False)
    if len(raw.encode("utf-8")) > MAX_MANIFEST_BYTES:
        raise DeclarativePluginError(
            f"manifeste: plus de {MAX_MANIFEST_BYTES} octets")
    _scan_forbidden(doc)
    unknown = sorted(set(doc) - _TOP_KEYS)
    if unknown:
        raise DeclarativePluginError(
            f"clés inconnues: {unknown} (schéma fermé)")
    missing = sorted(_TOP_KEYS - set(doc))
    if missing:
        raise DeclarativePluginError(f"clés manquantes: {missing}")
    if doc["schema"] != SCHEMA:
        raise DeclarativePluginError(f"schema: {SCHEMA!r} requis")
    if not isinstance(doc["id"], str) or not _SLUG.match(doc["id"]):
        raise DeclarativePluginError(
            "id: slug [a-z0-9-] de 3 à 64 caractères")
    if not isinstance(doc["version"], str) or not _SEMVER.match(
            doc["version"]):
        raise DeclarativePluginError("version: semver X.Y.Z requis")
    name_fr = _text(doc["name_fr"], "name_fr", 3, 80)
    vendor = _text(doc["vendor"], "vendor", 2, 80)
    if doc["compatibility"] not in COMPATIBILITIES:
        raise DeclarativePluginError(
            f"compatibility: une de {list(COMPATIBILITIES)} "
            "(jamais de natif .vst/.ofx chargé)")
    if doc["license"] not in LICENSES:
        raise DeclarativePluginError(
            f"license: une de {list(LICENSES)}")
    if doc["rights_declared"] is not True:
        raise DeclarativePluginError(
            "rights_declared: true requis (droits déclarés)")
    effects = doc["effects"]
    if not isinstance(effects, list) or not 1 <= len(
            effects) <= MAX_EFFECTS:
        raise DeclarativePluginError(
            f"effects: 1 à {MAX_EFFECTS} effets requis")
    clean_effects = []
    seen: set[str] = set()
    for effect in effects:
        if not isinstance(effect, dict) or set(
                effect) - _EFFECT_KEYS or not {
                "effect_id", "domain", "operation"} <= set(effect):
            raise DeclarativePluginError(
                "effect: {effect_id, domain, operation, params?} "
                "fermé requis")
        effect_id = effect["effect_id"]
        if not isinstance(effect_id, str) or not _SLUG.match(
                effect_id) or effect_id in seen:
            raise DeclarativePluginError(
                "effect_id: slug unique requis")
        seen.add(effect_id)
        operation = effect["operation"]
        if operation not in OPERATIONS:
            raise DeclarativePluginError(
                f"operation hors catalogue fermé: {operation!r} "
                f"(autorisées : {sorted(OPERATIONS)})")
        domain, _specs = OPERATIONS[operation]
        if effect["domain"] != domain:
            raise DeclarativePluginError(
                f"{operation}: domain {domain!r} requis")
        clean_effects.append({
            "effect_id": effect_id, "domain": domain,
            "operation": operation,
            "params": _clean_params(operation,
                                    effect.get("params"))})
    return {
        "schema": SCHEMA, "id": doc["id"],
        "version": doc["version"], "name_fr": name_fr,
        "vendor": vendor, "compatibility": doc["compatibility"],
        "license": doc["license"], "rights_declared": True,
        "effects": clean_effects,
    }


def manifest_summary(doc: Any) -> dict[str, Any]:
    clean = validate_manifest(doc)
    matrix_ids = [62, 290 if clean["compatibility"] == "third_party"
                  else 291]
    canonical = json.dumps(clean, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":")).encode("utf-8")
    return {**clean, "matrix_ids": matrix_ids,
            "manifest_sha256": hashlib.sha256(canonical).hexdigest(),
            "host": "declarative_local_z14",
            "third_party_code_executed": False,
            "native_binary_loaded": False}


def _clamp255(value: float) -> int:
    return max(0, min(255, int(round(value))))


def _run_visual(operation: str, params: Mapping[str, Any],
                pixels: Any) -> tuple[list, dict]:
    if not isinstance(pixels, list) or not 1 <= len(
            pixels) <= MAX_PIXELS:
        raise DeclarativePluginError(
            f"input_pixels: 1 à {MAX_PIXELS} pixels [r,g,b] requis")
    clean_in = []
    for pixel in pixels:
        if not isinstance(pixel, list) or len(pixel) != 3 or any(
                isinstance(c, bool) or not isinstance(c, int)
                or not 0 <= c <= 255 for c in pixel):
            raise DeclarativePluginError(
                "input_pixels: chaque pixel [r,g,b] entiers 0..255")
        clean_in.append(list(pixel))
    out = []
    for r, g, b in clean_in:
        if operation == "invert":
            amount = params["amount"]
            out.append([_clamp255(c + amount * (255 - 2 * c))
                        for c in (r, g, b)])
        elif operation == "brightness_contrast":
            out.append([_clamp255(
                (c / 255.0 - 0.5) * params["contrast"] * 255
                + 127.5 + params["brightness"] * 255)
                for c in (r, g, b)])
        elif operation == "saturation":
            grey = 0.2126 * r + 0.7152 * g + 0.0722 * b
            out.append([_clamp255(grey + params["amount"]
                                  * (c - grey))
                        for c in (r, g, b)])
        elif operation == "posterize":
            levels = params["levels"]
            step = 255.0 / (levels - 1)
            out.append([_clamp255(round(c / step) * step)
                        for c in (r, g, b)])
        else:  # pragma: no cover - catalogue fermé déjà validé
            raise DeclarativePluginError(operation)
    def mean(rows):
        return [round(sum(p[i] for p in rows) / len(rows), 4)
                for i in range(3)]
    measurements = {
        "input_pixels": len(clean_in),
        "changed_pixels": sum(1 for a, b in zip(clean_in, out)
                              if a != b),
        "input_mean_rgb": mean(clean_in),
        "output_mean_rgb": mean(out),
        "output_sha256": hashlib.sha256(
            bytes(c for pixel in out for c in pixel)).hexdigest(),
    }
    return out, measurements


def _run_audio(operation: str, params: Mapping[str, Any],
               samples: Any) -> tuple[list, dict]:
    if not isinstance(samples, list) or not 1 <= len(
            samples) <= MAX_SAMPLES:
        raise DeclarativePluginError(
            f"input_samples: 1 à {MAX_SAMPLES} échantillons requis")
    clean_in = []
    for sample in samples:
        if isinstance(sample, bool) or not isinstance(
                sample, (int, float)) or not math.isfinite(sample) \
                or not -1.0 <= sample <= 1.0:
            raise DeclarativePluginError(
                "input_samples: nombres finis -1..1 requis")
        clean_in.append(float(sample))
    if operation == "gain":
        factor = 10 ** (params["gain_db"] / 20.0)
        out = [s * factor for s in clean_in]
    elif operation == "soft_clip":
        drive = params["drive"]
        norm = math.tanh(drive)
        out = [math.tanh(drive * s) / norm for s in clean_in]
    elif operation == "lowpass":
        alpha = params["alpha"]
        out, state = [], 0.0
        for sample in clean_in:
            state += alpha * (sample - state)
            out.append(state)
    else:  # pragma: no cover
        raise DeclarativePluginError(operation)
    out = [round(s, 9) for s in out]

    def rms(rows):
        return round(math.sqrt(
            sum(s * s for s in rows) / len(rows)), 9)
    measurements = {
        "input_samples": len(clean_in),
        "changed_samples": sum(1 for a, b in zip(clean_in, out)
                               if abs(a - b) > 1e-9),
        "input_rms": rms(clean_in), "output_rms": rms(out),
        "input_peak": round(max(abs(s) for s in clean_in), 9),
        "output_peak": round(max(abs(s) for s in out), 9),
        "output_sha256": hashlib.sha256(json.dumps(
            out, separators=(",", ":")).encode()).hexdigest(),
    }
    return out, measurements


def run_effect(manifest: Any, run: Any) -> dict[str, Any]:
    """Exécute un effet fermé du manifeste validé, mesuré."""
    summary = manifest_summary(manifest)
    if not isinstance(run, dict):
        raise DeclarativePluginError("declarative_run: objet requis")
    _scan_forbidden(run, "declarative_run")
    unknown = sorted(set(run) - {"asset_id", "effect_id",
                                 "input_pixels", "input_samples",
                                 "params"})
    if unknown:
        raise DeclarativePluginError(
            f"declarative_run: clés inconnues {unknown}")
    effect = next((e for e in summary["effects"]
                   if e["effect_id"] == run.get("effect_id")), None)
    if effect is None:
        raise DeclarativePluginError(
            f"effect_id inconnu: {run.get('effect_id')!r} "
            f"(déclarés : {[e['effect_id'] for e in summary['effects']]})")
    override = run.get("params")
    if override is not None and not isinstance(override, dict):
        raise DeclarativePluginError("params: objet requis")
    params = _clean_params(effect["operation"], {
        **effect["params"], **(override or {})})
    result: dict[str, Any] = {
        "plugin_id": summary["id"], "version": summary["version"],
        "compatibility": summary["compatibility"],
        "matrix_ids": summary["matrix_ids"],
        "effect_id": effect["effect_id"],
        "domain": effect["domain"],
        "operation": effect["operation"], "params": params,
        "host": "declarative_local_z14",
        "third_party_code_executed": False,
        "native_binary_loaded": False,
        "declarative_promotable": True,
        "native_promotable": False,
    }
    if effect["domain"] == "visual":
        if run.get("input_samples") is not None:
            raise DeclarativePluginError(
                "effet visual: input_pixels requis, pas "
                "input_samples")
        output, measurements = _run_visual(
            effect["operation"], params, run.get("input_pixels"))
        result["output_pixels"] = output
    else:
        if run.get("input_pixels") is not None:
            raise DeclarativePluginError(
                "effet audio: input_samples requis, pas "
                "input_pixels")
        output, measurements = _run_audio(
            effect["operation"], params, run.get("input_samples"))
        result["output_samples"] = output
    result["measurements"] = measurements
    return result
