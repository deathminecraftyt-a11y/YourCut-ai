"""Mire alpha Effets -> Montage : straight vs premultiplied, bord noir.

Le piège classique de la passation Effets -> Montage : l'effet exporte un
RGBA premultiplié (RGB déjà multiplié par l'alpha) alors que le montage
(PNG, overlay FFmpeg) le lit en straight (alpha non associé). Le composite
multiplie alors une deuxième fois par l'alpha sur le bord doux : frange
sombre / bord noir. Même symptôme si le RGB est mis à zéro là où A < 255.

Cette mire génère le même disque blanc à bord doux (rampe d'alpha linéaire)
en trois variantes, puis mesure les pixels de bord :

- ``straight``       : RGB = blanc partout, A = rampe (passation correcte) ;
- ``premultiplied``  : RGB = blanc * A/255 (produit par le filtre FFmpeg
  ``geq``, stocké dans un PNG donc étiqueté straight : le bug) ;
- ``black_rgb``      : RGB = noir dès que A < 255 (autre forme du bug).

Chaque variante est compositée sur un fond connu avec l'``overlay`` FFmpeg
(le geste du montage), et l'assombrissement du bord est mesuré contre le
composite de référence calculé depuis l'alpha idéal. Si FFmpeg est absent,
repli Python pur : variantes .rgba et composite analytique, signalé dans
le verdict (``ffmpeg_present: false``), jamais silencieux.

Verdict JSON : classification du bord (straight / premultiplied /
black_rgb, par erreur moyenne aux trois hypothèses), assombrissement
moyen/max, fraction de pixels de bord assombris de plus de 16/255, halo
clair symétrique si lu en premultiplié, SHA256 des variantes, seuils et
``unverified`` obligatoire (skill evidence-based-completion).

CLI : ``python3 -m yourcut.qa.alpha_mire [dossier_sortie]``
(exit 0 si pass, 2 si fail, comme le CLI QA existant).
"""
import hashlib
import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path

from ..engines._confinement import reject_nested_manifest
from .runner import QaError, Runner

SIZE = 256
RADIUS = 80
RAMP_PX = 16
FG_RGB = (255, 255, 255)
BG_RGB = (0, 180, 255)
EDGE_ALPHA_MIN = 10    # bande de bord mesurée : 10 < A < 245
EDGE_ALPHA_MAX = 245
DARK_PIXEL_THRESHOLD = 16.0     # assombrissement compté comme bord noir
DARKENING_MEAN_MAX = 2.0        # seuils d'acceptation passation straight
FRAC_DARK_MAX = 0.01
CLASSIFY_ERR_MAX = 8.0          # erreur moyenne max de l'hypothèse retenue
CLASSIFY_MARGIN_MIN = 16.0      # écart min avec la deuxième hypothèse

_GEQ_PREMULTIPLY = (
    "format=rgba,geq="
    "r='r(X,Y)*alpha(X,Y)/255':g='g(X,Y)*alpha(X,Y)/255':"
    "b='b(X,Y)*alpha(X,Y)/255':a='alpha(X,Y)'")


def ideal_alpha(x, y, size=SIZE, radius=RADIUS, ramp=RAMP_PX):
    """Alpha idéal du disque : 1 dedans, 0 dehors, rampe linéaire au bord."""
    centre = (size - 1) / 2
    distance = math.hypot(x - centre, y - centre)
    return max(0.0, min(1.0, (radius + ramp / 2 - distance) / ramp))


def _raw_variant(mode, size=SIZE):
    """RGBA brut analytique d'une variante (straight/premultiplied/black_rgb)."""
    buf = bytearray()
    for y in range(size):
        for x in range(size):
            alpha = round(ideal_alpha(x, y, size) * 255)
            if mode == "straight":
                rgb = FG_RGB
            elif mode == "premultiplied":
                rgb = tuple(round(c * alpha / 255) for c in FG_RGB)
            elif mode == "black_rgb":
                rgb = FG_RGB if alpha == 255 else (0, 0, 0)
            else:
                raise ValueError(f"mode inconnu: {mode}")
            buf += bytes((*rgb, alpha))
    return bytes(buf)


