"""Reframe 16:9 -> 9:16 YourCut : fond flou propre + outpainting IA optionnel.

Deux modes, honnêtement distingués :

- ``blur`` (défaut, toujours disponible avec FFmpeg) : la source 16:9 est
  posée nette et entière au centre du canvas 9:16 ; le fond est la même
  image en plein cadre, fortement floutée (downscale -> gblur -> upscale,
  ce qui évite les artefacts de bord), légèrement assombrie/désaturée.
  Aucun crop du sujet, aucune barre noire.
- ``ai_outpaint`` (optionnel) : les bandes haut/bas sont générées par un
  modèle d'inpainting local (diffusers, ``local_files_only`` : aucun
  téléchargement silencieux). **Si le modèle ou le runtime est absent, le
  mode refuse proprement** (:class:`OutpaintUnavailable`, aucun fichier de
  sortie créé, aperçu « modèle absent ») — jamais un fond flou ou un miroir
  présenté comme de l'IA. Un provider injecté (tests, moteur externe) est
  rapporté tel quel : ``ai_rendered`` n'est vrai que si le provider se
  déclare ``is_ai_model = True``.

Dans les deux modes, les pixels de la source sont recomposés tels quels au
centre (pour l'IA : après génération, l'avant-plan original est recollé,
donc le sujet n'est jamais réinventé).

Limites connues (voir README) : l'outpainting vidéo est frame par frame,
sans cohérence temporelle garantie (risque de scintillement) ; il est donc
plafonné en nombre de frames et pensé d'abord pour l'aperçu d'une frame.
"""
import importlib.util
import json
import math
import os
import shutil
import subprocess
import tempfile
import textwrap
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path

MODES = ("blur", "ai_outpaint")
DEFAULT_TARGET = (1080, 1920)
ENV_MODEL = "YOURCUT_OUTPAINT_MODEL"


class OutpaintUnavailable(RuntimeError):
    """Outpainting IA demandé mais modèle/runtime absent : aucun faux rendu."""

    def __init__(self, status):
        self.status = status
        super().__init__(
            "outpainting IA indisponible : " + " ; ".join(status["reasons"])
            + " (repli possible : mode blur, fond flou)")


@dataclass(frozen=True)
class ReframePlan:
    source_w: int
    source_h: int
    target_w: int
    target_h: int
    fg_w: int          # avant-plan net (source entière, fit)
    fg_h: int
    fg_x: int
    fg_y: int
    mode: str
    blur_sigma: float
    source_is_16_9: bool

    @property
    def band_h(self):
        """Hauteur de chaque bande haut/bas (fond flou ou zone à générer)."""
        return self.fg_y

    def to_dict(self):
        d = asdict(self)
        d["band_h"] = self.band_h
        return d


