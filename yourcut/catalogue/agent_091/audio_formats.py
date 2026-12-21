"""Agent 091 - planification pure (stdlib) des formats audio 793-800.

Aucun rendu, aucun shell, aucun chemin libre: valide des parametres types
pour MP3/AAC/FLAC/AIFF/OGG/Opus/PCM/AC-3 et produit un plan deterministe
destine au moteur concerne (FilmCraft/SoundCraft natif ou FFmpeg separe),
avec l'attente QA a verifier apres export (ffprobe: codec, conteneur,
duree, flux audio present; loudness selon la livraison visee).
Skills: video-creator-ai (export controle, rien publie sans accord),
in-this-town-qa-video (preuves, lister le non-verifie).
"""
from __future__ import annotations

# direction: "import_export" | "import_only_native" (export = moteur separe)
FORMATS = {
    "mp3":  {"feature_id": 793, "codec": "mp3", "container": "mp3",
             "extensions": (".mp3",), "lossy": True, "max_channels": 2,
             "engine": "filmcraft:export format=mp3 + decode mp3; soundcraft:import_audio",
             "status": "codee_non_prouvee", "bitrate": (64, 320, 192)},
    "aac":  {"feature_id": 794, "codec": "aac", "container": "mp4",
             "extensions": (".m4a", ".aac", ".mp4"), "lossy": True,
             "max_channels": 6,
             "engine": "filmcraft:export format=aac/audioCodec=aac; yourcut/export+engines/ffmpeg presets aac",
             "status": "codee_non_prouvee", "bitrate": (64, 320, 192)},
    "flac": {"feature_id": 795, "codec": "flac", "container": "flac",
             "extensions": (".flac",), "lossy": False, "max_channels": 8,
             "engine": "filmcraft:export format=flac flacLevel 0..8; soundcraft:bounce wav|aiff|flac",
             "status": "codee_non_prouvee", "bitrate": None},
    "aiff": {"feature_id": 796, "codec": "pcm_s16be", "container": "aiff",
             "extensions": (".aif", ".aiff", ".aifc"), "lossy": False,
             "max_channels": 8,
             "engine": "soundcraft:bounce_mix/stems format=aiff; filmcraft:export format=aiff",
             "status": "codee_non_prouvee", "bitrate": None},
    "ogg":  {"feature_id": 797, "codec": "vorbis", "container": "ogg",
             "extensions": (".ogg", ".oga"), "lossy": True, "max_channels": 8,
             "engine": "filmcraft:decode Ogg Vorbis/Opus; export natif absent -> ffmpeg libvorbis (moteur separe)",
             "status": "moteur_separe", "bitrate": (64, 320, 160)},
    "opus": {"feature_id": 798, "codec": "opus", "container": "mkv",
             "extensions": (".opus", ".mkv", ".webm"), "lossy": True,
             "max_channels": 8,
             "engine": "filmcraft:decode Opus 48kHz; export yourcut/engines/ffmpeg preset av1-libre libopus (moteur separe)",
             "status": "moteur_separe", "bitrate": (32, 256, 160)},
    "pcm":  {"feature_id": 799, "codec": "pcm_s24le", "container": "mov",
             "extensions": (".wav", ".mov"), "lossy": False, "max_channels": 8,
             "engine": "yourcut/export master pcm_s24le 24bit/48kHz; engines/ffmpeg audio-wav pcm_s16le; filmcraft audioCodec=pcm",
             "status": "codee_non_prouvee", "bitrate": None},
    "ac3":  {"feature_id": 800, "codec": "ac3", "container": "mkv",
             "extensions": (".ac3", ".mkv"), "lossy": True, "max_channels": 6,
             "engine": "filmcraft:decode AC-3/E-AC-3 seulement (AC3_DECODER); aucun encode natif/preset -> ffmpeg ac3 (moteur separe, licence a verifier)",
             "status": "moteur_separe", "bitrate": (128, 640, 384)},
}
_RATES = (22050, 32000, 44100, 48000, 88200, 96000)


def _asset(a):
    if not isinstance(a, str) or not a or "/" in a or "\\" in a:
        raise ValueError("asset_id invalide")
    return a


def _int(name, v, lo, hi):
    if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
        raise ValueError(f"{name} hors [{lo},{hi}]: {v!r}")
    return v


