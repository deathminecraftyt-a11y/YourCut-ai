"""Prototype pur — transport d'aperçu avant/après IA, gate fail-closed.

Distinct du contrat (``preview_contract_sim``, descripteur + gate) : ici la
couche *transport* des octets eux-mêmes, en logique pure :

- aucune image inventée : un manifeste ne naît que d'octets réels fournis
  par l'appelant. ``None``/vide/texte/placeholder = refus typé
  ``image_absent`` ; il n'existe aucun chemin de code qui fabrique une
  image de remplacement, un dégradé ou un « aperçu indisponible » ;
- inspection des octets avant toute référence : signature magique en
  liste fermée (PNG/JPEG/WebP, pas de SVG/GIF), dimensions lues dans
  l'en-tête réel (IHDR / SOF / VP8*), intégrité structurelle bornée
  (CRC des chunks PNG, RIFF cohérent, EOI JPEG), bornes octets
  (≤ 2 Mio), côtés (1..1920), pixels (≤ 1920×1080), grand côté ≥ 320 px
  (en dessous, rien à juger). Les dimensions déclarées par l'appelant ne
  sont jamais crues : elles sont relues dans les octets ;
- références adressées par contenu : ``asset_id = pv_<sha256(octets)>``,
  plus un plan de chunks adressés par contenu (256 Kio, sha256 par
  chunk) pour transporter/vérifier/réassembler sans chemin, URL ni
  base64 dans le manifeste ;
- paire avant/après cohérente (même format, même résolution, octets
  différents — paire identique = ``preview_unchanged``), liée au
  ``plan_hash``, au timecode et à l'expiration par ``manifest_hash``
  (JSON canonique à domaine séparé, re-dérivé à chaque lecture,
  y compris pour un objet forgé sans ``__init__``) ;
- expiration : TTL 1..900 s, refus à la borne ``now >= expires_at``,
  skew futur borné à 60 s, horloge injectée monotone côté gate ;
- gate d'approbation : approuver exige une *déclaration de livraison*
  enregistrée pour la session, et cette déclaration exige de
  re-présenter les octets exacts avant **et** après correspondant aux
  références du manifeste. Un hash copié depuis le manifeste texte, une
  référence sans octets, ou une livraison déclarée pour une autre
  session ne suffisent pas. Livraison consommée à l'approbation,
  anti-rejeu (``approval_id`` et manifeste), saturation fail-closed.

Aucune E/S, aucun rendu, aucune horloge implicite : le temps (secondes
epoch entières) est injecté. Non câblé : ni rendu Craft, ni transport
MCP, ni persistance — voir ``docs/catalogue/preview-transport-sim.md``.
La déclaration prouve que le transport détenait les octets réels
correspondant aux références au moment de déclarer ; elle ne prouve ni
l'émission vers un client, ni que le modèle a vu les pixels : seul le
code transport réel, après émission effective des blocs image, doit
appeler ``declare_delivery``.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import struct
import threading
import zlib
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Tuple

__all__ = [
    "ALLOWED_FORMATS",
    "ALLOWED_FPS",
    "CHUNK_BYTES",
    "MAX_CHUNKS_PER_IMAGE",
    "MAX_IMAGE_BYTES",
    "MAX_IMAGE_DIMENSION",
    "MAX_IMAGE_PIXELS",
    "MAX_SKEW_SECONDS",
    "MAX_TTL_SECONDS",
    "MIN_LONG_SIDE",
    "TRANSPORT_VERSION",
    "ApprovalReceipt",
    "ChunkSpec",
    "DeliveryReceipt",
    "ImageRef",
    "PreviewManifest",
    "PreviewTransportGate",
    "TransportRefusal",
    "build_manifest",
    "chunk_plan",
    "inspect_image",
    "manifest_from_dict",
    "manifest_to_dict",
    "reassemble_image",
    "split_image",
    "validate_manifest",
    "verify_chunk",
]

TRANSPORT_VERSION = "yourcut.preview-transport-sim/1"
ALLOWED_FORMATS = ("image/png", "image/jpeg", "image/webp")
ALLOWED_FPS = (
    (24000, 1001),
    (24, 1),
    (25, 1),
    (30000, 1001),
    (30, 1),
    (50, 1),
    (60000, 1001),
    (60, 1),
)
MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_IMAGE_DIMENSION = 1920
MAX_IMAGE_PIXELS = 1920 * 1080
MIN_LONG_SIDE = 320
MAX_TTL_SECONDS = 900
MAX_SKEW_SECONDS = 60
CHUNK_BYTES = 256 * 1024
MAX_CHUNKS_PER_IMAGE = (MAX_IMAGE_BYTES + CHUNK_BYTES - 1) // CHUNK_BYTES
_MAX_PNG_CHUNKS = 1024
_MAX_JPEG_SEGMENTS = 512
_MAX_WEBP_CHUNKS = 256
_DEFAULT_MAX_TRACKED = 4096

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_PLAN_HASH = re.compile(r"^sha256:[0-9a-f]{64}$")
_MANIFEST_HASH = re.compile(r"^sha256:[0-9a-f]{64}$")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_FORBIDDEN_KEYS = frozenset(
    {
        "path", "url", "uri", "data", "base64", "bytes", "file", "filename",
        "placeholder", "thumbnail_url", "src", "href",
    }
)


class TransportRefusal(ValueError):
    """Refus typé du transport/gate : ``code`` stable, aucun effet de bord."""

    def __init__(self, code: str, message: str = "") -> None:
        self.code = code
        super().__init__(message or code)


def _refuse(code: str, message: str = "") -> TransportRefusal:
    return TransportRefusal(code, message)


def _require_int(value: Any, code: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _refuse(code, f"entier requis, reçu {type(value).__name__}")
    return value


def _require_id(value: Any, code: str) -> str:
    if not isinstance(value, str) or len(value) > 128 or not _ID.match(value):
        raise _refuse(code, "identifiant borné [A-Za-z0-9._-] requis")
    return value


def _check_dimensions(width: int, height: int) -> None:
    if not (1 <= width <= MAX_IMAGE_DIMENSION and 1 <= height <= MAX_IMAGE_DIMENSION):
        raise _refuse("dimension_out_of_bounds", f"{width}x{height}")
    if width * height > MAX_IMAGE_PIXELS:
        raise _refuse("dimension_out_of_bounds", f"trop de pixels {width}x{height}")
    if max(width, height) < MIN_LONG_SIDE:
        raise _refuse("image_too_small_to_judge", f"{width}x{height}")


# --------------------------------------------------------------------------
# Inspection des octets réels (aucune dimension déclarée n'est crue)
# --------------------------------------------------------------------------

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _inspect_png(data: bytes) -> Tuple[int, int]:
    if len(data) < 8 + 8 + 13 + 4 + 12:
        raise _refuse("image_truncated", "PNG trop court")
    offset = 8
    width = height = 0
    seen_idat = False
    seen_iend = False
    chunks = 0
    while offset < len(data):
        chunks += 1
        if chunks > _MAX_PNG_CHUNKS:
            raise _refuse("image_malformed", "trop de chunks PNG")
        if offset + 8 > len(data):
            raise _refuse("image_truncated", "en-tête de chunk PNG tronqué")
        (length,) = struct.unpack_from(">I", data, offset)
        chunk_type = data[offset + 4 : offset + 8]
        end = offset + 8 + length + 4
        if length > MAX_IMAGE_BYTES or end > len(data):
            raise _refuse("image_truncated", "chunk PNG hors bornes")
        payload = data[offset + 8 : offset + 8 + length]
        (crc,) = struct.unpack_from(">I", data, offset + 8 + length)
        if zlib.crc32(chunk_type + payload) & 0xFFFFFFFF != crc:
            raise _refuse("image_malformed", "CRC PNG invalide")
        if chunks == 1:
            if chunk_type != b"IHDR" or length != 13:
                raise _refuse("image_malformed", "premier chunk PNG != IHDR")
            width, height = struct.unpack_from(">II", payload, 0)
        elif chunk_type == b"IHDR":
            raise _refuse("image_malformed", "IHDR PNG en double")
        elif chunk_type == b"IDAT":
            seen_idat = True
        elif chunk_type == b"IEND":
            if length != 0 or end != len(data):
                raise _refuse("image_malformed", "IEND PNG mal placé")
            seen_iend = True
        offset = end
    if not seen_idat or not seen_iend:
        raise _refuse("image_malformed", "PNG sans IDAT/IEND")
    return width, height


_JPEG_SOF = frozenset({0xC0, 0xC1, 0xC2})
_JPEG_STANDALONE = frozenset({0x01, 0xD8}) | frozenset(range(0xD0, 0xD8))


def _inspect_jpeg(data: bytes) -> Tuple[int, int]:
    if len(data) < 4 or data[-2:] != b"\xff\xd9":
        raise _refuse("image_truncated", "JPEG sans EOI final")
    offset = 2
    width = height = 0
    seen_sof = False
    seen_sos = False
    segments = 0
    while offset < len(data) - 2:
        segments += 1
        if segments > _MAX_JPEG_SEGMENTS:
            raise _refuse("image_malformed", "trop de segments JPEG")
        if data[offset] != 0xFF:
            raise _refuse("image_malformed", "marqueur JPEG attendu")
        marker = data[offset + 1]
        while marker == 0xFF:  # octets de bourrage
            offset += 1
            if offset + 1 >= len(data):
                raise _refuse("image_truncated", "JPEG tronqué")
            marker = data[offset + 1]
        if marker == 0x00 or marker == 0xD9:
            raise _refuse("image_malformed", "marqueur JPEG inattendu")
        if marker in _JPEG_STANDALONE:
            offset += 2
            continue
        if offset + 4 > len(data):
            raise _refuse("image_truncated", "segment JPEG tronqué")
        (length,) = struct.unpack_from(">H", data, offset + 2)
        if length < 2 or offset + 2 + length > len(data):
            raise _refuse("image_truncated", "segment JPEG hors bornes")
        payload = data[offset + 4 : offset + 2 + length]
        if marker in _JPEG_SOF:
            if seen_sof or length < 8:
                raise _refuse("image_malformed", "SOF JPEG invalide/en double")
            height, width = struct.unpack_from(">HH", payload, 1)
            seen_sof = True
        elif marker == 0xDA:  # SOS : données entropiques jusqu'à l'EOI final
            if not seen_sof:
                raise _refuse("image_malformed", "SOS JPEG avant SOF")
            seen_sos = True
            break
        offset += 2 + length
    if not seen_sof or not seen_sos:
        raise _refuse("image_malformed", "JPEG sans SOF/SOS")
    return width, height


def _inspect_webp(data: bytes) -> Tuple[int, int]:
    if len(data) < 20:
        raise _refuse("image_truncated", "WebP trop court")
    (riff_size,) = struct.unpack_from("<I", data, 4)
    if riff_size != len(data) - 8:
        raise _refuse("image_malformed", "taille RIFF WebP incohérente")
    offset = 12
    width = height = 0
    canvas = None
    seen_image = False
    chunks = 0
    while offset < len(data):
        chunks += 1
        if chunks > _MAX_WEBP_CHUNKS:
            raise _refuse("image_malformed", "trop de chunks WebP")
        if offset + 8 > len(data):
            raise _refuse("image_truncated", "chunk WebP tronqué")
        fourcc = data[offset : offset + 4]
        (length,) = struct.unpack_from("<I", data, offset + 4)
        end = offset + 8 + length + (length & 1)
        if end > len(data):
            raise _refuse("image_truncated", "chunk WebP hors bornes")
        payload = data[offset + 8 : offset + 8 + length]
        if chunks == 1 and fourcc == b"VP8X":
            if length != 10:
                raise _refuse("image_malformed", "VP8X invalide")
            # Canvas seul : pas une image. Un chunk VP8/VP8L reste exigé.
            canvas = (
                int.from_bytes(payload[4:7], "little") + 1,
                int.from_bytes(payload[7:10], "little") + 1,
            )
        elif fourcc == b"VP8L":
            if length < 5 or payload[0] != 0x2F:
                raise _refuse("image_malformed", "VP8L invalide")
            bits = int.from_bytes(payload[1:5], "little")
            w, h = (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            if seen_image or (canvas is not None and (w, h) != canvas):
                raise _refuse("image_malformed", "VP8L en double ou != canvas")
            width, height, seen_image = w, h, True
        elif fourcc == b"VP8 ":
            if length < 10 or payload[3:6] != b"\x9d\x01\x2a":
                raise _refuse("image_malformed", "VP8 invalide")
            w = struct.unpack_from("<H", payload, 6)[0] & 0x3FFF
            h = struct.unpack_from("<H", payload, 8)[0] & 0x3FFF
            if seen_image or (canvas is not None and (w, h) != canvas):
                raise _refuse("image_malformed", "VP8 en double ou != canvas")
            width, height, seen_image = w, h, True
        offset = end
    if not seen_image:
        raise _refuse("image_malformed", "WebP sans chunk image")
    return width, height


def _chunk_hashes(data: bytes) -> Tuple[str, ...]:
    return tuple(
        hashlib.sha256(data[i : i + CHUNK_BYTES]).hexdigest()
        for i in range(0, len(data), CHUNK_BYTES)
    )


@dataclass(frozen=True)
class ImageRef:
    """Référence adressée par contenu, née uniquement d'octets inspectés."""

    asset_id: str
    sha256: str
    format: str
    width: int
    height: int
    size_bytes: int
    chunk_hashes: Tuple[str, ...]

    def __post_init__(self) -> None:
        _validate_ref_fields(
            self.asset_id, self.sha256, self.format, self.width,
            self.height, self.size_bytes, self.chunk_hashes,
        )


