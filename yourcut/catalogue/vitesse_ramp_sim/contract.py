"""Prototype pur — contrat vitesse/ramp exact, aperçu obligatoire.

Modèle choisi (et assumé) : des keyframes posés sur la **timeline**,
chacun déclarant ``(timeline_time, source_time, speed)`` en rationnels
exacts (``fractions.Fraction``). Entre deux keyframes, la vitesse est
interpolée **linéairement en temps timeline** ; la source consommée sur
le segment vaut alors exactement l'aire du trapèze
``Δt × (v_i + v_{i+1}) / 2``. Le contrat recalcule cette durée source
segment par segment et refuse toute incohérence — y compris deux
erreurs qui se compenseraient sur le total.

Conséquences de l'exactitude :

- aucun ``float`` n'entre dans le contrat (NaN/infini refusés avec un
  code dédié, float fini refusé comme non exact : passer ``"1.5"``,
  ``"3/2"``, un ``int`` ou une ``Fraction``) ;
- ``speed_at(t)`` et ``source_at(t)`` sont exacts (interpolation et
  intégrale d'une fonction linéaire = rationnels) ;
- l'inverse ``timeline_at(source)`` n'est **pas** fourni : il exige de
  résoudre une quadratique, irrationnel en général. La monotonie
  stricte garantit qu'il existe et est unique ; le moteur de rendu
  devra le résoudre avec une précision déclarée (non vérifié ici) ;
- le pitch audio est **déclaré**, jamais deviné : ``preserve_pitch``
  (facteur 1), ``follow_speed`` (facteur = vitesse, exact par
  keyframe ; les demi-tons ``12·log2(v)`` sont irrationnels et ne sont
  donc pas calculés), ``mute_audio`` (facteur ``None``). Absent ou
  inconnu = refus ;
- **aperçu obligatoire** : le contrat dérive les instants timeline à
  montrer (chaque keyframe + le milieu de chaque segment, là où la
  rampe est à mi-course) et ``authorize_apply`` refuse sans reçu
  d'aperçu portant le ``contract_hash`` exact et couvrant tous ces
  instants. Le reçu prouve une déclaration, pas que des pixels ont été
  rendus ni vus — voir ``docs/catalogue/vitesse-ramp-sim.md``.

Aucune E/S, aucun rendu, aucune horloge. Non câblé : ni moteur Craft,
ni transport MCP (dernière étape), ni persistance.
"""

from __future__ import annotations

import bisect
import hashlib
import hmac
import json
import math
import re
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Any, Iterable, Mapping, Optional

__all__ = [
    "CONTRACT_VERSION",
    "MAX_KEYFRAMES",
    "MAX_RATIONAL_PART",
    "MAX_SPEED",
    "MAX_TIME_SECONDS",
    "MIN_SPEED",
    "PITCH_MODES",
    "ApplyReceipt",
    "AudioPitch",
    "Keyframe",
    "PreviewReceipt",
    "RampContract",
    "VitesseRampRefusal",
    "authorize_apply",
    "build_contract",
    "contract_from_dict",
    "parse_exact_rational",
    "preview_receipt_from_dict",
]

CONTRACT_VERSION = "yourcut.vitesse-ramp-sim/1"

# Bornes déclarées du prototype (fail-closed, jamais devinées) :
# vitesse 0,01x..100x, clip ≤ 24 h, ≤ 512 keyframes, rationnels dont
# numérateur/dénominateur normalisés restent ≤ 10^12 (anti-DoS sur les
# chaînes géantes type "1/999999999999999999999").
MIN_SPEED = Fraction(1, 100)
MAX_SPEED = Fraction(100, 1)
MAX_KEYFRAMES = 512
MAX_TIME_SECONDS = Fraction(86_400, 1)
MAX_RATIONAL_PART = 10**12
_MAX_RATIONAL_TEXT = 48

PITCH_MODES = ("preserve_pitch", "follow_speed", "mute_audio")

_HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
# Entier, décimal fini, ou fraction d'entiers. Pas de notation
# scientifique, pas d'underscore, pas d'espace : forme fermée.
_RATIONAL_RE = re.compile(
    r"^[+-]?(?:\d+/\d+|\d+(?:\.\d*)?|\.\d+)$")

