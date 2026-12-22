"""Reframe 16:9 -> 9:16 YourCut : fond flou propre + outpainting IA optionnel.

Deux modes, honnêtement distingués :

- ``blur`` (défaut, toujours disponible avec FFmpeg) : la source 16:9 est
  posée nette et entière au centre du canvas 9:16 ; le fond est la même
  image en plein cadre, fortement floutée (downscale -> gblur -> upscale,
  ce qui évite les artefacts de bord), légèrement assombrie/désaturée.
  Aucun crop du sujet, aucune barre noire.
- ``ai_outpaint`` (optionnel) : les bandes haut/bas sont générées par un
  modèle d'inpainting local, au choix : **MI-GAN ONNX** (28 Mo, MIT code
  et poids, CPU, recommandé — voir ``MIGAN_MODEL``) ou un modèle
  diffusers (``local_files_only``). Aucun téléchargement silencieux :
  ``fetch_migan_model`` est explicite et vérifie taille + SHA-256. **Si le modèle ou le runtime est absent, le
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
import hashlib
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
BG_STYLES = ("mirror", "cover")
DEFAULT_TARGET = (1080, 1920)
ENV_MODEL = "YOURCUT_OUTPAINT_MODEL"

# MI-GAN (Sargsyan et al., ICCV 2023, Picsart AI Research) : inpainting
# mobile 5,95 M de paramètres, export ONNX "pipeline" de l'auteur
# (andraniksargsyan/migan). Code ET poids sous licence MIT
# (LICENSE-WEIGHTS amont, vérifié le 2026-12-22). Réserve honnête : le
# modèle est entraîné sur Places2, dont les conditions d'usage des
# données visent la recherche/éducation non commerciale ; la licence MIT
# des poids autorise l'usage, mais ce point reste à trancher avant une
# distribution commerciale du modèle lui-même (YourCut ne le redistribue
# pas : téléchargement explicite par l'utilisateur, jamais embarqué).
MIGAN_MODEL = {
    "name": "MI-GAN 512 Places2 (ONNX pipeline v2)",
    "filename": "migan_pipeline_v2.onnx",
    "url": "https://huggingface.co/andraniksargsyan/migan/resolve/main/"
           "migan_pipeline_v2.onnx",
    "size_bytes": 28079181,
    "sha256": "6f1f3530a1a2324b19752018ce756088b07973cda8d7d890034ace5"
              "c8a48c40b",
    "license": "MIT (code et poids, LICENSE-WEIGHTS amont)",
    "upstream": "https://github.com/Picsart-AI-Research/MI-GAN",
    "runtime": "onnxruntime (CPU) + numpy + Pillow",
    "mask_polarity": "0 = à générer, 255 = à conserver (inverse du masque "
                     "YourCut, converti par le provider)",
}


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
    bg_style: str = "mirror"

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
                 blur_sigma=28.0, bg_style="mirror"):
    """Géométrie exacte du reframe ; refuse tout ce qui n'est pas 9:16 pair."""
    if mode not in MODES:
        raise ValueError(f"mode doit être {'|'.join(MODES)}")
    if bg_style not in BG_STYLES:
        raise ValueError(f"bg_style doit être {'|'.join(BG_STYLES)}")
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
    # Bandes et marges paires obligatoires : une hauteur de bande impaire
    # fait planter ffmpeg (vstack/overlay yuv420, constaté ffmpeg 9.1
    # "malloc(): corrupted top size" sur cible 360x640, bande 219).
    if (th - fg_h) % 4 and fg_h + 2 <= th:
        fg_h += 2
    if (tw - fg_w) % 4 and fg_w + 2 <= tw:
        fg_w += 2
    return ReframePlan(
        source_w=source_w, source_h=source_h, target_w=tw, target_h=th,
        fg_w=fg_w, fg_h=fg_h, fg_x=(tw - fg_w) // 2, fg_y=(th - fg_h) // 2,
        mode=mode, blur_sigma=float(blur_sigma),
        source_is_16_9=abs(source_w * 9 - source_h * 16) <= 16,
        bg_style=bg_style)


