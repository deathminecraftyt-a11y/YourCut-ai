"""Contrat pur « analyse OCR IA » — prototype, aucun modèle réel.

Logique pure, bibliothèque standard uniquement : aucune E/S, aucun
réseau, aucun sous-processus, aucune image n'entre ni ne sort. Les
blocs de texte sont *déclarés* (sortie simulée d'un futur moteur OCR
séparé) ; ce module ne fait que valider le contrat et refuser
fail-closed tout ce qui sort des bornes. Jamais de clamp silencieux.
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass

# Langues fermées : toute autre valeur (y compris "auto", "und", casse
# différente, code régional "fr-BE") est refusée.
LANGUAGES = frozenset({"fr", "en", "nl", "de", "es", "it", "pt"})
READING_ORDERS = frozenset({"haut_bas_gauche_droite", "gauche_droite_haut_bas"})
SOURCE_KINDS = frozenset({"image", "video_frame"})
ENGINE_KINDS = frozenset({"en_processus", "moteur_separe"})
PERMISSIVE_LICENCES = frozenset(
    {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "CC0-1.0"}
)
COPYLEFT_LICENCES = frozenset({"GPL-2.0", "GPL-3.0", "AGPL-3.0", "LGPL-3.0"})

MAX_BLOCKS_HARD = 500
MAX_TEXT_CHARS = 500
MIN_BOX_SIDE = 0.001  # côté minimal d'une boîte normalisée
MIN_DIM_PX, MAX_DIM_PX = 16, 16384
MAX_FRAME_TIME_S = 86400.0

_ASSET_RE = re.compile(r"^asset_[A-Za-z0-9_-]{32,64}$")
_BLOCK_RE = re.compile(r"^blk_[A-Za-z0-9_-]{1,32}$")
_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class OcrError(ValueError):
    """Refus typé, code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _fail(code, msg):
    raise OcrError(code, msg)


