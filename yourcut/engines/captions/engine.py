"""Moteur captions branché au produit : transcription réelle
(faster-whisper, processus séparé dans le venv dédié de l'hôte,
modèle local hors réseau) + burn-in réel (ffmpeg/libass).

Confinement identique aux autres moteurs : asset_id résolu dans un
registre sous assets_root, sorties dans un dossier de job isolé,
échec = dossier supprimé, aucun partiel accepté. QA zone sûre
Shorts non nulle = échec (skill captions : zéro warning exigé).
"""
import hashlib
import json
import math
import shutil
import time
import uuid
from pathlib import Path

from .._confinement import reject_nested_manifest
from .._proc import ProcError, run_bounded, validate_positive_finite
from .types import (BurnInJob, BurnInResult, CaptionSpan, TranscribeJob,
                    TranscribeResult)

_JOB_SCRIPT = (Path(__file__).resolve().parents[2]
               / "captions" / "captions_job.py")
_MAX_OUTPUT_BYTES = 4 * 1024**3
_MAX_TRANSCRIBE_DIR_BYTES = 256 * 1024**2  # words/captions/srt/vtt
_MAX_CAPTIONS_JSON_BYTES = 16 * 1024**2
_MAX_CAPTION_SPANS = 10_000  # same bound as BurnInJob


class CaptionsError(RuntimeError):
    pass


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024**2), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _ass_time(ms):
    cs = int(round(ms / 10))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_escape(text):
    # Neutralise les balises ASS et les retours ligne forcés.
    return (text.replace("\\", " ").replace("{", "(").replace("}", ")")
            .replace("\r", " ").replace("\n", " ").strip())


def caption_preset_style(style, width, height):
    """Valeurs ASS d'un preset fermé (source unique L9).

    Consommé par build_ass (burn-in) et jobs_render._ass_content
    (timeline) : un seul rendu, test de parité à l'appui.
    Dimensions bornées comme TranscribeJob/burn-in (16..16384) :
    la police du preset est un % de la hauteur (skill captions),
    pas la borne explicite 12..200 px des cues."""
    for _name, _dim in (("width", width), ("height", height)):
        if isinstance(_dim, bool) or not isinstance(_dim, int) \
                or not 16 <= _dim <= 16384:
            raise CaptionsError(
                f"{_name} hors bornes [16, 16384]: {_dim!r}")
    if style == "shorts-quantum":
        font_size = max(12, round(height * 0.032))
        return {"font_name": "Arial Black", "font_size": font_size,
                "outline": max(2, round(font_size * 0.09)),
                "shadow": max(2, round(font_size * 0.06)),
                "alignment": 5, "margin_v": 0,
                "margin_lr": round(width * 0.16),
                "pos": f"{{\\pos({width // 2},"
                       f"{round(height * 0.715)})}}",
                "uppercase": True}
    if style == "broadcast":
        font_size = max(12, round(height * 0.042))
        return {"font_name": "Arial Black", "font_size": font_size,
                "outline": max(2, round(font_size * 0.07)),
                "shadow": 1, "alignment": 2,
                "margin_v": round(height * 0.04),
                "margin_lr": round(width * 0.16),
                "pos": "", "uppercase": False}
    raise CaptionsError(f"style_preset hors catalogue: {style!r}")


def whisper_snapshot_present(model_dir, model):
    """Snapshot local faster-whisper présent pour ``model`` ?

    Layout cache HF : models--Systran--faster-whisper-<model>/
    snapshots/<rév>/model.bin. Aucun téléchargement, lecture seule."""
    if not model_dir:
        return False
    repo = (Path(model_dir)
            / f"models--Systran--faster-whisper-{model}"
            / "snapshots")
    try:
        return any((snap / "model.bin").is_file()
                   for snap in repo.iterdir() if snap.is_dir())
    except OSError:
        return False


def build_ass(captions, width, height, style="shorts-quantum"):
    """ASS au style du skill captions (shorts-quantum) ou broadcast.

    shorts-quantum : blanc majuscules, contour noir, ombre dure,
    milieu des capitales à 71,5 % de la hauteur (\\pos + alignment 5),
    police 3,2 % de la hauteur. broadcast : bas centré classique.
    """
    preset = caption_preset_style(style, width, height)
    font_size = preset["font_size"]
    outline, shadow = preset["outline"], preset["shadow"]
    alignment, margin_v = preset["alignment"], preset["margin_v"]
    pos, uppercase = preset["pos"], preset["uppercase"]
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 2",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, "
        "SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, "
        "MarginV, Encoding",
        f"Style: YourCut,{preset['font_name']},{font_size},"
        f"&H00FFFFFF,"
        f"&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,"
        f"{outline},{shadow},{alignment},"
        f"{preset['margin_lr']},{preset['margin_lr']},{margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text",
    ]
    for span in captions:
        text = _ass_escape(span.text)
        if uppercase:
            text = text.upper()
        lines.append(
            f"Dialogue: 0,{_ass_time(span.start_ms)},"
            f"{_ass_time(span.end_ms)},YourCut,,0,0,0,,{pos}{text}")
    return "\n".join(lines) + "\n"


