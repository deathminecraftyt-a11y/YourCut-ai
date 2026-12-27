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
- Verrou projet inter-processus (``.yourcut.json.lock``) autour de
  création/sauvegarde : le contrôle de révision et l'écriture sont une
  seule section critique, deux écrivains sur la même révision ne peuvent
  pas tous deux réussir. Maître et dossiers internes symboliques refusés.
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

try:
    from .journal import JournalError, file_lock
except ImportError:  # module chargé par fichier / top-level (tests)
    try:
        from journal import JournalError, file_lock  # type: ignore
    except ImportError:
        import importlib.util as _ilu
        import sys as _sys
        _spec = _ilu.spec_from_file_location(
            "_yourcut_core_journal",
            Path(__file__).resolve().parent / "journal.py")
        _journal = _ilu.module_from_spec(_spec)
        _sys.modules.setdefault(_spec.name, _journal)
        _spec.loader.exec_module(_journal)
        JournalError, file_lock = _journal.JournalError, _journal.file_lock

try:
    from . import durability
except ImportError:  # module chargé par fichier / top-level (tests)
    try:
        import durability  # type: ignore
    except ImportError:
        import importlib.util as _ilu_d
        import sys as _sys_d
        _spec_d = _ilu_d.spec_from_file_location(
            "_yourcut_core_durability",
            Path(__file__).resolve().parent / "durability.py")
        durability = _ilu_d.module_from_spec(_spec_d)
        _sys_d.modules.setdefault(_spec_d.name, durability)
        _spec_d.loader.exec_module(durability)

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
_ASSET_KINDS = {"video", "audio", "image", "texte", "lut",
                "police", "transition", "modele",
                "modele3d", "plugin"}  # ids 63/64 + 65 z06 + 62 z14
# Préfixe d'id attendu par section (ids opaques typés).
_ID_PREFIXES = {
    "project": "yc", "documents": "doc", "assets": "asset",
    "timelines": "tl", "clips": "clip", "effects": "fx",
    "captions": "cap", "cues": "cue", "ai_generations": "gen",
    "transitions": "tr", "texts": "txt",
}
# Mêmes enums fermés que core/operations.py (transitions, titres,
# keyframes) ; sections transitions/texts optionnelles à la lecture
# (absence = vide, bundles d'avant ces kinds inchangés).
_TRANSITION_KINDS = {"cut", "crossfade", "fade_to_black", "fade_to_white",
                     "dip_to_color", "wipe", "slide", "zoom"}
_DIRECTIONS = {"left", "right", "up", "down"}
# Couleur dip_to_color (D4b 2026-12-23) : #RRGGBB strict, requise ssi
# dip_to_color dans les bundles écrits par l'app ; un bundle legacy
# dip_to_color sans couleur reste LISIBLE (le rendu le refuse
# explicitement) mais toute couleur présente doit être valide et
# réservée à dip_to_color.
_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_TEXT_POSITIONS = {"center", "lower_third", "top"}
_TEXT_TEMPLATES = {"title-royal-center", "title-royal-chapter",
                   "lower-third-royal-glass", "lower-third-royal-pill",
                   "outro-royal-cta", "outro-royal-credits"}
_INTERPOLATIONS = {"linear", "hold", "bezier",
                   "ease_in", "ease_out", "ease_in_out"}
# Bornes value_milli par propriété keyframable (value x 1000).
_KEYFRAME_VALUE_MILLI_BOUNDS = {
    "opacity": (0, 1000), "intensity": (0, 1000), "scale": (10, 10000),
    "x": (-2000, 2000), "y": (-2000, 2000),
    "rotation": (-360000, 360000), "gain_db": (-60000, 12000)}
# Candidate 357 : masque circulaire animé, frame bundle
# {ticks, mask_milli: {cx, cy, radius, feather, opacity, expansion},
# mask_mode, interpolation} — jamais value_milli sur mask, jamais
# mask_milli/mask_mode ailleurs. Bornes milli = core.operations.
_MASK_MILLI_BOUNDS = {
    "cx": (0, 1000), "cy": (0, 1000), "radius": (1, 750),
    "feather": (0, 500), "opacity": (0, 1000),
    "expansion": (-250, 250)}
