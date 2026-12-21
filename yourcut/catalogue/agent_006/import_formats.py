"""Agent 006 — import GIF/animations/RAW/séquences/SVG/PSD/Illustrator/XML.

Pure logique Python stdlib, aucun shell, aucun chemin libre : l'IA ne
manipule que des ``asset_id`` opaques déjà déposés/approuvés. Ce module
sonde un échantillon d'octets (fourni par le noyau, jamais par l'IA),
refuse les contenus dangereux (SVG script/références externes, XML
DOCTYPE/entités = XXE/billion-laughs, point 15 du skill
vibe-coding-security-audit : uploads vérifiés côté serveur) et construit
un plan d'import typé pour ``yourcut.asset_import`` / outils proposés.
Le décodage réel reste au moteur FilmCraft (GIF/APNG/WebP animés, DNG,
PSD, séquences, XML d'échange) ; SVG et Illustrator (.ai PDF) n'ont pas
encore de décodeur d'import : le plan les marque ``needs_decoder``.
"""
from __future__ import annotations

import re
import struct
import xml.etree.ElementTree as ET
from dataclasses import dataclass

_ASSET_ID_RE = re.compile(r"^asset_[A-Za-z0-9_-]{32,64}$")
_MAX_SAMPLE = 1 << 20
_MAX_DIM = 30000
_MAX_PIXELS = 256_000_000

FORMATS = ("gif", "animated", "raw_dng", "image_sequence", "svg",
           "psd", "illustrator", "xml")