def blur_filter_complex(plan, label_in="0:v", label_out="vout"):
    """Graphe fond flou propre : bg plein cadre flouté + fg net centré.

    ``bg_style="mirror"`` (défaut) : les bandes haut/bas sont le reflet
    vertical de l'avant-plan, raccord continu à la couture (les couleurs
    du ciel restent en haut, celles du sol en bas), puis flou fort.
    ``bg_style="cover"`` : fond = source zoomée plein cadre (ancien
    comportement, centre de l'image agrandi ~3x, plus d'artefacts).
    Dans les deux cas le fond est réduit au quart avant ``gblur`` puis
    ré-agrandi en lanczos : flou doux, sans halo de bord, rapide.
    Le miroir exige un avant-plan pleine largeur ; sinon repli cover.
    """
    tw, th = plan.target_w, plan.target_h
    qw, qh = max(16, _even(tw / 4)), max(16, _even(th / 4))
    sigma_q = max(2.0, plan.blur_sigma / 4)
    band_top = plan.fg_y
    band_bot = th - plan.fg_y - plan.fg_h
    tail = (f"scale={qw}:{qh}:flags=bilinear,gblur=sigma={sigma_q:.2f},"
            f"scale={tw}:{th}:flags=lanczos,"
            f"eq=brightness=-0.07:saturation=0.88,setsar=1[rf_blur];"
            f"[rf_fg]scale={plan.fg_w}:{plan.fg_h}:flags=lanczos,"
            f"setsar=1[rf_fit];"
            f"[rf_blur][rf_fit]overlay={plan.fg_x}:{plan.fg_y}"
            f"[{label_out}]")
    if plan.bg_style == "mirror" and plan.fg_x == 0 \
            and band_top > 0 and band_bot > 0:
        return (
            f"[{label_in}]split=2[rf_bg][rf_fg];"
            f"[rf_bg]scale={plan.fg_w}:{plan.fg_h}:flags=lanczos,"
            f"split=3[rf_mt][rf_mm][rf_mb];"
            f"[rf_mt]vflip,scale={tw}:{band_top}:flags=lanczos[rf_top];"
            f"[rf_mb]vflip,scale={tw}:{band_bot}:flags=lanczos[rf_bot];"
            f"[rf_top][rf_mm][rf_bot]vstack=inputs=3," + tail)
    return (
        f"[{label_in}]split=2[rf_bg][rf_fg];"
        f"[rf_bg]scale={tw}:{th}:force_original_aspect_ratio=increase"
        f":flags=lanczos,crop={tw}:{th}," + tail)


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
    """Disponibilité réelle de l'IA : modèle local + runtime, rien d'autre.

    Deux sortes de modèle local reconnues : un fichier ``.onnx``
    (MI-GAN, runtime onnxruntime) ou un dossier diffusers
    (``model_index.json``, runtime diffusers+torch).
    """
    raw = model_path or os.environ.get(ENV_MODEL) or None
    reasons = []
    model_present = False
    kind = None
    if not raw:
        reasons.append(f"aucun modèle configuré (paramètre model_path ou "
                       f"variable {ENV_MODEL}) ; modèle recommandé : "
                       f"MI-GAN ONNX 28 Mo MIT, téléchargement explicite "
                       f"via fetch_migan_model / --fetch-migan")
        runtime = {m: importlib.util.find_spec(m) is not None
                   for m in ("onnxruntime", "diffusers", "torch")}
    else:
        p = Path(raw).expanduser()
        if p.is_file() and p.suffix.lower() == ".onnx":
            kind, model_present = "migan_onnx", True
            if p.stat().st_size != MIGAN_MODEL["size_bytes"]:
                reasons.append(
                    f"taille du .onnx ({p.stat().st_size}) != MI-GAN "
                    f"attendu ({MIGAN_MODEL['size_bytes']}) : modèle "
                    "différent ou tronqué, refusé")
                model_present = False
        elif p.is_dir() and (p / "model_index.json").is_file():
            kind, model_present = "diffusers", True
        elif not p.exists():
            reasons.append(f"modèle absent : {p} (téléchargement "
                           "explicite MI-GAN : --fetch-migan)")
        elif p.is_dir():
            reasons.append(f"model_index.json absent dans {p} "
                           "(pas un modèle diffusers local)")
        else:
            reasons.append(f"format de modèle non reconnu : {p} "
                           "(.onnx MI-GAN ou dossier diffusers attendu)")
        needed = (("onnxruntime", "numpy", "PIL") if kind == "migan_onnx"
                  else ("diffusers", "torch"))
        runtime = {m: importlib.util.find_spec(m) is not None
                   for m in needed}
        for name, ok in runtime.items():
            if not ok:
                reasons.append(f"runtime {name} non installé")
    return {
        "available": model_present and all(runtime.values())
                     and not reasons,
        "kind": kind,
        "model_path": str(raw) if raw else None,
        "model_present": model_present,
        "runtime": runtime,
        "reasons": reasons,
        "fallback": "blur",
        "recommended_model": MIGAN_MODEL,
        "note": "aucun téléchargement automatique ; modèle local "
                "uniquement, fetch explicite vérifié par SHA-256",
    }


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_migan_model(dest, overwrite=False):
    """Télécharge MI-GAN (28 Mo, MIT) — action explicite de l'utilisateur.

    Jamais appelé implicitement par un rendu. Vérifie taille et SHA-256
    avant de poser le fichier (écriture temporaire puis renommage).
    Un fichier existant conforme est conservé tel quel ; un fichier
    existant non conforme n'est écrasé qu'avec ``overwrite=True``.
    """
    dest = Path(dest).expanduser()
    if dest.is_dir() or dest.suffix.lower() != ".onnx":
        dest = dest / MIGAN_MODEL["filename"]
    if dest.is_file():
        if _sha256_file(dest) == MIGAN_MODEL["sha256"]:
            return {"path": str(dest), "already_present": True,
                    "sha256": MIGAN_MODEL["sha256"],
                    "license": MIGAN_MODEL["license"]}
        if not overwrite:
            raise FileExistsError(
                f"{dest} existe mais ne correspond pas à MI-GAN "
                "(SHA-256 différent) : overwrite=True pour remplacer")
    dest.parent.mkdir(parents=True, exist_ok=True)
    import urllib.request
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        urllib.request.urlretrieve(MIGAN_MODEL["url"], tmp)
        size = tmp.stat().st_size
        digest = _sha256_file(tmp)
        if size != MIGAN_MODEL["size_bytes"] \
                or digest != MIGAN_MODEL["sha256"]:
            raise RuntimeError(
                f"téléchargement MI-GAN non conforme : {size} octets, "
                f"sha256 {digest} (attendu "
                f"{MIGAN_MODEL['size_bytes']}, {MIGAN_MODEL['sha256']})")
        tmp.replace(dest)
    finally:
        if tmp.exists():
            tmp.unlink()
    return {"path": str(dest), "already_present": False,
            "size_bytes": MIGAN_MODEL["size_bytes"],
            "sha256": MIGAN_MODEL["sha256"],
            "license": MIGAN_MODEL["license"],
            "source": MIGAN_MODEL["url"]}


