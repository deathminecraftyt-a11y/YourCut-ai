"""Catalogue d'effets généré — prototype de logique pure (intégration D).

Selon ``docs/catalogue/integration-d.md`` §2.1-2.2 : le registre est
**injecté** par l'appelant (liste, ``{"effects": [...]}``, ou texte JSON
de ces formes). Ce module ne lit aucun fichier, ne touche pas
EffectCraft, n'enregistre aucun outil MCP et ne rend rien. Il parse le
registre injecté, classe chaque paramètre en P1 (simple, borné,
exposable en écriture), P2 (référence/analyse/non modélisable :
lecture seule, motif de refus honnête) ou P3 (paramètre simple d'un
effet partiel, exposable seulement avec ses limites déclarées et
acquittées), sert une pagination compacte bornée (jamais les fiches
complètes en liste) et valide des paramètres typés contre le catalogue
fermé, échec fermé : aucun paramètre inconnu, hors bornes ou non
quantifié ne passe, aucune normalisation partielle n'est rendue.

Aucune exception sur entrée illisible : tout refus est un ``Issue``
avec un code stable.
"""
from __future__ import annotations

import difflib
import json
import math
import re
from dataclasses import dataclass, field

__all__ = [
    "MAX_PAGE_SIZE", "DEFAULT_PAGE_SIZE", "MAX_QUERY_LEN",
    "Issue", "ParamSpec", "EffectSpec", "Catalogue",
    "ParseResult", "Page", "DetailResult", "ParamsResult",
    "parse_registry", "classify_param",
]

MAX_PAGE_SIZE = 100
DEFAULT_PAGE_SIZE = 50
MAX_QUERY_LEN = 128

_EFFECT_ID = re.compile(r"^ec\.[a-z0-9_]+\.[a-z0-9_]+$")
_PARAM_ID = re.compile(r"^[a-z][a-z0-9_]*$")

# Types logiques fermés P1 (integration-d §2.2) et alias de registre.
_P1_TYPES = {
    "number": "number", "float": "number", "double": "number",
    "slider": "number", "angle": "number", "percent": "number",
    "integer": "integer", "int": "integer",
    "boolean": "boolean", "bool": "boolean", "checkbox": "boolean",
    "enum": "enum", "popup": "enum", "dropdown": "enum", "select": "enum",
    "color": "color", "colour": "color",
    "point": "point", "point2d": "point", "position": "point",
}
# Types connus mais non exposables en écriture dans cette vague : P2,
# chacun avec son motif. Tout autre type est aussi P2 (inconnu).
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
_P2_MOTIFS = {
    "layer_reference": "référence de calque/composition non modélisable "
                       "en paramètre borné (P2 différé)",
    "file_reference": "référence de fichier interdite en paramètre libre (P2)",
    "expression": "expression libre interdite (P2)",
    "analysis_cache": "paramètre d'analyse à cache différé (P2)",
    "tracking_reference": "référence de tracking différée (P2)",
    "mask_path": "chemin de masque/roto différé (P2)",
    "curve_not_modelled": "courbe non modélisée dans cette vague (P2)",
    "gradient_not_modelled": "dégradé non modélisé dans cette vague (P2)",
    "text_not_modelled": "texte libre non modélisé dans cette vague (P2)",
    "unknown_param_type": "type de paramètre inconnu du catalogue fermé (P2)",
    "missing_bounds": "bornes absentes : paramètre non borné, non exposable (P2)",
    "invalid_bounds": "bornes invalides ou non finies (P2)",
    "missing_default": "défaut absent : l'hôte ne peut pas appliquer de "
                       "défaut du registre (P2)",
    "invalid_default": "défaut hors bornes ou de mauvais type (P2)",
    "missing_enum_options": "enum sans options déclarées (P2)",
    "invalid_enum_options": "options d'enum invalides ou en double (P2)",
    "invalid_quantization": "quantification invalide (P2)",
    "partial_limits_missing": "effet partiel sans limites déclarées : "
                              "non exposable tant qu'elles ne sont pas écrites (P3)",
}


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
    logical_type: str | None       # type fermé P1/P3, None si P2
    raw_type: str
    minimum: float | None = None
    maximum: float | None = None
    default: object = None
    options: tuple = ()
    quantization: float | None = None
    unit: str | None = None
    refusal_code: str | None = None
    motif: str | None = None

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
    params: tuple                  # tuple[ParamSpec]
    tier: str                      # "P1" | "P2" | "P3"
    exposure: str                  # "writable" | "conditional" | "read_only"
    refusal_motifs: tuple          # motifs P2/P3 distincts, ordre stable

    @property
    def writable(self):
        return self.exposure == "writable"

    def compact_dict(self):
        """Fiche de liste : ids/noms/catégories seulement, aucun paramètre."""
        return {"id": self.id, "name": self.name, "category": self.category,
                "category_slug": self.category_slug, "gpu": self.gpu,
                "tier": self.tier, "exposure": self.exposure,
                "writable": self.writable, "param_count": len(self.params)}

    def detail_dict(self):
        d = self.compact_dict()
        d.update({"status": self.status, "limits": list(self.limits),
                  "refusal_motifs": list(self.refusal_motifs),
                  "params": [p.to_dict() for p in self.params]})
        return d


