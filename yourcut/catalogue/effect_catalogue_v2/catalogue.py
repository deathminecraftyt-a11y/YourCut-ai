"""Catalogue d'effets v2 — prototype corrigé, logique pure, fail-closed.

Corrige le prototype v1 (``effect_catalogue``) selon les trois plans/QA
``qa-plan-corrections-qa-effect.md``, ``qa-plan-corrections-effect.md`` et
``plan-corrections-qa-effect.md``. Aucune E/S, aucun registre réel lu,
aucun outil MCP enregistré : le registre est injecté par l'appelant.

Contrat v2 (décisions de prototype, à valider contre le registre réel) :

- **Budgets d'octets d'abord, plafonds dérivés ensuite.** Budgets nommés
  ci-dessous, mesurés en JSON compact (``separators=(",", ":")``) et
  garantis dans les deux modes ``ensure_ascii=False`` (UTF-8) et
  ``ensure_ascii=True``. Le détail d'un effet est estimé de façon
  conservative au parse ; au-dessus du budget, l'effet est **dégradé**
  P2 ``read_only`` et son détail est tronqué (paramètres omis comptés),
  jamais servi en entier. Même dégradation pour les plafonds de taille
  (nom, catégorie, limites, nombre de paramètres) : le catalogue reste
  listable, l'effet n'est jamais writable. Le structurel (catalogue
  ``None``) est réservé à la racine, à la version et à l'identité
  (ids invalides/en double, champs requis manquants ou mal typés).
- **Catégorie : slug exact sensible à la casse d'abord**, sinon
  affichage (NFC + ``casefold``). Sur les fixtures : ``simulation``
  → 22, ``Simulation`` → 23, ``sim`` → 1.
- **Arithmétique honnête.** Texte JSON parsé avec
  ``parse_float=Decimal`` : l'exactitude décimale vient de la source.
  Entrée directe ``float`` : sémantique = plus courte représentation
  décimale du float reçu (``0.1 + 0.2`` est refusé hors pas, assumé).
  Quantification = multiple exact (``Fraction``) après contrôle borné
  du nombre (magnitude, chiffres significatifs) — jamais de ``str()``
  sur un entier géant. ``-0.0`` normalisé en ``0.0`` partout.
- **Doublons JSON rejetés à tous les niveaux** (``object_pairs_hook``
  + matérialisation à pile bornée qui nomme le chemin), y compris dans
  les objets inconnus/P2 : refus structurel ``duplicate_key``.
- **NFC partout** : stockage, cohérence catégorie, requête catégorie,
  recherche, options d'enum et défaut, valeur d'enum validée.
  Alphabet des chaînes libres : pas de surrogates isolés, contrôles
  C0/C1/DEL, contrôles bidi ni zéro-largeur (dégradation P2 et
  assainissement pour les champs d'effet, P2 pour les paramètres).
- **Entrées directes bornées** : longueurs contrôlées avant toute
  boucle (texte/bytes, dict/list, clés, valeurs, arguments d'appel),
  aucune recopie d'entrée non bornée dans un message/``path``,
  ``classify_param`` direct plafonné comme au parse. Périmètre
  « aucune exception » : valeurs JSON-like (``dict/list/tuple/str/
  int/float/Decimal/bool/None``) ; objets Python arbitraires hors
  contrat. CPU/mémoire d'un graphe direct partagé amplifié par
  références répétées : limite assumée, bornée par les plafonds de
  comptage (effets × paramètres × options).
- **Version négociée** : forme dict requise, ``version == "1"``
  seulement (rupture assumée vs fixtures v1 ``synthetic-308-v1`` /
  ``small-v1`` et forme liste ; migration = fixtures v2 en ``"1"``).
"""
from __future__ import annotations

import difflib
import json
import math
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction

__all__ = [
    "SUPPORTED_VERSIONS",
    "PAGE_BUDGET_BYTES", "DETAIL_BUDGET_BYTES", "ERRORS_BUDGET_BYTES",
    "SUMMARY_BUDGET_BYTES", "VALIDATE_BUDGET_BYTES",
    "MAX_PAGE_SIZE", "DEFAULT_PAGE_SIZE", "MAX_QUERY_LEN",
    "MAX_REGISTRY_BYTES", "MAX_EFFECTS", "MAX_PARAMS_PER_EFFECT",
    "MAX_OPTIONS", "MAX_OPTION_LEN", "MAX_NAME_LEN", "MAX_CATEGORY_LEN",
    "MAX_LIMITS", "MAX_LIMIT_LEN", "MAX_ISSUES",
    "Issue", "ParamSpec", "EffectSpec", "Catalogue",
    "ParseResult", "Page", "DetailResult", "ParamsResult",
    "parse_registry", "classify_param",
]

SUPPORTED_VERSIONS = frozenset({"1"})

# --- Budgets d'octets (JSON compact, ensure_ascii False ET True) ---
PAGE_BUDGET_BYTES = 64 * 1024
DETAIL_BUDGET_BYTES = 64 * 1024
ERRORS_BUDGET_BYTES = 16 * 1024
SUMMARY_BUDGET_BYTES = 16 * 1024
VALIDATE_BUDGET_BYTES = 32 * 1024

# --- Plafonds dérivés des budgets (arithmétique dans la doc v2) ---
MAX_PAGE_SIZE = 50
DEFAULT_PAGE_SIZE = 50
MAX_QUERY_LEN = 64
MAX_REGISTRY_BYTES = 4 * 1024 * 1024
MAX_JSON_DEPTH = 12
MAX_JSON_NODES = 250_000
MAX_EFFECTS = 1024
MAX_PARAMS_PER_EFFECT = 64
MAX_OPTIONS = 32
MAX_OPTION_LEN = 24
MAX_NAME_LEN = 48
MAX_CATEGORY_LEN = 24
MAX_LIMITS = 4
MAX_LIMIT_LEN = 96
MAX_UNIT_LEN = 24
MAX_EFFECT_ID_LEN = 64
MAX_SLUG_LEN = 24
MAX_PARAM_ID_LEN = 32
MAX_RAW_TYPE_LEN = 32
MAX_VERSION_LEN = 32
MAX_ISSUES = 20            # marqueur de troncature inclus
MAX_MESSAGE_LEN = 256
MAX_RAW_STRING = 8192      # avant NFC/assainissement, par chaîne libre
MAX_VALIDATE_KEYS = 128
MAX_PAGE_NUMBER = 100_000
SUMMARY_CATEGORIES_SAMPLE = 32
# Nombres : magnitude et précision bornées avant toute conversion.
MAX_NUMBER_ABS = Decimal(10) ** 15
MIN_NUMBER_ABS = Decimal(10) ** -12
MAX_SIGNIFICANT_DIGITS = 15
MIN_STEP = Decimal(10) ** -9
DEFAULT_STEP = Decimal("0.001")

_EFFECT_ID = re.compile(r"^ec\.([a-z0-9_]+)\.([a-z0-9_]+)$")
_PARAM_ID = re.compile(r"^[a-z][a-z0-9_]*$")

