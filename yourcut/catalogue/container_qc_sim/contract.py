"""Contrat QC déclaratif « conteneur / codecs d'un export » — logique pure.

But : dire ce qu'une IA peut conclure, et ce qui doit être refusé, sur
la cohérence d'un export **déjà décrit par l'hôte** (conteneur, pistes,
codecs, durée, débits moyens, dimensions, fps, taille déclarée), avant
tout branchement moteur. Aucun fichier n'est lu, aucun média n'est
sondé, rien n'est réencodé ni publié : les valeurs sont des
déclarations d'entrée, le contrat les valide, calcule des écarts
exacts et émet une proposition de revue seulement.

Distinct des zones voisines : ni routage/batch d'export (choisir où
exporter), ni manifeste de provenance, ni métadonnées de publication,
ni archive projet. Ici, l'export existe déjà sous forme décrite ; on
juge sa cohérence interne et sa conformité à une cible.

Cible : exactement un de ``profile`` (profil fermé du contrat) ou
``requirements`` (exigences exactes : conteneur, pistes attendues
signature par signature, bornes de débit total). Les profils et la
matrice conteneur/codecs sont des **choix de contrat à revalider**
contre les spécifications et plateformes réelles ; ils ne revendiquent
aucune conformité normative.

Exactitude : durées, fps et tolérances sont des rationnels exacts
``{"num": int, "den": int}`` (``fractions.Fraction`` en interne, donc
``30000/1001`` ne devient jamais ``29.97``). Débits, dimensions,
taille et fréquences d'échantillonnage sont des entiers exacts.
Aucun float n'est accepté (NaN/Inf refusés par construction), aucun
booléen déguisé en entier, aucun float en sortie.

Deux niveaux, à ne pas confondre :
- **Refus nommés** (``ContainerQcError``, aucun rapport) : structure
  invalide, ensembles fermés violés, doublons d'identifiant, chemins,
  secrets, commandes, correction/réencodage/publication automatiques,
  exigences impossibles (ex. WebM + H.264 demandés), et incohérences
  dures durée/débit/taille (débit total inférieur à la somme des
  pistes, surcoût conteneur > 50 %, taille déclarée écartée de plus
  de 50 % de la taille estimée ``débit_moyen × durée / 8``, piste
  dépassant le conteneur de plus de 2 s).
- **Constats QC** (rapport, verdict calculé) : incompatibilité
  conteneur/codec déclarée, écarts à la cible (conteneur, pistes,
  dimensions, fps, durée, débit, taille) au-delà des tolérances
  exactes demandées. Un export non conforme produit un rapport,
  pas un refus : c'est le travail du QC.

Verdicts calculés, suffixe ``_declared``, jamais « safe » :
``conforming_declared``, ``nonconforming_declared``,
``incompatible_declared``. Un verdict revendiqué plus optimiste que
le verdict calculé est refusé. ``measurement_status`` vaut toujours
``declared_unverified`` : rien n'a été mesuré.

Sortie = proposition de revue seulement (``applied: False``,
``auto_reencode: False``, ``published: False``). Même la politique
``propose_reencode_plan_only`` ne produit qu'un candidat de plan à
revoir ; un réencodage futur exigerait plan exact, aperçu et
approbation humaine, hors de ce prototype.

Bornes partout, listes émises bornées avec totaux et troncature
signalée, fonction pure, idempotente, sans mutation d'entrée.

Voir docs/catalogue/container-qc-sim.md.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections import Counter
from fractions import Fraction
from types import MappingProxyType

HOST_SCHEMA = "yourcut.container-qc-host/1"
REQUEST_SCHEMA = "yourcut.container-qc-request/1"
REPORT_SCHEMA = "yourcut.container-qc-report/1"

MAX_TRACKS = 16
MAX_TRACKS_PER_KIND = MappingProxyType(
    {"video": 4, "audio": 8, "subtitle": 8})
MAX_DURATION_SECONDS = Fraction(86400)          # 24 h
MAX_DURATION_TOLERANCE_SECONDS = Fraction(60)
MAX_SIZE_DEVIATION_TOLERANCE = Fraction(1, 2)
# Incohérences dures (refus) — seuils de contrat, à revalider :
MAX_CONTAINER_OVERHEAD_RATIO = Fraction(1, 2)   # (total - somme) / somme
MAX_SIZE_DEVIATION_HARD = Fraction(1, 2)        # |déclarée-estimée| / estimée
MAX_TRACK_OVERRUN_SECONDS = Fraction(2)         # piste - conteneur
OVERHEAD_WARNING_RATIO = Fraction(1, 20)        # avertissement > 5 %
MAX_FPS = Fraction(240)
MIN_DIMENSION = 16
MAX_DIMENSION = 16384
MAX_FILE_SIZE_BYTES = 10 ** 15
MAX_TOTAL_BITRATE_BPS = 4 * 10 ** 9
BITRATE_BOUNDS_BPS = MappingProxyType({         # débits moyens déclarés
    "video": (10_000, 1_000_000_000),
    "audio": (1_000, 64_000_000),
    "subtitle": (100, 2_000_000),
})
MAX_DENOMINATOR = 10 ** 9
MAX_NUMERATOR = 10 ** 18
MAX_FINDINGS_SHOWN = 16
MAX_WARNINGS_SHOWN = 4
MAX_TRACKS_SHOWN = 8
MAX_SIGNATURES_SHOWN = 8
MAX_SCAN_DEPTH = 8

CONTAINERS = ("mp4", "mov", "mkv", "webm", "m4a", "mp3", "wav")
TRACK_KINDS = ("video", "audio", "subtitle")
VIDEO_CODECS = ("h264", "h265", "vp8", "vp9", "av1", "prores", "mjpeg", "mpeg4")
AUDIO_CODECS = ("aac", "mp3", "opus", "vorbis", "flac", "pcm", "ac3", "alac")
SUBTITLE_CODECS = ("mov_text", "webvtt", "srt", "ass")
CODECS_BY_KIND = MappingProxyType({
    "video": VIDEO_CODECS,
    "audio": AUDIO_CODECS,
    "subtitle": SUBTITLE_CODECS,
})
SAMPLE_RATES_HZ = (8000, 16000, 22050, 24000, 32000, 44100, 48000,
                   88200, 96000, 192000)
MIN_CHANNELS = 1
MAX_CHANNELS = 8

# Matrice de compatibilité déclarée du contrat — choix simplifié,
# À REVALIDER contre les spécifications réelles avant tout branchement.
# Un couple hors matrice dans l'export décrit = constat QC
# (incompatible_declared) ; le même couple dans les exigences = refus.
CONTAINER_CODECS = MappingProxyType({
    container: MappingProxyType(codecs)
    for container, codecs in {
        "mp4": {"video": ("h264", "h265", "av1", "mpeg4"),
                "audio": ("aac", "mp3", "ac3"),
                "subtitle": ("mov_text",)},
        "mov": {"video": ("h264", "h265", "prores", "mjpeg"),
                "audio": ("aac", "pcm", "mp3", "ac3"),
                "subtitle": ("mov_text",)},
        "mkv": {"video": ("h264", "h265", "vp9", "av1", "prores",
                          "mjpeg", "mpeg4"),
                "audio": ("aac", "opus", "vorbis", "flac", "pcm",
                          "mp3", "ac3"),
                "subtitle": ("srt", "ass", "webvtt", "mov_text")},
        "webm": {"video": ("vp8", "vp9", "av1"),
                 "audio": ("opus", "vorbis"),
                 "subtitle": ("webvtt",)},
        "m4a": {"video": (), "audio": ("aac", "alac"), "subtitle": ()},
        "mp3": {"video": (), "audio": ("mp3",), "subtitle": ()},
        "wav": {"video": (), "audio": ("pcm",), "subtitle": ()},
    }.items()
})


def _profile(container, tracks, min_bitrate, max_bitrate):
    return {"container": container, "expected_tracks": tracks,
            "min_total_bitrate_bps": min_bitrate,
            "max_total_bitrate_bps": max_bitrate}


def _v(codec, width, height, fps_num, fps_den=1):
    return {"kind": "video", "codec": codec, "width": width,
            "height": height, "fps": {"num": fps_num, "den": fps_den}}


def _a(codec, sample_rate_hz, channels):
    return {"kind": "audio", "codec": codec,
            "sample_rate_hz": sample_rate_hz, "channels": channels}


# Profils fermés — choix de contrat À REVALIDER (pas des normes de
# plateforme). fps exact : 30/1 ne couvre pas 30000/1001.
_PROFILES = {
    "web_1080p30_mp4_h264_aac": _profile(
        "mp4", [_v("h264", 1920, 1080, 30), _a("aac", 48000, 2)],
        2_000_000, 20_000_000),
    "web_720p30_webm_vp9_opus": _profile(
        "webm", [_v("vp9", 1280, 720, 30), _a("opus", 48000, 2)],
        500_000, 10_000_000),
    "vertical_1080x1920_30_mp4_h264_aac": _profile(
        "mp4", [_v("h264", 1080, 1920, 30), _a("aac", 48000, 2)],
        2_000_000, 20_000_000),
    "archive_1080p25_mkv_h265_flac": _profile(
        "mkv", [_v("h265", 1920, 1080, 25), _a("flac", 48000, 2)],
        5_000_000, 100_000_000),
    "master_1080p25_mov_prores_pcm": _profile(
        "mov", [_v("prores", 1920, 1080, 25), _a("pcm", 48000, 2)],
        50_000_000, 500_000_000),
    "podcast_mp3_44100_stereo": _profile(
        "mp3", [_a("mp3", 44100, 2)], 64_000, 320_000),
    "audio_m4a_aac_48000_stereo": _profile(
        "m4a", [_a("aac", 48000, 2)], 64_000, 512_000),
    "audio_wav_pcm_48000_stereo": _profile(
        "wav", [_a("pcm", 48000, 2)], 500_000, 4_000_000),
}
PROFILE_NAMES = tuple(sorted(_PROFILES))

CORRECTION_POLICIES = ("none", "propose_review_only",
                       "propose_reencode_plan_only")
VERDICTS = ("conforming_declared", "nonconforming_declared",
            "incompatible_declared")
# Rang d'optimisme : revendiquer plus optimiste que le calcul = refus.
_VERDICT_RANK = {"incompatible_declared": 0, "nonconforming_declared": 1,
                 "conforming_declared": 2}

_OPAQUE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

_HOST_KEYS = {"schema", "export_id", "container", "duration_seconds",
              "file_size_bytes", "average_total_bitrate_bps", "tracks"}
_TRACK_BASE_KEYS = {"track_id", "kind", "codec", "duration_seconds",
                    "average_bitrate_bps"}
_TRACK_EXTRA_KEYS = {
    "video": {"width", "height", "fps"},
    "audio": {"sample_rate_hz", "channels"},
    "subtitle": set(),
}
_EXPECTED_BASE_KEYS = {"kind", "codec"}
_EXPECTED_EXTRA_KEYS = {
    "video": {"width", "height", "fps"},
    "audio": {"sample_rate_hz", "channels"},
    "subtitle": set(),
}
_REQUEST_KEYS = {"schema", "profile", "requirements",
                 "expected_duration_seconds", "duration_tolerance_seconds",
                 "max_size_deviation_ratio", "correction_policy",
                 "claimed_verdict"}
_REQUIREMENTS_KEYS = {"container", "expected_tracks",
                      "min_total_bitrate_bps", "max_total_bitrate_bps"}
_RATIONAL_KEYS = {"num", "den"}

# Champs refusés nommément, à toute profondeur : le contrat ne doit
# jamais devenir un canal de chemin libre, de secret, de commande ou
# d'action automatique (réencodage / publication).
_PATH_KEYS = {"path", "file", "filename", "file_path", "url", "uri",
              "href", "directory", "folder", "output", "destination"}
_SECRET_KEYS = {"secret", "token", "password", "api_key", "credential",
                "credentials", "authorization"}
_COMMAND_KEYS = {"command", "shell", "ffmpeg", "ffmpeg_args", "args",
                 "script", "exec"}
_AUTO_KEYS = {"auto_apply", "apply", "applied", "auto_correct",
              "auto_correction", "automatic_correction", "auto_reencode",
              "reencode", "reencode_now", "transcode", "publish",
              "upload", "auto_publish"}
_AUTO_POLICY_VALUES = {"auto", "auto_apply", "apply", "automatic",
                       "auto_correct", "auto_reencode", "reencode",
                       "transcode", "publish", "upload", "fix"}


class ContainerQcError(ValueError):
    """Refus du contrat, avec code machine stable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str):
    raise ContainerQcError(code, message)