def _validate_ref_fields(
    asset_id: Any, sha256: Any, fmt: Any, width: Any, height: Any,
    size_bytes: Any, chunk_hashes: Any,
) -> None:
    if not isinstance(sha256, str) or len(sha256) != 64 or not _HEX64.match(sha256):
        raise _refuse("invalid_reference", "sha256 hex requis")
    if asset_id != f"pv_{sha256}":
        raise _refuse("invalid_reference", "asset_id non adressé par contenu")
    if fmt not in ALLOWED_FORMATS:
        raise _refuse("unsupported_format", repr(fmt))
    width = _require_int(width, "invalid_reference")
    height = _require_int(height, "invalid_reference")
    _check_dimensions(width, height)
    size_bytes = _require_int(size_bytes, "invalid_reference")
    if not (1 <= size_bytes <= MAX_IMAGE_BYTES):
        raise _refuse("image_too_large", f"{size_bytes} octets")
    expected_chunks = (size_bytes + CHUNK_BYTES - 1) // CHUNK_BYTES
    if (
        not isinstance(chunk_hashes, tuple)
        or len(chunk_hashes) != expected_chunks
        or len(chunk_hashes) > MAX_CHUNKS_PER_IMAGE
        or any(not isinstance(h, str) or not _HEX64.match(h) for h in chunk_hashes)
    ):
        raise _refuse("invalid_reference", "plan de chunks incohérent")