_MASK_MODES = {"add", "subtract"}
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
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                 | getattr(os, "O_NONBLOCK", 0))
    try:
        import stat as _stat
        if not _stat.S_ISREG(os.fstat(fd).st_mode):
            raise BundleError("fichier non régulier refusé")
        while True:
            chunk = os.read(fd, 1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    finally:
        os.close(fd)
    return digest.hexdigest()


# ---------------------------------------------------------------- validation

def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value):
    return (_is_int(value)
            or (isinstance(value, float) and value == value
                and value not in (float("inf"), float("-inf"))))


_WINDOWS_RESERVED = {"con", "prn", "aux", "nul"} | {
    f"{prefix}{i}" for prefix in ("com", "lpt") for i in range(1, 10)}


def _safe_relative_path(value):
    """Chemin relatif au bundle, sans sortie ni divergence de parseur.

    Refuse ``..``, absolu, antislash, ``:`` (lecteur/ADS Windows),
    contrôles, encodages ``%xx``, noms réservés Windows et point/espace
    final (troncature Windows) : le même nom désigne le même fichier
    sur tous les OS."""
    if not isinstance(value, str) or not value or len(value) > 1024:
        return False
    if "\\" in value or ":" in value or value.startswith("/") \
            or value.endswith("/") or re.search(r"%[0-9a-fA-F]{2}", value):
        return False
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in value):
        return False
    for part in value.split("/"):
        if part in ("", ".", "..") or part.endswith((".", " ")) \
                or len(part.encode("utf-8")) > 255 \
                or part.split(".", 1)[0].casefold() in _WINDOWS_RESERVED:
            return False
    return True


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
    for transition in document.get("transitions", []) or []:
        if not isinstance(transition, dict):
            continue
        for field in ("from_clip", "to_clip"):
            if transition.get(field) not in clip_ids:
                orphans.append(
                    f"transition {transition.get('id')} : {field} "
                    f"introuvable {transition.get(field)!r}")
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
        # L15 : mode de lecture proxies, optionnel (anciens bundles
        # valides inchangés), enum fermé si présent. hires = palier
        # haute résolution lié (lot wave23, id 1139).
        if "proxy_mode" in settings and settings["proxy_mode"] \
                not in ("proxy", "original", "hires"):
            issues.append(
                "settings.proxy_mode : proxy|original|hires requis")
        # Lot wave04 (108) : proxy automatique à l'import, optionnel.
        if "proxy_auto_on_import" in settings and not isinstance(
                settings["proxy_auto_on_import"], bool):
            issues.append(
                "settings.proxy_auto_on_import : booléen requis")

    sections = {}
    for name in ("documents", "assets", "timelines", "effects",
                 "captions", "ai_generations"):
        value = doc.get(name)
        if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
            issues.append(f"{name} : liste d'objets requise")
            value = []
        sections[name] = value
    for name in ("transitions", "texts"):
        value = doc.get(name, [])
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
        # audio_only (P1-7) : son seul, image interdite. Booléen
        # strict et kind audio obligatoire ; le verrou de piste est
        # vérifié plus bas, clips connus.
        if "audio_only" in entry and (
                not isinstance(entry["audio_only"], bool)
                or (entry["audio_only"] and entry.get("kind") != "audio")):
            issues.append(
                f"{where}.audio_only : booléen requis, kind audio "
                "obligatoire si true")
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
        # L15 : enregistrement proxy optionnel, confiné sous
        # proxies/, hash fermés, dimensions > 0. Anciens bundles
        # sans proxy : valides inchangés.
        if "proxy" in entry:
            proxy = entry["proxy"]
            if not isinstance(proxy, dict):
                issues.append(f"{where}.proxy : objet requis")
            else:
                ppath = proxy.get("path")
                if not _safe_relative_path(ppath) or not str(
                        ppath).startswith("proxies/"):
                    issues.append(
                        f"{where}.proxy.path : chemin relatif "
                        "sous proxies/ requis")
                for field in ("sha256", "source_sha256"):
                    if not isinstance(proxy.get(field), str) \
                            or not _HASH_RE.match(proxy[field]):
                        issues.append(
                            f"{where}.proxy.{field} : 64 hex requis")
                if not isinstance(proxy.get("preset"), str) \
                        or not proxy["preset"]:
                    issues.append(
                        f"{where}.proxy.preset : chaîne requise")
                for field in ("width", "height"):
                    if not _is_int(proxy.get(field)) \
                            or proxy[field] <= 0:
                        issues.append(
                            f"{where}.proxy.{field} : entier > 0 "
                            "requis")
        # Preuve de licence complète (§2) : si une URL source est
        # portée, la preuve entière doit être valide (source, auteur,
        # licence, crédit si attribution exigée, date). Les anciens
        # rights partiels ({licence}) restent acceptés à la lecture.
        _rights = entry.get("rights")
        if isinstance(_rights, dict) and _rights.get("source_url"):
            try:
                from .rights import RightsError, validate_rights
            except ImportError:  # chargé par fichier (tests)
                import importlib.util as _ilu_b
                import sys as _sys_b
                _spec_b = _ilu_b.spec_from_file_location(
                    "_yourcut_core_rights_b",
                    Path(__file__).resolve().parent / "rights.py")
                _mod_b = _ilu_b.module_from_spec(_spec_b)
                _sys_b.modules.setdefault(_spec_b.name, _mod_b)
                _spec_b.loader.exec_module(_mod_b)
                RightsError = _mod_b.RightsError
                validate_rights = _mod_b.validate_rights
            _proof = {k: v for k, v in _rights.items()
                      if k not in ("sha256", "imported_at")}
            try:
                validate_rights(_proof)
            except RightsError as exc:
                issues.append(f"{where}.rights : {exc}")
            if _rights.get("sha256") and str(
                    _rights["sha256"]).removeprefix("sha256:") != str(
                    entry.get("sha256") or "").removeprefix("sha256:"):
                issues.append(
                    f"{where}.rights.sha256 : différent du hash asset")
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
                    for frame in frames:
                        if not isinstance(frame, dict):
                            continue
                        if "interpolation" in frame and \
                                frame["interpolation"] not in _INTERPOLATIONS:
                            issues.append(
                                f"{where}.params.{key}.keyframes[]"
                                ".interpolation : un de "
                                f"{sorted(_INTERPOLATIONS)} requis")
                        # Candidates 356+357 : frame couleur =
                        # color_rgb [R,G,B] entiers, frame masque =
                        # mask_milli borné + mask_mode, jamais
                        # value_milli ; et inversement ailleurs.
                        if key == "color":
                            rgb = frame.get("color_rgb")
                            if "value_milli" in frame or not (
                                    isinstance(rgb, list)
                                    and len(rgb) == 3 and all(
                                        _is_int(c) and 0 <= c <= 255
                                        for c in rgb)):
                                issues.append(
                                    f"{where}.params.{key}.keyframes[]"
                                    ".color_rgb : [R,G,B] entiers "
                                    "0..255 requis, value_milli "
                                    "interdit")
                        elif key == "mask":
                            milli = frame.get("mask_milli")
                            if "value_milli" in frame or not isinstance(
                                    milli, dict) or set(milli) != set(
                                    _MASK_MILLI_BOUNDS) or any(
                                    not _is_int(milli[field]) or not
                                    _MASK_MILLI_BOUNDS[field][0]
                                    <= milli[field]
                                    <= _MASK_MILLI_BOUNDS[field][1]
                                    for field in _MASK_MILLI_BOUNDS) \
                                    or milli["radius"] \
                                    + milli["expansion"] <= 10 \
                                    or frame.get("mask_mode") \
                                    not in _MASK_MODES:
                                issues.append(
                                    f"{where}.params.mask.keyframes[]"
                                    " : mask_milli borné + mask_mode "
                                    "add/subtract requis, value_milli "
                                    "interdit")
                        elif "color_rgb" in frame \
                                or "mask_milli" in frame \
                                or "mask_mode" in frame:
                            issues.append(
                                f"{where}.params.{key}.keyframes[]"
                                " : color_rgb/mask_milli/mask_mode "
                                "réservés à color/mask")
                        if "value_milli" in frame and key != "mask":
                            bounds = _KEYFRAME_VALUE_MILLI_BOUNDS.get(key)
                            if not _is_int(frame["value_milli"]) or (
                                    bounds is not None and not
                                    bounds[0] <= frame["value_milli"]
                                    <= bounds[1]):
                                issues.append(
                                    f"{where}.params.{key}.keyframes[]"
                                    ".value_milli : entier borné requis"
                                    + (f" [{bounds[0]}, {bounds[1]}]"
                                       if bounds else ""))

    clip_by_id = {}
    for timeline in sections["timelines"]:
        for clip in timeline.get("clips", []) or []:
            if isinstance(clip, dict):
                clip_by_id[clip.get("id")] = (timeline.get("id"), clip)
    # Verrou de piste audio-only (P1-7) : un asset son-seul (mp4 dont
    # les images sont interdites, cas Gojo) n'est valide que sur une
    # piste audio A1/A2… ; V1 ou piste inconnue = document invalide,
    # jamais une image montrée en silence. Règle partagée :
    # core.audio_only (import paresseux, module chargé aussi en
    # top-level par certains tests).
    try:
        from .audio_only import placement_violations as _ao_violations
    except ImportError:  # pragma: no cover - chargement top-level
        from audio_only import placement_violations as _ao_violations  # type: ignore
    for violation in _ao_violations(doc):
        issues.append(
            f"clips[{violation['clip_id']}] : asset audio-only "
            f"{violation['asset_id']} sur piste "
            f"{violation['track']!r} (rôle {violation['track_role']}) "
            "— image interdite, piste audio A1/A2… obligatoire")
    seen_pairs = set()
    for entry in sections["transitions"]:
        where = f"transitions[{entry.get('id')}]"
        claim_id(entry.get("id"), "transitions", where)
        kind, duration = entry.get("kind"), entry.get("duration_ticks")
        if kind not in _TRANSITION_KINDS:
            issues.append(f"{where}.kind : un de "
                          f"{sorted(_TRANSITION_KINDS)} requis")
        if not _is_int(duration) or not 0 <= duration <= MAX_TICKS:
            issues.append(f"{where}.duration_ticks : entier ≥ 0 requis")
        elif kind in _TRANSITION_KINDS and (kind == "cut") != (duration == 0):
            issues.append(f"{where} : cut <=> duration_ticks == 0 requis")
        if kind in ("wipe", "slide"):
            if entry.get("direction") not in _DIRECTIONS:
                issues.append(f"{where}.direction : un de "
                              f"{sorted(_DIRECTIONS)} requis")
        elif "direction" in entry:
            issues.append(f"{where}.direction : interdite pour {kind}")
        if "color" in entry:
            if kind != "dip_to_color":
                issues.append(f"{where}.color : interdite pour {kind}")
            elif not isinstance(entry["color"], str) \
                    or not _COLOR_RE.match(entry["color"]):
                issues.append(f"{where}.color : #RRGGBB requis")
        pair = (entry.get("from_clip"), entry.get("to_clip"))
        if pair in seen_pairs:
            issues.append(f"{where} : paire de clips déjà en transition")
        seen_pairs.add(pair)
        src, dst = clip_by_id.get(pair[0]), clip_by_id.get(pair[1])
        if src is not None and dst is not None:
            if pair[0] == pair[1] or src[0] != dst[0]:
                issues.append(f"{where} : clips distincts de la même "
                              "timeline requis")
            elif _is_int(src[1].get("start_ticks")) \
                    and _is_int(src[1].get("duration_ticks")) \
                    and _is_int(dst[1].get("start_ticks")) \
                    and src[1]["start_ticks"] + src[1]["duration_ticks"] \
                    != dst[1]["start_ticks"]:
                issues.append(f"{where} : clips non adjacents")
            elif _is_int(duration) and _is_int(src[1].get("duration_ticks")) \
                    and _is_int(dst[1].get("duration_ticks")) and duration > min(
                        src[1]["duration_ticks"], dst[1]["duration_ticks"]):
                issues.append(f"{where}.duration_ticks : > plus petit "
                              "des deux clips")

    texts_by_track = {}
    for entry in sections["texts"]:
        where = f"texts[{entry.get('id')}]"
        claim_id(entry.get("id"), "texts", where)
        if not isinstance(entry.get("track"), str) or not entry["track"]:
            issues.append(f"{where}.track : chaîne non vide requise")
        start, end = entry.get("start_ticks"), entry.get("end_ticks")
        if not _is_int(start) or not _is_int(end) \
                or not 0 <= start < end <= MAX_TICKS:
            issues.append(f"{where} : 0 ≤ start_ticks < end_ticks requis")
        else:
            texts_by_track.setdefault(entry.get("track"), []).append(
                (start, end, entry.get("id")))
        if not isinstance(entry.get("text"), str) \
                or not entry["text"].strip() or len(entry["text"]) > 500:
            issues.append(f"{where}.text : chaîne non vide ≤ 500 requise")
        if "template" in entry and entry["template"] not in _TEXT_TEMPLATES:
            issues.append(f"{where}.template : un de "
                          f"{sorted(_TEXT_TEMPLATES)} requis")
        if "position" in entry and entry["position"] not in _TEXT_POSITIONS:
            issues.append(f"{where}.position : un de "
                          f"{sorted(_TEXT_POSITIONS)} requis")
        if "reveal" in entry and entry["reveal"] not in (
                "word_by_word", "pop"):
            issues.append(f"{where}.reveal : 'word_by_word' ou "
                          "'pop' requis")
        if "reveal_frames" in entry and (
                not _is_int(entry["reveal_frames"])
                or not 1 <= entry["reveal_frames"] <= 120):
            issues.append(f"{where}.reveal_frames : entier "
                          "[1, 120] requis")
        if "pop_frames" in entry and (
                not _is_int(entry["pop_frames"])
                or not 1 <= entry["pop_frames"] <= 120):
            issues.append(f"{where}.pop_frames : entier "
                          "[1, 120] requis")
        for _key, _lo, _hi in (("pop_scale", 0.1, 2),
                               ("pop_overshoot", 0, 0.5)):
            if _key in entry and (
                    isinstance(entry[_key], bool)
                    or not isinstance(entry[_key], (int, float))
                    or not _lo <= entry[_key] <= _hi):
                issues.append(f"{where}.{_key} : nombre "
                              f"[{_lo} ; {_hi}] requis")
        if "pop_easing" in entry and entry["pop_easing"] not in (
                "linear", "ease_in", "ease_out", "ease_in_out"):
            issues.append(f"{where}.pop_easing : easing fermé "
                          "requis")
        # Vague 26 : style de texte borné (mêmes bornes que core).
        if "letter_spacing_px" in entry and (
                not _is_int(entry["letter_spacing_px"])
                or not 0 <= entry["letter_spacing_px"] <= 40):
            issues.append(f"{where}.letter_spacing_px : entier "
                          "[0, 40] requis")
        if "text_align" in entry and entry["text_align"] not in (
                "left", "center", "right"):
            issues.append(f"{where}.text_align : alignement fermé "
                          "requis")
        if "text_color" in entry and entry["text_color"] not in (
                "white", "royal_blue", "yellow", "red", "black"):
            issues.append(f"{where}.text_color : couleur fermée "
                          "requise")
        for _key in ("stroke_width_px", "shadow_depth_px"):
            if _key in entry and (
                    not _is_int(entry[_key])
                    or not 0 <= entry[_key] <= 12):
                issues.append(f"{where}.{_key} : entier [0, 12] "
                              "requis")
        # Vague 27 : police/taille/graisse bornées.
        if "font_family" in entry and entry["font_family"] not in (
                "sans", "serif", "mono"):
            issues.append(f"{where}.font_family : famille fermée "
                          "requise")
        if "font_size_px" in entry and (
                not _is_int(entry["font_size_px"])
                or not 12 <= entry["font_size_px"] <= 160):
            issues.append(f"{where}.font_size_px : entier "
                          "[12, 160] requis")
        if "font_weight" in entry and entry["font_weight"] not in (
                "normal", "bold"):
            issues.append(f"{where}.font_weight : graisse fermée "
                          "requise")
        # Vague 28 : espacement lignes/dégradé/reflet bornés.
        if "line_spacing_px" in entry and (
                not _is_int(entry["line_spacing_px"])
                or not 0 <= entry["line_spacing_px"] <= 80):
            issues.append(f"{where}.line_spacing_px : entier "
                          "[0, 80] requis")
        if "text_gradient" in entry and entry["text_gradient"] not in (
                "off", "royal_violet", "sunset", "gold"):
            issues.append(f"{where}.text_gradient : dégradé fermé "
                          "requis")
        if "reflection_strength" in entry and (
                isinstance(entry["reflection_strength"], bool)
                or not isinstance(entry["reflection_strength"],
                                  (int, float))
                or not 0 <= entry["reflection_strength"] <= 1):
            issues.append(f"{where}.reflection_strength : nombre "
                          "[0, 1] requis")
        if "glow_strength" in entry and (
                isinstance(entry["glow_strength"], bool)
                or not isinstance(entry["glow_strength"],
                                  (int, float))
                or not 0 <= entry["glow_strength"] <= 1):
            issues.append(f"{where}.glow_strength : nombre "
                          "[0 ; 1] requis")
        for _key in ("opacity", "dim_opacity"):
            if _key in entry and (
                    isinstance(entry[_key], bool)
                    or not isinstance(entry[_key], (int, float))
                    or not 0.05 <= entry[_key] <= 1):
                issues.append(f"{where}.{_key} : nombre "
                              "[0,05 ; 1] requis")
    for track, spans in texts_by_track.items():
        spans.sort()
        for (_, prev_end, prev), (start, _, tid) in zip(spans, spans[1:]):
            if start < prev_end:
                issues.append(f"texts : chevauchement sur {track} "
                              f"({prev} / {tid})")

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
            # Style caption fermé (vague 12 + L9) : mêmes bornes
            # qu'à la pose (core.operations) et au rendu
            # (jobs_render._cues) ; clés inconnues préservées
            # (contrat bundle), champs connus bornés.
            cue_style = cue.get("style")
            if "style" in cue and not isinstance(cue_style, dict):
                issues.append(f"{qwhere}.style : objet requis")
            elif isinstance(cue_style, dict):
                for _key, _allowed in (
                        ("font_family", ("sans", "serif", "mono")),
                        ("text_color",
                         ("white", "black", "yellow", "cyan",
                          "green", "red", "blue", "magenta")),
                        ("background_color",
                         ("none", "black", "white")),
                        ("position", ("bottom", "center", "top")),
                        ("style_preset",
                         ("shorts-quantum", "broadcast"))):
                    if _key in cue_style \
                            and cue_style[_key] not in _allowed:
                        issues.append(
                            f"{qwhere}.style.{_key} : valeur "
                            "hors catalogue fermé")
                if "font_size_px" in cue_style and (
                        not _is_int(cue_style["font_size_px"])
                        or not 12 <= cue_style["font_size_px"]
                        <= 200):
                    issues.append(
                        f"{qwhere}.style.font_size_px : entier "
                        "[12, 200] requis")
                if "max_lines" in cue_style and (
                        not _is_int(cue_style["max_lines"])
                        or not 1 <= cue_style["max_lines"] <= 4):
                    issues.append(
                        f"{qwhere}.style.max_lines : entier "
                        "[1, 4] requis")
                if "rewrap" in cue_style and not isinstance(
                        cue_style["rewrap"], bool):
                    issues.append(
                        f"{qwhere}.style.rewrap : booléen requis")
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


