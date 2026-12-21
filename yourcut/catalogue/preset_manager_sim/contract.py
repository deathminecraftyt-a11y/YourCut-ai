"""Prototype pur : contrat « presets immuables IA » (simulé, non branché).

Logique pure, aucune E/S, aucun enregistrement MCP (le MCP reste la
dernière étape du projet). Un preset importable par l'IA est un document
fermé ``yourcut.preset/1`` qui porte obligatoirement :

- une **version** semver stricte ``MAJOR.MINOR.PATCH`` ;
- un **hash** de contenu SHA-256 canonique qui doit correspondre au
  contenu recalculé (toute altération refuse l'import) ;
- une **licence** issue d'une liste fermée (sans licence reconnue,
  l'import est refusé) ;
- une **signature** Ed25519 (format + liaison au hash) vérifiée par un
  callback injecté par l'appelant, émanant d'un signataire de confiance
  (non signé / signataire inconnu / signature invalide = refus) ;
- des **paramètres bornés** typés, validés sans clamp ni conversion
  silencieuse.

Immuabilité : un couple ``(preset_id, version)`` importé ne peut plus
changer. Ré-importer le même contenu est idempotent ; ré-importer la
même version avec un contenu différent est refusé
(``version_conflict``). Il n'existe ni API de modification ni API de
suppression. Les presets rendus sont gelés (dataclass ``frozen``,
paramètres en tuple, mappings en lecture seule) et déconnectés du dict
d'entrée (copie normalisée profonde).

La cryptographie réelle n'est pas implémentée ici : la vérification
Ed25519 est injectée (``verifier``), ce qui garde le prototype pur et
testable sans dépendance. Voir ``docs/catalogue/preset-manager-sim.md``.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Callable, Iterable, Mapping, Optional

SCHEMA = "yourcut.preset/1"

# --- Budgets et bornes du contrat -------------------------------------------
MAX_CANONICAL_BYTES = 16_384
MAX_PARAMS = 64
MAX_ENUM_OPTIONS = 32
MAX_ID_LEN = 64
MAX_NAME_LEN = 120
MAX_ATTRIBUTION_LEN = 200
MAX_OPTION_LEN = 64
MAX_VERSION_COMPONENT = 9_999
MAX_MAGNITUDE = 10**15  # refusé avant toute conversion float

PRESET_KINDS = ("effect", "transition", "color", "export", "workspace", "audio")
PARAM_TYPES = ("number", "integer", "boolean", "enum")
UNITS = ("none", "percent", "ratio", "px", "deg", "seconds", "frames", "hz", "db", "count")

# Liste fermée des licences acceptées à l'import. Toute licence absente,
# vide ou hors liste refuse l'import (« non licencié »).
ALLOWED_LICENCES = (
    "Apache-2.0",
    "MIT",
    "CC0-1.0",
    "CC-BY-4.0",
    "YourCut-Source-Available",
)
# Licences exigeant une attribution non vide dans le document.
ATTRIBUTION_REQUIRED = ("CC-BY-4.0", "YourCut-Source-Available")

SIGNATURE_ALGORITHM = "ed25519"
_SIGNATURE_HEX_LEN = 128  # 64 octets Ed25519 en hexadécimal minuscule
_HASH_HEX_LEN = 64  # SHA-256 en hexadécimal minuscule

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_VERSION_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
_HEX_RE = re.compile(r"^[0-9a-f]+$")

_TOP_KEYS = {
    "schema", "preset_id", "name", "kind", "version",
    "licence", "parameters", "content_hash", "signature",
}
_LICENCE_KEYS = {"id", "attribution"}
_SIGNATURE_KEYS = {"algorithm", "signer_id", "signature", "signed_hash"}
_PARAM_KEYS = {"id", "type", "value", "min", "max", "unit", "options"}


class PresetError(ValueError):
    """Refus fail-closed du contrat ; ``code`` est stable et testable."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