def _validate_ref(ref: Any) -> ImageRef:
    if not isinstance(ref, ImageRef):
        raise _refuse("invalid_reference", "ImageRef requis")
    # Re-validation explicite : un objet forgé (object.__new__) contourne
    # __post_init__, pas ce contrôle.
    _validate_ref_fields(
        ref.asset_id, ref.sha256, ref.format, ref.width, ref.height,
        ref.size_bytes, ref.chunk_hashes,
    )
    return ref


def inspect_image(data: Any) -> ImageRef:
    """Inspecte des octets réels et renvoie leur référence de contenu.

    Aucune image n'est inventée : absence, type non-octets, format hors
    liste fermée, troncature ou dépassement de bornes = refus typé.
    """
    if data is None or (isinstance(data, (bytes, bytearray, memoryview)) and len(data) == 0):
        raise _refuse("image_absent", "aucun octet d'image fourni")
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise _refuse("image_absent", f"octets requis, reçu {type(data).__name__}")
    raw = bytes(data)
    if len(raw) > MAX_IMAGE_BYTES:
        raise _refuse("image_too_large", f"{len(raw)} > {MAX_IMAGE_BYTES}")
    if raw.startswith(_PNG_SIGNATURE):
        fmt, (width, height) = "image/png", _inspect_png(raw)
    elif raw.startswith(b"\xff\xd8"):
        fmt, (width, height) = "image/jpeg", _inspect_jpeg(raw)
    elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        fmt, (width, height) = "image/webp", _inspect_webp(raw)
    else:
        raise _refuse("unsupported_format", "signature hors PNG/JPEG/WebP")
    _check_dimensions(width, height)
    digest = hashlib.sha256(raw).hexdigest()
    return ImageRef(
        asset_id=f"pv_{digest}",
        sha256=digest,
        format=fmt,
        width=width,
        height=height,
        size_bytes=len(raw),
        chunk_hashes=_chunk_hashes(raw),
    )


