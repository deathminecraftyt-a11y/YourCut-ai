"""Bundle projet ``projet.yourcut/`` et document maître ``yourcut.json`` v1.

Contrat (docs/taches20/t13-a.md, durci par la critic-loop t13-b.md) :

- ``yourcut.json`` est la source de vérité YourCut (identité, assets,
  correspondances, générations IA, droits, historique) ; chaque document
  Craft (``.fcproj`` / ``.ecproj`` / ``.scraft``) reste la source de vérité
  de son moteur et n'est **jamais** parsé ni modifié ici : il est référencé
  par chemin relatif + ``sha256`` + ``schema_version`` natif.
- Temps en ticks entiers, ``TICKS_PER_SECOND = 254_016_000_000`` (repris de
  FilmCraft) ; jamais de secondes flottantes.
- Ids opaques stables : préfixe de type + ULID (26 caractères Crockford,
  généré localement, unique entre appareils) ; les ids hérités opaques
  (``clip_01``) restent acceptés à la lecture.
- Révision optimiste : chaque sauvegarde incrémente ``revision`` et pose
  ``parent_revision_hash`` = hash canonique du document remplacé. Un
  écrivain périmé (humain ou IA) est refusé (``ConflictError``), jamais
  écrasé en silence.
- Canonisation du hash définie et versionnée par le schéma : JSON UTF-8,
  clés triées, séparateurs compacts, ``ensure_ascii=False``, flottants
  finis uniquement (représentation ``repr`` Python, aller-retour exact).
- Champs inconnus préservés : la validation ne rejette aucune clé inconnue
  et l'aller-retour lecture/écriture opère sur le dict brut.
- Écriture atomique : fichier temporaire dans le même dossier, ``fsync``,
  ``os.replace``, ``fsync`` du dossier. Un crash ne laisse jamais un
  ``yourcut.json`` tronqué.
- Un ``schema_version`` plus récent que ce build est refusé avec un message
  clair (migrations pas à pas : hors périmètre v1, voir t13-a §3).
"""

import copy
import hashlib
import json
import os
import re
import secrets
import tempfile
import time
from fractions import Fraction
from pathlib import Path

__all__ = [
    "TICKS_PER_SECOND", "MAX_TICKS", "FORMAT", "SCHEMA_VERSION",
    "MASTER_NAME", "ZERO_HASH", "BundleError", "ValidationError",
    "ConflictError", "UnsupportedSchemaError", "new_id", "is_valid_id",
    "seconds_to_ticks", "frames_to_ticks", "ticks_to_seconds",
    "canonical_json", "document_hash", "new_project", "create_bundle",
    "load_bundle", "save_bundle", "register_document", "verify_documents",
    "validate_document", "find_orphans", "sha256_file",
]

TICKS_PER_SECOND = 254_016_000_000
MAX_TICKS = 2**63 - 1  # borne i64 des moteurs Craft
FORMAT = "yourcut.project"
SCHEMA_VERSION = 1
MASTER_NAME = "yourcut.json"
ZERO_HASH = "sha256:" + "0" * 64
GENERATOR = "yourcut-core/1"

_BUNDLE_DIRS = ("documents", "media", "history", "previews")
_ENGINE_EXTENSIONS = {
    "filmcraft": ".fcproj",
    "effectcraft": ".ecproj",
    "soundcraft": ".scraft",
}
_ASSET_KINDS = {"video", "audio", "image", "texte", "lut", "police"}
# Préfixe d'id attendu par section (ids opaques typés).
_ID_PREFIXES = {
    "project": "yc", "documents": "doc", "assets": "asset",
    "timelines": "tl", "clips": "clip", "effects": "fx",
    "captions": "cap", "cues": "cue", "ai_generations": "gen",
}
_SECRET_KEYS = {"api_key", "apikey", "secret", "token", "password",
                "access_token", "private_key"}

_ULID_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_ID_RE = re.compile(r"^[a-z][a-z0-9]*_[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")
_HASH_RE = re.compile(r"^(sha256:)?[0-9a-f]{64}$")
_LANGUAGE_RE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$")


class BundleError(ValueError):
    """Erreur de bundle (lecture, écriture, structure)."""


