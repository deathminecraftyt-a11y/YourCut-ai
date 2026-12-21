"""Prototype pur « validateur routes export » — simulation, aucun encodage.

Matrice fermée codec vidéo × conteneur × ratio × audio, fail-closed :
toute valeur inconnue, toute clé en trop, tout type ambigu (bool, NaN,
chaîne numérique) est rejeté avec un code de raison stable. Aucune E/S,
aucun processus, aucune commande FFmpeg construite : ce module juge une
demande typée et un descripteur de build FFmpeg *déclaré*, il ne prouve
ni qu'un binaire existe, ni qu'un muxage/encodage réel réussirait.

Décision id 856 non tranchée : ``bitrate_mode`` accepte ``crf`` ET
``cqp``, sans défaut — l'appelant doit écrire explicitement l'un des
deux (avec ``crf`` resp. ``qp``, jamais les deux, jamais un débit
cible). Ce prototype ne choisit pas entre les deux.

Licences : l'encodeur requis est nommé par route avec sa licence, et la
licence du binaire FFmpeg résultant est dérivée des flags déclarés.
``--enable-nonfree`` (toute variante) est toujours rejeté : binaire non
redistribuable. Un binaire GPL sans notices ni sources correspondantes
déclarées est bloqué. Les brevets H.264/HEVC ne sont pas couverts par
la licence logicielle : signalés, non tranchés ici.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

VIDEO_CODECS = ("h264", "hevc", "av1", "vp9", "prores422hq")
CONTAINERS = ("mp4", "mov", "mkv", "webm")
RATIOS = ("16:9", "9:16", "1:1", "4:5", "21:9")
AUDIO_CODECS = ("aac", "opus", "pcm24", "none")
BITRATE_MODES = ("crf", "cqp")  # id 856 : les deux, aucun défaut

# Matrice conteneur -> (vidéo admise, audio admis). Politique YourCut
# simulée, volontairement plus étroite que ce que certains muxeurs
# tolèrent : hors table = refus, jamais d'essai « pour voir ».
_CONTAINER_TABLE = {
    "mp4": (frozenset({"h264", "hevc", "av1"}), frozenset({"aac", "none"})),
    "mov": (frozenset({"h264", "hevc", "prores422hq"}),
            frozenset({"aac", "pcm24", "none"})),
    "mkv": (frozenset(VIDEO_CODECS),
            frozenset({"aac", "opus", "pcm24", "none"})),
    "webm": (frozenset({"vp9", "av1"}), frozenset({"opus", "none"})),
}

# Politique ratio par codec (pas une impossibilité technique) : le
# master ProRes n'est pas une route verticale/carrée dans ce prototype.
_RATIO_POLICY = {
    "prores422hq": frozenset({"16:9", "21:9"}),
}

# Encodeur requis par codec vidéo : (nom, licence de l'encodeur).
_VIDEO_ENCODERS = {
    "h264": ("libx264", "GPL-2.0-or-later"),
    "hevc": ("libx265", "GPL-2.0-or-later"),
    "av1": ("libsvtav1", "BSD-3-Clause"),
    "vp9": ("libvpx-vp9", "BSD-3-Clause"),
    "prores422hq": ("prores_ks", "LGPL-2.1-or-later"),  # natif FFmpeg
}
_AUDIO_ENCODERS = {
    "aac": ("aac", "LGPL-2.1-or-later"),        # natif FFmpeg
    "opus": ("libopus", "BSD-3-Clause"),
    "pcm24": ("pcm_s24le", "LGPL-2.1-or-later"),  # natif FFmpeg
    "none": (None, None),
}
_GPL_ENCODERS = frozenset({"libx264", "libx265"})
_PATENT_REVIEW = frozenset({"h264", "hevc"})

# Flags de build admis (allowlist fermée). Tout autre flag = refus :
# on ne devine pas l'effet licence d'un flag inconnu.
_ALLOWED_FLAGS = frozenset({
    "--enable-gpl", "--enable-version3", "--enable-libx264",
    "--enable-libx265", "--enable-libsvtav1", "--enable-libvpx",
    "--enable-libopus",
})

_REQUEST_KEYS = frozenset({
    "video_codec", "container", "ratio", "audio_codec", "bitrate_mode",
    "crf", "qp", "width", "height", "fps", "duration_s",
    "audio_bitrate_kbps", "channels", "sample_rate",
})
_BUILD_KEYS = frozenset({
    "build_flags", "encoders_available", "licence_notices_present",
    "corresponding_sources_offered",
})
# Clés explicitement interdites (chemin/commande/filtre libre) : refusées
# comme toute clé inconnue, mais nommées pour le diagnostic.
_FORBIDDEN_KEYS = frozenset({
    "path", "output_path", "command", "ffmpeg_args", "filter",
    "filter_complex", "target_bitrate_kbps", "bitrate_kbps",
})

_MAX_DURATION_S = 4 * 3600
_MAX_DIM = 7680
_MIN_DIM = 16
_FPS_ALLOWED = (24, 25, 30, 50, 60)
_AUDIO_KBPS = {"aac": (32, 320), "opus": (16, 256)}  # bornes par canal total
_SAMPLE_RATES = (44100, 48000)
_QUALITY_RANGE = (0, 51)  # borne politique uniforme (matrice id 856)

# Estimation taille : bits/pixel de référence à qualité 23, par codec.
# Ordres de grandeur de simulation, PAS des mesures d'encodage réel.
_BPP_AT_Q23 = {"h264": 0.12, "hevc": 0.07, "av1": 0.05, "vp9": 0.06}
_PRORES_BPP = 1.9  # profil 422 HQ ~ débit quasi fixe proportionnel aux pixels
_CONTAINER_OVERHEAD = (1.005, 1.02)


@dataclass(frozen=True)
class Verdict:
    ok: bool
    reasons: tuple          # codes stables, vide si ok
    video_encoder: str | None
    encoder_licence: str | None
    audio_encoder: str | None
    audio_encoder_licence: str | None
    binary_licence: str | None   # licence du binaire FFmpeg résultant
    patent_review_required: bool
    size_estimate_bytes: tuple | None  # (bas, haut) borné, jamais un point


def reference_build() -> dict:
    """Build simulé complet et conforme, pour énumérer la matrice."""
    return {
        "build_flags": ["--enable-gpl", "--enable-libx264",
                        "--enable-libx265", "--enable-libsvtav1",
                        "--enable-libvpx", "--enable-libopus"],
        "encoders_available": ["libx264", "libx265", "libsvtav1",
                               "libvpx-vp9", "prores_ks", "aac",
                               "libopus", "pcm_s24le"],
        "licence_notices_present": True,
        "corresponding_sources_offered": True,
    }


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_number(v) -> bool:
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(v))


def _check_build(build, reasons):
    """Retourne (flags, encoders, binary_licence) ou (None, None, None)."""
    if not isinstance(build, dict):
        reasons.append("build_not_a_mapping")
        return None, None, None
    for key in sorted(set(build) - _BUILD_KEYS, key=repr):
        reasons.append(f"build_unknown_key:{key}")
    for key in sorted(_BUILD_KEYS - set(build)):
        reasons.append(f"build_missing_key:{key}")
    flags_raw = build.get("build_flags")
    enc_raw = build.get("encoders_available")
    if (not isinstance(flags_raw, (list, tuple))
            or not all(isinstance(f, str) for f in flags_raw)):
        reasons.append("build_flags_invalid")
        flags_raw = []
    if (not isinstance(enc_raw, (list, tuple))
            or not all(isinstance(e, str) for e in enc_raw)):
        reasons.append("encoders_available_invalid")
        enc_raw = []
    flags = []
    for flag in flags_raw:
        norm = flag.strip().lower()
        # nonfree sous toute forme (casse, espaces, =valeur, sans --) :
        # refus absolu, avant même l'allowlist.
        if "nonfree" in norm.replace("-", "").replace("_", ""):
            reasons.append("ffmpeg_nonfree_forbidden")
            continue
        if flag != norm or norm not in _ALLOWED_FLAGS:
            reasons.append(f"build_flag_not_allowed:{flag}")
            continue
        flags.append(norm)
    for key in ("licence_notices_present", "corresponding_sources_offered"):
        if not isinstance(build.get(key), bool):
            reasons.append(f"build_{key}_not_bool")
    if "--enable-version3" in flags and "--enable-gpl" not in flags:
        # version3 sans gpl : combinaison non modélisée, fail-closed.
        reasons.append("version3_without_gpl_not_modelled")
    if "--enable-gpl" in flags:
        binary = ("GPL-3.0-or-later" if "--enable-version3" in flags
                  else "GPL-2.0-or-later")
    else:
        binary = "LGPL-2.1-or-later"
    return frozenset(flags), frozenset(enc_raw), binary


def _estimate(req, quality):
    """Intervalle borné (bas, haut) en octets. Jamais une promesse."""
    pixels = req["width"] * req["height"]
    duration = float(req["duration_s"])
    codec = req["video_codec"]
    if codec == "prores422hq":
        video_bps = _PRORES_BPP * pixels * req["fps"]
        spread = (0.9, 1.1)
    else:
        # Chaque -6 de qualité ≈ ×2 de débit (règle empirique x264).
        bpp = _BPP_AT_Q23[codec] * (2.0 ** ((23 - quality) / 6.0))
        bpp = min(bpp, 4.0)  # plafond : au-delà, quasi sans perte
        video_bps = bpp * pixels * req["fps"]
        # CQP (quantizer fixe) varie plus selon le contenu que CRF :
        # intervalle plus large. Les deux modes restent modélisés.
        spread = (0.55, 1.8) if req["bitrate_mode"] == "crf" else (0.4, 2.4)
    audio = req["audio_codec"]
    if audio == "none":
        audio_bps = 0.0
    elif audio == "pcm24":
        audio_bps = float(req["sample_rate"] * 24 * req["channels"])
    else:
        audio_bps = float(req["audio_bitrate_kbps"] * 1000)
    low = (video_bps * spread[0] + audio_bps) * duration / 8.0
    high = (video_bps * spread[1] + audio_bps) * duration / 8.0
    low = int(low * _CONTAINER_OVERHEAD[0])
    high = int(math.ceil(high * _CONTAINER_OVERHEAD[1]))
    return (max(low, 1), max(high, low + 1))


def validate_route(request, build) -> Verdict:
    """Juge une route. ``ok`` seulement si aucune raison de refus."""
    reasons: list[str] = []
    flags, encoders, binary_licence = _check_build(build, reasons)

    if not isinstance(request, dict):
        reasons.append("request_not_a_mapping")
        return Verdict(False, tuple(reasons), None, None, None, None,
                       binary_licence, False, None)
    for key in sorted(set(request) - _REQUEST_KEYS, key=repr):
        tag = "forbidden_key" if key in _FORBIDDEN_KEYS else "unknown_key"
        reasons.append(f"{tag}:{key}")
    for key in sorted(_REQUEST_KEYS - set(request)):
        reasons.append(f"missing_key:{key}")

    codec = request.get("video_codec")
    container = request.get("container")
    ratio = request.get("ratio")
    audio = request.get("audio_codec")
    if codec not in VIDEO_CODECS:
        reasons.append(f"unknown_video_codec:{codec!r}")
    if container not in CONTAINERS:
        reasons.append(f"unknown_container:{container!r}")
    if ratio not in RATIOS:
        reasons.append(f"unknown_ratio:{ratio!r}")
    if audio not in AUDIO_CODECS:
        reasons.append(f"unknown_audio_codec:{audio!r}")

    if codec in VIDEO_CODECS and container in CONTAINERS:
        v_ok, a_ok = _CONTAINER_TABLE[container]
        if codec not in v_ok:
            reasons.append(f"container_video_incompatible:{container}+{codec}")
        if audio in AUDIO_CODECS and audio not in a_ok:
            reasons.append(f"container_audio_incompatible:{container}+{audio}")
    if isinstance(codec, str) and codec in _RATIO_POLICY \
            and ratio in RATIOS \
            and ratio not in _RATIO_POLICY[codec]:
        reasons.append(f"ratio_policy_forbidden:{codec}+{ratio}")

    # --- id 856 : crf XOR cqp, explicite, sans défaut, sans débit cible
    mode = request.get("bitrate_mode")
    crf, qp = request.get("crf"), request.get("qp")
    quality = None
    if codec == "prores422hq":
        if mode is not None or crf is not None or qp is not None:
            reasons.append("prores_quality_mode_unsupported:profile_fixed")
    elif codec in VIDEO_CODECS:
        if mode not in BITRATE_MODES:
            reasons.append(f"bitrate_mode_undecided_or_unknown:{mode!r}")
        elif mode == "crf":
            if qp is not None:
                reasons.append("crf_and_qp_both_set")
            quality = crf
        else:  # cqp
            if crf is not None:
                reasons.append("crf_and_qp_both_set")
            quality = qp
        if mode in BITRATE_MODES:
            lo, hi = _QUALITY_RANGE
            if not _is_int(quality) or not (lo <= quality <= hi):
                reasons.append(f"quality_out_of_bounds:{mode}={quality!r}")

    # --- géométrie / temps, bornés et cohérents avec le ratio déclaré
    w, h = request.get("width"), request.get("height")
    if not (_is_int(w) and _is_int(h)
            and _MIN_DIM <= w <= _MAX_DIM and _MIN_DIM <= h <= _MAX_DIM):
        reasons.append(f"dimensions_out_of_bounds:{w!r}x{h!r}")
    else:
        if codec in VIDEO_CODECS and codec != "prores422hq" \
                and (w % 2 or h % 2):
            reasons.append("dimensions_must_be_even:chroma420")
        if ratio in RATIOS:
            rw, rh = (int(p) for p in ratio.split(":"))
            if Fraction(w, h) != Fraction(rw, rh):
                reasons.append(f"ratio_mismatch:{w}x{h}!={ratio}")
    if not _is_int(request.get("fps")) \
            or request.get("fps") not in _FPS_ALLOWED:
        reasons.append(f"fps_not_allowed:{request.get('fps')!r}")
    duration = request.get("duration_s")
    if not _is_number(duration) or not (0 < duration <= _MAX_DURATION_S):
        reasons.append(f"duration_out_of_bounds:{duration!r}")

    # --- audio : débit/canaux/échantillonnage cohérents avec le codec
    kbps = request.get("audio_bitrate_kbps")
    channels = request.get("channels")
    rate = request.get("sample_rate")
    if audio == "none":
        if kbps is not None or channels is not None or rate is not None:
            reasons.append("audio_none_with_audio_params")
    elif audio in AUDIO_CODECS:
        if channels not in (1, 2) or isinstance(channels, bool):
            reasons.append(f"channels_not_allowed:{channels!r}")
        if rate not in _SAMPLE_RATES or isinstance(rate, bool):
            reasons.append(f"sample_rate_not_allowed:{rate!r}")
        if audio == "pcm24":
            if kbps is not None:
                reasons.append("pcm24_with_bitrate")
        else:
            lo, hi = _AUDIO_KBPS[audio]
            if not _is_int(kbps) or not (lo <= kbps <= hi):
                reasons.append(f"audio_bitrate_out_of_bounds:{audio}={kbps!r}")

    # --- licence encodeur par route + obligations du binaire
    v_enc = v_lic = a_enc = a_lic = None
    if codec in VIDEO_CODECS:
        v_enc, v_lic = _VIDEO_ENCODERS[codec]
    if audio in AUDIO_CODECS:
        a_enc, a_lic = _AUDIO_ENCODERS[audio]
    if encoders is not None:
        for enc in (v_enc, a_enc):
            if enc is not None and enc not in encoders:
                reasons.append(f"encoder_not_in_build:{enc}")
    _ENCODER_FLAG = {"libx264": "--enable-libx264",
                     "libx265": "--enable-libx265",
                     "libsvtav1": "--enable-libsvtav1",
                     "libvpx-vp9": "--enable-libvpx",
                     "libopus": "--enable-libopus"}
    if flags is not None:
        for enc in (v_enc, a_enc):
            need = _ENCODER_FLAG.get(enc)
            if need and need not in flags:
                reasons.append(f"encoder_flag_missing:{enc} needs {need}")
    if flags is not None and v_enc in _GPL_ENCODERS \
            and "--enable-gpl" not in flags:
        reasons.append(f"gpl_encoder_without_enable_gpl:{v_enc}")
    if isinstance(build, dict):
        if build.get("licence_notices_present") is not True:
            reasons.append("licence_notices_missing")
        if binary_licence and binary_licence.startswith("GPL") \
                and build.get("corresponding_sources_offered") is not True:
            reasons.append("gpl_sources_not_offered")

    ok = not reasons
    estimate = _estimate(request, quality) if ok else None
    return Verdict(
        ok=ok, reasons=tuple(reasons), video_encoder=v_enc,
        encoder_licence=v_lic, audio_encoder=a_enc,
        audio_encoder_licence=a_lic,
        binary_licence=binary_licence,
        patent_review_required=isinstance(codec, str)
        and codec in _PATENT_REVIEW,
        size_estimate_bytes=estimate)


_RATIO_DIMS = {"16:9": (1920, 1080), "9:16": (1080, 1920),
               "1:1": (1080, 1080), "4:5": (1080, 1350),
               "21:9": (2520, 1080)}


def enumerate_matrix(build=None) -> dict:
    """Énumère codec×conteneur×ratio×audio (400) de façon déterministe.

    Demande de référence : 60 s, 30 fps, crf 23 (ProRes : profil fixe),
    aac/opus 192/128 kbps, pcm24 48 kHz stéréo. Retourne compteurs et
    la liste triée des combinaisons valides.
    """
    build = reference_build() if build is None else build
    valid, invalid = [], 0
    for codec in VIDEO_CODECS:
        for container in CONTAINERS:
            for ratio in RATIOS:
                for audio in AUDIO_CODECS:
                    w, h = _RATIO_DIMS[ratio]
                    req = {
                        "video_codec": codec, "container": container,
                        "ratio": ratio, "audio_codec": audio,
                        "bitrate_mode": None if codec == "prores422hq"
                        else "crf",
                        "crf": None if codec == "prores422hq" else 23,
                        "qp": None, "width": w, "height": h, "fps": 30,
                        "duration_s": 60,
                        "audio_bitrate_kbps": {"aac": 192, "opus": 128}.get(
                            audio),
                        "channels": None if audio == "none" else 2,
                        "sample_rate": None if audio == "none" else 48000,
                    }
                    verdict = validate_route(req, build)
                    if verdict.ok:
                        valid.append((codec, container, ratio, audio))
                    else:
                        invalid += 1
    total = len(VIDEO_CODECS) * len(CONTAINERS) * len(RATIOS) \
        * len(AUDIO_CODECS)
    return {"total": total, "valid": len(valid), "invalid": invalid,
            "valid_combinations": tuple(valid)}