_P1_TYPES = {
    "number": "number", "float": "number", "double": "number",
    "slider": "number", "angle": "number", "percent": "number",
    "integer": "integer", "int": "integer",
    "boolean": "boolean", "bool": "boolean", "checkbox": "boolean",
    "enum": "enum", "popup": "enum", "dropdown": "enum", "select": "enum",
    "color": "color", "colour": "color",
    "point": "point", "point2d": "point", "position": "point",
}
_P2_TYPES = {
    "layer": "layer_reference", "layer_ref": "layer_reference",
    "reference": "layer_reference", "comp_ref": "layer_reference",
    "file": "file_reference", "path": "file_reference",
    "expression": "expression",
    "analysis": "analysis_cache", "cache": "analysis_cache",
    "tracking": "tracking_reference", "track": "tracking_reference",
    "roto": "mask_path", "mask_path": "mask_path", "path_data": "mask_path",
    "curve": "curve_not_modelled", "gradient": "gradient_not_modelled",
    "text": "text_not_modelled", "string": "text_not_modelled",
}
_MOTIFS = {
    "layer_reference": "référence de calque/composition non modélisable (P2)",
    "file_reference": "référence de fichier interdite en paramètre libre (P2)",
    "expression": "expression libre interdite (P2)",
    "analysis_cache": "paramètre d'analyse à cache différé (P2)",
    "tracking_reference": "référence de tracking différée (P2)",
    "mask_path": "chemin de masque/roto différé (P2)",
    "curve_not_modelled": "courbe non modélisée dans cette vague (P2)",
    "gradient_not_modelled": "dégradé non modélisé dans cette vague (P2)",
    "text_not_modelled": "texte libre non modélisé dans cette vague (P2)",
    "unknown_param_type": "type de paramètre inconnu du catalogue fermé (P2)",
    "missing_bounds": "bornes absentes : paramètre non borné (P2)",
    "invalid_bounds": "bornes invalides, hors pas ou non finies (P2)",
    "missing_default": "défaut absent (P2)",
    "invalid_default": "défaut hors bornes, hors pas ou mauvais type (P2)",
    "missing_enum_options": "enum sans options déclarées (P2)",
    "invalid_enum_options": "options d'enum invalides ou en double après NFC (P2)",
    "invalid_quantization": "quantification invalide ou hors étendue (P2)",
    "partial_limits_missing": "effet partiel sans limites déclarées (P3)",
    "unknown_param_field": "champ de paramètre inconnu (P2)",
    "irrelevant_field": "champ sans objet pour ce type de paramètre (P2)",
    "alias_conflict": "alias en conflit (P2)",
    "invalid_param_id": "id de paramètre invalide (P2)",
    "invalid_param": "paramètre non objet (P2)",
    "too_many_fields": "trop de champs (P2)",
    "field_too_long": "champ trop long (P2)",
    "invalid_characters": "caractères interdits dans une chaîne libre (P2)",
    "invalid_unit": "unité invalide (P2)",
    "unknown_effect_field": "champ d'effet inconnu : effet dégradé (P2)",
    "limits_on_complete": "limites déclarées sur un effet complet : dégradé (P2)",
    "invalid_limits": "limites invalides : effet dégradé (P2)",
    "too_many_limits": "trop de limites : effet dégradé, limites tronquées (P2)",
    "too_many_params": "trop de paramètres : effet dégradé, détail tronqué (P2)",
    "detail_budget_exceeded": "détail au-dessus du budget d'octets : "
                              "effet dégradé, détail tronqué (P2)",
    "inconsistent_category": "affichage de catégorie incohérent pour ce "
                             "slug : effet dégradé (P2)",
    "effect_field_too_long": "nom/catégorie trop long : effet dégradé, "
                             "affichage tronqué (P2)",
    "effect_invalid_characters": "caractères interdits dans nom/catégorie : "
                                 "effet dégradé, affichage assaini (P2)",
}

# Matrice de pertinence champs × type logique (types P2/inconnus inclus :
# seuls id/name/type/kind y sont pertinents, tout le reste est signalé).
_PARAM_UNIVERSE = frozenset({
    "id", "name", "type", "kind", "min", "max", "default", "options",
    "quantization", "step", "unit",
})
_RELEVANT = {
    "number": frozenset({"id", "name", "type", "kind", "min", "max",
                         "default", "quantization", "step", "unit"}),
    "integer": frozenset({"id", "name", "type", "kind", "min", "max",
                          "default", "quantization", "step", "unit"}),
    "point": frozenset({"id", "name", "type", "kind", "min", "max",
                        "default", "quantization", "step", "unit"}),
    "color": frozenset({"id", "name", "type", "kind", "default",
                        "quantization", "step"}),
    "boolean": frozenset({"id", "name", "type", "kind", "default",
                          "quantization", "step"}),
    "enum": frozenset({"id", "name", "type", "kind", "default", "options",
                       "quantization", "step"}),
}
_RELEVANT_P2 = frozenset({"id", "name", "type", "kind"})
_EFFECT_FIELDS = frozenset({
    "id", "name", "category", "gpu", "status", "limits", "params",
})
_EFFECT_REQUIRED = ("id", "name", "category", "gpu", "status", "params")
_ROOT_FIELDS = frozenset({"version", "effects"})


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    path: str = ""

    def to_dict(self):
        d = {"code": self.code, "message": self.message}
        if self.path:
            d["path"] = self.path
        return d


@dataclass(frozen=True)
class ParamSpec:
    id: str
    tier: str                      # "P1" | "P2" | "P3"
    logical_type: str | None
    raw_type: str
    minimum: float | None = None
    maximum: float | None = None
    default: object = None
    options: tuple = ()
    quantization: float | None = None
    unit: str | None = None
    refusal_code: str | None = None
    refusal_codes: tuple = ()
    motif: str | None = None
    # Bornes/pas exacts (Decimal) pour la validation ; non sérialisés.
    minimum_exact: Decimal | None = None
    maximum_exact: Decimal | None = None
    quantization_exact: Decimal | None = None

    def to_dict(self):
        d = {"id": self.id, "tier": self.tier, "type": self.logical_type,
             "raw_type": self.raw_type}
        if self.logical_type is not None:
            if self.minimum is not None:
                d["min"] = self.minimum
                d["max"] = self.maximum
            d["default"] = (list(self.default)
                            if isinstance(self.default, tuple) else self.default)
            if self.options:
                d["options"] = list(self.options)
            if self.quantization is not None:
                d["quantization"] = self.quantization
            if self.unit:
                d["unit"] = self.unit
        if self.refusal_code:
            d["refusal_code"] = self.refusal_code
            d["refusal_codes"] = list(self.refusal_codes)
            d["motif"] = self.motif
        return d


@dataclass(frozen=True)
class EffectSpec:
    id: str
    name: str
    category: str
    category_slug: str
    gpu: bool
    status: str                    # "complete" | "partial"
    limits: tuple
    params: tuple                  # paramètres conservés (détail borné)
    tier: str                      # "P1" | "P2" | "P3"
    exposure: str                  # "writable" | "conditional" | "read_only"
    refusal_motifs: tuple
    refusal_codes: tuple = ()
    degraded: bool = False
    params_total: int = 0
    params_omitted: int = 0
    limits_total: int = 0
    limits_omitted: int = 0

    @property
    def writable(self):
        return self.exposure == "writable"

    def compact_dict(self):
        return {"id": self.id, "name": self.name, "category": self.category,
                "category_slug": self.category_slug, "gpu": self.gpu,
                "tier": self.tier, "exposure": self.exposure,
                "writable": self.writable, "degraded": self.degraded,
                "param_count": len(self.params),
                "params_total": self.params_total,
                "params_omitted": self.params_omitted}

    def detail_dict(self):
        d = self.compact_dict()
        d.update({"status": self.status, "limits": list(self.limits),
                  "limits_total": self.limits_total,
                  "limits_omitted": self.limits_omitted,
                  "refusal_codes": list(self.refusal_codes),
                  "refusal_motifs": list(self.refusal_motifs),
                  "params": [p.to_dict() for p in self.params]})
        return d


@dataclass(frozen=True)
class ParseResult:
    catalogue: "Catalogue | None"
    errors: tuple = ()
    warnings: tuple = ()
    errors_total: int = 0

    @property
    def ok(self):
        return self.catalogue is not None and not self.errors

    def to_dict(self):
        return {"ok": self.ok,
                "errors": [e.to_dict() for e in self.errors],
                "errors_total": self.errors_total,
                "warnings": [w.to_dict() for w in self.warnings]}


@dataclass(frozen=True)
class Page:
    ok: bool
    items: tuple = ()
    total: int = 0
    page: int = 1
    page_size: int = DEFAULT_PAGE_SIZE
    pages: int = 0
    errors: tuple = ()
    errors_total: int = 0

    @property
    def has_next(self):
        return self.ok and self.page < self.pages

    @property
    def has_prev(self):
        return self.ok and self.page > 1

    def to_dict(self):
        return {"ok": self.ok, "items": [dict(i) for i in self.items],
                "total": self.total, "page": self.page,
                "page_size": self.page_size, "pages": self.pages,
                "has_next": self.has_next, "has_prev": self.has_prev,
                "errors": [e.to_dict() for e in self.errors],
                "errors_total": self.errors_total}