class ValidationError(BundleError):
    """Le document viole le schéma v1 ou un invariant ; ``issues`` liste tout."""

    def __init__(self, issues):
        self.issues = tuple(issues)
        super().__init__("document yourcut.json invalide :\n- "
                         + "\n- ".join(self.issues))


class ConflictError(BundleError):
    """Révision périmée : le bundle a changé depuis la lecture."""


class UnsupportedSchemaError(BundleError):
    """``schema_version`` plus récent que ce build : refus propre, pas de perte."""


# ---------------------------------------------------------------- ids / ticks

def new_id(prefix):
    """Id opaque stable ``<prefix>_<ULID>`` (48 bits temps + 80 bits hasard)."""
    if not re.fullmatch(r"[a-z][a-z0-9]*", prefix or ""):
        raise BundleError(f"préfixe d'id invalide : {prefix!r}")
    value = (int(time.time() * 1000) & ((1 << 48) - 1)) << 80
    value |= secrets.randbits(80)
    chars = []
    for _ in range(26):
        chars.append(_ULID_ALPHABET[value & 31])
        value >>= 5
    return f"{prefix}_{''.join(reversed(chars))}"


def is_valid_id(value, prefix=None):
    if not isinstance(value, str) or not _ID_RE.match(value):
        return False
    return prefix is None or value.startswith(prefix + "_")


def _check_ticks(value, label="ticks"):
    if isinstance(value, bool) or not isinstance(value, int):
        raise BundleError(f"{label} doit être un entier de ticks : {value!r}")
    if not 0 <= value <= MAX_TICKS:
        raise BundleError(f"{label} hors bornes [0, {MAX_TICKS}] : {value}")
    return value


def seconds_to_ticks(seconds):
    """Secondes exactes (int/Fraction/str décimale) → ticks. Float refusé."""
    if isinstance(seconds, float):
        raise BundleError("secondes flottantes interdites : passer int, "
                          "Fraction ou str décimale")
    try:
        exact = Fraction(seconds)
    except (ValueError, ZeroDivisionError) as exc:
        raise BundleError(f"durée illisible : {seconds!r}") from exc
    ticks = exact * TICKS_PER_SECOND
    if ticks.denominator != 1:
        raise BundleError(f"{seconds!r}s ne tombe pas sur un tick entier")
    return _check_ticks(ticks.numerator)


def frames_to_ticks(frames, fps_num, fps_den=1):
    """Images → ticks à fps rationnel exact (254016000000 est très divisible)."""
    if isinstance(frames, bool) or not isinstance(frames, int) or frames < 0:
        raise BundleError(f"nombre d'images invalide : {frames!r}")
    if not (isinstance(fps_num, int) and isinstance(fps_den, int)
            and fps_num > 0 and fps_den > 0):
        raise BundleError(f"fps rationnel invalide : {fps_num}/{fps_den}")
    ticks = Fraction(frames * fps_den * TICKS_PER_SECOND, fps_num)
    if ticks.denominator != 1:
        raise BundleError("conversion images→ticks non entière à ce fps")
    return _check_ticks(ticks.numerator)


def ticks_to_seconds(ticks):
    """Ticks → secondes exactes (Fraction, jamais float)."""
    return Fraction(_check_ticks(ticks), TICKS_PER_SECOND)


# ------------------------------------------------------- canonisation / hash

