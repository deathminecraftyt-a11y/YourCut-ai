"""Contrat simulé « marqueurs / chapitres » — logique pure.

But : définir, avant tout branchement moteur ou plateforme, ce qu'une
IA peut déclarer comme marqueurs et chapitres sur un asset, et comment
un bloc texte de chapitres est exporté **sans jamais être publié
automatiquement**.

Ce prototype ne lit aucun média, n'ouvre aucun fichier, n'appelle
aucune plateforme : l'entrée est un ``asset_id`` opaque, une durée et
des marqueurs synthétiques fournis par l'appelant. L'export est une
chaîne de texte locale ; la publication exige un plan approuvé
correspondant exactement à l'export, et même alors ce prototype ne
publie rien (il décrit seulement l'opération simulée).

Temps rationnels : chaque temps est un objet ``{"num": int,
"den": int}`` (secondes = num/den), jamais un flottant — un temps de
timeline issu d'un framerate (ex. image 1001 à 30000/1001 fps) reste
exact, sans dérive binaire. La forme canonique sortie est réduite
(2/4 ressort 1/2), donc un doublon déguisé en fraction non réduite
est détecté comme doublon.

Règles fail-closed :
- ``asset_id`` seulement : aucun chemin, aucune URL, aucune clé
  ``path``/``url``/``file`` (schéma fermé, clés inconnues refusées
  à tous les niveaux) ;
- temps négatif, dénominateur nul/négatif, booléen, flottant (même
  1.0), chaîne numérique, entier démesuré = refus en bloc, jamais
  de valeur « corrigée » en silence ;
- liste monotone : triée par (début, chapitre avant marqueur au même
  temps) ; l'entrée n'est jamais retriée en silence ;
- doublons refusés : même ``id``, ou même (type, début) après
  réduction rationnelle ; un chapitre et un marqueur au même temps
  sont deux types différents, autorisés ;
- chevauchements refusés au sein d'un même type : intervalles
  ``[début, fin)`` disjoints (adjacence fin == début suivant
  autorisée) ; un chapitre sans fin explicite court jusqu'au
  chapitre suivant (ou la durée) et ne peut donc pas déborder sur
  lui ; un marqueur peut recouvrir un chapitre (types différents) ;
- titres/commentaires bornés, normalisés NFC, sans caractère de
  contrôle ni contrôle bidirectionnel (ZWJ/ZWNJ autorisés) : un
  titre ne peut pas injecter une fausse ligne de chapitre dans
  l'export texte ;
- export texte : horodatages ``MM:SS`` (``H:MM:SS`` dès 1 h),
  seconde plancher du temps rationnel ; deux chapitres tombant sur
  la même seconde exportée = refus (doublon d'export), pas de
  fusion silencieuse ;
- profil ``youtube`` (règles simulées, non vérifiées sur la
  plateforme réelle) : premier chapitre à 0 exactement, au moins
  3 chapitres, chaque chapitre d'au moins 10 s ;
- ``published`` vaut toujours ``False`` ici ; ``publish_chapters``
  refuse sans plan approuvé exact (id d'export + asset).

Voir docs/catalogue/marqueurs-chapitres-sim.md.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from fractions import Fraction

SCHEMA = "yourcut.marqueurs-chapitres/1"
RESULT_SCHEMA = "yourcut.marqueurs-chapitres-result/1"
EXPORT_SCHEMA = "yourcut.chapitres-texte/1"
APPROVED_PLAN_SCHEMA = "yourcut.approved-plan/1"

MAX_DURATION_S = 43200          # 12 h, en secondes rationnelles
MAX_MARKERS = 1000              # marqueurs + chapitres confondus
MAX_DENOMINATOR = 1_000_000     # dénominateur rationnel maximal
MAX_TITLE_CHARS = 100
MAX_COMMENT_CHARS = 500
YOUTUBE_MIN_CHAPTERS = 3        # règle simulée, plateforme non vérifiée
YOUTUBE_MIN_CHAPTER_S = 10      # idem

KINDS = ("chapter", "marker")
COLORS = ("red", "orange", "yellow", "green", "blue", "purple",
          "pink", "gray")
PROFILES = ("generic", "youtube")
_KIND_RANK = {"chapter": 0, "marker": 1}

_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_REQUEST_KEYS = {"schema", "asset_id", "duration", "markers"}
_MARKER_KEYS = {"id", "kind", "start", "end", "title", "color",
                "comment"}
_RATIONAL_KEYS = {"num", "den"}
_PLAN_KEYS = {"schema", "plan_id", "asset_id", "export_id", "approved"}
_EXPORT_PAYLOAD_KEYS = ("schema", "asset_id", "profile", "duration",
                        "chapters", "text")
# Marques et isolats bidirectionnels (tromperie d'affichage).
_BIDI_CONTROLS = frozenset(
    [0x061C, 0x200E, 0x200F] + list(range(0x202A, 0x202F))
    + list(range(0x2066, 0x206A)))


class MarkerChapterContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise MarkerChapterContractError(code, message)


def validate_asset_id(asset_id):
    """Un asset_id opaque, jamais un chemin ni une URL."""
    if not isinstance(asset_id, str) or not _ASSET_RE.fullmatch(asset_id) \
            or ".." in asset_id:
        _refuse("asset_id_invalid",
                "asset_id: identifiant opaque [A-Za-z0-9._-] attendu, "
                "aucun chemin/URL")
    return asset_id


def parse_rational(value, what):
    """Temps rationnel ``{"num", "den"}`` -> Fraction réduite, >= 0.

    Refuse flottants (même entiers), booléens, chaînes, dénominateur
    nul/négatif/démesuré et numérateur négatif (temps négatif).
    """
    if not isinstance(value, dict) or set(value) != _RATIONAL_KEYS:
        _refuse("time_invalid",
                f"{what}: objet {{num, den}} attendu, reçu "
                f"{type(value).__name__}")
    num, den = value["num"], value["den"]
    for part, name in ((num, "num"), (den, "den")):
        if isinstance(part, bool) or not isinstance(part, int):
            _refuse("time_invalid",
                    f"{what}.{name}: entier attendu, reçu "
                    f"{type(part).__name__} (aucun flottant)")
        if part.bit_length() > 63:
            _refuse("time_invalid", f"{what}.{name}: entier démesuré")
    if den <= 0:
        _refuse("time_invalid",
                f"{what}.den: dénominateur strictement positif attendu, "
                f"reçu {den}")
    if den > MAX_DENOMINATOR:
        _refuse("time_out_of_bounds",
                f"{what}.den: {den} > plafond {MAX_DENOMINATOR}")
    if num < 0:
        _refuse("time_negative",
                f"{what}: temps négatif refusé ({num}/{den})")
    return Fraction(num, den)


def _rational_dict(fraction):
    return {"num": fraction.numerator, "den": fraction.denominator}


def _validate_text(value, what, max_chars, allow_empty):
    if not isinstance(value, str):
        _refuse("title_invalid" if what == "title" else "comment_invalid",
                f"{what}: chaîne attendue, reçu {type(value).__name__}")
    text = unicodedata.normalize("NFC", value)
    code = "title_invalid" if what == "title" else "comment_invalid"
    if not allow_empty and not text:
        _refuse(code, f"{what}: texte non vide attendu")
    if len(text) > max_chars:
        _refuse("title_too_long" if what == "title" else "comment_invalid",
                f"{what}: {len(text)} caractères > plafond {max_chars}")
    if text != text.strip():
        _refuse(code, f"{what}: espaces de bord refusés")
    for char in text:
        # Contrôle (dont \n, \r) et contrôles bidirectionnels : un
        # titre ne doit ni injecter de ligne dans l'export ni
        # tromper l'affichage. ZWJ/ZWNJ restent autorisés (emoji
        # composés, écritures qui en ont besoin).
        if unicodedata.category(char) == "Cc" \
                or ord(char) in _BIDI_CONTROLS:
            _refuse(code,
                    f"{what}: caractère de contrôle/bidi "
                    f"U+{ord(char):04X} refusé")
    return text


def _validate_marker(raw, index, duration):
    what = f"markers[{index}]"
    if not isinstance(raw, dict) or set(raw) != _MARKER_KEYS:
        _refuse("marker_invalid",
                f"{what}: clés exactement {sorted(_MARKER_KEYS)}")
    marker_id = raw["id"]
    if not isinstance(marker_id, str) \
            or not _ASSET_RE.fullmatch(marker_id) or ".." in marker_id:
        _refuse("id_invalid", f"{what}.id: identifiant opaque attendu")
    kind = raw["kind"]
    if kind not in KINDS:
        _refuse("kind_invalid",
                f"{what}.kind doit être dans {list(KINDS)}, reçu {kind!r}")
    start = parse_rational(raw["start"], f"{what}.start")
    if start >= duration:
        _refuse("time_out_of_bounds",
                f"{what}.start={start} hors [0, {duration})")
    end = None
    if raw["end"] is not None:
        end = parse_rational(raw["end"], f"{what}.end")
        if end <= start:
            _refuse("range_invalid",
                    f"{what}: fin {end} <= début {start} "
                    "(intervalle vide ou négatif)")
        if end > duration:
            _refuse("time_out_of_bounds",
                    f"{what}.end={end} > durée {duration}")
    title = _validate_text(raw["title"], "title", MAX_TITLE_CHARS,
                           allow_empty=False)
    color = raw["color"]
    if color is not None and color not in COLORS:
        _refuse("color_invalid",
                f"{what}.color doit être null ou dans {list(COLORS)}")
    comment = raw["comment"]
    if comment is not None:
        comment = _validate_text(comment, "comment",
                                 MAX_COMMENT_CHARS, allow_empty=False)
    return {"id": marker_id, "kind": kind, "start": start, "end": end,
            "title": title, "color": color, "comment": comment}


def validate_collection(request):
    """Valide et normalise une collection ; refus en bloc si invalide.

    Retourne les temps en ``Fraction`` réduites. L'ordre d'entrée
    doit déjà être monotone : (début, chapitre avant marqueur).
    """
    if not isinstance(request, dict):
        _refuse("request_invalid", "demande: objet attendu")
    unknown = set(request) - _REQUEST_KEYS
    if unknown:
        _refuse("unknown_keys",
                f"clés inconnues {sorted(unknown, key=repr)} "
                "(asset_id seulement, aucun chemin)")
    if set(request) != _REQUEST_KEYS:
        _refuse("request_invalid",
                f"clés exactement {sorted(_REQUEST_KEYS)}")
    if request.get("schema") != SCHEMA:
        _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")
    asset_id = validate_asset_id(request.get("asset_id"))
    duration = parse_rational(request.get("duration"), "duration")
    if duration <= 0:
        _refuse("duration_invalid", "duration: durée strictement "
                "positive attendue")
    if duration > MAX_DURATION_S:
        _refuse("duration_invalid",
                f"duration: {duration} > plafond {MAX_DURATION_S} s")
    raw_markers = request.get("markers")
    if not isinstance(raw_markers, list):
        _refuse("markers_invalid", "markers: liste attendue")
    if len(raw_markers) > MAX_MARKERS:
        _refuse("markers_invalid",
                f"markers: {len(raw_markers)} > plafond {MAX_MARKERS}")
    markers = [_validate_marker(raw, i, duration)
               for i, raw in enumerate(raw_markers)]

    seen_ids, seen_times = set(), set()
    for marker in markers:
        if marker["id"] in seen_ids:
            _refuse("duplicate_id", f"id en double: {marker['id']!r}")
        seen_ids.add(marker["id"])
        key = (marker["kind"], marker["start"])
        if key in seen_times:
            _refuse("duplicate_time",
                    f"doublon {marker['kind']} à {marker['start']} s "
                    "(après réduction rationnelle)")
        seen_times.add(key)

    for previous, current in zip(markers, markers[1:]):
        prev_key = (previous["start"], _KIND_RANK[previous["kind"]])
        cur_key = (current["start"], _KIND_RANK[current["kind"]])
        if cur_key <= prev_key:
            _refuse("not_monotone",
                    "markers non monotones: "
                    f"{previous['kind']}@{previous['start']} puis "
                    f"{current['kind']}@{current['start']} "
                    "(tri par début, chapitre avant marqueur)")

    # Chevauchement au sein d'un même type. Fin effective : fin
    # explicite, sinon pour un chapitre le chapitre suivant ou la
    # durée, sinon le début même (point, ne recouvre rien).
    for kind in KINDS:
        own = [m for m in markers if m["kind"] == kind]
        for i, marker in enumerate(own):
            if marker["end"] is not None:
                effective_end = marker["end"]
            elif kind == "chapter":
                effective_end = own[i + 1]["start"] \
                    if i + 1 < len(own) else duration
            else:
                effective_end = marker["start"]
            marker["effective_end"] = effective_end
            if i + 1 < len(own) and effective_end > own[i + 1]["start"]:
                _refuse("overlap",
                        f"chevauchement {kind}: [{marker['start']}, "
                        f"{effective_end}) recouvre le suivant à "
                        f"{own[i + 1]['start']}")
    return {"asset_id": asset_id, "duration": duration,
            "markers": markers}


def _marker_dict(marker):
    return {"id": marker["id"], "kind": marker["kind"],
            "start": _rational_dict(marker["start"]),
            "end": _rational_dict(marker["end"])
            if marker["end"] is not None else None,
            "effective_end": _rational_dict(marker["effective_end"]),
            "title": marker["title"], "color": marker["color"],
            "comment": marker["comment"]}


def build_collection(request):
    """Collection validée et sérialisable ; rien n'est publié."""
    valid = validate_collection(request)
    chapters = [m for m in valid["markers"] if m["kind"] == "chapter"]
    return {
        "schema": RESULT_SCHEMA,
        "asset_id": valid["asset_id"],
        "duration": _rational_dict(valid["duration"]),
        "markers": [_marker_dict(m) for m in valid["markers"]],
        "counts": {"chapter": len(chapters),
                   "marker": len(valid["markers"]) - len(chapters)},
        "simulated": True,
        "published": False,
    }


