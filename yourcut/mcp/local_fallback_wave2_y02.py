"""Lot wave2-y02 (2026-12-27) — IDs 500<=id<900, statuts
``moteur_separe``/``materiel_cloud_licence``, fallback local réel.

Branchés SANS nouvel outil, comme opérations ``ai_operation`` de
l'outil existant ``yourcut.publish_metadata_generate`` (écriture
approuvée renforcée, artefacts bundle, aucune plateforme contactée).

Fallbacks réels, consommateur réel (fichier publié dans le bundle,
relu et mesuré ffprobe/PIL), aucun cloud/compte/matériel/modèle :
- 594 vidéo depuis texte, 600 image depuis texte, 601 animation :
  scène procédurale déterministe seedée par le texte (PIL+ffmpeg),
  étiquetée non-IA — ce n'est pas un modèle génératif.
- 595 vidéo depuis image : Ken Burns (zoompan ffmpeg).
- 596 vidéo depuis vidéo : variante stylisée mesurée (eq/hue/
  unsharp), pas une régénération IA.
- 597 séquence complémentaire : B-roll procédural aux couleurs
  moyennes mesurées de la source.
- 598 extension : boucle ping-pong réelle jusqu'à la durée cible
  mesurée, pas une prédiction de frames.
- 647 restauration : pipeline ffmpeg hqdn3d fort/deflicker/eq, bruit
  temporel mesuré avant/après, pas un modèle de restauration.
- 648 colorisation : LUT locale luma->palette, saturation mesurée,
  pas une colorisation IA sémantique.
- 609 synchronisation labiale : aucun modèle visage local =
  refus typé ``separate_engine_unavailable`` avant approbation,
  non promouvable, aucun artefact.

``promotable_fallback_local=True`` = le fallback local est prouvé
par appel MCP réel ; ``matrix_promotable=False`` = l'ID matrice
moteur_separe/materiel_cloud_licence n'est pas promu comme moteur
IA/cloud/matériel, la promotion reste à l'intégrateur.
"""
from __future__ import annotations

import colorsys
import hashlib
import json
import math
import random
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable, Mapping

__all__ = ["OPERATIONS", "LocalFallbackError",
           "validate_operation", "execute_operation"]

OPERATIONS: dict[str, dict[str, Any]] = {
    "video_generate_text": {
        "matrix_id": 594, "needs": "text",
        "label_fr": "Génération de vidéos depuis un texte",
        "algorithm": "scène procédurale PIL seedée par le texte "
                     "+ encodage ffmpeg (non-IA)"},
    "video_generate_image": {
        "matrix_id": 595, "needs": "image",
        "label_fr": "Génération de vidéos depuis une image",
        "algorithm": "Ken Burns zoompan ffmpeg sur l'image "
                     "fournie (non-IA)"},
    "video_generate_video": {
        "matrix_id": 596, "needs": "video",
        "label_fr": "Génération de vidéos depuis une vidéo",
        "algorithm": "variante stylisée ffmpeg eq/hue/unsharp "
                     "mesurée vs source (non-IA)"},
    "video_generate_complementary": {
        "matrix_id": 597, "needs": "video",
        "label_fr": "Génération de séquences complémentaires",
        "algorithm": "B-roll procédural PIL aux couleurs "
                     "moyennes mesurées de la source (non-IA)"},
    "video_extend": {
        "matrix_id": 598, "needs": "video",
        "label_fr": "Extension d'une vidéo",
        "algorithm": "boucle ping-pong ffmpeg jusqu'à la durée "
                     "cible mesurée (non-IA)"},
    "image_generate": {
        "matrix_id": 600, "needs": "text",
        "label_fr": "Génération d'images",
        "algorithm": "image procédurale PIL seedée par le texte "
                     "(non-IA)"},
    "animation_generate": {
        "matrix_id": 601, "needs": "text",
        "label_fr": "Génération d'animations",
        "algorithm": "GIF procédural PIL seedé par le texte "
                     "(non-IA)"},
    "old_video_restore": {
        "matrix_id": 647, "needs": "video",
        "label_fr": "Restauration de vidéos anciennes",
        "algorithm": "pipeline ffmpeg hqdn3d/deflicker/eq/"
                     "unsharp, bruit temporel mesuré (non-IA)"},
    "colorize_bw": {
        "matrix_id": 648, "needs": "video",
        "label_fr": "Colorisation de vidéos en noir et blanc",
        "algorithm": "LUT locale PIL luma->palette, saturation "
                     "mesurée (non-IA, non sémantique)"},
    "ai_lipsync_create": {
        "matrix_id": 609, "needs": "refus",
        "label_fr": "Synchronisation labiale",
        "needed_fr": "modèle lip-sync local à licence vérifiée "
                     "+ visage réel consenti ; aucun modèle "
                     "visage présent localement"},
}