def _even(value):
    return max(2, int(round(value)) // 2 * 2)


def plan_reframe(source_w, source_h, target=DEFAULT_TARGET, mode="blur",
                 blur_sigma=28.0):
    """Géométrie exacte du reframe ; refuse tout ce qui n'est pas 9:16 pair."""
    if mode not in MODES:
        raise ValueError(f"mode doit être {'|'.join(MODES)}")
    for name, v in (("source_w", source_w), ("source_h", source_h)):
        if isinstance(v, bool) or not isinstance(v, int) or v < 16:
            raise ValueError(f"{name} doit être un entier >= 16")
    try:
        tw, th = target
    except (TypeError, ValueError):
        raise ValueError("target doit être un couple (largeur, hauteur)")
    for name, v in (("target_w", tw), ("target_h", th)):
        if isinstance(v, bool) or not isinstance(v, int) \
                or not 16 <= v <= 7680 or v % 2:
            raise ValueError(f"{name} doit être un entier pair [16, 7680]")
    if abs(tw * 16 - th * 9) > 16:      # tolérance 1 px sur le ratio 9:16
        raise ValueError(f"cible {tw}x{th} non 9:16")
    if isinstance(blur_sigma, bool) \
            or not isinstance(blur_sigma, (int, float)) \
            or not math.isfinite(blur_sigma) or not 1 <= blur_sigma <= 100:
        raise ValueError("blur_sigma hors bornes [1, 100]")
    scale = min(tw / source_w, th / source_h)
    fg_w, fg_h = _even(source_w * scale), _even(source_h * scale)
    fg_w, fg_h = min(fg_w, tw), min(fg_h, th)
    return ReframePlan(
        source_w=source_w, source_h=source_h, target_w=tw, target_h=th,
        fg_w=fg_w, fg_h=fg_h, fg_x=(tw - fg_w) // 2, fg_y=(th - fg_h) // 2,
        mode=mode, blur_sigma=float(blur_sigma),
        source_is_16_9=abs(source_w * 9 - source_h * 16) <= 16)


def blur_filter_complex(plan, label_in="0:v", label_out="vout"):
    """Graphe fond flou propre : bg plein cadre flouté + fg net centré.

    Le fond est réduit au quart avant ``gblur`` puis ré-agrandi en lanczos :
    flou plus doux, sans halo de bord, et nettement plus rapide qu'un
    ``gblur`` plein cadre à grand sigma.
    """
    tw, th = plan.target_w, plan.target_h
    qw, qh = max(16, _even(tw / 4)), max(16, _even(th / 4))
    sigma_q = max(2.0, plan.blur_sigma / 4)
    return (
        f"[{label_in}]split=2[rf_bg][rf_fg];"
        f"[rf_bg]scale={tw}:{th}:force_original_aspect_ratio=increase"
        f":flags=lanczos,crop={tw}:{th},scale={qw}:{qh}:flags=bilinear,"
        f"gblur=sigma={sigma_q:.2f},scale={tw}:{th}:flags=lanczos,"
        f"eq=brightness=-0.07:saturation=0.88,setsar=1[rf_blur];"
        f"[rf_fg]scale={plan.fg_w}:{plan.fg_h}:flags=lanczos,setsar=1[rf_fit];"
        f"[rf_blur][rf_fit]overlay={plan.fg_x}:{plan.fg_y}[{label_out}]")


# --------------------------------------------------------------------------
# Sondage / exécution FFmpeg (listes d'arguments, jamais de shell)
# --------------------------------------------------------------------------

def _require(tool):
    path = shutil.which(tool)
    if not path:
        raise RuntimeError(f"{tool} introuvable dans le PATH")
    return path


def _run(argv):
    proc = subprocess.run(argv, capture_output=True, text=True)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-6:]
        raise RuntimeError("commande échouée : " + " ".join(argv[:3])
                           + " …\n" + "\n".join(tail))
    return proc


def probe_media(path):
    """ffprobe JSON résumé : vidéo (dims, fps, durée), audio présent ou non."""
    _require("ffprobe")
    proc = _run(["ffprobe", "-hide_banner", "-v", "error", "-show_streams",
                 "-show_format", "-of", "json", str(path)])
    data = json.loads(proc.stdout)
    video = next((s for s in data.get("streams", [])
                  if s.get("codec_type") == "video"), None)
    if video is None:
        raise ValueError(f"aucun flux vidéo dans {path}")
    fps = None
    for key in ("avg_frame_rate", "r_frame_rate"):
        try:
            fps = float(Fraction(video.get(key, "0/1")))
        except (ValueError, ZeroDivisionError):
            fps = None
        if fps:
            break
    duration = data.get("format", {}).get("duration") or video.get("duration")
    return {
        "width": int(video["width"]), "height": int(video["height"]),
        "codec": video.get("codec_name"), "fps": fps,
        "duration_s": float(duration) if duration else None,
        "has_audio": any(s.get("codec_type") == "audio"
                         for s in data.get("streams", [])),
    }


def extract_frame(video, at_s, out_png):
    """Extrait une frame PNG à ``at_s`` (borné à la durée si connue)."""
    _require("ffmpeg")
    if isinstance(at_s, bool) or not isinstance(at_s, (int, float)) \
            or not math.isfinite(at_s) or at_s < 0:
        raise ValueError("at_s doit être un nombre >= 0")
    out_png = Path(out_png)
    _run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
          "-ss", f"{float(at_s):.3f}", "-i", str(video),
          "-frames:v", "1", str(out_png)])
    if not out_png.is_file() or out_png.stat().st_size == 0:
        raise RuntimeError(f"frame non extraite à {at_s}s de {video}")
    return out_png


