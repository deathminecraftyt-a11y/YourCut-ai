"""Contrat simulé « gestion LUT pour IA » — logique pure, aucun rendu.

But : définir ce qu'une IA envoie pour enregistrer, lister, vérifier
et prévisualiser l'application d'une LUT, AVANT tout branchement
moteur (matrice 1320 : lignes 60 « Importer des LUT », 452-455
« LUT 3D / personnalisées / création / application », 704
« Bibliothèque de LUT » : codées côté FilmCraft, non prouvées côté
IA). Aucun fichier n'est lu, aucun pixel n'est produit : la LUT est
référencée par identifiant d'actif et empreinte SHA-256, jamais par
un chemin libre côté IA.

Contrat borné :
- descripteur fermé : identifiant slug, nom borné sans caractères de
  contrôle, type 1D/3D, format .cube/.3dl, taille bornée par type,
  rôle unique (input/look/monitoring/technical), espaces couleur
  d'entrée et de sortie obligatoires (même ensemble fermé que les
  contrats scopes/courbes — des étiquettes, pas des conversions) ;
- empreinte : algorithme figé ``sha256``, digest hexadécimal
  minuscule de 64 caractères, taille en octets bornée ; la
  vérification contre des octets fournis par l'appelant est pure
  (``verify_hash``), sans aucune lecture de fichier ;
- licence : identifiant dans un ensemble fermé (``unknown`` n'existe
  pas au contrat : une licence inconnue est refusée, pas devinée),
  droits commercial/redistribution explicites et cohérents avec la
  licence déclarée, attribution obligatoire sauf CC0 ;
- application : intensité explicite dans [0, 1] (aucun défaut
  implicite), rôle et espaces couleur devant correspondre exactement
  au descripteur (aucune conversion implicite), usage déclaré
  (personal/commercial/redistribution) confronté à la licence ;
- aperçu : uniquement à partir d'ancres déclarées dans le descripteur
  (≤ 16 paires entrée→sortie synthétiques) ; une sonde sans ancre
  exacte est refusée plutôt qu'interpolée par invention. La sortie
  est le mélange ``entrée·(1−intensité) + ancre·intensité``.

Règles fail-closed : schéma fermé à tous les niveaux, toute valeur
NaN/Inf, booléenne là où un nombre est attendu, hors bornes, tout
conflit d'identifiant ou d'empreinte dans la bibliothèque = refus de
toute la demande avec code stable. Rien n'est corrigé, écrêté,
converti ni remplacé par un défaut en silence.

Voir docs/catalogue/lut-manager-sim.md.
"""

from __future__ import annotations

import hashlib
import hmac
import math
import re

SCHEMA = "yourcut.lut-descriptor/1"
APPLICATION_SCHEMA = "yourcut.lut-application/1"
PREVIEW_SCHEMA = "yourcut.lut-application-preview/1"
SUMMARY_SCHEMA = "yourcut.lut-summary/1"

# Même ensemble fermé que color_scope_contract_sim / color_curves_sim.
COLOR_SPACES = ("srgb", "rec709", "linear_rec709", "rec2020_pq",
                "acescg", "aces2065_1")
KINDS = ("lut_1d", "lut_3d")
FORMATS = ("cube", "3dl")
ROLES = ("input", "look", "monitoring", "technical")
ORIGINS = ("builtin", "imported", "created")
INTENDED_USES = ("personal", "commercial", "redistribution")

# licence_id -> (attribution_obligatoire, commercial_imposé,
#                redistribution_imposée) ; None = droit à déclarer
# explicitement (propriétaire : rien n'est présumé).
LICENCES = {
    "cc0_1_0": (False, True, True),
    "cc_by_4_0": (True, True, True),
    "cc_by_sa_4_0": (True, True, True),
    "mit": (True, True, True),
    "apache_2_0": (True, True, True),
    "proprietary": (True, None, None),
}

SIZE_BOUNDS = {"lut_1d": (2, 65536), "lut_3d": (2, 64)}
MAX_BYTE_SIZE = 64 * 1024 * 1024
MAX_NAME_LENGTH = 80
MAX_ATTRIBUTION_LENGTH = 200
MAX_ANCHORS = 16
MAX_PROBES = 32
MAX_LIBRARY_ENTRIES = 512

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")

