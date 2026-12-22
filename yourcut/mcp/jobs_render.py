"""Rendu vidéo + export d'échange branchés au serveur MCP local.

Zone jobs/render/export : ce module est le moteur derrière
``yourcut.render_create`` (job persistant kind ``render``, approbation
renforcée vérifiée par le serveur avant ``start_approved``) et
``yourcut.export_interchange`` (synchrone, même approbation).

Principes, alignés sur le reste du noyau :

- aucun chemin, filtre ou argument libre du client : ids de projet/
  timeline/preset du catalogue fermé, CRF borné optionnel, dimensions
  bornées. Les assets sont résolus dans le bundle (confinement,
  symlink refusé, SHA-256 vérifié quand le bundle le déclare) ;
- timeline rendue telle quelle : clips vidéo séquentiels (trous =
  noir+silence), audio embarqué + pistes audio mixées, gain, vitesse,
  effets du catalogue (fade/blur/zoom/color), sous-titres incrustés
  si le preset le demande + sidecar SRT. Transitions du bundle
  (section ``transitions``) rendues en xfade FFmpeg, fenêtre centrée
  sur le cut, durée de timeline préservée (handles = première/
  dernière frame clonées, fondu audio symétrique) ; types non
  rendables (``dip_to_color`` sans couleur modélisée, kind inconnu,
  clips non adjacents…) = coupe franche + warning explicite et
  entrée ``transitions.refused`` dans le résultat, jamais silencieux.
  Ce qui n'est pas modélisé (superposition vidéo) est refusé ;
- qualité : CRF recommandé par preset/résolution (table ci-dessous,
  rationale renvoyée), plafond débit VBV du preset, loudnorm
  **deux passes** (mesure sur le mix PCM intermédiaire, puis
  normalisation linéaire au mux, vidéo copiée sans ré-encodage) ;
- QA après rendu, toujours : ffprobe (dimensions/fps/codecs),
  décodage complet, loudness LUFS/true peak mesurés, débit réel
  global/vidéo/audio contre le plafond, noir/silence, hash du
  fichier, images début/milieu/fin (hash), aperçu avant/après
  (``yourcut.mcp.previews``) sauf refus explicite. Rapport stocké
  dans ``previews/qa/<render_id>.json`` (relu par ``qa_report``) ;
- publication atomique dans ``<bundle>/exports/`` seulement après
  QA structurelle ; annulation/échec = aucun artefact partiel.
  Les résultats publics ne contiennent ni chemin ni URL : ids
  opaques + hash + métadonnées.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import time
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from yourcut.export.interchange import InterchangeError, export_interchange
from yourcut.export.presets import get_preset as _delivery_preset
from yourcut.mcp.jobs import JobCancelled, JobError
from yourcut.mcp.keyframe_render import (KeyframeRenderError,
                                         keyframe_filters,
                                         parse_effect_keyframes)
from yourcut.mcp.previews import PreviewError, Previews
from yourcut.mcp.title_render import (TitleRenderError,
                                      build_titles_ass,
                                      check_titles_within,
                                      parse_bundle_texts)

__all__ = [
    "RENDER_PRESET_IDS", "recommended_crf", "validate_render_params",
    "validate_export_params", "RenderEngine", "register_render_job",
]

TICKS_PER_SECOND = 254_016_000_000
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_MAX_CLIPS = 500
_MAX_DURATION_S = 7200.0
_MAX_OUTPUT_BYTES = 8 * 1024**3
_EFFECT_KINDS = ("fade_in", "fade_out", "blur", "zoom", "color",
                 "shake", "punch_zoom", "rotation", "velocity_curve",
                 "flash", "whip", "reframe_fill", "text_center")

# Transitions du modèle (core TRANSITION_KINDS) -> xfade FFmpeg.
# ``cut`` = coupe franche voulue (rendue telle quelle). ``dip_to_color``
# n'a aucun paramètre couleur dans le bundle : refusé honnêtement
# (warning + coupe franche), jamais remplacé par un noir inventé.
# wipe/slide : direction du modèle accolée au nom xfade
# (wipeleft = le nouveau clip est révélé depuis la droite).
_XFADE_BY_KIND = {
    "crossfade": "fade",
    "fade_to_black": "fadeblack",
    "fade_to_white": "fadewhite",
    "zoom": "zoomin",
}
_TRANSITION_DIRECTIONS = ("left", "right", "up", "down")

# Presets de livraison rendables ici (catalogue fermé yourcut.export).
# Alias FFmpeg historiques acceptés et mappés sur le preset de livraison.
_PRESET_ALIASES = {
    "shorts-1080x1920": "yourcut-shorts",
    "youtube-1080p": "yourcut-youtube-1080p",
    "youtube-4k": "yourcut-youtube-4k",
    "proxy-540p": "yourcut-apercu-rapide",
}
RENDER_PRESET_IDS = (
    "yourcut-youtube-1080p", "yourcut-youtube-4k", "yourcut-shorts",
    "yourcut-tiktok", "yourcut-reels", "yourcut-master-prores",
    "yourcut-apercu-rapide", *_PRESET_ALIASES,
)


def _err(code: str, message: str) -> JobError:
    return JobError(code, message)


def recommended_crf(preset_id: str, width: int, height: int,
                    fps: Fraction) -> tuple[Optional[int], str]:
    """CRF x264 recommandé : qualité visuellement quasi sans perte
    pour la livraison, plus léger pour l'aperçu. Le plafond VBV du
    preset borne le débit dans tous les cas."""
    preset = _delivery_preset(_PRESET_ALIASES.get(preset_id, preset_id))
    if preset.video_codec != "h264":
        return None, (f"Preset {preset.id} en {preset.video_codec} : "
                      "pas de CRF (codec intra), qualité du preset.")
    pixels = width * height
    if preset.id == "yourcut-apercu-rapide":
        crf, why = 23, "aperçu rapide : CRF 23, fichier léger"
    elif pixels >= 3840 * 2160:
        crf, why = 20, "4K : CRF 20 (plus de pixels, même qualité perçue)"
    elif pixels >= 1920 * 1080 or pixels >= 1080 * 1920:
        crf, why = 18, "1080p/vertical HD : CRF 18, quasi sans perte"
    elif pixels >= 1280 * 720:
        crf, why = 19, "720p : CRF 19"
    else:
        crf, why = 21, "petite résolution : CRF 21"
    if fps > 30 and preset.id != "yourcut-apercu-rapide":
        why += f" ; fps {float(fps):g} conservé de la séquence"
    return crf, why + f" ; plafond débit {preset.video_bitrate_mbps} Mb/s."


# --------------------------------------------------------------------------
# Validation des paramètres (job kind + outils serveur)
# --------------------------------------------------------------------------

def _check_id(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise _err("invalid_argument", f"{name} : identifiant attendu")
    return value


def validate_render_params(params: Mapping[str, Any]) -> dict[str, Any]:
    allowed = {"project_id", "preset_id", "timeline_id", "width",
               "height", "fps_num", "fps_den", "crf",
               "include_before_after", "expected_revision"}
    unknown = sorted(set(params) - allowed)
    if unknown:
        raise _err("invalid_argument",
                   "params render non autorisés : " + ", ".join(unknown))
    clean: dict[str, Any] = {
        "project_id": _check_id(params.get("project_id"), "project_id"),
        "preset_id": _check_id(params.get("preset_id"), "preset_id"),
    }
    if clean["preset_id"] not in RENDER_PRESET_IDS:
        raise _err("invalid_argument",
                   f"preset_id inconnu : {clean['preset_id']} (catalogue "
                   f"fermé : {', '.join(RENDER_PRESET_IDS)})")
    if params.get("timeline_id") is not None:
        clean["timeline_id"] = _check_id(params["timeline_id"],
                                         "timeline_id")
    for key in ("width", "height"):
        if params.get(key) is not None:
            value = params[key]
            if isinstance(value, bool) or not isinstance(value, int) \
                    or not 16 <= value <= 7680 or value % 2:
                raise _err("invalid_argument",
                           f"{key} : entier pair entre 16 et 7680")
            clean[key] = value
    if ("width" in clean) != ("height" in clean):
        raise _err("invalid_argument", "width et height vont ensemble")
    for key in ("fps_num", "fps_den"):
        if params.get(key) is not None:
            value = params[key]
            if isinstance(value, bool) or not isinstance(value, int) \
                    or not 1 <= value <= 1000:
                raise _err("invalid_argument",
                           f"{key} : entier entre 1 et 1000")
            clean[key] = value
    if ("fps_num" in clean) != ("fps_den" in clean):
        raise _err("invalid_argument", "fps_num et fps_den vont ensemble")
    if params.get("crf") is not None:
        value = params["crf"]
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 12 <= value <= 32:
            raise _err("invalid_argument",
                       "crf : entier entre 12 et 32 (défaut : CRF "
                       "recommandé du preset)")
        clean["crf"] = value
    include = params.get("include_before_after", True)
    if not isinstance(include, bool):
        raise _err("invalid_argument",
                   "include_before_after : booléen attendu")
    clean["include_before_after"] = include
    revision = params.get("expected_revision")
    if isinstance(revision, bool) or not isinstance(revision, int) \
            or revision < 0:
        raise _err("invalid_argument",
                   "expected_revision : entier >= 0 requis")
    clean["expected_revision"] = revision
    return clean


def validate_export_params(params: Mapping[str, Any]) -> dict[str, Any]:
    allowed = {"project_id", "format", "timeline_id",
               "expected_revision"}
    unknown = sorted(set(params) - allowed)
    if unknown:
        raise _err("invalid_argument",
                   "params export non autorisés : " + ", ".join(unknown))
    fmt = params.get("format")
    if fmt not in ("otio", "edl", "fcpxml", "srt", "vtt"):
        raise _err("invalid_argument",
                   "format : otio|edl|fcpxml|srt|vtt attendu")
    clean: dict[str, Any] = {
        "project_id": _check_id(params.get("project_id"), "project_id"),
        "format": fmt,
    }
    if params.get("timeline_id") is not None:
        clean["timeline_id"] = _check_id(params["timeline_id"],
                                         "timeline_id")
    revision = params.get("expected_revision")
    if isinstance(revision, bool) or not isinstance(revision, int) \
            or revision < 0:
        raise _err("invalid_argument",
                   "expected_revision : entier >= 0 requis")
    clean["expected_revision"] = revision
    return clean


# --------------------------------------------------------------------------
# Bundle / timeline
# --------------------------------------------------------------------------

def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class RenderEngine:
    """Moteur local : racine de bundles + binaires FFmpeg du système."""

    def __init__(self, root: str | Path, *, ffmpeg: str = "ffmpeg",
                 ffprobe: str = "ffprobe") -> None:
        self.root = Path(root)
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe

    # -- découverte ---------------------------------------------------------

    def _find_bundle(self, project_id: str) -> tuple[Path, dict]:
        candidates: list[Path] = []
        if (self.root / "yourcut.json").is_file():
            candidates = [self.root]
        elif self.root.is_dir():
            candidates = [
                child for child in sorted(self.root.iterdir(),
                                          key=lambda p: p.name)
                if child.is_dir() and not child.is_symlink()
                and (child / "yourcut.json").is_file()]
        for bundle_dir in candidates:
            try:
                doc = json.loads((bundle_dir / "yourcut.json")
                                 .read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(doc, dict) \
                    and doc.get("format") == "yourcut.project" \
                    and doc.get("project_id") == project_id:
                return bundle_dir, doc
        raise _err("project_not_found",
                   f"Projet introuvable : {project_id}.")

    @staticmethod
    def _check_revision(doc: Mapping, expected: int) -> None:
        if doc.get("revision") != expected:
            raise _err(
                "revision_conflict",
                f"Révision du bundle {doc.get('revision')} != "
                f"expected_revision {expected} : relire le projet, "
                "rien rendu/exporté.")

    @staticmethod
    def _timeline(doc: Mapping,
                  timeline_id: Optional[str]) -> dict:
        timelines = [t for t in doc.get("timelines") or []
                     if isinstance(t, dict)]
        if not timelines:
            raise _err("timeline_not_found",
                       "Aucune timeline dans le projet.")
        if timeline_id:
            for timeline in timelines:
                if timeline.get("id") == timeline_id:
                    return timeline
            raise _err("timeline_not_found",
                       f"Timeline introuvable : {timeline_id}.")
        return timelines[0]

    @staticmethod
    def _clips(timeline: Mapping) -> list[dict]:
        clips = []
        for raw in timeline.get("clips") or []:
            if not isinstance(raw, dict):
                continue
            clip = dict(raw)
            clip["track"] = clip.get("track") or clip.get("track_id")
            clip["asset"] = clip.get("asset") or clip.get("asset_id")
            clips.append(clip)
        if not clips:
            raise _err("render_not_available",
                       "Timeline vide : aucun clip à rendre/exporter.")
        if len(clips) > _MAX_CLIPS:
            raise _err("render_not_available",
                       f"Trop de clips ({len(clips)} > {_MAX_CLIPS}).")
        for clip in clips:
            for field in ("start_ticks", "duration_ticks"):
                value = clip.get(field)
                if isinstance(value, bool) or not isinstance(value, int) \
                        or value < 0 or (field == "duration_ticks"
                                         and value == 0):
                    raise _err("invalid_bundle",
                               f"Clip {clip.get('id')} : {field} "
                               "entier de ticks invalide.")
            clip.setdefault("source_in_ticks", 0)
            if not isinstance(clip.get("track"), str) \
                    or not clip["track"]:
                raise _err("invalid_bundle",
                           f"Clip {clip.get('id')} : piste manquante.")
        return clips

    @staticmethod
    def _cues(doc: Mapping) -> tuple[list[dict], list[str]]:
        """Cues fusionnées triées + avertissements (jamais de perte muette)."""
        warnings: list[str] = []
        tracks = [t for t in doc.get("captions") or []
                  if isinstance(t, dict) and t.get("cues")]
        if len(tracks) > 1:
            warnings.append(
                f"{len(tracks)} pistes de sous-titres fusionnées en "
                "une pour le rendu/export (chevauchements possibles).")
        cues = []
        for track in tracks:
            for cue in track.get("cues") or []:
                if not isinstance(cue, dict) \
                        or not isinstance(cue.get("text"), str):
                    continue
                start, end = cue.get("start_ticks"), cue.get("end_ticks")
                if not isinstance(start, int) or not isinstance(end, int) \
                        or not 0 <= start < end:
                    warnings.append(
                        f"Cue {cue.get('id')} ignorée : bornes invalides.")
                    continue
                cues.append({"id": cue.get("id"),
                             "start_s": start / TICKS_PER_SECOND,
                             "end_s": end / TICKS_PER_SECOND,
                             "text": cue["text"]})
        cues.sort(key=lambda c: (c["start_s"], c["end_s"]))
        return cues, warnings

    def _asset_file(self, bundle_dir: Path, doc: Mapping,
                    asset_id: Any) -> tuple[dict, Path]:
        assets = {a.get("id"): a for a in doc.get("assets") or []
                  if isinstance(a, dict)}
        asset = assets.get(asset_id)
        if asset is None:
            raise _err("asset_not_found",
                       f"Asset introuvable dans le bundle : {asset_id}.")
        base = bundle_dir.resolve()
        for relative in asset.get("paths") or []:
            if not isinstance(relative, str) or not relative \
                    or "\\" in relative or relative.startswith("/") \
                    or any(part in ("", ".", "..")
                           for part in relative.split("/")):
                continue
            target = (bundle_dir / relative)
            if target.is_symlink() or not target.is_file():
                continue
            resolved = target.resolve()
            if not resolved.is_relative_to(base):
                raise _err("asset_offline",
                           f"Asset {asset_id} hors bundle (lien "
                           "symbolique) : refusé.")
            declared = asset.get("sha256")
            if isinstance(declared, str) and declared:
                actual = _sha256_file(resolved)
                if actual != declared.removeprefix("sha256:"):
                    raise _err(
                        "asset_hash_mismatch",
                        f"Asset {asset_id} : SHA-256 différent du "
                        "bundle, rendu refusé plutôt que média "
                        "substitué.")
            return asset, resolved
        raise _err("asset_offline",
                   f"Asset {asset_id} hors ligne dans le bundle "
                   "(aucun fichier confiné trouvé).")

    # -- processus FFmpeg borné, annulable, progression ----------------------

    def _probe(self, path: Path) -> dict:
        proc = self._run_simple(self.ffprobe, [
            "-v", "error", "-protocol_whitelist", "file",
            "-show_entries",
            "stream=codec_type,codec_name,width,height,avg_frame_rate,"
            "sample_rate,channels,bit_rate",
            "-show_entries", "format=duration,size,bit_rate",
            "-of", "json", str(path)])
        try:
            return json.loads(proc.stdout.decode("utf-8", "replace"))
        except ValueError:
            raise _err("render_failed",
                       "ffprobe n'a pas pu lire un média du bundle.") \
                from None

    def _run_simple(self, binary: str, args: list[str],
                    timeout: int = 600) -> subprocess.CompletedProcess:
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
        try:
            proc = subprocess.run(
                [binary, *args], stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=timeout, env=env, check=False)
        except FileNotFoundError:
            raise _err("render_not_available",
                       f"Binaire introuvable : {binary} (FFmpeg requis "
                       "pour le rendu local).") from None
        except subprocess.TimeoutExpired:
            raise _err("render_failed",
                       f"Timeout {binary} après {timeout}s.") from None
        if len(proc.stdout) + len(proc.stderr) > 8 * 1024 * 1024:
            raise _err("render_failed",
                       "Sortie FFmpeg au-delà du plafond.")
        return proc

    def _run_ffmpeg(self, args: list[str], *, work: Path,
                    duration_s: float, timeout: float,
                    cancelled: Callable[[], bool],
                    on_progress: Callable[[float], None],
                    watch: tuple[Path, ...] = ()) -> None:
        """FFmpeg avec -progress fichier, annulation coopérative réelle
        (SIGTERM du groupe), timeout, stderr borné, taille surveillée."""
        progress_file = work / "progress.txt"
        stderr_file = work / "ffmpeg.stderr"
        full = [self.ffmpeg, "-hide_banner", "-nostdin", "-y",
                "-nostats", "-progress", str(progress_file), *args]
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
        try:
            with open(stderr_file, "wb") as stderr_handle:
                proc = subprocess.Popen(
                    full, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=stderr_handle,
                    env=env, cwd=str(work), start_new_session=True)
        except FileNotFoundError:
            raise _err("render_not_available",
                       "FFmpeg introuvable : rendu local impossible.") \
                from None
        deadline = time.monotonic() + timeout
        last = -1.0
        try:
            while proc.poll() is None:
                if cancelled():
                    self._kill(proc)
                    raise JobCancelled()
                if time.monotonic() > deadline:
                    self._kill(proc)
                    raise _err("render_failed",
                               f"Rendu interrompu : timeout "
                               f"{int(timeout)}s dépassé.")
                if stderr_file.exists() \
                        and stderr_file.stat().st_size > 8 * 1024 * 1024:
                    self._kill(proc)
                    raise _err("render_failed",
                               "Journal FFmpeg au-delà du plafond.")
                for watched in watch:
                    if watched.exists() and watched.stat().st_size \
                            > _MAX_OUTPUT_BYTES:
                        self._kill(proc)
                        raise _err("render_failed",
                                   "Sortie au-delà du plafond de taille.")
                fraction = self._progress_fraction(progress_file,
                                                   duration_s)
                if fraction is not None and fraction - last >= 0.01:
                    last = fraction
                    on_progress(fraction)
                time.sleep(0.1)
        finally:
            if proc.poll() is None:
                self._kill(proc)
        if proc.returncode != 0:
            tail = ""
            try:
                tail = stderr_file.read_text(
                    encoding="utf-8", errors="replace")[-400:]
            except OSError:
                pass
            # Le tail peut contenir des chemins du bundle : ne jamais
            # le renvoyer au client, seulement le code de sortie.
            del tail
            raise _err("render_failed",
                       f"FFmpeg a échoué (code {proc.returncode}) ; "
                       "aucun artefact publié.")

    @staticmethod
    def _kill(proc: subprocess.Popen) -> None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                proc.kill()
            proc.wait(timeout=5)

    @staticmethod
    def _progress_fraction(path: Path,
                           duration_s: float) -> Optional[float]:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
        values = re.findall(r"out_time_ms=(\d+)", text)
        if not values or duration_s <= 0:
            return None
        return min(1.0, int(values[-1]) / 1_000_000 / duration_s)

    # -- rendu ---------------------------------------------------------------

    def render(self, ctx: Any, params: Mapping[str, Any]) -> dict:
        clean = validate_render_params(params)
        bundle_dir, doc = self._find_bundle(clean["project_id"])
        self._check_revision(doc, clean["expected_revision"])
        preset = _delivery_preset(
            _PRESET_ALIASES.get(clean["preset_id"], clean["preset_id"]))
        timeline = self._timeline(doc, clean.get("timeline_id"))
        clips = self._clips(timeline)
        settings = doc.get("settings") or {}
        width, height = self._dimensions(clean, preset, settings)
        fps = self._fps(clean, settings)
        crf_recommended, crf_rationale = recommended_crf(
            clean["preset_id"], width, height, fps)
        crf_used = clean.get("crf", crf_recommended)
        if preset.video_codec != "h264":
            crf_used = None
        cues, warnings = self._cues(doc)
        # Titres du bundle : rendus (ASS translucide) ou refusés,
        # jamais perdus en silence (voir title_render).
        try:
            titles = parse_bundle_texts(doc, TICKS_PER_SECOND)
        except TitleRenderError as exc:
            raise _err(exc.code, exc.message) from None
        plan = self._plan_segments(bundle_dir, doc, clips, warnings)
        duration_s = plan["duration_s"]
        try:
            warnings.extend(check_titles_within(titles, duration_s))
            titles_ass = (build_titles_ass(titles, width, height)
                          if titles else None)
        except TitleRenderError as exc:
            raise _err(exc.code, exc.message) from None
        render_id = "render_" + ctx.job_id.removeprefix("job_")
        exports_dir = bundle_dir / "exports"
        exports_dir.mkdir(parents=True, exist_ok=True)
        work = exports_dir / f".tmp-{render_id}"
        if work.exists():
            shutil.rmtree(work)
        work.mkdir(parents=True)
        final = exports_dir / f"{render_id}.{preset.container}"
        published = False
        try:
            ctx.progress(0.03, "Préparation de la timeline…")
            burn = bool(cues) and preset.subtitles == "burned_optional"
            if burn:
                (work / "captions.srt").write_text(
                    _srt_content(cues), encoding="utf-8")
            if titles_ass:
                (work / "titles.ass").write_text(
                    titles_ass, encoding="utf-8")
            video_tmp, audio_tmp = self._render_pass1(
                ctx, plan, preset, width, height, fps, crf_used,
                burn, work, duration_s, warnings,
                titles=bool(titles_ass))
            ctx.progress(0.78, "Mesure loudness du mix…")
            loudnorm_filter, loud_warnings = self._loudnorm_filter(
                preset, audio_tmp)
            warnings.extend(loud_warnings)
            ctx.progress(0.84, "Mux final + normalisation…")
            muxed = work / f"final.{preset.container}"
            self._mux(ctx, preset, video_tmp, audio_tmp,
                      loudnorm_filter, muxed, work, duration_s)
            ctx.progress(0.92, "QA du rendu (loudness, débit, décodage)…")
            qa = self._qa(muxed, preset, width, height, fps,
                          duration_s, work)
            if qa["structural_fail"]:
                raise _err("render_failed",
                           "QA structurelle en échec (dimensions/codec/"
                           "décodage) : aucun artefact publié. "
                           + "; ".join(qa["structural_fail"]))
            before_after = None
            if clean["include_before_after"]:
                ctx.progress(0.96, "Aperçu avant/après…")
                before_after = self._before_after(
                    bundle_dir, plan, muxed, width, warnings)
            # Publication atomique seulement après QA structurelle.
            os.replace(muxed, final)
            published = True
            artifact = {
                "artifact_id": render_id,
                "render_id": render_id,
                "container": preset.container,
                "sha256": "sha256:" + _sha256_file(final),
                "bytes": final.stat().st_size,
                "width": width, "height": height,
                "fps": {"num": fps.numerator, "den": fps.denominator},
                "duration_s": qa["probe"]["duration_s"],
                "video_codec": qa["probe"]["video_codec"],
                "audio_codec": qa["probe"]["audio_codec"],
            }
            sidecar = None
            if cues and preset.subtitles != "none":
                sidecar_path = exports_dir / f"{render_id}.srt"
                _atomic_write(sidecar_path,
                              _srt_content(cues).encode("utf-8"))
                sidecar = {
                    "artifact_id": render_id + "_captions",
                    "format": "srt", "cue_count": len(cues),
                    "sha256": "sha256:" + _sha256_file(sidecar_path),
                    "bytes": sidecar_path.stat().st_size,
                    "burned_in": burn,
                }
            result = {
                "project_id": clean["project_id"],
                "timeline_id": timeline.get("id"),
                "revision": doc.get("revision"),
                "preset_id": preset.id,
                "preset_requested": clean["preset_id"],
                "crf_recommended": crf_recommended,
                "crf_used": crf_used,
                "crf_rationale_fr": crf_rationale,
                "artifact": artifact,
                "captions_sidecar": sidecar,
                "titles": {
                    "count": len(titles),
                    "rendered": bool(titles),
                    "positions": sorted({t.position
                                         for t in titles}),
                    "style_fr": "centre translucide (texte 82 %, "
                                "cartouche verre royal 45 %, fondu + "
                                "tracking) ; aucun style libre",
                },
                "transitions": {
                    "count": len(plan.get("transitions") or []),
                    "rendered": sum(
                        1 for item in plan.get("transitions") or []
                        if item["rendered"]),
                    "refused": [item for item
                                in plan.get("transitions") or []
                                if not item["rendered"]],
                    "items": plan.get("transitions") or [],
                    "semantics_fr": "xfade FFmpeg, fenêtre centrée "
                                    "sur le cut, durée de timeline "
                                    "préservée, handles = frames "
                                    "clonées, fondu audio symétrique",
                },
                "qa": {key: qa[key] for key in
                       ("status", "checks", "loudness", "bitrate",
                        "probe", "frames", "file_sha256")},
                "before_after": before_after,
                "warnings": warnings,
                "unverified": [
                    "Visionnage complet de la vidéo rendue",
                    "Rendu sur l'appareil réel de Nlox",
                    "Qualité visuelle comparée (pas de VMAF)",
                    "Superpositions hors modèle refusées ; "
                    "transitions refusées listées dans "
                    "transitions.refused + warnings, coupe franche "
                    "rendue à la place",
                ],
            }
            self._write_metadata(bundle_dir, render_id, result, final)
            ctx.progress(0.99, "Rendu publié dans le bundle.")
            return result
        except BaseException:
            if published:
                # Annulation après publication : retirer l'artefact,
                # aucun résultat partiel ne doit survivre.
                final.unlink(missing_ok=True)
                (exports_dir / f"{render_id}.srt").unlink(missing_ok=True)
                (exports_dir / f"{render_id}.json").unlink(missing_ok=True)
            raise
        finally:
            shutil.rmtree(work, ignore_errors=True)

    @staticmethod
    def _dimensions(clean, preset, settings) -> tuple[int, int]:
        if "width" in clean:
            return clean["width"], clean["height"]
        if preset.width and preset.height:
            return preset.width, preset.height
        base_w = settings.get("width") or 1920
        base_h = settings.get("height") or 1080
        scale = preset.scale or 1.0
        width = max(16, int(round(base_w * scale)) // 2 * 2)
        height = max(16, int(round(base_h * scale)) // 2 * 2)
        return width, height

    @staticmethod
    def _fps(clean, settings) -> Fraction:
        if "fps_num" in clean:
            fps = Fraction(clean["fps_num"], clean["fps_den"])
        else:
            raw = settings.get("fps") or {"num": 30, "den": 1}
            try:
                fps = Fraction(int(raw["num"]), int(raw["den"]))
            except (KeyError, TypeError, ValueError, ZeroDivisionError):
                fps = Fraction(30)
        if not 1 <= fps <= 120:
            raise _err("invalid_argument",
                       "fps de séquence hors bornes [1, 120].")
        return fps

    def _plan_segments(self, bundle_dir, doc, clips, warnings) -> dict:
        """Segments vidéo séquentiels + clips audio additionnels."""
        effects = {e.get("id"): e for e in doc.get("effects") or []
                   if isinstance(e, dict)}
        video_clips, audio_clips = [], []
        for clip in clips:
            track = clip["track"]
            (audio_clips if track[:1].upper() == "A"
             else video_clips).append(clip)
            if clip.get("transition_in") or clip.get("transition"):
                # Champ legacy hors modèle : la forme rendue est la
                # section ``transitions`` du bundle (voir
                # _plan_transitions). Jamais ignoré en silence.
                warnings.append(
                    f"Clip {clip.get('id')} : champ legacy "
                    "transition_in/transition non rendu (coupe "
                    "franche) ; poser la transition via la section "
                    "transitions du bundle pour la rendre en xfade.")
        if not video_clips:
            raise _err("render_not_available",
                       "Aucun clip vidéo : rendu vidéo impossible "
                       "(pistes audio seules).")
        video_clips.sort(key=lambda c: (c["start_ticks"], c["id"] or ""))
        for prev, cur in zip(video_clips, video_clips[1:]):
            if cur["start_ticks"] < prev["start_ticks"] \
                    + prev["duration_ticks"]:
                raise _err(
                    "render_not_supported",
                    f"Clips vidéo {prev.get('id')} et {cur.get('id')} "
                    "se superposent : composition multi-pistes non "
                    "modélisée ici, refus plutôt que perte silencieuse.")
        segments: list[dict] = []
        cursor = 0
        for clip in video_clips:
            if clip["start_ticks"] > cursor:
                segments.append({
                    "kind": "gap",
                    "duration_s": (clip["start_ticks"] - cursor)
                    / TICKS_PER_SECOND})
            segments.append(self._clip_segment(
                bundle_dir, doc, clip, effects, video=True))
            cursor = clip["start_ticks"] + clip["duration_ticks"]
        duration_s = cursor / TICKS_PER_SECOND
        if not 0 < duration_s <= _MAX_DURATION_S:
            raise _err("render_not_available",
                       f"Durée de timeline {duration_s:.1f}s hors "
                       f"bornes (max {_MAX_DURATION_S:.0f}s).")
        extras = [self._clip_segment(bundle_dir, doc, clip, effects,
                                     video=False)
                  for clip in audio_clips]
        first_video = next((s["file"] for s in segments
                            if s["kind"] == "clip" and s["has_video"]),
                           None)
        boundaries, transitions = self._plan_transitions(
            doc, segments, warnings)
        return {"segments": segments, "audio_extras": extras,
                "duration_s": duration_s,
                "first_video_file": first_video,
                "boundaries": boundaries, "transitions": transitions}

    @staticmethod
    def _plan_transitions(doc, segments, warnings):
        """Section ``transitions`` du bundle -> frontières rendables.

        Retourne (boundaries, items) : ``boundaries[i]`` décrit la
        jonction segments[i] -> segments[i+1] (dict xfade ou None),
        ``items`` est le compte rendu public (rendues + refusées avec
        raison). Tout refus ajoute un warning explicite : coupe
        franche rendue à la place, jamais de perte silencieuse.
        Les transitions d'une autre timeline sont hors périmètre du
        rendu demandé (ignorées, ce n'est pas une perte).
        """
        raw = doc.get("transitions")
        boundaries: list[Optional[dict]] = [None] * max(
            0, len(segments) - 1)
        items: list[dict] = []
        if raw is None:
            return boundaries, items
        if not isinstance(raw, list):
            raise _err("invalid_bundle",
                       "Section transitions du bundle : liste "
                       "attendue, rendu refusé.")
        seg_index = {s["clip_id"]: i for i, s in enumerate(segments)
                     if s["kind"] == "clip" and s.get("clip_id")}
        # Clips connus d'autres timelines : hors périmètre, pas un refus.
        other_clips = set()
        for timeline in doc.get("timelines") or []:
            if not isinstance(timeline, dict):
                continue
            for clip in timeline.get("clips") or []:
                if isinstance(clip, dict) and clip.get("id") \
                        and clip["id"] not in seg_index:
                    other_clips.add(clip["id"])

        def refuse(entry, kind, duration_s, reason):
            items.append({
                "id": entry.get("id"), "from_clip": entry.get("from_clip"),
                "to_clip": entry.get("to_clip"), "kind": kind,
                "duration_s": duration_s, "rendered": False,
                "xfade": None, "reason_fr": reason})
            warnings.append(
                f"Transition {entry.get('id')} ({kind}) non rendue : "
                f"{reason} Coupe franche rendue à la place.")

        for entry in raw:
            if not isinstance(entry, dict):
                warnings.append(
                    "Transition illisible dans le bundle (entrée non "
                    "objet) : ignorée, coupe franche rendue.")
                continue
            kind = entry.get("kind")
            from_clip, to_clip = (entry.get("from_clip"),
                                  entry.get("to_clip"))
            ticks = entry.get("duration_ticks")
            duration_s = (ticks / TICKS_PER_SECOND
                          if isinstance(ticks, int)
                          and not isinstance(ticks, bool)
                          and ticks >= 0 else None)
            if from_clip in other_clips and to_clip in other_clips:
                continue  # autre timeline : hors de ce rendu
            if from_clip not in seg_index or to_clip not in seg_index:
                refuse(entry, kind, duration_s,
                       "clips absents de la timeline rendue.")
                continue
            index = seg_index[from_clip]
            if seg_index[to_clip] != index + 1:
                refuse(entry, kind, duration_s,
                       "clips non adjacents dans la timeline rendue "
                       "(trou ou autre clip entre les deux).")
                continue
            if boundaries[index] is not None or any(
                    item["from_clip"] == from_clip
                    and item["to_clip"] == to_clip for item in items):
                refuse(entry, kind, duration_s,
                       "paire de clips déjà en transition, doublon "
                       "ignoré.")
                continue
            if kind == "cut":
                if duration_s not in (0, 0.0):
                    warnings.append(
                        f"Transition {entry.get('id')} (cut) : "
                        "duration_ticks non nul contraire au modèle, "
                        "coupe franche rendue quand même.")
                boundaries[index] = {"id": entry.get("id"),
                                     "kind": "cut", "xfade": None,
                                     "duration_s": 0.0}
                items.append({
                    "id": entry.get("id"), "from_clip": from_clip,
                    "to_clip": to_clip, "kind": "cut",
                    "duration_s": 0.0, "rendered": True,
                    "xfade": None, "reason_fr": None})
                continue
            if kind == "dip_to_color":
                refuse(entry, kind, duration_s,
                       "couleur du fondu non modélisée dans le "
                       "bundle (aucun paramètre couleur), rendu "
                       "fidèle impossible.")
                continue
            if kind in ("wipe", "slide"):
                direction = entry.get("direction")
                if direction not in _TRANSITION_DIRECTIONS:
                    refuse(entry, kind, duration_s,
                           "direction absente ou hors catalogue "
                           f"{_TRANSITION_DIRECTIONS}.")
                    continue
                xfade_name = f"{kind}{direction}"
            elif kind in _XFADE_BY_KIND:
                xfade_name = _XFADE_BY_KIND[kind]
            else:
                refuse(entry, kind, duration_s,
                       "type hors catalogue rendu "
                       f"{sorted(_XFADE_BY_KIND) + ['wipe', 'slide', 'cut']}.")
                continue
            if not duration_s:
                refuse(entry, kind, duration_s,
                       "duration_ticks absent, nul ou invalide pour "
                       "une transition non-cut.")
                continue
            limit = min(segments[index]["duration_s"],
                        segments[index + 1]["duration_s"])
            if duration_s > limit + 1e-9:
                refuse(entry, kind, duration_s,
                       f"durée {duration_s:.3f}s supérieure au plus "
                       f"court des deux clips ({limit:.3f}s).")
                continue
            boundaries[index] = {"id": entry.get("id"), "kind": kind,
                                 "xfade": xfade_name,
                                 "duration_s": duration_s}
            items.append({
                "id": entry.get("id"), "from_clip": from_clip,
                "to_clip": to_clip, "kind": kind,
                "duration_s": round(duration_s, 6), "rendered": True,
                "xfade": xfade_name, "reason_fr": None})
        return boundaries, items

    def _clip_segment(self, bundle_dir, doc, clip, effects,
                      *, video: bool) -> dict:
        asset, path = self._asset_file(bundle_dir, doc, clip.get("asset"))
        probe = self._probe(path)
        streams = probe.get("streams") or []
        has_video = any(s.get("codec_type") == "video" for s in streams)
        has_audio = any(s.get("codec_type") == "audio" for s in streams)
        speed_raw = clip.get("speed", 1)
        if isinstance(speed_raw, dict):
            speed = Fraction(int(speed_raw["num"]),
                             int(speed_raw["den"]))
        elif isinstance(speed_raw, (int, float)) \
                and not isinstance(speed_raw, bool):
            speed = Fraction(speed_raw).limit_denominator(1000)
        else:
            raise _err("invalid_bundle",
                       f"Clip {clip.get('id')} : speed invalide.")
        if not Fraction(1, 8) <= speed <= 8:
            raise _err("invalid_bundle",
                       f"Clip {clip.get('id')} : speed hors [0.125, 8].")
        gain = clip.get("gain_db", 0.0)
        if isinstance(gain, bool) or not isinstance(gain, (int, float)) \
                or not -60 <= gain <= 12:
            raise _err("invalid_bundle",
                       f"Clip {clip.get('id')} : gain_db hors [-60, 12].")
        clip_effects = []
        clip_keyframes: dict = {}
        for effect_id in clip.get("effects") or []:
            entry = effects.get(effect_id)
            if entry is None:
                raise _err("invalid_bundle",
                           f"Effet {effect_id} introuvable dans le "
                           "bundle : rendu refusé plutôt qu'effet perdu.")
            kind = entry.get("effect_kind") or entry.get("effect")
            if kind not in _EFFECT_KINDS:
                raise _err("render_not_supported",
                           f"Effet {kind!r} hors catalogue rendu "
                           f"{_EFFECT_KINDS} : refus honnête.")
            params = entry.get("params") if isinstance(
                entry.get("params"), dict) else {}
            # Keyframes zoom/rotation/opacité rendues visuellement
            # (keyframe_render) ; hors zone = refus explicite.
            try:
                effect_keyframes = parse_effect_keyframes(
                    params, str(effect_id), clip["duration_ticks"])
            except KeyframeRenderError as exc:
                raise _err(exc.code, exc.message) from None
            for prop, points in effect_keyframes.items():
                if prop in clip_keyframes:
                    raise _err(
                        "render_not_supported",
                        f"Clip {clip.get('id')} : keyframes {prop} "
                        "sur plusieurs effets, ambigu au rendu local.")
                clip_keyframes[prop] = points
            intensity = entry.get("intensity")
            if intensity is None:
                raw_intensity = params.get("intensity", 0.5)
                intensity = raw_intensity if isinstance(
                    raw_intensity, (int, float)) else 0.5
            if isinstance(intensity, bool) \
                    or not isinstance(intensity, (int, float)) \
                    or not 0 <= intensity <= 1:
                raise _err("invalid_bundle",
                           f"Effet {effect_id} : intensity hors [0, 1].")
            clean_params = {}
            for key in ("amplitude_px", "frequency_hz", "angle_deg",
                        "speed_from", "speed_to", "opacity",
                        "font_size"):
                # Un param dict = keyframes (parsées ci-dessus), pas
                # une valeur statique.
                if key in params and not isinstance(params[key], dict):
                    value = params[key]
                    if isinstance(value, bool) or not isinstance(
                            value, (int, float)) or not math.isfinite(value):
                        raise _err("invalid_bundle",
                                   f"Effet {effect_id} : {key} invalide.")
                    clean_params[key] = float(value)
            if "text" in params:
                text = params["text"]
                if not isinstance(text, str) or not text.strip() \
                        or len(text) > 80 or any(
                            ord(c) < 32 for c in text):
                    raise _err("invalid_bundle",
                               f"Effet {effect_id} : texte invalide.")
                clean_params["text"] = text.strip()
            clip_effects.append((kind, float(intensity), clean_params))
        if clip_keyframes and (not video or not has_video):
            raise _err(
                "render_not_supported",
                f"Clip {clip.get('id')} : keyframes visuelles sur un "
                "clip sans image rendue, refus plutôt que perte.")
        source_duration = clip["duration_ticks"] / TICKS_PER_SECOND \
            * float(speed)
        for kind, _intensity, params in clip_effects:
            if kind == "velocity_curve":
                a = min(4.0, max(0.125, params.get("speed_from", 1.5)))
                b = min(4.0, max(0.125, params.get("speed_to", 0.5)))
                source_duration = clip["duration_ticks"] \
                    / TICKS_PER_SECOND * (a + b) / 2
        return {
            "source_duration_s": source_duration,
            "kind": "clip", "clip_id": clip.get("id"), "asset": asset,
            "file": path, "has_video": has_video, "has_audio": has_audio,
            "is_image": asset.get("kind") == "image",
            "start_s": clip["start_ticks"] / TICKS_PER_SECOND,
            "duration_s": clip["duration_ticks"] / TICKS_PER_SECOND,
            "source_in_s": clip["source_in_ticks"] / TICKS_PER_SECOND,
            "speed": speed, "gain_db": float(gain),
            "effects": clip_effects, "want_video": video,
            "keyframes": clip_keyframes,
        }

    def _render_pass1(self, ctx, plan, preset, width, height, fps,
                      crf_used, burn, work, duration_s, warnings,
                      titles=False):
        """Passe 1 : vidéo encodée (CRF) + mix audio PCM, en un FFmpeg."""
        inputs: list[str] = []
        filters: list[str] = []
        input_index = 0
        fps_str = f"{fps.numerator}/{fps.denominator}"
        concat_labels: list[str] = []
        # Durée xfade par frontière segments[i] -> segments[i+1]
        # (0 = coupe franche : pas de transition, cut, ou refusée).
        boundaries = plan.get("boundaries") or []
        xf_durations = [
            (boundaries[i]["duration_s"]
             if i < len(boundaries) and boundaries[i]
             and boundaries[i].get("xfade") else 0.0)
            for i in range(max(0, len(plan["segments"]) - 1))]

        def add_input(segment) -> int:
            nonlocal input_index
            source_dur = segment.get("source_duration_s") or (
                segment["duration_s"] * float(segment["speed"]))
            if segment["is_image"]:
                inputs.extend(["-loop", "1", "-framerate", fps_str,
                               "-t", f"{segment['duration_s']:.3f}",
                               "-protocol_whitelist", "file",
                               "-i", str(segment["file"])])
            else:
                inputs.extend(["-ss", f"{segment['source_in_s']:.3f}",
                               "-t", f"{source_dur:.3f}",
                               "-protocol_whitelist", "file",
                               "-i", str(segment["file"])])
            index = input_index
            input_index += 1
            return index

        for n, segment in enumerate(plan["segments"]):
            dur = segment["duration_s"]
            if segment["kind"] == "gap":
                filters.append(
                    f"color=c=black:s={width}x{height}:r={fps_str}"
                    f":d={dur:.3f},format=yuv420p,setsar=1[v{n}]")
                filters.append(
                    f"anullsrc=cl=stereo:r=48000,atrim=0:{dur:.3f},"
                    f"asetpts=PTS-STARTPTS[a{n}]")
            else:
                idx = add_input(segment)
                speed = float(segment["speed"])
                if segment["has_video"] and not (
                        segment["asset"].get("kind") == "audio"):
                    velocity = next((pr for k, _i, pr in
                                     segment["effects"]
                                     if k == "velocity_curve"), None)
                    if velocity:
                        a = min(4.0, max(0.125, velocity.get(
                            "speed_from", 1.5)))
                        b = min(4.0, max(0.125, velocity.get(
                            "speed_to", 0.5)))
                        # s(t)=a*t+(b-a)*t^2/(2D); inverse quadratique.
                        # Unités FFmpeg : (PTS-STARTPTS)*TB = secondes
                        # source ; résultat setpts en unités de
                        # timebase, donc /TB. (TB inversé = clip gelé,
                        # bug v2 « suite de photos » corrigé 2026-12-22.)
                        if abs(b - a) < 1e-6:
                            pts = f"(PTS-STARTPTS)/{a:.6f}"
                        else:
                            src = "((PTS-STARTPTS)*TB)"
                            pts = (f"({dur:.6f}/({b-a:.6f})"
                                   f"*(-{a:.6f}+sqrt(max(0\\,"
                                   f"{a*a:.6f}+2*({b-a:.6f})*{src}"
                                   f"/{dur:.6f}))))/TB")
                        chain = [f"setpts='{pts}'"]
                    else:
                        chain = [f"setpts=(PTS-STARTPTS)/{speed:.6f}"]
                    if any(k == "reframe_fill" for k, _i, _p in
                           segment["effects"]):
                        chain += [f"scale={width}:{height}"
                                  ":force_original_aspect_ratio=increase",
                                  f"crop={width}:{height}"]
                    else:
                        chain += [f"scale={width}:{height}"
                                  ":force_original_aspect_ratio=decrease",
                                  f"pad={width}:{height}"
                                  ":(ow-iw)/2:(oh-ih)/2"]
                    chain += [f"fps={fps_str}", "setsar=1"]
                    chain.extend(self._video_effects(
                        segment, width, height, fps=fps,
                        instance=f"kf{n}"))
                    chain += ["setsar=1", f"trim=duration={dur:.3f}",
                              "setpts=PTS-STARTPTS", "format=yuv420p"]
                    filters.append(f"[{idx}:v]" + ",".join(chain)
                                   + f"[v{n}]")
                else:
                    filters.append(
                        f"color=c=black:s={width}x{height}:r={fps_str}"
                        f":d={dur:.3f},format=yuv420p,setsar=1[v{n}]")
                if segment["has_audio"] and not segment["is_image"]:
                    audio_chain = self._audio_chain(segment, dur)
                    # Fondu audio symétrique de la fenêtre xfade
                    # centrée : sortie sur la dernière demi-fenêtre,
                    # entrée sur la première (pas de handle audio
                    # au-delà du clip, durée préservée).
                    fade_in = (xf_durations[n - 1] / 2 if n else 0.0)
                    fade_out = (xf_durations[n] / 2
                                if n < len(xf_durations) else 0.0)
                    if fade_in:
                        audio_chain.append(
                            f"afade=t=in:st=0:d={fade_in:.6f}")
                    if fade_out:
                        audio_chain.append(
                            f"afade=t=out:st={dur - fade_out:.6f}"
                            f":d={fade_out:.6f}")
                    filters.append(
                        f"[{idx}:a]" + ",".join(audio_chain) + f"[a{n}]")
                else:
                    filters.append(
                        f"anullsrc=cl=stereo:r=48000,atrim=0:{dur:.3f},"
                        f"asetpts=PTS-STARTPTS[a{n}]")
            concat_labels += [f"[v{n}]", f"[a{n}]"]
        count = len(plan["segments"])
        if any(xf_durations):
            # Chaîne xfade, fenêtre centrée sur chaque cut, durée de
            # timeline préservée : chaque segment est prolongé de
            # d/2 en handles clonés (dernière frame avant le cut,
            # première après), xfade offset = cut - d/2. Titres,
            # captions et pistes audio restent donc synchrones.
            for n, segment in enumerate(plan["segments"]):
                pad_in = xf_durations[n - 1] / 2 if n else 0.0
                pad_out = (xf_durations[n] / 2
                           if n < len(xf_durations) else 0.0)
                chain = []
                if pad_in or pad_out:
                    tpad = []
                    if pad_in:
                        tpad.append("start_mode=clone"
                                    f":start_duration={pad_in:.6f}")
                    if pad_out:
                        tpad.append("stop_mode=clone"
                                    f":stop_duration={pad_out:.6f}")
                    chain.append("tpad=" + ":".join(tpad))
                chain += ["setpts=PTS-STARTPTS", f"fps={fps_str}",
                          "settb=AVTB", "format=yuv420p", "setsar=1"]
                filters.append(f"[v{n}]" + ",".join(chain) + f"[vx{n}]")
            acc_label = "[vx0]"
            acc_len = (plan["segments"][0]["duration_s"]
                       + xf_durations[0] / 2)
            for i, xf_dur in enumerate(xf_durations):
                next_len = (xf_dur / 2
                            + plan["segments"][i + 1]["duration_s"]
                            + (xf_durations[i + 1] / 2
                               if i + 1 < len(xf_durations) else 0.0))
                if xf_dur:
                    filters.append(
                        f"{acc_label}[vx{i + 1}]xfade=transition="
                        f"{boundaries[i]['xfade']}"
                        f":duration={xf_dur:.6f}"
                        f":offset={acc_len - xf_dur:.6f}"
                        f",settb=AVTB,format=yuv420p[xf{i + 1}]")
                    acc_len += next_len - xf_dur
                else:
                    filters.append(
                        f"{acc_label}[vx{i + 1}]"
                        "concat=n=2:v=1:a=0,settb=AVTB,format=yuv420p"
                        f"[xf{i + 1}]")
                    acc_len += next_len
                acc_label = f"[xf{i + 1}]"
            filters.append(
                f"{acc_label}trim=duration={duration_s:.6f},"
                "setpts=PTS-STARTPTS[vcat]")
            filters.append(
                "".join(f"[a{n}]" for n in range(count))
                + f"concat=n={count}:v=0:a=1[abase]")
        else:
            filters.append("".join(concat_labels)
                           + f"concat=n={count}:v=1:a=1[vcat][abase]")
        video_label = "[vcat]"
        if burn:
            filters.append("[vcat]subtitles=captions.srt:charenc=UTF-8"
                           "[vcap]")
            video_label = "[vcap]"
        if titles:
            # Titres après les captions : jamais masqués par elles,
            # et jamais retirés en repli (échec = rendu refusé).
            filters.append(f"{video_label}ass=titles.ass[vout]")
            video_label = "[vout]"
        audio_label = "[abase]"
        extras = plan["audio_extras"]
        if extras:
            labels = ["[abase]"]
            for m, segment in enumerate(extras):
                if not segment["has_audio"]:
                    warnings.append(
                        f"Clip audio {segment['clip_id']} sans piste "
                        "audio : ignoré dans le mix.")
                    continue
                idx = add_input(segment)
                delay_ms = int(round(segment["start_s"] * 1000))
                chain = self._audio_chain(segment,
                                          segment["duration_s"])
                chain += [f"adelay={delay_ms}|{delay_ms}",
                          "apad", f"atrim=0:{duration_s:.3f}",
                          "asetpts=PTS-STARTPTS"]
                filters.append(f"[{idx}:a]" + ",".join(chain)
                               + f"[ax{m}]")
                labels.append(f"[ax{m}]")
            if len(labels) > 1:
                filters.append(
                    "".join(labels)
                    + f"amix=inputs={len(labels)}:duration=first"
                      ":normalize=0,alimiter=limit=0.95[aout]")
                audio_label = "[aout]"
        video_tmp = work / f"video.{preset.container}"
        audio_tmp = work / "mix.wav"
        args = [*inputs, "-filter_complex", ";".join(filters),
                "-map", video_label]
        if preset.video_codec == "prores_422_hq":
            args += ["-c:v", "prores_ks", "-profile:v", "3",
                     "-pix_fmt", "yuv422p10le"]
        else:
            x264_preset = ("veryfast"
                           if preset.id == "yourcut-apercu-rapide"
                           else "medium")
            args += ["-c:v", "libx264", "-profile:v", "high",
                     "-preset", x264_preset, "-crf", str(crf_used),
                     "-pix_fmt", "yuv420p",
                     "-g", str(max(1, int(round(float(fps) * 2))))]
            cap = self._bitrate_cap_mbps(preset, width, height)
            if cap:
                args += ["-maxrate", f"{cap:.3f}M",
                         "-bufsize", f"{cap * 2:.3f}M"]
        args += ["-r", fps_str, "-an", str(video_tmp),
                 "-map", audio_label, "-vn", "-c:a", "pcm_s16le",
                 "-ar", "48000", "-ac", "2", str(audio_tmp)]
        timeout = min(7200.0, max(300.0, 120 + duration_s * 30))
        try:
            self._run_ffmpeg(
                args, work=work, duration_s=duration_s, timeout=timeout,
                cancelled=lambda: ctx.cancelled,
                on_progress=lambda f: ctx.progress(
                    0.05 + 0.70 * f, "Rendu vidéo + mix audio…"),
                watch=(video_tmp, audio_tmp))
        except JobError:
            if not burn:
                raise
            # Incrustation impossible (libass/police) : repli sans burn,
            # dit en warning, sidecar SRT toujours fourni.
            warnings.append(
                "Sous-titres non incrustés (filtre subtitles en échec) "
                ": sidecar SRT fourni à la place.")
            return self._render_pass1(
                ctx, plan, preset, width, height, fps, crf_used,
                False, work, duration_s, warnings, titles=titles)
        return video_tmp, audio_tmp

    @staticmethod
    def _bitrate_cap_mbps(preset, width, height) -> Optional[float]:
        if not preset.video_bitrate_mbps:
            return None
        if preset.width and preset.height:
            ratio = (width * height) / (preset.width * preset.height)
            return max(0.5, preset.video_bitrate_mbps * min(1.0, ratio))
        return preset.video_bitrate_mbps

    @staticmethod
    def _video_effects(segment, width, height, fps=Fraction(30),
                       instance: str = "kf0") -> list[str]:
        chain: list[str] = []
        dur = segment["duration_s"]
        keyframes = segment.get("keyframes") or {}
        for kind, intensity, params in segment["effects"]:
            # Une propriété keyframée remplace l'effet statique
            # correspondant (scale=1 = aucun zoom hérité).
            if kind == "zoom" and "scale" in keyframes:
                continue
            if kind == "rotation" and "rotation" in keyframes:
                continue
            if kind == "fade_in":
                chain.append(f"fade=t=in:st=0:d={min(dur / 2, 0.2 + intensity * 1.8):.3f}")
            elif kind == "fade_out":
                fade_dur = min(dur / 2, 0.2 + intensity * 1.8)
                chain.append(f"fade=t=out:st={max(0.0, dur - fade_dur):.3f}"
                             f":d={fade_dur:.3f}")
            elif kind == "blur":
                chain.append(f"gblur=sigma={intensity * 20:.2f}")
            elif kind == "zoom":
                zoom = 1 + 0.5 * intensity
                chain.append(
                    f"scale={int(width * zoom) // 2 * 2}:"
                    f"{int(height * zoom) // 2 * 2},crop={width}:{height}")
            elif kind == "color":
                chain.append(
                    f"eq=saturation={1 + intensity:.3f}"
                    f":contrast={1 + 0.2 * intensity:.3f}")
            elif kind == "punch_zoom":
                peak = 0.45 * intensity
                chain.append(
                    f"scale=w='{width}*(1+{peak:.4f}*exp(-t*7))'"
                    f":h='{height}*(1+{peak:.4f}*exp(-t*7))'"
                    f":eval=frame:force_divisible_by=2,crop={width}:{height},setsar=1")
            elif kind == "shake":
                amp = min(60.0, max(1.0, params.get(
                    "amplitude_px", 8 + 28 * intensity)))
                freq = min(30.0, max(1.0, params.get(
                    "frequency_hz", 14.0)))
                over = 1.10
                chain.append(
                    f"scale={int(width * over) // 2 * 2}:"
                    f"{int(height * over) // 2 * 2}")
                chain.append(
                    f"crop={width}:{height}"
                    f":x='(iw-ow)/2+{amp:.2f}*exp(-t*5)"
                    f"*sin(2*PI*{freq:.2f}*t)'"
                    f":y='(ih-oh)/2+{amp * 0.7:.2f}*exp(-t*5)"
                    f"*cos(2*PI*{freq * 1.31:.2f}*t)'")
            elif kind == "rotation":
                angle = min(15.0, max(-15.0, params.get(
                    "angle_deg", 6.0 if intensity >= 0.5 else -6.0)))
                chain.append(
                    f"scale={int(width * 1.14) // 2 * 2}:"
                    f"{int(height * 1.14) // 2 * 2},"
                    f"rotate=a='{angle * math.pi / 180:.6f}*exp(-t*4)'"
                    f":ow={int(width * 1.14) // 2 * 2}"
                    f":oh={int(height * 1.14) // 2 * 2}"
                    f":fillcolor=black,crop={width}:{height}")
            elif kind == "flash":
                chain.append(
                    "eq=brightness='0.22*exp(-t*18)':eval=frame")
            elif kind == "whip":
                chain.append(
                    f"scale={int(width * 1.12) // 2 * 2}:"
                    f"{int(height * 1.12) // 2 * 2},"
                    f"crop={width}:{height}"
                    ":x='(iw-ow)/2+90*exp(-t*12)':y='(ih-oh)/2',"
                    "gblur=sigma=5")
            elif kind == "text_center":
                text = params.get("text", "")
                if text:
                    safe = text.replace("\\", "").replace("'", "")
                    # expansion=none : % littéral (%% rejeté par
                    # drawtext) et aucune expansion %{...} injectable.
                    safe = safe.replace(":", "\\:")
                    opacity = min(1.0, max(0.15, params.get(
                        "opacity", 0.78)))
                    size = int(min(180, max(36, params.get(
                        "font_size", 92))))
                    chain.append(
                        f"drawtext=text='{safe}':expansion=none"
                        f":fontsize={size}"
                        f":fontcolor=white@{opacity:.2f}"
                        ":borderw=3:bordercolor=black@0.35"
                        ":box=1:boxcolor=black@0.38:boxborderw=34"
                        ":x='(w-text_w)/2':y='(h-text_h)*0.46'")
            # velocity_curve / reframe_fill : traités dans la chaîne de base.
        # Keyframes zoom -> rotation -> opacité, après les effets
        # statiques (voir keyframe_render pour la sémantique).
        chain.extend(keyframe_filters(keyframes, width, height, dur,
                                      fps, instance))
        return chain

    @staticmethod
    def _audio_chain(segment, dur: float) -> list[str]:
        chain = ["asetpts=PTS-STARTPTS"]
        speed = float(segment["speed"])
        remaining = speed
        while remaining > 2.0:
            chain.append("atempo=2.0")
            remaining /= 2.0
        while remaining < 0.5:
            chain.append("atempo=0.5")
            remaining /= 0.5
        if abs(remaining - 1.0) > 1e-6:
            chain.append(f"atempo={remaining:.6f}")
        chain += ["aresample=48000", "aformat=sample_fmts=fltp"
                  ":channel_layouts=stereo"]
        if segment["gain_db"]:
            chain.append(f"volume={segment['gain_db']:.2f}dB")
        for kind, intensity, _params in segment["effects"]:
            fade_dur = min(dur / 2, 0.2 + intensity * 1.8)
            if kind == "fade_in":
                chain.append(f"afade=t=in:st=0:d={fade_dur:.3f}")
            elif kind == "fade_out":
                chain.append(
                    f"afade=t=out:st={max(0.0, dur - fade_dur):.3f}"
                    f":d={fade_dur:.3f}")
        chain += ["apad", f"atrim=0:{dur:.3f}", "asetpts=PTS-STARTPTS"]
        return chain

    def _measure_loudness(self, path: Path) -> Optional[dict]:
        proc = self._run_simple(self.ffmpeg, [
            "-hide_banner", "-nostdin", "-protocol_whitelist", "file",
            "-i", str(path), "-vn", "-map", "0:a:0",
            "-af", "loudnorm=print_format=json", "-f", "null", "-"])
        match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}",
                          proc.stderr.decode("utf-8", "replace"), re.S)
        if not match:
            return None
        try:
            return json.loads(match.group(0))
        except ValueError:
            return None

    def _loudnorm_filter(self, preset, audio_tmp):
        if preset.loudness_lufs is None:
            return None, []
        measured = self._measure_loudness(audio_tmp)
        if measured is None:
            return (f"loudnorm=I={preset.loudness_lufs}"
                    f":TP={preset.true_peak_dbtp}:LRA=11",
                    ["Loudness du mix non mesurable : loudnorm "
                     "une passe appliqué."])
        try:
            integrated = float(measured["input_i"])
        except (KeyError, ValueError):
            integrated = float("-inf")
        if not math.isfinite(integrated) or integrated <= -70:
            return None, ["Mix silencieux : normalisation loudness "
                          "impossible, QA le signalera."]
        return (
            f"loudnorm=I={preset.loudness_lufs}"
            f":TP={preset.true_peak_dbtp}:LRA=11"
            f":measured_I={measured['input_i']}"
            f":measured_TP={measured['input_tp']}"
            f":measured_LRA={measured['input_lra']}"
            f":measured_thresh={measured['input_thresh']}"
            f":offset={measured['target_offset']}:linear=true"), []

    def _mux(self, ctx, preset, video_tmp, audio_tmp, loudnorm_filter,
             muxed, work, duration_s) -> None:
        args = ["-protocol_whitelist", "file", "-i", str(video_tmp),
                "-protocol_whitelist", "file", "-i", str(audio_tmp),
                "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy"]
        if loudnorm_filter:
            args += ["-af", loudnorm_filter]
        if preset.audio_codec == "pcm_s24le":
            args += ["-c:a", "pcm_s24le"]
        else:
            args += ["-c:a", "aac",
                     "-b:a", f"{preset.audio_bitrate_kbps or 192}k"]
        args += ["-ar", str(preset.audio_sample_rate_hz), "-ac", "2",
                 "-map_metadata", "-1", "-map_chapters", "-1"]
        if preset.container == "mp4":
            args += ["-movflags", "+faststart"]
        args.append(str(muxed))
        self._run_ffmpeg(
            args, work=work, duration_s=duration_s, timeout=900,
            cancelled=lambda: ctx.cancelled,
            on_progress=lambda f: ctx.progress(
                0.84 + 0.06 * f, "Mux final + normalisation…"),
            watch=(muxed,))

    # -- QA -------------------------------------------------------------------

    def _qa(self, path: Path, preset, width, height, fps,
            expected_duration_s: float, work: Path) -> dict:
        checks: list[dict] = []
        structural: list[str] = []

        def check(code, severity, detail):
            checks.append({"code": code, "severity": severity,
                           "detail_fr": detail})
            if severity == "fail" and code in (
                    "dimensions", "video_codec", "decode", "duration"):
                structural.append(detail)

        probe_data = self._probe(path)
        streams = probe_data.get("streams") or []
        video = next((s for s in streams
                      if s.get("codec_type") == "video"), None)
        audio = next((s for s in streams
                      if s.get("codec_type") == "audio"), None)
        fmt = probe_data.get("format") or {}
        duration = float(fmt.get("duration") or 0)
        size = path.stat().st_size
        probe = {
            "duration_s": round(duration, 3),
            "width": video.get("width") if video else None,
            "height": video.get("height") if video else None,
            "video_codec": video.get("codec_name") if video else None,
            "audio_codec": audio.get("codec_name") if audio else None,
            "sample_rate": (int(audio["sample_rate"])
                            if audio and str(audio.get(
                                "sample_rate", "")).isdigit() else None),
            "channels": audio.get("channels") if audio else None,
        }
        if not video or (video.get("width"), video.get("height")) \
                != (width, height):
            check("dimensions", "fail",
                  f"Dimensions {probe['width']}x{probe['height']} "
                  f"contre {width}x{height} demandées")
        else:
            check("dimensions", "ok", f"Dimensions {width}x{height}")
        expected_codec = ("prores" if preset.video_codec
                          == "prores_422_hq" else "h264")
        if probe["video_codec"] != expected_codec:
            check("video_codec", "fail",
                  f"Codec vidéo {probe['video_codec']} contre "
                  f"{expected_codec}")
        if abs(duration - expected_duration_s) > 0.5:
            check("duration", "fail",
                  f"Durée {duration:.2f}s contre "
                  f"{expected_duration_s:.2f}s de timeline")
        elif abs(duration - expected_duration_s) > 0.15:
            check("duration", "warn",
                  f"Durée {duration:.2f}s contre "
                  f"{expected_duration_s:.2f}s de timeline")
        else:
            check("duration", "ok", f"Durée {duration:.2f}s")
        decode = self._run_simple(self.ffmpeg, [
            "-v", "error", "-protocol_whitelist", "file",
            "-i", str(path), "-f", "null", "-"])
        if decode.returncode != 0:
            check("decode", "fail", "Décodage complet en échec")
        else:
            check("decode", "ok", "Décodage complet sans erreur")
        # Débit réel contre plafond du preset.
        overall_kbps = (size * 8 / duration / 1000) if duration else 0
        def stream_kbps(stream):
            try:
                return round(int(stream["bit_rate"]) / 1000, 1)
            except (KeyError, TypeError, ValueError):
                return None
        cap_mbps = self._bitrate_cap_mbps(preset, width, height)
        bitrate = {
            "overall_kbps": round(overall_kbps, 1),
            "video_kbps": stream_kbps(video) if video else None,
            "audio_kbps": stream_kbps(audio) if audio else None,
            "cap_mbps": round(cap_mbps, 3) if cap_mbps else None,
            "within_cap": None,
        }
        if cap_mbps and bitrate["video_kbps"] is not None:
            within = bitrate["video_kbps"] <= cap_mbps * 1000 * 1.15
            bitrate["within_cap"] = within
            check("bitrate", "ok" if within else "warn",
                  f"Débit vidéo {bitrate['video_kbps']:.0f} kb/s, "
                  f"global {overall_kbps:.0f} kb/s, plafond "
                  f"{cap_mbps:.1f} Mb/s")
        else:
            check("bitrate", "ok",
                  f"Débit global {overall_kbps:.0f} kb/s "
                  "(pas de plafond pour ce preset)")
        # Loudness mesurée sur le fichier livré.
        loudness = {"integrated_lufs": None, "true_peak_dbtp": None,
                    "target_lufs": preset.loudness_lufs,
                    "suggested_gain_db": None}
        if audio:
            measured = self._measure_loudness(path)
            if measured:
                integrated = float(measured["input_i"])
                true_peak = float(measured["input_tp"])
                loudness["integrated_lufs"] = (
                    round(integrated, 2) if math.isfinite(integrated)
                    else None)
                loudness["true_peak_dbtp"] = (
                    round(true_peak, 2) if math.isfinite(true_peak)
                    else None)
                if preset.loudness_lufs is not None \
                        and math.isfinite(integrated):
                    loudness["suggested_gain_db"] = round(
                        preset.loudness_lufs - integrated, 2)
                    diff = abs(integrated - preset.loudness_lufs)
                    check("loudness",
                          "ok" if diff <= 1 else "warn",
                          f"{integrated:.1f} LUFS contre cible "
                          f"{preset.loudness_lufs} LUFS"
                          + ("" if diff <= 1 else
                             f", correction proposée "
                             f"{preset.loudness_lufs - integrated:+.1f} dB"))
                elif not math.isfinite(integrated):
                    check("loudness", "warn",
                          "Piste audio silencieuse (loudness -inf)")
                else:
                    check("loudness", "ok",
                          f"{integrated:.1f} LUFS mesurés "
                          "(preset sans cible)")
                if math.isfinite(true_peak) and true_peak > -0.3:
                    check("true_peak", "warn",
                          f"True peak {true_peak:.1f} dBTP proche de 0")
        else:
            check("audio_missing", "warn", "Aucune piste audio livrée")
        # Noir / silence longs.
        black = self._run_simple(self.ffmpeg, [
            "-protocol_whitelist", "file", "-i", str(path),
            "-vf", "blackdetect=d=2:pix_th=0.1", "-an",
            "-f", "null", "-"])
        stderr = black.stderr.decode("utf-8", "replace")
        for start, end in zip(
                re.findall(r"black_start:([\d.]+)", stderr),
                re.findall(r"black_end:([\d.]+)", stderr)):
            check("black_interval", "warn",
                  f"Plan noir de {float(end) - float(start):.1f}s "
                  f"à {float(start):.1f}s (intentionnel ?)")
        frames = {}
        for label, fraction in (("start", 0.02), ("middle", 0.5),
                                ("end", 0.98)):
            frame = work / f"qa-{label}.jpg"
            at = max(0.0, duration * fraction - 0.05)
            proc = self._run_simple(self.ffmpeg, [
                "-v", "error", "-y", "-protocol_whitelist", "file",
                "-ss", f"{at:.3f}", "-i", str(path),
                "-frames:v", "1", "-q:v", "4", str(frame)])
            if proc.returncode == 0 and frame.is_file() \
                    and frame.stat().st_size:
                frames[label] = {"at_s": round(at, 3),
                                 "sha256": "sha256:"
                                 + _sha256_file(frame),
                                 "bytes": frame.stat().st_size}
        check("frames", "ok" if len(frames) == 3 else "warn",
              f"Images début/milieu/fin extraites : {len(frames)}/3")
        worst = max(({"ok": 0, "warn": 1, "fail": 2}[c["severity"]]
                     for c in checks), default=0)
        return {
            "status": {0: "pass", 1: "warn", 2: "fail"}[worst],
            "checks": checks, "loudness": loudness, "bitrate": bitrate,
            "probe": probe, "frames": frames,
            "file_sha256": "sha256:" + _sha256_file(path),
            "structural_fail": structural,
        }

    def _before_after(self, bundle_dir, plan, rendered, width,
                      warnings):
        before = plan.get("first_video_file")
        if before is None:
            warnings.append("Aperçu avant/après impossible : aucun "
                            "asset vidéo source.")
            return None
        out_dir = bundle_dir / "previews" / "before-after"
        try:
            previews = Previews(str(out_dir), ffmpeg=self.ffmpeg,
                                ffprobe=self.ffprobe)
            duration_s = plan["duration_s"]
            bundle = previews.before_after_pairs(
                str(before), str(rendered),
                moments=[
                    {"at_s": 0.0, "reason": "début"},
                    {"at_s": duration_s / 2, "reason": "milieu"},
                    {"at_s": duration_s * 0.95, "reason": "fin"},
                ],
                max_pairs=3, width=min(540, width))
            result = bundle.to_public_dict()
            result["before_definition_fr"] = (
                "Avant = premier asset vidéo source, après = rendu "
                "livré, mêmes instants (recadrage/étalonnage visibles).")
            return result
        except (PreviewError, OSError) as exc:
            warnings.append(
                f"Aperçu avant/après en échec ({type(exc).__name__}) : "
                "rendu livré sans aperçu, QA images début/milieu/fin "
                "fournie à la place.")
            return None

    @staticmethod
    def _write_metadata(bundle_dir, render_id, result, final) -> None:
        """Métadonnées internes du bundle + rapport QA relu par qa_report.

        Le nom de fichier relatif reste dans le bundle (jamais dans le
        résultat MCP) : c'est la correspondance id -> fichier pour
        l'interface YourCut locale.
        """
        exports_dir = bundle_dir / "exports"
        metadata = {**result, "file_name": final.name}
        _atomic_write(exports_dir / f"{render_id}.json",
                      (json.dumps(metadata, ensure_ascii=False,
                                  indent=2) + "\n").encode("utf-8"))
        qa_dir = bundle_dir / "previews" / "qa"
        report = {
            "id": "qa_" + render_id.removeprefix("render_"),
            "render_id": render_id,
            "project_id": result["project_id"],
            "preset_id": result["preset_id"],
            "status": result["qa"]["status"],
            "checks": result["qa"]["checks"],
            "loudness": result["qa"]["loudness"],
            "bitrate": result["qa"]["bitrate"],
            "probe": result["qa"]["probe"],
            "frames": result["qa"]["frames"],
            "file_sha256": result["qa"]["file_sha256"],
            "unverified": result["unverified"],
        }
        _atomic_write(qa_dir / f"{render_id}.json",
                      (json.dumps(report, ensure_ascii=False,
                                  indent=2) + "\n").encode("utf-8"))

    # -- export d'échange ------------------------------------------------------

    def export(self, params: Mapping[str, Any]) -> dict:
        clean = validate_export_params(params)
        bundle_dir, doc = self._find_bundle(clean["project_id"])
        self._check_revision(doc, clean["expected_revision"])
        timeline = self._timeline(doc, clean.get("timeline_id"))
        clips = self._clips(timeline)
        cues, warnings = self._cues(doc)
        fmt = clean["format"]
        if fmt in ("srt", "vtt"):
            if not cues:
                raise _err("export_not_available",
                           "Aucun sous-titre dans le projet : export "
                           f"{fmt.upper()} impossible, rien écrit.")
            content = (_srt_content(cues) if fmt == "srt"
                       else _vtt_content(cues))
            report = [{"code": "captions_only", "severity": "info",
                       "detail_fr": f"{len(cues)} cues exportées ; "
                                    "timeline/clips non transportés "
                                    f"par {fmt.upper()}."}]
            ext = fmt
        else:
            normalized = dict(timeline)
            normalized["clips"] = clips
            assets = {a.get("id"): a for a in doc.get("assets") or []
                      if isinstance(a, dict)}
            settings = doc.get("settings") or {}
            fps = self._fps({}, settings)
            caption_tracks = [t for t in doc.get("captions") or []
                              if isinstance(t, dict)]
            try:
                outcome = export_interchange(
                    fmt, normalized, assets=assets, fps=fps,
                    captions=caption_tracks)
            except InterchangeError as exc:
                raise _err(exc.code, str(exc)) from exc
            content = outcome.content
            report = [{"code": entry.code, "severity": entry.severity,
                       "detail_fr": entry.message,
                       "clip_id": entry.clip_id, "track": entry.track}
                      for entry in outcome.report]
            ext = {"otio": "otio", "edl": "edl",
                   "fcpxml": "fcpxml"}[fmt]
        data = content.encode("utf-8")
        digest = hashlib.sha256(data).hexdigest()
        export_id = "exp_" + hashlib.sha256(json.dumps(
            {**clean, "sha256": digest}, sort_keys=True).encode()
        ).hexdigest()[:24]
        exports_dir = bundle_dir / "exports"
        final = exports_dir / f"{export_id}.{ext}"
        replayed_file = final.is_file() \
            and _sha256_file(final) == digest
        if not replayed_file:
            _atomic_write(final, data)
        result = {
            "project_id": clean["project_id"],
            "timeline_id": timeline.get("id"),
            "revision": doc.get("revision"),
            "format": fmt,
            "artifact": {
                "artifact_id": export_id, "export_id": export_id,
                "format": fmt, "sha256": "sha256:" + digest,
                "bytes": len(data),
            },
            "loss_report": report,
            "has_losses": any(e["severity"] == "loss" for e in report),
            "cue_count": len(cues),
            "clip_count": len(clips),
            "warnings": warnings,
            "unverified": [
                "Ouverture dans le logiciel cible (Premiere/Resolve/"
                "Final Cut) non prouvée ici",
                "Round-trip import de ce fichier non prouvé",
            ],
        }
        _atomic_write(exports_dir / f"{export_id}.json",
                      (json.dumps({**result, "file_name": final.name},
                                  ensure_ascii=False, indent=2)
                       + "\n").encode("utf-8"))
        return result


def _sanitize_cue_text(text: str) -> str:
    """Texte de cue sûr pour SRT/VTT : pas d'override ASS, pas de
    faux marqueur de timing, lignes bornées."""
    cleaned = re.sub(r"\{[^}]*\}", "", text)
    cleaned = cleaned.replace("-->", "->").replace("\r", " ")
    lines = [line.strip() for line in cleaned.split("\n")
             if line.strip()][:4]
    return "\n".join(lines) or "…"


def _timestamp(seconds: float, *, comma: bool) -> str:
    total_ms = int(round(seconds * 1000))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    sep = "," if comma else "."
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{sep}{ms:03d}"


def _srt_content(cues: list[dict]) -> str:
    blocks = []
    for index, cue in enumerate(cues, 1):
        blocks.append(
            f"{index}\n{_timestamp(cue['start_s'], comma=True)} --> "
            f"{_timestamp(cue['end_s'], comma=True)}\n"
            f"{_sanitize_cue_text(cue['text'])}\n")
    return "\n".join(blocks)


def _vtt_content(cues: list[dict]) -> str:
    blocks = ["WEBVTT\n"]
    for cue in cues:
        blocks.append(
            f"{_timestamp(cue['start_s'], comma=False)} --> "
            f"{_timestamp(cue['end_s'], comma=False)}\n"
            f"{_sanitize_cue_text(cue['text'])}\n")
    return "\n".join(blocks)


def register_render_job(manager: Any, root: str | Path) -> RenderEngine:
    """Enregistre le kind ``render`` (approbation renforcée).

    ``job_start`` direct est refusé par le manager pour ce kind ;
    seul ``render_create`` approuvé passe par ``start_approved``.
    """
    engine = RenderEngine(root)
    manager.register("render", engine.render,
                     approval_level="enhanced",
                     validate=validate_render_params)
    return engine