@dataclass(frozen=True)
class ParseResult:
    catalogue: "Catalogue | None"
    errors: tuple = ()
    warnings: tuple = ()

    @property
    def ok(self):
        return self.catalogue is not None and not self.errors


@dataclass(frozen=True)
class Page:
    ok: bool
    items: tuple = ()              # fiches compactes (dicts)
    total: int = 0
    page: int = 1
    page_size: int = DEFAULT_PAGE_SIZE
    pages: int = 0
    errors: tuple = ()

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
                "errors": [e.to_dict() for e in self.errors]}


@dataclass(frozen=True)
class DetailResult:
    ok: bool
    effect: dict | None = None
    errors: tuple = ()
    suggestion: str | None = None


@dataclass(frozen=True)
class ParamsResult:
    ok: bool
    normalized: dict = field(default_factory=dict)
    errors: tuple = ()
    limits: tuple = ()


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) \
        and math.isfinite(v)


def _p2(param_id, raw_type, code):
    return ParamSpec(id=param_id, tier="P2", logical_type=None,
                     raw_type=raw_type, refusal_code=code,
                     motif=_P2_MOTIFS[code])


def classify_param(raw):
    """Classe un paramètre brut du registre : P1 si simple et borné,
    sinon P2 avec motif. Ne lève jamais ; un paramètre structurellement
    illisible (pas de dict/id) est signalé par l'appelant avant."""
    pid = raw.get("id") or raw.get("name") or ""
    raw_type = raw.get("type") or raw.get("kind") or ""
    if not isinstance(raw_type, str) or not raw_type.strip():
        return _p2(pid, str(raw_type), "unknown_param_type")
    key = raw_type.strip().lower()
    if key in _P2_TYPES:
        return _p2(pid, key, _P2_TYPES[key])
    logical = _P1_TYPES.get(key)
    if logical is None:
        return _p2(pid, key, "unknown_param_type")

    quant = raw.get("quantization", raw.get("step"))
    if quant is not None and not (_is_number(quant) and quant > 0):
        return _p2(pid, key, "invalid_quantization")
    if logical == "number" and quant is None:
        quant = 0.001  # milli par défaut (integration-d §2.2/§5)
    unit = raw.get("unit") if isinstance(raw.get("unit"), str) else None
    if "default" not in raw:
        return _p2(pid, key, "missing_default")
    default = raw["default"]

    if logical in ("number", "integer", "point"):
        lo, hi = raw.get("min"), raw.get("max")
        if lo is None or hi is None:
            return _p2(pid, key, "missing_bounds")
        if not (_is_number(lo) and _is_number(hi) and lo < hi):
            return _p2(pid, key, "invalid_bounds")
        if logical == "integer" and not (float(lo).is_integer()
                                         and float(hi).is_integer()):
            return _p2(pid, key, "invalid_bounds")
    else:
        lo = hi = None

    if logical == "number":
        if not (_is_number(default) and lo <= default <= hi):
            return _p2(pid, key, "invalid_default")
        default = float(default)
    elif logical == "integer":
        if not (isinstance(default, int) and not isinstance(default, bool)
                and lo <= default <= hi):
            return _p2(pid, key, "invalid_default")
        lo, hi = int(lo), int(hi)
    elif logical == "boolean":
        if not isinstance(default, bool):
            return _p2(pid, key, "invalid_default")
    elif logical == "enum":
        options = raw.get("options")
        if not options:
            return _p2(pid, key, "missing_enum_options")
        if (not isinstance(options, (list, tuple))
                or any(not isinstance(o, str) or not o for o in options)
                or len(set(options)) != len(options)):
            return _p2(pid, key, "invalid_enum_options")
        if default not in options:
            return _p2(pid, key, "invalid_default")
        return ParamSpec(pid, "P1", logical, key, default=default,
                         options=tuple(options), unit=unit)
    elif logical == "color":
        if not (isinstance(default, (list, tuple)) and len(default) in (3, 4)
                and all(_is_number(c) and 0.0 <= c <= 1.0 for c in default)):
            return _p2(pid, key, "invalid_default")
        default = tuple(float(c) for c in default)
        if quant is None:
            quant = 0.001
    elif logical == "point":
        if not (isinstance(default, (list, tuple)) and len(default) == 2
                and all(_is_number(c) and lo <= c <= hi for c in default)):
            return _p2(pid, key, "invalid_default")
        default = tuple(float(c) for c in default)
        if quant is None:
            quant = 0.001

    return ParamSpec(pid, "P1", logical, key, minimum=lo, maximum=hi,
                     default=default, quantization=quant, unit=unit)