def list_profiles() -> tuple:
    """Noms des profils fermés, triés."""
    return PROFILE_NAMES


def get_profile(name) -> dict:
    """Copie profonde d'un profil fermé (mutation sans effet interne)."""
    if not isinstance(name, str) or name not in _PROFILES:
        _fail("unknown_profile", f"profil hors ensemble fermé {PROFILE_NAMES}")
    return copy.deepcopy(_PROFILES[name])


def _scan_forbidden(obj, what, depth=0):
    """Refuse nommément chemin / secret / commande / auto-action, en profondeur.

    Borné en profondeur : une structure absurdement imbriquée est un
    refus nommé, pas un RecursionError. Les clés non-chaînes sont
    refusées ici aussi (sinon trier des clés mixtes planterait).
    """
    if depth > MAX_SCAN_DEPTH:
        _fail("structure_too_deep", f"{what} : imbrication au-delà de {MAX_SCAN_DEPTH}")
    if isinstance(obj, dict):
        if len(obj) > 64:
            _fail("structure_too_large", f"{what} : objet au-delà des bornes")
        for key, value in obj.items():
            if not isinstance(key, str):
                _fail("non_string_key", f"{what} : clé non-chaîne {type(key).__name__}")
            lowered = key.lower()
            if lowered in _PATH_KEYS:
                _fail("path_field_forbidden",
                      f"{what}.{key} : aucun chemin libre dans ce contrat")
            if lowered in _SECRET_KEYS:
                _fail("secret_field_forbidden",
                      f"{what}.{key} : aucun secret dans ce contrat")
            if lowered in _COMMAND_KEYS:
                _fail("command_field_forbidden",
                      f"{what}.{key} : aucune commande dans ce contrat")
            if lowered in _AUTO_KEYS:
                _fail("auto_action_forbidden",
                      f"{what}.{key} : aucun réencodage/publication automatique")
            _scan_forbidden(value, f"{what}.{key}", depth + 1)
    elif isinstance(obj, list):
        if len(obj) > MAX_TRACKS * 4:
            _fail("structure_too_large", f"{what} : liste au-delà des bornes")
        for index, item in enumerate(obj):
            _scan_forbidden(item, f"{what}[{index}]", depth + 1)


