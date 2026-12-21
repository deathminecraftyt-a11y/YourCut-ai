"""Contrat simulé stabilisation / débruitage vidéo IA — logique pure.

Prototype catalogue 1320 (YourCut AI by Quantum). Aucun moteur réel :
pas d'E/S, pas de réseau, pas de modèle exécuté, pas de média lu ou écrit.
Ce module valide une demande, impose un aperçu avant/après, épingle le
modèle et sa licence, et estime un coût borné de façon déterministe.

Règles du contrat :
- ``asset_id`` seulement : aucun chemin, URL, nom de fichier ni octets.
- Paramètres typés et bornés ; NaN / infini / booléens déguisés refusés.
- Force hors bornes refusée (jamais clampée silencieusement).
- Modèle épinglé : version exacte + empreinte SHA-256, jamais ``latest``.
- Licence inconnue refusée ; copyleft connu seulement en moteur séparé.
- Aperçu avant/après obligatoire avant toute autorisation du rendu complet.
- Estimation de coût entière, déterministe et bornée par un plafond dur
  et par le budget déclaré dans la demande.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from enum import Enum

# --- Bornes (contrat) -------------------------------------------------------
MIN_STRENGTH = 0.0
MAX_STRENGTH = 1.0
MIN_TEMPORAL_RADIUS = 0
MAX_TEMPORAL_RADIUS = 8
MIN_DURATION_MS = 1
MAX_DURATION_MS = 4 * 60 * 60 * 1000  # 4 h
MIN_WIDTH, MAX_WIDTH = 16, 7680
MIN_HEIGHT, MAX_HEIGHT = 16, 4320
MIN_FPS, MAX_FPS = 1.0, 240.0
MIN_PREVIEW_SAMPLES, MAX_PREVIEW_SAMPLES = 2, 16
MIN_SAMPLE_DURATION_MS, MAX_SAMPLE_DURATION_MS = 250, 5000
MAX_PREVIEW_TOTAL_MS = 30_000
MAX_COST_UNITS = 50_000_000  # plafond dur, unités = mégapixel-images pondérées
MIN_COST_UNITS = 1

ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,127}$")
MODEL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,127}$")
# Version exacte épinglée : 1.2.3 ou 1.2.3-rc.1 — pas de plage, pas de branche.
PINNED_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*)?$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
REVIEWER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")

# Licences connues. Inconnue => refus. Copyleft connu => moteur séparé requis
# (règle YourCut : GPL/AGPL en moteurs séparés, code non copié).
PERMISSIVE_LICENCES = frozenset({"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC"})
COPYLEFT_LICENCES = frozenset({"GPL-2.0-only", "GPL-3.0-only", "AGPL-3.0-only", "LGPL-3.0-only"})
KNOWN_LICENCES = PERMISSIVE_LICENCES | COPYLEFT_LICENCES

# Clés interdites partout dans une demande sérialisée : asset_id seulement.
FORBIDDEN_KEYS = frozenset(
    {"path", "file_path", "filepath", "url", "uri", "filename", "file_name",
     "bytes", "data", "base64", "local_path", "source_path"}
)


class ContractError(ValueError):
    """Refus du contrat, avec code stable et champ fautif."""

    def __init__(self, code: str, field: str, message: str) -> None:
        super().__init__(f"{code} [{field}] {message}")
        self.code = code
        self.field = field


class Mode(str, Enum):
    STABILISE = "stabilise"
    DENOISE = "denoise"
    BOTH = "both"


def _is_bool(value: object) -> bool:
    return isinstance(value, bool)


def _check_strength(field: str, value: object) -> float:
    if _is_bool(value) or not isinstance(value, (int, float)):
        raise ContractError("type_invalide", field, "force numérique requise")
    v = float(value)
    if math.isnan(v) or math.isinf(v):
        raise ContractError("valeur_non_finie", field, "NaN/infini refusé")
    if v < MIN_STRENGTH or v > MAX_STRENGTH:
        raise ContractError("force_hors_bornes", field,
                            f"force {v} hors [{MIN_STRENGTH}, {MAX_STRENGTH}]")
    if abs(v * 1000 - round(v * 1000)) > 1e-9:
        raise ContractError("precision_refusee", field,
                            "précision au millième requise (empreinte exacte)")
    return v


def _check_int(field: str, value: object, lo: int, hi: int) -> int:
    if _is_bool(value) or not isinstance(value, int):
        raise ContractError("type_invalide", field, "entier requis (booléen refusé)")
    if value < lo or value > hi:
        raise ContractError("hors_bornes", field, f"{value} hors [{lo}, {hi}]")
    return value


def _check_float(field: str, value: object, lo: float, hi: float) -> float:
    if _is_bool(value) or not isinstance(value, (int, float)):
        raise ContractError("type_invalide", field, "nombre requis")
    v = float(value)
    if math.isnan(v) or math.isinf(v):
        raise ContractError("valeur_non_finie", field, "NaN/infini refusé")
    if v < lo or v > hi:
        raise ContractError("hors_bornes", field, f"{v} hors [{lo}, {hi}]")
    if abs(v * 1000 - round(v * 1000)) > 1e-9:
        raise ContractError("precision_refusee", field,
                            "précision au millième requise (empreinte exacte)")
    return v


def _milli(value: float) -> int:
    """Quantification déterministe en millièmes pour le coût entier."""
    return int(round(value * 1000))


@dataclass(frozen=True, slots=True)
class MediaMeta:
    duration_ms: int
    width: int
    height: int
    fps: float

    def __post_init__(self) -> None:
        _check_int("duration_ms", self.duration_ms, MIN_DURATION_MS, MAX_DURATION_MS)
        _check_int("width", self.width, MIN_WIDTH, MAX_WIDTH)
        _check_int("height", self.height, MIN_HEIGHT, MAX_HEIGHT)
        object.__setattr__(self, "fps", _check_float("fps", self.fps, MIN_FPS, MAX_FPS))

    @property
    def frame_count(self) -> int:
        # ceil(duration_ms * fps / 1000) en arithmétique entière (fps en milli).
        return -(-self.duration_ms * _milli(self.fps) // 1_000_000)


@dataclass(frozen=True, slots=True)
class ModelPin:
    model_id: str
    version: str          # exacte, épinglée
    sha256: str           # empreinte du modèle épinglé
    licence_id: str
    separate_engine: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.model_id, str) or not MODEL_ID_RE.match(self.model_id):
            raise ContractError("modele_invalide", "model_id",
                                "identifiant modèle simple requis (pas de chemin/URL)")
        if not isinstance(self.version, str) or not PINNED_VERSION_RE.match(self.version):
            raise ContractError("modele_non_epingle", "version",
                                "version exacte requise (latest/*/plage/branche refusés)")
        if not isinstance(self.sha256, str) or not SHA256_RE.match(self.sha256):
            raise ContractError("modele_non_epingle", "sha256",
                                "empreinte SHA-256 hex minuscule (64) requise")
        if not isinstance(self.licence_id, str) or self.licence_id not in KNOWN_LICENCES:
            raise ContractError("licence_inconnue", "licence_id",
                                f"licence inconnue refusée : {self.licence_id!r}")
        if not isinstance(self.separate_engine, bool):
            raise ContractError("type_invalide", "separate_engine", "booléen requis")
        if self.licence_id in COPYLEFT_LICENCES and not self.separate_engine:
            raise ContractError("licence_copyleft", "separate_engine",
                                "licence copyleft connue : moteur séparé requis")


@dataclass(frozen=True, slots=True)
class PreviewPlan:
    """Aperçu avant/après obligatoire. Non désactivable."""

    before_after: bool
    sample_count: int
    sample_duration_ms: int

    def __post_init__(self) -> None:
        if self.before_after is not True:
            raise ContractError("apercu_obligatoire", "before_after",
                                "aperçu avant/après obligatoire (True exact requis)")
        _check_int("sample_count", self.sample_count,
                   MIN_PREVIEW_SAMPLES, MAX_PREVIEW_SAMPLES)
        _check_int("sample_duration_ms", self.sample_duration_ms,
                   MIN_SAMPLE_DURATION_MS, MAX_SAMPLE_DURATION_MS)
        if self.sample_count * self.sample_duration_ms > MAX_PREVIEW_TOTAL_MS:
            raise ContractError("hors_bornes", "preview",
                                f"aperçu total > {MAX_PREVIEW_TOTAL_MS} ms")

    @property
    def total_ms(self) -> int:
        return self.sample_count * self.sample_duration_ms


@dataclass(frozen=True, slots=True)
class StabilisationRequest:
    asset_id: str
    mode: Mode
    stabilise_strength: float
    denoise_strength: float
    temporal_radius: int
    preserve_detail: float
    media: MediaMeta
    model: ModelPin
    preview: PreviewPlan
    max_cost_units: int

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not ASSET_ID_RE.match(self.asset_id):
            raise ContractError("asset_id_invalide", "asset_id",
                                "asset_id simple requis (pas de chemin/URL/..)")
        if ".." in self.asset_id:
            raise ContractError("asset_id_invalide", "asset_id", "'..' refusé")
        if not isinstance(self.mode, Mode):
            raise ContractError("type_invalide", "mode", "Mode requis")
        object.__setattr__(self, "stabilise_strength",
                           _check_strength("stabilise_strength", self.stabilise_strength))
        object.__setattr__(self, "denoise_strength",
                           _check_strength("denoise_strength", self.denoise_strength))
        object.__setattr__(self, "preserve_detail",
                           _check_strength("preserve_detail", self.preserve_detail))
        _check_int("temporal_radius", self.temporal_radius,
                   MIN_TEMPORAL_RADIUS, MAX_TEMPORAL_RADIUS)
        if not isinstance(self.media, MediaMeta):
            raise ContractError("type_invalide", "media", "MediaMeta requis")
        if not isinstance(self.model, ModelPin):
            raise ContractError("type_invalide", "model", "ModelPin requis")
        if not isinstance(self.preview, PreviewPlan):
            raise ContractError("apercu_obligatoire", "preview",
                                "plan d'aperçu avant/après requis")
        _check_int("max_cost_units", self.max_cost_units, MIN_COST_UNITS, MAX_COST_UNITS)
        if self.preview.sample_duration_ms > self.media.duration_ms:
            raise ContractError("hors_bornes", "sample_duration_ms",
                                "échantillon d'aperçu plus long que le média")
        # Cohérence mode / forces : pas de force cachée, pas de no-op facturé.
        s, d = self.stabilise_strength, self.denoise_strength
        if self.mode is Mode.STABILISE and (s <= 0.0 or d != 0.0):
            raise ContractError("mode_incoherent", "mode",
                                "stabilise seul : force stabilisation > 0, débruitage = 0")
        if self.mode is Mode.DENOISE and (d <= 0.0 or s != 0.0):
            raise ContractError("mode_incoherent", "mode",
                                "denoise seul : force débruitage > 0, stabilisation = 0")
        if self.mode is Mode.BOTH and (s <= 0.0 or d <= 0.0):
            raise ContractError("mode_incoherent", "mode",
                                "both : les deux forces > 0")

    def canonical(self) -> dict:
        return {
            "asset_id": self.asset_id,
            "mode": self.mode.value,
            "stabilise_strength_milli": _milli(self.stabilise_strength),
            "denoise_strength_milli": _milli(self.denoise_strength),
            "temporal_radius": self.temporal_radius,
            "preserve_detail_milli": _milli(self.preserve_detail),
            "media": {"duration_ms": self.media.duration_ms, "width": self.media.width,
                      "height": self.media.height, "fps_milli": _milli(self.media.fps)},
            "model": {"model_id": self.model.model_id, "version": self.model.version,
                      "sha256": self.model.sha256, "licence_id": self.model.licence_id,
                      "separate_engine": self.model.separate_engine},
            "preview": {"before_after": True, "sample_count": self.preview.sample_count,
                        "sample_duration_ms": self.preview.sample_duration_ms},
            "max_cost_units": self.max_cost_units,
        }

    def fingerprint(self) -> str:
        blob = json.dumps(self.canonical(), sort_keys=True,
                          separators=(",", ":"), ensure_ascii=True).encode("ascii")
        return hashlib.sha256(blob).hexdigest()


@dataclass(frozen=True, slots=True)
class CostEstimate:
    units: int                 # toujours <= MAX_COST_UNITS
    preview_units: int
    frame_count: int
    factor_milli: int
    within_budget: bool


def estimate_cost(req: StabilisationRequest) -> CostEstimate:
    """Coût entier déterministe, borné. Refuse au-delà du plafond dur.

    unités ≈ mégapixel-images × (1 + 0,5·force_stab + 0,5·force_denoise
    + 0,125·rayon_temporel + 0,25·(1 − préservation_détail))
    """
    if not isinstance(req, StabilisationRequest):
        raise ContractError("type_invalide", "request", "StabilisationRequest requis")
    frames = req.media.frame_count
    base = -(-frames * req.media.width * req.media.height // 1_000_000)
    factor_milli = (
        1000
        + _milli(req.stabilise_strength) // 2
        + _milli(req.denoise_strength) // 2
        + req.temporal_radius * 125
        + (1000 - _milli(req.preserve_detail)) // 4
    )
    units = -(-base * factor_milli // 1000)
    if units > MAX_COST_UNITS:
        raise ContractError("cout_hors_bornes", "max_cost_units",
                            f"coût estimé {units} > plafond {MAX_COST_UNITS}")
    preview_frames = -(-req.preview.total_ms * _milli(req.media.fps) // 1_000_000)
    preview_base = -(-preview_frames * req.media.width * req.media.height // 1_000_000)
    preview_units = -(-preview_base * factor_milli // 1000)
    return CostEstimate(units=units, preview_units=preview_units,
                        frame_count=frames, factor_milli=factor_milli,
                        within_budget=units <= req.max_cost_units)


@dataclass(frozen=True, slots=True)
class PreviewTicket:
    preview_id: str
    request_fingerprint: str
    asset_id: str
    before_after: bool
    sample_count: int
    preview_units: int


def create_preview(req: StabilisationRequest) -> PreviewTicket:
    """Étape 1 obligatoire : émet le ticket d'aperçu avant/après (simulé)."""
    est = estimate_cost(req)
    if not est.within_budget:
        raise ContractError("cout_hors_bornes", "max_cost_units",
                            f"coût estimé {est.units} > budget {req.max_cost_units}")
    fp = req.fingerprint()
    preview_id = "prev_" + hashlib.sha256(
        f"{fp}:{req.preview.sample_count}:{req.preview.sample_duration_ms}".encode("ascii")
    ).hexdigest()[:24]
    return PreviewTicket(preview_id=preview_id, request_fingerprint=fp,
                         asset_id=req.asset_id, before_after=True,
                         sample_count=req.preview.sample_count,
                         preview_units=est.preview_units)


