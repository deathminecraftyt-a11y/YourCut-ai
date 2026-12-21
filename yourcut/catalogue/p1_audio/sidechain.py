"""Sidechain natif P1 — ducking/compression/gate pilotés par le signal.

Constat d'audit (``docs/parite/audio.md`` P2) : le ducking existant est
calculé depuis les plages de clips de la piste voix (un clip silencieux
duck quand même), et aucun hôte de plugin n'expose d'entrée sidechain.

Ce module est le contrat + le DSP de référence, en logique pure :

- la clé est le *signal réel* d'une autre piste (enveloppe attack /
  hold / release, passe-haut de clé optionnel contre le pompage grave) ;
- trois modes : ``duck`` (baisser la musique sous la voix, plafond de
  réduction), ``compress`` (idem + makeup), ``gate`` (expandeur vers le
  bas piloté par la clé) ;
- knee doux, lookahead hors-ligne (la réduction commence *avant* le
  transitoire de clé), gain lié entre canaux (image stéréo préservée) ;
- routage validé : pas d'auto-sidechain déguisé, pas de cycle de
  feedback entre routes, pistes connues si l'appelant les fournit ;
- la courbe de gain peut être exportée en points d'automation éditables
  (même esprit que l'automation écrite par le ducking actuel).

Hors périmètre (branchement moteur, autre zone) : bus de clé dans
``crates/mix``, bus aux VST3/CLAP/AU, UI de sélection de clé.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Iterable, Optional, Sequence

from .common import (
    AudioContractError,
    check_channels,
    check_id,
    check_range,
    check_sample_rate,
    db_to_linear,
    linear_to_db,
    peak,
)

__all__ = [
    "MODES",
    "SidechainConfig",
    "SidechainResult",
    "SidechainRoute",
    "automation_points",
    "preset_compresseur_voix",
    "preset_ducking_voix_musique",
    "preset_gate_dialogue",
    "process_sidechain",
    "validate_routes",
]

MODES = ("duck", "compress", "gate")


@dataclass(frozen=True)
class SidechainConfig:
    """Paramètres d'un processeur piloté par clé externe."""

    mode: str = "duck"
    threshold_db: float = -28.0
    ratio: float = 3.0
    knee_db: float = 6.0
    attack_ms: float = 8.0
    release_ms: float = 350.0
    hold_ms: float = 80.0
    lookahead_ms: float = 5.0
    max_reduction_db: float = 10.0
    key_highpass_hz: Optional[float] = 80.0
    makeup_db: float = 0.0

    def __post_init__(self) -> None:
        if self.mode not in MODES:
            raise AudioContractError(
                "invalid_sidechain", f"mode : {'|'.join(MODES)} requis.")
        check_range(self.threshold_db, "threshold_db", -80.0, 0.0)
        check_range(self.ratio, "ratio", 1.0, 20.0)
        check_range(self.knee_db, "knee_db", 0.0, 24.0)
        check_range(self.attack_ms, "attack_ms", 0.1, 500.0)
        check_range(self.release_ms, "release_ms", 5.0, 5000.0)
        check_range(self.hold_ms, "hold_ms", 0.0, 2000.0)
        check_range(self.lookahead_ms, "lookahead_ms", 0.0, 100.0)
        check_range(self.max_reduction_db, "max_reduction_db", 0.0, 48.0)
        if self.key_highpass_hz is not None:
            check_range(self.key_highpass_hz, "key_highpass_hz", 20.0, 2000.0)
        check_range(self.makeup_db, "makeup_db", -12.0, 24.0)
        if self.mode == "duck" and self.makeup_db != 0.0:
            raise AudioContractError(
                "invalid_sidechain",
                "duck : makeup_db doit rester 0 (le ducking ne remonte "
                "jamais la piste cible).")
        if self.mode == "gate" and self.makeup_db != 0.0:
            raise AudioContractError(
                "invalid_sidechain", "gate : makeup_db doit rester 0.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "threshold_db": self.threshold_db,
            "ratio": self.ratio,
            "knee_db": self.knee_db,
            "attack_ms": self.attack_ms,
            "release_ms": self.release_ms,
            "hold_ms": self.hold_ms,
            "lookahead_ms": self.lookahead_ms,
            "max_reduction_db": self.max_reduction_db,
            "key_highpass_hz": self.key_highpass_hz,
            "makeup_db": self.makeup_db,
        }