def format_timestamp(start):
    """``MM:SS`` (``H:MM:SS`` dès 1 h), seconde plancher exacte."""
    if not isinstance(start, Fraction) or start < 0:
        _refuse("time_invalid", "horodatage: Fraction >= 0 attendue")
    total = start.numerator // start.denominator  # plancher exact
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def _export_id(payload):
    canonical = json.dumps(payload, sort_keys=True,
                           separators=(",", ":"), ensure_ascii=True)
    return "exp_" + hashlib.sha256(canonical.encode()).hexdigest()[:32]


def export_chapters(request, profile="generic"):
    """Bloc texte de chapitres, local seulement, jamais publié.

    ``profile="youtube"`` applique en plus les règles simulées
    (premier chapitre à 0, >= 3 chapitres, >= 10 s chacun) ; elles
    ne sont pas vérifiées sur la plateforme réelle.
    """
    if profile not in PROFILES:
        _refuse("profile_invalid",
                f"profile doit être dans {list(PROFILES)}")
    valid = validate_collection(request)
    chapters = [m for m in valid["markers"] if m["kind"] == "chapter"]
    if not chapters:
        _refuse("no_chapters", "aucun chapitre à exporter")
    if profile == "youtube":
        if chapters[0]["start"] != 0:
            _refuse("first_chapter_not_zero",
                    "profil youtube (simulé): premier chapitre à 0 "
                    f"exactement, reçu {chapters[0]['start']}")
        if len(chapters) < YOUTUBE_MIN_CHAPTERS:
            _refuse("too_few_chapters",
                    f"profil youtube (simulé): au moins "
                    f"{YOUTUBE_MIN_CHAPTERS} chapitres, reçu "
                    f"{len(chapters)}")
        for chapter in chapters:
            length = chapter["effective_end"] - chapter["start"]
            if length < YOUTUBE_MIN_CHAPTER_S:
                _refuse("chapter_too_short",
                        f"profil youtube (simulé): chapitre "
                        f"{chapter['title']!r} de {length} s < "
                        f"{YOUTUBE_MIN_CHAPTER_S} s")
    lines, exported = [], []
    previous_second = None
    for chapter in chapters:
        second = chapter["start"].numerator \
            // chapter["start"].denominator
        if previous_second is not None and second <= previous_second:
            _refuse("export_duplicate_timestamp",
                    "deux chapitres sur la même seconde exportée "
                    f"({format_timestamp(chapter['start'])}): "
                    "refus plutôt que fusion silencieuse")
        previous_second = second
        stamp = format_timestamp(chapter["start"])
        lines.append(f"{stamp} {chapter['title']}")
        exported.append({
            "id": chapter["id"],
            "start": _rational_dict(chapter["start"]),
            "effective_end": _rational_dict(chapter["effective_end"]),
            "timestamp": stamp, "title": chapter["title"]})
    payload = {"schema": EXPORT_SCHEMA,
               "asset_id": valid["asset_id"], "profile": profile,
               "duration": _rational_dict(valid["duration"]),
               "chapters": exported, "text": "\n".join(lines)}
    return {**payload, "export_id": _export_id(payload),
            "status": "local_export_only", "published": False,
            "requires_approved_plan": True, "simulated": True}