@dataclass(frozen=True)
class DetailResult:
    ok: bool
    effect: dict | None = None
    errors: tuple = ()
    suggestion: str | None = None

    def to_dict(self):
        return {"ok": self.ok, "effect": self.effect,
                "suggestion": self.suggestion,
                "errors": [e.to_dict() for e in self.errors]}


@dataclass(frozen=True)
class ParamsResult:
    ok: bool
    normalized: dict = field(default_factory=dict)
    errors: tuple = ()
    limits: tuple = ()
    errors_total: int = 0

    def to_dict(self):
        return {"ok": self.ok, "normalized": dict(self.normalized),
                "limits": list(self.limits),
                "errors": [e.to_dict() for e in self.errors],
                "errors_total": self.errors_total}


class _IssueCollector:
    """Accumulation bornée : MAX_ISSUES stockées, marqueur inclus."""

    def __init__(self):
        self._stored = []
        self.total = 0

    def add(self, issue):
        self.total += 1
        if len(self._stored) < MAX_ISSUES - 1:
            self._stored.append(issue)

    def extend(self, issues):
        for issue in issues:
            self.add(issue)

    def result(self):
        stored = list(self._stored)
        if self.total > len(stored):
            stored.append(Issue(
                "errors_truncated",
                f"erreurs tronquées : {self.total} au total, "
                f"{MAX_ISSUES} affichées"))
        return tuple(stored), self.total


def _issue(code, message, path=""):
    # Messages construits uniquement de constantes et de valeurs bornées ;
    # ce garde-fou tronque en dernier ressort (jamais d'entrée recopiée).
    if len(message) > MAX_MESSAGE_LEN:
        message = message[:MAX_MESSAGE_LEN - 1] + "…"
    if len(path) > 96:
        path = path[:96]
    return Issue(code, message, path)


# ---------------------------------------------------------------------------
# Helpers bornés : alphabet, NFC, nombres exacts, estimation d'octets
# ---------------------------------------------------------------------------