# --------------------------------------------------------------------------
# Plan de chunks adressés par contenu
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class ChunkSpec:
    index: int
    offset: int
    length: int
    sha256: str


def chunk_plan(ref: ImageRef) -> Tuple[ChunkSpec, ...]:
    _validate_ref(ref)
    specs = []
    for index, digest in enumerate(ref.chunk_hashes):
        offset = index * CHUNK_BYTES
        specs.append(
            ChunkSpec(index, offset, min(CHUNK_BYTES, ref.size_bytes - offset), digest)
        )
    return tuple(specs)


def split_image(data: Any) -> Tuple[bytes, ...]:
    """Découpe des octets inspectés selon le plan de chunks borné."""
    inspect_image(data)  # bornes + format avant tout découpage
    raw = bytes(data)
    return tuple(raw[i : i + CHUNK_BYTES] for i in range(0, len(raw), CHUNK_BYTES))


def verify_chunk(ref: ImageRef, index: Any, data: Any) -> bool:
    specs = chunk_plan(ref)
    index = _require_int(index, "invalid_chunk")
    if not (0 <= index < len(specs)):
        raise _refuse("invalid_chunk", f"index {index} hors plan")
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise _refuse("invalid_chunk", "octets de chunk requis")
    raw = bytes(data)
    spec = specs[index]
    if len(raw) != spec.length:
        raise _refuse("chunk_size_mismatch", f"{len(raw)} != {spec.length}")
    if not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), spec.sha256):
        raise _refuse("chunk_hash_mismatch", f"chunk {index}")
    return True