def _num(value, code, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _fail(code, f"nombre attendu, reçu {type(value).__name__}")
    v = float(value)
    if not math.isfinite(v) or not (lo <= v <= hi):
        _fail(code, f"valeur {value!r} hors [{lo}, {hi}]")
    return v


def _int(value, code, lo, hi):
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(code, f"entier attendu, reçu {type(value).__name__}")
    if not (lo <= value <= hi):
        _fail(code, f"valeur {value!r} hors [{lo}, {hi}]")
    return value


def _bool(value, code):
    if not isinstance(value, bool):
        _fail(code, f"booléen attendu, reçu {type(value).__name__}")
    return value


def _check_licence(licence, engine_kind, what):
    if not isinstance(licence, str) or not licence:
        _fail("licence_inconnue", f"licence {what} absente")
    if licence in PERMISSIVE_LICENCES:
        return
    if licence in COPYLEFT_LICENCES:
        if engine_kind != "moteur_separe":
            _fail("licence_copyleft_en_processus",
                  f"licence {what} {licence} seulement en moteur séparé")
        return
    _fail("licence_refusee", f"licence {what} {licence!r} non admise")


@dataclass(frozen=True)
class ModelDescriptor:
    """Modèle OCR déclaré. La déclaration n'est pas une preuve."""

    name: str
    engine_kind: str
    code_licence: str
    weights_licence: str
    languages: tuple  # sous-ensemble non vide de LANGUAGES

    def __post_init__(self):
        if not isinstance(self.name, str) or not _MODEL_RE.match(self.name):
            _fail("modele_nom_invalide", f"nom de modèle invalide: {self.name!r}")
        if self.engine_kind not in ENGINE_KINDS:
            _fail("moteur_inconnu", f"engine_kind inconnu: {self.engine_kind!r}")
        _check_licence(self.code_licence, self.engine_kind, "code")
        _check_licence(self.weights_licence, self.engine_kind, "poids")
        if (not isinstance(self.languages, tuple) or not self.languages
                or len(set(self.languages)) != len(self.languages)
                or any(lang not in LANGUAGES for lang in self.languages)):
            _fail("modele_langues_invalides",
                  "languages: tuple non vide, sans doublon, dans l'ensemble fermé")

    @property
    def copyleft(self) -> bool:
        return (self.code_licence in COPYLEFT_LICENCES
                or self.weights_licence in COPYLEFT_LICENCES)

    def to_dict(self):
        return {"name": self.name, "engine_kind": self.engine_kind,
                "code_licence": self.code_licence,
                "weights_licence": self.weights_licence,
                "languages": list(self.languages)}


@dataclass(frozen=True)
class OcrParams:
    language: str
    min_confidence: float = 0.5
    max_blocks: int = 200
    reading_order: str = "haut_bas_gauche_droite"
    allow_mixed_languages: bool = False

    def __post_init__(self):
        if self.language not in LANGUAGES:
            _fail("langue_refusee", f"langue hors ensemble fermé: {self.language!r}")
        object.__setattr__(self, "min_confidence",
                           _num(self.min_confidence, "confiance_hors_bornes", 0.0, 1.0))
        _int(self.max_blocks, "max_blocks_hors_bornes", 1, MAX_BLOCKS_HARD)
        if self.reading_order not in READING_ORDERS:
            _fail("ordre_lecture_inconnu", f"reading_order inconnu: {self.reading_order!r}")
        _bool(self.allow_mixed_languages, "allow_mixed_languages_invalide")

    def to_dict(self):
        return {"language": self.language, "min_confidence": self.min_confidence,
                "max_blocks": self.max_blocks, "reading_order": self.reading_order,
                "allow_mixed_languages": self.allow_mixed_languages}


@dataclass(frozen=True)
class TextBlock:
    """Bloc de texte déclaré, boîte normalisée [0,1]×[0,1]."""

    block_id: str
    text: str
    x_min: float
    y_min: float
    x_max: float
    y_max: float
    confidence: float
    language: str

    def __post_init__(self):
        if not isinstance(self.block_id, str) or not _BLOCK_RE.match(self.block_id):
            _fail("bloc_id_invalide", f"block_id invalide: {self.block_id!r}")
        if not isinstance(self.text, str) or not self.text.strip():
            _fail("bloc_texte_vide", "texte de bloc vide")
        if len(self.text) > MAX_TEXT_CHARS:
            _fail("bloc_texte_trop_long", f"texte > {MAX_TEXT_CHARS} caractères")
        for ch in self.text:
            # Cc (contrôle, sauf \n), Cf (bidi/zero-width: usurpation
            # d'affichage, inutile pour les langues latines admises),
            # Cs (surrogate isolé, casse la sérialisation) : refusés.
            cat = unicodedata.category(ch)
            if (cat == "Cc" and ch != "\n") or cat in ("Cf", "Cs"):
                _fail("bloc_texte_controle", "caractère de contrôle interdit dans le texte")
        for name in ("x_min", "y_min", "x_max", "y_max"):
            object.__setattr__(self, name,
                               _num(getattr(self, name), "boite_hors_bornes", 0.0, 1.0))
        if self.x_max - self.x_min < MIN_BOX_SIDE or self.y_max - self.y_min < MIN_BOX_SIDE:
            _fail("boite_degeneree",
                  f"boîte inversée ou côté < {MIN_BOX_SIDE}: "
                  f"({self.x_min},{self.y_min})-({self.x_max},{self.y_max})")
        object.__setattr__(self, "confidence",
                           _num(self.confidence, "confiance_hors_bornes", 0.0, 1.0))
        if self.language not in LANGUAGES:
            _fail("langue_refusee", f"langue de bloc hors ensemble fermé: {self.language!r}")

    @property
    def area(self) -> float:
        return (self.x_max - self.x_min) * (self.y_max - self.y_min)

    def to_dict(self):
        return {"block_id": self.block_id, "text": self.text,
                "x_min": self.x_min, "y_min": self.y_min,
                "x_max": self.x_max, "y_max": self.y_max,
                "confidence": self.confidence, "language": self.language}


@dataclass(frozen=True)
class OcrRequest:
    asset_id: str
    source_kind: str
    width_px: int
    height_px: int
    params: OcrParams
    model: ModelDescriptor
    frame_time_s: float | None = None

    def __post_init__(self):
        if not isinstance(self.asset_id, str) or not _ASSET_RE.match(self.asset_id):
            _fail("asset_id_invalide", "asset_id opaque attendu, aucun chemin")
        if self.source_kind not in SOURCE_KINDS:
            _fail("source_inconnue", f"source_kind inconnu: {self.source_kind!r}")
        _int(self.width_px, "dimensions_hors_bornes", MIN_DIM_PX, MAX_DIM_PX)
        _int(self.height_px, "dimensions_hors_bornes", MIN_DIM_PX, MAX_DIM_PX)
        if not isinstance(self.params, OcrParams):
            _fail("params_invalides", "params doit être OcrParams")
        if not isinstance(self.model, ModelDescriptor):
            _fail("modele_invalide", "model doit être ModelDescriptor")
        if self.params.language not in self.model.languages:
            _fail("langue_non_supportee_par_modele",
                  f"le modèle déclaré ne couvre pas {self.params.language!r}")
        if self.source_kind == "video_frame":
            if self.frame_time_s is None:
                _fail("frame_time_manquant", "video_frame exige frame_time_s")
            object.__setattr__(self, "frame_time_s",
                               _num(self.frame_time_s, "frame_time_hors_bornes",
                                    0.0, MAX_FRAME_TIME_S))
        elif self.frame_time_s is not None:
            _fail("frame_time_interdit", "image: frame_time_s doit être None")

    def to_dict(self):
        return {"asset_id": self.asset_id, "source_kind": self.source_kind,
                "width_px": self.width_px, "height_px": self.height_px,
                "frame_time_s": self.frame_time_s,
                "params": self.params.to_dict(), "model": self.model.to_dict()}


def _strict_keys(d, expected, code):
    if not isinstance(d, dict) or set(d) != set(expected):
        _fail(code, f"champs exacts attendus {sorted(expected)}, "
                    f"reçu {sorted(d) if isinstance(d, dict) else type(d).__name__}")


def validate_block_dict(d) -> TextBlock:
    _strict_keys(d, {"block_id", "text", "x_min", "y_min", "x_max", "y_max",
                     "confidence", "language"}, "bloc_champs_invalides")
    return TextBlock(**d)


def validate_request_dict(d) -> OcrRequest:
    """Relecture sérialisée stricte : champ inconnu/manquant ⇒ refus."""
    _strict_keys(d, {"asset_id", "source_kind", "width_px", "height_px",
                     "frame_time_s", "params", "model"}, "requete_champs_invalides")
    _strict_keys(d["params"], {"language", "min_confidence", "max_blocks",
                               "reading_order", "allow_mixed_languages"},
                 "params_champs_invalides")
    _strict_keys(d["model"], {"name", "engine_kind", "code_licence",
                              "weights_licence", "languages"},
                 "modele_champs_invalides")
    langs = d["model"]["languages"]
    if not isinstance(langs, list):
        _fail("modele_langues_invalides", "languages sérialisé: liste attendue")
    model = ModelDescriptor(name=d["model"]["name"],
                            engine_kind=d["model"]["engine_kind"],
                            code_licence=d["model"]["code_licence"],
                            weights_licence=d["model"]["weights_licence"],
                            languages=tuple(langs))
    return OcrRequest(asset_id=d["asset_id"], source_kind=d["source_kind"],
                      width_px=d["width_px"], height_px=d["height_px"],
                      frame_time_s=d["frame_time_s"],
                      params=OcrParams(**d["params"]), model=model)