def preset_ducking_voix_musique() -> SidechainConfig:
    """Musique sous la voix : ≈ −10 dB au plateau (règle sound-design)."""
    return SidechainConfig(
        mode="duck", threshold_db=-28.0, ratio=3.0, knee_db=8.0,
        attack_ms=8.0, release_ms=350.0, hold_ms=80.0, lookahead_ms=5.0,
        max_reduction_db=10.0, key_highpass_hz=80.0)


def preset_compresseur_voix() -> SidechainConfig:
    return SidechainConfig(
        mode="compress", threshold_db=-20.0, ratio=3.0, knee_db=6.0,
        attack_ms=5.0, release_ms=180.0, hold_ms=0.0, lookahead_ms=2.0,
        max_reduction_db=12.0, key_highpass_hz=60.0, makeup_db=2.0)


def preset_gate_dialogue() -> SidechainConfig:
    return SidechainConfig(
        mode="gate", threshold_db=-42.0, ratio=2.0, knee_db=4.0,
        attack_ms=2.0, release_ms=250.0, hold_ms=120.0, lookahead_ms=5.0,
        max_reduction_db=18.0, key_highpass_hz=100.0)


@dataclass(frozen=True)
class SidechainRoute:
    """Une route de clé : la piste source pilote le processeur cible."""

    processor_id: str
    source_track_id: str   # piste clé (ex. voix)
    target_track_id: str   # piste traitée (ex. musique)
    config: SidechainConfig
    key_gain_db: float = 0.0
    enabled: bool = True

    def __post_init__(self) -> None:
        check_id(self.processor_id, "processor_id")
        check_id(self.source_track_id, "source_track_id")
        check_id(self.target_track_id, "target_track_id")
        check_range(self.key_gain_db, "key_gain_db", -24.0, 24.0)
        if not isinstance(self.enabled, bool):
            raise AudioContractError(
                "invalid_sidechain", "enabled : booléen requis.")
        if self.source_track_id == self.target_track_id:
            raise AudioContractError(
                "sidechain_self_route",
                "Source et cible identiques : c'est un compresseur "
                "ordinaire, pas un sidechain ; le déclarer comme tel.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "processor_id": self.processor_id,
            "source_track_id": self.source_track_id,
            "target_track_id": self.target_track_id,
            "key_gain_db": self.key_gain_db,
            "enabled": self.enabled,
            "config": self.config.to_dict(),
        }


def validate_routes(
    routes: Iterable[SidechainRoute],
    known_track_ids: Optional[Iterable[str]] = None,
) -> tuple[SidechainRoute, ...]:
    """Valide un ensemble de routes : doublons, pistes, cycles feedback.

    Un cycle (A pilote B, B pilote A, directement ou non) est refusé :
    en temps réel il crée une boucle de gain instable. Les routes
    désactivées sont ignorées pour les cycles mais restent validées.
    """
    routes = tuple(routes)
    seen_processors: set[str] = set()
    for route in routes:
        if not isinstance(route, SidechainRoute):
            raise AudioContractError(
                "invalid_sidechain", "Route sidechain typée requise.")
        if route.processor_id in seen_processors:
            raise AudioContractError(
                "sidechain_duplicate",
                f"processor_id en double : {route.processor_id}.")
        seen_processors.add(route.processor_id)
    if known_track_ids is not None:
        known = set(known_track_ids)
        for route in routes:
            for track in (route.source_track_id, route.target_track_id):
                if track not in known:
                    raise AudioContractError(
                        "sidechain_unknown_track",
                        f"Piste inconnue dans la route : {track}.")
    graph: dict[str, list[str]] = {}
    for route in routes:
        if route.enabled:
            graph.setdefault(route.source_track_id, []).append(
                route.target_track_id)
    visiting: set[str] = set()
    done: set[str] = set()

    def visit(node: str) -> None:
        if node in done:
            return
        if node in visiting:
            raise AudioContractError(
                "sidechain_feedback",
                f"Cycle de sidechain détecté autour de {node} : "
                "boucle de gain refusée.")
        visiting.add(node)
        for nxt in graph.get(node, ()):
            visit(nxt)
        visiting.discard(node)
        done.add(node)

    for node in list(graph):
        visit(node)
    return routes


