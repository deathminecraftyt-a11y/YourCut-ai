"""Lot 43 (wave50, 2026-12-27) : IDs matrice ``moteur_separe``
624, 625, 626, 627, 629, 640, 641, 642, 643, 644, 645 — branchés
SANS nouvel outil, comme opérations ``ai_operation`` de l'outil
existant ``yourcut.publish_metadata_generate`` (écriture approuvée
renforcée, artefacts bundle, aucune plateforme contactée).

Règle du lot : brancher seulement si un moteur local réel est
présent, sinon refus typé ``separate_engine_unavailable`` AVANT
toute demande d'approbation, explicitement NON promouvable en
matrice (aucun faux succès, aucun téléchargement, aucun cloud).

État local vérifié à l'exécution (sonde ci-dessous, jamais codé en
dur) : aucun runtime/poids de vision IA (OpenCV, MediaPipe, rembg,
ONNX Runtime, torch, ultralytics, dlib, face_recognition absents
dans l'environnement de référence) ; ffmpeg local présent avec
chromakey/delogo/scale/cas. Donc :

- 624 visages, 625 personnes (biométrie : consentement explicite
  + revue RGPD en plus du modèle), 626 émotions apparentes,
  627 objets, 629 actions, 643 remplissage génératif : REFUS typé
  non promouvable, moteur/poids licence vérifiée requis.
- 640 détourage, 641 rotoscopie, 644 remplacement de fond :
  rendus réels par chromakey ffmpeg SEULEMENT sur fond uni
  (``key_color`` fourni, ou couleur des coins mesurée homogène) ;
  fond non uniforme sans clé = même refus typé (segmentation IA
  absente). Étiquetés non-IA, non promouvables comme IA.
- 642 suppression d'objet : delogo ffmpeg sur boîte fournie
  (interpolation locale, pas de détection ni content-aware IA) ;
  sans boîte = refus typé.
- 645 upscale : scale lanczos + cas ffmpeg, fichier réel aux
  dimensions mesurées ; super-résolution IA absente, dit tel quel.

Chaque résultat porte ``matrix_id``, ``matrix_promotable: false``,
``algorithm`` {kind: deterministe_local_non_ia, cloud: false,
llm: false} et ``limits_fr``. La promotion matrice reste du
ressort de l'intégrateur, après un vrai moteur séparé provisionné.
"""
from __future__ import annotations

import functools
import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

__all__ = ["SeparateEngineError", "OPERATIONS",
           "validate_operation", "execute_operation",
           "local_engine_probe"]

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_MAX_WINDOW_S = 180.0
_MAX_OUT_W, _MAX_OUT_H = 1920, 1080
_MAX_UPSCALE_W, _MAX_UPSCALE_H = 3840, 2160