@dataclass(frozen=True)
class PresetParameter:
    id: str
    type: str
    value: object  # float | int | bool | str, déjà borné
    minimum: Optional[float]
    maximum: Optional[float]
    unit: str
    options: tuple  # tuple[str, ...] pour enum, sinon ()


@dataclass(frozen=True)
class ImmutablePreset:
    preset_id: str
    name: str
    kind: str
    version: str
    version_key: tuple  # (major, minor, patch)
    licence_id: str
    attribution: Optional[str]
    parameters: tuple  # tuple[PresetParameter, ...]
    content_hash: str
    signer_id: str

    def parameter_map(self) -> Mapping:
        """Vue lecture seule id -> paramètre (nouvelle vue à chaque appel)."""
        return MappingProxyType({p.id: p for p in self.parameters})


@dataclass(frozen=True)
class ImportResult:
    status: str  # "imported" | "already_present"
    preset: ImmutablePreset


# --- Validation élémentaire ---------------------------------------------------

def _fail(code: str, message: str = "") -> None:
    raise PresetError(code, message)


def _check_closed_keys(obj: object, allowed: set, what: str) -> dict:
    if not isinstance(obj, dict):
        _fail("type_mismatch", f"{what} doit être un objet")
    unknown = set(obj) - allowed
    if unknown:
        _fail("unknown_keys", f"{what}: clés inconnues {sorted(map(str, unknown))}")
    return obj


def _check_slug(value: object, what: str) -> str:
    if not isinstance(value, str) or not (1 <= len(value) <= MAX_ID_LEN) \
            or not _SLUG_RE.match(value):
        _fail("invalid_id", f"{what} invalide")
    return value


def _check_text(value: object, what: str, max_len: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > max_len:
        _fail("invalid_text", f"{what} invalide")
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in value):
        _fail("invalid_text", f"{what}: caractère de contrôle interdit")
    return value