@dataclass(frozen=True, slots=True)
class PreviewApproval:
    preview_id: str
    request_fingerprint: str
    approved: bool
    reviewer_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.preview_id, str) or not isinstance(
                self.request_fingerprint, str):
            raise ContractError("type_invalide", "preview_id",
                                "preview_id et empreinte texte requis")
        if self.approved is not True:
            raise ContractError("apercu_non_approuve", "approved",
                                "approbation explicite (True exact) requise")
        if not isinstance(self.reviewer_id, str) or not REVIEWER_ID_RE.match(self.reviewer_id):
            raise ContractError("type_invalide", "reviewer_id", "identifiant relecteur requis")


@dataclass(frozen=True, slots=True)
class AuthorizedJob:
    """Autorisation simulée seulement — aucun rendu n'a eu lieu."""

    asset_id: str
    mode: Mode
    request_fingerprint: str
    preview_id: str
    cost_units: int
    status: str = "authorized_simulation_only"


def authorize_full(req: StabilisationRequest, ticket: PreviewTicket,
                   approval: PreviewApproval) -> AuthorizedJob:
    """Étape 2 : refuse sans aperçu avant/après approuvé et inchangé."""
    if not isinstance(req, StabilisationRequest):
        raise ContractError("type_invalide", "request", "StabilisationRequest requis")
    if not isinstance(ticket, PreviewTicket) or ticket.before_after is not True:
        raise ContractError("apercu_obligatoire", "ticket",
                            "ticket d'aperçu avant/après requis")
    if not isinstance(approval, PreviewApproval):
        raise ContractError("apercu_non_approuve", "approval", "approbation requise")
    fp = req.fingerprint()
    if ticket.request_fingerprint != fp or approval.request_fingerprint != fp:
        raise ContractError("apercu_perime", "request_fingerprint",
                            "paramètres modifiés après l'aperçu : nouvel aperçu requis")
    expected_id = "prev_" + hashlib.sha256(
        f"{fp}:{req.preview.sample_count}:{req.preview.sample_duration_ms}".encode("ascii")
    ).hexdigest()[:24]
    if ticket.preview_id != expected_id:
        raise ContractError("apercu_perime", "preview_id",
                            "ticket incohérent avec la demande (non émis pour elle)")
    if approval.preview_id != ticket.preview_id or ticket.asset_id != req.asset_id:
        raise ContractError("apercu_perime", "preview_id",
                            "approbation ne correspond pas au ticket/asset")
    est = estimate_cost(req)
    if not est.within_budget:
        raise ContractError("cout_hors_bornes", "max_cost_units",
                            f"coût estimé {est.units} > budget {req.max_cost_units}")
    return AuthorizedJob(asset_id=req.asset_id, mode=req.mode,
                         request_fingerprint=fp, preview_id=ticket.preview_id,
                         cost_units=est.units)