def plan(asset_id, fmt, params=None):
    """Plan d'export audio (plan_only, approbation avant rendu)."""
    _asset(asset_id)
    if fmt not in FORMATS:
        raise ValueError(f"format inconnu: {fmt!r} (attendu {sorted(FORMATS)})")
    spec, p = FORMATS[fmt], dict(params or {})
    unknown = set(p) - {"bitrate_kbps", "sample_rate", "channels",
                        "bit_depth", "flac_level", "ogg_codec", "container"}
    if unknown:
        raise ValueError(f"parametres inconnus: {sorted(unknown)}")
    channels = _int("channels", p.get("channels", 2), 1, spec["max_channels"])
    rate = p.get("sample_rate", 48000)
    if rate not in _RATES:
        raise ValueError(f"sample_rate non supporte: {rate!r}")
    if fmt == "opus" and rate != 48000:  # decodeur Opus toujours 48 kHz
        raise ValueError("opus: sample_rate doit etre 48000")
    norm = {"channels": channels, "sample_rate": rate}
    codec, container = spec["codec"], spec["container"]
    if spec["bitrate"]:
        lo, hi, default = spec["bitrate"]
        norm["bitrate_kbps"] = _int("bitrate_kbps",
                                    p.get("bitrate_kbps", default), lo, hi)
        if "bit_depth" in p:
            raise ValueError(f"{fmt}: bit_depth sans objet (format compresse)")
    else:
        if "bitrate_kbps" in p:
            raise ValueError(f"{fmt}: pas de bitrate (sans perte/PCM)")
        depth = p.get("bit_depth", 24 if fmt in ("flac", "pcm") else 16)
        if depth not in (16, 24, 32):
            raise ValueError("bit_depth: 16|24|32")
        norm["bit_depth"] = depth
        if fmt == "pcm":
            codec = f"pcm_s{depth}le"
        if fmt == "aiff":
            codec = f"pcm_s{depth}be"
    if fmt == "flac":
        norm["flac_level"] = _int("flac_level", p.get("flac_level", 5), 0, 8)
    elif "flac_level" in p:
        raise ValueError("flac_level reserve a flac")
    if fmt == "ogg":  # OGG est un conteneur: codec explicite obligatoire
        ogg_codec = p.get("ogg_codec", "vorbis")
        if ogg_codec not in ("vorbis", "opus", "flac"):
            raise ValueError("ogg_codec: vorbis|opus|flac")
        codec = {"vorbis": "vorbis", "opus": "opus", "flac": "flac"}[ogg_codec]
        norm["ogg_codec"] = ogg_codec
        if ogg_codec == "opus" and rate != 48000:
            raise ValueError("ogg/opus: sample_rate doit etre 48000")
    elif "ogg_codec" in p:
        raise ValueError("ogg_codec reserve a ogg")
    if "container" in p:
        if p["container"] not in _containers(fmt):
            raise ValueError(f"container incompatible avec {fmt}: {p['container']!r}")
        container = p["container"]
    return {"asset_id": asset_id, "feature_id": spec["feature_id"],
            "format": fmt, "codec": codec, "container": container,
            "extensions": list(spec["extensions"]), "lossy": spec["lossy"],
            "engine": spec["engine"], "status": spec["status"],
            "params": norm, "approval_required": True, "render": "plan_only",
            "qa_expectation": qa_expectation(fmt, codec, container, norm)}


def _containers(fmt):
    return {"mp3": ("mp3",), "aac": ("mp4", "m4a", "adts"),
            "flac": ("flac", "ogg"), "aiff": ("aiff",),
            "ogg": ("ogg",), "opus": ("mkv", "webm", "ogg"),
            "pcm": ("wav", "mov", "mxf"), "ac3": ("mkv", "mp4", "ac3")}[fmt]


def qa_expectation(fmt, codec, container, norm):
    """Ce qu'un ffprobe post-export doit prouver (skills QA); rien de publie."""
    return {"probe": {"audio_codec": codec, "container": container,
                      "sample_rate": norm["sample_rate"],
                      "channels": norm["channels"], "audio_present": True},
            "checks": ["duree exacte vs sequence", "flux audio present",
                       "loudness/true-peak selon livraison (-14 LUFS Shorts/YouTube, -16 podcast, crete <= -1 dBTP)",
                       "aucun silence/noir involontaire en tete/queue"],
            "publish": "jamais sans accord explicite",
            "unverified_until_render": True}