def reassemble_image(ref: ImageRef, chunks: Any) -> bytes:
    """Réassemble exactement les chunks du plan ; rien de plus, rien de moins."""
    specs = chunk_plan(ref)
    if not isinstance(chunks, Mapping) or len(chunks) != len(specs):
        raise _refuse("chunk_set_mismatch", "mapping index -> octets exact requis")
    keys = set()
    for key in chunks:
        keys.add(_require_int(key, "invalid_chunk"))
    if keys != {spec.index for spec in specs}:
        raise _refuse("chunk_set_mismatch", "chunks manquants ou en trop")
    parts = []
    for spec in specs:
        verify_chunk(ref, spec.index, chunks[spec.index])
        parts.append(bytes(chunks[spec.index]))
    raw = b"".join(parts)
    if len(raw) != ref.size_bytes or not hmac.compare_digest(
        hashlib.sha256(raw).hexdigest(), ref.sha256
    ):
        raise _refuse("chunk_hash_mismatch", "image réassemblée != référence")
    if inspect_image(raw) != ref:
        raise _refuse("chunk_hash_mismatch", "image réassemblée != référence")
    return raw


# --------------------------------------------------------------------------
# Manifeste avant/après
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class PreviewManifest:
    version: str
    plan_hash: str
    timecode_ticks: int
    fps_num: int
    fps_den: int
    before: ImageRef
    after: ImageRef
    created_at: int
    expires_at: int
    manifest_hash: str


def _manifest_digest(
    plan_hash: str, timecode_ticks: int, fps_num: int, fps_den: int,
    before: ImageRef, after: ImageRef, created_at: int, expires_at: int,
) -> str:
    def ref_dict(ref: ImageRef) -> dict:
        return {
            "asset_id": ref.asset_id,
            "sha256": ref.sha256,
            "format": ref.format,
            "width": ref.width,
            "height": ref.height,
            "size_bytes": ref.size_bytes,
            "chunk_hashes": list(ref.chunk_hashes),
        }

    payload = {
        "domain": TRANSPORT_VERSION,
        "plan_hash": plan_hash,
        "timecode_ticks": timecode_ticks,
        "fps": [fps_num, fps_den],
        "before": ref_dict(before),
        "after": ref_dict(after),
        "created_at": created_at,
        "expires_at": expires_at,
    }
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


def _validate_pair(before: ImageRef, after: ImageRef) -> None:
    if before.sha256 == after.sha256:
        raise _refuse("preview_unchanged", "avant == après : rien à juger")
    if before.format != after.format:
        raise _refuse("preview_pair_mismatch", "formats avant/après différents")
    if (before.width, before.height) != (after.width, after.height):
        raise _refuse("preview_pair_mismatch", "résolutions avant/après différentes")


