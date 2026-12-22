"""Budget mémoire du rendu, segments checkpointés, rapport d'échec.

Problème §8 (edit Gojo 2026-12-22) : premier rendu tué OOM à 57 %
(ffmpeg code -9, mémoire partagée saturée), sans reprise — tout
recommencer. Ce module fournit les pièces pures (sans FFmpeg) :

- estimation honnête du pic mémoire d'un rendu en une passe : toutes
  les entrées sont ouvertes en même temps, chaque décodeur + chaque
  chaîne de filtres + l'encodeur x264 gardent des frames en vol ;
- budget déduit de la RAM réellement disponible (MemAvailable) ou
  d'un plafond explicite, threads/buffers/lookahead réduits pour
  tenir dedans, taille de segment calculée pour que chaque segment
  tienne dans le budget ;
- avertissements *avant* rendu quand effets × clips dépassent le
  budget (mode segmenté, ou dépassement même à 1 clip) ;
- classification d'échec (OOM tué -9/137 jamais silencieux) avec
  cause + reprise proposée ;
- estimation de durée (intervalle, modèle déclaré non calibré).

Le checkpoint/reprise lui-même vit dans ``jobs_render`` (manifeste
JSON atomique dans ``exports/.checkpoints/<empreinte>/``).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "available_ram_bytes", "estimate_peak_bytes", "plan_render_budget",
    "estimate_seconds", "classify_ffmpeg_failure", "RenderBudgetPlan",
]

_MB = 1024 * 1024
# Base processus FFmpeg + bibliothèques + tampons d'E/S (mesurée
# grossièrement, déclarée comme hypothèse dans le rapport).
_BASE_BYTES = 64 * _MB  # calibré sur pic RSS mesuré (test §8 :
# 80 Mio à 1 clip/segment 270x480, 152 Mio en assemblage libass)
# Frames en vol par entrée ouverte (références décodeur + file).
_FRAMES_PER_INPUT = 6
# Frames en vol par chaîne de filtres d'un segment, hors effets.
_FRAMES_PER_SEGMENT = 4
# Surcoût frame par effet : blur/shake/zoom travaillent sur des
# surfaces plus grandes que la sortie.
_EFFECT_FRAME_WEIGHT = {
    "blur": 4, "shake": 4, "zoom": 4, "punch_zoom": 4, "rotation": 4,
    "whip": 5, "reframe_fill": 3, "velocity_curve": 2,
}
_DEFAULT_EFFECT_WEIGHT = 2


def available_ram_bytes() -> Optional[int]:
    """RAM réellement disponible (Linux MemAvailable), sinon None."""
    try:
        with open("/proc/meminfo", encoding="ascii") as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    try:
        pages = os.sysconf("SC_AVPHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        if pages > 0 and page_size > 0:
            return int(pages) * int(page_size)
    except (ValueError, OSError, AttributeError):
        pass
    return None


def _frame_bytes(width: int, height: int) -> int:
    # yuv420p : 1,5 octet/pixel.
    return int(width * height * 3 // 2)


def estimate_peak_bytes(*, width: int, height: int, open_inputs: int,
                        effect_kinds: Sequence[str], threads: int,
                        rc_lookahead: int,
                        audio_extras: int = 0) -> int:
    """Pic mémoire estimé d'une passe FFmpeg (modèle déclaré).

    Hypothèses : sources décodées à la taille de sortie (une source
    4K rendue en 1080p coûte plus au décodeur — l'estimation est un
    plancher, dit dans le rapport), x264 garde ~lookahead + threads
    frames (dont copies demi-résolution comptées à moitié).
    """
    frame = _frame_bytes(width, height)
    inputs = open_inputs * _FRAMES_PER_INPUT * frame
    chains = open_inputs * _FRAMES_PER_SEGMENT * frame
    effects = sum(_EFFECT_FRAME_WEIGHT.get(kind, _DEFAULT_EFFECT_WEIGHT)
                  for kind in effect_kinds) * frame
    encoder_frames = (rc_lookahead + 16 + 4 * max(1, threads)) * frame
    encoder = int(encoder_frames * 0.75)
    audio = (audio_extras + 1) * 4 * _MB
    return _BASE_BYTES + inputs + chains + effects + encoder + audio


@dataclass
class RenderBudgetPlan:
    budget_bytes: int
    ram_available_bytes: Optional[int]
    budget_source_fr: str
    threads: int
    decoder_threads: int
    filter_threads: int
    thread_queue_size: int
    max_muxing_queue_size: int
    rc_lookahead: int
    segment_clips: int
    segment_max_s: float
    segmented: bool
    estimated_single_pass_bytes: int
    estimated_segment_bytes: int
    over_budget_single_clip: bool
    warnings_fr: list[str] = field(default_factory=list)

    def public(self) -> dict[str, Any]:
        return {
            "budget_mb": round(self.budget_bytes / _MB, 1),
            "ram_available_mb": (
                round(self.ram_available_bytes / _MB, 1)
                if self.ram_available_bytes else None),
            "budget_source_fr": self.budget_source_fr,
            "threads": self.threads,
            "decoder_threads": self.decoder_threads,
            "filter_threads": self.filter_threads,
            "thread_queue_size": self.thread_queue_size,
            "max_muxing_queue_size": self.max_muxing_queue_size,
            "rc_lookahead": self.rc_lookahead,
            "segment_clips": self.segment_clips,
            "segment_max_s": self.segment_max_s,
            "mode": "segments_checkpoint" if self.segmented
                    else "passe_unique",
            "estimated_single_pass_mb": round(
                self.estimated_single_pass_bytes / _MB, 1),
            "estimated_segment_mb": round(
                self.estimated_segment_bytes / _MB, 1),
            "over_budget_single_clip": self.over_budget_single_clip,
            "assumptions_fr": [
                "modèle frames en vol (décodeurs + filtres + x264), "
                "sources supposées à la taille de sortie : plancher, "
                "pas une mesure",
                "budget = plafond explicite ou 50 % de la RAM "
                "disponible (borné 256 Mio..4 Gio)",
            ],
        }


def plan_render_budget(*, width: int, height: int, segment_count: int,
                       effect_kinds: Sequence[str],
                       audio_extras: int = 0,
                       memory_budget_mb: Optional[int] = None,
                       ram_available: Optional[int] = None,
                       cpu_count: Optional[int] = None,
                       tighten_level: int = 0) -> RenderBudgetPlan:
    """Budget + threads/buffers + taille de segment pour ce rendu.

    ``tighten_level`` > 0 : reprise après échec (OOM…) — budget et
    segments réduits à chaque tentative, jamais le même plan qui a
    déjà été tué.
    """
    warnings: list[str] = []
    ram = ram_available if ram_available is not None \
        else available_ram_bytes()
    if memory_budget_mb:
        budget = int(memory_budget_mb) * _MB
        source = f"plafond explicite memory_budget_mb={memory_budget_mb}"
    elif ram:
        budget = max(256 * _MB, min(4 * 1024 * _MB, ram // 2))
        source = "50 % de la RAM disponible (MemAvailable)"
    else:
        budget = 1024 * _MB
        source = "RAM non mesurable : hypothèse 1 Gio déclarée"
        warnings.append(
            "RAM disponible non mesurable sur cette plateforme : "
            "budget hypothétique de 1 Gio, estimation à prendre "
            "avec prudence.")
    if tighten_level > 0:
        budget = max(64 * _MB, budget >> min(tighten_level, 3))
        source += (f" ; resserré ×{1 << min(tighten_level, 3)} "
                   "après échec précédent (reprise)")

    cpus = cpu_count or os.cpu_count() or 2
    effects_per_segment = (len(effect_kinds) / segment_count
                           if segment_count else 0.0)
    avg_effect_weight = (
        sum(_EFFECT_FRAME_WEIGHT.get(k, _DEFAULT_EFFECT_WEIGHT)
            for k in effect_kinds) / len(effect_kinds)
        if effect_kinds else 0.0)

    def estimate(inputs: int, threads: int, lookahead: int) -> int:
        kinds = ["blur"] * int(round(
            inputs * effects_per_segment * avg_effect_weight
            / _EFFECT_FRAME_WEIGHT["blur"])) if effect_kinds else []
        return estimate_peak_bytes(
            width=width, height=height, open_inputs=inputs,
            effect_kinds=kinds, threads=threads,
            rc_lookahead=lookahead, audio_extras=audio_extras)

    # Threads/lookahead : les plus grands qui laissent la place aux
    # segments dans le budget (encodeur ≤ ~45 % du budget).
    threads, lookahead = max(1, min(cpus, 8)), 40
    while threads > 1 and estimate(1, threads, lookahead) > budget:
        threads -= 1
    while lookahead > 10 and estimate(1, threads, lookahead) > budget:
        lookahead -= 10
    if tighten_level > 0:
        threads = max(1, threads >> min(tighten_level, 2))
        lookahead = max(10, lookahead >> min(tighten_level, 2))

    # Plus grand nombre de segments ouverts tenant dans le budget.
    segment_clips = 1
    while segment_clips < segment_count and estimate(
            segment_clips + 1, threads, lookahead) <= budget:
        segment_clips += 1
    if tighten_level > 0:
        segment_clips = max(1, segment_clips >> min(tighten_level, 2))

    est_single = estimate(segment_count, threads, lookahead)
    est_segment = estimate(min(segment_clips, segment_count),
                           threads, lookahead)
    over_single_clip = estimate(1, 1, 10) > budget
    segmented = segment_count > segment_clips or tighten_level > 0

    if est_single > budget:
        warnings.append(
            f"Avertissement budget mémoire avant rendu : passe "
            f"unique estimée à {est_single / _MB:.0f} Mio "
            f"({segment_count} segments × effets) pour un budget "
            f"de {budget / _MB:.0f} Mio — rendu par segments de "
            f"{segment_clips} clip(s) max avec checkpoint/reprise "
            f"(pic estimé {est_segment / _MB:.0f} Mio/segment), "
            f"threads={threads}, rc-lookahead={lookahead}.")
    elif segmented:
        warnings.append(
            f"Reprise après échec : rendu par segments de "
            f"{segment_clips} clip(s) max avec checkpoint, budget "
            f"resserré à {budget / _MB:.0f} Mio, threads={threads}.")
    if over_single_clip:
        warnings.append(
            f"Attention : même un seul clip {width}×{height} avec "
            f"ses effets est estimé au-delà du budget "
            f"({estimate(1, 1, 10) / _MB:.0f} Mio > "
            f"{budget / _MB:.0f} Mio) : threads=1, segments d'1 "
            "clip, risque OOM réel — réduire la résolution, les "
            "effets, ou augmenter memory_budget_mb.")
        threads, lookahead, segment_clips = 1, 10, 1
        segmented = segment_count > 1

    tight = budget < 512 * _MB
    return RenderBudgetPlan(
        budget_bytes=budget, ram_available_bytes=ram,
        budget_source_fr=source, threads=threads,
        decoder_threads=1 if segmented or segment_count > 4 else threads,
        filter_threads=threads,
        thread_queue_size=64 if tight else 512,
        max_muxing_queue_size=256 if tight else 1024,
        rc_lookahead=lookahead, segment_clips=segment_clips,
        segment_max_s=20.0, segmented=segmented,
        estimated_single_pass_bytes=est_single,
        estimated_segment_bytes=est_segment,
        over_budget_single_clip=over_single_clip,
        warnings_fr=warnings)


def estimate_seconds(*, width: int, height: int, fps: float,
                     duration_s: float, effect_count: int,
                     segment_count: int, threads: int) -> dict[str, Any]:
    """Estimation de durée honnête : intervalle, modèle non calibré."""
    megapixel_frames = width * height / 1e6 * fps * duration_s
    # Débit x264 medium + filtres, en Mpx-images/s par thread utile.
    effect_factor = 1.0 + min(2.0, effect_count
                              / max(1, segment_count) * 0.35)
    fast = 14.0 * max(1, threads) ** 0.7 / effect_factor
    slow = 4.0 * max(1, threads) ** 0.7 / effect_factor
    return {
        "estimated_seconds_min": round(megapixel_frames / fast, 1),
        "estimated_seconds_max": round(megapixel_frames / slow, 1),
        "calibrated": False,
        "assumptions_fr": [
            "modèle megapixels-images/s × threads, pénalité effets "
            "moyenne ; non calibré sur l'appareil, intervalle large",
            "décodage source, disque et charge des autres processus "
            "non modélisés (cause de l'OOM §8 : mémoire partagée)",
        ],
    }


def classify_ffmpeg_failure(returncode: int) -> dict[str, Any]:
    """Cause d'échec FFmpeg + reprise proposée. Jamais silencieux."""
    if returncode in (-9, 137):
        return {
            "cause": "oom_killed",
            "cause_fr": (
                "FFmpeg tué par le système (code -9/137, SIGKILL) : "
                "mémoire épuisée (OOM) ou kill externe — le rendu "
                "n'a pas échoué de lui-même."),
            "resume_fr": (
                "Relancer le même rendu (mêmes paramètres) : les "
                "segments checkpointés sont réutilisés, le budget "
                "mémoire est resserré et les segments réduits "
                "automatiquement. Fermer les autres processus "
                "gourmands ou baisser memory_budget_mb aide aussi."),
        }
    if returncode in (-11, 139):
        return {
            "cause": "ffmpeg_crash",
            "cause_fr": "FFmpeg a crashé (SIGSEGV, code -11/139).",
            "resume_fr": (
                "Relancer le même rendu : reprise sur les segments "
                "checkpointés, budget resserré. Si le crash se "
                "répète au même segment, l'effet/source de ce "
                "segment est suspect."),
        }
    if returncode < 0:
        return {
            "cause": "killed_signal",
            "cause_fr": f"FFmpeg tué par le signal {-returncode} "
                        f"(code {returncode}).",
            "resume_fr": (
                "Relancer le même rendu : reprise sur les segments "
                "checkpointés, budget resserré."),
        }
    return {
        "cause": "ffmpeg_error",
        "cause_fr": f"FFmpeg a échoué (code {returncode}).",
        "resume_fr": (
            "Corriger la cause puis relancer le même rendu : les "
            "segments checkpointés valides sont réutilisés."),
    }