def canonical_json(document):
    """Forme canonique v1 servant au hash : clés triées, compact, UTF-8."""
    try:
        text = json.dumps(document, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise BundleError(f"document non sérialisable en JSON canonique : {exc}") from exc
    return text.encode("utf-8")


def document_hash(document):
    """``sha256:<hex>`` du JSON canonique du document maître."""
    return "sha256:" + hashlib.sha256(canonical_json(document)).hexdigest()


def sha256_file(path):
    """Hash hex nu (64 caractères) d'un fichier, lu en flux, jamais modifié."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


# ---------------------------------------------------------------- validation

def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value):
    return (_is_int(value)
            or (isinstance(value, float) and value == value
                and value not in (float("inf"), float("-inf"))))


def _safe_relative_path(value):
    """Chemin relatif au bundle, sans sortie (``..``, absolu, antislash, NUL)."""
    if not isinstance(value, str) or not value or "\x00" in value:
        return False
    if "\\" in value or value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        return False
    parts = value.split("/")
    return all(part not in ("", ".", "..") for part in parts)


def _scan_numbers_and_secrets(node, path, issues, in_ai=False):
    if isinstance(node, float) and not _is_number(node):
        issues.append(f"{path} : flottant non fini interdit")
    elif isinstance(node, dict):
        for key, value in node.items():
            if in_ai and isinstance(key, str) and key.lower() in _SECRET_KEYS:
                issues.append(f"{path}.{key} : secret interdit dans ai_generations")
            if isinstance(key, str) and key.endswith("_ticks"):
                if not _is_int(value) or not 0 <= value <= MAX_TICKS:
                    issues.append(f"{path}.{key} : ticks entiers dans "
                                  f"[0, {MAX_TICKS}] requis, reçu {value!r}")
            _scan_numbers_and_secrets(value, f"{path}.{key}", issues, in_ai)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            _scan_numbers_and_secrets(value, f"{path}[{index}]", issues, in_ai)


def find_orphans(document):
    """Références pendantes (document/asset/clip/effet), sans lever.

    Un document Craft modifié hors YourCut rend des références orphelines :
    c'est un rapport pour réparation assistée, pas un refus d'ouverture
    (t13-b §11) — d'où ``validate_document(..., allow_orphans=True)``.
    """
    if not isinstance(document, dict):
        return ["document : objet JSON requis"]
    orphans = []
    doc_ids = {d.get("id") for d in document.get("documents", [])
               if isinstance(d, dict)}
    asset_ids = {a.get("id") for a in document.get("assets", [])
                 if isinstance(a, dict)}
    effect_ids = {e.get("id") for e in document.get("effects", [])
                  if isinstance(e, dict)}
    clip_ids = set()
    for timeline in document.get("timelines", []):
        if not isinstance(timeline, dict):
            continue
        if timeline.get("document") not in doc_ids:
            orphans.append(f"timelines[{timeline.get('id')}].document "
                           f"introuvable : {timeline.get('document')!r}")
        for clip in timeline.get("clips", []) or []:
            if not isinstance(clip, dict):
                continue
            clip_ids.add(clip.get("id"))
            if clip.get("asset") is not None and clip.get("asset") not in asset_ids:
                orphans.append(f"clip {clip.get('id')} : asset introuvable "
                               f"{clip.get('asset')!r}")
            for fx in clip.get("effects", []) or []:
                if fx not in effect_ids:
                    orphans.append(f"clip {clip.get('id')} : effet introuvable {fx!r}")
    for asset in document.get("assets", []):
        if isinstance(asset, dict):
            for ref in asset.get("craft_refs", []) or []:
                if isinstance(ref, dict) and ref.get("document") not in doc_ids:
                    orphans.append(f"asset {asset.get('id')} : craft_ref document "
                                   f"introuvable {ref.get('document')!r}")
    for effect in document.get("effects", []):
        if isinstance(effect, dict):
            if effect.get("document") not in doc_ids:
                orphans.append(f"effect {effect.get('id')} : document introuvable "
                               f"{effect.get('document')!r}")
            if effect.get("clip") is not None and effect.get("clip") not in clip_ids:
                orphans.append(f"effect {effect.get('id')} : clip introuvable "
                               f"{effect.get('clip')!r}")
    for caption in document.get("captions", []):
        if isinstance(caption, dict) and caption.get("document") not in doc_ids:
            orphans.append(f"caption {caption.get('id')} : document introuvable "
                           f"{caption.get('document')!r}")
    for gen in document.get("ai_generations", []):
        if isinstance(gen, dict) and gen.get("output_asset") is not None \
                and gen.get("output_asset") not in asset_ids:
            orphans.append(f"ai_generation {gen.get('id')} : output_asset "
                           f"introuvable {gen.get('output_asset')!r}")
    return orphans


def validate_document(document, *, allow_orphans=False):
    """Valide schéma v1 + invariants. Lève ``ValidationError`` (toutes les
    fautes) ou ``UnsupportedSchemaError`` si le fichier est plus récent.
    Les clés inconnues sont tolérées et préservées (compatibilité future)."""
    issues = []
    if not isinstance(document, dict):
        raise ValidationError(["racine : objet JSON requis"])
    # Depth guard (iterative): hostile nesting must be a typed refusal,
    # never a RecursionError deep in the validators.
    stack = [(document, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > 64:
            raise ValidationError(["document trop profond (max 64)"])
        if isinstance(node, dict):
            stack.extend((v, depth + 1) for v in node.values())
        elif isinstance(node, list):
            stack.extend((v, depth + 1) for v in node)
    doc = document

    if doc.get("format") != FORMAT:
        issues.append(f"format doit valoir {FORMAT!r}, reçu {doc.get('format')!r}")
    version = doc.get("schema_version")
    if not _is_int(version) or version < 1:
        issues.append(f"schema_version entier ≥ 1 requis, reçu {version!r}")
    elif version > SCHEMA_VERSION:
        raise UnsupportedSchemaError(
            f"projet en schema_version {version}, ce build lit jusqu'à "
            f"{SCHEMA_VERSION} : mettre YourCut à jour, aucun fichier modifié")
    for field in ("generator", "name"):
        if not isinstance(doc.get(field), str) or not doc[field].strip():
            issues.append(f"{field} : chaîne non vide requise")
    if not is_valid_id(doc.get("project_id"), _ID_PREFIXES["project"]):
        issues.append(f"project_id : id {_ID_PREFIXES['project']}_… requis, "
                      f"reçu {doc.get('project_id')!r}")
    if not _is_int(doc.get("revision")) or doc["revision"] < 1:
        issues.append(f"revision : entier ≥ 1 requis, reçu {doc.get('revision')!r}")
    parent = doc.get("parent_revision_hash")
    if not isinstance(parent, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", parent or ""):
        issues.append("parent_revision_hash : 'sha256:' + 64 hex requis")
    elif doc.get("revision") == 1 and parent != ZERO_HASH:
        issues.append("revision 1 : parent_revision_hash doit être le hash zéro")

    settings = doc.get("settings")
    if not isinstance(settings, dict):
        issues.append("settings : objet requis")
    else:
        for field in ("width", "height"):
            if not _is_int(settings.get(field)) or settings[field] <= 0:
                issues.append(f"settings.{field} : entier > 0 requis")
        fps = settings.get("fps")
        if not isinstance(fps, dict) or not _is_int(fps.get("num")) \
                or not _is_int(fps.get("den")) or fps["num"] <= 0 or fps["den"] <= 0:
            issues.append("settings.fps : {num, den} entiers > 0 requis")
        color = settings.get("color")
        if not isinstance(color, dict) \
                or not isinstance(color.get("working"), str) \
                or not isinstance(color.get("output"), str):
            issues.append("settings.color : {working, output} chaînes requises")
        if not isinstance(settings.get("language"), str) \
                or not _LANGUAGE_RE.match(settings["language"]):
            issues.append("settings.language : étiquette BCP-47 requise")
        if not isinstance(settings.get("export_preset"), str):
            issues.append("settings.export_preset : chaîne requise")

    sections = {}
    for name in ("documents", "assets", "timelines", "effects",
                 "captions", "ai_generations"):
        value = doc.get(name)
        if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
            issues.append(f"{name} : liste d'objets requise")
            value = []
        sections[name] = value

    seen_ids = {}

    def claim_id(value, section, where):
        prefix = _ID_PREFIXES[section]
        if not is_valid_id(value, prefix):
            issues.append(f"{where} : id {prefix}_… requis, reçu {value!r}")
        elif value in seen_ids:
            issues.append(f"{where} : id dupliqué {value!r} (déjà {seen_ids[value]})")
        else:
            seen_ids[value] = where

    if is_valid_id(doc.get("project_id")):
        seen_ids[doc["project_id"]] = "project_id"

    seen_paths = set()
    for entry in sections["documents"]:
        where = f"documents[{entry.get('id')}]"
        claim_id(entry.get("id"), "documents", where)
        if entry.get("path") in seen_paths:
            issues.append(f"{where}.path : document déjà référencé "
                          f"{entry.get('path')!r}")
        seen_paths.add(entry.get("path"))
        if not isinstance(entry.get("engine"), str) or not entry["engine"]:
            issues.append(f"{where}.engine : chaîne non vide requise")
        if not _safe_relative_path(entry.get("path")):
            issues.append(f"{where}.path : chemin relatif sans '..' requis, "
                          f"reçu {entry.get('path')!r}")
        elif entry.get("engine") in _ENGINE_EXTENSIONS and not \
                entry["path"].endswith(_ENGINE_EXTENSIONS[entry["engine"]]):
            issues.append(f"{where}.path : extension "
                          f"{_ENGINE_EXTENSIONS[entry['engine']]} attendue pour "
                          f"{entry['engine']}")
        if not isinstance(entry.get("sha256"), str) \
                or not _HASH_RE.match(entry["sha256"]):
            issues.append(f"{where}.sha256 : 64 hex (préfixe sha256: toléré) requis")
        if "schema_version" in entry and entry["schema_version"] is not None \
                and (not _is_int(entry["schema_version"])
                     or entry["schema_version"] < 1):
            issues.append(f"{where}.schema_version : entier ≥ 1 ou null")
        if not isinstance(entry.get("role"), str):
            issues.append(f"{where}.role : chaîne requise")

    for entry in sections["assets"]:
        where = f"assets[{entry.get('id')}]"
        claim_id(entry.get("id"), "assets", where)
        if entry.get("kind") not in _ASSET_KINDS:
            issues.append(f"{where}.kind : un de {sorted(_ASSET_KINDS)} requis")
        if not isinstance(entry.get("sha256"), str) \
                or not _HASH_RE.match(entry["sha256"]):
            issues.append(f"{where}.sha256 : 64 hex requis")
        paths = entry.get("paths", [])
        if not isinstance(paths, list) \
                or not all(_safe_relative_path(p) for p in paths):
            issues.append(f"{where}.paths : chemins relatifs sans '..' requis")
        for field in ("probe", "rights"):
            if field in entry and not isinstance(entry[field], dict):
                issues.append(f"{where}.{field} : objet requis")
        refs = entry.get("craft_refs", [])
        if not isinstance(refs, list):
            issues.append(f"{where}.craft_refs : liste requise")
        else:
            for ref in refs:
                if not isinstance(ref, dict) or "document" not in ref \
                        or "item_id" not in ref:
                    issues.append(f"{where}.craft_refs[] : "
                                  "{document, item_id} requis")
                elif "fingerprint" in ref and not (
                        isinstance(ref["fingerprint"], str)
                        and _HASH_RE.match(ref["fingerprint"])):
                    issues.append(f"{where}.craft_refs[].fingerprint : "
                                  "hash sha256 requis")

    for timeline in sections["timelines"]:
        where = f"timelines[{timeline.get('id')}]"
        claim_id(timeline.get("id"), "timelines", where)
        if not isinstance(timeline.get("name"), str):
            issues.append(f"{where}.name : chaîne requise")
        if not isinstance(timeline.get("sequence_id"), (str, int)) \
                or isinstance(timeline.get("sequence_id"), bool):
            issues.append(f"{where}.sequence_id : id natif (chaîne/entier) requis")
        clips = timeline.get("clips", [])
        if not isinstance(clips, list) or not all(isinstance(c, dict) for c in clips):
            issues.append(f"{where}.clips : liste d'objets requise")
            continue
        for clip in clips:
            cwhere = f"clips[{clip.get('id')}]"
            claim_id(clip.get("id"), "clips", cwhere)
            for field in ("start_ticks", "source_in_ticks"):
                if not _is_int(clip.get(field)) or clip[field] < 0:
                    issues.append(f"{cwhere}.{field} : ticks entiers ≥ 0 requis")
            if not _is_int(clip.get("duration_ticks")) or clip["duration_ticks"] <= 0:
                issues.append(f"{cwhere}.duration_ticks : entier > 0 requis")
            speed = clip.get("speed", 1)
            if isinstance(speed, dict):
                ok = _is_int(speed.get("num")) and _is_int(speed.get("den")) \
                    and speed["num"] > 0 and speed["den"] > 0
            else:
                ok = _is_number(speed) and speed > 0
            if not ok:
                issues.append(f"{cwhere}.speed : nombre > 0 ou {{num, den}} requis")
            if not isinstance(clip.get("effects", []), list):
                issues.append(f"{cwhere}.effects : liste d'ids requise")

    for entry in sections["effects"]:
        where = f"effects[{entry.get('id')}]"
        claim_id(entry.get("id"), "effects", where)
        for field in ("engine", "effect"):
            if not isinstance(entry.get(field), str) or not entry[field]:
                issues.append(f"{where}.{field} : chaîne non vide requise")
        params = entry.get("params", {})
        if not isinstance(params, dict):
            issues.append(f"{where}.params : objet requis")
        else:
            for key, param in params.items():
                if isinstance(param, dict) and "keyframes" in param:
                    frames = param["keyframes"]
                    if not isinstance(frames, list):
                        issues.append(f"{where}.params.{key}.keyframes : liste requise")
                        continue
                    ticks = [f.get("ticks") for f in frames if isinstance(f, dict)]
                    if len(ticks) != len(frames) or not all(
                            _is_int(t) and t >= 0 for t in ticks) \
                            or ticks != sorted(ticks):
                        issues.append(f"{where}.params.{key}.keyframes : "
                                      "ticks entiers ≥ 0 triés requis")

    for entry in sections["captions"]:
        where = f"captions[{entry.get('id')}]"
        claim_id(entry.get("id"), "captions", where)
        if not isinstance(entry.get("language"), str) \
                or not _LANGUAGE_RE.match(entry["language"]):
            issues.append(f"{where}.language : étiquette BCP-47 requise")
        cues = entry.get("cues", [])
        if not isinstance(cues, list) or not all(isinstance(c, dict) for c in cues):
            issues.append(f"{where}.cues : liste d'objets requise")
            continue
        previous_end = None
        for cue in cues:
            qwhere = f"cues[{cue.get('id')}]"
            claim_id(cue.get("id"), "cues", qwhere)
            start, end = cue.get("start_ticks"), cue.get("end_ticks")
            if not _is_int(start) or not _is_int(end) or not 0 <= start < end:
                issues.append(f"{qwhere} : 0 ≤ start_ticks < end_ticks requis")
                continue
            if previous_end is not None and start < previous_end:
                issues.append(f"{qwhere} : cues triées non chevauchantes requises")
            previous_end = max(previous_end or 0, end)
            if not isinstance(cue.get("text"), str):
                issues.append(f"{qwhere}.text : chaîne requise")
            for word in cue.get("words", []) or []:
                if not isinstance(word, dict) \
                        or not _is_int(word.get("start_ticks")) \
                        or not _is_int(word.get("end_ticks")) \
                        or not start <= word["start_ticks"] <= word["end_ticks"] <= end:
                    issues.append(f"{qwhere}.words[] : bornes dans la cue requises")
                elif "confidence" in word and not (
                        _is_number(word["confidence"])
                        and 0 <= word["confidence"] <= 1):
                    issues.append(f"{qwhere}.words[].confidence : [0, 1] requis")

    for entry in sections["ai_generations"]:
        where = f"ai_generations[{entry.get('id')}]"
        claim_id(entry.get("id"), "ai_generations", where)
        for field in ("kind", "provider", "model", "created_at"):
            if not isinstance(entry.get(field), str) or not entry[field]:
                issues.append(f"{where}.{field} : chaîne non vide requise")
        if not isinstance(entry.get("prompt_hash"), str) \
                or not _HASH_RE.match(entry["prompt_hash"]):
            issues.append(f"{where}.prompt_hash : hash sha256 requis "
                          "(prompt clair seulement si autorisé, hors hash)")
        if entry.get("approved_by") is not None \
                and not isinstance(entry.get("approved_by"), str):
            issues.append(f"{where}.approved_by : chaîne ou null")

    history = doc.get("history")
    if not isinstance(history, dict) \
            or not _safe_relative_path(history.get("journal_path")):
        issues.append("history : {head, journal_path relatif} requis")

    extensions = doc.get("extensions")
    if not isinstance(extensions, dict):
        issues.append("extensions : objet requis")
    else:
        for key in extensions:
            if not isinstance(key, str) or "." not in key:
                issues.append(f"extensions[{key!r}] : clé namespacée "
                              "'auteur.nom' requise (anti-collision)")

    _scan_numbers_and_secrets(doc, "$", issues)
    _scan_numbers_and_secrets(sections["ai_generations"],
                              "$.ai_generations", issues, in_ai=True)

    if not allow_orphans:
        issues.extend(find_orphans(doc))
    if issues:
        # dédoublonne en gardant l'ordre (le scan ticks recoupe les contrôles)
        raise ValidationError(list(dict.fromkeys(issues)))


# ------------------------------------------------------------------- bundle

def _master_path(bundle_path):
    path = Path(bundle_path)
    return path if path.name == MASTER_NAME else path / MASTER_NAME


def _atomic_write(path, data):
    """Écriture atomique : temp même dossier → fsync → replace → fsync dossier."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent),
                                    prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    try:  # fsync du dossier : durabilité du rename (best effort Windows)
        dir_fd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:
        pass


def new_project(name, *, settings=None, project_id=None, generator=GENERATOR):
    """Document maître v1 vierge, révision 1, parent = hash zéro."""
    merged = {
        "width": 1920, "height": 1080, "fps": {"num": 30, "den": 1},
        "color": {"working": "rec709", "output": "rec709"},
        "language": "fr", "export_preset": "default",
    }
    if settings:
        merged.update(copy.deepcopy(settings))
    document = {
        "format": FORMAT,
        "schema_version": SCHEMA_VERSION,
        "generator": generator,
        "project_id": project_id or new_id(_ID_PREFIXES["project"]),
        "name": name,
        "revision": 1,
        "parent_revision_hash": ZERO_HASH,
        "settings": merged,
        "documents": [], "assets": [], "timelines": [], "effects": [],
        "captions": [], "ai_generations": [],
        "history": {"head": None, "journal_path": "history/journal.jsonl"},
        "extensions": {},
    }
    validate_document(document)
    return document


def create_bundle(bundle_path, name, *, settings=None):
    """Crée ``<bundle>/`` (documents/, media/, history/, previews/) + maître.

    Refuse d'écraser un bundle existant. Retourne le document écrit.
    """
    root = Path(bundle_path)
    master = _master_path(root)
    if master.exists():
        raise BundleError(f"bundle déjà existant : {master}")
    for dirname in _BUNDLE_DIRS:
        (root / dirname).mkdir(parents=True, exist_ok=True)
    journal = root / "history" / "journal.jsonl"
    if not journal.exists():
        journal.touch()
    return save_bundle(root, new_project(name, settings=settings))


def load_bundle(bundle_path, *, allow_orphans=False):
    """Lit et valide ``yourcut.json``. Ne touche à aucun document Craft."""
    master = _master_path(bundle_path)
    try:
        raw = master.read_bytes()
    except OSError as exc:
        raise BundleError("bundle illisible") from None
    def _no_duplicates(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("clé JSON dupliquée")
            obj[key] = value
        return obj

    try:
        text = raw.decode("utf-8")
        # Depth guard before the recursive parser/validator.
        depth = 0
        in_string = False
        escaped = False
        for ch in text:
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
            elif ch == '"':
                in_string = True
            elif ch in "[{":
                depth += 1
                if depth > 64:
                    raise ValueError("JSON trop profond")
            elif ch in "]}":
                depth -= 1
        document = json.loads(text, object_pairs_hook=_no_duplicates)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError):
        raise BundleError("bundle : JSON invalide ou hostile") from None
    validate_document(document, allow_orphans=allow_orphans)
    return document


def save_bundle(bundle_path, document, *, expected_hash=None):
    """Sauvegarde atomique avec révision optimiste ; retourne le doc écrit.

    - Premier enregistrement : ``document`` doit être en révision 1.
    - Ensuite : ``document.revision`` doit égaler la révision sur disque
      (et ``expected_hash``, si fourni, le hash du document sur disque) ;
      la copie écrite passe en ``revision + 1`` avec
      ``parent_revision_hash`` = hash du document remplacé.
    - En cas de conflit, rien n'est écrit.
    """
    master = _master_path(bundle_path)
    written = copy.deepcopy(document)
    if master.exists():
        current = load_bundle(master.parent, allow_orphans=True)
        current_hash = document_hash(current)
        if expected_hash is not None and expected_hash != current_hash:
            raise ConflictError(
                "le bundle a changé depuis la lecture "
                f"(hash attendu {expected_hash}, actuel {current_hash}) : "
                "relire avant d'écrire")
        if document.get("project_id") != current.get("project_id"):
            raise ConflictError("project_id différent du bundle sur disque : "
                                "refus d'écraser un autre projet")
        if document.get("revision") != current.get("revision"):
            raise ConflictError(
                f"révision périmée : document en révision "
                f"{document.get('revision')}, disque en révision "
                f"{current.get('revision')} : relire avant d'écrire")
        written["revision"] = current["revision"] + 1
        written["parent_revision_hash"] = current_hash
    else:
        if expected_hash is not None:
            raise ConflictError("expected_hash fourni mais aucun bundle sur disque")
        if document.get("revision") != 1:
            raise BundleError("premier enregistrement : révision 1 requise, "
                              f"reçu {document.get('revision')!r}")
        written["parent_revision_hash"] = ZERO_HASH
    validate_document(written, allow_orphans=True)
    payload = (json.dumps(written, ensure_ascii=False, indent=2,
                          sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
    _atomic_write(master, payload)
    return written


def register_document(bundle_path, document, *, engine, path, role,
                      schema_version=None, document_id=None):
    """Référence un document Craft **intact** dans le maître (copie retournée).

    Calcule le ``sha256`` du fichier sans le parser ni le modifier, refuse
    les chemins sortant du bundle (y compris par lien symbolique), les ids
    et chemins déjà référencés, et l'extension incohérente avec le moteur.
    N'écrit rien sur disque : passer le résultat à ``save_bundle``.
    """
    root = Path(bundle_path)
    if not _safe_relative_path(path):
        raise BundleError(f"chemin de document non relatif au bundle : {path!r}")
    target = root / path
    if not target.is_file():
        raise BundleError(f"document Craft introuvable : {target}")
    if not target.resolve().is_relative_to(root.resolve()):
        raise BundleError(f"document hors bundle (lien symbolique ?) : {path}")
    if engine in _ENGINE_EXTENSIONS \
            and not path.endswith(_ENGINE_EXTENSIONS[engine]):
        raise BundleError(f"extension {_ENGINE_EXTENSIONS[engine]} attendue "
                          f"pour {engine} : {path}")
    updated = copy.deepcopy(document)
    entry = {
        "id": document_id or new_id(_ID_PREFIXES["documents"]),
        "engine": engine,
        "path": path,
        "schema_version": schema_version,
        "sha256": sha256_file(target),
        "role": role,
    }
    if any(d.get("path") == path for d in updated.get("documents", [])):
        raise BundleError(f"document déjà référencé : {path}")
    updated.setdefault("documents", []).append(entry)
    validate_document(updated, allow_orphans=True)
    return updated


def verify_documents(bundle_path, document):
    """État d'intégrité des documents Craft référencés, sans rien modifier.

    Retourne une liste de ``{id, path, status, expected, actual}`` avec
    ``status`` ∈ ``ok | missing | hash_mismatch | outside_bundle``. Un hash
    différent signale une modification hors YourCut (légitime) ou une
    corruption : à l'appelant de décider, jamais de réassignation silencieuse.
    """
    root = Path(bundle_path)
    report = []
    for entry in document.get("documents", []):
        rel = entry.get("path", "")
        expected = (entry.get("sha256") or "").removeprefix("sha256:")
        target = root / rel
        if not _safe_relative_path(rel) \
                or (target.exists()
                    and not target.resolve().is_relative_to(root.resolve())):
            status, actual = "outside_bundle", None
        elif not target.is_file():
            status, actual = "missing", None
        else:
            actual = sha256_file(target)
            status = "ok" if actual == expected else "hash_mismatch"
        report.append({"id": entry.get("id"), "path": rel, "status": status,
                       "expected": expected, "actual": actual})
    return report