def _check_finite_number(value: object, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _fail("type_mismatch", f"{what} doit être un nombre")
    if isinstance(value, int) and abs(value) > MAX_MAGNITUDE:
        _fail("out_of_range", f"{what}: magnitude excessive")
    result = float(value)
    if not math.isfinite(result):
        _fail("nan_or_inf", f"{what}: NaN/Inf interdit")
    if abs(result) > MAX_MAGNITUDE:
        _fail("out_of_range", f"{what}: magnitude excessive")
    return 0.0 if result == 0 else result  # normalise -0.0


def parse_version(value: object) -> tuple:
    """Semver strict X.Y.Z, sans zéro initial, composantes bornées."""
    if not isinstance(value, str):
        _fail("invalid_version", "version doit être une chaîne")
    match = _VERSION_RE.match(value)
    if not match:
        _fail("invalid_version", f"version non semver stricte: {value!r}")
    parts = tuple(int(g) for g in match.groups())
    if any(p > MAX_VERSION_COMPONENT for p in parts):
        _fail("invalid_version", "composante de version trop grande")
    return parts


def _validate_licence(raw: object) -> tuple:
    if raw is None:
        _fail("missing_licence", "preset non licencié : licence absente")
    licence = _check_closed_keys(raw, _LICENCE_KEYS, "licence")
    licence_id = licence.get("id")
    if not isinstance(licence_id, str) or not licence_id.strip():
        _fail("missing_licence", "preset non licencié : id de licence absent")
    if licence_id not in ALLOWED_LICENCES:
        _fail("licence_not_allowed", f"licence hors liste fermée: {licence_id!r}")
    attribution = licence.get("attribution")
    if licence_id in ATTRIBUTION_REQUIRED and attribution is None:
        _fail("missing_attribution", f"attribution requise pour {licence_id}")
    if attribution is not None:
        attribution = _check_text(attribution, "attribution", MAX_ATTRIBUTION_LEN)
    return licence_id, attribution


def _validate_parameter(raw: object) -> PresetParameter:
    param = _check_closed_keys(raw, _PARAM_KEYS, "parameter")
    param_id = _check_slug(param.get("id"), "parameter.id")
    ptype = param.get("type")
    if ptype not in PARAM_TYPES:
        _fail("invalid_param_type", f"type de paramètre inconnu: {ptype!r}")
    unit = param.get("unit")
    if unit not in UNITS:
        _fail("invalid_unit", f"unité inconnue ou absente: {unit!r}")
    if "value" not in param:
        _fail("missing_value", f"paramètre {param_id}: valeur absente")
    value = param["value"]

    if ptype in ("number", "integer"):
        if "options" in param:
            _fail("unknown_keys", f"paramètre {param_id}: options interdites ici")
        if "min" not in param or "max" not in param:
            _fail("unbounded_param", f"paramètre {param_id}: bornes min/max requises")
        minimum = _check_finite_number(param["min"], f"{param_id}.min")
        maximum = _check_finite_number(param["max"], f"{param_id}.max")
        if not minimum < maximum:
            _fail("invalid_bounds", f"paramètre {param_id}: min doit être < max")
        if ptype == "integer":
            if isinstance(value, bool) or not isinstance(value, int):
                _fail("type_mismatch", f"paramètre {param_id}: entier requis")
            if abs(value) > MAX_MAGNITUDE:
                _fail("out_of_range", f"paramètre {param_id}: magnitude excessive")
            if minimum != int(minimum) or maximum != int(maximum):
                _fail("invalid_bounds", f"paramètre {param_id}: bornes entières requises")
            if not minimum <= value <= maximum:
                _fail("out_of_range", f"paramètre {param_id}: valeur hors bornes")
            return PresetParameter(param_id, ptype, value, minimum, maximum, unit, ())
        number = _check_finite_number(value, f"{param_id}.value")
        if not minimum <= number <= maximum:
            _fail("out_of_range", f"paramètre {param_id}: valeur hors bornes")
        return PresetParameter(param_id, ptype, number, minimum, maximum, unit, ())

    # boolean / enum : pas de bornes numériques, unité "none" obligatoire.
    if "min" in param or "max" in param:
        _fail("unknown_keys", f"paramètre {param_id}: min/max interdits ici")
    if unit != "none":
        _fail("invalid_unit", f"paramètre {param_id}: unité 'none' requise")
    if ptype == "boolean":
        if "options" in param:
            _fail("unknown_keys", f"paramètre {param_id}: options interdites ici")
        if not isinstance(value, bool):
            _fail("type_mismatch", f"paramètre {param_id}: booléen requis")
        return PresetParameter(param_id, ptype, value, None, None, unit, ())

    options = param.get("options")
    if not isinstance(options, list) or not (1 <= len(options) <= MAX_ENUM_OPTIONS):
        _fail("invalid_options", f"paramètre {param_id}: options requises (1..{MAX_ENUM_OPTIONS})")
    checked = tuple(_check_text(o, f"{param_id}.options", MAX_OPTION_LEN) for o in options)
    if len(set(checked)) != len(checked):
        _fail("invalid_options", f"paramètre {param_id}: options en double")
    if value not in checked:
        _fail("out_of_range", f"paramètre {param_id}: valeur hors options")
    return PresetParameter(param_id, ptype, value, None, None, unit, checked)


def _validate_parameters(raw: object) -> tuple:
    if not isinstance(raw, list) or not (1 <= len(raw) <= MAX_PARAMS):
        _fail("invalid_parameters", f"parameters: liste de 1..{MAX_PARAMS} requise")
    params = tuple(_validate_parameter(p) for p in raw)
    ids = [p.id for p in params]
    if len(set(ids)) != len(ids):
        _fail("duplicate_param", "paramètres en double")
    return params


# --- Hash canonique -----------------------------------------------------------

def _canonical_content(preset_id, name, kind, version, licence_id,
                       attribution, parameters) -> dict:
    """Contenu signé/hashé : tout sauf content_hash et signature."""
    params = []
    for p in parameters:
        entry = {"id": p.id, "type": p.type, "value": p.value, "unit": p.unit}
        if p.minimum is not None:
            entry["min"] = p.minimum
            entry["max"] = p.maximum
        if p.options:
            entry["options"] = list(p.options)
        params.append(entry)
    licence = {"id": licence_id}
    if attribution is not None:
        licence["attribution"] = attribution
    return {
        "schema": SCHEMA,
        "preset_id": preset_id,
        "name": name,
        "kind": kind,
        "version": version,
        "licence": licence,
        "parameters": params,
    }


def _canonical_bytes(content: dict) -> bytes:
    encoded = json.dumps(
        content, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")
    if len(encoded) > MAX_CANONICAL_BYTES:
        _fail("response_budget_exceeded",
              f"contenu canonique {len(encoded)} octets > {MAX_CANONICAL_BYTES}")
    return encoded


def compute_content_hash(content: dict) -> str:
    """SHA-256 hex du contenu canonique (voir _canonical_content)."""
    return hashlib.sha256(_canonical_bytes(content)).hexdigest()


def _check_hex(value: object, length: int, code: str, what: str) -> str:
    if not isinstance(value, str) or len(value) != length or not _HEX_RE.match(value):
        _fail(code, f"{what} invalide")
    return value


# --- Validation complète d'un document ---------------------------------------

def validate_preset(raw: object) -> ImmutablePreset:
    """Valide structure, bornes, licence, hash et présence/format de
    signature. Ne vérifie PAS la cryptographie ni la confiance dans le
    signataire : c'est le rôle de ``PresetManager.import_preset``."""
    doc = _check_closed_keys(raw, _TOP_KEYS, "preset")
    if doc.get("schema") != SCHEMA:
        _fail("invalid_schema", f"schema doit être {SCHEMA!r}")
    preset_id = _check_slug(doc.get("preset_id"), "preset_id")
    name = _check_text(doc.get("name"), "name", MAX_NAME_LEN)
    kind = doc.get("kind")
    if kind not in PRESET_KINDS:
        _fail("invalid_kind", f"kind inconnu: {kind!r}")
    version = doc.get("version")
    version_key = parse_version(version)
    licence_id, attribution = _validate_licence(doc.get("licence"))
    parameters = _validate_parameters(doc.get("parameters"))

    content = _canonical_content(preset_id, name, kind, version,
                                 licence_id, attribution, parameters)
    expected_hash = compute_content_hash(content)
    declared_hash = doc.get("content_hash")
    if declared_hash is None:
        _fail("missing_hash", "content_hash absent")
    _check_hex(declared_hash, _HASH_HEX_LEN, "invalid_hash", "content_hash")
    if declared_hash != expected_hash:
        _fail("hash_mismatch", "content_hash ne correspond pas au contenu")

    signature = doc.get("signature")
    if signature is None:
        _fail("unsigned", "preset non signé : import refusé")
    sig = _check_closed_keys(signature, _SIGNATURE_KEYS, "signature")
    if sig.get("algorithm") != SIGNATURE_ALGORITHM:
        _fail("invalid_signature", "algorithme de signature non accepté")
    signer_id = _check_slug(sig.get("signer_id"), "signature.signer_id")
    _check_hex(sig.get("signature"), _SIGNATURE_HEX_LEN,
               "invalid_signature", "signature.signature")
    signed_hash = _check_hex(sig.get("signed_hash"), _HASH_HEX_LEN,
                             "invalid_signature", "signature.signed_hash")
    if signed_hash != expected_hash:
        _fail("signature_hash_mismatch",
              "la signature ne porte pas sur le hash du contenu")

    return ImmutablePreset(
        preset_id=preset_id, name=name, kind=kind, version=version,
        version_key=version_key, licence_id=licence_id,
        attribution=attribution, parameters=parameters,
        content_hash=expected_hash, signer_id=signer_id,
    )


def build_unsigned_preset(preset_id, name, kind, version, licence,
                          parameters) -> dict:
    """Construit un document valide mais NON signé, hash calculé.

    Utile pour préparer un preset avant signature externe. Le résultat
    est refusé par l'import tant qu'une signature valide n'y est pas
    ajoutée (``unsigned``). Les entrées sont validées comme à l'import.
    """
    doc = {
        "schema": SCHEMA, "preset_id": preset_id, "name": name,
        "kind": kind, "version": version, "licence": licence,
        "parameters": parameters,
    }
    # Validation via un aller-retour : hash provisoire puis vrai hash,
    # signature factice de format valide uniquement pour valider le reste.
    licence_id, attribution = _validate_licence(licence)
    checked_id = _check_slug(preset_id, "preset_id")
    checked_name = _check_text(name, "name", MAX_NAME_LEN)
    if kind not in PRESET_KINDS:
        _fail("invalid_kind", f"kind inconnu: {kind!r}")
    parse_version(version)
    params = _validate_parameters(parameters)
    content = _canonical_content(checked_id, checked_name, kind, version,
                                 licence_id, attribution, params)
    doc["content_hash"] = compute_content_hash(content)
    # Vérifie que le document complet (hors signature) est cohérent.
    probe = dict(doc)
    probe["signature"] = {
        "algorithm": SIGNATURE_ALGORITHM, "signer_id": "probe",
        "signature": "0" * _SIGNATURE_HEX_LEN,
        "signed_hash": doc["content_hash"],
    }
    validate_preset(probe)
    return doc


# --- Gestionnaire immuable ----------------------------------------------------

# verifier(signer_id, content_hash_hex, signature_hex) -> bool
SignatureVerifier = Callable[[str, str, str], bool]


class PresetManager:
    """Registre en mémoire, ajout seul. Aucun enregistrement MCP.

    ``trusted_signers`` : signataires acceptés (vide = tout import
    refusé). ``verifier`` : callback de vérification cryptographique
    injecté ; il doit rendre exactement ``True``. Sans verifier, tout
    import est refusé (fail-closed).
    """

    def __init__(self, trusted_signers: Iterable[str] = (),
                 verifier: Optional[SignatureVerifier] = None) -> None:
        self._trusted = frozenset(trusted_signers)
        self._verifier = verifier
        self._presets: dict = {}  # (preset_id, version) -> ImmutablePreset

    def import_preset(self, raw: object) -> ImportResult:
        preset = validate_preset(raw)  # structure/bornes/licence/hash/signature présente
        if preset.signer_id not in self._trusted:
            _fail("untrusted_signer",
                  f"signataire non fiable: {preset.signer_id!r}")
        if self._verifier is None:
            _fail("unsigned", "aucun vérificateur de signature configuré")
        signature_hex = raw["signature"]["signature"]  # déjà validé en format
        try:
            verdict = self._verifier(preset.signer_id, preset.content_hash,
                                     signature_hex)
        except Exception:
            _fail("signature_invalid", "le vérificateur a échoué")
        if verdict is not True:
            _fail("signature_invalid", "signature cryptographiquement invalide")

        key = (preset.preset_id, preset.version)
        existing = self._presets.get(key)
        if existing is not None:
            if existing.content_hash == preset.content_hash:
                return ImportResult("already_present", existing)
            _fail("version_conflict",
                  f"{preset.preset_id} {preset.version} déjà importé avec "
                  "un autre contenu : les presets sont immuables")
        self._presets[key] = preset
        return ImportResult("imported", preset)

    def get(self, preset_id: str, version: str) -> Optional[ImmutablePreset]:
        return self._presets.get((preset_id, version))

    def latest(self, preset_id: str) -> Optional[ImmutablePreset]:
        candidates = [p for (pid, _), p in self._presets.items()
                      if pid == preset_id]
        if not candidates:
            return None
        return max(candidates, key=lambda p: p.version_key)

    def list_presets(self) -> tuple:
        """Tuple trié (preset_id, version) ; aucune mutation possible."""
        return tuple(sorted(self._presets.values(),
                            key=lambda p: (p.preset_id, p.version_key)))