def _has_symlink_component(root, relpath):
    """Vrai si un composant de ``root/relpath`` (cible incluse) est un lien."""
    cursor = Path(root)
    for part in Path(relpath).parts:
        cursor = cursor / part
        try:
            if cursor.is_symlink():
                return True
        except OSError:
            return True
    return False


def _check_bundle_root(root):
    """La racine du bundle elle-même n'est jamais un lien symbolique :
    sinon création/sauvegarde/lecture écrivent hors de l'emplacement
    désigné. (Les ancêtres au-dessus de la racine relèvent du choix de
    l'appelant ; tout ce qui est à la racine et en dessous est contrôlé.)
    """
    if Path(root).is_symlink():
        raise BundleError("racine du bundle symbolique refusée")


def _check_no_migration(root):
    """Refuse lecture/écriture pendant une migration de bundle.

    ``migrations.migrate_bundle`` échange le dossier entier par renames
    et laisse un journal frère ``.<nom>.migration.json`` (+ verrou)
    jusqu'à la fin : écrire pendant l'échange perdrait l'écriture dans
    l'ancien bundle (backup) ou écraserait le nouveau. Fail-closed :
    terminer/recover la migration d'abord.
    """
    root = Path(root)
    name = root.absolute().name
    for suffix in (".migration.json", ".migration.lock"):
        sibling = root.parent / f".{name}{suffix}"
        if sibling.is_symlink() or sibling.exists():
            raise BundleError(
                "migration du bundle en cours ou interrompue : "
                "lancer recover_bundle avant de lire/écrire")


