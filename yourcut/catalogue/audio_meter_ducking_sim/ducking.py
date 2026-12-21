"""Ducking sidechain piloté par le signal, avec aperçu avant/après obligatoire.

Contrat IA : on ne peut pas appliquer un ducking sans un
``DuckingPreview`` mesuré (avant/après en LUFS et dBTP) correspondant
exactement aux paramètres, aux asset_id et aux signaux présentés.
L'aperçu porte une empreinte SHA-256 des entrées ; toute divergence
(paramètre retouché, signal différent, aperçu d'un autre routage)
refuse l'application. Le plafond ``max_reduction_db`` n'est pas un
clamp silencieux : c'est un paramètre explicite et l'aperçu rapporte
``capped_fraction`` (part des échantillons plafonnés).
"""

from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from typing import Any, Optional, Sequence

from .contract import (
    DuckingParams,
    MeterDuckingError,
    MeterReading,
    SidechainSource,
    validate_channels,
    validate_sample_rate_hz,
)
from .meter import measure

__all__ = [
    "DuckingPreview",
    "apply_ducking",
    "envelope_follower",
    "gain_reduction_db",
    "preview_ducking",
]


def envelope_follower(key_level: Sequence[float], sample_rate_hz: int,
                      attack_ms: float, release_ms: float) -> list[float]:
    """Enveloppe unipolaire : attaque quand le niveau monte, release sinon.

    coeff = 1 - exp(-1 / (tau * fs)), tau = constante de temps en secondes.
    Réponse à un échelon d'amplitude A : env[n] = A * (1 - (1-coeff)^(n+1)).
    """
    fs = validate_sample_rate_hz(sample_rate_hz)
    # Bornes revérifiées via DuckingParams factice (même contrat).
    DuckingParams(threshold_dbfs=-20.0, ratio=2.0,
                  attack_ms=attack_ms, release_ms=release_ms)
    ca = 1.0 - math.exp(-1.0 / ((attack_ms / 1000.0) * fs))
    cr = 1.0 - math.exp(-1.0 / ((release_ms / 1000.0) * fs))
    env: list[float] = []
    courant = 0.0
    for niveau in key_level:
        if isinstance(niveau, bool) or not isinstance(niveau, (int, float)):
            raise MeterDuckingError("type_invalide", "niveau de clé non numérique")
        if math.isnan(niveau) or math.isinf(niveau) or niveau < 0:
            raise MeterDuckingError("valeur_non_finie", "niveau de clé NaN/infini/négatif refusé")
        coeff = ca if niveau > courant else cr
        courant += coeff * (niveau - courant)
        env.append(courant)
    return env


def gain_reduction_db(level_dbfs: float, params: DuckingParams) -> float:
    """Réduction (>= 0 dB) pour un niveau de clé, genou doux inclus.

    Au-dessus du seuil : reduction = depassement * (1 - 1/ratio),
    plafonnée par le paramètre explicite max_reduction_db.
    """
    if isinstance(level_dbfs, bool) or not isinstance(level_dbfs, (int, float)):
        raise MeterDuckingError("type_invalide", "level_dbfs doit être un nombre (dBFS)")
    if math.isnan(level_dbfs) or math.isinf(level_dbfs):
        raise MeterDuckingError("valeur_non_finie", "level_dbfs NaN/infini refusé")
    if level_dbfs < -120.0 or level_dbfs > 20.0:
        raise MeterDuckingError("hors_bornes", "level_dbfs hors [-120, 20] dBFS")
    depassement = level_dbfs - params.threshold_dbfs
    pente = 1.0 - 1.0 / params.ratio
    knee = params.knee_db
    if knee > 0 and -knee / 2.0 < depassement < knee / 2.0:
        reduction = pente * (depassement + knee / 2.0) ** 2 / (2.0 * knee)
    elif depassement <= 0:
        reduction = 0.0
    else:
        reduction = depassement * pente
    return min(reduction, params.max_reduction_db)


def _empreinte(params: DuckingParams, route: SidechainSource, fs: int,
               cible: tuple, cle: tuple) -> str:
    h = hashlib.sha256()
    h.update(repr((params.threshold_dbfs, params.ratio, params.attack_ms,
                   params.release_ms, params.max_reduction_db, params.knee_db,
                   route.source_asset_id, route.target_asset_id, fs)).encode())
    for canaux in (cible, cle):
        h.update(struct.pack("<q", len(canaux)))
        for canal in canaux:
            h.update(struct.pack(f"<{len(canal)}d", *canal))
    return h.hexdigest()


@dataclass(frozen=True)
class DuckingPreview:
    """Aperçu mesuré avant/après — obligatoire avant toute application."""

    preview_id: str  # empreinte SHA-256 des entrées exactes
    source_asset_id: str
    target_asset_id: str
    params: DuckingParams
    sample_rate_hz: int
    before: MeterReading
    after: MeterReading
    delta_integrated_lufs: Optional[float]  # LU, None si un côté est sous le plancher
    delta_true_peak_dbtp: Optional[float]  # dB, idem
    max_reduction_db_applied: float  # dB >= 0
    mean_reduction_db: float  # dB >= 0, moyenne sur tous les échantillons
    capped_fraction: float  # 0..1, part plafonnée par max_reduction_db
    reduction_curve_db: tuple[float, ...]  # max par tranche de 10 ms, dB >= 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "preview_id": self.preview_id,
            "source_asset_id": self.source_asset_id,
            "target_asset_id": self.target_asset_id,
            "params": self.params.to_dict(),
            "sample_rate_hz": self.sample_rate_hz,
            "before": self.before.to_dict(),
            "after": self.after.to_dict(),
            "delta_integrated_lufs": self.delta_integrated_lufs,
            "delta_true_peak_dbtp": self.delta_true_peak_dbtp,
            "max_reduction_db_applied": self.max_reduction_db_applied,
            "mean_reduction_db": self.mean_reduction_db,
            "capped_fraction": self.capped_fraction,
            "reduction_curve_db": list(self.reduction_curve_db),
            "units": {
                "delta_integrated_lufs": "LU",
                "delta_true_peak_dbtp": "dB",
                "max_reduction_db_applied": "dB",
                "mean_reduction_db": "dB",
                "reduction_curve_db": "dB par tranche de 10 ms",
                "sample_rate_hz": "Hz",
            },
        }