def _validate_manifest_fields(
    version: Any, plan_hash: Any, timecode_ticks: Any, fps_num: Any,
    fps_den: Any, before: Any, after: Any, created_at: Any,
    expires_at: Any, manifest_hash: Any,
) -> None:
    if version != TRANSPORT_VERSION:
        raise _refuse("invalid_manifest", "version inconnue")
    if not isinstance(plan_hash, str) or len(plan_hash) != 71 or not _PLAN_HASH.match(plan_hash):
        raise _refuse("invalid_manifest", "plan_hash sha256: requis")
    timecode_ticks = _require_int(timecode_ticks, "invalid_manifest")
    if timecode_ticks < 0:
        raise _refuse("invalid_manifest", "timecode_ticks négatif")
    fps_num = _require_int(fps_num, "invalid_manifest")
    fps_den = _require_int(fps_den, "invalid_manifest")
    if (fps_num, fps_den) not in ALLOWED_FPS:
        raise _refuse("invalid_manifest", "fps hors liste fermée")
    _validate_ref(before)
    _validate_ref(after)
    _validate_pair(before, after)
    created_at = _require_int(created_at, "invalid_manifest")
    expires_at = _require_int(expires_at, "invalid_manifest")
    if created_at < 0 or not (1 <= expires_at - created_at <= MAX_TTL_SECONDS):
        raise _refuse("invalid_manifest", "fenêtre d'expiration hors bornes")
    if not isinstance(manifest_hash, str) or len(manifest_hash) != 71 or not _MANIFEST_HASH.match(manifest_hash):
        raise _refuse("invalid_manifest", "manifest_hash sha256: requis")
    expected = _manifest_digest(
        plan_hash, timecode_ticks, fps_num, fps_den, before, after,
        created_at, expires_at,
    )
    if not hmac.compare_digest(manifest_hash, expected):
        raise _refuse("manifest_hash_mismatch", "manifeste altéré")


def validate_manifest(manifest: Any) -> PreviewManifest:
    """Re-valide un manifeste, y compris forgé sans ``__init__``."""
    if not isinstance(manifest, PreviewManifest):
        raise _refuse("preview_absent", "aucun manifeste d'aperçu")
    _validate_manifest_fields(
        manifest.version, manifest.plan_hash, manifest.timecode_ticks,
        manifest.fps_num, manifest.fps_den, manifest.before, manifest.after,
        manifest.created_at, manifest.expires_at, manifest.manifest_hash,
    )
    return manifest


def build_manifest(
    before_bytes: Any,
    after_bytes: Any,
    *,
    plan_hash: Any,
    timecode_ticks: Any,
    fps: Any,
    created_at: Any,
    ttl_seconds: Any,
) -> PreviewManifest:
    """Construit le manifeste uniquement à partir d'octets réels inspectés."""
    before = inspect_image(before_bytes)
    after = inspect_image(after_bytes)
    _validate_pair(before, after)
    if not isinstance(plan_hash, str) or len(plan_hash) != 71 or not _PLAN_HASH.match(plan_hash):
        raise _refuse("invalid_manifest", "plan_hash sha256: requis")
    timecode_ticks = _require_int(timecode_ticks, "invalid_manifest")
    if timecode_ticks < 0:
        raise _refuse("invalid_manifest", "timecode_ticks négatif")
    if (
        not isinstance(fps, (tuple, list))
        or len(fps) != 2
        or any(isinstance(v, bool) or not isinstance(v, int) for v in fps)
        or (fps[0], fps[1]) not in ALLOWED_FPS
    ):
        raise _refuse("invalid_manifest", "fps hors liste fermée")
    created_at = _require_int(created_at, "invalid_manifest")
    ttl_seconds = _require_int(ttl_seconds, "invalid_manifest")
    if created_at < 0 or not (1 <= ttl_seconds <= MAX_TTL_SECONDS):
        raise _refuse("invalid_manifest", "created_at/TTL hors bornes")
    expires_at = created_at + ttl_seconds
    digest = _manifest_digest(
        plan_hash, timecode_ticks, fps[0], fps[1], before, after,
        created_at, expires_at,
    )
    return PreviewManifest(
        version=TRANSPORT_VERSION,
        plan_hash=plan_hash,
        timecode_ticks=timecode_ticks,
        fps_num=fps[0],
        fps_den=fps[1],
        before=before,
        after=after,
        created_at=created_at,
        expires_at=expires_at,
        manifest_hash=digest,
    )


_MANIFEST_KEYS = frozenset(
    {
        "version", "plan_hash", "timecode_ticks", "fps_num", "fps_den",
        "before", "after", "created_at", "expires_at", "manifest_hash",
    }
)
_REF_KEYS = frozenset(
    {"asset_id", "sha256", "format", "width", "height", "size_bytes", "chunk_hashes"}
)


