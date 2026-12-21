"""Auto-editor silences : détection ffmpeg `silencedetect` en processus
séparé, proposition de coupes à approuver — jamais appliquée ici.

Confinement identique au moteur ffmpeg : asset_id opaque résolu dans un
registre sous assets_root (évasion refusée), aucun chemin/filtre libre,
aucun fichier écrit, la source n'est jamais modifiée. Le rapport JSON ne
contient aucun chemin, seulement l'asset_id et des timecodes (s + ms).
"""
import json
import math
import re
from pathlib import Path

from .._confinement import reject_nested_manifest
from .._proc import ProcError, run_bounded, validate_positive_finite
from .types import CutProposal, SilenceInterval, SilenceJob, SilenceReport

_EVENT = re.compile(r"silence_(start|end):\s*(-?[\d.]+)")
_EDGE_S = 0.05  # tolérance bord de fichier


class SilencesError(RuntimeError):
    pass


def parse_silencedetect(stderr: str, duration_s: float, min_silence_s: float):
    """Parse séquentiel silence_start/silence_end. Un silence qui court
    jusqu'à la fin n'a pas de silence_end : il se ferme à duration_s.
    Intervalles bornés [0, durée], triés, fusionnés si contigus."""
    if not math.isfinite(duration_s) or duration_s <= 0 \
            or not math.isfinite(min_silence_s) or min_silence_s < 0:
        raise SilencesError("non-finite duration/min_silence")
    raw, open_start = [], None
    for kind, value in _EVENT.findall(stderr or ""):
        t = max(0.0, min(float(value), duration_s))
        if kind == "start":
            if open_start is None:
                open_start = t
        elif open_start is not None:
            if t > open_start:
                raw.append((open_start, t))
            open_start = None
    if open_start is not None and duration_s > open_start:
        raw.append((open_start, duration_s))
    merged = []
    for start, end in sorted(raw):
        if merged and start <= merged[-1][1] + 0.001:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return [(s, e) for s, e in merged if e - s >= min_silence_s - 0.001]


def _position(start, end, duration_s):
    leading = start <= _EDGE_S
    trailing = end >= duration_s - _EDGE_S
    if leading and trailing:
        return "full"
    if leading:
        return "leading"
    if trailing:
        return "trailing"
    return "internal"


def build_proposals(asset_id, silences, duration_s, params):
    """Silences -> coupes proposées. Marge de respiration conservée côté
    parole ; aux bords du fichier on coupe dès 0 / jusqu'à la fin.
    Piste entièrement silencieuse : aucune coupe (tout couper = vide)."""
    proposals, warnings = [], []
    for sil in silences:
        if sil.position == "full":
            warnings.append("piste entièrement silencieuse : aucune coupe proposée")
            continue
        cut_start = 0.0 if sil.position == "leading" else sil.start_s + params.margin_s
        cut_end = duration_s if sil.position == "trailing" else sil.end_s - params.margin_s
        if cut_end - cut_start < max(params.min_cut_s, 0.001):
            warnings.append(
                f"silence {sil.start_s:.2f}–{sil.end_s:.2f} s trop court "
                "après marge : pas de coupe proposée")
            continue
        proposals.append(CutProposal(
            proposal_id=f"cut_{len(proposals) + 1:03d}", asset_id=asset_id,
            start_s=round(cut_start, 3), end_s=round(cut_end, 3),
            silence_start_s=sil.start_s, silence_end_s=sil.end_s,
            position=sil.position,
            reason_fr=(f"Silence de {sil.duration_s:.2f} s "
                       f"({sil.start_s:.2f}–{sil.end_s:.2f} s), "
                       f"marge de {params.margin_s:.2f} s conservée")))
    return proposals, warnings


def keep_segments(proposals, duration_s):
    """Complément des coupes proposées : ce qui resterait après approbation."""
    segments, cursor = [], 0.0
    for p in proposals:
        if p.start_s > cursor:
            segments.append((round(cursor, 3), round(p.start_s, 3)))
        cursor = max(cursor, p.end_s)
    if cursor < duration_s:
        segments.append((round(cursor, 3), round(duration_s, 3)))
    return [(a, b) for a, b in segments if b - a >= 0.001]