@dataclass(frozen=True)
class SidechainResult:
    channels: tuple[tuple[float, ...], ...]
    gain_reduction_db: tuple[float, ...]   # >= 0, par échantillon
    envelope_db: tuple[float, ...]         # niveau de clé détecté
    sample_rate: int
    config: SidechainConfig

    def summary(self) -> dict[str, Any]:
        gr = self.gain_reduction_db
        active = [g for g in gr if g > 0.5]
        return {
            "mode": self.config.mode,
            "samples": len(gr),
            "duration_s": round(len(gr) / self.sample_rate, 6),
            "max_reduction_db": round(max(gr, default=0.0), 3),
            "mean_reduction_active_db": round(
                sum(active) / len(active), 3) if active else 0.0,
            "pct_time_reduced": round(
                100.0 * len(active) / len(gr), 2) if gr else 0.0,
            "peak_out_db": round(
                linear_to_db(max((peak(c) for c in self.channels),
                                 default=0.0)), 3),
        }


def _static_reduction_db(envelope_db: float, cfg: SidechainConfig) -> float:
    if cfg.mode == "gate":
        under = cfg.threshold_db - envelope_db
        if under <= 0.0:
            return 0.0
        return min(cfg.max_reduction_db, under * (cfg.ratio - 1.0))
    over = envelope_db - cfg.threshold_db
    slope = 1.0 - 1.0 / cfg.ratio
    if cfg.knee_db > 0.0 and -cfg.knee_db / 2.0 < over < cfg.knee_db / 2.0:
        reduction = slope * (over + cfg.knee_db / 2.0) ** 2 / (2.0 * cfg.knee_db)
    elif over <= 0.0:
        reduction = 0.0
    else:
        reduction = slope * over
    return min(cfg.max_reduction_db, max(0.0, reduction))


def _key_highpass(samples: list[float], sr: int, freq: float) -> list[float]:
    """Passe-haut de clé 24 dB/oct (2 biquads RBJ en cascade).

    Un seul pôle laisse passer assez de grave pour pomper ; la cascade
    rejette le 40 Hz d'un kick tout en gardant les harmoniques de voix.
    """
    w = 2.0 * math.pi * freq / sr
    alpha = math.sin(w) / (2.0 * 0.7071)
    cos_w = math.cos(w)
    a0 = 1.0 + alpha
    b0 = (1.0 + cos_w) / 2.0 / a0
    b1 = -(1.0 + cos_w) / a0
    a1 = -2.0 * cos_w / a0
    a2 = (1.0 - alpha) / a0
    out = samples
    for _ in range(2):
        filtered: list[float] = []
        x1 = x2 = y1 = y2 = 0.0
        for x in out:
            y = b0 * x + b1 * x1 + b0 * x2 - a1 * y1 - a2 * y2
            filtered.append(y)
            x2, x1 = x1, x
            y2, y1 = y1, y
        out = filtered
    return out


