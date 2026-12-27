"""Livraison/QC broadcast-HDR-SDR-international (lot wave24).

Ids matrice 1147-1152, 1158, 1160, 1166, branchés SANS nouvel outil
(plafond 130 atteint au lot17) sur les outils existants :
``render_create`` (paramètre ``delivery``), ``preset_list`` /
``qa_catalog_list`` (registre normes + profils), ``qa_file_check``
(mesures réelles sur fichier confiné) et ``color_scope_list``
(plage légale de l'image échantillonnée).

Mesures réelles ffmpeg/ffprobe, bornées, lecture seule pour le QC :
signalstats échantillonné (niveaux Y/U/V selon profondeur, BRNG),
RMS par fenêtre (coupures audio intérieures), loudness mesurée par
l'appelant confrontée au registre de normes versionné, métadonnées
HDR10 relues par ffprobe (mastering display + content light level)
et MaxCLL/MaxFALL mesurés sur le signal PQ échantillonné.

Limites honnêtes : la timeline est composée en yuv420p 8 bits par le
moteur historique avant la conversion de livraison (upconversion
SDR->HDR déclarée, pas un étalonnage HDR natif) ; MaxCLL/MaxFALL
mesurés = estimation échantillonnée (fps borné, luma PQ), pas une
mesure frame-accurate certifiée ; aucun contrôle AS-11/DPP, Dolby
Vision ou lecture écran HDR n'est revendiqué.
"""
from __future__ import annotations

import json
import math
import re
import struct
import subprocess
from pathlib import Path
from typing import Any, Optional

__all__ = [
    "STANDARDS", "STANDARDS_VERSION", "DELIVERY_PROFILES",
    "validate_delivery", "delivery_video_filter",
    "delivery_encoder_args", "check_standard",
    "probe_media", "video_levels", "legal_color_ranges",
    "audio_dropouts", "hdr10_metadata", "measure_hdr10",
    "delivery_qc_report", "DELIVERY_SCHEMA",
]

STANDARDS_VERSION = 1
# 1151 : registre fermé versionné des normes de diffusion.
STANDARDS: dict[str, dict[str, Any]] = {
    "ebu_r128": {"label_fr": "EBU R128 (Europe broadcast)",
                 "loudness_lufs": -23.0, "tolerance_lu": 0.5,
                 "true_peak_max_dbtp": -1.0, "unit": "LUFS",
                 "audio_sample_rate_hz": 48000,
                 "video_legal_range": "limited"},
    "atsc_a85": {"label_fr": "ATSC A/85 (Amérique du Nord)",
                 "loudness_lufs": -24.0, "tolerance_lu": 2.0,
                 "true_peak_max_dbtp": -2.0, "unit": "LKFS",
                 "audio_sample_rate_hz": 48000,
                 "video_legal_range": "limited"},
    "arib_tr_b32": {"label_fr": "ARIB TR-B32 (Japon)",
                    "loudness_lufs": -24.0, "tolerance_lu": 1.0,
                    "true_peak_max_dbtp": -1.0, "unit": "LUFS",
                    "audio_sample_rate_hz": 48000,
                    "video_legal_range": "limited"},
    "streaming_-14": {"label_fr": "Streaming -14 LUFS",
                      "loudness_lufs": -14.0, "tolerance_lu": 1.0,
                      "true_peak_max_dbtp": -1.0, "unit": "LUFS",
                      "audio_sample_rate_hz": 48000,
                      "video_legal_range": "limited"},
}

DELIVERY_PROFILES = [
    {"kind": "broadcast", "feature_id": 1147,
     "label_fr": "Master broadcast MXF OP1a DNxHR HQX 10 bits, "
                 "PCM 24 bits, BT.709 plage limitée, timecode, "
                 "loudness de la norme choisie",
     "container": "mxf", "video_codec": "dnxhr_hqx",
     "audio_codec": "pcm_s24le", "default_standard_id": "ebu_r128"},
    {"kind": "hdr", "feature_id": 1148,
     "label_fr": "Master HDR HEVC Main10, Rec.2020 PQ/HLG 10 bits, "
                 "métadonnées HDR10 si PQ (1166)",
     "container": "mp4", "video_codec": "hevc_main10",
     "audio_codec": "aac", "default_standard_id": "streaming_-14"},
    {"kind": "sdr", "feature_id": 1149,
     "label_fr": "Master SDR ProRes 422 HQ, Rec.709 plage limitée, "
                 "tone-mapping explicite si source HDR",
     "container": "mov", "video_codec": "prores_422_hq",
     "audio_codec": "pcm_s24le", "default_standard_id": "ebu_r128"},
    {"kind": "international", "feature_id": 1150,
     "label_fr": "Versions internationales : par locale, "
                 "sous-titres SRT validés et/ou doublage + stem M&E "
                 "(manifeste + hashes)",
     "container": None, "video_codec": None, "audio_codec": None,
     "default_standard_id": None},
]

