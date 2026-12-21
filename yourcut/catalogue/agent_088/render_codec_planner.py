"""Agent 88 (766-774) — rendu 3D/GPU/CPU/distribué/préview + codecs.

Logique pure, aucun rendu ni encodage lancé ici : elle planifie et explique.
Skills appliqués :
- design-premium : feedback immédiat (étapes de progression honnêtes,
  annulable), pires moments conçus (GPU/encodeur absent -> repli explicite,
  jamais d'écran mort), cohérence (mêmes tokens d'état partout).
- video-sound-design : chaque codec vidéo est apparié à un codec audio et
  à une cible loudness mesurable (-14 LUFS, crête vraie <= -1 dBTP, comme
  les presets FFmpeg existants) ; ProRes = master, audio PCM non compressé.
"""
from dataclasses import dataclass, field

# --- Codecs (771-774) -------------------------------------------------------
# Ordre = préférence YourCut existante (logiciel d'abord, déterministe ;
# matériel en repli seulement, cf. yourcut/engines/ffmpeg/encoders.py).
CODEC_ROUTES = {
    "h264": {"encoders": ("libx264", "h264_nvenc", "h264_qsv"),
             "containers": ("mp4", "mov", "mkv"), "audio": "aac",
             "probe": "h264", "licence": "brevets MPEG LA (usage via FFmpeg)"},
    "hevc": {"encoders": ("libx265", "hevc_nvenc", "hevc_qsv",
                          "hevc_videotoolbox"),
             "containers": ("mp4", "mov", "mkv"), "audio": "aac",
             "probe": "hevc", "licence": "brevets HEVC (pools multiples)"},
    "av1": {"encoders": ("libsvtav1", "libaom-av1", "librav1e",
                         "av1_nvenc", "av1_qsv"),
            "containers": ("mp4", "mkv", "webm"), "audio": "aac",
            "probe": "av1", "licence": "libre de redevances (AOMedia)"},
    "prores": {"encoders": ("prores_ks", "prores_aw"),
               "containers": ("mov", "mkv"), "audio": "pcm_s16le",
               "probe": "prores",
               "licence": "marque Apple ; encodeur FFmpeg non certifié Apple"},
}
HW_ENCODERS = frozenset(e for r in CODEC_ROUTES.values() for e in r["encoders"]
                        if any(k in e for k in ("nvenc", "qsv", "videotoolbox")))
LOUDNESS_LUFS, TRUE_PEAK_DBTP = -14.0, -1.0  # cible presets + skill son


@dataclass(frozen=True)
class CodecPlan:
    family: str
    encoder: str | None
    container: str
    audio_codec: str
    loudness_lufs: float | None  # None = master, pas de normalisation
    true_peak_dbtp: float | None
    hardware: bool
    fallback: str | None         # pire moment : alternative concrète
    licence_note: str
    feedback: tuple = ("progression honnête par % encodé", "annulable",
                       "état d'erreur humain + bouton réessayer")


def plan_codec(family, available, container=None, master=False):
    """Route fermée : aucun nom d'encodeur libre ne passe."""
    if family not in CODEC_ROUTES:
        raise ValueError(f"famille inconnue: {family!r} (catalogue fermé)")
    route = CODEC_ROUTES[family]
    container = container or route["containers"][0]
    if container not in route["containers"]:
        raise ValueError(f"{family} non admis en {container!r} "
                         f"(admis: {', '.join(route['containers'])})")
    chosen = next((e for e in route["encoders"] if e in available), None)
    fallback = None
    if chosen is None:  # design-premium règle 7 : jamais un cul-de-sac
        alt = "h264" if family != "h264" else "av1"
        fallback = (f"aucun encodeur {family} sur cette machine "
                    f"(cherché: {', '.join(route['encoders'])}); "
                    f"utiliser un preset {alt} ou installer un FFmpeg "
                    f"avec {route['encoders'][0]}")
    is_master = master or family == "prores"
    return CodecPlan(
        family=family, encoder=chosen, container=container,
        audio_codec="pcm_s16le" if is_master else route["audio"],
        loudness_lufs=None if is_master else LOUDNESS_LUFS,
        true_peak_dbtp=None if is_master else TRUE_PEAK_DBTP,
        hardware=chosen in HW_ENCODERS, fallback=fallback,
        licence_note=route["licence"])


# --- Rendu 3D (766-770) -----------------------------------------------------
@dataclass(frozen=True)
class RenderPlan:
    mode: str            # cpu | gpu | distributed | preview
    engine: str          # moteur séparé (Blender GPL jamais lié)
    frames: int
    width: int
    height: int
    chunks: tuple        # ((début, fin inclus), ...) sans trou ni doublon
    cancellable: bool = True
    feedback: tuple = ("aperçu première frame dès que prêt",
                       "progression frame par frame", "annulable")
    warnings: tuple = field(default_factory=tuple)


def split_frames(frames, workers):
    """Découpage distribué équilibré, déterministe, couverture exacte."""
    if frames < 1 or workers < 1:
        raise ValueError("frames et workers doivent être >= 1")
    workers = min(workers, frames)
    base, extra = divmod(frames, workers)
    chunks, start = [], 1
    for i in range(workers):
        size = base + (1 if i < extra else 0)
        chunks.append((start, start + size - 1))
        start += size
    return tuple(chunks)


def plan_render(mode, frames, width=1920, height=1080, gpu_available=False,
                workers=1):
    if mode not in ("cpu", "gpu", "distributed", "preview"):
        raise ValueError(f"mode inconnu: {mode!r}")
    if frames < 1 or width < 16 or height < 16:
        raise ValueError("frames/dimensions hors bornes")
    warnings = []
    if mode == "gpu" and not gpu_available:
        # Pire moment (règle 7) : repli CPU annoncé, travail jamais perdu.
        warnings.append("GPU absent/inutilisable : repli Cycles CPU, "
                        "rendu plus lent mais identique")
        mode = "cpu"
    if mode == "preview":  # temps réel = proxy réduit, pas le master
        scale = min(1.0, 640 / width, 360 / height)
        width, height = max(16, int(width * scale)), max(16, int(height * scale))
        engine, chunks = "EEVEE (processus séparé) ou proxy Cycles", ((1, frames),)
        warnings.append("prévisualisation réduite : ne remplace pas le rendu final")
    elif mode == "gpu":
        engine, chunks = "EEVEE/Cycles GPU (processus séparé)", ((1, frames),)
    elif mode == "distributed":
        if workers < 2:
            raise ValueError("rendu distribué : workers >= 2 requis")
        engine, chunks = "Cycles CPU par nœud (processus séparés)", \
            split_frames(frames, workers)
        warnings.append("chaque nœud doit prouver sa frame (hash) avant assemblage")
    else:
        engine, chunks = "Cycles CPU (processus séparé)", ((1, frames),)
    return RenderPlan(mode, engine, frames, width, height, chunks,
                      warnings=tuple(warnings))