def _check_keys(obj, allowed, required, what):
    if not isinstance(obj, dict):
        _fail("not_an_object", f"{what} doit être un objet")
    unknown = set(obj) - allowed
    if unknown:
        _fail("unknown_key", f"{what} : clés inconnues {sorted(unknown)}")
    missing = required - set(obj)
    if missing:
        _fail("missing_key", f"{what} : clés manquantes {sorted(missing)}")


def _exact_int(value, what, minimum, maximum) -> int:
    """Entier exact borné ; booléen déguisé, float et chaîne refusés."""
    if isinstance(value, bool) or not isinstance(value, int):
        _fail("not_exact_integer",
              f"{what} doit être un entier exact, pas {type(value).__name__}")
    if not minimum <= value <= maximum:
        _fail("integer_out_of_bounds",
              f"{what} hors [{minimum}, {maximum}]")
    return value


def _rational(value, what) -> Fraction:
    """Rationnel exact {"num","den"} ; tout le reste est refusé.

    Refuse en particulier les floats (donc NaN/Inf), les booléens
    (sous-classe de int), les chaînes et den <= 0 (forme canonique).
    Les bornes sont vérifiées avant de construire la Fraction.
    """
    _check_keys(value, _RATIONAL_KEYS, _RATIONAL_KEYS, what)
    num, den = value["num"], value["den"]
    for part, name in ((num, "num"), (den, "den")):
        if isinstance(part, bool) or not isinstance(part, int):
            _fail("not_exact_rational",
                  f"{what}.{name} doit être un entier exact, pas {type(part).__name__}")
    if den <= 0:
        _fail("not_exact_rational", f"{what}.den doit être > 0")
    if den > MAX_DENOMINATOR or abs(num) > MAX_NUMERATOR:
        _fail("rational_out_of_bounds", f"{what} hors bornes dures")
    return Fraction(num, den)


