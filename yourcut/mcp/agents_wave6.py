"""Lot wave6 agents (2026-12-27) — IDs 659, 660, 661, 662,
664, 665. Agents locaux déterministes EXÉCUTÉS (pas des plans).

Branchés SANS nouvel outil, comme opérations ``ai_operation`` de
l'outil d'écriture existant ``yourcut.publish_metadata_generate``
(approbation humaine signée avant toute exécution, comme les
lots 33/z09). Aucun LLM, aucun cloud, aucun service externe :
chaque agent analyse le projet test réel (document bundle +
médias décodés par ffmpeg), produit un résultat vérifiable
(timeline variante persistée dans le bundle et/ou artefact
publié hash relu) et rapporte des mesures relues sur le
résultat, pas déclarées.

- 659 réalisateur : brief + structure en 3 actes (accroche /
  développement / conclusion) calculée sur la durée réelle de
  la timeline, découpage persisté (clips scindés aux frontières
  d'actes, ``agent_act``), storyboard JSON artefact.
- 660 monteur : silences mesurés sur l'asset (ffmpeg
  silencedetect) retirés, timeline montée persistée contiguë,
  durée avant/après mesurée ; sans silence, trous entre clips
  refermés.
- 661 coloriste : moyenne RGB mesurée sur image décodée, gains
  de balance des blancs calculés, image corrigée rendue et
  remesurée (écart entre canaux réduit), timeline persistée
  avec effet ``color`` (temperature/tint/saturation bornés).
- 662 sound designer : RMS/crête mesurés, gain vers la cible
  -18 dBFS RMS, SFX synthétisé localement (riser sinusoïdal),
  mixage ducké rendu WAV et remesuré, timeline persistée
  (gain_db + piste SFX référençant l'asset publié).
- 664 vérification : contrôles réellement exécutés sur les
  fichiers du bundle (hash assets relus, chevauchements/trous
  par piste, captions dans la durée, références d'effets),
  verdict mesuré, rapport JSON artefact ; aucune correction
  appliquée (validation humaine si bloqueur).
- 665 orchestration : tâches rôles fermés triées
  topologiquement puis EXÉCUTÉES séquentiellement dans
  l'ordre, chaque agent produisant son résultat persisté,
  vérification incluse ou signalée absente ; par défaut
  (agent_approval_mode=single) une seule approbation humaine
  couvre la liste exacte figée des tâches ; en option
  per_task, approved_agent_task_ids fige la sélection exacte
  par tâche couverte par l'approbation signée, les tâches non
  approuvées ne sont pas exécutées (skipped_not_approved) et
  une dépendance non approuvée est refusée avant approbation
  (approuver tâche par tâche = un appel approuvé par
  sélection, pas de pause humaine au milieu d'un appel).
  Le rôle captions (663, moteur séparé) est refusé avant
  approbation : hors lot.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

__all__ = ["OPERATIONS", "AgentWave6Error",
           "validate_operation", "execute_operation"]

TICKS = 254_016_000_000
_ROLES = ("director", "editor", "colorist", "sound",
          "verification")
OPERATIONS: dict[str, dict[str, Any]] = {
    "agent_director_run": {
        "matrix_id": 659, "role": "director", "kinds": None,
        "label_fr": "Agent réalisateur"},
    "agent_editor_run": {
        "matrix_id": 660, "role": "editor",
        "kinds": ("audio", "video"), "label_fr": "Agent monteur"},
    "agent_colorist_run": {
        "matrix_id": 661, "role": "colorist",
        "kinds": ("video", "image"),
        "label_fr": "Agent coloriste"},
    "agent_sound_design_run": {
        "matrix_id": 662, "role": "sound",
        "kinds": ("audio", "video"),
        "label_fr": "Agent sound designer"},
    "agent_verification_run": {
        "matrix_id": 664, "role": "verification", "kinds": None,
        "label_fr": "Agent de vérification"},
    "agents_orchestrate_run": {
        "matrix_id": 665, "role": "orchestration",
        "kinds": ("video",),
        "label_fr": "Orchestration de plusieurs agents"},
}
_ROLE_OP = {meta["role"]: op for op, meta in OPERATIONS.items()
            if meta["role"] in _ROLES}


class AgentWave6Error(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _invalid(message: str) -> AgentWave6Error:
    return AgentWave6Error("invalid_argument", message)


# ---------------------------------------------------------------------------
# Document projet
# ---------------------------------------------------------------------------

def _timelines(doc: Mapping) -> list[dict]:
    return [t for t in doc.get("timelines") or []
            if isinstance(t, dict)]


def _main_timeline(doc: Mapping) -> dict | None:
    for timeline in _timelines(doc):
        if timeline.get("clips"):
            return timeline
    return None


def _clips(timeline: Mapping) -> list[dict]:
    return [c for c in timeline.get("clips") or []
            if isinstance(c, dict)]


def _clip_end_s(clip: Mapping) -> float:
    return ((clip.get("start_ticks") or 0)
            + (clip.get("duration_ticks") or 0)) / TICKS


def _duration_s(doc: Mapping) -> float:
    ends = [_clip_end_s(c) for t in _timelines(doc)
            for c in _clips(t)]
    return round(max(ends), 3) if ends else 0.0


def _cues(doc: Mapping) -> list[dict]:
    out = []
    for track in doc.get("captions") or []:
        if not isinstance(track, dict):
            continue
        for cue in track.get("cues") or []:
            if isinstance(cue, dict) and cue.get("text"):
                out.append({
                    "text": str(cue["text"]).strip(),
                    "start_s": round(
                        (cue.get("start_ticks") or 0) / TICKS, 3),
                    "end_s": round(
                        (cue.get("end_ticks") or 0) / TICKS, 3)})
    return sorted(out, key=lambda c: c["start_s"])


def _persist(bundle: Path, doc: dict, params: Mapping,
             label: str, op: str) -> int:
    """Mutation bundle atomique : révision +1, historique append."""
    revision = doc.get("revision")
    new_revision = revision + 1 if isinstance(revision, int) \
        else revision
    doc["revision"] = new_revision
    history = doc.get("history")
    if isinstance(history, dict):
        operations = history.get("operations")
        if not isinstance(operations, list):
            operations = []
            history["operations"] = operations
        operations.append({
            "id": f"op_wave6_{op}_{new_revision}",
            "revision_after": new_revision, "label": label,
            "created_at": datetime.now(timezone.utc).isoformat()})
    fd, tmp_name = tempfile.mkstemp(
        dir=bundle, prefix=".tmp-wave6-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(doc, handle, ensure_ascii=False)
        os.replace(tmp_name, bundle / "yourcut.json")
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
    return new_revision


def _add_timeline(doc: dict, params: Mapping, role: str,
                  name: str, clips: list[dict]) -> str:
    timeline_id = (f"tl_wave6_{role}_"
                   f"{params['expected_revision']}")
    existing = {t.get("id") for t in _timelines(doc)}
    suffix = 1
    while timeline_id in existing:
        suffix += 1
        timeline_id = (f"tl_wave6_{role}_"
                       f"{params['expected_revision']}_{suffix}")
    doc.setdefault("timelines", []).append({
        "id": timeline_id, "name": name,
        "sequence_id": f"seq_{timeline_id}", "clips": clips})
    return timeline_id


def _write_json(work: Path, name: str, payload: dict) -> Path:
    path = work / name
    path.write_text(json.dumps(payload, ensure_ascii=False,
                               indent=2), encoding="utf-8")
    return path


def _ffmpeg(args: list[str], *, timeout: int = 300) -> bytes:
    proc = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", *args],
        capture_output=True, timeout=timeout)
    if proc.returncode != 0:
        raise AgentWave6Error(
            "engine_failed",
            "ffmpeg a échoué : "
            + proc.stderr.decode("utf-8", "replace")[-400:])
    return proc.stdout


# ---------------------------------------------------------------------------
# Validation (avant approbation)
# ---------------------------------------------------------------------------

def validate_operation(params: dict, doc: Mapping,
                       resolve: Callable, probe: Callable) -> dict:
    op = params["ai_operation"]
    meta = OPERATIONS[op]
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise AgentWave6Error(
            "engine_unavailable",
            f"{op} : ffmpeg/ffprobe absent, agent local "
            "impossible sur cette machine.")
    if meta["role"] in ("director", "editor", "colorist",
                        "sound") and not _main_timeline(doc):
        raise _invalid(
            f"{op} : aucune timeline avec clips dans le projet, "
            "rien à traiter.")
    if op != "agents_orchestrate_run" and (
            params.get("agent_approval_mode") is not None
            or params.get("approved_agent_task_ids") is not None):
        raise _invalid(
            f"{op} : agent_approval_mode/"
            "approved_agent_task_ids réservés à "
            "agents_orchestrate_run (665).")
    brief = (params.get("text") or "").strip()
    if len(brief) > 500:
        raise _invalid(f"{op} : text (brief) > 500 caractères.")
    assets: dict[str, Any] = {}
    frozen: dict[str, Any] = {"brief_fr": brief}
    if meta["kinds"]:
        asset_id = params.get("asset_id")
        if not asset_id:
            raise _invalid(f"{op} : asset_id requis.")
        assets["source"] = resolve(asset_id, meta["kinds"])
        info = probe(assets["source"][2])
        assets["probe"] = info
        frozen["source_kind"] = assets["source"][0].get("kind")
        frozen["source_duration_s"] = round(
            float(info.duration_s or 0.0), 3)
        if frozen["source_duration_s"] < 0.5:
            raise _invalid(f"{op} : asset trop court (< 0,5 s).")
    if op == "agents_orchestrate_run":
        tasks = params.get("agent_tasks")
        if tasks:
            from yourcut.mcp.ai_library_ops import (
                AiLibraryError, orchestrate_agents)
            try:
                plan = orchestrate_agents(tasks)
            except AiLibraryError as exc:
                raise AgentWave6Error(exc.code, str(exc)) from exc
            ordered = plan["orchestration"]
            roles = [t["role"] for t in ordered]
            if "captions" in roles:
                raise _invalid(
                    "agents_orchestrate_run : rôle captions "
                    "(663) refusé, moteur séparé hors lot wave6.")
            if len(set(roles)) != len(roles):
                raise _invalid(
                    "agents_orchestrate_run : un rôle au maximum "
                    "une fois par orchestration.")
            frozen["roles"] = roles
            frozen["waves"] = plan["waves"]
            frozen["tasks"] = [{
                "task_id": t["task_id"], "role": t["role"],
                "depends_on": list(t["depends_on"])}
                for t in ordered]
        else:
            frozen["roles"] = list(_ROLES)
            frozen["waves"] = [[role] for role in _ROLES]
            frozen["tasks"] = [{
                "task_id": role, "role": role,
                "depends_on": []} for role in _ROLES]
        # Approbation par tâche OPTIONNELLE (défaut single =
        # comportement historique inchangé). per_task : la
        # sélection exacte approved_agent_task_ids est figée
        # dans les paramètres couverts par l'approbation signée ;
        # seules ces tâches s'exécutent, les autres sont
        # signalées skipped_not_approved. Refus AVANT demande
        # d'approbation si la sélection est absente/vide/
        # dupliquée/inconnue ou si une dépendance d'une tâche
        # approuvée n'est pas elle-même approuvée.
        mode = params.get("agent_approval_mode") or "single"
        approved = params.get("approved_agent_task_ids")
        frozen["approval_mode"] = mode
        if mode == "single":
            if approved is not None:
                raise _invalid(
                    "agents_orchestrate_run : "
                    "approved_agent_task_ids exige "
                    "agent_approval_mode=per_task.")
            frozen["approved_task_ids"] = [
                t["task_id"] for t in frozen["tasks"]]
        else:
            if not tasks:
                raise _invalid(
                    "agents_orchestrate_run : per_task exige "
                    "agent_tasks explicites (task_id par tâche).")
            if not approved:
                raise _invalid(
                    "agents_orchestrate_run : per_task exige "
                    "approved_agent_task_ids non vide.")
            if len(set(approved)) != len(approved):
                raise _invalid(
                    "agents_orchestrate_run : "
                    "approved_agent_task_ids dupliqués refusés.")
            known = {t["task_id"]: t for t in frozen["tasks"]}
            unknown = [tid for tid in approved
                       if tid not in known]
            if unknown:
                raise _invalid(
                    "agents_orchestrate_run : tâches approuvées "
                    f"inconnues : {', '.join(unknown)}.")
            approved_set = set(approved)
            for tid in approved:
                missing = [d for d in known[tid]["depends_on"]
                           if d not in approved_set]
                if missing:
                    raise _invalid(
                        "agents_orchestrate_run : tâche "
                        f"{tid} approuvée sans sa dépendance "
                        f"{', '.join(missing)} (approuver aussi "
                        "la dépendance ou retirer la tâche).")
            # Ordre d'exécution = ordre topologique figé, pas
            # l'ordre de la sélection.
            frozen["approved_task_ids"] = [
                t["task_id"] for t in frozen["tasks"]
                if t["task_id"] in approved_set]
        frozen["skipped_task_ids"] = [
            t["task_id"] for t in frozen["tasks"]
            if t["task_id"] not in set(
                frozen["approved_task_ids"])]
        executed_roles = [
            t["role"] for t in frozen["tasks"]
            if t["task_id"] in set(frozen["approved_task_ids"])]
        frozen["verification_included"] = \
            "verification" in executed_roles
    params["wave6_frozen"] = frozen
    return assets


# ---------------------------------------------------------------------------
# 659 réalisateur
# ---------------------------------------------------------------------------

def _run_director(params, bundle, doc, work, publish):
    timeline = _main_timeline(doc)
    clips = sorted(_clips(timeline),
                   key=lambda c: c.get("start_ticks") or 0)
    total_s = max(_clip_end_s(c) for c in clips)
    bounds = [0.0, round(total_s * 0.15, 3),
              round(total_s * 0.85, 3), round(total_s, 3)]
    acts = [{"act": name, "start_s": bounds[i],
             "end_s": bounds[i + 1],
             "duration_s": round(bounds[i + 1] - bounds[i], 3)}
            for i, name in enumerate(
                ("accroche", "developpement", "conclusion"))]
    new_clips, shots = [], []
    for index, clip in enumerate(clips):
        start_s = (clip.get("start_ticks") or 0) / TICKS
        end_s = _clip_end_s(clip)
        cuts = [start_s] + [b for b in bounds[1:-1]
                            if start_s < b < end_s] + [end_s]
        speed = clip.get("speed") or 1
        speed = float(speed) if isinstance(
            speed, (int, float)) and speed > 0 else 1.0
        for part, (seg_start, seg_end) in enumerate(
                zip(cuts, cuts[1:])):
            if seg_end - seg_start <= 0.001:
                continue
            act = next(a["act"] for a in acts
                       if seg_start < a["end_s"]
                       or a is acts[-1])
            new_clip = copy.deepcopy(clip)
            new_clip["id"] = (f"clip_wave6_director_{index}_"
                              f"{part}")
            new_clip["start_ticks"] = int(seg_start * TICKS)
            new_clip["duration_ticks"] = int(
                (seg_end - seg_start) * TICKS)
            new_clip["source_in_ticks"] = int(
                (clip.get("source_in_ticks") or 0)
                + (seg_start - start_s) * speed * TICKS)
            new_clip["agent_act"] = act
            new_clips.append(new_clip)
            shots.append({
                "clip_id": new_clip["id"], "act": act,
                "start_s": round(seg_start, 3),
                "end_s": round(seg_end, 3),
                "asset": clip.get("asset"),
                "captions": [c["text"] for c in _cues(doc)
                             if c["start_s"] < seg_end
                             and c["end_s"] > seg_start]})
    new_doc = copy.deepcopy(doc)
    timeline_id = _add_timeline(
        new_doc, params, "director",
        "Agent réalisateur : découpage 3 actes", new_clips)
    revision = _persist(bundle, new_doc, params,
                        "Agent réalisateur (659)",
                        "agent_director_run")
    payload = {
        "brief_fr": params["wave6_frozen"].get("brief_fr") or "",
        "acts": acts, "shots": shots,
        "timeline_id": timeline_id, "revision": revision,
        "duration_s": round(total_s, 3),
        "clips_before": len(clips),
        "clips_after": len(new_clips),
        "acts_cover_duration_s": round(
            sum(a["duration_s"] for a in acts), 3),
        "pacing_clips_per_min": round(
            len(new_clips) / max(total_s, 0.001) * 60, 2),
        "captions_cues": len(_cues(doc))}
    artifact = publish(
        _write_json(work, "director_storyboard.json", payload),
        "agent_director_storyboard", "json",
        {"matrix_id": 659, "clips_after": len(new_clips)})
    return payload, [artifact], new_doc


# ---------------------------------------------------------------------------
# 660 monteur
# ---------------------------------------------------------------------------

def _silences(path: Path, duration_s: float) -> list[dict]:
    proc = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(path),
         "-af", "silencedetect=noise=-40dB:d=0.4",
         "-f", "null", "-"], capture_output=True, text=True,
        timeout=300)
    starts = [float(v) for v in re.findall(
        r"silence_start: ([\d.]+)", proc.stderr)]
    ends = [float(v) for v in re.findall(
        r"silence_end: ([\d.]+)", proc.stderr)]
    out = []
    for i, start in enumerate(starts):
        end = ends[i] if i < len(ends) else duration_s
        out.append({"start_s": round(start, 3),
                    "end_s": round(min(end, duration_s), 3)})
    return [s for s in out if s["end_s"] - s["start_s"] >= 0.4]


def _run_editor(params, bundle, doc, assets, work, publish):
    source = assets["source"][2]
    asset_id = params["asset_id"]
    duration_s = params["wave6_frozen"]["source_duration_s"]
    silences = _silences(source, duration_s)
    timeline = _main_timeline(doc)
    before_s = _duration_s(doc)
    new_clips = []
    if silences:
        segments, cursor = [], 0.0
        for silence in silences:
            if silence["start_s"] - cursor >= 0.2:
                segments.append((cursor, silence["start_s"]))
            cursor = max(cursor, silence["end_s"])
        if duration_s - cursor >= 0.2:
            segments.append((cursor, duration_s))
        if not segments:
            raise AgentWave6Error(
                "media_unreadable",
                "agent_editor_run : asset entièrement silencieux, "
                "aucun segment à monter.")
        position = 0.0
        for index, (seg_start, seg_end) in enumerate(segments):
            new_clips.append({
                "id": f"clip_wave6_editor_{index}", "track": "V1",
                "asset": asset_id,
                "start_ticks": int(position * TICKS),
                "source_in_ticks": int(seg_start * TICKS),
                "duration_ticks": int(
                    (seg_end - seg_start) * TICKS),
                "speed": 1, "effects": [], "gain_db": 0})
            position += seg_end - seg_start
        method = "silences_mesures_retires"
    else:
        position = 0
        for index, clip in enumerate(sorted(
                _clips(timeline),
                key=lambda c: c.get("start_ticks") or 0)):
            new_clip = copy.deepcopy(clip)
            new_clip["id"] = f"clip_wave6_editor_{index}"
            new_clip["start_ticks"] = position
            position += clip.get("duration_ticks") or 0
            new_clips.append(new_clip)
        method = "trous_refermes_sans_silence_detecte"
    after_s = round(max(_clip_end_s(c) for c in new_clips), 3)
    gaps = []
    ordered = sorted(new_clips,
                     key=lambda c: c["start_ticks"])
    for prev, nxt in zip(ordered, ordered[1:]):
        gaps.append(round(
            (nxt["start_ticks"] - prev["start_ticks"]
             - prev["duration_ticks"]) / TICKS, 3))
    new_doc = copy.deepcopy(doc)
    timeline_id = _add_timeline(
        new_doc, params, "editor",
        "Agent monteur : montage resserré", new_clips)
    revision = _persist(bundle, new_doc, params,
                        "Agent monteur (660)", "agent_editor_run")
    payload = {
        "method": method, "silences": silences,
        "timeline_id": timeline_id, "revision": revision,
        "duration_before_s": before_s,
        "duration_after_s": after_s,
        "removed_s": round(before_s - after_s, 3),
        "clips_after": len(new_clips),
        "max_gap_after_s": max(gaps) if gaps else 0.0}
    artifact = publish(
        _write_json(work, "editor_report.json", payload),
        "agent_editor_report", "json",
        {"matrix_id": 660, "removed_s": payload["removed_s"]})
    return payload, [artifact], new_doc


# ---------------------------------------------------------------------------
# 661 coloriste
# ---------------------------------------------------------------------------

def _mean_rgb_raw(path: Path, at_s: float | None) -> list[float]:
    args = []
    if at_s is not None:
        args += ["-ss", f"{at_s:.3f}"]
    args += ["-i", str(path), "-frames:v", "1",
             "-vf", "scale=64:36", "-f", "rawvideo",
             "-pix_fmt", "rgb24", "-"]
    raw = _ffmpeg(args)
    count = len(raw) // 3
    if count == 0:
        raise AgentWave6Error(
            "media_unreadable",
            "agent_colorist_run : image illisible.")
    return [round(sum(raw[i::3][:count]) / count, 2)
            for i in range(3)]


def _run_colorist(params, bundle, doc, assets, work, publish):
    source = assets["source"][2]
    kind = params["wave6_frozen"].get("source_kind")
    at_s = 0.5 if kind == "video" else None
    before = _mean_rgb_raw(source, at_s)
    target = sum(before) / 3.0
    gains = [max(0.5, min(2.0, target / max(channel, 1.0)))
             for channel in before]
    corrected = work / "colorist_corrected.png"
    args = []
    if at_s is not None:
        args += ["-ss", f"{at_s:.3f}"]
    args += ["-i", str(source), "-frames:v", "1",
             "-vf", (f"colorchannelmixer=rr={gains[0]:.4f}:"
                     f"gg={gains[1]:.4f}:bb={gains[2]:.4f},"
                     "eq=saturation=1.05"),
             str(corrected)]
    _ffmpeg(args)
    after = _mean_rgb_raw(corrected, None)
    temperature = round(max(-1.0, min(
        1.0, (before[0] - before[2]) / 128.0)), 4)
    tint = round(max(-1.0, min(
        1.0, (before[1] - (before[0] + before[2]) / 2) / 128.0)),
        4)
    color_params = {"temperature": -temperature, "tint": -tint,
                    "saturation_amount": 1.05,
                    "brightness": 0.0, "contrast": 0.0}
    timeline = _main_timeline(doc)
    new_doc = copy.deepcopy(doc)
    new_clips = []
    for index, clip in enumerate(_clips(timeline)):
        new_clip = copy.deepcopy(clip)
        new_clip["id"] = f"clip_wave6_colorist_{index}"
        effect_id = f"fx_wave6_colorist_{index}"
        new_doc.setdefault("effects", []).append({
            "id": effect_id, "engine": "yourcut",
            "effect": "color", "effect_kind": "color",
            "clip": new_clip["id"], "intensity": 0.5,
            "params": dict(color_params)})
        new_clip["effects"] = list(
            clip.get("effects") or []) + [effect_id]
        new_clips.append(new_clip)
    timeline_id = _add_timeline(
        new_doc, params, "colorist",
        "Agent coloriste : balance des blancs", new_clips)
    revision = _persist(bundle, new_doc, params,
                        "Agent coloriste (661)",
                        "agent_colorist_run")
    payload = {
        "mean_rgb_before": before, "mean_rgb_after": after,
        "channel_spread_before": round(
            max(before) - min(before), 2),
        "channel_spread_after": round(
            max(after) - min(after), 2),
        "white_balance_gains": [round(g, 4) for g in gains],
        "color_params": color_params,
        "timeline_id": timeline_id, "revision": revision,
        "clips_graded": len(new_clips)}
    artifacts = [
        publish(corrected, "agent_colorist_corrected", "png",
                {"matrix_id": 661,
                 "channel_spread_after":
                     payload["channel_spread_after"]}),
        publish(_write_json(work, "colorist_report.json",
                            payload),
                "agent_colorist_report", "json",
                {"matrix_id": 661})]
    return payload, artifacts, new_doc


# ---------------------------------------------------------------------------
# 662 sound designer
# ---------------------------------------------------------------------------

def _decode_mono(path: Path, work: Path):
    wav_path = work / "sound_source.wav"
    _ffmpeg(["-i", str(path), "-vn", "-ac", "1", "-ar", "16000",
             "-c:a", "pcm_s16le", str(wav_path)])
    with wave.open(str(wav_path), "rb") as handle:
        rate = handle.getframerate()
        raw = handle.readframes(handle.getnframes())
    samples = [v / 32768.0 for v in struct.unpack(
        f"<{len(raw) // 2}h", raw)]
    if len(samples) < rate // 4:
        raise AgentWave6Error(
            "media_unreadable",
            "agent_sound_design_run : audio trop court/illisible.")
    return samples, rate


def _rms_db(samples) -> float:
    rms = math.sqrt(sum(s * s for s in samples)
                    / max(len(samples), 1))
    return round(20 * math.log10(max(rms, 1e-9)), 2)


def _write_wav(path: Path, samples, rate: int) -> None:
    frames = b"".join(struct.pack(
        "<h", int(max(-1.0, min(1.0, s)) * 32767))
        for s in samples)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(frames)


def _run_sound(params, bundle, doc, assets, work, publish):
    samples, rate = _decode_mono(assets["source"][2], work)
    rms_before = _rms_db(samples)
    peak_before = round(max(abs(s) for s in samples), 4)
    gain_db = round(max(-12.0, min(12.0, -18.0 - rms_before)), 2)
    gain = 10 ** (gain_db / 20.0)
    # SFX synthétisé : riser sinusoïdal 300 -> 900 Hz, 0,8 s,
    # enveloppe attaque/relâche, aucun échantillon externe.
    sfx_len = int(rate * 0.8)
    sfx = []
    phase = 0.0
    for i in range(sfx_len):
        freq = 300.0 + 600.0 * i / sfx_len
        phase += 2 * math.pi * freq / rate
        envelope = math.sin(math.pi * i / sfx_len) ** 2
        sfx.append(0.5 * envelope * math.sin(phase))
    sfx_path = work / "sound_sfx_riser.wav"
    _write_wav(sfx_path, sfx, rate)
    mixed = [s * gain for s in samples]
    for i, value in enumerate(sfx):
        if i < len(mixed):
            mixed[i] += value * 0.25  # ducking sous la voix
    peak = max(abs(s) for s in mixed)
    if peak > 0.89:
        mixed = [s * 0.89 / peak for s in mixed]
    mixed_path = work / "sound_mix.wav"
    _write_wav(mixed_path, mixed, rate)
    rms_after = _rms_db(mixed)
    peak_after = round(max(abs(s) for s in mixed), 4)
    sfx_artifact = publish(
        sfx_path, "agent_sound_sfx", "wav",
        {"matrix_id": 662, "sfx": "riser_synthetise_local"})
    mix_artifact = publish(
        mixed_path, "agent_sound_mix", "wav",
        {"matrix_id": 662, "rms_db_after": rms_after})
    timeline = _main_timeline(doc)
    new_doc = copy.deepcopy(doc)
    sfx_asset_id = f"asset_wave6_sfx_{params['expected_revision']}"
    new_doc.setdefault("assets", []).append({
        "id": sfx_asset_id, "kind": "audio",
        "paths": [f"exports/{sfx_artifact['artifact_id']}.wav"],
        "sha256": sfx_artifact["sha256"].removeprefix("sha256:")})
    new_clips = []
    for index, clip in enumerate(_clips(timeline)):
        new_clip = copy.deepcopy(clip)
        new_clip["id"] = f"clip_wave6_sound_{index}"
        new_clip["gain_db"] = gain_db
        new_clips.append(new_clip)
    new_clips.append({
        "id": "clip_wave6_sound_sfx", "track": "A2",
        "asset": sfx_asset_id, "start_ticks": 0,
        "source_in_ticks": 0,
        "duration_ticks": int(0.8 * TICKS),
        "speed": 1, "effects": [], "gain_db": -12.0})
    timeline_id = _add_timeline(
        new_doc, params, "sound",
        "Agent sound designer : mix + SFX", new_clips)
    revision = _persist(bundle, new_doc, params,
                        "Agent sound designer (662)",
                        "agent_sound_design_run")
    payload = {
        "rms_db_before": rms_before, "rms_db_after": rms_after,
        "target_rms_db": -18.0, "gain_db": gain_db,
        "peak_before": peak_before, "peak_after": peak_after,
        "sfx": {"kind": "riser_synthetise_local",
                "duration_s": 0.8, "duck_gain": 0.25,
                "asset_id": sfx_asset_id},
        "timeline_id": timeline_id, "revision": revision}
    report = publish(
        _write_json(work, "sound_report.json", payload),
        "agent_sound_report", "json", {"matrix_id": 662})
    return payload, [sfx_artifact, mix_artifact, report], new_doc


# ---------------------------------------------------------------------------
# 664 vérification
# ---------------------------------------------------------------------------

def _run_verification(params, bundle, doc, work, publish):
    checks = []

    def add(code, status, detail, measured=None):
        checks.append({"code": code, "status": status,
                       "detail_fr": detail,
                       "measured": measured})

    assets = [a for a in doc.get("assets") or []
              if isinstance(a, dict)]
    hash_ok = hash_bad = 0
    for asset in assets:
        paths = asset.get("paths") or []
        rel = paths[0] if paths else ""
        candidate = (bundle / rel).resolve() if rel else None
        inside = candidate is not None and \
            bundle.resolve() in candidate.parents
        if not inside or not candidate.is_file():
            hash_bad += 1
            add("asset_file_missing", "fail",
                f"Asset {asset.get('id')} : fichier absent ou "
                "hors bundle.", {"asset_id": asset.get("id")})
            continue
        digest = hashlib.sha256(
            candidate.read_bytes()).hexdigest()
        declared = str(asset.get("sha256") or "").removeprefix(
            "sha256:")
        if declared and digest != declared:
            hash_bad += 1
            add("asset_hash_mismatch", "fail",
                f"Asset {asset.get('id')} : hash relu différent "
                "du hash déclaré.", {"asset_id": asset.get("id")})
        else:
            hash_ok += 1
    add("assets_hash", "fail" if hash_bad else "pass",
        f"{hash_ok} asset(s) hash relu conforme, "
        f"{hash_bad} en échec.",
        {"ok": hash_ok, "bad": hash_bad})
    overlaps = gaps = 0
    for timeline in _timelines(doc):
        by_track: dict[str, list[dict]] = {}
        for clip in _clips(timeline):
            by_track.setdefault(
                str(clip.get("track", "?")), []).append(clip)
        for track_clips in by_track.values():
            ordered = sorted(
                track_clips,
                key=lambda c: c.get("start_ticks") or 0)
            for prev, nxt in zip(ordered, ordered[1:]):
                prev_end = (prev.get("start_ticks") or 0) + \
                    (prev.get("duration_ticks") or 0)
                nxt_start = nxt.get("start_ticks") or 0
                if nxt_start < prev_end:
                    overlaps += 1
                elif nxt_start > prev_end:
                    gaps += 1
    add("timeline_overlaps", "fail" if overlaps else "pass",
        f"{overlaps} chevauchement(s) de clips par piste.",
        {"overlaps": overlaps})
    add("timeline_gaps", "warn" if gaps else "pass",
        f"{gaps} trou(s) entre clips par piste.",
        {"gaps": gaps})
    duration_s = _duration_s(doc)
    cues = _cues(doc)
    cues_out = sum(1 for c in cues
                   if c["end_s"] > duration_s + 0.5)
    add("captions_within_duration",
        "warn" if cues_out else "pass",
        f"{len(cues)} cue(s), {cues_out} hors durée "
        f"({duration_s} s).",
        {"cues": len(cues), "out": cues_out,
         "duration_s": duration_s})
    effect_ids = {e.get("id") for e in doc.get("effects") or []
                  if isinstance(e, dict)}
    dangling = sum(
        1 for t in _timelines(doc) for c in _clips(t)
        for fx in c.get("effects") or [] if fx not in effect_ids)
    add("effect_references", "fail" if dangling else "pass",
        f"{dangling} référence(s) d'effet pendante(s).",
        {"dangling": dangling})
    clips_total = sum(len(_clips(t)) for t in _timelines(doc))
    add("timeline_not_empty",
        "pass" if clips_total else "warn",
        f"{clips_total} clip(s) sur "
        f"{len(_timelines(doc))} timeline(s).",
        {"clips": clips_total,
         "timelines": len(_timelines(doc))})
    blockers = [c for c in checks if c["status"] == "fail"]
    warnings = [c for c in checks if c["status"] == "warn"]
    verdict = ("fail" if blockers else
               "warn" if warnings else "pass")
    payload = {
        "verdict": verdict, "checks": checks,
        "checks_total": len(checks),
        "blockers": blockers, "warnings": warnings,
        "counts": {"assets": len(assets), "clips": clips_total,
                   "timelines": len(_timelines(doc)),
                   "captions_cues": len(cues)},
        "duration_s": duration_s,
        "human_validation_required": bool(blockers)}
    artifact = publish(
        _write_json(work, "verification_report.json", payload),
        "agent_verification_report", "json",
        {"matrix_id": 664, "verdict": verdict})
    return payload, [artifact], doc


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------

_LIMITS = {
    "director": ["Structure 3 actes proportionnelle (15/70/15) "
                 "et découpage déterministes locaux, aucun LLM : "
                 "le brief est conservé tel quel, pas interprété "
                 "sémantiquement."],
    "editor": ["Coupes sur silences mesurés (-40 dB, 0,4 s) ou "
               "trous refermés ; aucune compréhension du contenu."],
    "colorist": ["Balance des blancs par moyenne RGB d'une image "
                 "décodée ; pas d'analyse par plan ni de LUT IA."],
    "sound": ["Gain RMS vers -18 dBFS (pas une mesure LUFS "
              "certifiée) et SFX synthétisé localement."],
    "verification": ["Contrôles structurels/fichiers exécutés, "
                     "aucune correction appliquée ; pas d'analyse "
                     "visuelle du rendu."],
    "orchestration": ["Exécution séquentielle locale ; défaut "
                      "single = une approbation pour la liste "
                      "exacte figée, option per_task = sélection "
                      "exacte par tâche couverte par "
                      "l'approbation signée, non approuvées non "
                      "exécutées (pas de pause humaine au milieu "
                      "d'un appel : un appel approuvé par "
                      "sélection) ; rôle captions (663) refusé, "
                      "moteur séparé."],
}


def _result(op, payload, artifacts, applied):
    meta = OPERATIONS[op]
    return {
        "ai_operation": op, "matrix_id": meta["matrix_id"],
        "agent_role": meta["role"], "executed": True,
        "applied": applied,
        "algorithm": {"kind": "agent_local_deterministe_non_llm",
                      "cloud": False, "llm": False,
                      "separate_ai_engine_present": False},
        "artifact": artifacts[0] if artifacts else None,
        "artifacts": artifacts, "result": payload,
        "limits_fr": _LIMITS[meta["role"]],
        "published": False}


def _run_role(role, params, bundle, doc, assets, work, publish):
    if role == "director":
        return _run_director(params, bundle, doc, work, publish)
    if role == "editor":
        return _run_editor(params, bundle, doc, assets, work,
                           publish)
    if role == "colorist":
        return _run_colorist(params, bundle, doc, assets, work,
                             publish)
    if role == "sound":
        return _run_sound(params, bundle, doc, assets, work,
                          publish)
    return _run_verification(params, bundle, doc, work, publish)


def execute_operation(params: dict, bundle: Path, doc: dict,
                      assets: dict, work: Path,
                      publish: Callable) -> dict:
    op = params["ai_operation"]
    meta = OPERATIONS[op]
    if op != "agents_orchestrate_run":
        payload, artifacts, _new_doc = _run_role(
            meta["role"], params, bundle, doc, assets, work,
            publish)
        return _result(op, payload, artifacts,
                       applied=meta["role"] != "verification")
    frozen = params.get("wave6_frozen") or {}
    tasks = frozen.get("tasks") or [{
        "task_id": role, "role": role, "depends_on": []}
        for role in (frozen.get("roles") or list(_ROLES))]
    approved_ids = frozen.get("approved_task_ids")
    if approved_ids is None:  # ancien figé : tout approuvé
        approved_ids = [t["task_id"] for t in tasks]
    approved_set = set(approved_ids)
    mode = frozen.get("approval_mode") or "single"
    current = doc
    task_results, artifacts, roles_executed = [], [], []
    for task in tasks:
        role = task["role"]
        if task["task_id"] not in approved_set:
            task_results.append({
                "task_id": task["task_id"], "role": role,
                "matrix_id":
                    OPERATIONS[_ROLE_OP[role]]["matrix_id"],
                "executed": False, "applied": False,
                "status": "skipped_not_approved",
                "timeline_id": None, "verdict": None,
                "revision": None, "artifacts": [],
                "measurements": {}})
            continue
        payload, role_artifacts, current = _run_role(
            role, params, bundle, current, assets, work, publish)
        artifacts.extend(role_artifacts)
        roles_executed.append(role)
        task_results.append({
            "task_id": task["task_id"], "role": role,
            "matrix_id": OPERATIONS[_ROLE_OP[role]]["matrix_id"],
            "executed": True, "status": "executed",
            "applied": role != "verification",
            "timeline_id": payload.get("timeline_id"),
            "verdict": payload.get("verdict"),
            "revision": payload.get("revision"),
            "artifacts": [a["artifact_id"]
                          for a in role_artifacts],
            "measurements": {
                key: payload[key] for key in (
                    "duration_s", "duration_after_s", "removed_s",
                    "channel_spread_before",
                    "channel_spread_after", "rms_db_before",
                    "rms_db_after", "gain_db", "clips_after",
                    "checks_total")
                if key in payload}})
    skipped_ids = [t["task_id"] for t in tasks
                   if t["task_id"] not in approved_set]
    payload = {
        "roles_executed": roles_executed,
        "waves": frozen.get("waves"),
        "tasks": task_results,
        "approval_mode": mode,
        "approved_task_ids": [t["task_id"] for t in tasks
                              if t["task_id"] in approved_set],
        "skipped_task_ids": skipped_ids,
        "verification_included":
            "verification" in roles_executed,
        "warning_fr": (
            None if "verification" in roles_executed else
            "Aucune tâche de vérification exécutée : "
            "ajouter/approuver le rôle verification."),
        "approval_fr": (
            "Approbation par tâche (per_task) : l'approbation "
            "humaine signée a couvert la sélection exacte "
            "approved_task_ids figée ; les tâches non "
            "approuvées n'ont pas été exécutées "
            "(skipped_not_approved). Approuver tâche par tâche "
            "= un appel approuvé par sélection."
            if mode == "per_task" else
            "Une seule approbation humaine a couvert "
            "la liste exacte figée des tâches "
            "exécutées séquentiellement."),
        "final_revision": current.get("revision")}
    artifacts.append(publish(
        _write_json(work, "orchestration_report.json", payload),
        "agents_orchestration_report", "json",
        {"matrix_id": 665, "roles": len(roles_executed),
         "skipped": len(skipped_ids)}))
    return _result(
        op, payload, artifacts,
        applied=any(role != "verification"
                    for role in roles_executed))