# --------------------------------------------------------------------------
# Outpainting IA : statut honnête, provider diffusers local, injection
# --------------------------------------------------------------------------

def outpaint_status(model_path=None):
    """Disponibilité réelle de l'IA : modèle local + runtime, rien d'autre."""
    raw = model_path or os.environ.get(ENV_MODEL) or None
    reasons = []
    model_present = False
    if not raw:
        reasons.append(f"aucun modèle configuré (paramètre model_path ou "
                       f"variable {ENV_MODEL})")
    else:
        p = Path(raw).expanduser()
        if not p.is_dir():
            reasons.append(f"dossier modèle absent : {p}")
        elif not (p / "model_index.json").is_file():
            reasons.append(f"model_index.json absent dans {p} "
                           "(pas un modèle diffusers local)")
        else:
            model_present = True
    runtime = {m: importlib.util.find_spec(m) is not None
               for m in ("diffusers", "torch")}
    for name, ok in runtime.items():
        if not ok:
            reasons.append(f"runtime {name} non installé")
    return {
        "available": model_present and all(runtime.values()),
        "model_path": str(raw) if raw else None,
        "model_present": model_present,
        "runtime": runtime,
        "reasons": reasons,
        "fallback": "blur",
        "note": "aucun téléchargement automatique ; modèle local uniquement",
    }


class DiffusersOutpaintProvider:
    """Inpainting local (diffusers) des bandes haut/bas. Chargé paresseusement.

    Non prouvé dans cet environnement (aucun modèle présent) : le code est
    le chemin réel, mais il n'est déclaré disponible que si
    :func:`outpaint_status` le confirme.
    """
    is_ai_model = True
    name = "diffusers-local-inpaint"

    def __init__(self, model_path=None, steps=30, guidance=7.5):
        status = outpaint_status(model_path)
        if not status["available"]:
            raise OutpaintUnavailable(status)
        self.model_path = status["model_path"]
        self.steps, self.guidance = steps, guidance
        self._pipe = None

    def _load(self):
        if self._pipe is None:
            import torch
            from diffusers import AutoPipelineForInpainting
            cuda = torch.cuda.is_available()
            self._pipe = AutoPipelineForInpainting.from_pretrained(
                self.model_path, local_files_only=True,
                torch_dtype=torch.float16 if cuda else torch.float32)
            self._pipe.to("cuda" if cuda else "cpu")
        return self._pipe

    def outpaint(self, init_png, mask_png, out_png, prompt="", seed=0):
        import torch
        from PIL import Image
        pipe = self._load()
        init = Image.open(init_png).convert("RGB")
        mask = Image.open(mask_png).convert("RGB")
        generator = torch.Generator(device=pipe.device).manual_seed(int(seed))
        result = pipe(
            prompt=prompt or "extend the scene naturally above and below, "
                             "seamless, same lighting and style",
            negative_prompt="blurry, distorted, watermark, text, border",
            image=init, mask_image=mask,
            num_inference_steps=self.steps, guidance_scale=self.guidance,
            generator=generator).images[0]
        result.save(out_png)
        return Path(out_png)


def make_outpaint_canvas(frame_png, plan, init_png, mask_png):
    """Canvas d'initialisation (fond flou) + masque (blanc = à générer).

    Le centre du masque est noir : la source y est préservée, et elle est de
    toute façon recomposée après génération.
    """
    _make_init(frame_png, plan, init_png)
    _make_mask(plan, mask_png)
    return Path(init_png), Path(mask_png)


def _make_init(frame_png, plan, init_png):
    _require("ffmpeg")
    _run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
          "-i", str(frame_png), "-filter_complex",
          blur_filter_complex(plan), "-map", "[vout]",
          "-frames:v", "1", str(init_png)])