# Schéma publié du paramètre delivery (render_create/batch) : le
# validateur de schéma + validate_delivery ferment le catalogue.
DELIVERY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "description": "Master de livraison (lot wave24) : broadcast "
                   "MXF OP1a DNxHR HQX (1147), HDR HEVC Main10 "
                   "Rec.2020 PQ/HLG + HDR10 (1148/1166), SDR "
                   "ProRes Rec.709 tone-map explicite (1149), "
                   "versions internationales par locale (1150) ; "
                   "norme de diffusion du registre fermé (1151).",
    "properties": {
        "kind": {"type": "string",
                 "enum": ["broadcast", "hdr", "sdr",
                          "international"]},
        "standard_id": {"type": "string",
                        "enum": ["ebu_r128", "atsc_a85",
                                 "arib_tr_b32", "streaming_-14"]},
        "transfer": {"type": "string", "enum": ["pq", "hlg"]},
        "tone_map": {"type": "boolean"},
        "timecode_start": {
            "type": "string",
            "pattern": r"^([01][0-9]|2[0-3]):[0-5][0-9]:"
                       r"[0-5][0-9]:[0-5][0-9]$"},
        "hdr10": {
            "type": "object",
            "properties": {
                "max_cll": {"type": "integer", "minimum": 1,
                            "maximum": 65535},
                "max_fall": {"type": "integer", "minimum": 1,
                             "maximum": 65535},
                "mastering_max_nits": {"type": "number",
                                       "minimum": 100,
                                       "maximum": 10000},
                "mastering_min_nits": {"type": "number",
                                       "minimum": 0.00001,
                                       "maximum": 0.1},
                "measure": {"type": "boolean"},
            },
            "additionalProperties": False},
        "locales": {
            "type": "array", "minItems": 1, "maxItems": 8,
            "items": {
                "type": "object",
                "properties": {
                    "locale": {"type": "string",
                               "pattern": r"^[a-z]{2,3}(-[A-Z]{2})?$"},
                    "captions_asset_id": {"type": "string",
                                          "minLength": 1,
                                          "maxLength": 128},
                    "dub_asset_id": {"type": "string",
                                     "minLength": 1,
                                     "maxLength": 128},
                    "me_stem_asset_id": {"type": "string",
                                         "minLength": 1,
                                         "maxLength": 128},
                },
                "required": ["locale"],
                "additionalProperties": False}},
    },
    "required": ["kind"],
    "additionalProperties": False,
}