_CONTRACT_KEYS = frozenset({
    "version", "keyframes", "audio_pitch", "timeline_duration",
    "source_duration", "preview_sample_times", "contract_hash",
})
_KEYFRAME_KEYS = frozenset({"timeline_time", "source_time", "speed"})
_RECEIPT_KEYS = frozenset({"contract_hash", "sample_times"})


class VitesseRampRefusal(Exception):
    """Refus typé du contrat (code stable, message FR). Jamais de reçu."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _refuse(code: str, message: str) -> VitesseRampRefusal:
    return VitesseRampRefusal(code, message)


def _canonical(value: Fraction) -> str:
    """Forme canonique ``num/den`` (toujours réduite par Fraction)."""
    return f"{value.numerator}/{value.denominator}"


def parse_exact_rational(value: Any, name: str) -> Fraction:
    """Parse un rationnel exact ou refuse — jamais d'arrondi silencieux.

    Acceptés : ``int`` (pas ``bool``), ``Fraction``, chaîne entier /
    décimal fini / ``"num/den"``. Refusés : NaN/infini (code dédié),
    ``float`` même fini (non exact en binaire : ``0.1`` ≠ 1/10),
    ``Decimal`` (hors forme fermée), tout le reste.
    """
    if isinstance(value, bool):
        raise _refuse("non_exact_number",
                      f"{name} : booléen refusé, rationnel exact requis.")
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            raise _refuse("nan_or_infinite",
                          f"{name} : NaN/infini refusé.")
        raise _refuse(
            "non_exact_number",
            f"{name} : float refusé (non exact) ; passer une chaîne "
            f"décimale/fraction, un int ou une Fraction.")
    if isinstance(value, Decimal):
        if value.is_nan() or value.is_infinite():
            raise _refuse("nan_or_infinite",
                          f"{name} : NaN/infini refusé.")
        raise _refuse("non_exact_number",
                      f"{name} : Decimal hors forme fermée ; passer "
                      f"une chaîne décimale/fraction.")
    if isinstance(value, Fraction):
        result = value
    elif isinstance(value, int):
        result = Fraction(value)
    elif isinstance(value, str):
        if len(value) > _MAX_RATIONAL_TEXT \
                or not _RATIONAL_RE.match(value):
            # "nan"/"inf" en chaîne : même code que le float NaN.
            if value.strip().lower() in (
                    "nan", "+nan", "-nan", "inf", "+inf", "-inf",
                    "infinity", "+infinity", "-infinity"):
                raise _refuse("nan_or_infinite",
                              f"{name} : NaN/infini refusé.")
            raise _refuse(
                "non_exact_number",
                f"{name} : forme rationnelle fermée requise "
                f"(entier, décimal fini ou num/den, "
                f"≤ {_MAX_RATIONAL_TEXT} caractères), reçu {value!r}.")
        try:
            result = Fraction(value)
        except ZeroDivisionError:
            raise _refuse("non_exact_number",
                          f"{name} : dénominateur nul refusé.") from None
    else:
        raise _refuse(
            "non_exact_number",
            f"{name} : type {type(value).__name__} refusé, rationnel "
            f"exact requis (int, Fraction ou chaîne).")
    if abs(result.numerator) > MAX_RATIONAL_PART \
            or result.denominator > MAX_RATIONAL_PART:
        raise _refuse(
            "rational_out_of_bounds",
            f"{name} : rationnel {_canonical(result)} hors borne "
            f"(numérateur/dénominateur ≤ {MAX_RATIONAL_PART}).")
    return result


@dataclass(frozen=True)
class Keyframe:
    """Un point de la courbe : temps timeline, temps source, vitesse.

    ``speed`` = d(source)/d(timeline), sans dimension, strictement
    positive et bornée. Les temps sont en secondes exactes.
    """

    timeline_time: Fraction
    source_time: Fraction
    speed: Fraction

    def __post_init__(self) -> None:
        for field in ("timeline_time", "source_time", "speed"):
            object.__setattr__(
                self, field,
                parse_exact_rational(getattr(self, field), field))
        if self.timeline_time < 0 or self.source_time < 0:
            raise _refuse("invalid_contract",
                          "temps négatif refusé (timeline et source).")
        if self.timeline_time > MAX_TIME_SECONDS \
                or self.source_time > MAX_TIME_SECONDS:
            raise _refuse(
                "invalid_contract",
                f"temps > {MAX_TIME_SECONDS} s (24 h) hors borne du "
                f"prototype.")
        if self.speed <= 0:
            raise _refuse(
                "speed_non_positive",
                f"vitesse {_canonical(self.speed)} ≤ 0 refusée : une "
                f"rampe ne recule ni ne gèle (gel = autre contrat).")
        if self.speed < MIN_SPEED or self.speed > MAX_SPEED:
            raise _refuse(
                "speed_out_of_bounds",
                f"vitesse {_canonical(self.speed)} hors "
                f"[{_canonical(MIN_SPEED)}, {_canonical(MAX_SPEED)}].")

    def to_dict(self) -> dict[str, str]:
        return {
            "timeline_time": _canonical(self.timeline_time),
            "source_time": _canonical(self.source_time),
            "speed": _canonical(self.speed),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "Keyframe":
        if not isinstance(data, Mapping) \
                or set(data.keys()) != _KEYFRAME_KEYS:
            raise _refuse(
                "invalid_contract",
                f"keyframe : clés exactes {sorted(_KEYFRAME_KEYS)} "
                f"requises.")
        return cls(timeline_time=data["timeline_time"],
                   source_time=data["source_time"],
                   speed=data["speed"])


@dataclass(frozen=True)
class AudioPitch:
    """Déclaration pitch obligatoire — jamais de défaut deviné."""

    mode: str

    def __post_init__(self) -> None:
        if self.mode is None:
            raise _refuse(
                "pitch_undeclared",
                "pitch audio non déclaré : choisir preserve_pitch, "
                "follow_speed ou mute_audio.")
        if self.mode not in PITCH_MODES:
            raise _refuse(
                "pitch_invalid",
                f"mode pitch {self.mode!r} inconnu ; liste fermée "
                f"{PITCH_MODES}.")

    def factor_at(self, speed: Fraction) -> Optional[Fraction]:
        """Facteur de pitch exact à une vitesse donnée (None si muet)."""
        if self.mode == "preserve_pitch":
            return Fraction(1)
        if self.mode == "follow_speed":
            return speed
        return None  # mute_audio


def _coerce_audio_pitch(value: Any) -> AudioPitch:
    if value is None:
        raise _refuse(
            "pitch_undeclared",
            "pitch audio non déclaré : choisir preserve_pitch, "
            "follow_speed ou mute_audio.")
    if isinstance(value, AudioPitch):
        value.__post_init__()  # objet forgé sans __post_init__ : revalider
        return value
    if isinstance(value, str):
        return AudioPitch(mode=value)
    if isinstance(value, Mapping):
        if set(value.keys()) != {"mode"}:
            raise _refuse(
                "pitch_invalid",
                "audio_pitch : seule la clé 'mode' est admise (un "
                "facteur pitch séparé pourrait contredire la courbe).")
        return AudioPitch(mode=value["mode"])
    raise _refuse("pitch_invalid",
                  f"audio_pitch de type {type(value).__name__} refusé.")


def _coerce_keyframes(value: Any) -> tuple[Keyframe, ...]:
    if isinstance(value, (str, bytes, Mapping)) \
            or not isinstance(value, Iterable):
        raise _refuse("invalid_contract",
                      "keyframes : liste de keyframes requise.")
    # Itération bornée : un générateur infini/énorme est refusé sans
    # être consommé entièrement.
    items = []
    for item in value:
        items.append(item)
        if len(items) > MAX_KEYFRAMES:
            raise _refuse(
                "too_many_keyframes",
                f"plus de {MAX_KEYFRAMES} keyframes : plafond dépassé.")
    if len(items) < 2:
        raise _refuse(
            "invalid_contract",
            "au moins 2 keyframes requis (début et fin de rampe).")
    keyframes = []
    for item in items:
        if isinstance(item, Keyframe):
            item.__post_init__()  # revalider un éventuel objet forgé
            keyframes.append(item)
        elif isinstance(item, Mapping):
            keyframes.append(Keyframe.from_dict(item))
        else:
            raise _refuse(
                "invalid_contract",
                f"keyframe de type {type(item).__name__} refusé "
                f"(Keyframe ou objet à clés exactes).")
    return tuple(keyframes)


def _segment_source(kf_a: Keyframe, kf_b: Keyframe) -> Fraction:
    """Source consommée recalculée : aire exacte du trapèze vitesse."""
    dt = kf_b.timeline_time - kf_a.timeline_time
    return dt * (kf_a.speed + kf_b.speed) / 2


def _validate_curve(keyframes: tuple[Keyframe, ...]) -> None:
    """Monotonie stricte + cohérence durée segment par segment."""
    if keyframes[0].timeline_time != 0:
        raise _refuse(
            "timeline_start_nonzero",
            "le premier keyframe doit être à timeline_time = 0 "
            "(aucune extrapolation avant la rampe).")
    for i, (a, b) in enumerate(zip(keyframes, keyframes[1:])):
        if b.timeline_time <= a.timeline_time:
            raise _refuse(
                "keyframes_not_monotonic",
                f"segment {i} : timeline_time non strictement "
                f"croissant ({_canonical(a.timeline_time)} → "
                f"{_canonical(b.timeline_time)}).")
        if b.source_time <= a.source_time:
            raise _refuse(
                "keyframes_not_monotonic",
                f"segment {i} : source_time non strictement croissant "
                f"({_canonical(a.source_time)} → "
                f"{_canonical(b.source_time)}) ; vitesse positive "
                f"impose une source qui avance.")
        declared = b.source_time - a.source_time
        recalculated = _segment_source(a, b)
        if declared != recalculated:
            raise _refuse(
                "duration_incoherent",
                f"segment {i} : Δsource déclaré "
                f"{_canonical(declared)} s ≠ recalculé "
                f"{_canonical(recalculated)} s "
                f"(Δt × (v_i+v_{{i+1}})/2). Corriger les keyframes, "
                f"pas d'arrondi toléré.")


def _preview_samples(keyframes: tuple[Keyframe, ...]) -> tuple[Fraction, ...]:
    """Instants à montrer : keyframes + milieu de chaque segment."""
    samples = {kf.timeline_time for kf in keyframes}
    for a, b in zip(keyframes, keyframes[1:]):
        samples.add((a.timeline_time + b.timeline_time) / 2)
    return tuple(sorted(samples))


def _contract_hash(keyframes: tuple[Keyframe, ...],
                   audio_pitch: AudioPitch) -> str:
    fields = {
        "version": CONTRACT_VERSION,
        "keyframes": [kf.to_dict() for kf in keyframes],
        "audio_pitch": {"mode": audio_pitch.mode},
        "timeline_duration": _canonical(keyframes[-1].timeline_time),
        "source_duration": _canonical(
            sum((_segment_source(a, b)
                 for a, b in zip(keyframes, keyframes[1:])),
                Fraction(0))),
        "preview_sample_times": [
            _canonical(t) for t in _preview_samples(keyframes)],
    }
    canonical = json.dumps(
        fields, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False).encode("utf-8")
    digest = hashlib.sha256(
        CONTRACT_VERSION.encode("utf-8") + b"\n" + canonical).hexdigest()
    return "sha256:" + digest


@dataclass(frozen=True)
class RampContract:
    """Courbe vitesse validée, durées recalculées, aperçu dérivé."""

    keyframes: tuple[Keyframe, ...]
    audio_pitch: AudioPitch
    contract_hash: str

    def __post_init__(self) -> None:
        keyframes = _coerce_keyframes(self.keyframes)
        object.__setattr__(self, "keyframes", keyframes)
        object.__setattr__(self, "audio_pitch",
                           _coerce_audio_pitch(self.audio_pitch))
        _validate_curve(keyframes)
        # Cache non-champ (hors eq/hash du dataclass) pour bisect.
        object.__setattr__(
            self, "_times",
            tuple(kf.timeline_time for kf in keyframes))
        if not isinstance(self.contract_hash, str) \
                or not _HASH_RE.match(self.contract_hash):
            raise _refuse("contract_hash_mismatch",
                          "contract_hash sha256:<64 hex> requis.")
        if not hmac.compare_digest(
                self.contract_hash,
                _contract_hash(keyframes, self.audio_pitch)):
            raise _refuse(
                "contract_hash_mismatch",
                "contract_hash ne correspond pas au contenu : contrat "
                "altéré ou forgé.")

    # --- durées recalculées (jamais reprises d'une déclaration) ---

    @property
    def timeline_duration(self) -> Fraction:
        return self.keyframes[-1].timeline_time

    @property
    def source_duration(self) -> Fraction:
        """Durée source recalculée par trapèzes (== span déclaré,
        prouvé segment par segment à la construction)."""
        return sum((_segment_source(a, b) for a, b in
                    zip(self.keyframes, self.keyframes[1:])),
                   Fraction(0))

    @property
    def source_start(self) -> Fraction:
        return self.keyframes[0].source_time

    @property
    def source_end(self) -> Fraction:
        return self.keyframes[-1].source_time

    @property
    def speed_min(self) -> Fraction:
        return min(kf.speed for kf in self.keyframes)

    @property
    def speed_max(self) -> Fraction:
        return max(kf.speed for kf in self.keyframes)

    def segment_table(self) -> tuple[tuple[Fraction, Fraction, Fraction], ...]:
        """(Δtimeline, Δsource recalculé, vitesse moyenne exacte)."""
        rows = []
        for a, b in zip(self.keyframes, self.keyframes[1:]):
            dt = b.timeline_time - a.timeline_time
            ds = _segment_source(a, b)
            rows.append((dt, ds, ds / dt))
        return tuple(rows)

    # --- pitch déclaré ---

    @property
    def pitch_factors(self) -> tuple[Optional[Fraction], ...]:
        """Facteur pitch exact par keyframe (None si mute_audio)."""
        return tuple(self.audio_pitch.factor_at(kf.speed)
                     for kf in self.keyframes)

    @property
    def pitch_factor_range(
            self) -> Optional[tuple[Fraction, Fraction]]:
        factors = [f for f in self.pitch_factors if f is not None]
        if not factors:
            return None
        return (min(factors), max(factors))

    @property
    def warnings(self) -> tuple[str, ...]:
        """Avertissements dérivés (ne bloquent pas, à montrer en aperçu).

        La qualité réelle d'un time-stretch extrême ou d'un pitch
        au-delà de l'octave dépend du moteur : déclarée ici, non
        vérifiée par ce prototype.
        """
        out = []
        if self.audio_pitch.mode == "preserve_pitch" and (
                self.speed_min < Fraction(1, 4)
                or self.speed_max > Fraction(4)):
            out.append("preserve_pitch_extreme_unverified")
        if self.audio_pitch.mode == "follow_speed" and (
                self.speed_min < Fraction(1, 2)
                or self.speed_max > Fraction(2)):
            out.append("pitch_shift_beyond_octave_declared")
        return tuple(out)

    # --- aperçu obligatoire ---

    @property
    def preview_required(self) -> bool:
        return True

    @property
    def preview_sample_times(self) -> tuple[Fraction, ...]:
        return _preview_samples(self.keyframes)

    # --- évaluation exacte de la courbe ---

    def _revalidate(self) -> None:
        try:
            self.__post_init__()
        except VitesseRampRefusal:
            raise
        except Exception as exc:  # objet forgé, champs absents/altérés
            raise _refuse("invalid_contract",
                          f"contrat illisible : {exc}") from exc

    def _segment_index(self, t: Fraction) -> int:
        times = self._times  # posé par __post_init__/_revalidate
        if t < 0 or t > times[-1]:
            raise _refuse(
                "out_of_range",
                f"t={_canonical(t)} hors [0, {_canonical(times[-1])}] "
                f": aucune extrapolation de la rampe.")
        if t == times[-1]:
            return len(times) - 2
        return bisect.bisect_right(times, t) - 1

    def speed_at(self, timeline_time: Any) -> Fraction:
        """Vitesse exacte à t (interpolation linéaire rationnelle)."""
        self._revalidate()
        t = parse_exact_rational(timeline_time, "timeline_time")
        i = self._segment_index(t)
        a, b = self.keyframes[i], self.keyframes[i + 1]
        ratio = (t - a.timeline_time) / (b.timeline_time
                                         - a.timeline_time)
        return a.speed + ratio * (b.speed - a.speed)

    def source_at(self, timeline_time: Any) -> Fraction:
        """Temps source exact à t (intégrale de la vitesse linéaire)."""
        self._revalidate()
        t = parse_exact_rational(timeline_time, "timeline_time")
        i = self._segment_index(t)
        a, b = self.keyframes[i], self.keyframes[i + 1]
        dt_seg = b.timeline_time - a.timeline_time
        dt = t - a.timeline_time
        return (a.source_time + a.speed * dt
                + (b.speed - a.speed) * dt * dt / (2 * dt_seg))

    def to_dict(self) -> dict[str, Any]:
        self._revalidate()
        return {
            "version": CONTRACT_VERSION,
            "keyframes": [kf.to_dict() for kf in self.keyframes],
            "audio_pitch": {"mode": self.audio_pitch.mode},
            "timeline_duration": _canonical(self.timeline_duration),
            "source_duration": _canonical(self.source_duration),
            "preview_sample_times": [
                _canonical(t) for t in self.preview_sample_times],
            "contract_hash": self.contract_hash,
        }


def build_contract(
        keyframes: Any,
        audio_pitch: Any = None,
        declared_timeline_duration: Any = None,
        declared_source_duration: Any = None) -> RampContract:
    """Construit un contrat valide (hash dérivé, jamais fourni).

    ``audio_pitch`` est obligatoire (``None`` = refus
    ``pitch_undeclared``). Les durées déclarées, si fournies, doivent
    égaler exactement les durées recalculées.
    """
    kfs = _coerce_keyframes(keyframes)
    pitch = _coerce_audio_pitch(audio_pitch)
    _validate_curve(kfs)
    contract = RampContract(
        keyframes=kfs, audio_pitch=pitch,
        contract_hash=_contract_hash(kfs, pitch))
    if declared_timeline_duration is not None:
        declared = parse_exact_rational(
            declared_timeline_duration, "declared_timeline_duration")
        if declared != contract.timeline_duration:
            raise _refuse(
                "duration_incoherent",
                f"durée timeline déclarée {_canonical(declared)} s ≠ "
                f"recalculée {_canonical(contract.timeline_duration)} s.")
    if declared_source_duration is not None:
        declared = parse_exact_rational(
            declared_source_duration, "declared_source_duration")
        if declared != contract.source_duration:
            raise _refuse(
                "duration_incoherent",
                f"durée source déclarée {_canonical(declared)} s ≠ "
                f"recalculée {_canonical(contract.source_duration)} s.")
    return contract


def contract_from_dict(data: Any) -> RampContract:
    """Lecture stricte d'un contrat non fiable : tout écart = refus."""
    if data is None:
        raise _refuse("invalid_contract", "aucun contrat fourni.")
    if not isinstance(data, Mapping) \
            or set(data.keys()) != _CONTRACT_KEYS:
        raise _refuse(
            "invalid_contract",
            f"contrat : clés exactes {sorted(_CONTRACT_KEYS)} requises.")
    if data["version"] != CONTRACT_VERSION:
        raise _refuse("invalid_contract",
                      f"version {data['version']!r} non reconnue.")
    if not isinstance(data["keyframes"], list):
        raise _refuse("invalid_contract", "keyframes : liste requise.")
    contract = build_contract(
        keyframes=[Keyframe.from_dict(k) for k in data["keyframes"]],
        audio_pitch=_coerce_audio_pitch(data["audio_pitch"]),
        declared_timeline_duration=data["timeline_duration"],
        declared_source_duration=data["source_duration"])
    declared_samples = data["preview_sample_times"]
    if not isinstance(declared_samples, list):
        raise _refuse("preview_mismatch",
                      "preview_sample_times : liste requise.")
    parsed = tuple(parse_exact_rational(t, "preview_sample_time")
                   for t in declared_samples)
    if parsed != contract.preview_sample_times:
        raise _refuse(
            "preview_mismatch",
            "preview_sample_times déclarés ≠ instants dérivés des "
            "keyframes (aperçu affaibli ou altéré).")
    if not isinstance(data["contract_hash"], str) \
            or not hmac.compare_digest(data["contract_hash"],
                                       contract.contract_hash):
        raise _refuse("contract_hash_mismatch",
                      "contract_hash ne correspond pas au contenu.")
    return contract


@dataclass(frozen=True)
class PreviewReceipt:
    """Déclaration d'aperçu montré : hash du contrat + instants vus."""

    contract_hash: str
    sample_times: tuple[Fraction, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.contract_hash, str) \
                or not _HASH_RE.match(self.contract_hash):
            raise _refuse("preview_mismatch",
                          "contract_hash du reçu : sha256:<64 hex> "
                          "requis.")
        if isinstance(self.sample_times, (str, bytes)) \
                or not isinstance(self.sample_times, Iterable):
            raise _refuse("preview_incomplete",
                          "sample_times : liste d'instants requise.")
        times = []
        for t in self.sample_times:  # itération bornée, cf. keyframes
            times.append(parse_exact_rational(t, "sample_time"))
            if len(times) > 2 * MAX_KEYFRAMES:
                raise _refuse("preview_incomplete",
                              "trop d'instants d'aperçu déclarés.")
        # Dédoublonné et trié : la couverture se juge sur l'ensemble.
        object.__setattr__(self, "sample_times",
                           tuple(sorted(set(times))))


def preview_receipt_from_dict(data: Any) -> PreviewReceipt:
    if data is None:
        raise _refuse("preview_absent",
                      "aucun aperçu : application interdite sans "
                      "aperçu montré.")
    if not isinstance(data, Mapping) \
            or set(data.keys()) != _RECEIPT_KEYS:
        raise _refuse(
            "preview_mismatch",
            f"reçu d'aperçu : clés exactes {sorted(_RECEIPT_KEYS)} "
            f"requises.")
    if not isinstance(data["sample_times"], list):
        raise _refuse("preview_incomplete",
                      "sample_times : liste requise.")
    return PreviewReceipt(contract_hash=data["contract_hash"],
                          sample_times=tuple(data["sample_times"]))


