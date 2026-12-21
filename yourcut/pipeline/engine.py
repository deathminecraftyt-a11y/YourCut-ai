"""Orchestrateur pipeline : voix -> auto-edit -> scènes -> captions.

Chaque moteur est injecté par l'hôte (processus séparés, poids externes,
transcripteur) : sans moteur pour une étape demandée, échec fermé et
honnête, jamais de faux résultat. Progression monotone, annulation
coopérative entre étapes, échec/annulation = aucun artefact partiel
(le dossier du job est supprimé). Le résultat est une proposition
``pending_approval`` : coupes et captions remappées (ripple) prêtes à
être approuvées puis appliquées par le chemin d'écriture existant.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import threading
import uuid
from pathlib import Path

# Imports absolus (pas ``..``) : ``unittest discover -s yourcut``
# importe ce paquet comme ``pipeline`` de premier niveau, où un import
# relatif parent dépasse le paquet racine et casse la découverte.
from yourcut.core.operations import Operation
from yourcut.engines.scenes.types import SceneJob
from yourcut.engines.silences.types import SilenceJob
from .types import (JobStatus, KeepSegment, PipelineJob, PipelineResult,
                    ProgressEvent, Stage, WordTiming)

_CAPTIONS_JOB = Path(__file__).resolve().parents[1] / "captions" / \
    "captions_job.py"


def _load_captions_job():
    spec = importlib.util.spec_from_file_location(
        "yourcut_captions_job", _CAPTIONS_JOB)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PipelineError(RuntimeError):
    """Échec typé : ``stage`` + message sans chemin ni donnée personnelle."""

    def __init__(self, message, stage=None):
        super().__init__(message)
        self.stage = stage


class PipelineCancelled(PipelineError):
    pass


def map_time(t, cuts):
    """Temps source -> temps timeline éditée (ripple).

    ``cuts`` : [(start_s, end_s)] triées, non chevauchantes. Un instant
    dans une coupe se rabat sur le point de jonction.
    """
    removed = 0.0
    for start, end in cuts:
        if t <= start:
            break
        removed += min(t, end) - start
    return round(t - removed, 6)


def remap_words(words, cuts):
    """Remappe des WordTiming à travers les coupes proposées.

    Mot entièrement dans une coupe : retiré (compté). Mot à cheval :
    borné au bord de la coupe puis remappé. Retourne (mots, retirés).
    """
    if not cuts:
        return list(words), 0
    kept, dropped = [], 0
    for w in words:
        start, end = w.start_s, w.end_s
        for cut_start, cut_end in cuts:
            if cut_start <= start and end <= cut_end:
                start = end = None
                break
            if start < cut_start < end:
                end = cut_start
            elif start < cut_end < end:
                start = cut_end
        if start is None or end <= start:
            dropped += 1
            continue
        new_start, new_end = map_time(start, cuts), map_time(end, cuts)
        if new_end <= new_start:
            dropped += 1
            continue
        kept.append(WordTiming(w.word, new_start, new_end, w.probability))
    return kept, dropped


def build_keep_segments(keep_pairs):
    segments, cursor = [], 0.0
    for start, end in keep_pairs:
        if end - start < 0.001:
            continue
        segments.append(KeepSegment(round(start, 6), round(end, 6),
                                    round(cursor, 6)))
        cursor += end - start
    return segments


class PipelineEngine:
    def __init__(self, output_root, *, voice_engine=None,
                 silences_engine=None, scenes_engine=None,
                 transcriber=None, font_path=None):
        """``transcriber`` : callable(asset_id) -> [WordTiming] (hôte :
        faster-whisper via captions_job.transcribe, jamais bundlé ici).
        ``font_path`` : police de mesure captions (défaut du job)."""
        self.output_root = Path(output_root).resolve()
        self.voice_engine = voice_engine
        self.silences_engine = silences_engine
        self.scenes_engine = scenes_engine
        self.transcriber = transcriber
        self._captions = _load_captions_job()
        self.font_path = font_path or self._captions.DEFAULT_FONT

    # -- helpers ---------------------------------------------------------
    @staticmethod
    def _check_cancel(cancel_event, stage):
        if cancel_event is not None and cancel_event.is_set():
            raise PipelineCancelled("job annulé", stage=stage)

    def _require(self, engine, stage, name):
        if engine is None:
            raise PipelineError(
                f"moteur {name} non configuré par l'hôte : "
                "étape demandée mais inlançable, rien n'a été produit",
                stage=stage)
        return engine

    def _resolve_words(self, job, voice_result, warnings):
        if job.words:
            return list(job.words), "typed_words"
        if self.transcriber is not None:
            words = list(self.transcriber(job.source_asset_id))
            if not words or any(not isinstance(w, WordTiming) for w in words) \
                    or any(b.start_s < a.start_s
                           for a, b in zip(words, words[1:])):
                raise PipelineError(
                    "transcripteur hôte : WordTiming absents ou non triés",
                    stage=Stage.CAPTIONS)
            return words, "transcriber"
        if voice_result is not None and job.voice_job is not None:
            data = self._captions.words_from_windows([{
                "text": job.voice_job.text, "start": 0.0,
                "end": voice_result.duration_s}])
            warnings.append(
                "timings captions provisoires estimés depuis le texte "
                "voix (script_windows_provisional), pas mesurés : "
                "retranscrire la voix générée avant publication")
            return [WordTiming(w["word"], w["start"], w["end"],
                               w.get("probability"))
                    for w in data["words"]], "script_windows_provisional"
        raise PipelineError(
            "captions demandées sans mots typés, sans transcripteur hôte "
            "et sans voix générée : rien à synchroniser",
            stage=Stage.CAPTIONS)

    # -- run ---------------------------------------------------------------
    def run(self, job, consent_document=None, progress=None,
            cancel_event=None, job_id=None):
        if not isinstance(job, PipelineJob):
            raise PipelineError("job must be a PipelineJob")
        job_id = job_id or uuid.uuid4().hex
        if not all(c in "0123456789abcdef" for c in job_id) \
                or not 8 <= len(job_id) <= 64:
            raise PipelineError("invalid job_id")
        stages = job.stages
        done = 0

        def emit(stage, message):
            if progress is not None:
                progress(ProgressEvent(
                    stage, done / len(stages) if stages else 1.0, message))

        out_dir = self.output_root / job_id
        warnings, unverified = [], [
            "approbation humaine requise avant toute application",
            "clip.add ne porte pas source_in_ticks : les keep-segments "
            "restent typés dans le rapport, pas encore des opérations",
        ]
        voice_result = voice_summary = None
        silence_report = None
        cuts, keep_segments = [], []
        duration_source = duration_edited = None
        split_points, captions, captions_qa = [], [], None
        operations, artifacts = [], []
        words_source, dropped = None, 0
        try:
            out_dir.mkdir(parents=True, exist_ok=False)
            emit(None, "job démarré")
            for stage in stages:
                self._check_cancel(cancel_event, stage)
                if stage is Stage.VOICE:
                    engine = self._require(self.voice_engine, stage, "voix")
                    # Consentement validé dans le moteur voix, avant
                    # toute synthèse (Pocket) ; jamais stocké ici.
                    voice_result = engine.run(
                        job.voice_job, consent_document=consent_document)
                    src = Path(voice_result.output_path)
                    if src.is_file():
                        shutil.copyfile(src, out_dir / "voice.wav")
                        artifacts.append("voice.wav")
                    voice_summary = {
                        "engine": voice_result.engine.value,
                        "voice_id": voice_result.voice_id,
                        "voice_profile_id": voice_result.voice_profile_id,
                        "consent_id": voice_result.consent_id,
                        "language": voice_result.language,
                        "duration_s": voice_result.duration_s,
                        "sample_rate": voice_result.sample_rate,
                        "output_sha256": voice_result.output_sha256,
                        "target_loudness_lufs":
                            voice_result.target_loudness_lufs,
                        "ai_voice_disclosure_fr":
                            "Voix générée par IA (YourCut).",
                    }
                    unverified.extend(voice_result.unverified)
                    duration_source = voice_result.duration_s
                elif stage is Stage.AUTO_EDIT:
                    engine = self._require(
                        self.silences_engine, stage, "silences")
                    silence_report = engine.run(SilenceJob(
                        job.source_asset_id, job.silence_params))
                    duration_source = silence_report.duration_s
                    cuts = [(p.start_s, p.end_s)
                            for p in silence_report.proposals]
                    keep_segments = build_keep_segments(
                        silence_report.keep_segments)
                    duration_edited = round(
                        sum(k.duration_s for k in keep_segments), 6)
                    warnings.extend(silence_report.warnings)
                    unverified.extend(silence_report.unverified)
                elif stage is Stage.SCENES:
                    engine = self._require(self.scenes_engine, stage,
                                           "scènes")
                    result = engine.run(job.scene_job)
                    for scene in result.scenes[1:]:
                        t = scene.start_s
                        if any(a < t < b for a, b in cuts):
                            continue  # frontière dans une coupe proposée
                        mapped = map_time(t, cuts)
                        if mapped > 0.05 and (
                                duration_edited is None
                                or mapped < duration_edited - 0.05):
                            split_points.append(mapped)
                    split_points = sorted(set(split_points))
                    warnings.extend(result.warnings)
                    unverified.extend(result.unverified)
                elif stage is Stage.CAPTIONS:
                    words, words_source = self._resolve_words(
                        job, voice_result, warnings)
                    if duration_source is None and words:
                        duration_source = round(
                            max(w.end_s for w in words), 6)
                    if cuts and words_source == \
                            "script_windows_provisional":
                        # Les timings estimés vivent sur la voix générée,
                        # les coupes sur l'asset source : les remapper
                        # l'un dans l'autre serait faux. Exiger des mots
                        # mesurés (transcripteur ou typés).
                        raise PipelineError(
                            "captions provisoires incompatibles avec les "
                            "coupes auto-edit : retranscrire la voix "
                            "générée ou fournir des mots mesurés",
                            stage=stage)
                    words, dropped = remap_words(words, cuts)
                    if dropped:
                        warnings.append(
                            f"{dropped} mot(s) entièrement dans une "
                            "coupe proposée : retirés des captions")
                    if not words:
                        raise PipelineError(
                            "aucun mot ne survit aux coupes proposées",
                            stage=stage)
                    params = job.captions
                    word_dicts = [{
                        "id": f"w{i + 1:04d}", "word": w.word,
                        "start": w.start_s, "end": w.end_s,
                        "probability": w.probability,
                    } for i, w in enumerate(words)]
                    captions, captions_qa = self._captions.chunk(
                        word_dicts, params.width, params.height,
                        self.font_path, max_words=params.max_words,
                        gap_s=params.gap_s, hold_s=params.hold_s,
                        keep_phrases=list(params.keep_phrases),
                        fps=params.fps)
                    # Skill captions : jamais livrer avec un warning
                    # zone sûre ou un chevauchement.
                    if captions_qa["warnings"] or captions_qa["overlaps"]:
                        raise PipelineError(
                            "qa_failed: captions hors zone sûre Shorts "
                            "ou chevauchantes, livraison refusée",
                            stage=stage)
                    source = {"source": words_source,
                              "language": params.language}
                    if words_source == "script_windows_provisional":
                        source["warning"] = (
                            "Timings estimated from sentence windows, "
                            "NOT measured on a voice.")
                    self._captions.export(
                        captions, captions_qa, source, out_dir,
                        params.width, params.height, params.fps)
                    artifacts.extend(["captions.json", "captions.srt",
                                      "captions.vtt"])
                    operations = [Operation("caption.set", {
                        "caption_id": f"cap_{c['id']}",
                        "start_ms": int(round(c["start_s"] * 1000)),
                        "end_ms": int(round(c["end_s"] * 1000)),
                        "text": c["text"],
                    }).to_dict() for c in captions]
                    if duration_edited is None:
                        duration_edited = round(
                            max(c["end_s"] for c in captions), 6)
                done += 1
                emit(stage, f"étape {stage.value} terminée")
                self._check_cancel(cancel_event, stage)
            if not keep_segments and duration_source:
                keep_segments = build_keep_segments(
                    [(0.0, duration_source)])
                if duration_edited is None:
                    duration_edited = duration_source
            result = PipelineResult(
                job_id=job_id, source_asset_id=job.source_asset_id,
                stages=stages, duration_source_s=duration_source,
                duration_edited_s=duration_edited,
                keep_segments=keep_segments,
                cut_proposals=([p.to_dict() for p in
                                silence_report.proposals]
                               if silence_report else []),
                scene_split_points_s=split_points, captions=captions,
                captions_qa=captions_qa, operations=operations,
                voice=voice_summary, words_source=words_source,
                dropped_words=dropped, artifacts=artifacts + ["pipeline.json"],
                warnings=warnings, unverified=sorted(set(unverified)),
                output_dir=str(out_dir))
            core = {k: result.to_dict()[k] for k in (
                "source_asset_id", "stages", "keep_segments",
                "cut_proposals", "scene_split_points_s", "operations",
                "voice")}
            result.plan_hash = "sha256:" + hashlib.sha256(json.dumps(
                core, sort_keys=True, ensure_ascii=False).encode()
            ).hexdigest()
            (out_dir / "pipeline.json").write_text(
                json.dumps(result.to_dict(), ensure_ascii=False,
                           indent=2) + "\n", encoding="utf-8")
            emit(None, "job terminé, en attente d'approbation")
            return result
        except PipelineError:
            shutil.rmtree(out_dir, ignore_errors=True)
            raise
        except Exception as exc:  # moteur hôte : type seul, jamais le chemin
            shutil.rmtree(out_dir, ignore_errors=True)
            raise PipelineError(
                f"échec moteur: {type(exc).__name__}",
                stage=stages[min(done, len(stages) - 1)] if stages else None,
            ) from exc


class PipelineJobs:
    """Registre de jobs en mémoire : submit / status / cancel / wait.

    C'est le modèle de jobs manquant côté MCP (docs/parite/ia.md P0-2),
    sans transport : le serveur local pourra l'exposer en
    ``job_start/status/cancel`` sans changer le contrat. Résultat
    visible seulement en ``succeeded`` ; échec/annulation sans partiel.
    """

    MAX_JOBS = 128

    def __init__(self, engine):
        self.engine = engine
        self._lock = threading.Lock()
        self._jobs = {}

    def submit(self, job, consent_document=None, progress=None):
        if not isinstance(job, PipelineJob):
            raise PipelineError("job must be a PipelineJob")
        job_id = uuid.uuid4().hex
        record = {"status": JobStatus.QUEUED, "events": [],
                  "result": None, "error": None,
                  "cancel": threading.Event(),
                  "done": threading.Event()}

        def on_progress(event):
            with self._lock:
                record["events"].append(event.to_dict())
            if progress is not None:
                progress(event)

        def target():
            nonlocal consent_document
            with self._lock:
                record["status"] = JobStatus.RUNNING
            try:
                record["result"] = self.engine.run(
                    job, consent_document=consent_document,
                    progress=on_progress, cancel_event=record["cancel"],
                    job_id=job_id)
                record["status"] = JobStatus.SUCCEEDED
            except PipelineCancelled as exc:
                record["status"] = JobStatus.CANCELLED
                record["error"] = {"stage": exc.stage.value
                                   if exc.stage else None,
                                   "message": str(exc)}
            except PipelineError as exc:
                record["status"] = JobStatus.FAILED
                record["error"] = {"stage": exc.stage.value
                                   if exc.stage else None,
                                   "message": str(exc)}
            finally:
                consent_document = None  # jamais conservé après le run
                record["done"].set()

        with self._lock:
            active = sum(1 for r in self._jobs.values()
                          if r["status"] in (JobStatus.QUEUED,
                                             JobStatus.RUNNING))
            if active >= self.MAX_JOBS:
                raise PipelineError("trop de jobs actifs")
            finished = [jid for jid, r in self._jobs.items()
                        if r["status"] not in (JobStatus.QUEUED,
                                               JobStatus.RUNNING)]
            for jid in finished[:max(0, len(self._jobs) - self.MAX_JOBS + 1)]:
                del self._jobs[jid]
            self._jobs[job_id] = record
        threading.Thread(target=target, daemon=True,
                         name=f"yourcut-pipeline-{job_id[:8]}").start()
        return job_id

    def _record(self, job_id):
        with self._lock:
            record = self._jobs.get(job_id)
        if record is None:
            raise PipelineError("unknown job_id")
        return record

    def status(self, job_id):
        record = self._record(job_id)
        with self._lock:
            events = list(record["events"])
            status, error, result = (record["status"], record["error"],
                                     record["result"])
        return {
            "job_id": job_id, "status": status.value,
            "progress": events[-1]["fraction"] if events else 0.0,
            "events": events, "error": error,
            "result": result.to_dict() if result is not None else None,
        }

    def cancel(self, job_id):
        record = self._record(job_id)
        if record["status"] in (JobStatus.QUEUED, JobStatus.RUNNING):
            record["cancel"].set()
            return True
        return False

    def wait(self, job_id, timeout_s=60):
        record = self._record(job_id)
        if not record["done"].wait(timeout_s):
            raise PipelineError("job toujours en cours après timeout")
        return self.status(job_id)