class MiganOnnxProvider:
    """Outpainting MI-GAN local (ONNX, CPU) des bandes haut/bas.

    Prouvé le 2026-12-22 sur frames réelles (voir
    ``docs/reframe-migan-2026-12-22/``) : init en miroir vertical de
    l'avant-plan (meilleur que gris/flou mesurés), inférence à largeur
    de travail réduite (``work_width=540`` par défaut : les bandes
    générées sont douces, l'upscale lanczos ne perd rien de visible et
    divise le temps CPU), couture fondue sur quelques pixels vers le
    fond miroir flouté, avant-plan original recollé exact ensuite par
    l'appelant. Modèle déterministe sans texte : ``prompt``/``seed``
    sont ignorés (dit honnêtement, pas simulés). Limite réelle : les
    bandes font ~68 % du canvas 9:16, hors distribution d'entraînement
    (masques d'objets) — le résultat est plausible en ciel/sol/textures,
    halluciné sur motifs durs (testsrc2) ; l'aperçu avant/après sert à
    juger avant tout rendu vidéo.
    """
    is_ai_model = True
    name = "migan-onnx-local"

    def __init__(self, model_path=None, work_width=540):
        status = outpaint_status(model_path)
        if not status["available"] or status["kind"] != "migan_onnx":
            raise OutpaintUnavailable(status)
        if isinstance(work_width, bool) or not isinstance(work_width, int) \
                or not 180 <= work_width <= 2160:
            raise ValueError("work_width entier [180, 2160]")
        self.model_path = status["model_path"]
        self.work_width = work_width
        self._session = None
        self.last_seconds = None

    def _load(self):
        if self._session is None:
            import onnxruntime as ort
            self._session = ort.InferenceSession(
                self.model_path, providers=["CPUExecutionProvider"])
        return self._session

    def outpaint(self, init_png, mask_png, out_png, prompt="", seed=0):
        import time
        import numpy as np
        from PIL import Image, ImageFilter
        init = Image.open(init_png).convert("RGB")
        mask = Image.open(mask_png).convert("L")
        if mask.size != init.size:
            raise ValueError("masque et canvas de tailles différentes")
        # Rectangle conservé = zone noire du masque YourCut.
        keep = np.asarray(mask) < 128
        rows = np.where(keep.any(axis=1))[0]
        cols = np.where(keep.any(axis=0))[0]
        if len(rows) == 0 or len(cols) == 0:
            raise ValueError("masque sans zone conservée")
        fy0, fy1 = int(rows[0]), int(rows[-1]) + 1
        fx0, fx1 = int(cols[0]), int(cols[-1]) + 1
        fg = init.crop((fx0, fy0, fx1, fy1))
        tw, th = init.size
        # Canvas de travail : miroir vertical de l'avant-plan.
        scale = min(1.0, self.work_width / tw)
        ww, wh = _even(tw * scale), _even(th * scale)
        wfg = fg.resize((_even(fg.width * scale),
                         _even(fg.height * scale)), Image.LANCZOS)
        wy = _even(fy0 * scale)
        flip = wfg.transpose(Image.FLIP_TOP_BOTTOM)
        canvas = Image.new("RGB", (ww, wh))
        if wy > 0:
            canvas.paste(flip.resize((ww, wy), Image.LANCZOS), (0, 0))
        canvas.paste(wfg.resize((ww, wfg.height), Image.LANCZOS), (0, wy))
        bot = wh - wy - wfg.height
        if bot > 0:
            canvas.paste(flip.resize((ww, bot), Image.LANCZOS),
                         (0, wy + wfg.height))
        # Polarité MI-GAN : 0 = à générer (bandes), 255 = conserver.
        wmask = np.zeros((wh, ww), dtype=np.uint8)
        wmask[wy:wy + wfg.height, :] = 255
        img = np.asarray(canvas).transpose(2, 0, 1)[None].astype(np.uint8)
        t0 = time.time()
        result = self._load().run(
            None, {"image": img, "mask": wmask[None, None]})[0]
        self.last_seconds = time.time() - t0
        generated = Image.fromarray(
            result[0].transpose(1, 2, 0).astype(np.uint8))
        generated = generated.resize((tw, th), Image.LANCZOS)
        # Couture : fondu vers le fond miroir flouté sur ~2 % de bande,
        # pour effacer la ligne de raccord sans toucher l'avant-plan.
        mirror_bg = canvas.resize((tw, th), Image.LANCZOS).filter(
            ImageFilter.GaussianBlur(max(4.0, tw / 90)))
        feather = max(6, fy0 // 24)
        gen = np.asarray(generated).astype(np.float32)
        bg = np.asarray(mirror_bg).astype(np.float32)
        for seam, direction in ((fy0, -1), (fy1, 1)):
            for i in range(feather):
                y = seam + direction * i
                if 0 <= y < th:
                    alpha = 0.55 * (1 - i / feather)  # poids du fond
                    gen[y] = gen[y] * (1 - alpha) + bg[y] * alpha
        out = Image.fromarray(np.clip(gen, 0, 255).astype(np.uint8))
        out.paste(fg, (fx0, fy0))
        out.save(out_png)
        return Path(out_png)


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
    if status["kind"] == "migan_onnx":
        return MiganOnnxProvider(model_path)
    return DiffusersOutpaintProvider(model_path)


def _provider_report(provider):
    is_ai = bool(getattr(provider, "is_ai_model", False))
    report = {
        "provider": getattr(provider, "name", type(provider).__name__),
        "provider_is_ai_model": is_ai,
        "ai_rendered": is_ai,   # un double de test / moteur externe != IA
    }
    if getattr(provider, "last_seconds", None) is not None:
        report["provider_last_frame_seconds"] = round(
            provider.last_seconds, 2)
    if getattr(provider, "model_path", None):
        report["model_path"] = provider.model_path
    return report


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
                           prompt="", seed=0, blur_sigma=28.0,
                           bg_style="mirror"):
    """Aperçu IA d'**une** frame. Modèle absent : planche explicite, pas
    d'exception, ``ai_rendered=False`` et les raisons dans le rapport."""
    info = probe_media(input_video)
    plan = plan_reframe(info["width"], info["height"], target,
                        mode="ai_outpaint", blur_sigma=blur_sigma,
                        bg_style=bg_style)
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
                  target=DEFAULT_TARGET, blur_sigma=28.0, bg_style="mirror",
                  overwrite=False,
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
                        blur_sigma=blur_sigma, bg_style=bg_style)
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