OPERATIONS: dict[str, dict[str, Any]] = {
    "face_detect": {"matrix_id": 624, "mode": "refus",
                    "label_fr": "Détection des visages",
                    "needed_fr": "moteur local type MediaPipe/"
                                 "OpenCV + poids à licence "
                                 "vérifiée, boîtes seulement, "
                                 "consentement"},
    "people_recognize": {"matrix_id": 625, "mode": "refus",
                         "label_fr": "Reconnaissance des "
                                     "personnes",
                         "needed_fr": "moteur biométrique local "
                                      "à licence permissive + "
                                      "profils enrôlés avec "
                                      "consentement explicite + "
                                      "revue vie privée/RGPD"},
    "emotion_detect": {"matrix_id": 626, "mode": "refus",
                       "label_fr": "Détection des émotions "
                                   "apparentes",
                       "needed_fr": "modèle local d'expressions "
                                    "validé (biais/erreurs), "
                                    "étiquette « émotion "
                                    "apparente » + confiance"},
    "objects_detect": {"matrix_id": 627, "mode": "refus",
                       "label_fr": "Détection des objets",
                       "needed_fr": "détecteur local + licence "
                                    "des poids, sidecar typé "
                                    "asset_id"},
    "actions_detect": {"matrix_id": 629, "mode": "refus",
                       "label_fr": "Détection des actions",
                       "needed_fr": "modèle d'actions local à "
                                    "licence vérifiée, sidecar "
                                    "typé"},
    "background_remove": {"matrix_id": 640, "mode": "chroma",
                          "label_fr": "Détourage automatique",
                          "algorithm": "chromakey ffmpeg sur "
                                       "fond uni (clé fournie ou "
                                       "coins mesurés), alpha "
                                       "WebM VP9 + PNG"},
    "rotoscope": {"matrix_id": 641, "mode": "chroma",
                  "label_fr": "Rotoscopie IA",
                  "algorithm": "masque alpha chromakey ffmpeg "
                               "image par image (fond uni), "
                               "MP4 niveaux de gris"},
    "object_remove": {"matrix_id": 642, "mode": "delogo",
                      "label_fr": "Suppression intelligente "
                                  "d'objets",
                      "algorithm": "delogo ffmpeg sur boîte "
                                   "fournie (interpolation "
                                   "locale non-IA)"},
    "generative_fill": {"matrix_id": 643, "mode": "refus",
                        "label_fr": "Remplissage génératif",
                        "needed_fr": "modèle d'inpainting "
                                     "génératif licence-vérifié "
                                     "en processus GPU séparé, "
                                     "avant/après mesuré ; le "
                                     "delogo local (642) n'est "
                                     "pas génératif"},
    "background_replace": {"matrix_id": 644, "mode": "chroma",
                           "label_fr": "Remplacement "
                                       "d'arrière-plan",
                           "algorithm": "matte chromakey ffmpeg "
                                        "(fond uni) + overlay "
                                        "sur couleur/asset fourni"},
    "video_upscale": {"matrix_id": 645, "mode": "upscale",
                      "label_fr": "Upscaling vidéo",
                      "algorithm": "scale lanczos + cas ffmpeg "
                                   "(non-IA, aucune super-"
                                   "résolution apprise)"},
}

_VISION_RUNTIMES = ("cv2", "mediapipe", "rembg", "onnxruntime",
                    "torch", "ultralytics", "dlib",
                    "face_recognition")


class SeparateEngineError(Exception):
    """Refus/erreur typé du lot 43 : code stable + message FR."""

    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _invalid(message: str) -> SeparateEngineError:
    return SeparateEngineError("invalid_argument", message)


def _refusal(op: str, detail_fr: str) -> SeparateEngineError:
    meta = OPERATIONS[op]
    return SeparateEngineError(
        "separate_engine_unavailable",
        f"{op} (matrice {meta['matrix_id']}, "
        f"{meta['label_fr']}) : {detail_fr} "
        "[non_promouvable : aucun artefact produit, aucune "
        "promotion matrice, rien téléchargé]")


@functools.lru_cache(maxsize=1)
def local_engine_probe() -> dict[str, Any]:
    """Sonde honnête des moteurs locaux (cache processus :
    un moteur installé exige un redémarrage du serveur MCP)."""
    runtimes = {name: importlib.util.find_spec(name) is not None
                for name in _VISION_RUNTIMES}
    filters: set[str] = set()
    if shutil.which("ffmpeg"):
        proc = subprocess.run(
            ["ffmpeg", "-hide_banner", "-filters"],
            capture_output=True, text=True, timeout=30)
        for line in proc.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 2:
                filters.add(parts[1])
    return {
        "vision_runtimes_present": sorted(
            name for name, present in runtimes.items() if present),
        "vision_runtimes_checked": list(_VISION_RUNTIMES),
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "ffmpeg_filters": {name: name in filters for name in
                           ("chromakey", "delogo", "scale", "cas",
                            "alphaextract", "overlay")},
    }


def _ffmpeg(args: list[str], *, timeout: int = 600) -> bytes:
    if not shutil.which("ffmpeg"):
        raise SeparateEngineError(
            "engine_unavailable",
            "ffmpeg absent : rendu local impossible.")
    proc = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", *args],
        capture_output=True, timeout=timeout)
    if proc.returncode != 0:
        raise SeparateEngineError(
            "engine_failed",
            "ffmpeg a échoué : "
            + proc.stderr.decode("utf-8", "replace")[-400:])
    return proc.stdout