def manifest_to_dict(manifest: PreviewManifest) -> dict:
    """Descripteur texte : références seulement, aucun octet/chemin/URL."""
    validate_manifest(manifest)

    def ref_dict(ref: ImageRef) -> dict:
        return {
            "asset_id": ref.asset_id,
            "sha256": ref.sha256,
            "format": ref.format,
            "width": ref.width,
            "height": ref.height,
            "size_bytes": ref.size_bytes,
            "chunk_hashes": list(ref.chunk_hashes),
        }

    return {
        "version": manifest.version,
        "plan_hash": manifest.plan_hash,
        "timecode_ticks": manifest.timecode_ticks,
        "fps_num": manifest.fps_num,
        "fps_den": manifest.fps_den,
        "before": ref_dict(manifest.before),
        "after": ref_dict(manifest.after),
        "created_at": manifest.created_at,
        "expires_at": manifest.expires_at,
        "manifest_hash": manifest.manifest_hash,
    }


def _ref_from_dict(value: Any) -> ImageRef:
    if not isinstance(value, Mapping):
        raise _refuse("invalid_manifest", "référence objet requise")
    keys = set(value.keys())
    if keys & _FORBIDDEN_KEYS:
        raise _refuse("free_path_forbidden", "chemin/URL/octets interdits")
    if keys != _REF_KEYS:
        raise _refuse("invalid_manifest", "clés de référence exactes requises")
    chunk_hashes = value["chunk_hashes"]
    if not isinstance(chunk_hashes, (list, tuple)) or len(chunk_hashes) > MAX_CHUNKS_PER_IMAGE:
        raise _refuse("invalid_manifest", "chunk_hashes bornés requis")
    return ImageRef(
        asset_id=value["asset_id"],
        sha256=value["sha256"],
        format=value["format"],
        width=value["width"],
        height=value["height"],
        size_bytes=value["size_bytes"],
        chunk_hashes=tuple(chunk_hashes),
    )


def manifest_from_dict(value: Any) -> PreviewManifest:
    """Lecture non fiable stricte. Ne prouve ni image, ni livraison."""
    if not isinstance(value, Mapping):
        raise _refuse("preview_absent", "manifeste objet requis")
    keys = set(value.keys())
    if keys & _FORBIDDEN_KEYS:
        raise _refuse("free_path_forbidden", "chemin/URL/octets interdits")
    if keys != _MANIFEST_KEYS:
        raise _refuse("invalid_manifest", "clés de manifeste exactes requises")
    manifest = PreviewManifest(
        version=value["version"],
        plan_hash=value["plan_hash"],
        timecode_ticks=value["timecode_ticks"],
        fps_num=value["fps_num"],
        fps_den=value["fps_den"],
        before=_ref_from_dict(value["before"]),
        after=_ref_from_dict(value["after"]),
        created_at=value["created_at"],
        expires_at=value["expires_at"],
        manifest_hash=value["manifest_hash"],
    )
    return validate_manifest(manifest)


# --------------------------------------------------------------------------
# Gate : approbation seulement si livraison déclarée (octets re-présentés)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class DeliveryReceipt:
    session_id: str
    manifest_hash: str
    before_asset_id: str
    after_asset_id: str
    declared_at: int
    expires_at: int


@dataclass(frozen=True)
class ApprovalReceipt:
    approval_id: str
    session_id: str
    plan_hash: str
    manifest_hash: str
    before_asset_id: str
    after_asset_id: str
    timecode_ticks: int
    approved_at: int