class SilencesEngine:
    def __init__(self, assets_root, registry, ffmpeg_bin="ffmpeg",
                 ffprobe_bin="ffprobe", timeout_s=1800):
        self.assets_root = Path(assets_root).resolve()
        self.registry = dict(registry)  # asset_id -> chemin relatif à assets_root
        self.ffmpeg_bin = ffmpeg_bin
        self.ffprobe_bin = ffprobe_bin
        self.timeout_s = validate_positive_finite("timeout_s", timeout_s)

    def _resolve_asset(self, asset_id: str) -> Path:
        rel = self.registry.get(asset_id)
        if not isinstance(rel, str) or not rel:
            raise SilencesError("unknown asset_id")
        path = (self.assets_root / rel).resolve()
        if not path.is_relative_to(self.assets_root):
            raise SilencesError("asset escapes assets_root")
        if not path.is_file():
            raise SilencesError("asset file missing")
        try:
            reject_nested_manifest(path)
        except ValueError as exc:
            raise SilencesError(str(exc)) from None
        return path

    def _run(self, args):
        try:
            return run_bounded(args, timeout_s=self.timeout_s)
        except (OSError, ProcError) as exc:
            raise SilencesError(
                f"{Path(args[0]).name} indisponible, timeout ou sortie "
                "trop grande") from exc

    def _probe(self, path: Path):
        proc = self._run([self.ffprobe_bin, "-v", "error",
                          "-protocol_whitelist", "file", "-show_format",
                          "-show_streams", "-of", "json", str(path)])
        if proc.returncode != 0:
            raise SilencesError("ffprobe n'a pas pu lire l'asset")
        try:
            data = json.loads(proc.stdout)
            duration = float(data["format"]["duration"])
        except (ValueError, KeyError, TypeError) as exc:
            raise SilencesError("ffprobe n'a pas pu lire l'asset") from exc
        has_audio = any(s.get("codec_type") == "audio"
                        for s in data.get("streams", []) if isinstance(s, dict))
        if not math.isfinite(duration) or duration <= 0:
            raise SilencesError("asset de durée nulle ou non finie")
        return duration, has_audio

    def run(self, job: SilenceJob) -> SilenceReport:
        """Détecte et propose. N'écrit rien, ne coupe rien : le rapport
        part en approbation (pending_approval, applied=false)."""
        if not isinstance(job, SilenceJob):
            raise SilencesError("job must be SilenceJob")
        src = self._resolve_asset(job.asset_id)
        duration, has_audio = self._probe(src)
        report = SilenceReport(
            asset_id=job.asset_id, duration_s=duration, params=job.params,
            keep_segments=[(0.0, round(duration, 3))],
            unverified=["écoute humaine des coupes proposées",
                        "silences musicaux/intentionnels non distingués"])
        if not has_audio:
            report.warnings.append("aucune piste audio : aucune coupe proposée")
            return report
        p = job.params
        proc = self._run([self.ffmpeg_bin, "-hide_banner", "-nostdin",
                          "-protocol_whitelist", "file", "-i", str(src),
                          "-map", "0:a:0", "-vn",
                          "-af", f"silencedetect=noise={p.noise_db:g}dB"
                                 f":d={p.min_silence_s:g}",
                          "-f", "null", "-"])
        if proc.returncode != 0:
            # Ne jamais recopier stderr : il contient le chemin source.
            raise SilencesError("ffmpeg silencedetect a échoué")
        intervals = parse_silencedetect(proc.stderr, duration, p.min_silence_s)
        report.silences = [SilenceInterval(round(s, 3), round(e, 3),
                                           _position(s, e, duration))
                           for s, e in intervals]
        report.proposals, warnings = build_proposals(
            job.asset_id, report.silences, duration, p)
        report.warnings.extend(warnings)
        report.keep_segments = keep_segments(report.proposals, duration)
        return report