def _emit(value: Fraction) -> dict:
    return {"num": value.numerator, "den": value.denominator}


def _opaque_id(value, what) -> str:
    if not isinstance(value, str) or len(value) > 64 \
            or not _OPAQUE_ID_RE.match(value):
        _fail("invalid_opaque_id",
              f"{what} doit être un identifiant opaque [A-Za-z0-9_-]{{1,64}}")
    return value


def _closed(value, allowed, code, what) -> str:
    if not isinstance(value, str) or value not in allowed:
        _fail(code, f"{what} hors ensemble fermé {allowed}")
    return value


def _parse_signature_fields(raw, what) -> dict:
    """Champs de signature communs piste déclarée / piste attendue.

    La signature identifie une piste pour la comparaison à la cible :
    (kind, codec) + dimensions/fps (vidéo) ou échantillonnage/canaux
    (audio). Les clés d'un autre type sont des clés inconnues.
    """
    kind = _closed(raw.get("kind"), TRACK_KINDS, "unknown_track_kind",
                   f"{what}.kind")
    codec = _closed(raw.get("codec"), CODECS_BY_KIND[kind],
                    "unknown_codec", f"{what}.codec")
    fields = {"kind": kind, "codec": codec}
    if kind == "video":
        fields["width"] = _exact_int(raw["width"], f"{what}.width",
                                     MIN_DIMENSION, MAX_DIMENSION)
        fields["height"] = _exact_int(raw["height"], f"{what}.height",
                                      MIN_DIMENSION, MAX_DIMENSION)
        fps = _rational(raw["fps"], f"{what}.fps")
        if fps <= 0 or fps > MAX_FPS:
            _fail("fps_out_of_bounds", f"{what}.fps hors (0, {MAX_FPS}]")
        fields["fps"] = fps
    elif kind == "audio":
        rate = _exact_int(raw["sample_rate_hz"], f"{what}.sample_rate_hz",
                          1, MAX_NUMERATOR)
        if rate not in SAMPLE_RATES_HZ:
            _fail("unknown_sample_rate",
                  f"{what}.sample_rate_hz hors ensemble fermé {SAMPLE_RATES_HZ}")
        fields["sample_rate_hz"] = rate
        fields["channels"] = _exact_int(raw["channels"], f"{what}.channels",
                                        MIN_CHANNELS, MAX_CHANNELS)
    return fields


def _signature(fields) -> tuple:
    if fields["kind"] == "video":
        return ("video", fields["codec"], fields["width"],
                fields["height"], fields["fps"])
    if fields["kind"] == "audio":
        return ("audio", fields["codec"], fields["sample_rate_hz"],
                fields["channels"])
    return ("subtitle", fields["codec"])


def _signature_text(sig) -> str:
    if sig[0] == "video":
        return f"video:{sig[1]}:{sig[2]}x{sig[3]}:{sig[4].numerator}/{sig[4].denominator}"
    if sig[0] == "audio":
        return f"audio:{sig[1]}:{sig[2]}hz:{sig[3]}ch"
    return f"subtitle:{sig[1]}"


def _signature_out(sig) -> dict:
    if sig[0] == "video":
        return {"kind": "video", "codec": sig[1], "width": sig[2],
                "height": sig[3], "fps": _emit(sig[4])}
    if sig[0] == "audio":
        return {"kind": "audio", "codec": sig[1],
                "sample_rate_hz": sig[2], "channels": sig[3]}
    return {"kind": "subtitle", "codec": sig[1]}


def _check_track_counts(kinds, what):
    if not 1 <= len(kinds) <= MAX_TRACKS:
        _fail("track_count_out_of_bounds",
              f"{what} : 1 à {MAX_TRACKS} pistes exigées")
    counts = Counter(kinds)
    for kind, maximum in MAX_TRACKS_PER_KIND.items():
        if counts.get(kind, 0) > maximum:
            _fail("track_count_out_of_bounds",
                  f"{what} : plus de {maximum} pistes {kind}")
    if counts.get("video", 0) + counts.get("audio", 0) == 0:
        _fail("no_av_track",
              f"{what} : au moins une piste vidéo ou audio exigée")
    return counts