def _preparer(params: Any, route: Any, cible_brute: Any, cle_brute: Any,
              sample_rate_hz: Any):
    if not isinstance(params, DuckingParams):
        raise MeterDuckingError("type_invalide", "params doit être un DuckingParams typé")
    if not isinstance(route, SidechainSource):
        raise MeterDuckingError("type_invalide", "route doit être un SidechainSource (asset_id)")
    fs = validate_sample_rate_hz(sample_rate_hz)
    cible = validate_channels(cible_brute, "target_channels")
    cle = validate_channels(cle_brute, "key_channels")
    if len(cible[0]) != len(cle[0]):
        raise MeterDuckingError(
            "longueurs_differentes",
            f"cible {len(cible[0])} échantillons != clé {len(cle[0])} (même fenêtre exigée)",
        )
    return fs, cible, cle


def _reductions(params: DuckingParams, cle: tuple, fs: int) -> tuple[list[float], float]:
    niveau = [max(abs(c[i]) for c in cle) for i in range(len(cle[0]))]
    env = envelope_follower(niveau, fs, params.attack_ms, params.release_ms)
    reductions: list[float] = []
    plafonnes = 0
    pente = 1.0 - 1.0 / params.ratio
    for e in env:
        if e <= 0.0:
            reductions.append(0.0)
            continue
        niveau_db = 20.0 * math.log10(e)
        # Détection du plafond avant application (rapportée, jamais silencieuse).
        depassement = niveau_db - params.threshold_dbfs
        brute = depassement * pente if depassement > 0 else 0.0
        if params.knee_db > 0 and -params.knee_db / 2 < depassement < params.knee_db / 2:
            brute = pente * (depassement + params.knee_db / 2) ** 2 / (2 * params.knee_db)
        if brute > params.max_reduction_db:
            plafonnes += 1
        reductions.append(gain_reduction_db(niveau_db, params))
    return reductions, plafonnes / len(env)


def preview_ducking(params: DuckingParams, route: SidechainSource,
                    target_channels: Sequence[Sequence[float]],
                    key_channels: Sequence[Sequence[float]],
                    sample_rate_hz: int) -> DuckingPreview:
    """Mesure avant/après sans livrer le signal traité (aperçu seul)."""
    fs, cible, cle = _preparer(params, route, target_channels, key_channels, sample_rate_hz)
    reductions, capped = _reductions(params, cle, fs)
    gains = [10.0 ** (-r / 20.0) for r in reductions]
    traite = tuple(tuple(v * gains[i] for i, v in enumerate(canal)) for canal in cible)
    avant, apres = measure(cible, fs), measure(traite, fs)
    tranche = max(1, int(round(0.010 * fs)))
    courbe = tuple(
        max(reductions[d:d + tranche]) for d in range(0, len(reductions), tranche)
    )
    return DuckingPreview(
        preview_id=_empreinte(params, route, fs, cible, cle),
        source_asset_id=route.source_asset_id,
        target_asset_id=route.target_asset_id,
        params=params,
        sample_rate_hz=fs,
        before=avant,
        after=apres,
        delta_integrated_lufs=(
            None if avant.integrated_lufs is None or apres.integrated_lufs is None
            else apres.integrated_lufs - avant.integrated_lufs
        ),
        delta_true_peak_dbtp=(
            None if avant.true_peak_dbtp is None or apres.true_peak_dbtp is None
            else apres.true_peak_dbtp - avant.true_peak_dbtp
        ),
        max_reduction_db_applied=max(reductions),
        mean_reduction_db=sum(reductions) / len(reductions),
        capped_fraction=capped,
        reduction_curve_db=courbe,
    )


def apply_ducking(preview: Any, params: DuckingParams, route: SidechainSource,
                  target_channels: Sequence[Sequence[float]],
                  key_channels: Sequence[Sequence[float]],
                  sample_rate_hz: int) -> tuple[tuple[float, ...], ...]:
    """Applique le ducking — uniquement avec l'aperçu mesuré correspondant."""
    if not isinstance(preview, DuckingPreview):
        raise MeterDuckingError(
            "apercu_manquant",
            "aperçu mesure avant/après obligatoire : appeler preview_ducking d'abord",
        )
    fs, cible, cle = _preparer(params, route, target_channels, key_channels, sample_rate_hz)
    # Recalcul complet : un aperçu forgé (bon id, statistiques mensongères
    # avant/après) est refusé, pas seulement un aperçu d'autres entrées.
    if preview_ducking(params, route, cible, cle, fs) != preview:
        raise MeterDuckingError(
            "apercu_incoherent",
            "l'aperçu ne correspond pas aux paramètres/asset_id/signaux présentés",
        )
    reductions, _ = _reductions(params, cle, fs)
    gains = [10.0 ** (-r / 20.0) for r in reductions]
    return tuple(tuple(v * gains[i] for i, v in enumerate(canal)) for canal in cible)