def _make_mask(plan, mask_png):
    """Masque constant pour tout le clip : généré une seule fois."""
    _require("ffmpeg")
    _run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
          "-f", "lavfi", "-i",
          f"color=c=white:size={plan.target_w}x{plan.target_h}",
          "-vf", f"drawbox=x={plan.fg_x}:y={plan.fg_y}:w={plan.fg_w}"
                 f":h={plan.fg_h}:color=black:t=fill",
          "-frames:v", "1", str(mask_png)])


def _call_provider(provider, init_png, mask_png, out_png, prompt, seed,
                   plan):
    fn = getattr(provider, "outpaint", None) or provider
    if not callable(fn):
        raise ValueError("provider outpainting non appelable")
    fn(init_png, mask_png, out_png, prompt, seed)
    out_png = Path(out_png)
    if not out_png.is_file() or out_png.stat().st_size == 0:
        raise RuntimeError("le provider n'a produit aucune image")
    try:
        from PIL import Image
        with Image.open(out_png) as img:
            size = img.size
    except ImportError:
        info = probe_media(out_png)
        size = (info["width"], info["height"])
    if size != (plan.target_w, plan.target_h):
        raise RuntimeError(
            f"sortie provider {size[0]}x{size[1]} != cible "
            f"{plan.target_w}x{plan.target_h} : refusée")
    return out_png


def _composite_source(ai_png, frame_png, plan, out_png):
    """Recolle l'avant-plan original net sur le résultat généré."""
    _run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
          "-i", str(ai_png), "-i", str(frame_png), "-filter_complex",
          f"[1:v]scale={plan.fg_w}:{plan.fg_h}:flags=lanczos[fg];"
          f"[0:v][fg]overlay={plan.fg_x}:{plan.fg_y}[vout]",
          "-map", "[vout]", "-frames:v", "1", str(out_png)])
    return Path(out_png)


def _resolve_provider(provider, model_path):
    if provider is not None:
        return provider
    status = outpaint_status(model_path)
    if not status["available"]:
        raise OutpaintUnavailable(status)
    return DiffusersOutpaintProvider(model_path)


def _provider_report(provider):
    is_ai = bool(getattr(provider, "is_ai_model", False))
    return {
        "provider": getattr(provider, "name", type(provider).__name__),
        "provider_is_ai_model": is_ai,
        "ai_rendered": is_ai,   # un double de test / moteur externe != IA
    }


# --------------------------------------------------------------------------
# Aperçu avant / après
# --------------------------------------------------------------------------

