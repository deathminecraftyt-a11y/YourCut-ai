"""Contrat QC distorsion/écrêtage IA — validation déclarative (logique pure).

Prototype de contrat pour YourCut AI by Quantum : aucune E/S, aucun audio
réel analysé, aucun chemin de fichier, aucun branchement moteur/UI/MCP,
aucune correction ni suppression automatique. L'hôte a déjà mesuré ; ce
module ne reçoit que des mesures *déclarées* par segment (crête, THD,
échantillons écrêtés) et les valide en fail-closed avant tout calcul.

Règles du contrat, sans exception silencieuse :

- mesures rationnelles exactes : entier ou chaîne décimale/fraction
  bornée (``"-1.25"``, ``"3/1000"``). Les flottants sont refusés
  (``flottant_ambigu`` : 0.1 n'est pas un rationnel déclaré), les
  booléens déguisés en nombres aussi ;
- segments bornés, ordonnés (début, canal, fin), sans chevauchement
  dans un même canal, sans doublon, dans la durée déclarée ;
- champs inconnus, clés de chemin et clés de correction automatique
  refusés par des codes nommés distincts ;
- mesures incohérentes entre elles refusées (fraction écrêtée qui ne
  vaut pas exactement écrêtés/total, écrêtage déclaré avec crête trop
  basse ou THD nul, mélange mono/stéréo…) ;
- aucun clamp : toute sortie de borne est un refus typé.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

__all__ = [
    "CHANNELS",
    "CHANNEL_RANK",
    "MAX_CLIPPED_FRACTION",
    "MAX_DURATION_MS",
    "MAX_PEAK_DBFS",
    "MAX_SEGMENTS",
    "MAX_THD_RATIO",
    "MAX_TOTAL_SAMPLES",
    "MIN_PEAK_DBFS",
    "SCHEMA",
    "AudioDistortionQcError",
    "DistortionReport",
    "DistortionSegment",
    "DistortionThresholds",
    "format_rational",
    "parse_rational",
    "validate_report_dict",
]

SCHEMA = "yourcut.audio_distortion_qc.v1"

# --- Bornes du contrat (toute sortie de borne = refus, jamais clamp) ---
MAX_DURATION_MS = 86_400_000  # 24 h
MAX_SEGMENTS = 512
MAX_TOTAL_SAMPLES = 10**12
# Plafond généreux (8,192 MHz) : au-delà, le nombre d'échantillons
# déclaré est physiquement incohérent avec la durée du segment.
MAX_SAMPLES_PER_MS = 8192
MIN_PEAK_DBFS = Fraction(-120)  # plancher déclaré : silence mesuré
MAX_PEAK_DBFS = Fraction(12)  # crête déclarée, dBFS (float audio > 0 admis)
MAX_THD_RATIO = Fraction(10)  # THD en ratio (1 = 100 %), plafond déclaré
MAX_CLIPPED_FRACTION = Fraction(1)
# Écrêtage déclaré => la crête doit approcher le plein échelle.
CLIPPING_MIN_PEAK_DBFS = Fraction(-1)
# Seuils de crête : un avertissement sous -60 dBFS n'a pas de sens QC.
MIN_PEAK_THRESHOLD_DBFS = Fraction(-60)

CHANNELS = ("mono", "left", "right")
CHANNEL_RANK = {name: rank for rank, name in enumerate(CHANNELS)}

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
# Décimal exact borné : signe optionnel, <= 12 chiffres entiers,
# <= 6 décimales. Ni exposant, ni espace, ni « + », ni zéro de tête.
_DECIMAL_RE = re.compile(r"^-?(0|[1-9][0-9]{0,11})(\.[0-9]{1,6})?$")
# Fraction exacte bornée : dénominateur <= 999999, jamais nul.
_FRACTION_RE = re.compile(r"^-?(0|[1-9][0-9]{0,11})/([1-9][0-9]{0,5})$")

# Clés qui demanderaient une action sur l'audio : refus nommé dédié,
# même si elles arrivent à un niveau inattendu du document.
_CORRECTION_KEYS = frozenset({
    "apply", "apply_correction", "auto_correct", "autocorrect",
    "correction", "correction_automatique", "declip", "declipping",
    "delete_segment", "fix", "fix_audio", "normalize_and_apply",
    "remove_segment", "repair", "suppression_automatique",
})
# Clés qui désigneraient un fichier : jamais de chemin libre.
_PATH_KEYS = frozenset({
    "chemin", "file", "file_path", "filename", "filepath", "path",
    "uri", "url",
})


class AudioDistortionQcError(Exception):
    """Erreur typée du contrat (code stable, message FR)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def format_rational(value: Fraction) -> str:
    """Sérialisation canonique exacte : ``"3"`` ou ``"-5/4"`` (réduite)."""
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"