def publish_chapters(export, approved_plan=None):
    """Porte de publication : refuse sans plan approuvé exact.

    Même avec un plan approuvé, ce prototype ne publie rien sur
    aucune plateforme : il retourne la description de l'opération
    qu'un connecteur réel, séparé et approuvé, effectuerait, avec
    ``published`` toujours False (simulation).
    """
    if not isinstance(export, dict) \
            or export.get("schema") != EXPORT_SCHEMA:
        _refuse("export_invalid", f"export {EXPORT_SCHEMA!r} attendu")
    payload = {key: export.get(key) for key in _EXPORT_PAYLOAD_KEYS}
    if export.get("export_id") != _export_id(payload):
        _refuse("export_tampered",
                "export_id incohérent avec le contenu (modifié ?)")
    if export.get("published") is not False:
        _refuse("export_invalid", "export déjà marqué publié")
    # Revalider le contenu même si l'id a été recalculé : l'id prouve
    # l'intégrité par rapport à un contenu, pas que ce contenu est
    # sain (titres sans injection, temps monotones, profil connu).
    if payload["profile"] not in PROFILES \
            or not isinstance(payload["text"], str) \
            or not isinstance(payload["chapters"], list) \
            or not payload["chapters"]:
        _refuse("export_invalid", "export: profil/texte/chapitres")
    validate_asset_id(payload["asset_id"])
    duration = parse_rational(payload["duration"], "duration")
    if duration <= 0 or duration > MAX_DURATION_S \
            or len(payload["chapters"]) > MAX_MARKERS:
        _refuse("export_invalid", "export: durée/nombre de chapitres")
    expected_lines, previous, previous_second = [], None, None
    seen_ids = set()
    for i, chapter in enumerate(payload["chapters"]):
        if not isinstance(chapter, dict) or set(chapter) != {
                "id", "start", "effective_end", "timestamp", "title"}:
            _refuse("export_invalid", f"chapitre {i}: forme invalide")
        if not isinstance(chapter["id"], str) \
                or not _ASSET_RE.fullmatch(chapter["id"]) \
                or chapter["id"] in seen_ids:
            _refuse("export_invalid", f"chapitre {i}: id invalide/doublon")
        seen_ids.add(chapter["id"])
        start = parse_rational(chapter["start"], f"chapitre {i}.start")
        end = parse_rational(chapter["effective_end"],
                             f"chapitre {i}.effective_end")
        title = _validate_text(chapter["title"], "title",
                               MAX_TITLE_CHARS, allow_empty=False)
        second = start.numerator // start.denominator
        if end <= start or end > duration or start >= duration \
                or (previous is not None and start <= previous) \
                or (previous_second is not None
                    and second <= previous_second):
            _refuse("export_invalid",
                    f"chapitre {i}: temps non monotones, vides, hors "
                    "durée ou même seconde exportée")
        if chapter["timestamp"] != format_timestamp(start) \
                or title != chapter["title"]:
            _refuse("export_invalid",
                    f"chapitre {i}: horodatage/titre incohérent")
        if payload["profile"] == "youtube" and (
                (i == 0 and start != 0)
                or end - start < YOUTUBE_MIN_CHAPTER_S):
            _refuse("export_invalid",
                    f"chapitre {i}: règles youtube (simulées) violées")
        previous, previous_second = start, second
        expected_lines.append(f"{chapter['timestamp']} {title}")
    if payload["profile"] == "youtube" \
            and len(payload["chapters"]) < YOUTUBE_MIN_CHAPTERS:
        _refuse("export_invalid",
                "règles youtube (simulées): trop peu de chapitres")
    if payload["text"] != "\n".join(expected_lines):
        _refuse("export_invalid",
                "texte incohérent avec les chapitres (injection ?)")
    if not isinstance(approved_plan, dict):
        _refuse("plan_not_approved",
                "aucun plan approuvé: jamais de publication automatique")
    if set(approved_plan) != _PLAN_KEYS \
            or approved_plan.get("schema") != APPROVED_PLAN_SCHEMA:
        _refuse("plan_not_approved",
                f"plan {APPROVED_PLAN_SCHEMA!r} avec clés "
                f"{sorted(_PLAN_KEYS)} attendu")
    if approved_plan.get("approved") is not True:
        _refuse("plan_not_approved",
                "plan non approuvé (approved != true)")
    if approved_plan.get("export_id") != export["export_id"] \
            or approved_plan.get("asset_id") != export["asset_id"]:
        _refuse("plan_mismatch",
                "le plan approuvé ne vise pas cet export/asset")
    plan_id = approved_plan.get("plan_id")
    if not isinstance(plan_id, str) or not _ASSET_RE.fullmatch(plan_id):
        _refuse("plan_not_approved", "plan_id opaque attendu")
    return {"schema": EXPORT_SCHEMA, "export_id": export["export_id"],
            "plan_id": plan_id, "asset_id": export["asset_id"],
            "status": "approved_for_publication_simulated",
            "operation": {"op": "publish_chapter_text",
                          "profile": payload["profile"],
                          "text": payload["text"]},
            "published": False, "simulated": True}