def make_preview(before_video, after_video, out_png, at_s=0.5,
                 after_label="APRÈS 9:16", unavailable_reason=None):
    """Planche avant/après PNG. ``after_video=None`` + raison = panneau
    explicite « aucun rendu IA », jamais une image de substitution."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:
        raise RuntimeError("Pillow requis pour la planche d'aperçu") from exc
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="yourcut-reframe-") as tmp:
        before_png = extract_frame(before_video, at_s, Path(tmp) / "b.png")
        before = Image.open(before_png).convert("RGB")
        after = None
        if after_video is not None:
            # Une image fixe (aperçu IA d'une frame) est acceptée telle quelle.
            if Path(after_video).suffix.lower() in (".png", ".jpg", ".jpeg"):
                after = Image.open(after_video).convert("RGB")
            else:
                after_png = extract_frame(after_video, at_s,
                                          Path(tmp) / "a.png")
                after = Image.open(after_png).convert("RGB")
        sheet_w, sheet_h = 1120, 680
        sheet = Image.new("RGB", (sheet_w, sheet_h), (11, 18, 32))
        draw = ImageDraw.Draw(sheet)
        font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        font = (ImageFont.truetype(font_path, 26)
                if Path(font_path).is_file() else ImageFont.load_default())
        small = (ImageFont.truetype(font_path, 20)
                 if Path(font_path).is_file() else font)
        draw.text((32, 24), "YourCut — reframe 16:9 vers 9:16",
                  fill=(255, 255, 255), font=font)
        # Avant : 16:9 à gauche.
        bw = 620
        bh = _even(bw * before.height / before.width)
        sheet.paste(before.resize((bw, bh)), (32, 110))
        draw.text((32, 76), f"AVANT 16:9 ({before.width}x{before.height})",
                  fill=(147, 197, 253), font=small)
        # Après : 9:16 à droite, ou panneau d'indisponibilité honnête.
        ax, ah = 700, 540
        aw = _even(ah * 9 / 16)
        draw.text((ax, 76), after_label, fill=(147, 197, 253), font=small)
        if after is not None:
            sheet.paste(after.resize((aw, ah)), (ax, 110))
        else:
            draw.rounded_rectangle([ax, 110, ax + aw, 110 + ah], radius=18,
                                   outline=(59, 130, 246), width=3,
                                   fill=(17, 24, 39))
            lines = ["IA outpainting", "indisponible", "",
                     "Aucun rendu IA", "n'a été produit."]
            y = 250
            for line in lines:
                draw.text((ax + 24, y), line, fill=(255, 255, 255),
                          font=small)
                y += 32
            if unavailable_reason:
                y = 500
                for line in textwrap.wrap(unavailable_reason, 52)[:5]:
                    draw.text((32, y), line, fill=(252, 211, 77),
                              font=small)
                    y += 28
        sheet.save(out_png)
    return {"preview": str(out_png), "width": sheet_w, "height": sheet_h,
            "at_s": float(at_s), "after_rendered": after is not None}


def preview_outpaint_frame(input_video, out_png, at_s=0.5, provider=None,
                           model_path=None, target=DEFAULT_TARGET,
                           prompt="", seed=0, blur_sigma=28.0):
    """Aperçu IA d'**une** frame. Modèle absent : planche explicite, pas
    d'exception, ``ai_rendered=False`` et les raisons dans le rapport."""
    info = probe_media(input_video)
    plan = plan_reframe(info["width"], info["height"], target,
                        mode="ai_outpaint", blur_sigma=blur_sigma)
    try:
        provider = _resolve_provider(provider, model_path)
    except OutpaintUnavailable as exc:
        preview = make_preview(
            input_video, None, out_png, at_s=at_s,
            after_label="APRÈS 9:16 — IA",
            unavailable_reason="Modèle absent : " + " ; ".join(
                exc.status["reasons"]))
        return {"mode": "ai_outpaint", "ai_rendered": False,
                "status": exc.status, "plan": plan.to_dict(),
                "preview": preview}
    with tempfile.TemporaryDirectory(prefix="yourcut-reframe-") as tmp:
        tmp = Path(tmp)
        frame = extract_frame(input_video, at_s, tmp / "frame.png")
        init, mask = make_outpaint_canvas(frame, plan, tmp / "init.png",
                                          tmp / "mask.png")
        generated = _call_provider(provider, init, mask, tmp / "gen.png",
                                   prompt, seed, plan)
        final = _composite_source(generated, frame, plan, tmp / "final.png")
        preview = make_preview(input_video, final, out_png, at_s=at_s,
                               after_label="APRÈS 9:16 — IA outpainting")
    return {"mode": "ai_outpaint", "plan": plan.to_dict(),
            "preview": preview, **_provider_report(provider)}


# --------------------------------------------------------------------------
# Rendu vidéo complet
# --------------------------------------------------------------------------

def _check_paths(input_path, output_path, overwrite):
    src, dst = Path(input_path), Path(output_path)
    if not src.is_file():
        raise FileNotFoundError(f"source introuvable : {src}")
    if src.resolve() == dst.resolve():
        raise ValueError("la sortie ne peut pas écraser la source")
    if dst.exists() and not overwrite:
        raise FileExistsError(f"sortie déjà présente (overwrite=False) : {dst}")
    if not dst.parent.is_dir():
        raise FileNotFoundError(f"dossier de sortie absent : {dst.parent}")
    return src, dst