_DESCRIPTOR_KEYS = {
    "schema", "lut_id", "name", "kind", "format", "size", "role",
    "origin", "input_color_space", "output_color_space",
    "hash", "licence", "preview_anchors",
}
_HASH_KEYS = {"algorithm", "digest", "byte_size"}
_LICENCE_KEYS = {"licence_id", "commercial_use", "redistribution",
                 "attribution"}
_ANCHOR_KEYS = {"in", "out"}
_APPLICATION_KEYS = {
    "schema", "lut_id", "role", "intensity", "source_color_space",
    "target_color_space", "intended_use", "probes",
}


class LutContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise LutContractError(code, message)


def _round(value, digits=6):
    result = round(float(value), digits)
    return 0.0 if result == 0 else result  # normalise -0.0


def _closed_keys(raw, allowed, what):
    if not isinstance(raw, dict):
        _refuse("request_invalid", f"{what}: objet attendu")
    unknown = set(raw) - allowed
    if unknown:
        _refuse("unknown_keys",
                f"{what}: clés inconnues {sorted(map(str, unknown))}")


def _bounded_text(value, code, what, max_length, required=True):
    if value is None and not required:
        return None
    if not isinstance(value, str):
        _refuse(code, f"{what}: chaîne attendue")
    text = value.strip()
    if not text or len(text) > max_length:
        _refuse(code, f"{what}: 1 à {max_length} caractères attendus")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in text):
        _refuse(code, f"{what}: caractères de contrôle refusés")
    return text


def _closed_choice(value, choices, code, what):
    if value not in choices:
        _refuse(code, f"{what} inconnu: {value!r} "
                      f"(ensemble fermé {list(choices)})")
    return value


def _unit_triplet(raw, code, what):
    if not isinstance(raw, list) or len(raw) != 3:
        _refuse(code, f"{what}: triplet [r, g, b] attendu")
    triplet = []
    for component, value in enumerate(raw):
        cwhat = f"{what}[{component}]"
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            _refuse(code, f"{cwhat}: nombre attendu, "
                          f"reçu {type(value).__name__}")
        try:
            number = float(value)
        except (OverflowError, ValueError):
            _refuse(code, f"{cwhat}: valeur non représentable")
        if not math.isfinite(number):
            _refuse("nan_or_inf", f"{cwhat}: NaN/Inf refusé")
        if number < 0.0 or number > 1.0:
            _refuse(code, f"{cwhat}: {number} hors [0, 1]")
        triplet.append(number)
    return triplet


def _validate_hash(raw):
    _closed_keys(raw, _HASH_KEYS, "hash")
    if raw.get("algorithm") != "sha256":
        _refuse("hash_algorithm_unsupported",
                f"hash.algorithm: 'sha256' attendu, "
                f"reçu {raw.get('algorithm')!r}")
    digest = raw.get("digest")
    if not isinstance(digest, str) or not _DIGEST_RE.match(digest):
        _refuse("hash_digest_invalid",
                "hash.digest: 64 caractères hexadécimaux minuscules "
                "attendus")
    byte_size = raw.get("byte_size")
    if isinstance(byte_size, bool) or not isinstance(byte_size, int):
        _refuse("hash_byte_size_invalid",
                "hash.byte_size: entier attendu")
    if not 1 <= byte_size <= MAX_BYTE_SIZE:
        _refuse("hash_byte_size_invalid",
                f"hash.byte_size {byte_size} hors [1, {MAX_BYTE_SIZE}]")
    return {"algorithm": "sha256", "digest": digest,
            "byte_size": byte_size}


def _validate_licence(raw):
    _closed_keys(raw, _LICENCE_KEYS, "licence")
    licence_id = raw.get("licence_id")
    if licence_id not in LICENCES:
        _refuse("licence_unknown",
                f"licence.licence_id inconnu: {licence_id!r} "
                f"(ensemble fermé {sorted(LICENCES)} ; une licence "
                f"inconnue est refusée, pas devinée)")
    attribution_required, imposed_commercial, imposed_redistribution = \
        LICENCES[licence_id]
    rights = {}
    for field, imposed in (("commercial_use", imposed_commercial),
                           ("redistribution", imposed_redistribution)):
        value = raw.get(field)
        if not isinstance(value, bool):
            _refuse("licence_rights_invalid",
                    f"licence.{field}: booléen explicite attendu")
        if imposed is not None and value is not imposed:
            _refuse("licence_inconsistent",
                    f"licence.{field}={value} incohérent avec "
                    f"{licence_id} (imposé: {imposed})")
        rights[field] = value
    attribution = _bounded_text(
        raw.get("attribution"), "licence_attribution_invalid",
        "licence.attribution", MAX_ATTRIBUTION_LENGTH,
        required=attribution_required)
    return {"licence_id": licence_id,
            "commercial_use": rights["commercial_use"],
            "redistribution": rights["redistribution"],
            "attribution": attribution,
            "attribution_required": attribution_required}