def _run_ffmpeg(runner, args):
    proc = runner.run(runner.ffmpeg, args)
    if proc.returncode != 0:
        tail = proc.stderr.decode("utf-8", "replace")[-500:]
        raise QaError(f"ffmpeg a échoué ({proc.returncode}): {tail}")
    return proc.stdout


def generate_mire(out_dir, runner=None):
    """Génère les 3 variantes dans out_dir. Retourne (chemins, ffmpeg_present).

    Avec FFmpeg : PNG straight/black_rgb encodés depuis le RGBA analytique,
    PNG premultiplied produit par le filtre geq de FFmpeg. Sans FFmpeg :
    fichiers .rgba bruts (repli signalé par l'appelant dans le verdict).
    """
    runner = runner or Runner(timeout=120)
    os.makedirs(out_dir, exist_ok=True)
    if not shutil.which(runner.ffmpeg):
        paths = {}
        for mode in ("straight", "premultiplied", "black_rgb"):
            path = os.path.join(out_dir, f"mire-alpha-{mode}.rgba")
            with open(path, "wb") as fh:
                fh.write(_raw_variant(mode))
            paths[mode] = path
        return paths, False
    paths = {}
    for mode in ("straight", "black_rgb"):
        raw_path = os.path.join(out_dir, f"mire-alpha-{mode}.rgba")
        with open(raw_path, "wb") as fh:
            fh.write(_raw_variant(mode))
        png_path = os.path.join(out_dir, f"mire-alpha-{mode}.png")
        _run_ffmpeg(runner, [
            "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba",
            "-s", f"{SIZE}x{SIZE}", "-protocol_whitelist", "file",
            "-i", raw_path, png_path])
        os.remove(raw_path)
        paths[mode] = png_path
    premult_path = os.path.join(out_dir, "mire-alpha-premultiplied.png")
    _run_ffmpeg(runner, [
        "-v", "error", "-y", "-protocol_whitelist", "file",
        "-i", paths["straight"],
        "-vf", _GEQ_PREMULTIPLY, premult_path])
    paths["premultiplied"] = premult_path
    return paths, True


def _decode_rgba(path, runner, ffmpeg_present):
    if not ffmpeg_present:
        with open(path, "rb") as fh:
            data = fh.read()
    else:
        data = _run_ffmpeg(runner, [
            "-v", "error", "-protocol_whitelist", "file", "-i", path,
            "-frames:v", "1",
            "-f", "rawvideo", "-pix_fmt", "rgba", "-"])
    if len(data) != SIZE * SIZE * 4:
        raise QaError(f"RGBA décodé de taille inattendue: {len(data)} octets")
    return data