def parse_rational(
    name: str, value: Any, lo: Fraction, hi: Fraction, unit: str
) -> Fraction:
    """Lit un rationnel déclaré exact, borné. Float/bool = refus nommé."""
    if isinstance(value, bool):
        raise AudioDistortionQcError(
            "booleen_deguise", f"{name} : booléen déguisé en nombre refusé ({unit})"
        )
    if isinstance(value, float):
        raise AudioDistortionQcError(
            "flottant_ambigu",
            f"{name}={value!r} refusé : déclarer un rationnel exact "
            f"(entier ou chaîne décimale/fraction, {unit}), pas un flottant",
        )
    if isinstance(value, Fraction):
        # Construction directe : borner aussi la taille du rationnel,
        # sinon sa sérialisation exacte serait un vecteur d'abus.
        if abs(value.numerator) > 10**12 or value.denominator > 10**6:
            raise AudioDistortionQcError(
                "rationnel_invalide",
                f"{name} refusé : rationnel trop grand (numérateur/dénominateur bornés)",
            )
        result = value
    elif isinstance(value, int):
        # Comparer avant conversion : un int géant ne doit pas coûter.
        if value < lo or value > hi:
            raise AudioDistortionQcError(
                "hors_bornes",
                f"{name}={value} {unit} hors bornes "
                f"[{format_rational(lo)}, {format_rational(hi)}] — aucun clamp",
            )
        result = Fraction(value)
    elif isinstance(value, str):
        if _DECIMAL_RE.match(value):
            if value.startswith("-") and Fraction(value) == 0:
                raise AudioDistortionQcError(
                    "rationnel_invalide", f"{name}={value!r} : zéro négatif ambigu refusé"
                )
            result = Fraction(value)
        elif _FRACTION_RE.match(value):
            num, den = value.split("/")
            if int(num) == 0 and value.startswith("-"):
                raise AudioDistortionQcError(
                    "rationnel_invalide", f"{name}={value!r} : zéro négatif ambigu refusé"
                )
            result = Fraction(int(num), int(den))
        else:
            raise AudioDistortionQcError(
                "rationnel_invalide",
                f"{name}={value!r} refusé : décimal exact (<= 6 décimales) "
                f"ou fraction a/b bornée attendu ({unit})",
            )
    else:
        raise AudioDistortionQcError(
            "type_invalide",
            f"{name} doit être un rationnel déclaré ({unit}), "
            f"reçu {type(value).__name__}",
        )
    if result < lo or result > hi:
        raise AudioDistortionQcError(
            "hors_bornes",
            f"{name}={format_rational(result)} {unit} hors bornes "
            f"[{format_rational(lo)}, {format_rational(hi)}] — aucun clamp silencieux",
        )
    return result


def _parse_int(name: str, value: Any, lo: int, hi: int, unit: str) -> int:
    if isinstance(value, bool):
        raise AudioDistortionQcError(
            "booleen_deguise", f"{name} : booléen déguisé en entier refusé ({unit})"
        )
    if isinstance(value, float):
        raise AudioDistortionQcError(
            "flottant_ambigu", f"{name}={value!r} refusé : entier exact attendu ({unit})"
        )
    if not isinstance(value, int):
        raise AudioDistortionQcError(
            "type_invalide",
            f"{name} doit être un entier ({unit}), reçu {type(value).__name__}",
        )
    if value < lo or value > hi:
        raise AudioDistortionQcError(
            "hors_bornes", f"{name}={value} {unit} hors bornes [{lo}, {hi}] — aucun clamp"
        )
    return value