def _parse_track(raw, index) -> dict:
    what = f"tracks[{index}]"
    if not isinstance(raw, dict):
        _fail("not_an_object", f"{what} doit être un objet")
    # Le type décide des clés permises ; un kind invalide est refusé
    # avant tout contrôle de clés dépendant du type.
    kind = _closed(raw.get("kind"), TRACK_KINDS, "unknown_track_kind",
                   f"{what}.kind")
    allowed = _TRACK_BASE_KEYS | _TRACK_EXTRA_KEYS[kind]
    _check_keys(raw, allowed, allowed, what)
    fields = _parse_signature_fields(raw, what)
    duration = _rational(raw["duration_seconds"], f"{what}.duration_seconds")
    if duration <= 0 or duration > MAX_DURATION_SECONDS:
        _fail("duration_out_of_bounds", f"{what}.duration_seconds hors (0, 24 h]")
    low, high = BITRATE_BOUNDS_BPS[kind]
    bitrate = _exact_int(raw["average_bitrate_bps"],
                         f"{what}.average_bitrate_bps", low, high)
    return {
        "track_id": _opaque_id(raw["track_id"], f"{what}.track_id"),
        **fields,
        "duration": duration,
        "average_bitrate_bps": bitrate,
        "signature": _signature(fields),
    }


def _parse_host(host) -> dict:
    _scan_forbidden(host, "host")
    _check_keys(host, _HOST_KEYS, _HOST_KEYS, "host")
    if host["schema"] != HOST_SCHEMA:
        _fail("unknown_schema", f"host.schema doit être {HOST_SCHEMA}")
    export_id = _opaque_id(host["export_id"], "host.export_id")
    container = _closed(host["container"], CONTAINERS,
                        "unknown_container", "host.container")
    duration = _rational(host["duration_seconds"], "host.duration_seconds")
    if duration <= 0 or duration > MAX_DURATION_SECONDS:
        _fail("duration_out_of_bounds", "host.duration_seconds hors (0, 24 h]")
    file_size = _exact_int(host["file_size_bytes"], "host.file_size_bytes",
                           1, MAX_FILE_SIZE_BYTES)
    total_bitrate = _exact_int(host["average_total_bitrate_bps"],
                               "host.average_total_bitrate_bps",
                               1, MAX_TOTAL_BITRATE_BPS)
    raw_tracks = host["tracks"]
    if not isinstance(raw_tracks, list):
        _fail("not_a_list", "host.tracks doit être une liste")
    tracks = [_parse_track(raw, i) for i, raw in enumerate(raw_tracks)]
    _check_track_counts([t["kind"] for t in tracks], "host.tracks")
    ids = [t["track_id"] for t in tracks]
    if len(set(ids)) != len(ids):
        _fail("duplicate_track", "track_id dupliqué")

    # Incohérences dures durée/débit/taille : refus, pas constats.
    for track in tracks:
        if track["duration"] - duration > MAX_TRACK_OVERRUN_SECONDS:
            _fail("track_duration_exceeds_container",
                  f"piste {track['track_id']} : durée déclarée dépasse le "
                  f"conteneur de plus de {MAX_TRACK_OVERRUN_SECONDS} s")
    sum_bitrates = sum(t["average_bitrate_bps"] for t in tracks)
    if total_bitrate < sum_bitrates:
        _fail("total_bitrate_below_track_sum",
              "débit total moyen déclaré inférieur à la somme des pistes")
    overhead_ratio = Fraction(total_bitrate - sum_bitrates, sum_bitrates)
    if overhead_ratio > MAX_CONTAINER_OVERHEAD_RATIO:
        _fail("container_overhead_incoherent",
              "surcoût conteneur déclaré au-delà de 50 % de la somme des pistes")
    estimated_size = Fraction(total_bitrate) * duration / 8
    size_deviation = Fraction(file_size) - estimated_size
    size_deviation_ratio = size_deviation / estimated_size
    if abs(size_deviation_ratio) > MAX_SIZE_DEVIATION_HARD:
        _fail("size_duration_bitrate_incoherent",
              "taille déclarée écartée de plus de 50 % de la taille "
              "estimée (débit moyen × durée / 8)")
    return {
        "export_id": export_id, "container": container,
        "duration": duration, "file_size_bytes": file_size,
        "average_total_bitrate_bps": total_bitrate, "tracks": tracks,
        "sum_track_bitrates_bps": sum_bitrates,
        "overhead_ratio": overhead_ratio,
        "estimated_size_bytes": estimated_size,
        "size_deviation_bytes": size_deviation,
        "size_deviation_ratio": size_deviation_ratio,
    }


def _parse_expected_track(raw, index) -> dict:
    what = f"requirements.expected_tracks[{index}]"
    if not isinstance(raw, dict):
        _fail("not_an_object", f"{what} doit être un objet")
    kind = _closed(raw.get("kind"), TRACK_KINDS, "unknown_track_kind",
                   f"{what}.kind")
    allowed = _EXPECTED_BASE_KEYS | _EXPECTED_EXTRA_KEYS[kind]
    _check_keys(raw, allowed, allowed, what)
    fields = _parse_signature_fields(raw, what)
    return {**fields, "signature": _signature(fields)}