_WIDTH, _HEIGHT, _FPS = 320, 180, 10
_MAX_SOURCE_S = 10.0
_MAX_TARGET_S = 30.0


class LocalFallbackError(Exception):
    """Refus/erreur typé du lot y02 : code stable + message FR."""

    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _invalid(message: str) -> LocalFallbackError:
    return LocalFallbackError("invalid_argument", message)


def validate_operation(params: dict, doc: Mapping,
                       resolve: Callable, probe: Callable) -> dict:
    """Contrôles + résolution asset avant approbation.

    Le refus 609 part d'ici : aucune demande d'approbation n'est
    créée. Les choix dérivés sont figés dans ``y02_frozen`` pour
    que l'approbation couvre exactement ce qui sera exécuté.
    """
    op = params["ai_operation"]
    meta = OPERATIONS[op]
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise LocalFallbackError(
            "engine_unavailable",
            f"{op} : ffmpeg/ffprobe absent, fallback local "
            "impossible sur cette machine.")
    if meta["needs"] == "refus":
        raise LocalFallbackError(
            "separate_engine_unavailable",
            f"{op} (matrice {meta['matrix_id']}, "
            f"{meta['label_fr']}) : moteur séparé absent ; "
            f"requis : {meta['needed_fr']}. "
            "[non_promouvable : aucun artefact produit, aucune "
            "promotion matrice, rien téléchargé]")
    duration = params.get("duration_s")
    duration = 2.0 if duration is None else float(duration)
    if not 0.5 <= duration <= _MAX_TARGET_S:
        raise _invalid(
            f"{op} : duration_s {duration} hors "
            f"[0.5, {_MAX_TARGET_S:.0f}] (rendu local borné).")
    if op != "video_extend" and duration > 10.0:
        raise _invalid(
            f"{op} : duration_s {duration} > 10 s "
            "(rendu local borné).")
    frozen: dict[str, Any] = {
        "width": _WIDTH, "height": _HEIGHT, "fps": _FPS,
        "duration_s": round(duration, 3)}
    assets: dict[str, Any] = {}
    if meta["needs"] == "text":
        text = (params.get("text") or "").strip()
        if not text:
            raise _invalid(f"{op} : text requis (prompt local).")
        if len(text) > 500:
            raise _invalid(f"{op} : text > 500 caractères.")
        frozen["text"] = text
        frozen["seed"] = hashlib.sha256(
            text.encode("utf-8")).hexdigest()[:16]
    else:
        asset_id = params.get("asset_id")
        if not asset_id:
            raise _invalid(f"{op} : asset_id requis.")
        kind = "image" if meta["needs"] == "image" else "video"
        assets["source"] = resolve(asset_id, (kind,))
        info = probe(assets["source"][2])
        assets["probe"] = info
        if not info.width or not info.height:
            raise LocalFallbackError(
                "media_unreadable",
                f"{op} : asset sans dimensions mesurables.")
        frozen["source_width"] = info.width
        frozen["source_height"] = info.height
        if kind == "video":
            source_duration = float(info.duration_s or 0.0)
            if source_duration <= 0:
                raise LocalFallbackError(
                    "media_unreadable",
                    f"{op} : durée vidéo illisible.")
            frozen["source_duration_s"] = round(source_duration, 3)
            frozen["window_s"] = round(
                min(source_duration, _MAX_SOURCE_S), 3)
            if op == "video_extend" and \
                    duration <= source_duration:
                raise _invalid(
                    f"video_extend : duration_s {duration} doit "
                    f"dépasser la durée source mesurée "
                    f"({source_duration:.3f} s).")
    params["y02_frozen"] = frozen
    return assets


