"""QA rendu YourCut : ffprobe, noirs, gels, silences, LUFS/true peak.

Confinement : playlists/manifests (HLS/DASH/...) refusés par suffixe et
contenu via yourcut.engines._confinement avant tout décodage — un
``-protocol_whitelist file`` seul laisserait ffmpeg/ffprobe suivre les
segments locaux référencés hors du fichier analysé ; la whitelist est
posée en plus sur chaque entrée pour interdire tout protocole réseau.

Seuils t17-b prouvés sur synthétique. La QA mesure et propose une
correction en dB, elle ne renormalise jamais en silence. Passes audio
séparées : astats après loudnorm mesurerait le signal normalisé.
"""
import hashlib
import json
import math
import os
import re
from fractions import Fraction
from pathlib import Path

from ..engines._confinement import reject_nested_manifest
from .runner import QaError, Runner

PRESET_DIR = os.path.join(os.path.dirname(__file__), "presets")
SEVERITY = {"ok": 0, "warn": 1, "fail": 2}


def load_preset(preset_id):
    import re
    if not isinstance(preset_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", preset_id):
        raise QaError("identifiant de preset invalide")
    path = os.path.join(PRESET_DIR, preset_id + ".json")
    if os.path.dirname(os.path.abspath(path)) != os.path.abspath(PRESET_DIR):
        raise QaError("preset hors dossier")
    try:
        with open(path, encoding="utf-8") as fh:
            preset = json.load(fh)
    except (OSError, ValueError) as exc:
        raise QaError("preset illisible") from exc
    _validate_preset(preset)
    if preset.get("id") != preset_id:
        raise QaError("preset: id incohérent")
    return preset


def _validate_preset(p):
    if not isinstance(p, dict):
        raise QaError("preset invalide")
    for section in ("black", "freeze", "silence", "loudness", "expected"):
        if not isinstance(p.get(section), dict):
            raise QaError(f"preset incomplet: {section}")

    def num(section, key, lo, hi):
        v = p[section].get(key)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")) or not (lo <= v <= hi):
            raise QaError(f"preset: {section}.{key} hors bornes")
        return v

    num("black", "pix_th", 0.01, 0.9)
    num("black", "min_duration_s", 0, 60)
    num("freeze", "min_duration_s", 0, 60)
    num("silence", "min_duration_s", 0, 60)
    num("silence", "noise_db", -90, 0)
    num("loudness", "target_lufs", -40, -5)
    num("loudness", "tolerance_lu", 0, 10)
    num("loudness", "true_peak_max_dbtp", -10, 0)


def _check(checks, code, severity, detail_fr, start_s=None, end_s=None):
    item = {"code": code, "severity": severity, "detail_fr": detail_fr}
    if start_s is not None:
        item["start_s"] = round(start_s, 3)
    if end_s is not None:
        item["end_s"] = round(end_s, 3)
    checks.append(item)


def _intentional(interval, intentional):
    start, end = interval
    length = max(end - start, 1e-9)
    for item in intentional or []:
        overlap = max(0.0, min(end, item["end_s"]) - max(start, item["start_s"]))
        if overlap / length >= 0.8:
            return True
    return False


def _parse_intervals(stderr, start_key, end_key, duration):
    starts = [float(x) for x in re.findall(start_key + r":\s*(-?[\d.]+)", stderr)]
    ends = [float(x) for x in re.findall(end_key + r":\s*(-?[\d.]+)", stderr)]
    intervals = []
    for i, start in enumerate(starts):
        end = ends[i] if i < len(ends) else duration  # gel jusqu'à la fin
        intervals.append((start, end))
    return intervals


def analyze(render_path, preset_id="shorts-1080x1920-30",
            expected_duration_s=None, intentional=None, runner=None):
    runner = runner or Runner()
    preset = load_preset(preset_id)
    exp = preset["expected"]
    checks = []
    report = {"preset": preset["id"], "preset_version": preset["version"],
              "checks": checks,
              "unverified": ["Visionnage complet", "Langue de la voix",
                             "Rendu sur l'appareil de Nlox"]}
    render_path = os.path.abspath(str(render_path))
    if not os.path.isfile(render_path):
        _check(checks, "unreadable", "fail", "Fichier introuvable")
        return _finish(report)
    try:
        reject_nested_manifest(Path(render_path))
    except ValueError:
        _check(checks, "manifest_refused", "fail",
               "Playlist/manifest refusé : ses références imbriquées "
               "(segments HLS/DASH) échapperaient au fichier analysé")
        return _finish(report)
    digest = hashlib.sha256()
    with open(render_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    report["file_sha256"] = digest.hexdigest()

    proc = runner.run(runner.ffprobe, [
        "-v", "error", "-protocol_whitelist", "file", "-show_entries",
        "stream=codec_type,codec_name,width,height,avg_frame_rate,sample_rate,channels",
        "-show_entries", "format=duration,size", "-of", "json", render_path])
    try:
        probe = json.loads(proc.stdout.decode("utf-8", "replace"))
        streams = probe["streams"]
        duration = float(probe["format"]["duration"])
    except (ValueError, KeyError, TypeError):
        _check(checks, "unreadable", "fail", "ffprobe n'a pas pu lire le fichier")
        return _finish(report)
    video = next((s for s in streams if isinstance(s, dict) and s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if isinstance(s, dict) and s.get("codec_type") == "audio"), None)
    fps = None
    if video:
        try:
            fps = Fraction(video.get("avg_frame_rate") or "0/1")
            if fps <= 0:
                fps = None
        except (ValueError, ZeroDivisionError):
            fps = None
    report["probe"] = {
        "duration_s": round(duration, 3),
        "width": video.get("width") if video else None,
        "height": video.get("height") if video else None,
        "fps": f"{fps.numerator}/{fps.denominator}" if fps else None,
        "vcodec": video.get("codec_name") if video else None,
        "acodec": audio.get("codec_name") if audio else None,
        "sample_rate": int(audio["sample_rate"]) if audio and str(audio.get("sample_rate", "")).isdigit() else None,
        "channels": audio.get("channels") if audio else None,
    }
    if expected_duration_s is not None:
        diff = abs(duration - expected_duration_s)
        if diff > 0.5:
            _check(checks, "duration_mismatch", "fail",
                   f"Durée {duration:.2f}s contre {expected_duration_s:.2f}s demandées")
        elif diff > 0.1:
            _check(checks, "duration_mismatch", "warn",
                   f"Durée {duration:.2f}s contre {expected_duration_s:.2f}s demandées")
    if exp["width"] and (not video or video["width"] != exp["width"]
                         or video["height"] != exp["height"]):
        _check(checks, "resolution_mismatch", "fail",
               f"Résolution {report['probe']['width']}x{report['probe']['height']} "
               f"contre {exp['width']}x{exp['height']}")
    if exp["fps"] and fps != Fraction(exp["fps"][0], exp["fps"][1]):
        _check(checks, "fps_mismatch", "fail", f"FPS {fps} contre {exp['fps']}")
    if exp["video_codec"] and (not video or video["codec_name"] != exp["video_codec"]):
        _check(checks, "codec_mismatch", "fail",
               f"Codec vidéo {report['probe']['vcodec']} contre {exp['video_codec']}")
    if exp["audio_codec"] and not audio:
        _check(checks, "audio_missing", "fail", "Piste audio attendue absente")
    elif audio and exp["audio_codec"] and audio["codec_name"] != exp["audio_codec"]:
        _check(checks, "codec_mismatch", "fail",
               f"Codec audio {audio['codec_name']} contre {exp['audio_codec']}")
    if audio and (int(audio["sample_rate"]) != exp["sample_rate"]
                  or audio["channels"] != exp["channels"]):
        _check(checks, "audio_format", "warn",
               f"Audio {audio['sample_rate']} Hz {audio['channels']} canaux")

    # Décodage complet : attrape les fichiers corrompus.
    proc = runner.run(runner.ffmpeg, ["-v", "error", "-protocol_whitelist", "file", "-i", render_path,
                                       "-f", "null", "-"])
    if proc.returncode != 0:
        _check(checks, "decode_error", "fail",
               proc.stderr.decode("utf-8", "replace")[:300])

    if video:
        b = preset["black"]
        proc = runner.run(runner.ffmpeg, [
            "-protocol_whitelist", "file", "-i", render_path, "-vf",
            f"blackdetect=d={b['min_duration_s']}:pix_th={b['pix_th']}",
            "-an", "-f", "null", "-"])
        stderr = proc.stderr.decode("utf-8", "replace")
        for start, end in _parse_intervals(stderr, "black_start", "black_end", duration):
            if _intentional((start, end), intentional):
                _check(checks, "black_interval", "ok",
                       "Noir intentionnel déclaré", start, end)
            elif end - start >= b["fail_duration_s"] or start <= 0.05 or end >= duration - 0.05:
                _check(checks, "black_interval", "fail",
                       f"Plan noir de {end-start:.1f} s", start, end)
            else:
                _check(checks, "black_interval", "warn",
                       f"Plan noir de {end-start:.1f} s", start, end)
        f = preset["freeze"]
        proc = runner.run(runner.ffmpeg, [
            "-protocol_whitelist", "file", "-i", render_path, "-vf",
            f"freezedetect=n={f['noise_db']}dB:d={f['min_duration_s']}",
            "-an", "-f", "null", "-"])
        stderr = proc.stderr.decode("utf-8", "replace")
        for start, end in _parse_intervals(stderr, "freeze_start", "freeze_end", duration):
            if not _intentional((start, end), intentional):
                _check(checks, "freeze_interval", "warn",
                       f"Image gelée {end-start:.1f} s", start, end)

    if audio:
        s = preset["silence"]
        proc = runner.run(runner.ffmpeg, [
            "-protocol_whitelist", "file", "-i", render_path, "-af",
            f"silencedetect=noise={s['noise_db']}dB:d={s['min_duration_s']}",
            "-vn", "-f", "null", "-"])
        stderr = proc.stderr.decode("utf-8", "replace")
        for start, end in _parse_intervals(stderr, "silence_start", "silence_end", duration):
            if _intentional((start, end), intentional):
                continue
            if end - start >= duration - 0.1:
                _check(checks, "silence", "fail", "Piste entièrement silencieuse", start, end)
            elif start <= 0.05 and end > s["leading_max_s"]:
                _check(checks, "leading_silence", "warn",
                       f"Silence initial de {end:.1f} s", start, end)
            else:
                _check(checks, "silence", "warn",
                       f"Silence de {end-start:.1f} s", start, end)
        # Loudness, passe séparée.
        proc = runner.run(runner.ffmpeg, [
            "-protocol_whitelist", "file", "-i", render_path, "-af", "loudnorm=print_format=json",
            "-vn", "-f", "null", "-"])
        stderr = proc.stderr.decode("utf-8", "replace")
        match = re.search(r"\{\s*\"input_i\".*?\}", stderr, re.S)
        loud = preset["loudness"]
        if match:
            data = json.loads(match.group(0))
            integrated = float(data["input_i"])  # -inf possible, float() le lit
            true_peak = float(data["input_tp"])
            report["loudness"] = {
                "integrated_lufs": integrated if math.isfinite(integrated) else None,
                "true_peak_dbtp": true_peak if math.isfinite(true_peak) else None,
                "lra_lu": float(data["input_lra"]),
                "target_lufs": loud["target_lufs"],
                "suggested_gain_db": (round(loud["target_lufs"] - integrated, 2)
                                      if math.isfinite(integrated) else None),
            }
            if not math.isfinite(integrated):
                _check(checks, "loudness_off_target", "fail",
                       "Loudness -inf : piste muette")
            else:
                diff = abs(integrated - loud["target_lufs"])
                if diff > loud["fail_tolerance_lu"]:
                    _check(checks, "loudness_off_target", "warn",
                           f"{integrated:.1f} LUFS contre cible {loud['target_lufs']}, "
                           f"correction proposée {loud['target_lufs']-integrated:+.1f} dB")
                elif diff > loud["tolerance_lu"]:
                    _check(checks, "loudness_off_target", "warn",
                           f"{integrated:.1f} LUFS contre cible {loud['target_lufs']}")
            if true_peak >= 0:
                _check(checks, "true_peak", "fail", f"True peak {true_peak:.1f} dBTP")
            elif true_peak > loud["true_peak_max_dbtp"]:
                _check(checks, "true_peak", "warn", f"True peak {true_peak:.1f} dBTP")
        # Écrêtage, passe séparée de loudnorm (piège t17-b).
        proc = runner.run(runner.ffmpeg, [
            "-protocol_whitelist", "file", "-i", render_path, "-af", "astats=metadata=1:reset=0",
            "-vn", "-f", "null", "-"])
        stderr = proc.stderr.decode("utf-8", "replace")
        peaks = [float(x) for x in re.findall(r"Peak level dB:\s*(-?[\d.]+|-inf)", stderr)
                 if x != "-inf"]
        if peaks and max(peaks) >= 0:
            _check(checks, "clipping", "fail", f"Peak {max(peaks):.1f} dB, écrêtage")
    return _finish(report)


def _finish(report):
    worst = max((SEVERITY[c["severity"]] for c in report["checks"]), default=0)
    report["status"] = {0: "pass", 1: "warn", 2: "fail"}[worst]
    return report