class PreviewTransportGate:
    """État en mémoire, verrouillé, fail-closed. Temps injecté monotone."""

    def __init__(self, max_tracked: int = _DEFAULT_MAX_TRACKED) -> None:
        max_tracked = _require_int(max_tracked, "invalid_gate")
        if max_tracked < 1:
            raise _refuse("invalid_gate", "max_tracked >= 1 requis")
        self._max_tracked = max_tracked
        self._lock = threading.Lock()
        self._deliveries: dict = {}
        self._used_approvals: dict = {}  # approval_id -> expires_at
        self._used_manifests: dict = {}  # manifest_hash -> expires_at
        self._last_now: Optional[int] = None

    def _check_clock(self, now: Any) -> int:
        now = _require_int(now, "invalid_clock")
        if now < 0:
            raise _refuse("invalid_clock", "now négatif")
        if self._last_now is not None and now < self._last_now:
            raise _refuse("clock_regression", "horloge injectée non monotone")
        self._last_now = now
        return now

    def _prune(self, now: int) -> None:
        # Sûr uniquement parce que l'horloge est monotone et qu'un
        # manifeste expiré est refusé avant tout contrôle d'anti-rejeu :
        # purger à expiration ne rouvre aucun rejeu.
        self._deliveries = {
            k: v for k, v in self._deliveries.items() if v.expires_at > now
        }
        self._used_approvals = {
            k: v for k, v in self._used_approvals.items() if v > now
        }
        self._used_manifests = {
            k: v for k, v in self._used_manifests.items() if v > now
        }

    def _tracked(self) -> int:
        return (
            len(self._deliveries)
            + len(self._used_approvals)
            + len(self._used_manifests)
        )

    @staticmethod
    def _check_window(manifest: PreviewManifest, now: int) -> None:
        if manifest.created_at > now + MAX_SKEW_SECONDS:
            raise _refuse("preview_not_yet_valid", "manifeste daté dans le futur")
        if now >= manifest.expires_at:
            raise _refuse("preview_expired", "aperçu expiré")

    def declare_delivery(
        self,
        session_id: Any,
        manifest: Any,
        *,
        before_bytes: Any,
        after_bytes: Any,
        now: Any,
    ) -> DeliveryReceipt:
        """Enregistre la livraison déclarée par le transport pour une session.

        Exige de re-présenter les octets exacts avant et après : une
        référence, un hash ou un manifeste texte ne suffisent pas, et
        aucune image n'est inventée pour combler un côté manquant.
        À n'appeler par le transport réel qu'après émission effective
        des blocs image vers la session (non câblé ici).
        """
        with self._lock:
            now = self._check_clock(now)
            session_id = _require_id(session_id, "invalid_session")
            manifest = validate_manifest(manifest)
            self._check_window(manifest, now)
            self._prune(now)
            if manifest.manifest_hash in self._used_manifests:
                raise _refuse("approval_replayed", "aperçu déjà approuvé")
            key = (session_id, manifest.manifest_hash)
            if key in self._deliveries:
                raise _refuse("delivery_replayed", "livraison déjà déclarée")
            if self._tracked() >= self._max_tracked:
                raise _refuse("gate_saturated", "registre plein : fermé")
            for label, raw, ref in (
                ("before", before_bytes, manifest.before),
                ("after", after_bytes, manifest.after),
            ):
                try:
                    seen = inspect_image(raw)
                except TransportRefusal as exc:
                    if exc.code == "image_absent":
                        raise _refuse(
                            "image_absent", f"image {label} livrée absente"
                        ) from exc
                    raise
                if seen != ref:
                    raise _refuse(
                        "delivered_image_mismatch",
                        f"octets {label} != référence du manifeste",
                    )
            receipt = DeliveryReceipt(
                session_id=session_id,
                manifest_hash=manifest.manifest_hash,
                before_asset_id=manifest.before.asset_id,
                after_asset_id=manifest.after.asset_id,
                declared_at=now,
                expires_at=manifest.expires_at,
            )
            self._deliveries[key] = receipt
            return receipt

    def authorize_approval(
        self,
        session_id: Any,
        manifest: Any,
        *,
        approval_id: Any,
        seen_manifest_hash: Any,
        now: Any,
    ) -> ApprovalReceipt:
        """Autorise l'approbation ssi livraison déclarée, non expirée, unique."""
        with self._lock:
            now = self._check_clock(now)
            session_id = _require_id(session_id, "invalid_session")
            approval_id = _require_id(approval_id, "invalid_approval")
            manifest = validate_manifest(manifest)
            self._check_window(manifest, now)
            if seen_manifest_hash != manifest.manifest_hash:
                raise _refuse(
                    "manifest_hash_mismatch", "hash vu absent ou divergent"
                )
            self._prune(now)
            if approval_id in self._used_approvals:
                raise _refuse("approval_replayed", "approval_id déjà consommé")
            if manifest.manifest_hash in self._used_manifests:
                raise _refuse("approval_replayed", "aperçu déjà approuvé")
            key = (session_id, manifest.manifest_hash)
            delivery = self._deliveries.get(key)
            if delivery is None:
                raise _refuse(
                    "delivery_not_declared",
                    "aucune image livrée déclarée pour cette session",
                )
            if now < delivery.declared_at:
                raise _refuse("preview_not_yet_valid", "avant la livraison")
            # Consommation atomique sous verrou : usage unique.
            del self._deliveries[key]
            self._used_approvals[approval_id] = manifest.expires_at
            self._used_manifests[manifest.manifest_hash] = manifest.expires_at
            return ApprovalReceipt(
                approval_id=approval_id,
                session_id=session_id,
                plan_hash=manifest.plan_hash,
                manifest_hash=manifest.manifest_hash,
                before_asset_id=manifest.before.asset_id,
                after_asset_id=manifest.after.asset_id,
                timecode_ticks=manifest.timecode_ticks,
                approved_at=now,
            )