def _ffmpeg(args: list[str], *, timeout: int = 600) -> None:
    proc = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", *args],
        capture_output=True, timeout=timeout)
    if proc.returncode != 0:
        raise LocalFallbackError(
            "engine_failed",
            "ffmpeg a échoué : "
            + proc.stderr.decode("utf-8", "replace")[-400:])


def _probe_file(path: Path) -> dict[str, Any]:
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=codec_name,width,height",
         "-show_entries", "format=duration", "-of", "json",
         str(path)], capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise LocalFallbackError(
            "engine_failed", f"ffprobe illisible : {path.name}")
    data = json.loads(proc.stdout)
    stream = data["streams"][0] if data["streams"] else {}
    return {"codec": stream.get("codec_name"),
            "width": stream.get("width"),
            "height": stream.get("height"),
            "duration_s": round(
                float(data["format"].get("duration") or 0), 3)}


def _palette(seed_hex: str) -> list[tuple[int, int, int]]:
    rng = random.Random(int(seed_hex[:8], 16))
    base = rng.random()
    colors = []
    for i in range(5):
        r, g, b = colorsys.hsv_to_rgb(
            (base + i * 0.13) % 1.0, 0.65, 0.45 + 0.12 * i)
        colors.append((int(r * 255), int(g * 255), int(b * 255)))
    return colors


def _scene_frame(seed_hex: str, text: str, index: int,
                 total: int, palette=None):
    """Image procédurale déterministe : dégradé + formes mobiles."""
    from PIL import Image, ImageDraw
    rng = random.Random(int(seed_hex[:8], 16))
    colors = palette or _palette(seed_hex)
    img = Image.new("RGB", (_WIDTH, _HEIGHT))
    draw = ImageDraw.Draw(img, "RGBA")
    top, bottom = colors[0], colors[-1]
    for y in range(_HEIGHT):
        t = y / max(1, _HEIGHT - 1)
        draw.line([(0, y), (_WIDTH, y)], fill=tuple(
            int(top[c] + (bottom[c] - top[c]) * t)
            for c in range(3)))
    phase = index / max(1, total)
    for i in range(7):
        cx = rng.uniform(0, _WIDTH)
        cy = rng.uniform(0, _HEIGHT)
        radius = rng.uniform(14, 52)
        drift = math.sin(2 * math.pi * (phase + i / 7)) * 26
        color = colors[i % len(colors)]
        draw.ellipse(
            [cx - radius + drift, cy - radius,
             cx + radius + drift, cy + radius],
            fill=(*color, 150))
    sun_x = _WIDTH * (0.15 + 0.7 * phase)
    sun_y = _HEIGHT * (0.75 - 0.45 * math.sin(math.pi * phase))
    draw.ellipse([sun_x - 22, sun_y - 22, sun_x + 22, sun_y + 22],
                 fill=(255, 230, 150, 255))
    label = text[:48]
    draw.rectangle([0, _HEIGHT - 24, _WIDTH, _HEIGHT],
                   fill=(0, 0, 0, 140))
    draw.text((8, _HEIGHT - 18), label, fill=(255, 255, 255))
    return img


def _frame_stats(img) -> dict[str, Any]:
    from PIL import ImageStat
    rgb = img.convert("RGB")
    stat = ImageStat.Stat(rgb)
    return {"width": rgb.size[0], "height": rgb.size[1],
            "mean_rgb": [round(v, 2) for v in stat.mean],
            "color_stddev_mean": round(
                sum(stat.stddev) / 3, 2)}


def _saturation(img) -> float:
    hsv = img.convert("HSV")
    data = list(hsv.getchannel("S").getdata())
    return round(sum(data) / max(1, len(data)) / 255, 4)


def _extract_frame(source: Path, at_s: float, out: Path) -> Path:
    _ffmpeg(["-ss", f"{max(0.0, at_s):.3f}", "-i", str(source),
             "-frames:v", "1", str(out)])
    if not out.is_file() or out.stat().st_size == 0:
        raise LocalFallbackError(
            "engine_failed",
            f"Extraction d'image impossible à {at_s:.3f} s.")
    return out