def _extract_frame(source: Path, at_s: float, out: Path) -> Path:
    # WebM VP9 alpha : le décodeur natif ffmpeg perd l'alpha,
    # libvpx-vp9 le restitue (vérifié au pixel, lot 43).
    decoder = (["-c:v", "libvpx-vp9"]
               if source.suffix.lower() == ".webm" else [])
    _ffmpeg([*decoder, "-ss", f"{max(0.0, at_s):.3f}",
             "-i", str(source), "-frames:v", "1", str(out)])
    if not out.is_file() or out.stat().st_size == 0:
        raise SeparateEngineError(
            "engine_failed",
            f"Extraction d'image impossible à {at_s:.3f} s.")
    return out


def _corner_key(source: Path, at_s: float) -> dict[str, Any]:
    """Couleur des 4 coins mesurée + homogénéité (fond uni ?)."""
    from PIL import Image
    with tempfile.TemporaryDirectory(prefix="yc43-") as tmp:
        frame = _extract_frame(source, at_s, Path(tmp) / "f.png")
        with Image.open(frame) as image:
            rgb = image.convert("RGB")
            width, height = rgb.size
            patch = max(2, min(width, height) // 12)
            corners = []
            for x0, y0 in ((0, 0), (width - patch, 0),
                           (0, height - patch),
                           (width - patch, height - patch)):
                crop = rgb.crop((x0, y0, x0 + patch, y0 + patch))
                pixels = list(crop.getdata())
                corners.append(tuple(
                    sorted(p[c] for p in pixels)[len(pixels) // 2]
                    for c in range(3)))
    median = tuple(sorted(c[i] for c in corners)[1]
                   for i in range(3))
    deviation = max(abs(c[i] - median[i])
                    for c in corners for i in range(3))
    return {"key_color": "#%02X%02X%02X" % median,
            "corners_rgb": [list(c) for c in corners],
            "corner_deviation_max": deviation,
            "uniform": deviation <= 24}


def _even(value: float) -> int:
    return max(2, int(round(value)) // 2 * 2)


def _out_dims(width: int, height: int) -> tuple[int, int]:
    scale = min(1.0, _MAX_OUT_W / width, _MAX_OUT_H / height)
    return _even(width * scale), _even(height * scale)


def validate_operation(params: dict, doc: Mapping,
                       resolve: Callable, probe: Callable) -> dict:
    """Contrôles + résolution asset avant approbation.

    Les refus moteur séparé partent d'ici : aucune demande
    d'approbation n'est créée pour une opération impossible.
    Les choix dérivés (clé mesurée, fenêtre, dimensions) sont
    figés dans ``separate_frozen`` pour que l'approbation couvre
    exactement ce qui sera exécuté.
    """
    op = params["ai_operation"]
    meta = OPERATIONS[op]
    asset_id = params.get("asset_id")
    if not asset_id:
        raise _invalid(f"{op} : asset_id requis.")
    assets: dict[str, Any] = {
        "source": resolve(asset_id, ("video",))}
    info = probe(assets["source"][2])
    assets["probe"] = info
    if not info.video_codec or not info.width or not info.height:
        raise SeparateEngineError(
            "media_unreadable", f"{op} : asset sans piste vidéo "
                                "mesurable.")
    duration = float(info.duration_s or 0.0)
    if duration <= 0:
        raise SeparateEngineError(
            "media_unreadable", f"{op} : durée vidéo illisible.")
    start = params.get("start_s")
    end = params.get("end_s")
    if (start is None) != (end is None):
        raise _invalid(f"{op} : start_s et end_s ensemble.")
    start = 0.0 if start is None else float(start)
    end = duration if end is None else float(end)
    if not 0 <= start < end or end > duration + 0.05:
        raise _invalid(
            f"{op} : fenêtre {start}-{end} s hors durée réelle "
            f"({duration:.3f} s).")
    if end - start > _MAX_WINDOW_S:
        raise _invalid(
            f"{op} : fenêtre de {end - start:.1f} s > "
            f"{_MAX_WINDOW_S:.0f} s ; fournir start_s/end_s "
            "(rendu local borné).")
    frozen: dict[str, Any] = {
        "window": [round(start, 3), round(min(end, duration), 3)],
        "source_width": info.width, "source_height": info.height,
        "source_duration_s": round(duration, 3),
        "engine_probe": local_engine_probe(),
    }
    probe_engines = frozen["engine_probe"]

    if meta["mode"] == "refus":
        present = probe_engines["vision_runtimes_present"]
        state = ("runtime(s) présent(s) " + ", ".join(present)
                 + " mais aucun poids/intégration vérifié "
                   "provisionné" if present else
                 "aucun runtime vision local détecté parmi "
                 + ", ".join(_VISION_RUNTIMES))
        raise _refusal(
            op, f"moteur séparé absent ({state}) ; requis : "
                f"{meta['needed_fr']}.")

    if meta["mode"] == "chroma":
        if not probe_engines["ffmpeg_filters"].get("chromakey"):
            raise SeparateEngineError(
                "engine_unavailable",
                f"{op} : filtre chromakey ffmpeg absent.")
        key = params.get("key_color")
        if key is not None:
            if not _HEX.match(key):
                raise _invalid(
                    f"{op} : key_color #RRGGBB attendu.")
            frozen["key_color"] = key.upper()
            frozen["key_source"] = "fournie"
        else:
            sampled = _corner_key(
                assets["source"][2],
                start + min(0.5, (end - start) / 2))
            frozen["corner_sample"] = sampled
            if not sampled["uniform"]:
                raise _refusal(
                    op, "segmentation IA absente et fond non "
                        "uniforme mesuré (écart coins max "
                        f"{sampled['corner_deviation_max']}/255, "
                        f"coins {sampled['corners_rgb']}) ; "
                        "fournir key_color seulement si le fond "
                        "est réellement uni/chroma, sinon "
                        "provisionner un moteur de segmentation "
                        "local à licence vérifiée.")
            frozen["key_color"] = sampled["key_color"]
            frozen["key_source"] = "coins_mesures_fond_uni"
        similarity = params.get("threshold") or 0.18
        frozen["similarity"] = round(float(similarity), 4)
        frozen["blend"] = round(min(0.1, similarity / 3), 4)
        width, height = _out_dims(info.width, info.height)
        frozen["output_width"], frozen["output_height"] = \
            width, height
        if op == "background_replace":
            background_ids = params.get("asset_ids") or []
            if len(background_ids) > 1:
                raise _invalid(
                    "background_replace : asset_ids = au plus un "
                    "asset de fond.")
            if background_ids:
                assets["background"] = resolve(
                    background_ids[0], ("video", "image"))
                assets["background_probe"] = probe(
                    assets["background"][2])
                frozen["background_asset_id"] = background_ids[0]
            else:
                color = params.get("background_color") \
                    or "#202040"
                if not _HEX.match(color):
                    raise _invalid(
                        "background_replace : background_color "
                        "#RRGGBB attendu.")
                frozen["background_color"] = color.upper()
    elif meta["mode"] == "delogo":
        if not probe_engines["ffmpeg_filters"].get("delogo"):
            raise SeparateEngineError(
                "engine_unavailable",
                f"{op} : filtre delogo ffmpeg absent.")
        box = [params.get(name) for name in
               ("box_x", "box_y", "box_w", "box_h")]
        if any(value is None for value in box):
            raise _refusal(
                op, "suppression intelligente absente (aucune "
                    "détection d'objet locale) ; fournir "
                    "box_x/box_y/box_w/box_h pour le delogo "
                    "ffmpeg local non-IA sur boîte fixe.")
        box_x, box_y, box_w, box_h = (int(v) for v in box)
        if box_w < 4 or box_h < 4 or box_x < 2 or box_y < 2 \
                or box_x + box_w > info.width - 2 \
                or box_y + box_h > info.height - 2:
            raise _invalid(
                f"{op} : boîte {box} hors cadre utile "
                f"{info.width}x{info.height} (marge 2 px, "
                "taille >= 4 px requises par delogo).")
        frozen["box"] = {"x": box_x, "y": box_y,
                         "w": box_w, "h": box_h}
        width, height = _out_dims(info.width, info.height)
        frozen["output_width"], frozen["output_height"] = \
            width, height
    elif meta["mode"] == "upscale":
        if not probe_engines["ffmpeg_filters"].get("scale"):
            raise SeparateEngineError(
                "engine_unavailable",
                f"{op} : filtre scale ffmpeg absent.")
        factor = float(params.get("scale_factor") or 2.0)
        width = _even(info.width * factor)
        height = _even(info.height * factor)
        if width <= info.width or height <= info.height:
            raise _invalid(
                f"{op} : scale_factor {factor} ne produit pas "
                "une image plus grande.")
        if width > _MAX_UPSCALE_W or height > _MAX_UPSCALE_H:
            raise _invalid(
                f"{op} : sortie {width}x{height} > "
                f"{_MAX_UPSCALE_W}x{_MAX_UPSCALE_H} (rendu local "
                "borné) ; réduire scale_factor.")
        frozen["scale_factor"] = factor
        frozen["output_width"], frozen["output_height"] = \
            width, height
    params["separate_frozen"] = frozen
    return assets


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
        "matrix_promotable": False,
        "promotion_note_fr": "Branchement local partiel non-IA : "
                             "ne pas promouvoir l'ID matrice "
                             "moteur_separe sans vrai moteur "
                             "séparé provisionné et prouvé.",
        "artifact": artifacts[0] if artifacts else None,
        "artifacts": artifacts,
        "result": payload,
        "limits_fr": limits,
        "published": False,
    }


def _write_json(work: Path, name: str, payload: Mapping) -> Path:
    path = work / name
    path.write_text(json.dumps(payload, ensure_ascii=False,
                               indent=2), encoding="utf-8")
    return path


def _histogram_stats(channel) -> dict[str, Any]:
    histogram = channel.histogram()
    total = sum(histogram) or 1
    mean = sum(i * count for i, count in enumerate(histogram)) \
        / total
    return {"mean": round(mean, 2),
            "zero_ratio": round(histogram[0] / total, 4),
            "full_ratio": round(histogram[255] / total, 4)}


def _alpha_stats(png: Path) -> dict[str, Any]:
    from PIL import Image
    with Image.open(png) as image:
        rgba = image.convert("RGBA")
        stats = _histogram_stats(rgba.getchannel("A"))
        stats["width"], stats["height"] = rgba.size
        stats["mode"] = image.mode
    return stats


def _gray_stats(png: Path) -> dict[str, Any]:
    from PIL import Image
    with Image.open(png) as image:
        gray = image.convert("L")
        stats = _histogram_stats(gray)
        stats["width"], stats["height"] = gray.size
    return stats


def execute_operation(params: dict, bundle: Path, doc: dict,
                      assets: dict, work: Path,
                      publish: Callable) -> dict:
    """Exécute l'opération approuvée ; ``publish(path, kind, fmt,
    measurements) -> artifact`` publie dans bundle/exports/."""
    op = params["ai_operation"]
    frozen = params.get("separate_frozen") or {}
    start, end = frozen["window"]
    window = round(end - start, 3)
    source = assets["source"][2]
    info = assets["probe"]
    width = frozen["output_width"]
    height = frozen["output_height"]
    mid = window / 2
    artifacts: list[dict] = []
    payload: dict[str, Any] = {
        "asset_id": params["asset_id"],
        "window_s": [start, end],
        "source": {"width": info.width, "height": info.height,
                   "duration_s": frozen["source_duration_s"]},
        "output": {"width": width, "height": height,
                   "duration_s": window},
        "engine_probe": frozen["engine_probe"],
    }
    seek = ["-ss", f"{start:.3f}", "-t", f"{window:.3f}",
            "-i", str(source)]
    audio_map = (["-map", "0:a?", "-c:a", "aac"]
                 if info.audio_codec else [])

    if op in ("background_remove", "rotoscope",
              "background_replace"):
        key_hex = "0x" + frozen["key_color"].lstrip("#")
        chroma = (f"format=rgba,chromakey={key_hex}:"
                  f"{frozen['similarity']:.4f}:"
                  f"{frozen['blend']:.4f}")
        payload.update({
            "key_color": frozen["key_color"],
            "key_source": frozen["key_source"],
            "similarity": frozen["similarity"],
            "blend": frozen["blend"]})
        if frozen.get("corner_sample"):
            payload["corner_sample"] = frozen["corner_sample"]
        if op == "background_remove":
            produced = work / "detourage_alpha.webm"
            _ffmpeg([*seek, "-vf",
                     f"{chroma},scale={width}:{height},"
                     "format=yuva420p",
                     "-map", "0:v", "-c:v", "libvpx-vp9",
                     "-pix_fmt", "yuva420p", "-auto-alt-ref", "0",
                     "-b:v", "0", "-crf", "28",
                     "-deadline", "good", "-cpu-used", "4",
                     "-row-mt", "1", str(produced)])
            frame = _extract_frame(produced, mid,
                                   work / "detourage.png")
            payload["alpha_frame"] = _alpha_stats(frame)
            artifacts.append(publish(
                produced, "ai_background_alpha", "webm",
                {"width": width, "height": height,
                 "alpha": payload["alpha_frame"]}))
            artifacts.append(publish(
                frame, "ai_background_alpha_frame", "png",
                {"alpha": payload["alpha_frame"]}))
            limits = [
                "Détourage par chromakey sur fond uni seulement "
                f"(clé {frozen['key_color']}, source "
                f"{frozen['key_source']}) : aucune segmentation "
                "IA de sujet, fond complexe = refus typé.",
                "WebM VP9 alpha sans piste audio ; PNG = image "
                "au milieu de la fenêtre."]
        elif op == "rotoscope":
            produced = work / "masque_rotoscopie.mp4"
            # alphaextract exige un format alpha négocié :
            # yuva420p avant chromakey (rgba échoue, vérifié).
            _ffmpeg([*seek, "-vf",
                     f"scale={width}:{height},format=yuva420p,"
                     f"chromakey={key_hex}:"
                     f"{frozen['similarity']:.4f}:"
                     f"{frozen['blend']:.4f},alphaextract,"
                     "format=yuv420p",
                     "-map", "0:v", "-c:v", "libx264",
                     "-pix_fmt", "yuv420p", str(produced)])
            frame = _extract_frame(produced, mid,
                                   work / "masque.png")
            payload["mask_frame"] = _gray_stats(frame)
            artifacts.append(publish(
                produced, "ai_rotoscope_mask", "mp4",
                {"width": width, "height": height,
                 "mask": payload["mask_frame"]}))
            artifacts.append(publish(
                frame, "ai_rotoscope_mask_frame", "png",
                {"mask": payload["mask_frame"]}))
            limits = [
                "Masque par chromakey fond uni image par image, "
                "pas de rotoscopie IA/magic mask : sujet suivi "
                "seulement tant que la clé sépare le fond.",
                "Masque MP4 niveaux de gris sans audio, non "
                "éditable en courbes dans ce lot."]
        else:
            produced = work / "fond_remplace.mp4"
            if assets.get("background"):
                background = assets["background"][2]
                background_kind = assets["background"][0].get(
                    "kind")
                if background_kind == "image":
                    bg_input = ["-loop", "1", "-t",
                                f"{window:.3f}", "-i",
                                str(background)]
                else:
                    bg_input = ["-stream_loop", "-1", "-t",
                                f"{window:.3f}", "-i",
                                str(background)]
                payload["background_asset_id"] = \
                    frozen["background_asset_id"]
            else:
                color = "0x" + frozen["background_color"] \
                    .lstrip("#")
                bg_input = ["-f", "lavfi", "-i",
                            f"color=c={color}:s={width}x{height}"
                            f":r=30:d={window:.3f}"]
                payload["background_color"] = \
                    frozen["background_color"]
            filter_complex = (
                f"[0:v]{chroma},scale={width}:{height}[fg];"
                f"[1:v]scale={width}:{height}:"
                "force_original_aspect_ratio=increase,"
                f"crop={width}:{height},setsar=1[bg];"
                "[bg][fg]overlay=0:0:format=auto,"
                "format=yuv420p[v]")
            _ffmpeg([*seek, *bg_input,
                     "-filter_complex", filter_complex,
                     "-map", "[v]", *audio_map,
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-t", f"{window:.3f}", str(produced)])
            frame = _extract_frame(produced, mid,
                                   work / "fond_remplace.png")
            payload["frame"] = _gray_stats(frame)
            artifacts.append(publish(
                produced, "ai_background_replaced", "mp4",
                {"width": width, "height": height}))
            artifacts.append(publish(
                frame, "ai_background_replaced_frame", "png",
                {"width": width, "height": height}))
            limits = [
                "Remplacement par matte chromakey fond uni + "
                "overlay : aucune segmentation/matting IA, "
                "bords = qualité de la clé.",
                "Fond asset bouclé/étiré en crop plein cadre ; "
                "fond couleur = aplat fourni ou défaut."]
    elif op == "object_remove":
        box = frozen["box"]
        produced = work / "objet_supprime.mp4"
        _ffmpeg([*seek, "-vf",
                 f"delogo=x={box['x']}:y={box['y']}:"
                 f"w={box['w']}:h={box['h']},"
                 f"scale={width}:{height},format=yuv420p",
                 "-map", "0:v", *audio_map,
                 "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 str(produced)])
        before = _extract_frame(source, start + mid,
                                work / "avant.png")
        after = _extract_frame(produced, mid, work / "apres.png")
        from PIL import Image, ImageChops
        with Image.open(before) as img_before, \
                Image.open(after) as img_after:
            scale_x = width / info.width
            scale_y = height / info.height
            region = (int(box["x"] * scale_x),
                      int(box["y"] * scale_y),
                      int((box["x"] + box["w"]) * scale_x),
                      int((box["y"] + box["h"]) * scale_y))
            diff = ImageChops.difference(
                img_before.convert("RGB").resize((width, height))
                .crop(region),
                img_after.convert("RGB").crop(region))
            channels = [_histogram_stats(diff.getchannel(c))["mean"]
                        for c in range(3)]
        payload["box"] = box
        payload["box_mean_abs_diff_rgb"] = channels
        artifacts.append(publish(
            produced, "ai_object_removed", "mp4",
            {"width": width, "height": height, "box": box,
             "box_mean_abs_diff_rgb": channels}))
        artifacts.append(publish(
            after, "ai_object_removed_frame", "png",
            {"box": box}))
        limits = [
            "Suppression = delogo ffmpeg sur boîte fixe fournie "
            "(interpolation des bords) : aucune détection, "
            "aucun content-aware/inpainting IA, objet mobile "
            "non suivi.",
            "Avant/après mesuré dans la boîte seulement "
            "(box_mean_abs_diff_rgb)."]
    elif op == "video_upscale":
        produced = work / "upscale.mp4"
        cas = ",cas=0.6" if frozen["engine_probe"][
            "ffmpeg_filters"].get("cas") else ""
        _ffmpeg([*seek, "-vf",
                 f"scale={width}:{height}:flags=lanczos{cas},"
                 "format=yuv420p",
                 "-map", "0:v", *audio_map,
                 "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-crf", "18", str(produced)])
        frame = _extract_frame(produced, mid,
                               work / "upscale.png")
        payload["scale_factor"] = frozen["scale_factor"]
        payload["frame"] = _gray_stats(frame)
        artifacts.append(publish(
            produced, "ai_video_upscaled", "mp4",
            {"width": width, "height": height,
             "scale_factor": frozen["scale_factor"]}))
        artifacts.append(publish(
            frame, "ai_video_upscaled_frame", "png",
            {"width": width, "height": height}))
        limits = [
            "Upscale lanczos + cas (netteté) : aucune "
            "super-résolution IA, aucun détail inventé/récupéré "
            "au-delà de l'interpolation.",
            f"Sortie bornée {_MAX_UPSCALE_W}x{_MAX_UPSCALE_H}, "
            "dimensions mesurées sur l'image extraite."]
    else:  # refus déjà émis en validation ; défense en profondeur
        raise _refusal(op, "moteur séparé absent.")
    artifacts.append(publish(
        _write_json(work, f"{op}.json", payload),
        f"ai_{op}_report", "json", {"matrix_id":
                                    OPERATIONS[op]["matrix_id"]}))
    return _result(op, artifacts, payload, limits)