class Catalogue:
    """Catalogue fermé, immuable, trié par id. Lecture et validation
    pures : aucun effet n'est appliqué, aucun rendu n'est promis."""

    def __init__(self, effects, registry_version=None):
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
            for p in e.params:
                param_tiers[p.tier] += 1
                if p.refusal_code:
                    refusals[p.refusal_code] = refusals.get(p.refusal_code, 0) + 1
        return {
            "registry_version": self.registry_version,
            "effects": len(self._effects),
            "gpu": sum(1 for e in self._effects if e.gpu),
            "params": sum(len(e.params) for e in self._effects),
            "effect_tiers": tiers,
            "param_tiers": param_tiers,
            "writable": sum(1 for e in self._effects if e.exposure == "writable"),
            "conditional": sum(1 for e in self._effects
                               if e.exposure == "conditional"),
            "read_only": sum(1 for e in self._effects
                             if e.exposure == "read_only"),
            "refusals_by_code": dict(sorted(refusals.items())),
            "categories": list(self.categories),
        }

    def list_effects(self, category=None, query=None, gpu_only=False,
                     tier=None, writable_only=False,
                     page=1, page_size=DEFAULT_PAGE_SIZE):
        """Pagination compacte bornée. Refus honnêtes (jamais de clamp
        silencieux) : page/taille invalides, catégorie ou palier
        inconnus, requête trop longue, page hors plage."""
        errors = []
        if not isinstance(page, int) or isinstance(page, bool) or page < 1:
            errors.append(Issue("invalid_page", "page doit être un entier ≥ 1"))
        if (not isinstance(page_size, int) or isinstance(page_size, bool)
                or not 1 <= page_size <= MAX_PAGE_SIZE):
            errors.append(Issue(
                "invalid_page_size",
                f"page_size doit être un entier entre 1 et {MAX_PAGE_SIZE}"))
        for name, flag in (("gpu_only", gpu_only), ("writable_only", writable_only)):
            if not isinstance(flag, bool):
                errors.append(Issue("invalid_filter", f"{name} doit être un booléen"))
        if tier is not None and tier not in ("P1", "P2", "P3"):
            errors.append(Issue("unknown_tier", "tier doit être P1, P2 ou P3"))
        cat_slug = None
        if category is not None:
            if not isinstance(category, str) or not category.strip():
                errors.append(Issue("unknown_category", "catégorie vide"))
            else:
                wanted = category.strip().casefold()
                match = [e.category_slug for e in self._effects
                         if e.category_slug.casefold() == wanted
                         or e.category.casefold() == wanted]
                if not match:
                    errors.append(Issue(
                        "unknown_category",
                        f"catégorie inconnue ; connues : {', '.join(self.categories)}"))
                else:
                    cat_slug = match[0]
        q = None
        if query is not None:
            if not isinstance(query, str):
                errors.append(Issue("invalid_query", "query doit être une chaîne"))
            elif len(query) > MAX_QUERY_LEN:
                errors.append(Issue(
                    "invalid_query",
                    f"query limitée à {MAX_QUERY_LEN} caractères"))
            elif query.strip():
                q = query.strip().casefold()
        if errors:
            return Page(ok=False, page=page if isinstance(page, int) else 1,
                        page_size=page_size if isinstance(page_size, int)
                        else DEFAULT_PAGE_SIZE,
                        errors=tuple(errors))

        selected = []
        for e in self._effects:
            if cat_slug and e.category_slug != cat_slug:
                continue
            if gpu_only and not e.gpu:
                continue
            if tier and e.tier != tier:
                continue
            if writable_only and e.exposure != "writable":
                continue
            if q and q not in e.id.casefold() and q not in e.name.casefold() \
                    and q not in e.category.casefold():
                continue
            selected.append(e)

        total = len(selected)
        pages = math.ceil(total / page_size) if total else 0
        if page > max(pages, 1):
            return Page(ok=False, total=total, page=page, page_size=page_size,
                        pages=pages, errors=(Issue(
                            "page_out_of_range",
                            f"page {page} hors plage : {pages} page(s), "
                            f"{total} effet(s)"),))
        start = (page - 1) * page_size
        items = tuple(e.compact_dict() for e in selected[start:start + page_size])
        return Page(ok=True, items=items, total=total, page=page,
                    page_size=page_size, pages=pages)

    def get_effect(self, effect_id):
        """Détail complet d'un effet par id ; refus avec suggestion si
        l'id est hors catalogue fermé."""
        if not isinstance(effect_id, str) or effect_id not in self._by_id:
            suggestion = None
            if isinstance(effect_id, str):
                close = difflib.get_close_matches(effect_id, self.ids, n=1)
                suggestion = close[0] if close else None
            return DetailResult(ok=False, suggestion=suggestion, errors=(Issue(
                "unknown_effect",
                "id hors catalogue fermé"
                + (f" ; proche : {suggestion}" if suggestion else "")),))
        return DetailResult(ok=True, effect=self._by_id[effect_id].detail_dict())

    def validate_params(self, effect_id, params, acknowledge_limits=False,
                        apply_defaults=True):
        """Valide un dict de paramètres contre la fiche fermée.

        Échec fermé : toutes les erreurs sont listées, ``normalized``
        reste vide si une seule existe. P2 = refus d'écriture avec
        motifs ; P3 = refus tant que les limites déclarées ne sont pas
        acquittées (``acknowledge_limits=True``)."""
        detail = self.get_effect(effect_id)
        if not detail.ok:
            return ParamsResult(ok=False, errors=detail.errors)
        effect = self._by_id[effect_id]
        if not isinstance(acknowledge_limits, bool) \
                or not isinstance(apply_defaults, bool):
            return ParamsResult(ok=False, errors=(Issue(
                "invalid_argument",
                "acknowledge_limits et apply_defaults doivent être des booléens"),))
        if effect.exposure == "read_only":
            code = ("not_writable_p2" if effect.tier == "P2"
                    else "partial_limits_missing")
            return ParamsResult(ok=False, limits=effect.limits, errors=(Issue(
                code,
                "effet non exposable en écriture : "
                + " ; ".join(effect.refusal_motifs)),))
        if effect.exposure == "conditional" and not acknowledge_limits:
            return ParamsResult(ok=False, limits=effect.limits, errors=(Issue(
                "p3_limits_not_acknowledged",
                "effet partiel (P3) : acquitter ses limites déclarées "
                "avant écriture : " + " ; ".join(effect.limits)),))
        if not isinstance(params, dict):
            return ParamsResult(ok=False, errors=(Issue(
                "invalid_params", "params doit être un objet {param_id: valeur}"),))

        specs = {p.id: p for p in effect.params}
        errors, normalized = [], {}
        for key in params:
            if not isinstance(key, str) or key not in specs:
                errors.append(Issue("unknown_param",
                                    f"paramètre inconnu : {key!r}",
                                    path=str(key)))
        for pid, spec in specs.items():
            if pid not in params:
                if apply_defaults:
                    normalized[pid] = (list(spec.default)
                                       if isinstance(spec.default, tuple)
                                       else spec.default)
                continue
            value, issue = _validate_value(spec, params[pid])
            if issue:
                errors.append(issue)
            else:
                normalized[pid] = value
        if errors:
            return ParamsResult(ok=False, limits=effect.limits,
                                errors=tuple(errors))
        return ParamsResult(ok=True, normalized=normalized, limits=effect.limits)