def _validate_anchors(raw):
    if raw is None:
        return []
    if not isinstance(raw, list):
        _refuse("anchors_invalid", "preview_anchors: liste attendue")
    if len(raw) > MAX_ANCHORS:
        _refuse("too_many_anchors",
                f"preview_anchors: {len(raw)} ancres, "
                f"maximum {MAX_ANCHORS}")
    anchors = []
    seen_inputs = set()
    for index, raw_anchor in enumerate(raw):
        what = f"preview_anchors[{index}]"
        _closed_keys(raw_anchor, _ANCHOR_KEYS, what)
        if set(raw_anchor) != _ANCHOR_KEYS:
            _refuse("anchors_invalid", f"{what}: in et out obligatoires")
        anchor_in = _unit_triplet(raw_anchor["in"], "anchor_out_of_range",
                                  f"{what}.in")
        anchor_out = _unit_triplet(raw_anchor["out"],
                                   "anchor_out_of_range", f"{what}.out")
        key = tuple(anchor_in)
        if key in seen_inputs:
            _refuse("anchor_duplicate",
                    f"{what}: entrée {anchor_in} déjà déclarée")
        seen_inputs.add(key)
        anchors.append({"in": anchor_in, "out": anchor_out})
    return anchors


def validate_descriptor(descriptor):
    """Valide un descripteur LUT, retourne la forme normalisée.

    Ne mute pas l'entrée. Tout écart lève LutContractError avec un
    code stable ; aucun champ ``path`` n'existe au contrat (référence
    par ``lut_id`` + empreinte uniquement).
    """
    _closed_keys(descriptor, _DESCRIPTOR_KEYS, "descripteur")
    if descriptor.get("schema") != SCHEMA:
        _refuse("schema_mismatch",
                f"schema: {SCHEMA!r} attendu, "
                f"reçu {descriptor.get('schema')!r}")
    lut_id = descriptor.get("lut_id")
    if not isinstance(lut_id, str) or not _ID_RE.match(lut_id):
        _refuse("lut_id_invalid",
                "lut_id: slug [a-z0-9_-] de 1 à 64 caractères, "
                "commençant par un alphanumérique, attendu")
    kind = _closed_choice(descriptor.get("kind"), KINDS,
                          "kind_unknown", "kind")
    size = descriptor.get("size")
    low, high = SIZE_BOUNDS[kind]
    if isinstance(size, bool) or not isinstance(size, int):
        _refuse("size_invalid", "size: entier attendu")
    if not low <= size <= high:
        _refuse("size_invalid",
                f"size {size} hors [{low}, {high}] pour {kind}")
    return {
        "lut_id": lut_id,
        "name": _bounded_text(descriptor.get("name"), "name_invalid",
                              "name", MAX_NAME_LENGTH),
        "kind": kind,
        "format": _closed_choice(descriptor.get("format"), FORMATS,
                                 "format_unknown", "format"),
        "size": size,
        "role": _closed_choice(descriptor.get("role"), ROLES,
                               "role_unknown", "role"),
        "origin": _closed_choice(descriptor.get("origin"), ORIGINS,
                                 "origin_unknown", "origin"),
        "input_color_space": _closed_choice(
            descriptor.get("input_color_space"), COLOR_SPACES,
            "unknown_color_space", "input_color_space"),
        "output_color_space": _closed_choice(
            descriptor.get("output_color_space"), COLOR_SPACES,
            "unknown_color_space", "output_color_space"),
        "hash": _validate_hash(descriptor.get("hash")),
        "licence": _validate_licence(descriptor.get("licence")),
        "preview_anchors": _validate_anchors(
            descriptor.get("preview_anchors")),
    }


def _summary(valid):
    return {
        "schema": SUMMARY_SCHEMA,
        "lut_id": valid["lut_id"],
        "name": valid["name"],
        "kind": valid["kind"],
        "format": valid["format"],
        "size": valid["size"],
        "role": valid["role"],
        "origin": valid["origin"],
        "input_color_space": valid["input_color_space"],
        "output_color_space": valid["output_color_space"],
        "digest": valid["hash"]["digest"],
        "byte_size": valid["hash"]["byte_size"],
        "licence_id": valid["licence"]["licence_id"],
        "commercial_use": valid["licence"]["commercial_use"],
        "redistribution": valid["licence"]["redistribution"],
        "attribution_required": valid["licence"]["attribution_required"],
        "anchor_count": len(valid["preview_anchors"]),
    }