def _composite_over_bg(path, rgba, runner, ffmpeg_present):
    """Composite lu en straight (le geste montage) sur BG_RGB, en rgb24."""
    if not ffmpeg_present:
        out = bytearray()
        for i in range(SIZE * SIZE):
            a = rgba[i * 4 + 3] / 255
            for c in range(3):
                out.append(round(rgba[i * 4 + c] * a + BG_RGB[c] * (1 - a)))
        return bytes(out)
    bg_hex = "0x%02X%02X%02X" % BG_RGB
    data = _run_ffmpeg(runner, [
        "-v", "error", "-f", "lavfi",
        "-i", f"color=c={bg_hex}:size={SIZE}x{SIZE}:rate=1",
        "-protocol_whitelist", "file", "-i", path, "-filter_complex",
        "[0]format=rgb24[bg];[1]format=rgba[fg];"
        "[bg][fg]overlay=0:0:format=rgb,format=rgb24",
        "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])
    if len(data) != SIZE * SIZE * 3:
        raise QaError(f"composite de taille inattendue: {len(data)} octets")
    return data


def measure_variant(path, runner=None, ffmpeg_present=True):
    """Mesure une variante : classification du bord + bord noir au composite."""
    runner = runner or Runner(timeout=120)
    try:
        reject_nested_manifest(Path(path))
    except ValueError as exc:
        raise QaError(
            "playlist/manifest refusé : références imbriquées hors "
            "du fichier mesuré") from exc
    rgba = _decode_rgba(path, runner, ffmpeg_present)
    composite = _composite_over_bg(path, rgba, runner, ffmpeg_present)

    interior = [0, 0, 0]
    interior_n = 0
    for i in range(SIZE * SIZE):
        if rgba[i * 4 + 3] == 255:
            interior_n += 1
            for c in range(3):
                interior[c] += rgba[i * 4 + c]
    if interior_n:
        interior = [v / interior_n for v in interior]

    errors = {"straight": 0.0, "premultiplied": 0.0, "black_rgb": 0.0}
    edge_n = 0
    edge_rgb_sum = [0, 0, 0]
    edge_alpha_sum = 0
    transparent_rgb_sum = 0
    transparent_n = 0
    darkening_sum = 0.0
    darkening_max = 0.0
    dark_n = 0
    brightening_premult_sum = 0.0
    for y in range(SIZE):
        for x in range(SIZE):
            i = y * SIZE + x
            r, g, b, a = rgba[i * 4:i * 4 + 4]
            if a == 0:
                transparent_n += 1
                transparent_rgb_sum += (r + g + b) / 3
                continue
            if not EDGE_ALPHA_MIN < a < EDGE_ALPHA_MAX:
                continue
            edge_n += 1
            edge_alpha_sum += a
            for c, value in enumerate((r, g, b)):
                edge_rgb_sum[c] += value
                errors["straight"] += abs(value - interior[c])
                errors["premultiplied"] += abs(value - interior[c] * a / 255)
                errors["black_rgb"] += abs(value)
            ideal = ideal_alpha(x, y)
            darkening = 0.0
            brightening = 0.0
            for c in range(3):
                reference = FG_RGB[c] * ideal + BG_RGB[c] * (1 - ideal)
                darkening += reference - composite[i * 3 + c]
                # Lecture inverse (straight lu en premultiplié) : halo clair.
                as_premult = min(255, rgba[i * 4 + c] + BG_RGB[c] * (1 - a / 255))
                brightening += as_premult - reference
            darkening /= 3
            darkening_sum += darkening
            darkening_max = max(darkening_max, darkening)
            if darkening > DARK_PIXEL_THRESHOLD:
                dark_n += 1
            brightening_premult_sum += brightening / 3
    if not edge_n:
        raise QaError("aucun pixel de bord semi-transparent dans la mire")
    for mode in errors:
        errors[mode] = round(errors[mode] / (edge_n * 3), 2)
    ranked = sorted(errors.items(), key=lambda item: item[1])
    classification = ranked[0][0]
    if ranked[0][1] > CLASSIFY_ERR_MAX or (
            ranked[1][1] - ranked[0][1] < CLASSIFY_MARGIN_MIN):
        classification = "unknown"
    darkening_mean = darkening_sum / edge_n
    frac_dark = dark_n / edge_n
    handoff_ok = (classification == "straight"
                  and darkening_mean <= DARKENING_MEAN_MAX
                  and frac_dark <= FRAC_DARK_MAX)
    with open(path, "rb") as fh:
        sha256 = hashlib.sha256(fh.read()).hexdigest()
    return {
        "file": os.path.basename(path),
        "sha256": sha256,
        "classification": classification,
        "classification_errors": errors,
        "interior_rgb": [round(v, 1) for v in interior],
        "edge_pixels": edge_n,
        "mean_edge_rgb": [round(v / edge_n, 1) for v in edge_rgb_sum],
        "mean_edge_alpha": round(edge_alpha_sum / edge_n, 1),
        "transparent_rgb_mean": (
            round(transparent_rgb_sum / transparent_n, 1)
            if transparent_n else None),
        "darkening": {
            "mean": round(darkening_mean, 2),
            "max": round(darkening_max, 1),
            "frac_gt_16": round(frac_dark, 3),
        },
        "brightening_if_read_as_premultiplied_mean": round(
            brightening_premult_sum / edge_n, 2),
        "handoff_ok": handoff_ok,
    }


def run_alpha_mire(out_dir=None, runner=None):
    """Génère la mire, mesure les 3 variantes, retourne le verdict JSON.

    Pass = la variante straight passe la passation ET les deux variantes
    fautives sont détectées (classification juste + bord noir mesuré) :
    la mire prouve à la fois la spécificité et la sensibilité du détecteur.
    """
    runner = runner or Runner(timeout=120)
    out_dir = out_dir or tempfile.mkdtemp(prefix="yourcut-alpha-mire-")
    paths, ffmpeg_present = generate_mire(out_dir, runner)
    variants = {
        mode: measure_variant(paths[mode], runner, ffmpeg_present)
        for mode in ("straight", "premultiplied", "black_rgb")
    }
    checks = []

    def check(code, ok, detail_fr):
        checks.append({"code": code,
                       "severity": "ok" if ok else "fail",
                       "detail_fr": detail_fr})

    straight = variants["straight"]
    check("alpha_straight_ok", straight["handoff_ok"],
          "Straight : classification %s, assombrissement moyen %.2f/255, "
          "fraction de bord noir %.3f" % (
              straight["classification"], straight["darkening"]["mean"],
              straight["darkening"]["frac_gt_16"]))
    for mode in ("premultiplied", "black_rgb"):
        variant = variants[mode]
        detected = (variant["classification"] == mode
                    and not variant["handoff_ok"]
                    and variant["darkening"]["frac_gt_16"] > FRAC_DARK_MAX)
        check(f"alpha_{mode}_detected", detected,
              "%s lu en straight : classification %s, assombrissement "
              "moyen %.2f/255, fraction de bord noir %.3f" % (
                  mode, variant["classification"],
                  variant["darkening"]["mean"],
                  variant["darkening"]["frac_gt_16"]))
    unverified = [
        "Passation réelle Effets -> Montage du fork (formats alpha vidéo "
        "type WebM/ProRes 4444, non exercés ici : PNG + overlay FFmpeg)",
        "Rendu sur l'appareil de Nlox (GPU/compositeur réel)",
        "Mire à fond uni : pas de test sur bord texturé ou couleur sombre",
    ]
    if not ffmpeg_present:
        unverified.append(
            "FFmpeg absent : composite analytique Python, overlay FFmpeg "
            "non exercé")
    return {
        "kind": "alpha_mire",
        "status": "pass" if all(c["severity"] == "ok" for c in checks)
        else "fail",
        "ffmpeg_present": ffmpeg_present,
        "composite_method": "ffmpeg_overlay" if ffmpeg_present
        else "analytic_python",
        "out_dir": out_dir,
        "mire": {
            "size": SIZE, "radius": RADIUS, "ramp_px": RAMP_PX,
            "fg_rgb": list(FG_RGB), "bg_rgb": list(BG_RGB),
            "edge_band_alpha": [EDGE_ALPHA_MIN, EDGE_ALPHA_MAX],
        },
        "thresholds": {
            "darkening_mean_max": DARKENING_MEAN_MAX,
            "frac_dark_max": FRAC_DARK_MAX,
            "dark_pixel_threshold": DARK_PIXEL_THRESHOLD,
        },
        "variants": variants,
        "checks": checks,
        "unverified": unverified,
    }


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    verdict = run_alpha_mire(out_dir=argv[0] if argv else None)
    print(json.dumps(verdict, indent=2, ensure_ascii=False))
    return 0 if verdict["status"] == "pass" else 2


if __name__ == "__main__":
    sys.exit(main())