class CaptionsEngine:
    def __init__(self, assets_root, jobs_root, registry, *,
                 python_bin=None, model_dir=None,
                 ffmpeg_bin="ffmpeg", ffprobe_bin="ffprobe",
                 timeout_s=1800):
        """``python_bin`` : python du venv captions dédié (faster-
        whisper) provisionné par l'hôte ; sans lui la transcription
        est refusée explicitement (rien n'est téléchargé/installé).
        ``model_dir`` : cache local des poids Whisper."""
        self.assets_root = Path(assets_root).resolve()
        self.jobs_root = Path(jobs_root).resolve()
        self.registry = dict(registry)
        self.python_bin = str(python_bin) if python_bin else None
        self.model_dir = str(model_dir) if model_dir else None
        self.ffmpeg_bin = ffmpeg_bin
        self.ffprobe_bin = ffprobe_bin
        self.timeout_s = validate_positive_finite("timeout_s", timeout_s)

    def _resolve(self, asset_id):
        if asset_id not in self.registry:
            raise CaptionsError("unknown asset_id")
        path = (self.assets_root / self.registry[asset_id]).resolve()
        if not path.is_relative_to(self.assets_root):
            raise CaptionsError("asset escapes assets_root")
        if not path.is_file():
            raise CaptionsError("asset file missing")
        try:
            reject_nested_manifest(path)
        except ValueError as exc:
            raise CaptionsError(str(exc)) from None
        return path

    def _job_dir(self):
        job_dir = self.jobs_root / uuid.uuid4().hex
        job_dir.mkdir(parents=True)
        return job_dir

    # -- transcription --------------------------------------------------
    def transcribe(self, job):
        if not isinstance(job, TranscribeJob):
            raise CaptionsError("job must be a TranscribeJob")
        if not self.python_bin or not Path(self.python_bin).is_file():
            raise CaptionsError(
                "venv captions non provisionné: python_bin manquant "
                "(faster-whisper dédié requis, rien n'est installé)")
        if not self.model_dir or not Path(self.model_dir).is_dir():
            raise CaptionsError(
                "poids Whisper non provisionnés: model_dir "
                "obligatoire (YOURCUT_CAPTIONS_MODEL_DIR), rien "
                "n'est téléchargé")
        if not whisper_snapshot_present(self.model_dir, job.model):
            raise CaptionsError(
                f"modèle Whisper {job.model!r} non provisionné "
                "localement (snapshot absent du model_dir) : "
                "refus, rien n'est téléchargé")
        audio = self._resolve(job.asset_id)
        script = (self._resolve(job.script_asset_id)
                  if job.script_asset_id else None)
        job_dir = self._job_dir()
        started = time.monotonic()
        try:
            args = [self.python_bin, str(_JOB_SCRIPT), "transcribe",
                    str(audio), "--out-dir", str(job_dir),
                    "--model", job.model, "--language", job.language,
                    "--width", str(job.width),
                    "--height", str(job.height),
                    "--fps", str(job.fps)]
            args += ["--model-dir", self.model_dir]
            if script:
                args += ["--script", str(script)]
            for keep in job.keep_phrases:
                args += ["--keep", keep]
            if job.offset_ms:
                args += ["--offset-s", str(job.offset_ms / 1000)]
            try:
                proc = run_bounded(
                    args, timeout_s=self.timeout_s,
                    # Worker writes into job_dir: bound the aggregate
                    # during the run, not after a disk fill.
                    watch_dirs=[(job_dir, _MAX_TRANSCRIBE_DIR_BYTES)],
                    env_extra={"HF_HUB_OFFLINE": "1",
                               "TRANSFORMERS_OFFLINE": "1"})
            except (ProcError, OSError) as exc:
                raise CaptionsError(
                    f"transcription impossible: {type(exc).__name__}"
                ) from None
            if proc.returncode != 0:
                tail = (proc.stderr or proc.stdout or "").strip()[-300:]
                raise CaptionsError(
                    f"transcription refusée (code {proc.returncode}): "
                    f"{tail}")
            captions_path = job_dir / "captions.json"
            if captions_path.is_symlink() \
                    or captions_path.stat().st_size \
                    > _MAX_CAPTIONS_JSON_BYTES:
                raise CaptionsError("captions.json trop grand: refus")
            with open(captions_path, "rb") as handle:
                raw = handle.read(_MAX_CAPTIONS_JSON_BYTES + 1)
            if len(raw) > _MAX_CAPTIONS_JSON_BYTES:
                raise CaptionsError("captions.json trop grand: refus")
            doc = json.loads(raw.decode("utf-8"))
            if not isinstance(doc.get("captions"), list) \
                    or len(doc["captions"]) > _MAX_CAPTION_SPANS:
                raise CaptionsError("nombre de captions hors bornes")
            qa = doc.get("qa", {})
            if qa.get("warnings") or qa.get("overlaps"):
                raise CaptionsError(
                    "QA captions non nulle (zone sûre/chevauchement): "
                    "refus fail-closed")
            try:
                captions = [
                    CaptionSpan(
                        start_ms=int(round(float(c["start_s"]) * 1000)),
                        end_ms=int(round(float(c["end_s"]) * 1000)),
                        text=c["text"])
                    for c in doc["captions"]
                    if math.isfinite(float(c["start_s"]))
                    and math.isfinite(float(c["end_s"]))]
            except (ValueError, TypeError, KeyError, OverflowError):
                raise CaptionsError(
                    "captions du worker invalides/non finies") from None
            if len(captions) != len(doc["captions"]):
                raise CaptionsError("captions du worker non finies")
            if not captions:
                raise CaptionsError("aucune caption produite")
            files = {name: str(job_dir / name) for name in
                     ("words.json", "captions.json", "captions.srt",
                      "captions.vtt")
                     if (job_dir / name).is_file()}
            return TranscribeResult(
                asset_id=job.asset_id, language=job.language,
                captions=captions, qa=qa, output_dir=str(job_dir),
                files=files,
                duration_ms=int((time.monotonic() - started) * 1000),
                unverified=[
                    "exactitude de transcription non relue par un "
                    "humain (script d'alignement recommandé)"])
        except BaseException:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise

    # -- burn-in ---------------------------------------------------------
    def _probe(self, path):
        try:
            proc = run_bounded(
                [self.ffprobe_bin, "-v", "error", "-print_format",
                 "json", "-show_streams", "-show_format",
                 "-protocol_whitelist", "file", str(path)],
                timeout_s=60)
        except (ProcError, OSError) as exc:
            raise CaptionsError(
                f"ffprobe impossible: {type(exc).__name__}") from None
        if proc.returncode != 0:
            raise CaptionsError("ffprobe a refusé le média")
        return json.loads(proc.stdout)

    def burn_in(self, job):
        if not isinstance(job, BurnInJob):
            raise CaptionsError("job must be a BurnInJob")
        video = self._resolve(job.video_asset_id)
        probe = self._probe(video)
        stream = next((s for s in probe.get("streams", [])
                       if s.get("codec_type") == "video"), None)
        if stream is None:
            raise CaptionsError("asset sans piste vidéo")
        width, height = int(stream["width"]), int(stream["height"])
        if not 16 <= width <= 16384 or not 16 <= height <= 16384:
            raise CaptionsError("dimensions vidéo hors bornes")
        src_duration = float(probe.get("format", {}).get("duration", 0))
        if not math.isfinite(src_duration) or src_duration < 0:
            raise CaptionsError("durée source non finie")
        job_dir = self._job_dir()
        started = time.monotonic()
        try:
            (job_dir / "captions.ass").write_text(
                build_ass(job.captions, width, height, job.style),
                encoding="utf-8")
            output = job_dir / f"{job.output_name}.mp4"
            # cwd = job_dir + nom relatif : aucun échappement de
            # chemin dans le filtergraph libass.
            args = [self.ffmpeg_bin, "-nostdin", "-v", "error",
                    "-protocol_whitelist", "file",
                    "-i", str(video),
                    "-vf", "ass=captions.ass",
                    "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "18", "-pix_fmt", "yuv420p",
                    "-c:a", "copy", "-movflags", "+faststart",
                    "-y", str(output)]
            try:
                proc = run_bounded(
                    args, timeout_s=self.timeout_s, cwd=job_dir,
                    watch_files=[(output, _MAX_OUTPUT_BYTES)])
            except (ProcError, OSError) as exc:
                raise CaptionsError(
                    f"burn-in impossible: {type(exc).__name__}") from None
            if proc.returncode != 0 or not output.is_file() \
                    or output.stat().st_size == 0:
                tail = (proc.stderr or "").strip()[-300:]
                raise CaptionsError(
                    f"burn-in refusé (code {proc.returncode}): {tail}")
            out_probe = self._probe(output)
            out_stream = next(
                (s for s in out_probe.get("streams", [])
                 if s.get("codec_type") == "video"), None)
            out_duration = float(
                out_probe.get("format", {}).get("duration", 0))
            if out_stream is None or not math.isfinite(out_duration) \
                    or out_duration <= 0:
                raise CaptionsError("sortie burn-in illisible")
            if src_duration and abs(out_duration - src_duration) > 1.0:
                raise CaptionsError(
                    "durée de sortie incohérente avec la source")
            return BurnInResult(
                video_asset_id=job.video_asset_id,
                output_path=str(output), width=width, height=height,
                duration_s=out_duration,
                caption_count=len(job.captions),
                size_bytes=output.stat().st_size,
                output_sha256=_sha256_file(output),
                duration_ms=int((time.monotonic() - started) * 1000),
                unverified=[
                    "rendu visuel des captions non relu en images "
                    "par un humain dans ce job"])
        except BaseException:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise
