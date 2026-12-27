"""Interpolation d'images branchée MCP (lot wave5 interp649,
2026-12-27) — IDs matrice 649/650.

- 649 ``yourcut.frame_interpolation_create`` : convertit un asset
  vidéo du bundle vers un fps cible supérieur par interpolation de
  mouvement réelle. ``method=optical_flow`` = filtre ffmpeg
  ``minterpolate`` (estimation de mouvement + compensation,
  mi_mode=mci) ; ``method=frame_blending`` = filtre ffmpeg
  ``framerate`` (fondu entre images voisines). MP4 publié dans
  ``<bundle>/renders/``, fps/images/durée/dimensions mesurés par
  ffprobe avant retour, audio copié tel quel s'il existe.
- 650 ``yourcut.inbetween_frame_generate`` : génère ``count``
  images PNG intermédiaires aux timestamps régulièrement répartis
  entre ``start_ms`` et ``end_ms`` (timestamps agent_074), par le
  même moteur, publiées dans ``<bundle>/renders/inbetween-<hash>/``
  avec sha256 par image.

Limites honnêtes : aucun modèle IA type RIFE n'est provisionné,
``method=ai_model`` est refusée typée ``engine_unavailable`` avant
approbation, jamais simulée. Le moteur local est ffmpeg, pas
l'optical flow FilmCraft Rust (``craft/filmcraft/.../flow.rs``,
non exposé en CLI à ce jour). Bornes anti-abus : durée source
<= 120 s, ratio fps <= 8, images de sortie <= 7200, count <= 240.
Validation complète (projet, révision, asset confiné au bundle,
source sondée par ffprobe) avant dépôt de la demande
d'approbation ; exécution unique après approbation humaine locale,
rejeu par ``idempotency_key`` (même patron que scene3d_tools).
Aucun chemin libre en entrée ni en sortie, aucun réseau.
"""
from __future__ import annotations

import hashlib
import json
import math
import shutil
import subprocess
import threading
from fractions import Fraction
from pathlib import Path
from typing import Any, Mapping

from yourcut.catalogue.agent_074.ai_enhance_plan import (
    inbetween_timestamps)
from yourcut.mcp.scopes import SCOPE_WRITE

__all__ = ["INTERPOLATION_TOOL_SPECS", "InterpolationToolError",
           "call_interpolation", "validate_interpolation",
           "INTERPOLATION_WRITE_TOOLS"]

_ID = {"type": "string",
       "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$"}
_LOCK = threading.Lock()
_METHODS = ("optical_flow", "frame_blending", "ai_model")
_MAX_DURATION_S = 120.0
_MAX_RATIO = 8.0
_MAX_OUTPUT_FRAMES = 7200


class InterpolationToolError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _p(schema: dict, description: str) -> dict:
    return {**schema, "description": description}


def _spec(name, description, properties, required):
    return {
        "name": name, "description": description,
        "scope": SCOPE_WRITE,
        "annotations": {"readOnlyHint": False,
                        "destructiveHint": False,
                        "idempotentHint": True,
                        "openWorldHint": False},
        "inputSchema": {"type": "object", "properties": properties,
                        "required": required,
                        "additionalProperties": False},
        "outputSchema": {"type": "object",
                         "additionalProperties": True},
    }


_PROJECT = _p(_ID, "Identifiant du projet YourCut (voir "
                   "yourcut.project_list).")
_ASSET = _p(_ID, "Asset vidéo source du projet (voir "
                 "yourcut.asset_list).")
_METHOD = _p(
    {"type": "string", "enum": list(_METHODS),
     "default": "optical_flow"},
    "Méthode : optical_flow (interpolation de mouvement réelle, "
    "défaut), frame_blending (fondu entre images voisines) ou "
    "ai_model (modèle IA type RIFE : non provisionné, refusé "
    "typé engine_unavailable).")
_IDEM = _p({"type": "string", "minLength": 1, "maxLength": 256},
           "Clé unique de cette écriture : réutilise exactement la "
           "même en cas de réessai pour ne pas créer de doublon.")
_APPROVAL = _p({"type": "string", "minLength": 1, "maxLength": 128},
               "Identifiant de demande d'approbation reçu au premier "
               "appel ; réappelle avec les mêmes paramètres après "
               "approbation humaine dans YourCut.")
_REVISION = _p({"type": "integer", "minimum": 0},
               "Révision actuelle du projet (voir "
               "yourcut.project_get).")

