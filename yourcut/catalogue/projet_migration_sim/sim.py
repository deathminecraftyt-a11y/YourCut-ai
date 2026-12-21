"""Prototype pur du contrat de migration du projet JSON maître YourCut.

Logique pure en mémoire : aucune lecture/écriture disque, aucun réseau,
aucun moteur Craft, aucun MCP. Le contrat simulé :

- versions de schéma chaînées 1 -> 2 -> 3 (3 = version courante) ;
- temps rationnels canoniques ``{"num": int, "den": int}`` (``den > 0``,
  fraction réduite), jamais de flottant ;
- identifiants stables et uniques (projet, pistes, clips) préservés
  tels quels par chaque étape ;
- migration sans perte : tout champ inconnu, à chaque niveau, est
  routé dans le ``extra`` de son niveau (fusionné avec un ``extra``
  préexistant ; collision de valeurs différentes = refus) ;
- rollback exact via une enveloppe portant le JSON canonique
  d'origine (et, pour l'entrée texte, le texte verbatim) ;
- refus explicites, jamais de réparation silencieuse : version
  future, ids dupliqués, temps non rationnels, clés JSON dupliquées,
  rétrogradation, collision ``extra`` ;
- hash SHA-256 avant/après sur la sérialisation canonique
  (clés triées, séparateurs compacts, UTF-8, ``allow_nan=False``).

Ce prototype ne lit aucun format Craft réel (.fcproj/.ecproj/.scraft) :
voir ``docs/catalogue/projet-migration-sim.md`` pour les non-vérifiés.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from dataclasses import dataclass
from math import gcd

CURRENT_VERSION = 3
SUPPORTED_VERSIONS = (1, 2, 3)

# Gardes du prototype (anti-abus, pas des limites produit validées) :
# profondeur d'imbrication JSON et taille des entiers rationnels.
MAX_DEPTH = 64
MAX_RATIONAL_BITS = 63
MAX_UNKNOWN_INT_BITS = 256

# Champs connus par version et par niveau. Tout le reste est inconnu
# et part dans ``extra`` au niveau où il apparaît.
_KNOWN = {
    1: {
        "root": {"schema_version", "project_id", "name", "fps", "tracks"},
        "track": {"id", "label", "clips"},
        "clip": {"id", "source", "start", "duration"},
    },
    2: {
        "root": {"schema_version", "project_id", "title", "timebase", "tracks"},
        "track": {"id", "label", "clips"},
        "clip": {"id", "asset_id", "start", "duration"},
    },
    3: {
        "root": {"schema_version", "project_id", "title", "settings", "tracks"},
        "settings": {"timebase"},
        "track": {"id", "name", "clips"},
        "clip": {"id", "asset_id", "range"},
        "range": {"start", "duration"},
    },
}


class MigrationRefused(ValueError):
    """Refus explicite de migration/rollback, avec code stable.

    Le message ne recopie aucune valeur du projet : chemin et code
    seulement, pour pouvoir journaliser sans fuiter le contenu.
    """

    def __init__(self, code: str, path: str, detail: str = "") -> None:
        self.code = code
        self.path = path
        message = f"{code} at {path}"
        if detail:
            message += f": {detail}"
        super().__init__(message)


@dataclass(frozen=True)
class RollbackEnvelope:
    """Preuve permettant le rollback exact d'une migration.

    ``original_canonical`` est la sérialisation canonique du projet
    d'origine ; son SHA-256 doit valoir ``hash_before``.
    ``original_text`` n'est présent que si l'entrée était du texte :
    il permet alors un rollback octet pour octet du texte d'origine
    (espaces et ordre des clés compris), pas seulement sémantique.
    """

    source_version: int
    target_version: int
    hash_before: str
    hash_after: str
    original_canonical: str
    original_text: str | None = None
    original_text_sha256: str | None = None


@dataclass(frozen=True)
class MigrationResult:
    project: dict
    source_version: int
    target_version: int
    steps: tuple  # tuple[tuple[int, int], ...], ex. ((1, 2), (2, 3))
    hash_before: str
    hash_after: str
    envelope: RollbackEnvelope


def _fail(code: str, path: str, detail: str = "") -> None:
    raise MigrationRefused(code, path, detail)


# ---------------------------------------------------------------------------
# Sérialisation canonique et hash
# ---------------------------------------------------------------------------

def canonical_json(value) -> str:
    """JSON canonique déterministe (clés triées, compact, UTF-8)."""
    _check_json_value(value, "$", 0)
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def project_hash(project) -> str:
    """SHA-256 hexadécimal du JSON canonique du projet."""
    return hashlib.sha256(canonical_json(project).encode("utf-8")).hexdigest()


def _json_equal(a, b) -> bool:
    """Égalité stricte JSON (1 != True != 1.0), via le canonique."""
    return canonical_json(a) == canonical_json(b)


def _check_json_value(value, path: str, depth: int) -> None:
    if depth > MAX_DEPTH:
        _fail("too_deep", path, f"profondeur > {MAX_DEPTH}")
    if value is None or isinstance(value, bool):
        return
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            _fail("invalid_string", path, "surrogate isolé non encodable UTF-8")
        return
    if isinstance(value, int):
        if value.bit_length() > MAX_UNKNOWN_INT_BITS:
            _fail("int_too_large", path)
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            _fail("non_finite_number", path)
        return
    if isinstance(value, list):
        for i, item in enumerate(value):
            _check_json_value(item, f"{path}[{i}]", depth + 1)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                _fail("invalid_key", path, "clé non-chaîne")
            _check_json_value(key, path, depth + 1)
            # Ne pas recopier la clé brute dans le chemin : elle vient
            # du projet (injection de log, fuite de nom de champ).
            _check_json_value(item, f"{path}.<key>", depth + 1)
        return
    _fail("non_json_value", path, type(value).__name__)


# ---------------------------------------------------------------------------
# Validation du schéma (par version)
# ---------------------------------------------------------------------------

def _check_id(value, path: str, seen: dict) -> None:
    if not isinstance(value, str) or not value or value.strip() != value:
        _fail("invalid_id", path, "id chaîne non vide sans espaces de bord")
    if value in seen:
        _fail("duplicate_id", path, f"déjà vu à {seen[value]}")
    seen[value] = path


def _check_rational(value, path: str, *, positive: bool) -> None:
    """Temps/base de temps rationnel canonique, sinon refus.

    Refusés : flottant (même 2.0), chaîne, booléen, clés manquantes
    ou en trop, dénominateur <= 0, numérateur négatif (ou nul si
    ``positive``), fraction non réduite, entiers démesurés.
    """
    if not isinstance(value, dict) or set(value) != {"num", "den"}:
        _fail("non_rational_time", path, "attendu {num, den} exactement")
    num, den = value["num"], value["den"]
    for part_name, part in (("num", num), ("den", den)):
        if isinstance(part, bool) or not isinstance(part, int):
            _fail("non_rational_time", f"{path}.{part_name}", "entier requis")
        if part.bit_length() > MAX_RATIONAL_BITS:
            _fail("non_rational_time", f"{path}.{part_name}", "entier trop grand")
    if den <= 0:
        _fail("non_rational_time", f"{path}.den", "dénominateur > 0 requis")
    if num < 0 or (positive and num == 0):
        _fail("non_rational_time", f"{path}.num", "numérateur hors domaine")
    if gcd(num, den) != 1:
        _fail("non_rational_time", path, "fraction non réduite (non canonique)")


def _require(obj: dict, fields, path: str) -> None:
    for field in fields:
        if field not in obj:
            _fail("invalid_schema", f"{path}.{field}", "champ requis absent")


def _check_extra(obj: dict, path: str) -> None:
    if "extra" in obj and not isinstance(obj["extra"], dict):
        _fail("invalid_schema", f"{path}.extra", "extra doit être un objet")


def _check_str(value, path: str, *, non_empty: bool = False) -> None:
    if not isinstance(value, str) or (non_empty and not value):
        _fail("invalid_schema", path, "chaîne requise")


def validate_project(project) -> int:
    """Valide un projet selon sa ``schema_version`` ; retourne la version.

    Les champs inconnus sont tolérés ici (ils seront préservés dans
    ``extra`` par la migration) ; les champs connus sont typés
    strictement, les ids uniques, les temps rationnels canoniques.
    """
    _check_json_value(project, "$", 0)
    if not isinstance(project, dict):
        _fail("invalid_schema", "$", "racine objet requise")
    if "schema_version" not in project:
        _fail("invalid_schema", "$.schema_version", "champ requis absent")
    version = project["schema_version"]
    if isinstance(version, bool) or not isinstance(version, int):
        _fail("invalid_schema", "$.schema_version", "entier requis")
    if version > CURRENT_VERSION:
        _fail("future_version", "$.schema_version",
              f"version {version} > courante {CURRENT_VERSION}")
    if version < 1:
        _fail("invalid_schema", "$.schema_version", "version >= 1 requise")

    _check_extra(project, "$")
    seen_ids: dict = {}
    _require(project, ("project_id", "tracks"), "$")
    _check_id(project["project_id"], "$.project_id", seen_ids)
    if not isinstance(project["tracks"], list):
        _fail("invalid_schema", "$.tracks", "liste requise")

    if version == 1:
        _require(project, ("name", "fps"), "$")
        _check_str(project["name"], "$.name")
        fps = project["fps"]
        if isinstance(fps, bool) or not isinstance(fps, int) or fps <= 0 \
                or fps.bit_length() > MAX_RATIONAL_BITS:
            _fail("invalid_schema", "$.fps", "entier > 0 requis")
    elif version == 2:
        _require(project, ("title", "timebase"), "$")
        _check_str(project["title"], "$.title")
        _check_rational(project["timebase"], "$.timebase", positive=True)
    else:  # version == 3
        _require(project, ("title", "settings"), "$")
        _check_str(project["title"], "$.title")
        settings = project["settings"]
        if not isinstance(settings, dict):
            _fail("invalid_schema", "$.settings", "objet requis")
        _check_extra(settings, "$.settings")
        _require(settings, ("timebase",), "$.settings")
        _check_rational(settings["timebase"], "$.settings.timebase", positive=True)

    track_label = "name" if version == 3 else "label"
    clip_asset = "source" if version == 1 else "asset_id"
    for ti, track in enumerate(project["tracks"]):
        tpath = f"$.tracks[{ti}]"
        if not isinstance(track, dict):
            _fail("invalid_schema", tpath, "objet requis")
        _check_extra(track, tpath)
        _require(track, ("id", track_label, "clips"), tpath)
        _check_id(track["id"], f"{tpath}.id", seen_ids)
        _check_str(track[track_label], f"{tpath}.{track_label}")
        if not isinstance(track["clips"], list):
            _fail("invalid_schema", f"{tpath}.clips", "liste requise")
        for ci, clip in enumerate(track["clips"]):
            cpath = f"{tpath}.clips[{ci}]"
            if not isinstance(clip, dict):
                _fail("invalid_schema", cpath, "objet requis")
            _check_extra(clip, cpath)
            _require(clip, ("id", clip_asset), cpath)
            _check_id(clip["id"], f"{cpath}.id", seen_ids)
            # asset/source est une référence, pas un id d'entité :
            # la même ressource peut être réutilisée par plusieurs clips.
            _check_str(clip[clip_asset], f"{cpath}.{clip_asset}", non_empty=True)
            if version == 3:
                _require(clip, ("range",), cpath)
                rng = clip["range"]
                if not isinstance(rng, dict):
                    _fail("invalid_schema", f"{cpath}.range", "objet requis")
                _check_extra(rng, f"{cpath}.range")
                _require(rng, ("start", "duration"), f"{cpath}.range")
                _check_rational(rng["start"], f"{cpath}.range.start",
                                positive=False)
                _check_rational(rng["duration"], f"{cpath}.range.duration",
                                positive=True)
            else:
                _require(clip, ("start", "duration"), cpath)
                _check_rational(clip["start"], f"{cpath}.start", positive=False)
                _check_rational(clip["duration"], f"{cpath}.duration",
                                positive=True)
    return version


# ---------------------------------------------------------------------------
# Préservation des champs inconnus dans ``extra``
# ---------------------------------------------------------------------------

def _route_unknown(obj: dict, known: set, path: str) -> None:
    """Déplace les champs inconnus de ``obj`` dans ``obj['extra']``.

    Fusion avec un ``extra`` préexistant ; si la même clé existe des
    deux côtés avec des valeurs strictement différentes, refus
    (``extra_collision``) plutôt qu'écrasement silencieux. Un
    ``extra`` vide préexistant est conservé ; aucun ``extra`` vide
    n'est inventé là où il n'y avait ni inconnu ni ``extra``.
    """
    had_extra = "extra" in obj
    extra = obj.get("extra") or {}
    for key in list(obj):
        if key == "extra" or key in known:
            continue
        value = obj.pop(key)
        if key in extra:
            if not _json_equal(extra[key], value):
                _fail("extra_collision", f"{path}.extra",
                      "valeurs différentes des deux côtés")
            # Valeurs identiques : une seule copie suffit, rien n'est perdu.
        else:
            extra[key] = value
    if had_extra or extra:
        obj["extra"] = extra


def _normalize(project: dict, version: int) -> None:
    known = _KNOWN[version]
    _route_unknown(project, known["root"], "$")
    if version == 3:
        _route_unknown(project["settings"], known["settings"], "$.settings")
    for ti, track in enumerate(project["tracks"]):
        _route_unknown(track, known["track"], f"$.tracks[{ti}]")
        for ci, clip in enumerate(track["clips"]):
            cpath = f"$.tracks[{ti}].clips[{ci}]"
            _route_unknown(clip, known["clip"], cpath)
            if version == 3:
                _route_unknown(clip["range"], known["range"], f"{cpath}.range")


# ---------------------------------------------------------------------------
# Étapes de migration chaînées (sur copie normalisée, jamais l'entrée)
# ---------------------------------------------------------------------------

def _step_1_to_2(project: dict) -> None:
    # name -> title, fps (entier) -> timebase rationnelle exacte,
    # clip.source -> clip.asset_id. Les champs de destination étant
    # inconnus en v1, d'éventuelles valeurs homonymes sont déjà dans
    # extra : aucun écrasement possible ici.
    project["title"] = project.pop("name")
    project["timebase"] = {"num": project.pop("fps"), "den": 1}
    for track in project["tracks"]:
        for clip in track["clips"]:
            clip["asset_id"] = clip.pop("source")
    project["schema_version"] = 2


def _step_2_to_3(project: dict) -> None:
    # timebase -> settings.timebase, track.label -> track.name,
    # clip.start+duration -> clip.range{start,duration}.
    project["settings"] = {"timebase": project.pop("timebase")}
    for track in project["tracks"]:
        track["name"] = track.pop("label")
        for clip in track["clips"]:
            clip["range"] = {
                "start": clip.pop("start"),
                "duration": clip.pop("duration"),
            }
    project["schema_version"] = 3


_STEPS = {1: _step_1_to_2, 2: _step_2_to_3}


def migrate(project, target_version: int = CURRENT_VERSION) -> MigrationResult:
    """Migre ``project`` jusqu'à ``target_version``, sans muter l'entrée.

    Chaîne les étapes une à une (validation + normalisation à chaque
    version traversée). La rétrogradation est refusée : revenir en
    arrière passe par le rollback exact de l'enveloppe, pas par une
    migration inverse qui devrait deviner les valeurs d'origine.
    """
    if isinstance(target_version, bool) or not isinstance(target_version, int):
        _fail("invalid_schema", "target_version", "entier requis")
    if target_version > CURRENT_VERSION:
        _fail("future_version", "target_version",
              f"cible {target_version} > courante {CURRENT_VERSION}")
    if target_version < 1:
        _fail("invalid_schema", "target_version", "cible >= 1 requise")

    source_version = validate_project(project)
    if target_version < source_version:
        _fail("downgrade_refused", "$.schema_version",
              "utiliser le rollback de l'enveloppe")

    hash_before = project_hash(project)
    original_canonical = canonical_json(project)

    work = copy.deepcopy(project)
    steps = []
    version = source_version
    _normalize(work, version)
    validate_project(work)
    while version < target_version:
        _STEPS[version](work)
        steps.append((version, version + 1))
        version += 1
        validate_project(work)
        _normalize(work, version)
        validate_project(work)

    hash_after = project_hash(work)
    envelope = RollbackEnvelope(
        source_version=source_version,
        target_version=target_version,
        hash_before=hash_before,
        hash_after=hash_after,
        original_canonical=original_canonical,
    )
    return MigrationResult(
        project=work,
        source_version=source_version,
        target_version=target_version,
        steps=tuple(steps),
        hash_before=hash_before,
        hash_after=hash_after,
        envelope=envelope,
    )


# ---------------------------------------------------------------------------
# Entrée texte stricte et rollback exact
# ---------------------------------------------------------------------------

def parse_project_json(text) -> dict:
    """Parse un projet JSON texte en refusant toute perte silencieuse.

    Clés dupliquées (à n'importe quel niveau), constantes NaN/Infinity
    et imbrication excessive sont refusées, puis le schéma est validé.
    """
    if not isinstance(text, str):
        _fail("invalid_json", "$", "texte requis")

    def no_duplicate_keys(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                _fail("duplicate_key", "$", "clé JSON dupliquée")
            obj[key] = value
        return obj

    def no_constant(name):
        _fail("non_finite_number", "$", name)

    try:
        parsed = json.loads(
            text,
            object_pairs_hook=no_duplicate_keys,
            parse_constant=no_constant,
        )
    except MigrationRefused:
        raise
    except RecursionError:
        _fail("too_deep", "$")
    except ValueError as exc:  # JSONDecodeError, entier trop long, ...
        _fail("invalid_json", "$", type(exc).__name__)
    validate_project(parsed)
    return parsed


def migrate_text(text, target_version: int = CURRENT_VERSION) -> MigrationResult:
    """Comme :func:`migrate`, depuis du texte JSON strict.

    L'enveloppe conserve le texte verbatim et son hash, pour un
    rollback octet pour octet via :func:`rollback_text`.
    """
    parsed = parse_project_json(text)
    result = migrate(parsed, target_version)
    envelope = RollbackEnvelope(
        source_version=result.envelope.source_version,
        target_version=result.envelope.target_version,
        hash_before=result.envelope.hash_before,
        hash_after=result.envelope.hash_after,
        original_canonical=result.envelope.original_canonical,
        original_text=text,
        original_text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
    )
    return MigrationResult(
        project=result.project,
        source_version=result.source_version,
        target_version=result.target_version,
        steps=result.steps,
        hash_before=result.hash_before,
        hash_after=result.hash_after,
        envelope=envelope,
    )


def _check_rollback_preconditions(envelope: RollbackEnvelope, current) -> None:
    actual = hashlib.sha256(
        envelope.original_canonical.encode("utf-8")).hexdigest()
    if actual != envelope.hash_before:
        _fail("rollback_mismatch", "$", "enveloppe altérée (hash_before)")
    if current is not None and project_hash(current) != envelope.hash_after:
        _fail("rollback_mismatch", "$",
              "projet modifié depuis la migration (hash_after)")


def rollback(envelope: RollbackEnvelope, current=None) -> dict:
    """Restaure le projet d'origine, sémantiquement exact.

    Si ``current`` est fourni, son hash doit valoir ``hash_after`` :
    sinon le rollback écraserait des modifications post-migration,
    donc refus. Le dict restauré a pour hash canonique ``hash_before``.
    """
    _check_rollback_preconditions(envelope, current)
    restored = json.loads(envelope.original_canonical)
    validate_project(restored)
    return restored


def rollback_text(envelope: RollbackEnvelope, current=None) -> str:
    """Restaure le texte JSON d'origine, octet pour octet."""
    if envelope.original_text is None:
        _fail("rollback_mismatch", "$", "enveloppe sans texte d'origine")
    actual = hashlib.sha256(
        envelope.original_text.encode("utf-8")).hexdigest()
    if actual != envelope.original_text_sha256:
        _fail("rollback_mismatch", "$", "texte d'origine altéré")
    _check_rollback_preconditions(envelope, current)
    return envelope.original_text


# ---------------------------------------------------------------------------
# Démonstration déterministe (fixtures, aucun disque)
# ---------------------------------------------------------------------------

def main() -> int:
    from .fixtures import fixture_v1

    source = fixture_v1()
    result = migrate(source)
    restored = rollback(result.envelope, current=result.project)
    print("projet-migration-sim (prototype pur, 0 écriture)")
    print(f"versions {result.source_version} -> {result.target_version} "
          f"steps={list(result.steps)}")
    print(f"hash_before={result.hash_before}")
    print(f"hash_after ={result.hash_after}")
    print(f"rollback_exact={restored == source} "
          f"hash_restored={project_hash(restored)}")

    refusals = [
        ("future_version", {**fixture_v1(), "schema_version": 4}),
        ("duplicate_id", _with_duplicate_id()),
        ("non_rational_time", _with_float_time()),
    ]
    for expected_code, bad in refusals:
        try:
            migrate(bad)
        except MigrationRefused as exc:
            print(f"refus {expected_code}: code={exc.code} path={exc.path}")
        else:  # pragma: no cover - garde-fou de la démo
            print(f"refus {expected_code}: NON REFUSÉ (bug)")
            return 1
    return 0


def _with_duplicate_id() -> dict:
    from .fixtures import fixture_v1

    bad = fixture_v1()
    bad["tracks"][1]["clips"][0]["id"] = bad["tracks"][0]["clips"][0]["id"]
    return bad


def _with_float_time() -> dict:
    from .fixtures import fixture_v1

    bad = fixture_v1()
    bad["tracks"][0]["clips"][0]["duration"] = 2.5
    return bad