_LOCALE_RE = re.compile(r"^[a-z]{2,3}(-[A-Z]{2})?$")
_TIMECODE_RE = re.compile(
    r"^([01]\d|2[0-3]):[0-5]\d:[0-5]\d:([0-5]\d)$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_KINDS = ("broadcast", "hdr", "sdr", "international")


def _bad(message: str) -> ValueError:
    return ValueError(message)


def _num(value: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not lo <= value <= hi:
        raise _bad(f"delivery.{name} : nombre entre {lo} et {hi} requis")
    return float(value)


def _int(value: Any, name: str, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) \
            or not lo <= value <= hi:
        raise _bad(f"delivery.{name} : entier entre {lo} et {hi} requis")
    return value


def validate_delivery(raw: Any) -> dict[str, Any]:
    """Valide le paramètre ``delivery`` de render_create (fermé)."""
    if not isinstance(raw, dict) or not raw:
        raise _bad("delivery : objet non vide requis")
    allowed = {"kind", "standard_id", "transfer", "tone_map",
               "hdr10", "timecode_start", "locales"}
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise _bad("delivery : clés non autorisées : "
                   + ", ".join(unknown))
    kind = raw.get("kind")
    if kind not in _KINDS:
        raise _bad(f"delivery.kind : {'|'.join(_KINDS)} requis")
    clean: dict[str, Any] = {"kind": kind}
    profile = next(p for p in DELIVERY_PROFILES if p["kind"] == kind)
    standard = raw.get("standard_id", profile["default_standard_id"])
    if standard is not None:
        if standard not in STANDARDS:
            raise _bad("delivery.standard_id : norme inconnue "
                       f"{standard!r} (registre fermé "
                       f"{sorted(STANDARDS)})")
        if kind == "broadcast" and standard.startswith("streaming"):
            raise _bad("delivery.standard_id : un master broadcast "
                       "exige une norme broadcast "
                       "(ebu_r128|atsc_a85|arib_tr_b32)")
        clean["standard_id"] = standard
    if kind == "hdr":
        transfer = raw.get("transfer", "pq")
        if transfer not in ("pq", "hlg"):
            raise _bad("delivery.transfer : pq|hlg requis")
        clean["transfer"] = transfer
        hdr10_raw = raw.get("hdr10") or {}
        if not isinstance(hdr10_raw, dict):
            raise _bad("delivery.hdr10 : objet requis")
        unknown10 = sorted(set(hdr10_raw) - {
            "max_cll", "max_fall", "mastering_max_nits",
            "mastering_min_nits", "measure"})
        if unknown10:
            raise _bad("delivery.hdr10 : clés non autorisées : "
                       + ", ".join(unknown10))
        hdr10: dict[str, Any] = {
            "mastering_max_nits": _num(
                hdr10_raw.get("mastering_max_nits", 1000),
                "hdr10.mastering_max_nits", 100, 10000),
            "mastering_min_nits": _num(
                hdr10_raw.get("mastering_min_nits", 0.0001),
                "hdr10.mastering_min_nits", 0.00001, 0.1),
            "measure": bool(hdr10_raw.get("measure", False)),
        }
        if hdr10["mastering_min_nits"] >= hdr10["mastering_max_nits"]:
            raise _bad("delivery.hdr10 : mastering_min_nits doit être "
                       "< mastering_max_nits")
        if not isinstance(hdr10_raw.get("measure", False), bool):
            raise _bad("delivery.hdr10.measure : booléen requis")
        for key in ("max_cll", "max_fall"):
            if hdr10_raw.get(key) is not None:
                hdr10[key] = _int(hdr10_raw[key], f"hdr10.{key}",
                                  1, 65535)
        if transfer == "pq":
            if hdr10["measure"] and ("max_cll" in hdr10
                                     or "max_fall" in hdr10):
                raise _bad("delivery.hdr10 : measure=true exclut "
                           "max_cll/max_fall fournis (mesure réelle "
                           "sur le rendu, jamais les deux)")
            if not hdr10["measure"] and not (
                    "max_cll" in hdr10 and "max_fall" in hdr10):
                raise _bad("delivery.hdr10 : PQ exige max_cll + "
                           "max_fall cohérents, ou measure=true "
                           "(mesure sur le rendu puis ré-encodage "
                           "avec les valeurs mesurées)")
            if "max_cll" in hdr10 and hdr10["max_fall"] > hdr10["max_cll"]:
                raise _bad("delivery.hdr10 : max_fall <= max_cll requis")
        elif hdr10_raw:
            raise _bad("delivery.hdr10 : métadonnées HDR10 statiques "
                       "réservées au transfert pq (HLG n'en porte pas)")
        clean["hdr10"] = hdr10
    elif "transfer" in raw or "hdr10" in raw:
        raise _bad("delivery.transfer/hdr10 : réservés kind=hdr")
    if kind == "sdr":
        tone = raw.get("tone_map", False)
        if not isinstance(tone, bool):
            raise _bad("delivery.tone_map : booléen requis")
        clean["tone_map"] = tone
    elif "tone_map" in raw:
        raise _bad("delivery.tone_map : réservé kind=sdr")
    if kind == "broadcast":
        tc = raw.get("timecode_start", "01:00:00:00")
        if not isinstance(tc, str) or not _TIMECODE_RE.match(tc):
            raise _bad("delivery.timecode_start : HH:MM:SS:FF requis")
        clean["timecode_start"] = tc
    elif "timecode_start" in raw:
        raise _bad("delivery.timecode_start : réservé kind=broadcast")
    if kind == "international":
        locales = raw.get("locales")
        if not isinstance(locales, list) or not 1 <= len(locales) <= 8:
            raise _bad("delivery.locales : 1 à 8 versions requises")
        seen, out = set(), []
        for entry in locales:
            if not isinstance(entry, dict):
                raise _bad("delivery.locales[] : objet requis")
            unknown_loc = sorted(set(entry) - {
                "locale", "captions_asset_id", "dub_asset_id",
                "me_stem_asset_id"})
            if unknown_loc:
                raise _bad("delivery.locales[] : clés non autorisées : "
                           + ", ".join(unknown_loc))
            locale = entry.get("locale")
            if not isinstance(locale, str) or not _LOCALE_RE.match(locale):
                raise _bad(f"delivery.locales : locale invalide "
                           f"{locale!r} (ex. fr, en, pt-BR)")
            if locale in seen:
                raise _bad(f"delivery.locales : locale dupliquée {locale}")
            seen.add(locale)
            item: dict[str, Any] = {"locale": locale}
            for key in ("captions_asset_id", "dub_asset_id",
                        "me_stem_asset_id"):
                if entry.get(key) is not None:
                    if not isinstance(entry[key], str) \
                            or not _ID_RE.match(entry[key]):
                        raise _bad(f"delivery.locales.{key} : "
                                   "identifiant d'asset requis")
                    item[key] = entry[key]
            if "dub_asset_id" in item and "me_stem_asset_id" not in item:
                raise _bad(f"delivery.locales {locale} : doublage "
                           "sans stem M&E refusé")
            if "captions_asset_id" not in item \
                    and "dub_asset_id" not in item:
                raise _bad(f"delivery.locales {locale} : ni "
                           "sous-titres ni doublage")
            out.append(item)
        clean["locales"] = out
    elif "locales" in raw:
        raise _bad("delivery.locales : réservé kind=international")
    return clean


def delivery_video_filter(clean: dict, *, source_is_hdr: bool) -> str:
    """Filtre de conversion couleur fermé, appliqué avant encodage.

    L'entrée est la composition yuv420p du moteur (déclarée SDR
    BT.709 sauf source HDR détectée par ffprobe sur les assets).
    """
    kind = clean["kind"]
    if kind == "broadcast":
        return ("setparams=range=limited:color_primaries=bt709"
                ":color_trc=bt709:colorspace=bt709,"
                "format=yuv422p10le")
    if kind == "sdr":
        if source_is_hdr and clean.get("tone_map"):
            return ("setparams=range=limited:color_primaries=bt2020"
                    ":color_trc=smpte2084:colorspace=bt2020nc,"
                    "zscale=transfer=linear,"
                    "tonemap=tonemap=hable:desat=0,"
                    "zscale=primaries=bt709:transfer=bt709"
                    ":matrix=bt709:range=limited,format=yuv422p10le")
        return ("setparams=range=limited:color_primaries=bt709"
                ":color_trc=bt709:colorspace=bt709,"
                "format=yuv422p10le")
    if kind == "hdr":
        transfer = ("smpte2084" if clean["transfer"] == "pq"
                    else "arib-std-b67")
        if source_is_hdr:
            return ("setparams=range=limited:color_primaries=bt2020"
                    f":color_trc={transfer}:colorspace=bt2020nc,"
                    "format=yuv420p10le")
        return ("setparams=range=limited:color_primaries=bt709"
                ":color_trc=bt709:colorspace=bt709,"
                "format=yuv420p10le,"
                "zscale=primariesin=bt709:transferin=bt709"
                ":matrixin=bt709:rangein=limited"
                f":primaries=bt2020:transfer={transfer}"
                ":matrix=bt2020nc:range=limited,format=yuv420p10le")
    return "format=yuv420p"  # international : preset de base inchangé


def delivery_encoder_args(clean: dict, *,
                          measured: Optional[dict] = None) -> list[str]:
    """Arguments encodeur fermés du master de livraison."""
    kind = clean["kind"]
    if kind == "broadcast":
        return ["-c:v", "dnxhd", "-profile:v", "dnxhr_hqx",
                "-pix_fmt", "yuv422p10le",
                "-color_primaries", "bt709", "-color_trc", "bt709",
                "-colorspace", "bt709", "-color_range", "tv"]
    if kind == "sdr":
        return ["-c:v", "prores_ks", "-profile:v", "3",
                "-pix_fmt", "yuv422p10le",
                "-color_primaries", "bt709", "-color_trc", "bt709",
                "-colorspace", "bt709", "-color_range", "tv"]
    if kind == "hdr":
        transfer = ("smpte2084" if clean["transfer"] == "pq"
                    else "arib-std-b67")
        params = [f"colorprim=bt2020", f"transfer={transfer}",
                  "colormatrix=bt2020nc"]
        if clean["transfer"] == "pq":
            hdr10 = clean["hdr10"]
            if measured:
                max_cll, max_fall = (measured["max_cll"],
                                     measured["max_fall"])
            elif hdr10.get("measure"):
                # Provisoire 1re passe, remplacé après mesure réelle
                # par un ré-encodage (voir jobs_render) ; jamais
                # livré tel quel quand measure=true.
                max_cll = int(hdr10["mastering_max_nits"])
                max_fall = max(1, max_cll // 4)
            else:
                max_cll, max_fall = hdr10["max_cll"], hdr10["max_fall"]
            # Primaires BT.2020 / blanc D65 (coordonnées x265 x50000),
            # luminances mastering réglables (1166) en 0,0001 nit.
            max_lum = int(round(hdr10["mastering_max_nits"] * 10000))
            min_lum = max(1, int(round(
                hdr10["mastering_min_nits"] * 10000)))
            params += [
                "hdr-opt=1", "repeat-headers=1",
                "master-display=G(8500,39850)B(6550,2300)"
                "R(35400,14600)WP(15635,16450)"
                f"L({max_lum},{min_lum})",
                f"max-cll={max_cll},{max_fall}"]
        return ["-c:v", "libx265", "-profile:v", "main10",
                "-preset", "veryfast", "-crf", "18",
                "-pix_fmt", "yuv420p10le",
                "-x265-params", ":".join(params),
                "-color_primaries", "bt2020",
                "-color_trc", transfer,
                "-colorspace", "bt2020nc", "-color_range", "tv"]
    return []


def check_standard(standard_id: str, *, loudness_lufs: Any,
                   true_peak_dbtp: Any) -> dict:
    """1151 : verdict norme sur mesures réelles (fail-closed)."""
    std = STANDARDS.get(standard_id)
    if std is None:
        raise _bad(f"norme inconnue : {standard_id!r}")
    violations = []
    for name, value in (("loudness", loudness_lufs),
                        ("true_peak", true_peak_dbtp)):
        if isinstance(value, bool) \
                or not isinstance(value, (int, float)) \
                or not math.isfinite(value):
            violations.append(f"{name} non mesuré/non fini")
    if not violations:
        if abs(loudness_lufs - std["loudness_lufs"]) \
                > std["tolerance_lu"]:
            violations.append(
                f"loudness {loudness_lufs} {std['unit']} hors "
                f"{std['loudness_lufs']}±{std['tolerance_lu']}")
        if true_peak_dbtp > std["true_peak_max_dbtp"]:
            violations.append(
                f"true peak {true_peak_dbtp} dBTP > "
                f"{std['true_peak_max_dbtp']}")
    return {"standard_id": standard_id,
            "standards_version": STANDARDS_VERSION,
            "label_fr": std["label_fr"],
            "target_loudness": std["loudness_lufs"],
            "tolerance_lu": std["tolerance_lu"],
            "true_peak_max_dbtp": std["true_peak_max_dbtp"],
            "measured_loudness_lufs": loudness_lufs,
            "measured_true_peak_dbtp": true_peak_dbtp,
            "pass": not violations, "violations_fr": violations}


# ----------------------------------------------------------------------
# Mesures fichier (QC lecture seule, bornées)
# ----------------------------------------------------------------------

def _run(args: list[str], timeout: float = 300.0) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, timeout=timeout,
                          check=False)


def probe_media(path: str | Path) -> dict:
    proc = _run(["ffprobe", "-v", "error", "-protocol_whitelist",
                 "file", "-show_streams", "-show_format",
                 "-of", "json", str(path)], timeout=60)
    if proc.returncode != 0:
        raise RuntimeError("ffprobe a échoué : "
                           + proc.stderr.decode("utf-8", "replace")[:300])
    data = json.loads(proc.stdout.decode("utf-8", "replace"))
    if not data.get("streams"):
        raise RuntimeError("aucun flux média")
    return data


def _stream(data: dict, kind: str) -> Optional[dict]:
    return next((s for s in data["streams"]
                 if s.get("codec_type") == kind), None)


def _bit_depth(video: dict) -> int:
    pix = str(video.get("pix_fmt") or "")
    if "12" in pix:
        return 12
    if "10" in pix:
        return 10
    return 8


def _signalstats(path: Path, sample_fps: float,
                 max_seconds: float) -> list[dict]:
    proc = _run(["ffmpeg", "-hide_banner", "-nostdin",
                 "-protocol_whitelist", "file", "-i", str(path),
                 "-map", "0:v:0", "-t", str(max_seconds),
                 "-vf", f"fps={sample_fps},signalstats=out=brng,"
                        "metadata=print",
                 "-an", "-f", "null", "-"])
    log = proc.stderr.decode("utf-8", "replace")
    frames, current = [], {}
    for key, value in re.findall(
            r"lavfi\.signalstats\.(\w+)="
            r"([-\d.]+(?:[eE][+-]?\d+)?)", log):
        if key == "YMIN" and current:
            frames.append(current)
            current = {}
        current[key] = float(value)
    if current:
        frames.append(current)
    if proc.returncode != 0 or not frames:
        raise RuntimeError("signalstats illisible (ffmpeg)")
    return frames


def video_levels(path: str | Path, *, standard: str = "broadcast",
                 sample_fps: float = 5.0,
                 max_seconds: float = 120.0) -> dict:
    """1152 : niveaux Y/U/V mesurés vs plage légale (par profondeur)."""
    src = Path(path)
    if standard not in ("broadcast", "full"):
        raise _bad("standard niveaux : broadcast|full")
    video = _stream(probe_media(src), "video")
    if video is None:
        raise RuntimeError("aucun flux vidéo")
    depth = _bit_depth(video)
    scale = 2 ** (depth - 8)
    frames = _signalstats(src, sample_fps, max_seconds)
    levels = {ch: {"min": min(f[f"{ch}MIN"] for f in frames),
                   "max": max(f[f"{ch}MAX"] for f in frames),
                   "mean_max": round(
                       sum(f[f"{ch}MAX"] for f in frames)
                       / len(frames), 2)}
              for ch in "YUV"}
    if standard == "broadcast":
        limits = {"Y": (16 * scale, 235 * scale),
                  "U": (16 * scale, 240 * scale),
                  "V": (16 * scale, 240 * scale)}
    else:
        limits = {ch: (0, 256 * scale - 1) for ch in "YUV"}
    violations = [
        f"{ch} {levels[ch]['min']:.0f}-{levels[ch]['max']:.0f} hors "
        f"{limits[ch][0]}-{limits[ch][1]} ({depth} bits)"
        for ch in "YUV"
        if levels[ch]["min"] < limits[ch][0]
        or levels[ch]["max"] > limits[ch][1]]
    return {"feature_id": 1152, "standard": standard,
            "bit_depth": depth, "frames_sampled": len(frames),
            "levels": levels,
            "limits": {c: list(limits[c]) for c in "YUV"},
            "violations_fr": violations, "legal": not violations}


def legal_color_ranges(path: str | Path, *, sample_fps: float = 5.0,
                       max_seconds: float = 120.0,
                       max_out_of_range_ratio: float = 0.001) -> dict:
    """1160 : % pixels hors plage broadcast (BRNG) + déclaré ffprobe."""
    src = Path(path)
    video = _stream(probe_media(src), "video")
    if video is None:
        raise RuntimeError("aucun flux vidéo")
    frames = _signalstats(src, sample_fps, max_seconds)
    brng = [f.get("BRNG", 0.0) for f in frames]
    worst = max(brng)
    return {"feature_id": 1160,
            "declared_color_range": video.get("color_range"),
            "declared_color_space": video.get("color_space"),
            "declared_color_transfer": video.get("color_transfer"),
            "declared_color_primaries": video.get("color_primaries"),
            "pix_fmt": video.get("pix_fmt"),
            "bit_depth": _bit_depth(video),
            "frames_sampled": len(frames),
            "out_of_range_ratio_max": round(worst, 6),
            "out_of_range_ratio_mean": round(sum(brng) / len(brng), 6),
            "frames_over_threshold": sum(
                1 for b in brng if b > max_out_of_range_ratio),
            "max_out_of_range_ratio": max_out_of_range_ratio,
            "legal": worst <= max_out_of_range_ratio}


def audio_dropouts(path: str | Path, *, window_ms: int = 50,
                   threshold_db: float = -60.0, min_ms: int = 100,
                   max_seconds: float = 600.0) -> dict:
    """1158 : coupures audio courtes intérieures (RMS par fenêtre)."""
    src = Path(path)
    if _stream(probe_media(src), "audio") is None:
        raise RuntimeError("aucun flux audio")
    rate = 16000
    proc = _run(["ffmpeg", "-v", "error", "-nostdin",
                 "-protocol_whitelist", "file", "-i", str(src),
                 "-map", "0:a:0", "-t", str(max_seconds),
                 "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"])
    if proc.returncode != 0 or len(proc.stdout) < 2:
        raise RuntimeError("décodage audio échoué (ffmpeg)")
    samples = struct.unpack(
        f"<{len(proc.stdout) // 2}h",
        proc.stdout[:len(proc.stdout) // 2 * 2])
    win = max(1, rate * window_ms // 1000)
    threshold = 32768.0 * 10 ** (threshold_db / 20.0)
    silent = []
    for i in range(0, len(samples) - win + 1, win):
        chunk = samples[i:i + win]
        rms = math.sqrt(sum(s * s for s in chunk) / len(chunk))
        silent.append(rms < threshold)
    dropouts, i = [], 0
    while i < len(silent):
        if not silent[i]:
            i += 1
            continue
        j = i
        while j < len(silent) and silent[j]:
            j += 1
        if i > 0 and j < len(silent) \
                and (j - i) * window_ms >= min_ms:
            dropouts.append({
                "start_s": round(i * window_ms / 1000.0, 3),
                "end_s": round(j * window_ms / 1000.0, 3),
                "duration_s": round((j - i) * window_ms / 1000.0, 3)})
        i = j
    return {"feature_id": 1158,
            "duration_analyzed_s": round(
                len(silent) * window_ms / 1000.0, 3),
            "window_ms": window_ms, "threshold_db": threshold_db,
            "min_ms": min_ms, "dropouts": dropouts,
            "dropout_count": len(dropouts),
            "longest_dropout_s": max(
                (d["duration_s"] for d in dropouts), default=0.0)}


def _pq_nits(signal: float) -> float:
    """EOTF PQ (ST 2084) : signal normalisé 0-1 -> nits."""
    signal = min(max(signal, 0.0), 1.0)
    m1, m2 = 2610 / 16384, 2523 / 32
    c1, c2, c3 = 3424 / 4096, 2413 / 128, 2392 / 128
    num = max(signal ** (1 / m2) - c1, 0.0)
    den = c2 - c3 * signal ** (1 / m2)
    return 10000.0 * (num / den) ** (1 / m1) if den > 0 else 10000.0


def measure_hdr10(path: str | Path, *, sample_fps: float = 5.0,
                  max_seconds: float = 120.0) -> dict:
    """1166 : MaxCLL/MaxFALL mesurés sur le signal PQ échantillonné.

    Luma limitée normalisée -> EOTF PQ ; MaxCLL = max des YMAX,
    MaxFALL = max des YAVG (estimation échantillonnée déclarée).
    """
    src = Path(path)
    video = _stream(probe_media(src), "video")
    if video is None:
        raise RuntimeError("aucun flux vidéo")
    if video.get("color_transfer") != "smpte2084":
        raise RuntimeError(
            "mesure HDR10 : transfert PQ absent "
            f"({video.get('color_transfer')!r})")
    depth = _bit_depth(video)
    scale = 2 ** (depth - 8)
    lo, hi = 16 * scale, 235 * scale
    frames = _signalstats(src, sample_fps, max_seconds)

    def nits(value: float) -> float:
        return _pq_nits((value - lo) / (hi - lo))

    max_cll = max(nits(f["YMAX"]) for f in frames)
    max_fall = max(nits(f["YAVG"]) for f in frames)
    return {"max_cll": max(1, int(round(max_cll))),
            "max_fall": max(1, int(round(max_fall))),
            "frames_sampled": len(frames), "bit_depth": depth,
            "method_fr": "signalstats échantillonné (luma PQ -> "
                         "EOTF ST 2084) ; estimation, pas mesure "
                         "frame-accurate certifiée"}


def hdr10_metadata(path: str | Path) -> dict:
    """1166 : métadonnées HDR10 relues par ffprobe (side data)."""
    src = Path(path)
    proc = _run(["ffprobe", "-v", "error", "-protocol_whitelist",
                 "file", "-select_streams", "v:0", "-show_streams",
                 "-show_frames", "-read_intervals", "%+#1",
                 "-of", "json", str(src)], timeout=60)
    if proc.returncode != 0:
        raise RuntimeError("ffprobe HDR10 a échoué")
    data = json.loads(proc.stdout.decode("utf-8", "replace"))
    stream = (data.get("streams") or [{}])[0]
    side = []
    for frame in data.get("frames") or []:
        side.extend(frame.get("side_data_list") or [])
    mastering = next((s for s in side if s.get("side_data_type")
                      == "Mastering display metadata"), None)
    light = next((s for s in side if s.get("side_data_type")
                  == "Content light level metadata"), None)

    def frac(value: Any) -> Optional[float]:
        if isinstance(value, str) and "/" in value:
            num, den = value.split("/", 1)
            return round(int(num) / int(den), 6) if int(den) else None
        return value if isinstance(value, (int, float)) else None

    return {"feature_id": 1166,
            "codec": stream.get("codec_name"),
            "profile": stream.get("profile"),
            "pix_fmt": stream.get("pix_fmt"),
            "color_primaries": stream.get("color_primaries"),
            "color_transfer": stream.get("color_transfer"),
            "color_space": stream.get("color_space"),
            "color_range": stream.get("color_range"),
            "mastering_display": None if mastering is None else {
                "red_x": frac(mastering.get("red_x")),
                "red_y": frac(mastering.get("red_y")),
                "green_x": frac(mastering.get("green_x")),
                "green_y": frac(mastering.get("green_y")),
                "blue_x": frac(mastering.get("blue_x")),
                "blue_y": frac(mastering.get("blue_y")),
                "white_point_x": frac(mastering.get("white_point_x")),
                "white_point_y": frac(mastering.get("white_point_y")),
                "min_luminance_nits": frac(
                    mastering.get("min_luminance")),
                "max_luminance_nits": frac(
                    mastering.get("max_luminance"))},
            "content_light_level": None if light is None else {
                "max_cll": light.get("max_content"),
                "max_fall": light.get("max_average")},
            "present": bool(mastering and light)}


def delivery_qc_report(path: str | Path, *, standard_id: Optional[str],
                       loudness_lufs: Any = None,
                       true_peak_dbtp: Any = None,
                       checks: tuple = ("video_levels", "legal_color",
                                        "audio_dropouts", "hdr10")
                       ) -> dict:
    """Rapport QC livraison complet sur un fichier (lecture seule).

    Chaque mesure en échec est déclarée ``error_fr``, jamais
    remplacée par un verdict inventé.
    """
    src = Path(path)
    report: dict[str, Any] = {}
    if standard_id:
        report["standard"] = check_standard(
            standard_id, loudness_lufs=loudness_lufs,
            true_peak_dbtp=true_peak_dbtp)
        report["standard"]["feature_id"] = 1151
    runners = {"video_levels": video_levels,
               "legal_color": legal_color_ranges,
               "audio_dropouts": audio_dropouts,
               "hdr10": hdr10_metadata}
    for name in checks:
        try:
            report[name] = runners[name](src)
        except Exception as exc:  # mesure impossible déclarée
            report[name] = {"error_fr": str(exc)[:300]}
    if "hdr10" in checks and report["hdr10"].get("present"):
        try:
            report["hdr10"]["measured"] = measure_hdr10(src)
        except Exception as exc:
            report["hdr10"]["measured"] = {"error_fr": str(exc)[:300]}
    return report