def _validate_id(name: str, value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise AudioDistortionQcError(
            "identifiant_invalide", f"{name} doit être un identifiant non vide"
        )
    if "/" in value or "\\" in value or ":" in value or ".." in value or value.startswith("~"):
        raise AudioDistortionQcError(
            "chemin_interdit",
            f"{name}={value!r} refusé : identifiant attendu, jamais un chemin",
        )
    if not _ID_RE.match(value) or value.endswith("."):
        raise AudioDistortionQcError(
            "identifiant_invalide",
            f"{name}={value!r} refusé : lettres/chiffres/._-, 128 max",
        )
    return value


def _check_keys(obj: Any, required: frozenset, contexte: str) -> dict:
    if not isinstance(obj, dict):
        raise AudioDistortionQcError(
            "type_invalide", f"{contexte} : objet attendu, reçu {type(obj).__name__}"
        )
    for key in obj:
        if not isinstance(key, str):
            raise AudioDistortionQcError(
                "type_invalide", f"{contexte} : clé non textuelle {key!r} refusée"
            )
        lowered = key.lower().replace("-", "_").replace(" ", "_")
        if lowered in _CORRECTION_KEYS:
            raise AudioDistortionQcError(
                "correction_automatique_interdite",
                f"{contexte}.{key} refusé : ce QC propose une revue, "
                "il ne corrige ni ne supprime jamais automatiquement",
            )
        if lowered in _PATH_KEYS:
            raise AudioDistortionQcError(
                "chemin_interdit",
                f"{contexte}.{key} refusé : aucun chemin libre, asset_id seulement",
            )
    unknown = sorted(set(obj) - required)
    if unknown:
        raise AudioDistortionQcError(
            "champ_inconnu", f"{contexte} : champ(s) inconnu(s) {unknown} refusé(s)"
        )
    missing = sorted(required - set(obj))
    if missing:
        raise AudioDistortionQcError(
            "champ_manquant", f"{contexte} : champ(s) manquant(s) {missing}"
        )
    return obj


@dataclass(frozen=True)
class DistortionThresholds:
    """Seuils QC déclarés : avertissement strictement sous échec, par métrique.

    Un segment atteint un seuil quand sa mesure est ``>=`` au seuil.
    """

    peak_warn_dbfs: Fraction
    peak_fail_dbfs: Fraction
    thd_warn_ratio: Fraction
    thd_fail_ratio: Fraction
    clipped_warn_fraction: Fraction
    clipped_fail_fraction: Fraction

    def __post_init__(self) -> None:
        specs = (
            ("peak_warn_dbfs", MIN_PEAK_THRESHOLD_DBFS, MAX_PEAK_DBFS, "dBFS"),
            ("peak_fail_dbfs", MIN_PEAK_THRESHOLD_DBFS, MAX_PEAK_DBFS, "dBFS"),
            ("thd_warn_ratio", Fraction(0), MAX_THD_RATIO, "ratio"),
            ("thd_fail_ratio", Fraction(0), MAX_THD_RATIO, "ratio"),
            ("clipped_warn_fraction", Fraction(0), MAX_CLIPPED_FRACTION, "fraction"),
            ("clipped_fail_fraction", Fraction(0), MAX_CLIPPED_FRACTION, "fraction"),
        )
        for name, lo, hi, unit in specs:
            object.__setattr__(
                self, name, parse_rational(name, getattr(self, name), lo, hi, unit)
            )
        for warn, fail in (
            ("peak_warn_dbfs", "peak_fail_dbfs"),
            ("thd_warn_ratio", "thd_fail_ratio"),
            ("clipped_warn_fraction", "clipped_fail_fraction"),
        ):
            if not getattr(self, warn) < getattr(self, fail):
                raise AudioDistortionQcError(
                    "seuils_incoherents",
                    f"{warn} doit être strictement inférieur à {fail} "
                    f"({format_rational(getattr(self, warn))} >= "
                    f"{format_rational(getattr(self, fail))})",
                )
        # Un seuil d'avertissement nul sur un ratio serait atteint par
        # tout segment (>= 0), y compris propre : incohérent.
        for name in ("thd_warn_ratio", "clipped_warn_fraction"):
            if getattr(self, name) == 0:
                raise AudioDistortionQcError(
                    "seuils_incoherents",
                    f"{name}=0 refusé : tout segment l'atteindrait (>=)",
                )


@dataclass(frozen=True)
class DistortionSegment:
    """Un segment mesuré par l'hôte : bornes ms entières, mesures déclarées."""

    segment_id: str
    start_ms: int
    end_ms: int
    channel: str  # "mono" | "left" | "right"
    peak_dbfs: Fraction
    thd_ratio: Fraction
    clipped_fraction: Fraction
    clipped_samples: int
    total_samples: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "segment_id", _validate_id("segment_id", self.segment_id))
        object.__setattr__(
            self, "start_ms", _parse_int("start_ms", self.start_ms, 0, MAX_DURATION_MS, "ms")
        )
        object.__setattr__(
            self, "end_ms", _parse_int("end_ms", self.end_ms, 0, MAX_DURATION_MS, "ms")
        )
        if self.end_ms <= self.start_ms:
            raise AudioDistortionQcError(
                "segment_invalide",
                f"segment {self.segment_id} : end_ms ({self.end_ms}) doit dépasser "
                f"start_ms ({self.start_ms})",
            )
        if self.channel not in CHANNELS:
            raise AudioDistortionQcError(
                "canal_invalide",
                f"segment {self.segment_id} : channel={self.channel!r} hors {CHANNELS}",
            )
        object.__setattr__(
            self,
            "peak_dbfs",
            parse_rational("peak_dbfs", self.peak_dbfs, MIN_PEAK_DBFS, MAX_PEAK_DBFS, "dBFS"),
        )
        object.__setattr__(
            self,
            "thd_ratio",
            parse_rational("thd_ratio", self.thd_ratio, Fraction(0), MAX_THD_RATIO, "ratio"),
        )
        object.__setattr__(
            self,
            "clipped_fraction",
            parse_rational(
                "clipped_fraction",
                self.clipped_fraction,
                Fraction(0),
                MAX_CLIPPED_FRACTION,
                "fraction",
            ),
        )
        object.__setattr__(
            self,
            "clipped_samples",
            _parse_int("clipped_samples", self.clipped_samples, 0, MAX_TOTAL_SAMPLES, "échantillons"),
        )
        object.__setattr__(
            self,
            "total_samples",
            _parse_int("total_samples", self.total_samples, 1, MAX_TOTAL_SAMPLES, "échantillons"),
        )
        # --- Cohérences entre mesures déclarées (fail-closed) ---
        if self.total_samples > self.duration_ms * MAX_SAMPLES_PER_MS:
            raise AudioDistortionQcError(
                "mesures_incoherentes",
                f"segment {self.segment_id} : total_samples={self.total_samples} "
                f"impossible en {self.duration_ms} ms "
                f"(> {MAX_SAMPLES_PER_MS} échantillons/ms)",
            )
        if self.clipped_samples > self.total_samples:
            raise AudioDistortionQcError(
                "mesures_incoherentes",
                f"segment {self.segment_id} : clipped_samples ({self.clipped_samples}) "
                f"> total_samples ({self.total_samples})",
            )
        exacte = Fraction(self.clipped_samples, self.total_samples)
        if self.clipped_fraction != exacte:
            raise AudioDistortionQcError(
                "mesures_incoherentes",
                f"segment {self.segment_id} : clipped_fraction="
                f"{format_rational(self.clipped_fraction)} mais "
                f"{self.clipped_samples}/{self.total_samples}="
                f"{format_rational(exacte)} exactement",
            )
        if self.clipped_samples > 0 and self.peak_dbfs < CLIPPING_MIN_PEAK_DBFS:
            raise AudioDistortionQcError(
                "mesures_incoherentes",
                f"segment {self.segment_id} : écrêtage déclaré mais crête "
                f"{format_rational(self.peak_dbfs)} dBFS < "
                f"{format_rational(CLIPPING_MIN_PEAK_DBFS)} dBFS",
            )
        if self.clipped_samples > 0 and self.thd_ratio == 0:
            raise AudioDistortionQcError(
                "mesures_incoherentes",
                f"segment {self.segment_id} : écrêtage déclaré mais THD nul",
            )
        if self.peak_dbfs == MIN_PEAK_DBFS and self.thd_ratio > 0:
            raise AudioDistortionQcError(
                "mesures_incoherentes",
                f"segment {self.segment_id} : crête au plancher "
                f"{format_rational(MIN_PEAK_DBFS)} dBFS (silence) mais THD non nul",
            )

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms


@dataclass(frozen=True)
class DistortionReport:
    """Rapport déclaré complet : asset, durée, seuils, segments ordonnés."""

    asset_id: str
    duration_ms: int
    thresholds: DistortionThresholds
    segments: tuple

    def __post_init__(self) -> None:
        object.__setattr__(self, "asset_id", _validate_id("asset_id", self.asset_id))
        object.__setattr__(
            self,
            "duration_ms",
            _parse_int("duration_ms", self.duration_ms, 1, MAX_DURATION_MS, "ms"),
        )
        if not isinstance(self.thresholds, DistortionThresholds):
            raise AudioDistortionQcError(
                "type_invalide", "thresholds doit être un DistortionThresholds"
            )
        if isinstance(self.segments, (str, bytes, dict)) or not isinstance(
            self.segments, (list, tuple)
        ):
            raise AudioDistortionQcError(
                "type_invalide", "segments doit être une liste de DistortionSegment"
            )
        if len(self.segments) > MAX_SEGMENTS:
            raise AudioDistortionQcError(
                "trop_de_segments",
                f"{len(self.segments)} segments > {MAX_SEGMENTS} (borne prototype)",
            )
        segments = tuple(self.segments)  # copie : l'entrée n'est jamais mutée
        for seg in segments:
            if not isinstance(seg, DistortionSegment):
                raise AudioDistortionQcError(
                    "type_invalide", "chaque segment doit être un DistortionSegment"
                )
        object.__setattr__(self, "segments", segments)

        ids = [s.segment_id for s in segments]
        if len(set(ids)) != len(ids):
            raise AudioDistortionQcError(
                "segment_duplique", "segment_id en double dans le rapport"
            )
        spans = [(s.channel, s.start_ms, s.end_ms) for s in segments]
        if len(set(spans)) != len(spans):
            raise AudioDistortionQcError(
                "segment_duplique", "même canal et mêmes bornes déclarés deux fois"
            )
        channels = {s.channel for s in segments}
        if "mono" in channels and channels & {"left", "right"}:
            raise AudioDistortionQcError(
                "canaux_incoherents",
                "mélange mono et left/right dans un même rapport refusé",
            )
        for seg in segments:
            if seg.end_ms > self.duration_ms:
                raise AudioDistortionQcError(
                    "segment_hors_duree",
                    f"segment {seg.segment_id} : end_ms={seg.end_ms} > "
                    f"duration_ms={self.duration_ms}",
                )
        # Ordre exigé de l'hôte : (début, rang du canal, fin, id).
        keys = [
            (s.start_ms, CHANNEL_RANK[s.channel], s.end_ms, s.segment_id)
            for s in segments
        ]
        if keys != sorted(keys):
            raise AudioDistortionQcError(
                "segments_desordonnes",
                "segments non ordonnés par (start_ms, canal, end_ms, segment_id)",
            )
        # Chevauchement interdit dans un même canal (adjacence admise) ;
        # left/right peuvent se recouvrir : la couverture sera une union.
        last_end: dict = {}
        for seg in segments:
            if seg.start_ms < last_end.get(seg.channel, 0):
                raise AudioDistortionQcError(
                    "chevauchement_segments",
                    f"segment {seg.segment_id} ({seg.channel}) recouvre le "
                    f"segment précédent du même canal",
                )
            last_end[seg.channel] = seg.end_ms