# --- Frontière sérialisée stricte (asset_id seulement) ------------------------

def _reject_forbidden(obj: object, path: str = "") -> None:
    if isinstance(obj, dict):
        for key, val in obj.items():
            if not isinstance(key, str):
                raise ContractError("type_invalide", path or "request", "clé texte requise")
            if key in FORBIDDEN_KEYS:
                raise ContractError("asset_id_seulement", f"{path}{key}",
                                    "chemin/URL/octets interdits : asset_id seulement")
            _reject_forbidden(val, f"{path}{key}.")
    elif isinstance(obj, (list, tuple)):
        for i, val in enumerate(obj):
            _reject_forbidden(val, f"{path}{i}.")


def _exact_keys(obj: object, expected: set[str], field: str) -> dict:
    if not isinstance(obj, dict):
        raise ContractError("type_invalide", field, "objet requis")
    keys = set(obj)
    if keys != expected:
        raise ContractError("cles_invalides", field,
                            f"clés attendues {sorted(expected)}, reçues {sorted(keys)}")
    return obj


def request_from_dict(data: object) -> StabilisationRequest:
    """Parse strict : clés exactes, aucune clé chemin/URL/octets, aucun extra."""
    _reject_forbidden(data)
    d = _exact_keys(data, {"asset_id", "mode", "stabilise_strength", "denoise_strength",
                           "temporal_radius", "preserve_detail", "media", "model",
                           "preview", "max_cost_units"}, "request")
    media = _exact_keys(d["media"], {"duration_ms", "width", "height", "fps"}, "media")
    model = _exact_keys(d["model"], {"model_id", "version", "sha256", "licence_id",
                                     "separate_engine"}, "model")
    preview = _exact_keys(d["preview"], {"before_after", "sample_count",
                                         "sample_duration_ms"}, "preview")
    try:
        mode = Mode(d["mode"])
    except (ValueError, TypeError):
        raise ContractError("type_invalide", "mode",
                            "mode ∈ {stabilise, denoise, both}") from None
    return StabilisationRequest(
        asset_id=d["asset_id"], mode=mode,
        stabilise_strength=d["stabilise_strength"],
        denoise_strength=d["denoise_strength"],
        temporal_radius=d["temporal_radius"],
        preserve_detail=d["preserve_detail"],
        media=MediaMeta(**media), model=ModelPin(**model),
        preview=PreviewPlan(**preview), max_cost_units=d["max_cost_units"],
    )