def _parse_target(raw, what) -> dict:
    """Cible normalisée (profil fermé ou exigences exactes)."""
    _check_keys(raw, _REQUIREMENTS_KEYS, _REQUIREMENTS_KEYS, what)
    container = _closed(raw["container"], CONTAINERS,
                        "unknown_container", f"{what}.container")
    raw_tracks = raw["expected_tracks"]
    if not isinstance(raw_tracks, list):
        _fail("not_a_list", f"{what}.expected_tracks doit être une liste")
    expected = [_parse_expected_track(t, i) for i, t in enumerate(raw_tracks)]
    _check_track_counts([t["kind"] for t in expected],
                        f"{what}.expected_tracks")
    # Exiger un couple conteneur/codec impossible est un refus :
    # la cible doit être atteignable dans la matrice du contrat.
    for track in expected:
        if track["codec"] not in CONTAINER_CODECS[container][track["kind"]]:
            _fail("requirements_incompatible",
                  f"{what} : {track['kind']}/{track['codec']} impossible "
                  f"dans {container} selon la matrice du contrat")
    min_bitrate = _exact_int(raw["min_total_bitrate_bps"],
                             f"{what}.min_total_bitrate_bps",
                             1, MAX_TOTAL_BITRATE_BPS)
    max_bitrate = _exact_int(raw["max_total_bitrate_bps"],
                             f"{what}.max_total_bitrate_bps",
                             1, MAX_TOTAL_BITRATE_BPS)
    if min_bitrate > max_bitrate:
        _fail("bitrate_bounds_incoherent",
              f"{what} : min_total_bitrate_bps > max_total_bitrate_bps")
    return {"container": container, "expected_tracks": expected,
            "min_total_bitrate_bps": min_bitrate,
            "max_total_bitrate_bps": max_bitrate}


def _parse_request(request) -> dict:
    _scan_forbidden(request, "request")
    _check_keys(request, _REQUEST_KEYS,
                {"schema", "expected_duration_seconds",
                 "duration_tolerance_seconds", "max_size_deviation_ratio",
                 "correction_policy"},
                "request")
    if request["schema"] != REQUEST_SCHEMA:
        _fail("unknown_schema", f"request.schema doit être {REQUEST_SCHEMA}")
    has_profile = "profile" in request
    has_requirements = "requirements" in request
    if has_profile == has_requirements:
        _fail("profile_xor_requirements",
              "exactement un de profile / requirements")
    if has_profile:
        profile_name = request["profile"]
        target = _parse_target(get_profile(profile_name), "profile")
        target_source = {"kind": "profile", "profile": profile_name}
    else:
        target = _parse_target(request["requirements"], "requirements")
        target_source = {"kind": "requirements"}

    expected_duration = _rational(request["expected_duration_seconds"],
                                  "request.expected_duration_seconds")
    if expected_duration <= 0 or expected_duration > MAX_DURATION_SECONDS:
        _fail("duration_out_of_bounds",
              "request.expected_duration_seconds hors (0, 24 h]")
    tolerance = _rational(request["duration_tolerance_seconds"],
                          "request.duration_tolerance_seconds")
    if tolerance < 0 or tolerance > MAX_DURATION_TOLERANCE_SECONDS:
        _fail("tolerance_out_of_bounds",
              f"request.duration_tolerance_seconds hors "
              f"[0, {MAX_DURATION_TOLERANCE_SECONDS}]")
    if tolerance >= expected_duration:
        _fail("tolerance_out_of_bounds",
              "tolérance de durée supérieure ou égale à la durée attendue")
    max_size_deviation = _rational(request["max_size_deviation_ratio"],
                                   "request.max_size_deviation_ratio")
    if max_size_deviation < 0 or max_size_deviation > MAX_SIZE_DEVIATION_TOLERANCE:
        _fail("tolerance_out_of_bounds",
              "request.max_size_deviation_ratio hors [0, 1/2]")

    policy = request["correction_policy"]
    if isinstance(policy, str) and policy.lower() in _AUTO_POLICY_VALUES:
        _fail("auto_action_forbidden",
              "correction_policy : aucun réencodage/publication automatique")
    policy = _closed(policy, CORRECTION_POLICIES,
                     "unknown_correction_policy", "request.correction_policy")
    # Présent mais null = refus : l'absence et le null explicite ne
    # doivent pas être confondus (fail-closed).
    claimed = None
    if "claimed_verdict" in request:
        claimed = _closed(request["claimed_verdict"], VERDICTS,
                          "unknown_verdict", "request.claimed_verdict")
    return {"target": target, "target_source": target_source,
            "expected_duration": expected_duration, "tolerance": tolerance,
            "max_size_deviation": max_size_deviation, "policy": policy,
            "claimed": claimed}


def _track_canonical(track) -> dict:
    out = {"track_id": track["track_id"],
           "signature": _signature_text(track["signature"]),
           "duration_seconds": _emit(track["duration"]),
           "average_bitrate_bps": track["average_bitrate_bps"]}
    return out