_THRESHOLD_KEYS = frozenset({
    "peak_warn_dbfs", "peak_fail_dbfs", "thd_warn_ratio", "thd_fail_ratio",
    "clipped_warn_fraction", "clipped_fail_fraction",
})
_SEGMENT_KEYS = frozenset({
    "segment_id", "start_ms", "end_ms", "channel", "peak_dbfs",
    "thd_ratio", "clipped_fraction", "clipped_samples", "total_samples",
})
_REPORT_KEYS = frozenset({"schema", "asset_id", "duration_ms", "thresholds", "segments"})


def validate_report_dict(document: Any) -> DistortionReport:
    """Valide un rapport sérialisé (dict JSON-like) sans le muter."""
    doc = _check_keys(document, _REPORT_KEYS, "rapport")
    if doc["schema"] != SCHEMA:
        raise AudioDistortionQcError(
            "schema_invalide", f"schema={doc['schema']!r} refusé, attendu {SCHEMA!r}"
        )
    raw_thresholds = _check_keys(doc["thresholds"], _THRESHOLD_KEYS, "thresholds")
    thresholds = DistortionThresholds(**raw_thresholds)
    raw_segments = doc["segments"]
    if not isinstance(raw_segments, list):
        raise AudioDistortionQcError(
            "type_invalide", "segments doit être une liste (document sérialisé)"
        )
    if len(raw_segments) > MAX_SEGMENTS:
        raise AudioDistortionQcError(
            "trop_de_segments",
            f"{len(raw_segments)} segments > {MAX_SEGMENTS} (borne prototype)",
        )
    segments = []
    for i, raw in enumerate(raw_segments):
        checked = _check_keys(raw, _SEGMENT_KEYS, f"segments[{i}]")
        segments.append(DistortionSegment(**checked))
    return DistortionReport(
        asset_id=doc["asset_id"],
        duration_ms=doc["duration_ms"],
        thresholds=thresholds,
        segments=tuple(segments),
    )