class LutLibrary:
    """Bibliothèque LUT en mémoire, logique pure (aucune E/S).

    Conflits fail-closed : ré-enregistrer le même identifiant avec la
    même empreinte est idempotent (retourne le résumé existant, sans
    écraser les métadonnées) ; même identifiant avec une autre
    empreinte, ou même empreinte sous un autre identifiant, = refus.
    """

    def __init__(self):
        self._by_id = {}

    def register(self, descriptor):
        valid = validate_descriptor(descriptor)
        existing = self._by_id.get(valid["lut_id"])
        if existing is not None:
            if existing["hash"]["digest"] != valid["hash"]["digest"]:
                _refuse("lut_id_conflict",
                        f"lut_id {valid['lut_id']!r} déjà enregistré "
                        f"avec une autre empreinte")
            return _summary(existing)
        for other in self._by_id.values():
            if other["hash"]["digest"] == valid["hash"]["digest"]:
                _refuse("hash_conflict",
                        f"empreinte déjà enregistrée sous "
                        f"{other['lut_id']!r}")
        if len(self._by_id) >= MAX_LIBRARY_ENTRIES:
            _refuse("library_full",
                    f"bibliothèque pleine ({MAX_LIBRARY_ENTRIES} LUT)")
        self._by_id[valid["lut_id"]] = valid
        return _summary(valid)

    def get(self, lut_id):
        valid = self._by_id.get(lut_id) if isinstance(lut_id, str) \
            else None
        if valid is None:
            _refuse("lut_not_found", f"LUT inconnue: {lut_id!r}")
        return _summary(valid)

    def list(self):
        summaries = [_summary(self._by_id[lut_id])
                     for lut_id in sorted(self._by_id)]
        return {
            "schema": SUMMARY_SCHEMA,
            "count": len(summaries),
            "total_byte_size": sum(s["byte_size"] for s in summaries),
            "luts": summaries,
        }

    def remove(self, lut_id):
        summary = self.get(lut_id)  # refuse si inconnue
        del self._by_id[lut_id]
        return summary

    def _descriptor(self, lut_id):
        valid = self._by_id.get(lut_id) if isinstance(lut_id, str) \
            else None
        if valid is None:
            _refuse("lut_not_found", f"LUT inconnue: {lut_id!r}")
        return valid


def verify_hash(descriptor, content):
    """Vérifie des octets fournis contre l'empreinte du descripteur.

    Pur : aucun fichier lu. La taille est confrontée avant le calcul ;
    comparaison en temps constant. Retourne True ou refuse avec code
    stable (jamais un False silencieux qu'on pourrait ignorer).
    """
    valid = validate_descriptor(descriptor)
    if not isinstance(content, (bytes, bytearray)):
        _refuse("content_invalid",
                f"contenu: octets attendus, reçu {type(content).__name__}")
    if len(content) != valid["hash"]["byte_size"]:
        _refuse("hash_size_mismatch",
                f"taille {len(content)} ≠ byte_size déclaré "
                f"{valid['hash']['byte_size']}")
    digest = hashlib.sha256(bytes(content)).hexdigest()
    if not hmac.compare_digest(digest, valid["hash"]["digest"]):
        _refuse("hash_mismatch",
                "empreinte SHA-256 différente du descripteur")
    return True