class ImportFormatError(ValueError):
    """Refus générique typé, sans chemin ni contenu exposé."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Probe:
    format: str
    width: int | None = None
    height: int | None = None
    animated: bool = False
    needs_decoder: bool = False
    detail: str = ""


def _check_dims(w: int, h: int) -> None:
    if not (0 < w <= _MAX_DIM and 0 < h <= _MAX_DIM) or w * h > _MAX_PIXELS:
        raise ImportFormatError("dimensions_refusees")


def probe_gif(data: bytes) -> Probe:
    if len(data) < 13 or data[:6] not in (b"GIF87a", b"GIF89a"):
        raise ImportFormatError("gif_invalide")
    w, h = struct.unpack_from("<HH", data, 6)
    _check_dims(w, h)
    # Compte borné des descripteurs d'image (0x2C) hors extension trailer :
    # estimation d'animation, le moteur reste l'autorité de décodage.
    frames = data.count(b"\x21\xf9")  # Graphic Control Extension / frame
    return Probe("gif", w, h, animated=frames > 1,
                 detail=f"gce={frames}")


def probe_animated(data: bytes) -> Probe:
    """GIF animé, APNG (acTL) ou WebP animé (ANIM/ANMF)."""
    if data[:6] in (b"GIF87a", b"GIF89a"):
        p = probe_gif(data)
        return Probe("animated", p.width, p.height, animated=True,
                     detail="gif")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        if b"acTL" not in data:
            raise ImportFormatError("apng_sans_actl")
        w, h = struct.unpack_from(">II", data, 16)
        _check_dims(w, h)
        return Probe("animated", w, h, animated=True, detail="apng")
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        if b"ANIM" not in data and b"ANMF" not in data:
            raise ImportFormatError("webp_non_anime")
        return Probe("animated", animated=True, detail="webp")
    raise ImportFormatError("animation_inconnue")


def probe_raw_dng(data: bytes) -> Probe:
    """RAW : seul le DNG (TIFF) est codé dans FilmCraft ; CR2/NEF/ARW
    propriétaires ne sont pas promis (rejet explicite, pas de faux positif
    sur un TIFF quelconque sans marque DNG dans l'échantillon)."""
    if data[:4] not in (b"II*\x00", b"MM\x00*"):
        raise ImportFormatError("raw_non_dng")
    if b"DNG" not in data[:65536] and b"\xc6\x12" not in data[:65536] \
            and b"\x12\xc6" not in data[:65536]:  # tag DNGVersion 50706
        raise ImportFormatError("tiff_sans_marque_dng")
    return Probe("raw_dng", detail="dng")


def probe_svg(data: bytes) -> Probe:
    """SVG sûr seulement : pas de script, événement, href externe/data,
    foreignObject, entité. Aucun décodeur d'import actuel -> needs_decoder."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ImportFormatError("svg_non_utf8") from None
    low = text.lower()
    if "<svg" not in low:
        raise ImportFormatError("svg_absent")
    for bad in ("<script", "foreignobject", "<!entity", "javascript:",
                " onload", " onclick", " onerror"):
        if bad in low:
            raise ImportFormatError("svg_dangereux")
    for href in re.findall(r"(?:href|xlink:href)\s*=\s*\"([^\"]*)\"", low):
        if not href.startswith("#"):
            raise ImportFormatError("svg_reference_externe")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise ImportFormatError("svg_xml_invalide") from None
    if not root.tag.lower().endswith("svg"):
        raise ImportFormatError("svg_racine_invalide")
    return Probe("svg", needs_decoder=True, detail="rasterisation_a_creer")


def probe_psd(data: bytes) -> Probe:
    if len(data) < 26 or data[:4] != b"8BPS":
        raise ImportFormatError("psd_invalide")
    version = struct.unpack_from(">H", data, 4)[0]
    if version not in (1, 2):
        raise ImportFormatError("psd_version_refusee")
    h, w = struct.unpack_from(">II", data, 14)
    _check_dims(w, h)
    return Probe("psd", w, h, detail=f"version={version}")


def probe_illustrator(data: bytes) -> Probe:
    """ .ai moderne = PDF ; ancien .ai = PostScript EPS. Aucun décodeur
    d'import FilmCraft : needs_decoder, jamais d'exécution PostScript."""
    if data.startswith(b"%PDF-"):
        return Probe("illustrator", needs_decoder=True, detail="ai_pdf")
    if data.startswith(b"%!PS"):
        return Probe("illustrator", needs_decoder=True,
                     detail="ai_eps_sans_execution")
    raise ImportFormatError("illustrator_inconnu")


def probe_xml(data: bytes) -> Probe:
    """XML d'échange (FCP7 XML/FCPXML/OTIO-XML) : DOCTYPE/entités refusés
    (XXE), racine reconnue seulement."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImportFormatError("xml_non_utf8") from None
    low = text.lower()
    if "<!doctype" in low or "<!entity" in low:
        raise ImportFormatError("xml_doctype_refuse")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise ImportFormatError("xml_invalide") from None
    tag = root.tag.lower().rsplit("}", 1)[-1]
    if tag not in ("xmeml", "fcpxml", "otio", "mlt"):
        raise ImportFormatError("xml_racine_non_echange")
    return Probe("xml", detail=tag)


_PROBES = {"gif": probe_gif, "animated": probe_animated,
           "raw_dng": probe_raw_dng, "svg": probe_svg, "psd": probe_psd,
           "illustrator": probe_illustrator, "xml": probe_xml}


def group_image_sequence(names: list[str]) -> dict:
    """Regroupe des noms d'affichage numérotés (jamais des chemins) :
    préfixe/suffixe communs, trous signalés, doublons refusés."""
    if not names or len(names) > 100000:
        raise ImportFormatError("sequence_taille_refusee")
    parsed = []
    for name in names:
        if "/" in name or "\\" in name or "\x00" in name:
            raise ImportFormatError("sequence_nom_refuse")
        m = re.match(r"^(.*?)(\d+)(\.[A-Za-z0-9]{2,5})$", name)
        if not m:
            raise ImportFormatError("sequence_non_numerotee")
        parsed.append((m.group(1), int(m.group(2)), m.group(3).lower(),
                       len(m.group(2))))
    first = parsed[0]
    if any(p[0] != first[0] or p[2] != first[2] for p in parsed):
        raise ImportFormatError("sequence_heterogene")
    nums = sorted(p[1] for p in parsed)
    if len(set(nums)) != len(nums):
        raise ImportFormatError("sequence_doublon")
    missing = [n for n in range(nums[0], nums[-1] + 1) if n not in set(nums)]
    if len(missing) > 10000:
        raise ImportFormatError("sequence_trous_excessifs")
    return {"prefix": first[0], "extension": first[2].lstrip("."),
            "start": nums[0], "end": nums[-1], "count": len(nums),
            "missing": missing, "padding": first[3]}


def build_import_plan(*, asset_id: str, declared_format: str,
                      sample: bytes, fps_num: int = 25, fps_den: int = 1,
                      sequence_names: list[str] | None = None) -> dict:
    """Plan typé approuvable. asset_id seul, aucun chemin/shell/URL."""
    if not _ASSET_ID_RE.match(asset_id or ""):
        raise ImportFormatError("asset_id_invalide")
    if declared_format not in FORMATS:
        raise ImportFormatError("format_non_declare")
    if not (1 <= fps_num <= 240000 and 1 <= fps_den <= 1001):
        raise ImportFormatError("fps_refuse")
    if declared_format == "image_sequence":
        if not sequence_names:
            raise ImportFormatError("sequence_sans_noms")
        seq = group_image_sequence(sequence_names)
        return {"tool": "yourcut.media_import_image_sequence",
                "approval": "enhanced", "engine": "filmcraft",
                "asset_id": asset_id, "format": declared_format,
                "fps": {"num": fps_num, "den": fps_den},
                "sequence": seq, "needs_decoder": False}
    if not sample or len(sample) > _MAX_SAMPLE:
        raise ImportFormatError("echantillon_refuse")
    probe = _PROBES[declared_format](sample)
    tool = {"xml": "yourcut.interchange_import"}.get(
        declared_format, "yourcut.asset_import")
    return {"tool": tool, "approval": "enhanced",
            "engine": "filmcraft" if not probe.needs_decoder else "a_creer",
            "asset_id": asset_id, "format": probe.format,
            "width": probe.width, "height": probe.height,
            "animated": probe.animated,
            "needs_decoder": probe.needs_decoder, "detail": probe.detail}