@dataclass(frozen=True)
class ApplyReceipt:
    """Reçu d'autorisation liant l'application à l'aperçu exact."""

    contract_hash: str
    audio_pitch_mode: str
    timeline_duration: Fraction
    source_duration: Fraction
    verified_sample_times: tuple[Fraction, ...]
    warnings: tuple[str, ...]


def authorize_apply(contract: Optional[RampContract],
                    receipt: Optional[PreviewReceipt]) -> ApplyReceipt:
    """Autorise l'application de la rampe — aperçu obligatoire.

    Refuse si : contrat absent/illisible, reçu absent, hash du reçu ≠
    hash du contrat (aperçu d'une autre courbe), ou un instant requis
    (keyframe ou milieu de segment) absent du reçu. Des instants
    supplémentaires sont tolérés (sur-échantillonnage honnête).
    """
    if contract is None or not isinstance(contract, RampContract):
        raise _refuse("invalid_contract", "aucun contrat à appliquer.")
    contract._revalidate()
    if receipt is None:
        raise _refuse(
            "preview_absent",
            "aucun aperçu montré : application de la rampe interdite "
            "sans aperçu.")
    if not isinstance(receipt, PreviewReceipt):
        raise _refuse("preview_absent",
                      "reçu d'aperçu illisible : aperçu non prouvé.")
    receipt.__post_init__()  # revalider un éventuel objet forgé
    if not hmac.compare_digest(receipt.contract_hash,
                               contract.contract_hash):
        raise _refuse(
            "preview_mismatch",
            "l'aperçu porte sur un autre contrat (hash différent) : "
            "re-montrer la courbe courante.")
    required = set(contract.preview_sample_times)
    missing = sorted(required - set(receipt.sample_times))
    if missing:
        raise _refuse(
            "preview_incomplete",
            "aperçu incomplet : instants non montrés "
            + ", ".join(_canonical(t) for t in missing)
            + " (keyframes et milieux de segment obligatoires).")
    return ApplyReceipt(
        contract_hash=contract.contract_hash,
        audio_pitch_mode=contract.audio_pitch.mode,
        timeline_duration=contract.timeline_duration,
        source_duration=contract.source_duration,
        verified_sample_times=contract.preview_sample_times,
        warnings=contract.warnings)