INTERPOLATION_WRITE_TOOLS = (
    "yourcut.frame_interpolation_create",
    "yourcut.inbetween_frame_generate")

INTERPOLATION_TOOL_SPECS: list[dict[str, Any]] = [
    _spec(
        "yourcut.frame_interpolation_create",
        "649 : interpolation d'images — convertit un asset vidéo "
        "du projet vers target_fps (supérieur au fps source mesuré, "
        "ratio <= 8, durée <= 120 s) par interpolation de mouvement "
        "optical_flow (défaut) ou frame_blending ; ai_model (RIFE) "
        "non provisionné, refusé typé. MP4 publié dans le bundle, "
        "fps/images/durée mesurés par ffprobe, audio copié tel "
        "quel. Approbation renforcée.",
        {"project_id": _PROJECT, "asset_id": _ASSET,
         "target_fps": _p(
             {"type": "number", "minimum": 1, "maximum": 240},
             "Fps cible, strictement supérieur au fps source."),
         "method": _METHOD,
         "expected_revision": _REVISION,
         "idempotency_key": _IDEM,
         "approval_request_id": _APPROVAL},
        ["project_id", "asset_id", "target_fps",
         "expected_revision", "idempotency_key"]),
    _spec(
        "yourcut.inbetween_frame_generate",
        "650 : génération d'images intermédiaires — génère count "
        "(1..240) images PNG aux timestamps régulièrement répartis "
        "entre start_ms et end_ms de l'asset vidéo, par "
        "optical_flow (défaut) ou frame_blending ; ai_model (RIFE) "
        "non provisionné, refusé typé. Images publiées dans le "
        "bundle avec sha256 et timestamp par image. Approbation "
        "renforcée.",
        {"project_id": _PROJECT, "asset_id": _ASSET,
         "start_ms": _p(
             {"type": "number", "minimum": 0},
             "Début de la plage, en millisecondes."),
         "end_ms": _p(
             {"type": "number", "minimum": 0},
             "Fin de la plage (> start_ms, <= durée source)."),
         "count": _p(
             {"type": "integer", "minimum": 1, "maximum": 240},
             "Nombre d'images intermédiaires à générer."),
         "method": _METHOD,
         "expected_revision": _REVISION,
         "idempotency_key": _IDEM,
         "approval_request_id": _APPROVAL},
        ["project_id", "asset_id", "start_ms", "end_ms", "count",
         "expected_revision", "idempotency_key"]),
]
_BY_NAME = {spec["name"]: spec for spec in INTERPOLATION_TOOL_SPECS}


def _bad(msg: str):
    raise InterpolationToolError("invalid_argument", msg)