def _master_stamp(master):
    try:
        info = master.lstat()
    except OSError:
        return None
    return (info.st_dev, info.st_ino)


def _bundle_lock(root):
    """Verrou projet ; un verrou symbolique est refusé par file_lock."""
    try:
        return file_lock(Path(root) / f".{MASTER_NAME}.lock")
    except JournalError as exc:
        raise BundleError(f"verrou projet refusé : {exc}") from None


def _sweep_stale_master_temps(root):
    """Supprime les temporaires maître orphelins d'un crash (kill -9 entre
    l'écriture du temp et le ``os.replace`` : aucun ``finally`` ne tourne).

    À n'appeler que sous le verrou projet : tout écrivain du maître tient
    ce verrou pendant son écriture atomique, donc un temp présent à
    l'acquisition est forcément orphelin. Sans balayage, N crashs
    accumulent N copies du maître dans le bundle.
    """
    try:
        entries = list(Path(root).iterdir())
    except OSError:
        return
    swept = False
    for entry in entries:
        if entry.name.startswith(f".{MASTER_NAME}.") \
                and entry.name.endswith(".tmp") \
                and not entry.is_symlink() and entry.is_file():
            try:
                entry.unlink()
                swept = True
            except OSError:
                pass
    if swept:
        # Suppression durable au mieux : un temporaire ressuscité par
        # une coupure sera simplement balayé à la prochaine ouverture.
        try:
            durability.fsync_dir(root)
        except OSError:
            pass