def _quantized(spec, value):
    step = spec.quantization
    if not step:
        return True
    ratio = value / step
    return abs(ratio - round(ratio)) < 1e-6


def _validate_value(spec, value):
    pid, kind = spec.id, spec.logical_type
    bad_type = Issue("invalid_type",
                     f"{pid} : type {kind} attendu", path=pid)
    if kind == "boolean":
        return (value, None) if isinstance(value, bool) else (None, bad_type)
    if kind == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            return None, bad_type
        if not spec.minimum <= value <= spec.maximum:
            return None, Issue("out_of_bounds",
                               f"{pid} hors [{spec.minimum}, {spec.maximum}]",
                               path=pid)
        return value, None
    if kind == "number":
        if not _is_number(value):
            return None, bad_type
        if not spec.minimum <= value <= spec.maximum:
            return None, Issue("out_of_bounds",
                               f"{pid} hors [{spec.minimum}, {spec.maximum}]",
                               path=pid)
        if not _quantized(spec, value):
            return None, Issue(
                "not_quantized",
                f"{pid} doit être un multiple de {spec.quantization}",
                path=pid)
        return float(value), None
    if kind == "enum":
        if not isinstance(value, str):
            return None, bad_type
        if value not in spec.options:
            return None, Issue("invalid_enum",
                               f"{pid} doit être parmi {list(spec.options)}",
                               path=pid)
        return value, None
    if kind == "color":
        if not (isinstance(value, (list, tuple)) and len(value) in (3, 4)
                and all(_is_number(c) for c in value)):
            return None, Issue("invalid_color",
                               f"{pid} : [r, g, b] ou [r, g, b, a] numériques",
                               path=pid)
        if any(not 0.0 <= c <= 1.0 for c in value):
            return None, Issue("out_of_bounds",
                               f"{pid} : canaux entre 0 et 1", path=pid)
        if any(not _quantized(spec, c) for c in value):
            return None, Issue("not_quantized",
                               f"{pid} : canaux multiples de "
                               f"{spec.quantization}", path=pid)
        return [float(c) for c in value], None
    if kind == "point":
        if not (isinstance(value, (list, tuple)) and len(value) == 2
                and all(_is_number(c) for c in value)):
            return None, Issue("invalid_point",
                               f"{pid} : [x, y] numériques", path=pid)
        if any(not spec.minimum <= c <= spec.maximum for c in value):
            return None, Issue("out_of_bounds",
                               f"{pid} : coordonnées hors "
                               f"[{spec.minimum}, {spec.maximum}]", path=pid)
        if any(not _quantized(spec, c) for c in value):
            return None, Issue("not_quantized",
                               f"{pid} : coordonnées multiples de "
                               f"{spec.quantization}", path=pid)
        return [float(c) for c in value], None
    return None, Issue("unknown_param_type", f"{pid} non modélisable", path=pid)