def reframe_video(input_path, output_path, mode="blur",
                  target=DEFAULT_TARGET, blur_sigma=28.0, overwrite=False,
                  provider=None, model_path=None, prompt="", seed=0,
                  max_ai_frames=300, preview_path=None, preview_at_s=0.5):
    """Rend le reframe complet et retourne un rapport prouvable (ffprobe).

    Mode IA sans modèle : lève :class:`OutpaintUnavailable` **avant** toute
    création de fichier de sortie.
    """
    _require("ffmpeg")
    src, dst = _check_paths(input_path, output_path, overwrite)
    info = probe_media(src)
    plan = plan_reframe(info["width"], info["height"], target, mode=mode,
                        blur_sigma=blur_sigma)
    report = {"mode": mode, "input": str(src), "output": str(dst),
              "source": info, "plan": plan.to_dict(), "ai_rendered": False}
    if mode == "blur":
        argv = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
                "-i", str(src), "-filter_complex",
                blur_filter_complex(plan), "-map", "[vout]",
                "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", str(dst)]
        _run(argv)
    else:
        provider = _resolve_provider(provider, model_path)  # peut lever
        fps = info["fps"] or 30.0
        duration = info["duration_s"] or 0.0
        est_frames = int(math.ceil(fps * duration)) if duration else None
        if est_frames and est_frames > max_ai_frames:
            raise ValueError(
                f"outpainting frame par frame plafonné à {max_ai_frames} "
                f"frames (estimé {est_frames}) : raccourcir le clip ou "
                "augmenter max_ai_frames en connaissance de cause "
                "(cohérence temporelle non garantie)")
        with tempfile.TemporaryDirectory(prefix="yourcut-reframe-") as tmp:
            tmp = Path(tmp)
            _run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
                  "-i", str(src), "-fps_mode", "passthrough",
                  str(tmp / "f%06d.png")])
            frames = sorted(tmp.glob("f*.png"))
            if not frames:
                raise RuntimeError("aucune frame extraite de la source")
            if len(frames) > max_ai_frames:
                raise ValueError(
                    f"{len(frames)} frames > plafond {max_ai_frames}")
            out_dir = tmp / "out"
            out_dir.mkdir()
            mask = tmp / "mask.png"
            _make_mask(plan, mask)          # constant : une seule fois
            # Canvas d'init de toutes les frames en un seul FFmpeg, idem
            # pour le recomposite : seul le provider tourne frame par frame.
            _run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
                  "-framerate", f"{fps:.6f}", "-i", str(tmp / "f%06d.png"),
                  "-filter_complex", blur_filter_complex(plan),
                  "-map", "[vout]", "-fps_mode", "passthrough",
                  str(tmp / "init%06d.png")])
            inits = sorted(tmp.glob("init*.png"))
            if len(inits) != len(frames):
                raise RuntimeError("canvas d'init incomplets")
            for i, init in enumerate(inits):
                _call_provider(provider, init, mask,
                               tmp / f"gen{i + 1:06d}.png", prompt,
                               seed + i, plan)
            _run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
                  "-framerate", f"{fps:.6f}", "-i", str(tmp / "gen%06d.png"),
                  "-framerate", f"{fps:.6f}", "-i", str(tmp / "f%06d.png"),
                  "-filter_complex",
                  f"[1:v]scale={plan.fg_w}:{plan.fg_h}:flags=lanczos[fg];"
                  f"[0:v][fg]overlay={plan.fg_x}:{plan.fg_y}[vout]",
                  "-map", "[vout]", "-fps_mode", "passthrough",
                  str(out_dir / "f%06d.png")])
            argv = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v",
                    "error", "-framerate", f"{fps:.6f}",
                    "-i", str(out_dir / "f%06d.png"), "-i", str(src),
                    "-map", "0:v", "-map", "1:a?",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                    "-shortest", "-movflags", "+faststart", str(dst)]
            _run(argv)
        report.update(_provider_report(provider))
        report["ai_frames"] = len(frames)
        report["temporal_consistency"] = (
            "non garantie (génération frame par frame)")
    if not dst.is_file() or dst.stat().st_size == 0:
        raise RuntimeError("rendu absent ou vide malgré un code retour 0")
    report["output_probe"] = probe_media(dst)
    if (report["output_probe"]["width"], report["output_probe"]["height"]) \
            != (plan.target_w, plan.target_h):
        raise RuntimeError("dimensions de sortie != cible 9:16")
    if preview_path:
        label = ("APRÈS 9:16 — fond flou" if mode == "blur"
                 else "APRÈS 9:16 — IA outpainting")
        report["preview"] = make_preview(src, dst, preview_path,
                                         at_s=preview_at_s,
                                         after_label=label)
    return report