def process_sidechain(
    target_channels: Sequence[Sequence[float]],
    key_channels: Sequence[Sequence[float]],
    sample_rate: int,
    config: SidechainConfig,
    key_gain_db: float = 0.0,
) -> SidechainResult:
    """Traite la cible selon l'enveloppe réelle du signal clé.

    Un clip clé silencieux ne duck pas ; une voix forte duck même hors
    de toute plage de clip déclarée — c'est la différence avec le
    ducking par clips existant.
    """
    sr = check_sample_rate(sample_rate)
    if not isinstance(config, SidechainConfig):
        raise AudioContractError(
            "invalid_sidechain", "SidechainConfig typée requise.")
    check_range(key_gain_db, "key_gain_db", -24.0, 24.0)
    target = check_channels(target_channels, "target_channels")
    key = check_channels(key_channels, "key_channels")
    if len(key[0]) != len(target[0]):
        raise AudioContractError(
            "invalid_sidechain",
            "Clé et cible doivent couvrir la même durée "
            f"({len(key[0])} vs {len(target[0])} échantillons).")
    n = len(target[0])

    # Clé mono (moyenne), gain de clé, passe-haut anti-pompage.
    key_gain = db_to_linear(key_gain_db)
    mono = [sum(ch[i] for ch in key) / len(key) * key_gain for i in range(n)]
    if config.key_highpass_hz is not None:
        mono = _key_highpass(mono, sr, config.key_highpass_hz)

    # Détecteur rapide ; attack/release/hold portent sur le *gain* :
    # sinon un seuil de gate bas mettrait des secondes à se refermer.
    attack = math.exp(-1.0 / (config.attack_ms / 1000.0 * sr))
    decay_ms = max(config.attack_ms, min(config.release_ms / 4.0, 50.0))
    decay = math.exp(-1.0 / (decay_ms / 1000.0 * sr))
    release = math.exp(-1.0 / (config.release_ms / 1000.0 * sr))
    hold_samples = int(round(config.hold_ms / 1000.0 * sr))
    threshold_lin = db_to_linear(config.threshold_db)

    envelope: list[float] = []
    env = 0.0
    for x in mono:
        level = abs(x)
        coeff = attack if level > env else decay
        env = coeff * env + (1.0 - coeff) * level
        envelope.append(env)

    envelope_db = tuple(linear_to_db(e) for e in envelope)
    targets = [_static_reduction_db(db, config) for db in envelope_db]
    reduction: list[float] = []
    current = targets[0] if targets else 0.0
    hold_left = 0
    for i, goal in enumerate(targets):
        if envelope[i] >= threshold_lin:
            hold_left = hold_samples
        if goal > current:
            current = attack * current + (1.0 - attack) * goal
        elif envelope[i] < threshold_lin and hold_left > 0:
            # Hold = délai après la chute de la clé, jamais un blocage
            # pendant qu'elle est présente (sinon le gate ne s'ouvre pas).
            hold_left -= 1
        else:
            current = release * current + (1.0 - release) * goal
        reduction.append(current)

    lookahead = int(round(config.lookahead_ms / 1000.0 * sr))
    if lookahead > 0:
        reduction = [reduction[min(n - 1, i + lookahead)] for i in range(n)]

    out: list[tuple[float, ...]] = []
    for ch in target:
        out.append(tuple(
            ch[i] * db_to_linear(-reduction[i] + config.makeup_db)
            for i in range(n)))
    return SidechainResult(
        channels=tuple(out),
        gain_reduction_db=tuple(reduction),
        envelope_db=envelope_db,
        sample_rate=sr,
        config=config,
    )


def automation_points(
    result: SidechainResult,
    step_ms: float = 20.0,
    epsilon_db: float = 0.25,
) -> list[dict[str, float]]:
    """Courbe de gain éditable (points time_s/gain_db), élaguée.

    Permet d'écrire le résultat dans la lane d'automation existante :
    l'humain/IA peut ensuite retoucher, et ré-exécuter reste idempotent
    côté appelant (remplacer la lane, pas l'empiler).
    """
    check_range(step_ms, "step_ms", 1.0, 1000.0)
    check_range(epsilon_db, "epsilon_db", 0.0, 6.0)
    step = max(1, int(round(step_ms / 1000.0 * result.sample_rate)))
    gr = result.gain_reduction_db
    points: list[dict[str, float]] = []
    last_gain: Optional[float] = None
    for i in range(0, len(gr), step):
        gain = -gr[i] + result.config.makeup_db
        if last_gain is None or abs(gain - last_gain) >= epsilon_db:
            points.append({
                "time_s": round(i / result.sample_rate, 6),
                "gain_db": round(gain, 3),
            })
            last_gain = gain
    if gr:
        final_gain = -gr[-1] + result.config.makeup_db
        final_time = round((len(gr) - 1) / result.sample_rate, 6)
        if not points or points[-1]["time_s"] != final_time:
            points.append({"time_s": final_time,
                           "gain_db": round(final_gain, 3)})
    return points