def _report_id(host, request) -> str:
    """Identifiant déterministe du contenu normalisé (idempotence).

    Les pistes sont triées par identifiant : réordonner la déclaration
    ne change pas l'identité du rapport.
    """
    canonical = {
        "host_schema": HOST_SCHEMA,
        "request_schema": REQUEST_SCHEMA,
        "export_id": host["export_id"],
        "container": host["container"],
        "duration_seconds": _emit(host["duration"]),
        "file_size_bytes": host["file_size_bytes"],
        "average_total_bitrate_bps": host["average_total_bitrate_bps"],
        "tracks": [_track_canonical(t) for t in
                   sorted(host["tracks"], key=lambda t: t["track_id"])],
        "target_source": request["target_source"],
        "target": {
            "container": request["target"]["container"],
            "expected_signatures": sorted(
                _signature_text(t["signature"])
                for t in request["target"]["expected_tracks"]),
            "min_total_bitrate_bps":
                request["target"]["min_total_bitrate_bps"],
            "max_total_bitrate_bps":
                request["target"]["max_total_bitrate_bps"],
        },
        "expected_duration_seconds": _emit(request["expected_duration"]),
        "duration_tolerance_seconds": _emit(request["tolerance"]),
        "max_size_deviation_ratio": _emit(request["max_size_deviation"]),
        "correction_policy": request["policy"],
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _primary_deltas(host, target):
    """Écarts dimensions/fps/échantillonnage quand 1 piste de chaque côté.

    Avec plusieurs pistes d'un même type, l'appariement serait
    arbitraire : ``None`` documenté, la comparaison reste par
    multi-ensemble de signatures (manquantes / inattendues).
    """
    deltas = {"video": None, "audio": None}
    for kind in ("video", "audio"):
        declared = [t for t in host["tracks"] if t["kind"] == kind]
        expected = [t for t in target["expected_tracks"] if t["kind"] == kind]
        if len(declared) == 1 and len(expected) == 1:
            d, e = declared[0], expected[0]
            if kind == "video":
                deltas[kind] = {
                    "track_id": d["track_id"],
                    "codec_match": d["codec"] == e["codec"],
                    "width_delta": d["width"] - e["width"],
                    "height_delta": d["height"] - e["height"],
                    "fps_delta": _emit(d["fps"] - e["fps"]),
                }
            else:
                deltas[kind] = {
                    "track_id": d["track_id"],
                    "codec_match": d["codec"] == e["codec"],
                    "sample_rate_delta_hz":
                        d["sample_rate_hz"] - e["sample_rate_hz"],
                    "channels_delta": d["channels"] - e["channels"],
                }
    return deltas


def evaluate_container_qc(host, request) -> dict:
    """Valide export décrit + cible, retourne un rapport QC.

    Proposition de revue seulement : rien n'est réencodé, corrigé ni
    publié. Toute entrée structurellement invalide ou durement
    incohérente lève ``ContainerQcError`` ; un export simplement non
    conforme produit un rapport au verdict calculé. Fonction pure :
    entrées non mutées, même entrée -> même rapport.
    """
    declared = _parse_host(host)
    parsed = _parse_request(request)
    target = parsed["target"]
    tolerance = parsed["tolerance"]
    expected_duration = parsed["expected_duration"]

    findings = []
    incompatible = []
    for track in declared["tracks"]:
        if track["codec"] not in \
                CONTAINER_CODECS[declared["container"]][track["kind"]]:
            incompatible.append(track["track_id"])
            findings.append(
                f"container_codec_incompatible:{track['track_id']}:"
                f"{declared['container']}:{track['kind']}:{track['codec']}")
    if declared["container"] != target["container"]:
        findings.append(
            f"container_mismatch:{declared['container']}!={target['container']}")

    declared_sigs = Counter(t["signature"] for t in declared["tracks"])
    expected_sigs = Counter(t["signature"] for t in target["expected_tracks"])
    missing = sorted((expected_sigs - declared_sigs).elements(),
                     key=_signature_text)
    unexpected = sorted((declared_sigs - expected_sigs).elements(),
                        key=_signature_text)
    findings += [f"missing_expected_track:{_signature_text(s)}" for s in missing]
    findings += [f"unexpected_declared_track:{_signature_text(s)}"
                 for s in unexpected]

    duration_delta = declared["duration"] - expected_duration
    if abs(duration_delta) > tolerance:
        findings.append("duration_out_of_tolerance")
    for track in declared["tracks"]:
        if abs(track["duration"] - expected_duration) > tolerance:
            findings.append(f"track_duration_out_of_tolerance:{track['track_id']}")
    total_bitrate = declared["average_total_bitrate_bps"]
    if total_bitrate < target["min_total_bitrate_bps"]:
        findings.append("total_bitrate_below_min")
    if total_bitrate > target["max_total_bitrate_bps"]:
        findings.append("total_bitrate_above_max")
    if abs(declared["size_deviation_ratio"]) > parsed["max_size_deviation"]:
        findings.append("size_deviation_out_of_tolerance")

    findings = sorted(set(findings))
    findings_total = len(findings)
    findings_shown = findings[:MAX_FINDINGS_SHOWN]

    warnings = []
    for track in declared["tracks"]:
        if track["kind"] == "video" and (track["width"] % 2 or track["height"] % 2):
            warnings.append(f"odd_video_dimensions:{track['track_id']}")
    if declared["overhead_ratio"] > OVERHEAD_WARNING_RATIO:
        warnings.append("container_overhead_above_5_percent")
    if Fraction(0) < abs(declared["size_deviation_ratio"]) \
            <= parsed["max_size_deviation"] \
            and abs(declared["size_deviation_ratio"]) \
            > parsed["max_size_deviation"] / 2:
        warnings.append("size_deviation_above_half_tolerance")
    if duration_delta != 0 and abs(duration_delta) <= tolerance:
        warnings.append("duration_delta_nonzero_within_tolerance")
    warnings = sorted(set(warnings))
    warnings_total = len(warnings)
    warnings_shown = warnings[:MAX_WARNINGS_SHOWN]

    if incompatible:
        verdict = "incompatible_declared"
    elif findings:
        verdict = "nonconforming_declared"
    else:
        verdict = "conforming_declared"

    claimed = parsed["claimed"]
    if claimed is not None and _VERDICT_RANK[claimed] > _VERDICT_RANK[verdict]:
        _fail("claimed_verdict_not_supported",
              f"verdict revendiqué « {claimed} » plus optimiste que le "
              f"verdict calculé « {verdict} » (déclarations non vérifiées)")

    # Proposition de revue seulement, selon la politique fermée.
    if parsed["policy"] == "none" or verdict == "conforming_declared":
        candidate = None
    else:
        actions = set()
        for finding in findings:
            if finding.startswith("container_codec_incompatible"):
                actions.add("review_codec_compatibility")
            elif finding.startswith("container_mismatch"):
                actions.add("review_container")
            elif finding.startswith(("missing_expected_track",
                                     "unexpected_declared_track")):
                actions.add("review_track_set")
            elif "duration" in finding:
                actions.add("review_duration")
            elif finding.startswith("total_bitrate"):
                actions.add("review_bitrate")
            elif finding.startswith("size_deviation"):
                actions.add("review_file_size")
        candidate = {
            "kind": ("reencode_plan_candidate"
                     if parsed["policy"] == "propose_reencode_plan_only"
                     else "review_only"),
            "reason_verdict": verdict,
            "review_actions": sorted(actions),
            "applied": False,
            "auto_reencode": False,
            "published": False,
            "requires": ["exact_plan", "preview", "human_approval"],
        }

    tracks_out = []
    for track in declared["tracks"][:MAX_TRACKS_SHOWN]:
        entry = {
            "track_id": track["track_id"],
            "kind": track["kind"],
            "codec": track["codec"],
            "duration_seconds": _emit(track["duration"]),
            "duration_delta_vs_container_seconds":
                _emit(track["duration"] - declared["duration"]),
            "duration_delta_vs_expected_seconds":
                _emit(track["duration"] - expected_duration),
            "average_bitrate_bps": track["average_bitrate_bps"],
            "bitrate_share_of_track_sum": _emit(Fraction(
                track["average_bitrate_bps"],
                declared["sum_track_bitrates_bps"])),
            "container_compatible": track["track_id"] not in incompatible,
        }
        if track["kind"] == "video":
            entry.update({"width": track["width"], "height": track["height"],
                          "fps": _emit(track["fps"])})
        elif track["kind"] == "audio":
            entry.update({"sample_rate_hz": track["sample_rate_hz"],
                          "channels": track["channels"]})
        tracks_out.append(entry)

    missing_out = [_signature_out(s) for s in missing[:MAX_SIGNATURES_SHOWN]]
    unexpected_out = [_signature_out(s)
                      for s in unexpected[:MAX_SIGNATURES_SHOWN]]

    return {
        "schema": REPORT_SCHEMA,
        "report_id": _report_id(declared, parsed),
        "export_id": declared["export_id"],
        "measurement_status": "declared_unverified",
        "applied": False,
        "auto_reencode": False,
        "auto_correction": False,
        "published": False,
        "verdict": verdict,
        "target": {
            **parsed["target_source"],
            "container": target["container"],
            "expected_tracks": [_signature_out(t["signature"]) for t in
                                target["expected_tracks"][:MAX_SIGNATURES_SHOWN]],
            "expected_tracks_total": len(target["expected_tracks"]),
            "expected_tracks_truncated":
                len(target["expected_tracks"]) > MAX_SIGNATURES_SHOWN,
            "min_total_bitrate_bps": target["min_total_bitrate_bps"],
            "max_total_bitrate_bps": target["max_total_bitrate_bps"],
            "expected_duration_seconds": _emit(expected_duration),
            "duration_tolerance_seconds": _emit(tolerance),
            "max_size_deviation_ratio": _emit(parsed["max_size_deviation"]),
        },
        "declared": {
            "container": declared["container"],
            "duration_seconds": _emit(declared["duration"]),
            "file_size_bytes": declared["file_size_bytes"],
            "average_total_bitrate_bps": total_bitrate,
            "sum_track_bitrates_bps": declared["sum_track_bitrates_bps"],
            "container_overhead_bitrate_bps":
                total_bitrate - declared["sum_track_bitrates_bps"],
            "container_overhead_ratio": _emit(declared["overhead_ratio"]),
            "track_count": len(declared["tracks"]),
        },
        "calculations": {
            "estimated_size_bytes": _emit(declared["estimated_size_bytes"]),
            "size_deviation_bytes": _emit(declared["size_deviation_bytes"]),
            "size_deviation_ratio": _emit(declared["size_deviation_ratio"]),
            "duration_delta_seconds": _emit(duration_delta),
            "primary_deltas": _primary_deltas(declared, target),
        },
        "findings": findings_shown,
        "findings_total": findings_total,
        "findings_truncated": findings_total > len(findings_shown),
        "warnings": warnings_shown,
        "warnings_total": warnings_total,
        "warnings_truncated": warnings_total > len(warnings_shown),
        "missing_expected_tracks": missing_out,
        "missing_expected_tracks_total": len(missing),
        "missing_expected_tracks_truncated": len(missing) > len(missing_out),
        "unexpected_declared_tracks": unexpected_out,
        "unexpected_declared_tracks_total": len(unexpected),
        "unexpected_declared_tracks_truncated":
            len(unexpected) > len(unexpected_out),
        "tracks": tracks_out,
        "tracks_total": len(declared["tracks"]),
        "tracks_truncated": len(declared["tracks"]) > len(tracks_out),
        "candidate": candidate,
        "correction_policy": parsed["policy"],
    }