_BIDI_AND_ZW = frozenset(
    "\u200b\u200c\u200d\u200e\u200f\u2060\ufeff\u061c"
    "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def _is_banned_char(ch):
    o = ord(ch)
    return (o < 0x20 or 0x7f <= o <= 0x9f or 0xd800 <= o <= 0xdfff
            or ch in _BIDI_AND_ZW)


def _free_status(value, max_len):
    """(statut, stocké_assaini_tronqué_NFC) pour une chaîne libre.

    Statut : "ok" | "invalid_type" | "empty" | "too_long" |
    "invalid_characters". Ne traite jamais plus de MAX_RAW_STRING
    caractères, quelle que soit la longueur d'entrée.
    """
    if not isinstance(value, str):
        return "invalid_type", ""
    too_long = len(value) > MAX_RAW_STRING
    raw = value[:MAX_RAW_STRING] if too_long else value
    banned = any(_is_banned_char(ch) for ch in raw)
    cleaned = "".join(" " if _is_banned_char(ch) else ch for ch in raw)
    cleaned = unicodedata.normalize("NFC", cleaned).strip()
    if len(cleaned) > max_len:
        too_long = True
        cleaned = unicodedata.normalize("NFC", cleaned[:max_len]).strip()
    if not cleaned:
        if banned and any(not ch.isspace() for ch in raw):
            return "invalid_characters", ""
        return "empty", ""
    if too_long:
        return "too_long", cleaned
    if banned:
        return "invalid_characters", cleaned
    return "ok", cleaned


def _nfc_bounded(value, max_raw):
    """NFC d'une chaîne d'appel bornée, ou None si trop longue/type."""
    if not isinstance(value, str) or len(value) > max_raw:
        return None
    if any(_is_banned_char(ch) for ch in value):
        return None
    return unicodedata.normalize("NFC", value).strip()


class _HugeInt:
    """Sentinelle parse_int : entier JSON trop de chiffres, jamais converti."""
    __slots__ = ("digits",)

    def __init__(self, digits):
        self.digits = digits


class _InvalidConstant:
    """Sentinelle parse_constant : NaN/Infinity JSON, refusés en aval."""
    __slots__ = ()


def _decimal_of(value):
    """Decimal exact borné, ou None. Contrôles avant toute conversion
    coûteuse : magnitude ≤ 1e15, ≥ 1e-12 si non nul, ≤ 15 chiffres
    significatifs. float = plus courte représentation décimale."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        if abs(value) > 10 ** 15:
            return None
        return Decimal(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        if value == 0:
            return Decimal(0)
        if abs(value) > 1e15 or abs(value) < 1e-12:
            return None
        dec = Decimal(str(value))  # str borné : magnitude déjà contrôlée
    elif isinstance(value, Decimal):
        if not value.is_finite():
            return None
        if value == 0:
            return Decimal(0)
        if abs(value) > MAX_NUMBER_ABS or abs(value) < MIN_NUMBER_ABS:
            return None
        dec = value
    else:
        return None
    digits = dec.as_tuple().digits
    # Chiffres significatifs : zéros de queue ignorés.
    end = len(digits)
    while end > 0 and digits[end - 1] == 0:
        end -= 1
    if end > MAX_SIGNIFICANT_DIGITS:
        return None
    return dec


def _is_quantized_exact(value_dec, step_dec):
    """Multiple exact, sans tolérance. Précondition : les deux Decimal
    sont déjà bornés par _decimal_of / la matrice du pas."""
    return (Fraction(value_dec) / Fraction(step_dec)).denominator == 1


def _to_float(dec):
    return 0.0 if dec == 0 else float(dec)


def _json_string_size(s):
    """Taille JSON exacte au pire des deux modes d'encodage.

    ensure_ascii=True domine toujours l'UTF-8 caractère par caractère
    (ASCII égal, BMP non-ASCII 6 ≥ 3, astral 12 ≥ 4) : la somme par
    caractère est donc exacte. Chaînes stockées bornées, sans contrôles.
    """
    if s.isascii():
        return len(s) + 2 + s.count('"') + s.count("\\")
    size = 2
    for ch in s:
        o = ord(ch)
        if o < 0x80:
            size += 2 if ch in '"\\' else 1
        elif o < 0x10000:
            size += 6
        else:
            size += 12
    return size


_FIXED_SIZE_CACHE = {}


def _fixed_string_size(s):
    size = _FIXED_SIZE_CACHE.get(s)
    if size is None:
        size = max(
            len(json.dumps(s, ensure_ascii=False).encode("utf-8")),
            len(json.dumps(s, ensure_ascii=True).encode("utf-8")))
        _FIXED_SIZE_CACHE[s] = size
    return size


def _param_detail_estimate(spec):
    size = 192  # clés, ponctuation, nombres (repr ≤ 24), booléens
    size += _json_string_size(spec.id) + _json_string_size(spec.raw_type)
    if spec.logical_type:
        size += _fixed_string_size(spec.logical_type)
    if spec.unit:
        size += _json_string_size(spec.unit)
    if isinstance(spec.default, str):
        size += _json_string_size(spec.default)
    for option in spec.options:
        size += _json_string_size(option) + 1
    for code in spec.refusal_codes:
        size += _fixed_string_size(code) + 1
    if spec.motif:
        size += _fixed_string_size(spec.motif)
    if spec.refusal_code:
        size += _fixed_string_size(spec.refusal_code)
    return size


def _header_detail_estimate(effect_fields, limits, refusal_codes, motifs):
    size = 512
    for value in effect_fields:
        size += _json_string_size(value)
    for limit in limits:
        size += _json_string_size(limit) + 1
    for code in refusal_codes:
        size += _fixed_string_size(code) + 1
    for motif in motifs:
        size += _fixed_string_size(motif) + 1
    return size


def _p2_spec(pid, raw_type, codes):
    codes = tuple(dict.fromkeys(codes))
    primary = codes[0]
    return ParamSpec(
        id=pid, tier="P2", logical_type=None, raw_type=raw_type,
        refusal_code=primary, refusal_codes=codes,
        motif=_MOTIFS[primary])


def _alias_values(raw, first, second):
    """Valeurs présentes non-None des deux alias (présence bornée)."""
    values = []
    for key in (first, second):
        if key in raw and raw[key] is not None:
            values.append(raw[key])
    return values


def _resolve_param_id(raw):
    """(id_stocké, codes) — première chaîne valide, id d'abord ; alias
    simultanés seulement s'ils sont égaux et valides, sinon conflit.
    Aucune comparaison de structures : scalaires bornés seulement."""
    values = _alias_values(raw, "id", "name")
    if not values:
        return "", ["invalid_param_id"]
    valid = [v for v in values
             if isinstance(v, str) and len(v) <= MAX_PARAM_ID_LEN
             and _PARAM_ID.match(v)]
    if len(values) == 2:
        if len(valid) == 2 and valid[0] == valid[1]:
            return valid[0], []
        return (valid[0] if valid else ""), ["alias_conflict"]
    if valid:
        return valid[0], []
    return "", ["invalid_param_id"]


def _resolve_raw_type(raw):
    """(clé_type, raw_type_stocké_borné, codes)."""
    values = _alias_values(raw, "type", "kind")
    if not values:
        return "", "", ["unknown_param_type"]
    keys = []
    for v in values:
        if isinstance(v, str) and len(v) > 64:
            keys.append("<too_long>")
        elif not isinstance(v, str):
            keys.append(None)
        else:
            keys.append(unicodedata.normalize("NFC", v).strip().lower())
    if len(values) == 2 and keys[0] != keys[1]:
        key = keys[0] or ""
        stored = key[:MAX_RAW_TYPE_LEN] if key else "<invalid>"
        return key, stored, ["alias_conflict"]
    key = keys[0]
    if key == "<too_long>":
        return "", "<too_long>", ["unknown_param_type"]
    if not key or any(_is_banned_char(ch) for ch in key):
        return "", "<invalid>", ["unknown_param_type"]
    if len(key) > MAX_RAW_TYPE_LEN:
        return key, "<too_long>", ["unknown_param_type"]
    return key, key, []


def _resolve_step(raw):
    """(Decimal|None, présent, codes) pour quantization/step."""
    values = _alias_values(raw, "quantization", "step")
    if not values:
        return None, False, []
    decs = [_decimal_of(v) for v in values]
    if len(values) == 2:
        if decs[0] is not None and decs[0] == decs[1]:
            return decs[0], True, []
        return None, True, ["alias_conflict"]
    if decs[0] is None:
        return None, True, ["invalid_quantization"]
    return decs[0], True, []


def classify_param(raw):
    """Classe un paramètre brut : P1 si simple, borné et pertinent,
    sinon P2 avec codes/motif. Ne lève jamais sur entrée JSON-like ;
    toutes les surfaces stockées sont plafonnées, y compris en appel
    direct (id, raw_type, unit, options, défaut)."""
    if not isinstance(raw, dict):
        return _p2_spec("", "", ["invalid_param"])
    pid, codes = _resolve_param_id(raw)
    key, raw_type, type_codes = _resolve_raw_type(raw)
    codes = codes + type_codes
    if len(raw) > 16:
        return _p2_spec(pid, raw_type, codes + ["too_many_fields"])

    # Champs inconnus / clés non-chaînes ou trop longues : comptés,
    # jamais recopiés.
    unknown = False
    present = set()
    for k in raw:
        if not isinstance(k, str) or len(k) > 64:
            unknown = True
        elif k not in _PARAM_UNIVERSE:
            unknown = True
        elif raw[k] is not None:
            present.add(k)
    if unknown:
        codes.append("unknown_param_field")

    logical = _P1_TYPES.get(key)
    if logical is None:
        primary = _P2_TYPES.get(key, "unknown_param_type")
        irrelevant = present - _RELEVANT_P2
        if irrelevant:
            codes.append("irrelevant_field")
        return _p2_spec(pid, raw_type, codes + [primary])

    irrelevant = present - _RELEVANT[logical]
    if irrelevant:
        codes.append("irrelevant_field")

    step, step_present, step_codes = _resolve_step(raw)
    codes = codes + step_codes

    # Matrice du pas par type.
    effective_step = None
    if logical in ("boolean", "enum"):
        # Pas présent validé en forme (≥ 0, fini, borné) puis ignoré.
        if step_present and not step_codes and step is not None and step < 0:
            codes.append("invalid_quantization")
    elif logical == "integer":
        if step_present and not step_codes and step != 1:
            codes.append("invalid_quantization")
    else:  # number / color / point : pas effectif, milli par défaut
        effective_step = step if step_present and not step_codes \
            else DEFAULT_STEP
        if step_present and not step_codes:
            if step < MIN_STEP:
                codes.append("invalid_quantization")
                effective_step = None

    unit = None
    if "unit" in present and logical in ("number", "integer", "point"):
        status, stored = _free_status(raw.get("unit"), MAX_UNIT_LEN)
        if status == "ok":
            unit = stored
        elif status == "too_long":
            codes.append("field_too_long")
        elif status == "invalid_characters":
            codes.append("invalid_characters")
        else:
            codes.append("invalid_unit")

    if codes:
        return _p2_spec(pid, raw_type, codes)
    if "default" not in raw:
        return _p2_spec(pid, raw_type, ["missing_default"])
    # default: None est une valeur présente invalide : elle échoue au
    # contrôle de type de chaque type ci-dessous (invalid_default).
    default = raw["default"]

    if logical in ("number", "integer", "point"):
        if raw.get("min") is None or raw.get("max") is None:
            return _p2_spec(pid, raw_type, ["missing_bounds"])
        lo, hi = _decimal_of(raw["min"]), _decimal_of(raw["max"])
        if lo is None or hi is None or not lo < hi:
            return _p2_spec(pid, raw_type, ["invalid_bounds"])
        if logical == "integer" and (lo != lo.to_integral_value()
                                     or hi != hi.to_integral_value()):
            return _p2_spec(pid, raw_type, ["invalid_bounds"])
        if logical in ("number", "point"):
            extent = hi - lo
            if effective_step > extent:
                return _p2_spec(pid, raw_type, ["invalid_quantization"])
            if not (_is_quantized_exact(lo, effective_step)
                    and _is_quantized_exact(hi, effective_step)):
                return _p2_spec(pid, raw_type, ["invalid_bounds"])
    else:
        lo = hi = None

    if logical == "number":
        dec = _decimal_of(default)
        if dec is None or not lo <= dec <= hi \
                or not _is_quantized_exact(dec, effective_step):
            return _p2_spec(pid, raw_type, ["invalid_default"])
        return ParamSpec(pid, "P1", logical, raw_type,
                         minimum=_to_float(lo), maximum=_to_float(hi),
                         default=_to_float(dec),
                         quantization=_to_float(effective_step), unit=unit,
                         minimum_exact=lo, maximum_exact=hi,
                         quantization_exact=effective_step)
    if logical == "integer":
        if not isinstance(default, int) or isinstance(default, bool) \
                or not lo <= default <= hi:
            return _p2_spec(pid, raw_type, ["invalid_default"])
        return ParamSpec(pid, "P1", logical, raw_type,
                         minimum=int(lo), maximum=int(hi), default=default,
                         unit=unit, minimum_exact=lo, maximum_exact=hi)
    if logical == "boolean":
        if not isinstance(default, bool):
            return _p2_spec(pid, raw_type, ["invalid_default"])
        return ParamSpec(pid, "P1", logical, raw_type, default=default)
    if logical == "enum":
        options = raw.get("options")
        if options is None or (isinstance(options, (list, tuple))
                               and len(options) == 0):
            return _p2_spec(pid, raw_type, ["missing_enum_options"])
        if not isinstance(options, (list, tuple)) \
                or len(options) > MAX_OPTIONS:
            return _p2_spec(pid, raw_type, ["invalid_enum_options"])
        stored_options = []
        for option in options:
            status, stored = _free_status(option, MAX_OPTION_LEN)
            if status != "ok":
                code = ("field_too_long" if status == "too_long"
                        else "invalid_characters"
                        if status == "invalid_characters"
                        else "invalid_enum_options")
                return _p2_spec(pid, raw_type, [code])
            stored_options.append(stored)
        if len(set(stored_options)) != len(stored_options):
            return _p2_spec(pid, raw_type, ["invalid_enum_options"])
        default_nfc = _nfc_bounded(default, MAX_OPTION_LEN + 32) \
            if isinstance(default, str) else None
        if default_nfc is None or default_nfc not in stored_options:
            return _p2_spec(pid, raw_type, ["invalid_default"])
        return ParamSpec(pid, "P1", logical, raw_type, default=default_nfc,
                         options=tuple(stored_options))
    if logical == "color":
        # Bornes implicites 0..1 : le pas doit diviser 1 (0.3 → P2).
        if effective_step > 1 or not _is_quantized_exact(
                Decimal(1), effective_step):
            return _p2_spec(pid, raw_type, ["invalid_quantization"])
        if not isinstance(default, (list, tuple)) \
                or len(default) not in (3, 4):
            return _p2_spec(pid, raw_type, ["invalid_default"])
        comps = [_decimal_of(c) for c in default]
        if any(c is None or not 0 <= c <= 1
               or not _is_quantized_exact(c, effective_step) for c in comps):
            return _p2_spec(pid, raw_type, ["invalid_default"])
        return ParamSpec(pid, "P1", logical, raw_type,
                         default=tuple(_to_float(c) for c in comps),
                         quantization=_to_float(effective_step),
                         quantization_exact=effective_step)
    # point
    if not isinstance(default, (list, tuple)) or len(default) != 2:
        return _p2_spec(pid, raw_type, ["invalid_default"])
    comps = [_decimal_of(c) for c in default]
    if any(c is None or not lo <= c <= hi
           or not _is_quantized_exact(c, effective_step) for c in comps):
        return _p2_spec(pid, raw_type, ["invalid_default"])
    return ParamSpec(pid, "P1", logical, raw_type,
                     minimum=_to_float(lo), maximum=_to_float(hi),
                     default=tuple(_to_float(c) for c in comps),
                     quantization=_to_float(effective_step), unit=unit,
                     minimum_exact=lo, maximum_exact=hi,
                     quantization_exact=effective_step)


_CATALOGUE_TOKEN = object()


class Catalogue:
    """Catalogue fermé, immuable, trié par id. Construction uniquement
    via parse_registry (jeton privé) : aucun contournement des budgets
    par construction directe. Lecture/validation pures."""

    def __init__(self, effects, registry_version=None, _token=None):
        if _token is not _CATALOGUE_TOKEN:
            raise ValueError("Catalogue se construit via parse_registry")
        self._effects = tuple(sorted(effects, key=lambda e: e.id))
        self._by_id = {e.id: e for e in self._effects}
        self.registry_version = registry_version

    def __len__(self):
        return len(self._effects)

    @property
    def ids(self):
        return tuple(e.id for e in self._effects)

    @property
    def categories(self):
        return tuple(sorted({e.category_slug for e in self._effects}))

    def summary(self):
        tiers = {"P1": 0, "P2": 0, "P3": 0}
        param_tiers = {"P1": 0, "P2": 0, "P3": 0}
        refusals = {}
        for e in self._effects:
            tiers[e.tier] += 1
            for code in e.refusal_codes:
                refusals[code] = refusals.get(code, 0) + 1
            for p in e.params:
                param_tiers[p.tier] += 1
                for code in p.refusal_codes:
                    refusals[code] = refusals.get(code, 0) + 1
        slugs = self.categories
        return {
            "registry_version": self.registry_version,
            "effects": len(self._effects),
            "gpu": sum(1 for e in self._effects if e.gpu),
            "params": sum(len(e.params) for e in self._effects),
            "params_total": sum(e.params_total for e in self._effects),
            "params_omitted": sum(e.params_omitted for e in self._effects),
            "degraded": sum(1 for e in self._effects if e.degraded),
            "effect_tiers": tiers,
            "param_tiers": param_tiers,
            "writable": sum(1 for e in self._effects
                            if e.exposure == "writable"),
            "conditional": sum(1 for e in self._effects
                               if e.exposure == "conditional"),
            "read_only": sum(1 for e in self._effects
                             if e.exposure == "read_only"),
            "refusals_by_code": dict(sorted(refusals.items())),
            "categories": list(slugs[:SUMMARY_CATEGORIES_SAMPLE]),
            "categories_total": len(slugs),
            "categories_truncated": len(slugs) > SUMMARY_CATEGORIES_SAMPLE,
        }

    def list_effects(self, category=None, query=None, gpu_only=False,
                     tier=None, writable_only=False,
                     page=1, page_size=DEFAULT_PAGE_SIZE):
        """Pagination compacte bornée, refus honnêtes sans clamp.

        Catégorie : slug exact sensible à la casse d'abord, sinon
        affichage NFC + casefold. Arguments bornés avant tout calcul
        (aucun entier géant formaté, aucun casefold de chaîne géante)."""
        collector = _IssueCollector()
        page_ok = isinstance(page, int) and not isinstance(page, bool) \
            and 1 <= page <= MAX_PAGE_NUMBER
        if not page_ok:
            collector.add(_issue("invalid_page",
                                 "page doit être un entier entre 1 et "
                                 f"{MAX_PAGE_NUMBER}"))
        size_ok = isinstance(page_size, int) \
            and not isinstance(page_size, bool) \
            and 1 <= page_size <= MAX_PAGE_SIZE
        if not size_ok:
            collector.add(_issue("invalid_page_size",
                                 "page_size doit être un entier entre 1 et "
                                 f"{MAX_PAGE_SIZE}"))
        for name, flag in (("gpu_only", gpu_only),
                           ("writable_only", writable_only)):
            if not isinstance(flag, bool):
                collector.add(_issue("invalid_filter",
                                     f"{name} doit être un booléen"))
        if tier is not None and not (isinstance(tier, str)
                                     and tier in ("P1", "P2", "P3")):
            collector.add(_issue("unknown_tier",
                                 "tier doit être P1, P2 ou P3"))
        selected_slugs = None      # mode slug exact
        selected_display = None    # mode affichage (casefold)
        if category is not None:
            wanted = _nfc_bounded(category, MAX_QUERY_LEN)
            if not wanted:
                collector.add(_issue("unknown_category",
                                     "catégorie vide ou invalide"))
            elif wanted in {e.category_slug for e in self._effects}:
                selected_slugs = {wanted}
            else:
                folded = wanted.casefold()
                if any(e.category.casefold() == folded
                       for e in self._effects):
                    selected_display = folded
                else:
                    collector.add(_issue(
                        "unknown_category",
                        "catégorie inconnue ; voir summary "
                        f"({len(self.categories)} catégories)"))
        q = None
        if query is not None:
            if not isinstance(query, str):
                collector.add(_issue("invalid_query",
                                     "query doit être une chaîne"))
            elif len(query) > MAX_QUERY_LEN:
                collector.add(_issue("invalid_query",
                                     f"query limitée à {MAX_QUERY_LEN} "
                                     "caractères"))
            else:
                cleaned = _nfc_bounded(query, MAX_QUERY_LEN)
                if cleaned is None:
                    collector.add(_issue("invalid_query",
                                         "query : caractères interdits"))
                elif cleaned:
                    q = cleaned.casefold()
        if collector.total:
            errors, total = collector.result()
            return Page(ok=False, page=page if page_ok else 1,
                        page_size=page_size if size_ok else DEFAULT_PAGE_SIZE,
                        errors=errors, errors_total=total)

        selected = []
        for e in self._effects:
            if selected_slugs is not None \
                    and e.category_slug not in selected_slugs:
                continue
            if selected_display is not None \
                    and e.category.casefold() != selected_display:
                continue
            if gpu_only and not e.gpu:
                continue
            if tier and e.tier != tier:
                continue
            if writable_only and e.exposure != "writable":
                continue
            if q and q not in e.id.casefold() \
                    and q not in e.name.casefold() \
                    and q not in e.category.casefold():
                continue
            selected.append(e)

        total = len(selected)
        pages = math.ceil(total / page_size) if total else 0
        if page > max(pages, 1):
            return Page(ok=False, total=total, page=page,
                        page_size=page_size, pages=pages,
                        errors=(_issue(
                            "page_out_of_range",
                            f"page hors plage : {pages} page(s), "
                            f"{total} effet(s)"),),
                        errors_total=1)
        start = (page - 1) * page_size
        items = tuple(e.compact_dict()
                      for e in selected[start:start + page_size])
        return Page(ok=True, items=items, total=total, page=page,
                    page_size=page_size, pages=pages)

    def get_effect(self, effect_id):
        """Détail borné par id ; id d'appel plafonné avant difflib."""
        if not isinstance(effect_id, str) \
                or not 1 <= len(effect_id) <= MAX_EFFECT_ID_LEN \
                or effect_id not in self._by_id:
            suggestion = None
            if isinstance(effect_id, str) \
                    and 1 <= len(effect_id) <= MAX_EFFECT_ID_LEN:
                close = difflib.get_close_matches(effect_id, self.ids, n=1)
                suggestion = close[0] if close else None
            return DetailResult(
                ok=False, suggestion=suggestion,
                errors=(_issue(
                    "unknown_effect",
                    "id hors catalogue fermé"
                    + (f" ; proche : {suggestion}" if suggestion else "")),))
        return DetailResult(ok=True,
                            effect=self._by_id[effect_id].detail_dict())

    def validate_params(self, effect_id, params, acknowledge_limits=False,
                        apply_defaults=True):
        """Valide contre la fiche fermée, échec fermé, erreurs bornées
        (MAX_ISSUES, marqueur inclus), normalized vide si une erreur."""
        detail = self.get_effect(effect_id)
        if not detail.ok:
            return ParamsResult(ok=False, errors=detail.errors,
                                errors_total=1)
        effect = self._by_id[effect_id]
        if not isinstance(acknowledge_limits, bool) \
                or not isinstance(apply_defaults, bool):
            return ParamsResult(
                ok=False, limits=effect.limits,
                errors=(_issue("invalid_argument",
                               "acknowledge_limits et apply_defaults "
                               "doivent être des booléens"),),
                errors_total=1)
        if effect.exposure == "read_only":
            code = ("not_writable_p2" if effect.tier == "P2"
                    else "partial_limits_missing")
            return ParamsResult(
                ok=False, limits=effect.limits,
                errors=(_issue(code,
                               "effet non exposable en écriture ; "
                               "motifs au détail"),),
                errors_total=1)
        if effect.exposure == "conditional" and not acknowledge_limits:
            return ParamsResult(
                ok=False, limits=effect.limits,
                errors=(_issue("p3_limits_not_acknowledged",
                               "effet partiel (P3) : acquitter ses "
                               "limites déclarées avant écriture"),),
                errors_total=1)
        if not isinstance(params, dict):
            return ParamsResult(
                ok=False, limits=effect.limits,
                errors=(_issue("invalid_params",
                               "params doit être un objet "
                               "{param_id: valeur}"),),
                errors_total=1)
        if len(params) > MAX_VALIDATE_KEYS:
            return ParamsResult(
                ok=False, limits=effect.limits,
                errors=(_issue("too_many_params",
                               f"params limité à {MAX_VALIDATE_KEYS} "
                               "clés"),),
                errors_total=1)

        specs = {p.id: p for p in effect.params}
        collector = _IssueCollector()
        normalized = {}
        for key in params:
            if not isinstance(key, str) or len(key) > MAX_PARAM_ID_LEN \
                    or key not in specs:
                # Clé jamais recopiée (type/longueur seulement, bornés).
                if isinstance(key, str):
                    label = f"chaîne de {min(len(key), 10 ** 6)} caractères"
                elif isinstance(key, int) and not isinstance(key, bool):
                    label = f"entier de {key.bit_length()} bits"
                else:
                    label = "clé non-chaîne"
                collector.add(_issue("unknown_param",
                                     f"paramètre inconnu : {label}"))
        for pid, spec in specs.items():
            if pid not in params:
                if apply_defaults:
                    normalized[pid] = (list(spec.default)
                                       if isinstance(spec.default, tuple)
                                       else spec.default)
                continue
            value, issue = _validate_value(spec, params[pid])
            if issue:
                collector.add(issue)
            else:
                normalized[pid] = value
        if collector.total:
            errors, total = collector.result()
            return ParamsResult(ok=False, limits=effect.limits,
                                errors=errors, errors_total=total)
        return ParamsResult(ok=True, normalized=normalized,
                            limits=effect.limits)


def _validate_value(spec, value):
    pid, kind = spec.id, spec.logical_type
    bad_type = _issue("invalid_type", f"{pid} : type {kind} attendu", pid)
    if kind == "boolean":
        return (value, None) if isinstance(value, bool) else (None, bad_type)
    if kind == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            return None, bad_type
        if abs(value) > 10 ** 15:
            return None, _issue("out_of_bounds",
                                f"{pid} hors bornes", pid)
        if not spec.minimum <= value <= spec.maximum:
            return None, _issue(
                "out_of_bounds",
                f"{pid} hors [{spec.minimum}, {spec.maximum}]", pid)
        return value, None
    if kind == "number":
        dec = _decimal_of(value)
        if dec is None:
            if isinstance(value, (int, float, Decimal)) \
                    and not isinstance(value, bool):
                return None, _issue(
                    "invalid_number",
                    f"{pid} : nombre hors magnitude/précision bornées",
                    pid)
            return None, bad_type
        if not spec.minimum_exact <= dec <= spec.maximum_exact:
            return None, _issue(
                "out_of_bounds",
                f"{pid} hors [{spec.minimum}, {spec.maximum}]", pid)
        if not _is_quantized_exact(dec, spec.quantization_exact):
            return None, _issue(
                "not_quantized",
                f"{pid} doit être un multiple de {spec.quantization}", pid)
        return _to_float(dec), None
    if kind == "enum":
        if not isinstance(value, str):
            return None, bad_type
        cleaned = _nfc_bounded(value, MAX_OPTION_LEN + 32)
        if cleaned is None or cleaned not in spec.options:
            return None, _issue(
                "invalid_enum",
                f"{pid} : option inconnue "
                f"({len(spec.options)} options au détail)", pid)
        return cleaned, None
    if kind == "color":
        if not isinstance(value, (list, tuple)) or len(value) not in (3, 4):
            return None, _issue("invalid_color",
                                f"{pid} : [r, g, b] ou [r, g, b, a] "
                                "numériques", pid)
        comps = [_decimal_of(c) for c in value]
        if any(c is None for c in comps):
            return None, _issue("invalid_number",
                                f"{pid} : canal non numérique borné", pid)
        if any(not 0 <= c <= 1 for c in comps):
            return None, _issue("out_of_bounds",
                                f"{pid} : canaux entre 0 et 1", pid)
        if any(not _is_quantized_exact(c, spec.quantization_exact)
               for c in comps):
            return None, _issue(
                "not_quantized",
                f"{pid} : canaux multiples de {spec.quantization}", pid)
        return [_to_float(c) for c in comps], None
    if kind == "point":
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            return None, _issue("invalid_point",
                                f"{pid} : [x, y] numériques", pid)
        comps = [_decimal_of(c) for c in value]
        if any(c is None for c in comps):
            return None, _issue("invalid_number",
                                f"{pid} : coordonnée non numérique "
                                "bornée", pid)
        if any(not spec.minimum_exact <= c <= spec.maximum_exact
               for c in comps):
            return None, _issue(
                "out_of_bounds",
                f"{pid} : coordonnées hors "
                f"[{spec.minimum}, {spec.maximum}]", pid)
        if any(not _is_quantized_exact(c, spec.quantization_exact)
               for c in comps):
            return None, _issue(
                "not_quantized",
                f"{pid} : coordonnées multiples de {spec.quantization}",
                pid)
        return [_to_float(c) for c in comps], None
    return None, _issue("unknown_param_type",
                        f"{pid} non modélisable", pid)


# ---------------------------------------------------------------------------
# Parse : JSON borné (doublons, profondeur, Decimal à la source) + direct
# ---------------------------------------------------------------------------

class _JObject:
    """Objet JSON en paires, pour détecter les clés en double avec chemin."""
    __slots__ = ("pairs",)

    def __init__(self, pairs):
        self.pairs = pairs


class _Structural(Exception):
    def __init__(self, issue):
        self.issue = issue


def _materialize(node, path, depth, counter):
    """Convertit _JObject/list en dict/list, borné en profondeur et en
    nœuds. Doublon de clé à n'importe quel niveau = refus structurel
    au chemin borné (clé inconnue jamais recopiée)."""
    counter[0] += 1
    if counter[0] > MAX_JSON_NODES:
        raise _Structural(_issue("registry_too_large",
                                 "registre : trop de nœuds JSON", path))
    if depth > MAX_JSON_DEPTH:
        raise _Structural(_issue("invalid_registry",
                                 "registre JSON trop imbriqué", path))
    if isinstance(node, _JObject):
        if len(node.pairs) > 4096:
            raise _Structural(_issue("registry_too_large",
                                     "objet JSON : trop de clés", path))
        out = {}
        for key, value in node.pairs:
            if key in out:
                named = key if key in _ROOT_FIELDS | _EFFECT_FIELDS \
                    | _PARAM_UNIVERSE else "<inconnue>"
                raise _Structural(_issue(
                    "duplicate_key",
                    f"clé JSON en double : {named}", path))
            segment = key if key in _ROOT_FIELDS | _EFFECT_FIELDS \
                | _PARAM_UNIVERSE else "<inconnue>"
            child = f"{path}.{segment}" if path else segment
            out[key] = _materialize(value, child, depth + 1, counter)
        return out
    if isinstance(node, list):
        if len(node) > MAX_JSON_NODES:
            raise _Structural(_issue("registry_too_large",
                                     "liste JSON trop grande", path))
        return [_materialize(v, f"{path}[{i}]" if len(node) <= 2048
                             else f"{path}[…]", depth + 1, counter)
                for i, v in enumerate(node)]
    return node


def _parse_json_text(raw):
    """(data|None, Issue|None) — taille avant parse, UTF-8 strict,
    Decimal à la source, doublons/profondeur/récursion rattrapés."""
    if isinstance(raw, bytes):
        if len(raw) > MAX_REGISTRY_BYTES:
            return None, _issue("registry_too_large",
                                f"registre limité à {MAX_REGISTRY_BYTES} "
                                "octets")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return None, _issue("invalid_json",
                                "registre bytes : UTF-8 strict attendu")
    else:
        if len(raw) > MAX_REGISTRY_BYTES:
            return None, _issue("registry_too_large",
                                f"registre limité à {MAX_REGISTRY_BYTES} "
                                "caractères")
        text = raw
        try:
            encoded = text.encode("utf-8")
        except UnicodeEncodeError:
            return None, _issue("invalid_json",
                                "registre texte : surrogate isolé refusé")
        if len(encoded) > MAX_REGISTRY_BYTES:
            return None, _issue("registry_too_large",
                                f"registre limité à {MAX_REGISTRY_BYTES} "
                                "octets")
    try:
        data = json.loads(
            text,
            object_pairs_hook=_JObject,
            parse_float=Decimal,
            parse_int=lambda s: int(s) if len(s.lstrip("-")) <= 16
            else _HugeInt(len(s.lstrip("-"))),
            parse_constant=lambda _s: _InvalidConstant(),
        )
        return _materialize(data, "", 0, [0]), None
    except _Structural as exc:
        return None, exc.issue
    except RecursionError:
        return None, _issue("invalid_registry",
                            "registre JSON trop imbriqué")
    except ValueError:
        return None, _issue("invalid_json", "registre JSON illisible")


def parse_registry(raw):
    """Parse un registre injecté et construit le catalogue fermé v2.

    Forme unique : ``{"version": "1", "effects": [...]}`` en dict
    direct ou texte/bytes JSON. Structurel = catalogue ``None``,
    erreurs bornées accumulées. Plafonds de taille et paramètres non
    classables = effet dégradé P2 ``read_only`` listé avec motifs,
    détail borné, jamais writable."""
    collector = _IssueCollector()
    data = raw
    if isinstance(raw, (str, bytes)):
        data, issue = _parse_json_text(raw)
        if issue is not None:
            return ParseResult(None, (issue,), (), 1)
    if isinstance(data, list):
        return ParseResult(None, (_issue(
            "invalid_registry",
            "forme liste refusée en v2 : {\"version\": \"1\", "
            "\"effects\": [...]} attendu"),), (), 1)
    if not isinstance(data, dict):
        return ParseResult(None, (_issue(
            "invalid_registry",
            "registre attendu : {\"version\": \"1\", "
            "\"effects\": [...]}"),), (), 1)
    if len(data) > 8:
        return ParseResult(None, (_issue(
            "invalid_registry", "racine : trop de champs"),), (), 1)

    version = None
    for key in data:
        if not isinstance(key, str) or len(key) > 64 \
                or key not in _ROOT_FIELDS:
            collector.add(_issue("unknown_root_field",
                                 "champ de racine inconnu"))
    if "version" not in data:
        collector.add(_issue("missing_version",
                             "version requise : \"1\""))
    else:
        raw_version = data["version"]
        cleaned = _nfc_bounded(raw_version, MAX_VERSION_LEN) \
            if isinstance(raw_version, str) else None
        if cleaned is None or cleaned not in SUPPORTED_VERSIONS:
            collector.add(_issue(
                "unsupported_version",
                "version non lisible par ce catalogue : \"1\" attendu"))
        else:
            version = cleaned
    effects_raw = data.get("effects")
    if not isinstance(effects_raw, (list, tuple)):
        collector.add(_issue("invalid_registry",
                             "effects doit être une liste"))
        errors, total = collector.result()
        return ParseResult(None, errors, (), total)
    if len(effects_raw) == 0:
        collector.add(_issue("empty_registry",
                             "registre vide : aucun effet"))
        errors, total = collector.result()
        return ParseResult(None, errors, (), total)
    if len(effects_raw) > MAX_EFFECTS:
        collector.add(_issue("registry_too_large",
                             f"effets limités à {MAX_EFFECTS}"))
        errors, total = collector.result()
        return ParseResult(None, errors, (), total)

    # Premier passage : validation par effet, dégradations collectées.
    drafts = []
    seen_ids = set()
    for index, entry in enumerate(effects_raw):
        path = f"effects[{index}]"
        draft = _parse_effect(entry, path, seen_ids, collector)
        if draft is not None:
            drafts.append(draft)

    # Cohérence catégorie : même slug, affichages NFC+casefold distincts.
    displays_by_slug = {}
    for draft in drafts:
        displays_by_slug.setdefault(draft["slug"], set()).add(
            draft["category"].casefold())
    for draft in drafts:
        if len(displays_by_slug[draft["slug"]]) > 1:
            draft["degradation"].append("inconsistent_category")

    effects = [_finalize_effect(draft) for draft in drafts]
    if collector.total:
        errors, total = collector.result()
        return ParseResult(None, errors, (), total)
    return ParseResult(
        Catalogue(effects, registry_version=version,
                  _token=_CATALOGUE_TOKEN), (), (), 0)


def _parse_effect(entry, path, seen_ids, collector):
    """Brouillon d'effet ou None si structurel. Les erreurs structurelles
    sont accumulées (double signal : champ inconnu + requis manquant)."""
    if not isinstance(entry, dict):
        collector.add(_issue("invalid_effect", "effet non objet", path))
        return None
    if len(entry) > 32:
        collector.add(_issue("invalid_effect",
                             "effet : trop de champs", path))
        return None
    structural = False
    degradation = []
    unknown_fields = 0
    for key in entry:
        if not isinstance(key, str) or len(key) > 64 \
                or key not in _EFFECT_FIELDS:
            unknown_fields += 1
    for required in _EFFECT_REQUIRED:
        if required not in entry:
            collector.add(_issue(
                "missing_effect_field",
                f"champ d'effet requis manquant : {required}", path))
            structural = True
    if unknown_fields:
        if structural:
            collector.add(_issue(
                "unknown_effect_field",
                f"{unknown_fields} champ(s) d'effet inconnu(s)", path))
        else:
            degradation.append("unknown_effect_field")

    eid = entry.get("id")
    slug = None
    if not isinstance(eid, str) or len(eid) > MAX_EFFECT_ID_LEN:
        collector.add(_issue("invalid_effect_id",
                             "id attendu ec.<slug>.<nom>, borné", path))
        structural = True
    else:
        match = _EFFECT_ID.match(eid)
        if not match or len(match.group(1)) > MAX_SLUG_LEN:
            collector.add(_issue("invalid_effect_id",
                                 "id attendu ec.<slug>.<nom>, borné", path))
            structural = True
        elif eid in seen_ids:
            collector.add(_issue("duplicate_effect_id",
                                 f"id en double : {eid}", path))
            structural = True
        else:
            seen_ids.add(eid)
            slug = match.group(1)

    name = category = ""
    for field_name, max_len in (("name", MAX_NAME_LEN),
                                ("category", MAX_CATEGORY_LEN)):
        if field_name not in entry:
            continue
        status, stored = _free_status(entry[field_name], max_len)
        if status in ("invalid_type", "empty"):
            collector.add(_issue("invalid_effect",
                                 f"{field_name} : chaîne non vide "
                                 "attendue", path))
            structural = True
        else:
            if status == "too_long":
                degradation.append("effect_field_too_long")
            elif status == "invalid_characters":
                degradation.append("effect_invalid_characters")
            if field_name == "name":
                name = stored
            else:
                category = stored

    gpu = entry.get("gpu")
    if "gpu" in entry and not isinstance(gpu, bool):
        collector.add(_issue("invalid_effect",
                             "gpu doit être un booléen", path))
        structural = True
    status_value = entry.get("status")
    if "status" in entry and status_value not in ("complete", "partial"):
        collector.add(_issue("invalid_effect",
                             "status doit être complete ou partial", path))
        structural = True

    limits, limits_total = [], 0
    raw_limits = entry.get("limits", [])
    if not isinstance(raw_limits, (list, tuple)):
        collector.add(_issue("invalid_effect",
                             "limits doit être une liste", path))
        structural = True
    else:
        limits_total = len(raw_limits)
        if limits_total > MAX_LIMITS:
            degradation.append("too_many_limits")
        for item in raw_limits[:MAX_LIMITS]:
            item_status, stored = _free_status(item, MAX_LIMIT_LEN)
            if item_status in ("invalid_type", "empty") or not stored:
                degradation.append("invalid_limits")
                if item_status == "invalid_characters":
                    degradation.append("effect_invalid_characters")
            else:
                if item_status == "too_long":
                    degradation.append("effect_field_too_long")
                elif item_status == "invalid_characters":
                    degradation.append("effect_invalid_characters")
                limits.append(stored)
        if status_value == "complete" and limits_total > 0:
            degradation.append("limits_on_complete")

    params, params_total = [], 0
    raw_params = entry.get("params")
    if "params" in entry and not isinstance(raw_params, (list, tuple)):
        collector.add(_issue("invalid_effect",
                             "params doit être une liste", path))
        structural = True
    elif isinstance(raw_params, (list, tuple)):
        params_total = len(raw_params)
        if params_total > MAX_PARAMS_PER_EFFECT:
            degradation.append("too_many_params")
        param_ids = set()
        for p_index, raw_param in enumerate(
                raw_params[:MAX_PARAMS_PER_EFFECT]):
            p_path = f"{path}.params[{p_index}]"
            if not isinstance(raw_param, dict):
                collector.add(_issue("invalid_param",
                                     "paramètre non objet", p_path))
                structural = True
                continue
            pid, pid_codes = _resolve_param_id(raw_param)
            if pid_codes or not pid:
                collector.add(_issue(
                    "invalid_param_id",
                    "id de paramètre invalide ou alias en conflit",
                    p_path))
                structural = True
                continue
            if pid in param_ids:
                collector.add(_issue("duplicate_param_id",
                                     f"paramètre en double : {pid}",
                                     p_path))
                structural = True
                continue
            param_ids.add(pid)
            params.append(classify_param(raw_param))

    if structural:
        return None
    return {
        "id": eid, "name": name, "category": category, "slug": slug,
        "gpu": gpu, "status": status_value, "limits": limits,
        "limits_total": limits_total, "params": params,
        "params_total": params_total,
        "degradation": list(dict.fromkeys(degradation)),
    }


def _finalize_effect(draft):
    """Palier/exposition + détail borné par dégradation (troncature)."""
    params = list(draft["params"])
    if draft["status"] == "partial":
        params = [
            ParamSpec(p.id, "P3", p.logical_type, p.raw_type, p.minimum,
                      p.maximum, p.default, p.options, p.quantization,
                      p.unit, p.refusal_code, p.refusal_codes, p.motif,
                      p.minimum_exact, p.maximum_exact,
                      p.quantization_exact)
            if p.tier == "P1" else p
            for p in params]
    degradation = list(draft["degradation"])

    def refusal_codes(kept, extra):
        codes = list(extra)
        if draft["status"] == "partial" and not draft["limits"] \
                and not any(p.tier == "P2" for p in kept) and not extra:
            codes.append("partial_limits_missing")
        return list(dict.fromkeys(codes))

    def motifs_for(codes):
        return tuple(dict.fromkeys(_MOTIFS[c] for c in codes))

    # Budget détail : estimation conservative, abandon des paramètres
    # de fin jusqu'à tenir ; l'abandon dégrade l'effet en P2.
    kept = list(params)
    while True:
        codes = refusal_codes(kept, degradation)
        motifs = motifs_for(codes)
        estimate = _header_detail_estimate(
            [draft["id"], draft["name"], draft["category"], draft["slug"],
             draft["status"]],
            draft["limits"], codes, motifs)
        estimate += sum(_param_detail_estimate(p) for p in kept)
        if estimate <= DETAIL_BUDGET_BYTES or not kept:
            break
        kept.pop()
        if "detail_budget_exceeded" not in degradation:
            degradation.append("detail_budget_exceeded")

    codes = refusal_codes(kept, degradation)
    motifs = motifs_for(codes)
    # Motifs des paramètres P2 conservés, après ceux de l'effet.
    param_motifs = []
    for p in kept:
        if p.motif and p.motif not in motifs \
                and p.motif not in param_motifs:
            param_motifs.append(p.motif)
    # Les motifs paramètres comptent dans le détail : si leur ajout
    # dépasse l'estimation, tronquer encore (boucle bornée par kept).
    while kept and estimate + sum(_fixed_string_size(m) + 1
                                  for m in param_motifs) \
            > DETAIL_BUDGET_BYTES:
        kept.pop()
        if "detail_budget_exceeded" not in degradation:
            degradation.append("detail_budget_exceeded")
        codes = refusal_codes(kept, degradation)
        motifs = motifs_for(codes)
        param_motifs = []
        for p in kept:
            if p.motif and p.motif not in motifs \
                    and p.motif not in param_motifs:
                param_motifs.append(p.motif)
        estimate = _header_detail_estimate(
            [draft["id"], draft["name"], draft["category"], draft["slug"],
             draft["status"]],
            draft["limits"], codes, motifs)
        estimate += sum(_param_detail_estimate(p) for p in kept)

    degraded = bool(degradation)
    if degraded or any(p.tier == "P2" for p in kept) \
            or len(kept) < draft["params_total"]:
        tier, exposure = "P2", "read_only"
        if len(kept) < draft["params_total"] and not degraded:
            # Paramètres omis sans code de dégradation : ne devrait pas
            # arriver (too_many_params/detail_budget couvrent), garde-fou.
            degradation.append("detail_budget_exceeded")
            degraded = True
            codes = refusal_codes(kept, degradation)
            motifs = motifs_for(codes)
    elif draft["status"] == "partial":
        tier = "P3"
        exposure = "conditional" if draft["limits"] else "read_only"
    else:
        tier, exposure = "P1", "writable"

    all_motifs = tuple(dict.fromkeys(list(motifs) + param_motifs))
    return EffectSpec(
        id=draft["id"], name=draft["name"], category=draft["category"],
        category_slug=draft["slug"], gpu=draft["gpu"],
        status=draft["status"], limits=tuple(draft["limits"]),
        params=tuple(kept), tier=tier, exposure=exposure,
        refusal_motifs=all_motifs, refusal_codes=tuple(codes),
        degraded=degraded, params_total=draft["params_total"],
        params_omitted=draft["params_total"] - len(kept),
        limits_total=draft["limits_total"],
        limits_omitted=draft["limits_total"] - len(draft["limits"]))