def _atomic_write(path, data):
    """Écriture atomique et durable : temp même dossier → fsync du
    contenu → replace → fsync du dossier et de son parent (entrée de
    la racine du bundle). Un échec du fsync de dossier après le
    replace lève ``BundleError`` : le nouveau maître est visible mais
    sa survie à une coupure n'est pas prouvée, l'appelant relit."""
    try:
        durability.ensure_dir(path.parent)
    except OSError as exc:
        raise BundleError("racine du bundle non créable durablement") from exc
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent),
                                    prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            durability.fsync_fd(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    try:
        durability.fsync_chain(path.parent, stop=path.parent.parent)
    except OSError as exc:
        raise BundleError(
            "fsync du dossier du bundle échoué après écriture : "
            "durabilité non prouvée, relire le bundle") from exc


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
    if root.name == MASTER_NAME:
        root = root.parent
    _check_bundle_root(root)
    _check_no_migration(root)
    try:
        durability.ensure_dir(root)
    except OSError:
        raise BundleError(f"racine du bundle non créable : {root}") from None
    _check_bundle_root(root)
    if not root.is_dir():
        raise BundleError(f"racine du bundle non régulière : {root}")
    with _bundle_lock(root):
        _check_bundle_root(root)
        _check_no_migration(root)
        _sweep_stale_master_temps(root)
        master = root / MASTER_NAME
        if master.is_symlink() or master.exists():
            raise BundleError(f"bundle déjà existant : {master}")
        for dirname in _BUNDLE_DIRS:
            directory = root / dirname
            if directory.is_symlink():
                raise BundleError(
                    f"dossier interne symbolique refusé : {dirname}")
            try:
                durability.ensure_dir(directory)
            except OSError:
                raise BundleError(
                    f"dossier interne non créable : {dirname}") from None
            if directory.is_symlink() or not directory.is_dir():
                raise BundleError(
                    f"dossier interne non régulier refusé : {dirname}")
        journal = root / "history" / "journal.jsonl"
        if journal.is_symlink() or (journal.exists()
                                    and not journal.is_file()):
            raise BundleError("journal symbolique ou non régulier refusé")
        if not journal.exists():
            # Création durable : contenu (vide) fsyncé + entrée dans
            # history/ fsyncée, sinon le journal peut disparaître à la
            # coupure alors que le maître le référence.
            try:
                fd = os.open(journal,
                             os.O_WRONLY | os.O_CREAT | os.O_EXCL
                             | getattr(os, "O_NOFOLLOW", 0), 0o644)
                try:
                    durability.fsync_fd(fd)
                finally:
                    os.close(fd)
                durability.fsync_dir(journal.parent)
            except FileExistsError:
                pass
            except OSError as exc:
                raise BundleError(
                    "journal du bundle non créable durablement") from exc
        return _save_bundle_locked(root, new_project(name, settings=settings))


def load_bundle(bundle_path, *, allow_orphans=False):
    """Lit et valide ``yourcut.json``. Ne touche à aucun document Craft."""
    master = _master_path(bundle_path)
    _check_bundle_root(master.parent)
    _check_no_migration(master.parent)
    try:
        master.lstat()
        if master.is_symlink() or not master.is_file():
            raise BundleError("bundle illisible")
        fd = os.open(master, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        try:
            chunks = []
            while True:
                chunk = os.read(fd, 1024 * 1024)
                if not chunk:
                    break
                chunks.append(chunk)
            raw = b"".join(chunks)
        finally:
            os.close(fd)
    except BundleError:
        raise
    except OSError:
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
    """Voir ``_save_bundle_locked`` ; section critique sous verrou projet.

    Multi-instance : le verrou inter-processus sérialise les écrivains
    et le contrôle de révision se fait sous verrou (un seul gagne).
    Si le maître a été remplacé pendant l'attente du verrou (échange de
    bundle par migration, même révision), l'écriture basée sur
    l'ancien document est refusée (``ConflictError``) sauf si
    ``expected_hash`` prouve que le contenu actuel est bien la base
    lue : jamais d'écrasement ni de perte silencieuse.
    """
    if not isinstance(document, dict):
        raise BundleError("document maître : objet JSON requis")
    master = _master_path(bundle_path)
    _check_bundle_root(master.parent)
    _check_no_migration(master.parent)
    before = _master_stamp(master)
    try:
        durability.ensure_dir(master.parent)
    except OSError:
        raise BundleError("racine du bundle non créable") from None
    _check_bundle_root(master.parent)
    with _bundle_lock(master.parent):
        _check_bundle_root(master.parent)
        _check_no_migration(master.parent)
        _sweep_stale_master_temps(master.parent)
        after = _master_stamp(master)
        if before is not None and after != before \
                and expected_hash is None:
            raise ConflictError(
                "le bundle a été remplacé pendant l'attente du verrou "
                "(migration ?) : relire avant d'écrire")
        return _save_bundle_locked(bundle_path, document,
                                   expected_hash=expected_hash)


def _save_bundle_locked(bundle_path, document, *, expected_hash=None):
    """Sauvegarde atomique avec révision optimiste ; retourne le doc écrit.

    - Premier enregistrement : ``document`` doit être en révision 1.
    - Ensuite : ``document.revision`` doit égaler la révision sur disque
      (et ``expected_hash``, si fourni, le hash du document sur disque) ;
      la copie écrite passe en ``revision + 1`` avec
      ``parent_revision_hash`` = hash du document remplacé.
    - En cas de conflit, rien n'est écrit.
    """
    master = _master_path(bundle_path)
    _check_bundle_root(master.parent)
    if master.is_symlink():
        raise BundleError("yourcut.json symbolique refusé")
    if not isinstance(document, dict):
        raise BundleError("document maître : objet JSON requis")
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
    _check_bundle_root(root)
    if not _safe_relative_path(path):
        raise BundleError(f"chemin de document non relatif au bundle : {path!r}")
    target = root / path
    if _has_symlink_component(root, path):
        raise BundleError(f"document hors bundle (lien symbolique) : {path}")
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
    _check_bundle_root(root)
    report = []
    for entry in document.get("documents", []):
        rel = entry.get("path", "")
        expected = (entry.get("sha256") or "").removeprefix("sha256:")
        target = root / rel
        if not _safe_relative_path(rel) \
                or _has_symlink_component(root, rel) \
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