def _encode_frames(frames_dir: Path, out: Path) -> None:
    _ffmpeg(["-framerate", str(_FPS), "-i",
             str(frames_dir / "f%04d.png"),
             "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-r", str(_FPS), str(out)])


def _result(op: str, artifacts: list[dict], payload: dict,
            limits: list[str]) -> dict:
    meta = OPERATIONS[op]
    return {
        "ai_operation": op,
        "matrix_id": meta["matrix_id"],
        "algorithm": {"kind": "deterministe_local_non_ia",
                      "name": meta["algorithm"],
                      "cloud": False, "llm": False,
                      "separate_ai_engine_present": False},
        "fallback_local_reel": True,
        "promotable_fallback_local": True,
        "matrix_promotable": False,
        "promotion_note_fr": "Fallback local réel prouvé par "
                             "appel MCP ; ne pas promouvoir "
                             "l'ID matrice comme moteur IA/"
                             "cloud/matériel sans vrai moteur "
                             "séparé provisionné et prouvé.",
        "artifact": artifacts[0] if artifacts else None,
        "artifacts": artifacts,
        "result": payload,
        "limits_fr": limits,
        "published": False,
    }


def execute_operation(params: dict, bundle: Path, doc: dict,
                      assets: dict, work: Path,
                      publish: Callable) -> dict:
    """Exécute l'opération approuvée ; ``publish(path, kind, fmt,
    measurements) -> artifact`` publie dans bundle/exports/."""
    from PIL import Image
    op = params["ai_operation"]
    frozen = params.get("y02_frozen") or {}
    duration = float(frozen.get("duration_s") or 2.0)
    total_frames = max(2, int(round(duration * _FPS)))
    payload: dict[str, Any] = {
        "output": {"width": _WIDTH, "height": _HEIGHT,
                   "duration_s": duration}}
    if frozen.get("source_duration_s") is not None:
        payload["source"] = {
            "width": frozen["source_width"],
            "height": frozen["source_height"],
            "duration_s": frozen["source_duration_s"]}
    artifacts: list[dict] = []
    limits: list[str] = []
    produced: Path
    kind = fmt = ""

    if op in ("video_generate_text", "image_generate",
              "animation_generate"):
        seed, text = frozen["seed"], frozen["text"]
        payload.update({"text": text, "seed": seed})
        frames = [_scene_frame(seed, text, i, total_frames)
                  for i in range(total_frames)]
        payload["frame"] = _frame_stats(frames[len(frames) // 2])
        if op == "image_generate":
            produced = work / "image_generee.png"
            frames[0].save(produced)
            kind, fmt = "local_image_generated", "png"
            payload["output"] = {"width": _WIDTH,
                                 "height": _HEIGHT}
        elif op == "animation_generate":
            produced = work / "animation.gif"
            frames[0].save(
                produced, save_all=True,
                append_images=frames[1:],
                duration=int(1000 / _FPS), loop=0)
            kind, fmt = "local_animation_generated", "gif"
            payload["frames"] = len(frames)
        else:
            frames_dir = work / "frames"
            frames_dir.mkdir()
            for i, frame in enumerate(frames):
                frame.save(frames_dir / f"f{i:04d}.png")
            produced = work / "video_generee.mp4"
            _encode_frames(frames_dir, produced)
            kind, fmt = "local_video_generated", "mp4"
            payload["output"].update(_probe_file(produced))
        limits = ["Génération procédurale locale déterministe "
                  "(seed du texte) : aucun modèle génératif, "
                  "aucun cloud, le texte n'est pas interprété "
                  "sémantiquement."]

    elif op == "video_generate_image":
        source = assets["source"][2]
        produced = work / "video_depuis_image.mp4"
        zoom = (f"scale=640:360,zoompan=z='min(zoom+0.0015,1.3)'"
                f":d={total_frames}:s={_WIDTH}x{_HEIGHT}"
                f":fps={_FPS}")
        _ffmpeg(["-loop", "1", "-i", str(source), "-vf", zoom,
                 "-t", f"{duration:.3f}", "-c:v", "libx264",
                 "-pix_fmt", "yuv420p", str(produced)])
        kind, fmt = "local_video_from_image", "mp4"
        payload["output"].update(_probe_file(produced))
        frame = _extract_frame(produced, duration / 2,
                               work / "frame.png")
        with Image.open(frame) as img:
            payload["frame"] = _frame_stats(img)
        limits = ["Animation Ken Burns de l'image fournie "
                  "(zoompan) : aucun contenu nouveau généré "
                  "par un modèle."]

    elif op in ("video_generate_video", "old_video_restore",
                "colorize_bw", "video_generate_complementary",
                "video_extend"):
        source = assets["source"][2]
        window = float(frozen["window_s"])
        if op == "video_generate_video":
            produced = work / "video_variante.mp4"
            _ffmpeg(["-t", f"{window:.3f}", "-i", str(source),
                     "-vf", f"scale={_WIDTH}:{_HEIGHT},"
                            "eq=saturation=1.6:contrast=1.15,"
                            "hue=h=25,unsharp=5:5:0.8",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-an", str(produced)])
            kind, fmt = "local_video_variant", "mp4"
            mid = window / 2
            before = _extract_frame(source, mid, work / "av.png")
            after = _extract_frame(produced, mid, work / "ap.png")
            with Image.open(before) as a, Image.open(after) as b:
                a_rgb = a.convert("RGB").resize((_WIDTH, _HEIGHT))
                b_rgb = b.convert("RGB")
                pairs = list(zip(a_rgb.getdata(),
                                 b_rgb.getdata()))
                payload["frame_mean_abs_diff_rgb"] = [
                    round(sum(abs(x[c] - y[c]) for x, y in pairs)
                          / len(pairs), 2)
                    for c in range(3)]
                payload["frame_mean_abs_diff_rgb_max"] = max(
                    payload["frame_mean_abs_diff_rgb"])
                payload["frame"] = _frame_stats(b_rgb)
            limits = ["Variante stylisée déterministe de la "
                      "source : aucune régénération IA."]
        elif op == "old_video_restore":
            produced = work / "video_restauree.mp4"
            _ffmpeg(["-t", f"{window:.3f}", "-i", str(source),
                     "-vf", f"scale={_WIDTH}:{_HEIGHT},"
                            "hqdn3d=12:9:18:13.5,deflicker,"
                            "eq=contrast=1.03:brightness=0.01",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-an", str(produced)])
            kind, fmt = "local_video_restored", "mp4"

            def temporal_diff(path: Path) -> float:
                t0 = max(0.0, window / 2 - 0.05)
                f1 = _extract_frame(path, t0, work / "t1.png")
                f2 = _extract_frame(path, t0 + 0.1,
                                    work / "t2.png")
                with Image.open(f1) as a, Image.open(f2) as b:
                    ga = list(a.convert("L").resize(
                        (_WIDTH, _HEIGHT)).getdata())
                    gb = list(b.convert("L").resize(
                        (_WIDTH, _HEIGHT)).getdata())
                return round(
                    sum(abs(x - y) for x, y in zip(ga, gb))
                    / len(ga), 3)

            payload["temporal_diff_before"] = temporal_diff(source)
            payload["temporal_diff_after"] = temporal_diff(produced)
            limits = ["Pipeline de débruitage ffmpeg mesuré : "
                      "aucun modèle de restauration IA, les "
                      "détails perdus ne sont pas reconstruits."]
        elif op == "colorize_bw":
            frames_dir = work / "frames"
            frames_dir.mkdir()
            _ffmpeg(["-t", f"{window:.3f}", "-i", str(source),
                     "-vf", f"fps={_FPS},scale={_WIDTH}:{_HEIGHT}",
                     str(frames_dir / "f%04d.png")])
            paths = sorted(frames_dir.glob("f*.png"))
            if not paths:
                raise LocalFallbackError(
                    "engine_failed", "Aucune frame extraite.")
            # Palette luma : ombres bleues, tons moyens chauds,
            # hautes lumières dorées (LUT locale, non sémantique).
            stops = [(0, (24, 32, 72)), (96, (112, 84, 72)),
                     (170, (196, 144, 104)), (255, (248, 224, 176))]
            lut = []
            for value in range(256):
                for (v0, c0), (v1, c1) in zip(stops, stops[1:]):
                    if v0 <= value <= v1:
                        t = (value - v0) / max(1, v1 - v0)
                        lut.append(tuple(int(
                            c0[c] + (c1[c] - c0[c]) * t)
                            for c in range(3)))
                        break
            with Image.open(paths[len(paths) // 2]) as img:
                payload["saturation_before"] = _saturation(img)
            for path in paths:
                with Image.open(path) as img:
                    gray = img.convert("L")
                colored = Image.merge("RGB", tuple(
                    gray.point([lut[v][c] for v in range(256)])
                    for c in range(3)))
                colored.save(path)
            with Image.open(paths[len(paths) // 2]) as img:
                payload["saturation_after"] = _saturation(img)
                payload["frame"] = _frame_stats(img)
            produced = work / "video_colorisee.mp4"
            _encode_frames(frames_dir, produced)
            kind, fmt = "local_video_colorized", "mp4"
            limits = ["Colorisation par LUT locale selon la "
                      "luminance : aucune compréhension "
                      "sémantique des objets/couleurs réelles."]
        elif op == "video_generate_complementary":
            frame = _extract_frame(source, window / 2,
                                   work / "source.png")
            with Image.open(frame) as img:
                mean = _frame_stats(img)["mean_rgb"]
            payload["source_mean_rgb"] = mean
            base = tuple(int(v) for v in mean)
            palette = [tuple(max(0, min(255, int(
                base[c] * factor))) for c in range(3))
                       for factor in (0.55, 0.8, 1.0, 1.25, 1.5)]
            seed = hashlib.sha256(
                f"complement-{mean}".encode()).hexdigest()[:16]
            frames_dir = work / "frames"
            frames_dir.mkdir()
            for i in range(total_frames):
                _scene_frame(seed, "séquence complémentaire",
                             i, total_frames,
                             palette=palette).save(
                                 frames_dir / f"f{i:04d}.png")
            produced = work / "sequence_complementaire.mp4"
            _encode_frames(frames_dir, produced)
            kind, fmt = "local_complementary_sequence", "mp4"
            limits = ["B-roll procédural accordé aux couleurs "
                      "moyennes mesurées : aucun contenu "
                      "sémantiquement complémentaire généré "
                      "par un modèle."]
        else:  # video_extend
            pingpong = work / "pingpong.mp4"
            _ffmpeg(["-t", f"{window:.3f}", "-i", str(source),
                     "-filter_complex",
                     f"[0:v]scale={_WIDTH}:{_HEIGHT},split[a][b];"
                     "[b]reverse[r];[a][r]concat=n=2:v=1:a=0[v]",
                     "-map", "[v]", "-c:v", "libx264",
                     "-pix_fmt", "yuv420p", "-an", str(pingpong)])
            produced = work / "video_etendue.mp4"
            _ffmpeg(["-stream_loop", "-1", "-i", str(pingpong),
                     "-t", f"{duration:.3f}", "-c:v", "libx264",
                     "-pix_fmt", "yuv420p", "-an", str(produced)])
            kind, fmt = "local_video_extended", "mp4"
            limits = ["Extension par boucle ping-pong réelle : "
                      "aucune frame prédite par un modèle, le "
                      "contenu se répète en aller-retour."]
        payload["output"].update(_probe_file(produced))
    else:  # pragma: no cover - enum fermé côté registre
        raise _invalid(f"{op} : opération y02 inconnue.")

    artifacts.append(publish(
        produced, kind, fmt,
        {"matrix_id": OPERATIONS[op]["matrix_id"],
         "output": payload["output"]}))
    report = work / "rapport_y02.json"
    report.write_text(json.dumps(
        {"ai_operation": op,
         "matrix_id": OPERATIONS[op]["matrix_id"],
         "algorithm": OPERATIONS[op]["algorithm"],
         "result": payload, "limits_fr": limits},
        ensure_ascii=False, indent=2), encoding="utf-8")
    artifacts.append(publish(
        report, "local_fallback_report", "json",
        {"matrix_id": OPERATIONS[op]["matrix_id"]}))
    return _result(op, artifacts, payload, limits)