def _bundle(root: Path, project_id: str) -> tuple[Path, dict]:
    root = Path(root)
    candidates = [root] if (root / "yourcut.json").is_file() else [
        c for c in sorted(root.iterdir())
        if c.is_dir() and (c / "yourcut.json").is_file()
    ] if root.is_dir() else []
    for bundle in candidates:
        try:
            doc = json.loads((bundle / "yourcut.json").read_text(
                encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if doc.get("project_id") == project_id or \
                bundle.name == project_id:
            return bundle, doc
    raise InterpolationToolError(
        "project_not_found",
        f"Projet introuvable sur l'appareil : {project_id}. "
        "Voir yourcut.project_list.")


def _asset_file(bundle: Path, doc: dict, asset_id: str) -> Path:
    asset = next((x for x in doc.get("assets") or []
                  if str(x.get("id")) == asset_id), None)
    if asset is None:
        raise InterpolationToolError(
            "asset_not_found",
            f"Asset introuvable dans le projet : {asset_id}. "
            "Voir yourcut.asset_list.")
    for rel in asset.get("paths") or []:
        if not isinstance(rel, str) or not rel:
            continue
        src = (bundle / rel).resolve()
        if bundle.resolve() in src.parents and src.is_file():
            return src
    raise InterpolationToolError(
        "asset_file_missing",
        "Fichier de l'asset absent du bundle (hors-ligne) ou "
        "hors du bundle (confinement).")


def _probe(path: Path) -> dict:
    """Sonde ffprobe mesurée : vidéo (fps, durée, dimensions,
    images) + présence audio. Refus typé si invérifiable."""
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        raise InterpolationToolError(
            "engine_unavailable",
            "ffprobe absent sur l'appareil : interpolation non "
            "vérifiable, refusée plutôt que promise.")
    proc = subprocess.run(
        [ffprobe, "-v", "error", "-count_frames", "-show_entries",
         "stream=codec_type,codec_name,width,height,"
         "avg_frame_rate,r_frame_rate,duration,nb_read_frames",
         "-show_entries", "format=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise InterpolationToolError(
            "invalid_argument",
            "ffprobe refuse le fichier source : "
            f"{proc.stderr.strip()[:200]}")
    data = json.loads(proc.stdout)
    streams = data.get("streams") or []
    video = next((s for s in streams
                  if s.get("codec_type") == "video"), None)
    if video is None:
        _bad("L'asset source n'a pas de flux vidéo.")
    fps = 0.0
    for key in ("avg_frame_rate", "r_frame_rate"):
        try:
            fps = float(Fraction(str(video.get(key) or "0")))
        except (ValueError, ZeroDivisionError):
            fps = 0.0
        if fps > 0:
            break
    duration = float(video.get("duration")
                     or (data.get("format") or {}).get("duration")
                     or 0)
    if fps <= 0 or duration <= 0:
        _bad("Fps ou durée source illisibles par ffprobe.")
    return {
        "codec": video.get("codec_name"),
        "width": int(video["width"]), "height": int(video["height"]),
        "fps": round(fps, 6), "duration_s": round(duration, 6),
        "frames": int(video.get("nb_read_frames") or 0),
        "has_audio": any(s.get("codec_type") == "audio"
                         for s in streams),
    }


def _num(value, lo, hi, field):
    if isinstance(value, bool) \
            or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not lo <= value <= hi:
        _bad(f"{field}={value!r} hors bornes [{lo}, {hi}].")
    return float(value)


def validate_interpolation(root: Path, name: str,
                           args: Mapping[str, Any]) -> dict:
    """Validation métier complète avant approbation : projet,
    révision, asset confiné, source sondée, bornes mesurées.
    Les mesures source entrent dans les paramètres approuvés."""
    spec = _BY_NAME.get(name)
    if spec is None:
        raise InterpolationToolError("unknown_tool",
                                     f"Outil inconnu : {name}")
    if shutil.which("ffmpeg") is None:
        raise InterpolationToolError(
            "engine_unavailable",
            "ffmpeg absent sur l'appareil : interpolation "
            "impossible, dit honnêtement, rien n'est promis.")
    props = spec["inputSchema"]["properties"]
    unknown = sorted(set(args) - set(props))
    if unknown:
        _bad(f"Paramètre(s) non autorisé(s) pour {name} : "
             + ", ".join(unknown))
    for req in spec["inputSchema"]["required"]:
        if args.get(req) is None:
            _bad(f"Paramètre requis manquant pour {name} : {req}")
    clean = {k: v for k, v in args.items()
             if k != "approval_request_id"}
    method = clean.setdefault("method", "optical_flow")
    if method not in _METHODS:
        _bad(f"method={method!r} hors {_METHODS}.")
    if method == "ai_model":
        raise InterpolationToolError(
            "engine_unavailable",
            "Modèle IA d'interpolation (type RIFE) non provisionné "
            "sur l'appareil : refusé, jamais simulé. Utiliser "
            "method=optical_flow ou frame_blending.")
    bundle, doc = _bundle(Path(root), str(clean["project_id"]))
    revision = doc.get("revision")
    if clean["expected_revision"] != revision:
        raise InterpolationToolError(
            "revision_conflict",
            f"expected_revision={clean['expected_revision']!r} "
            f"!= révision actuelle du projet ({revision!r}). "
            "Relire yourcut.project_get puis réessayer.")
    src = _asset_file(bundle, doc, str(clean["asset_id"]))
    source = _probe(src)
    if source["duration_s"] > _MAX_DURATION_S:
        _bad(f"Durée source {source['duration_s']} s > borne "
             f"{_MAX_DURATION_S} s (interpolation locale bornée).")
    clean["source"] = source
    clean["source_sha256"] = hashlib.sha256(
        src.read_bytes()).hexdigest()
    if name == "yourcut.frame_interpolation_create":
        target = _num(clean["target_fps"], 1, 240, "target_fps")
        clean["target_fps"] = target
        if target <= source["fps"]:
            _bad(f"target_fps={target} <= fps source mesuré "
                 f"{source['fps']} : ce n'est pas une "
                 "interpolation (upsampling requis).")
        if target / source["fps"] > _MAX_RATIO:
            _bad(f"Ratio fps {target / source['fps']:.2f} > borne "
                 f"{_MAX_RATIO}.")
        if target * source["duration_s"] > _MAX_OUTPUT_FRAMES:
            _bad("Images de sortie estimées > borne "
                 f"{_MAX_OUTPUT_FRAMES}.")
    else:
        start = _num(clean["start_ms"], 0, 10 ** 9, "start_ms")
        end = _num(clean["end_ms"], 0, 10 ** 9, "end_ms")
        count = clean["count"]
        if isinstance(count, bool) or not isinstance(count, int) \
                or not 1 <= count <= 240:
            _bad("count entier 1..240 requis.")
        if end <= start:
            _bad("end_ms doit être strictement supérieur à start_ms.")
        if end > source["duration_s"] * 1000 + 1:
            _bad(f"end_ms={end} au-delà de la durée source mesurée "
                 f"{source['duration_s'] * 1000:.0f} ms.")
        clean["start_ms"], clean["end_ms"] = start, end
        clean["timestamps_ms"] = inbetween_timestamps(
            start, end, count)
    return clean


def _filter_chain(method: str, fps: Fraction, duration_s: float,
                  source_fps: float) -> str:
    """Chaîne ffmpeg : padding de la dernière image (minterpolate
    tronque le dernier intervalle sans image suivante), moteur
    d'interpolation, trim à la durée exacte."""
    pad = 2.0 / source_fps
    if method == "optical_flow":
        engine = (f"minterpolate=fps={fps.numerator}/"
                  f"{fps.denominator}:mi_mode=mci:mc_mode=aobmc:"
                  "me_mode=bidir:vsbmc=1")
    else:
        engine = (f"framerate=fps={fps.numerator}/"
                  f"{fps.denominator}")
    # fps= après le moteur : timestamps CFR exacts (sinon le
    # filtre framerate laisse la durée de la dernière image source
    # et avg_frame_rate mesuré diverge de la cible, mesuré
    # 19,047619 pour une cible 20 sans cette normalisation).
    return (f"tpad=stop_mode=clone:stop_duration={pad:.6f},"
            f"{engine},fps={fps.numerator}/{fps.denominator},"
            f"trim=end={duration_s:.6f},setpts=PTS-STARTPTS")


def _run_ffmpeg(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          timeout=900)
    if proc.returncode != 0:
        raise InterpolationToolError(
            "export_failed",
            f"ffmpeg interpolation a échoué : "
            f"{proc.stderr.strip()[:300]}")


def _checked_source(root: Path, a: dict) -> tuple[Path, Path, dict]:
    """À l'exécution : re-sonde et vérifie que la source approuvée
    n'a pas changé (sha256 des paramètres approuvés)."""
    bundle, doc = _bundle(Path(root), str(a["project_id"]))
    if doc.get("revision") != a["expected_revision"]:
        raise InterpolationToolError(
            "revision_conflict",
            "Révision du projet changée depuis l'approbation.")
    src = _asset_file(bundle, doc, str(a["asset_id"]))
    if hashlib.sha256(src.read_bytes()).hexdigest() \
            != a.get("source_sha256"):
        raise InterpolationToolError(
            "revision_conflict",
            "Asset source modifié depuis l'approbation : "
            "relancer un nouvel appel.")
    return bundle, src, a["source"]


def _digest_name(a: dict) -> str:
    brut = json.dumps(
        {k: a[k] for k in sorted(a)
         if k not in ("idempotency_key", "source")},
        sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(brut).hexdigest()[:12]


def _create_interpolated(root: Path, a: dict) -> dict:
    bundle, src, source = _checked_source(root, a)
    ffmpeg = shutil.which("ffmpeg")
    out_dir = bundle / "renders"
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"interpolation-{_digest_name(a)}.mp4"
    out = out_dir / name
    fps = Fraction(a["target_fps"]).limit_denominator(1001)
    vf = _filter_chain(a["method"], fps, source["duration_s"],
                       source["fps"])
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-v", "error",
           "-i", str(src), "-map", "0:v:0"]
    if source["has_audio"]:
        cmd += ["-map", "0:a:0", "-c:a", "copy"]
    cmd += ["-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(out)]
    _run_ffmpeg(cmd)
    if not out.is_file() or out.stat().st_size == 0:
        raise InterpolationToolError(
            "export_failed", "Sortie d'interpolation vide.")
    measured = _probe(out)
    if abs(measured["fps"] - a["target_fps"]) > 0.01:
        raise InterpolationToolError(
            "export_verify_failed",
            f"Fps mesuré {measured['fps']} != cible "
            f"{a['target_fps']}.")
    data = out.read_bytes()
    return {
        "feature_id": 649, "project_id": a["project_id"],
        "asset_id": a["asset_id"], "method": a["method"],
        "engine": "ffmpeg minterpolate (mci/aobmc/bidir)"
        if a["method"] == "optical_flow"
        else "ffmpeg framerate (frame blending)",
        "target_fps": a["target_fps"], "source": source,
        "output": measured, "file": f"renders/{name}",
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data),
        "audio_copied": bool(source["has_audio"]
                             and measured["has_audio"]),
        "note_fr": "Interpolation réelle encodée par ffmpeg et "
                   "mesurée par ffprobe (fps/images/durée). "
                   "Aucun modèle IA RIFE utilisé.",
    }


def _generate_inbetween(root: Path, a: dict) -> dict:
    bundle, src, source = _checked_source(root, a)
    ffmpeg = shutil.which("ffmpeg")
    start_s, end_s = a["start_ms"] / 1000, a["end_ms"] / 1000
    duration_s = end_s - start_s
    count = a["count"]
    # Fps de sortie tel que les images tombent exactement sur les
    # timestamps intermédiaires : pas = durée/(count+1).
    fps = Fraction(count + 1, 1) / Fraction(duration_s) \
        .limit_denominator(100000)
    out_dir = bundle / "renders" / f"inbetween-{_digest_name(a)}"
    out_dir.mkdir(parents=True, exist_ok=True)
    # Segment [start, end + 1 image source] pour que l'image
    # voisine après end existe pendant l'interpolation, puis trim
    # à la durée de la plage : images à 0, pas, 2*pas, ..., count*pas.
    seg_end = min(source["duration_s"],
                  end_s + 1.0 / source["fps"])
    vf = (f"trim=start={start_s:.6f}:end={seg_end:.6f},"
          "setpts=PTS-STARTPTS,"
          + _filter_chain(a["method"], fps, duration_s,
                          source["fps"]))
    pattern = out_dir / "tmp-%04d.png"
    _run_ffmpeg(
        [ffmpeg, "-hide_banner", "-nostdin", "-y", "-v", "error",
         "-i", str(src), "-an", "-vf", vf, str(pattern)])
    produced = sorted(out_dir.glob("tmp-*.png"))
    if len(produced) < count + 1:
        raise InterpolationToolError(
            "export_failed",
            f"Images produites {len(produced)} < attendues "
            f"{count + 1} (dont l'image de début de plage).")
    frames = []
    for i, ts in enumerate(a["timestamps_ms"], start=1):
        tmp = produced[i]  # produced[0] = image à start_ms
        final = out_dir / f"frame-{i:03d}.png"
        tmp.replace(final)
        data = final.read_bytes()
        frames.append({
            "index": i, "timestamp_ms": ts,
            "file": f"renders/{out_dir.name}/{final.name}",
            "sha256": hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data),
            "width": source["width"], "height": source["height"],
        })
    for extra in produced:
        if extra.exists():
            extra.unlink()
    return {
        "feature_id": 650, "project_id": a["project_id"],
        "asset_id": a["asset_id"], "method": a["method"],
        "engine": "ffmpeg minterpolate (mci/aobmc/bidir)"
        if a["method"] == "optical_flow"
        else "ffmpeg framerate (frame blending)",
        "start_ms": a["start_ms"], "end_ms": a["end_ms"],
        "count": count, "source": source, "frames": frames,
        "note_fr": "Images intermédiaires réellement générées par "
                   "interpolation de mouvement ffmpeg aux "
                   "timestamps demandés. Aucun modèle IA RIFE "
                   "utilisé.",
    }


def call_interpolation(root: Path, name: str,
                       args: Mapping[str, Any]) -> dict:
    if name not in _BY_NAME:
        raise InterpolationToolError("unknown_tool",
                                     f"Outil inconnu : {name}")
    a = dict(args)
    with _LOCK:
        if name == "yourcut.frame_interpolation_create":
            return _create_interpolated(Path(root), a)
        return _generate_inbetween(Path(root), a)