def preview_application(library, request):
    """Aperçu borné d'une application de LUT, sans aucun rendu.

    Vérifie rôle, espaces couleur (correspondance exacte, aucune
    conversion implicite), licence selon l'usage déclaré et intensité
    explicite dans [0, 1]. Les sondes éventuelles (≤ 32) doivent
    correspondre exactement à une ancre déclarée ; la sortie est le
    mélange entrée/ancre pondéré par l'intensité.
    """
    if not isinstance(library, LutLibrary):
        _refuse("request_invalid", "bibliothèque LutLibrary attendue")
    _closed_keys(request, _APPLICATION_KEYS, "application")
    if request.get("schema") != APPLICATION_SCHEMA:
        _refuse("schema_mismatch",
                f"schema: {APPLICATION_SCHEMA!r} attendu, "
                f"reçu {request.get('schema')!r}")
    valid = library._descriptor(request.get("lut_id"))
    role = _closed_choice(request.get("role"), ROLES,
                          "role_unknown", "role")
    if role != valid["role"]:
        _refuse("role_mismatch",
                f"rôle demandé {role!r} ≠ rôle déclaré "
                f"{valid['role']!r}")
    source = _closed_choice(request.get("source_color_space"),
                            COLOR_SPACES, "unknown_color_space",
                            "source_color_space")
    target = _closed_choice(request.get("target_color_space"),
                            COLOR_SPACES, "unknown_color_space",
                            "target_color_space")
    if source != valid["input_color_space"] \
            or target != valid["output_color_space"]:
        _refuse("color_space_mismatch",
                f"espaces demandés {source}→{target} ≠ déclarés "
                f"{valid['input_color_space']}→"
                f"{valid['output_color_space']} (aucune conversion "
                f"implicite au contrat)")
    intended_use = _closed_choice(request.get("intended_use"),
                                  INTENDED_USES, "intended_use_unknown",
                                  "intended_use")
    licence = valid["licence"]
    if intended_use == "commercial" and not licence["commercial_use"]:
        _refuse("licence_forbids_commercial",
                f"licence {licence['licence_id']} : usage commercial "
                f"non autorisé")
    if intended_use == "redistribution" and not licence["redistribution"]:
        _refuse("licence_forbids_redistribution",
                f"licence {licence['licence_id']} : redistribution "
                f"non autorisée")
    if "intensity" not in request:
        _refuse("intensity_missing",
                "intensity obligatoire : aucun défaut implicite")
    raw_intensity = request["intensity"]
    if isinstance(raw_intensity, bool) \
            or not isinstance(raw_intensity, (int, float)):
        _refuse("intensity_out_of_range",
                f"intensity: nombre attendu, "
                f"reçu {type(raw_intensity).__name__}")
    try:
        intensity = float(raw_intensity)
    except (OverflowError, ValueError):
        _refuse("intensity_out_of_range",
                "intensity: valeur non représentable")
    if not math.isfinite(intensity):
        _refuse("nan_or_inf", "intensity: NaN/Inf refusé")
    if intensity < 0.0 or intensity > 1.0:
        _refuse("intensity_out_of_range",
                f"intensity {intensity} hors [0, 1] (jamais écrêtée)")
    raw_probes = request.get("probes")
    probes = []
    if raw_probes is not None:
        if not isinstance(raw_probes, list):
            _refuse("probes_invalid", "probes: liste de triplets attendue")
        if len(raw_probes) > MAX_PROBES:
            _refuse("too_many_probes",
                    f"probes: {len(raw_probes)} sondes, "
                    f"maximum {MAX_PROBES}")
        probes = [_unit_triplet(probe, "probe_out_of_range",
                                f"probes[{index}]")
                  for index, probe in enumerate(raw_probes)]
    anchors = {tuple(anchor["in"]): anchor["out"]
               for anchor in valid["preview_anchors"]}
    preview_probes = []
    deltas = []
    for index, probe in enumerate(probes):
        anchor_out = anchors.get(tuple(probe))
        if anchor_out is None:
            _refuse("probe_not_anchored",
                    f"probes[{index}] {probe} sans ancre déclarée : "
                    f"aucune interpolation inventée")
        blended = [component * (1.0 - intensity)
                   + anchor * intensity
                   for component, anchor in zip(probe, anchor_out)]
        deltas.extend(abs(out - component)
                      for out, component in zip(blended, probe))
        preview_probes.append({
            "in": [_round(value) for value in probe],
            "anchor_out": [_round(value) for value in anchor_out],
            "out": [_round(value) for value in blended],
        })
    result = {
        "schema": PREVIEW_SCHEMA,
        "lut": _summary(valid),
        "role": role,
        "intensity": _round(intensity),
        "source_color_space": source,
        "target_color_space": target,
        "intended_use": intended_use,
        "attribution_required": licence["attribution_required"],
        "attribution": licence["attribution"],
        "is_noop": intensity == 0.0,
        "probes": preview_probes,
        "stats": {
            "probe_count": len(preview_probes),
            "max_delta": _round(max(deltas)) if deltas else 0.0,
            "mean_delta": _round(sum(deltas) / len(deltas))
            if deltas else 0.0,
        },
    }
    return result