def parse_registry(raw):
    """Parse un registre injecté et construit le catalogue fermé.

    Formes acceptées : liste d'effets, ``{"effects": [...],
    "version": ...}``, ou texte/bytes JSON de ces formes. Erreurs
    structurelles (id invalide ou en double, paramètre sans id ou en
    double, registre vide/illisible) = échec fermé, catalogue ``None``.
    Paramètres non classables = P2 listés avec motif, jamais perdus.
    """
    errors, warnings = [], []
    version = None
    data = raw
    if isinstance(raw, (str, bytes)):
        try:
            data = json.loads(raw)
        except (ValueError, UnicodeDecodeError) as exc:
            return ParseResult(None, (Issue(
                "invalid_json", f"registre JSON illisible : {exc}"),))
    if isinstance(data, dict):
        if isinstance(data.get("version"), str):
            version = data["version"]
        data = data.get("effects")
    if not isinstance(data, list):
        return ParseResult(None, (Issue(
            "invalid_registry",
            "registre attendu : liste d'effets ou {\"effects\": [...]}"),))
    if not data:
        return ParseResult(None, (Issue(
            "empty_registry", "registre vide : aucun effet à cataloguer"),))

    effects, seen = [], set()
    for index, entry in enumerate(data):
        path = f"effects[{index}]"
        if not isinstance(entry, dict):
            errors.append(Issue("invalid_effect", "effet non objet", path))
            continue
        eid, name = entry.get("id"), entry.get("name")
        category = entry.get("category")
        gpu, status = entry.get("gpu", False), entry.get("status", "complete")
        limits = entry.get("limits", [])
        raw_params = entry.get("params", entry.get("parameters", []))
        if not isinstance(eid, str) or not _EFFECT_ID.match(eid):
            errors.append(Issue("invalid_effect_id",
                                f"id attendu ec.<catégorie>.<nom> : {eid!r}", path))
            continue
        if eid in seen:
            errors.append(Issue("duplicate_effect_id",
                                f"id en double : {eid}", path))
            continue
        seen.add(eid)
        if not isinstance(name, str) or not name.strip():
            errors.append(Issue("invalid_effect", "nom manquant", path))
            continue
        slug = eid.split(".")[1]
        if category is None:
            category = slug
        if not isinstance(category, str) or not category.strip():
            errors.append(Issue("invalid_effect", "catégorie manquante", path))
            continue
        if not isinstance(gpu, bool):
            errors.append(Issue("invalid_effect", "gpu doit être un booléen", path))
            continue
        if status not in ("complete", "partial"):
            errors.append(Issue("invalid_effect",
                                "status doit être complete ou partial", path))
            continue
        if (not isinstance(limits, (list, tuple))
                or any(not isinstance(x, str) or not x.strip() for x in limits)):
            errors.append(Issue("invalid_effect",
                                "limits doit être une liste de chaînes", path))
            continue
        if status == "complete" and limits:
            warnings.append(Issue("limits_on_complete",
                                  f"{eid} : limites déclarées sur un effet "
                                  "complet, ignorées", path))
            limits = []
        if not isinstance(raw_params, (list, tuple)):
            errors.append(Issue("invalid_effect",
                                "params doit être une liste", path))
            continue

        params, param_ids, structural = [], set(), False
        for p_index, raw_param in enumerate(raw_params):
            p_path = f"{path}.params[{p_index}]"
            if not isinstance(raw_param, dict):
                errors.append(Issue("invalid_param",
                                    "paramètre non objet", p_path))
                structural = True
                continue
            pid = raw_param.get("id") or raw_param.get("name")
            if not isinstance(pid, str) or not _PARAM_ID.match(pid):
                errors.append(Issue("invalid_param_id",
                                    f"id de paramètre invalide : {pid!r}", p_path))
                structural = True
                continue
            if pid in param_ids:
                errors.append(Issue("duplicate_param_id",
                                    f"paramètre en double : {pid}", p_path))
                structural = True
                continue
            param_ids.add(pid)
            spec = classify_param(raw_param)
            if status == "partial" and spec.tier == "P1":
                spec = ParamSpec(
                    spec.id, "P3", spec.logical_type, spec.raw_type,
                    spec.minimum, spec.maximum, spec.default, spec.options,
                    spec.quantization, spec.unit)
            params.append(spec)
        if structural:
            continue

        motifs = []
        for spec in params:
            if spec.motif and spec.motif not in motifs:
                motifs.append(spec.motif)
        if any(p.tier == "P2" for p in params):
            tier, exposure = "P2", "read_only"
        elif status == "partial":
            tier = "P3"
            if limits:
                exposure = "conditional"
            else:
                exposure = "read_only"
                motifs.append(_P2_MOTIFS["partial_limits_missing"])
        else:
            tier, exposure = "P1", "writable"
        effects.append(EffectSpec(
            id=eid, name=name.strip(), category=category.strip(),
            category_slug=slug, gpu=gpu, status=status,
            limits=tuple(x.strip() for x in limits), params=tuple(params),
            tier=tier, exposure=exposure, refusal_motifs=tuple(motifs)))

    if errors:
        return ParseResult(None, tuple(errors), tuple(warnings))
    return ParseResult(Catalogue(effects, registry_version=version),
                       (), tuple(warnings))
