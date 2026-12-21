"""Registre d'assets YourCut : ``asset_id`` opaque, aucun chemin libre.

Conception : ``docs/taches20/t19-a.md`` §1 (confinement, couche IA).
Skill ``vibe-coding-security-audit`` : points 4 (aucun chemin/secret dans
les réponses et erreurs), 10 (autorisation par ressource / IDOR),
13 (validation des entrées), 15 (uploads vérifiés type + taille),
21 (erreurs génériques côté IA).

Principes, fail closed :

- La seule porte d'entrée de fichiers est :meth:`AssetRegistry.import_asset`,
  appelée par le noyau après approbation explicite (utilisateur via
  sélecteur, ou plan approuvé nommant le hash exact). L'IA ne désigne
  jamais un chemin : elle ne reçoit qu'un ``asset_id`` opaque
  (``asset_`` + 192 bits aléatoires, non devinable ;
  préfixe aligné sur ``bundle.py``) et des métadonnées.
- Le type est sondé **par contenu** (magic bytes / structure texte),
  jamais par extension ni par le nom d'origine. Exécutables et archives
  sont rejetés quelle que soit l'extension. Liste blanche par ``kind``.
- Copie par hash dans ``<racine>/assets/<sha256>.<ext canonique>`` :
  le nom d'origine n'est jamais un chemin, l'écriture est atomique
  (temporaire + lien dur, jamais d'écrasement), le hash est revérifié
  à chaque résolution.
- Limites de taille par ``kind`` (contrôlées avant et pendant la copie,
  donc un fichier qui grossit pendant l'import est aussi borné), quota
  optionnel par projet.
- Aucun chemin n'est exposé : ni dans :class:`Asset`, ni dans
  ``to_public_dict()``, ni dans les messages d'erreur, ni même dans le
  fichier registre (qui ne stocke que le nom ``<sha256>.<ext>``).
  :meth:`AssetRegistry.resolve_for_engine` est **interne au noyau** :
  son résultat ne doit jamais être sérialisé vers l'IA/MCP.
- Un ``asset_id`` d'un autre projet, forgé ou révoqué est refusé avec
  la même erreur générique (pas d'énumération).

Non implémenté ici, volontairement : le stockage ``referenced``
(référence externe sans copie, t19-a §1.3) et le sondage profond
ffprobe (codec/durée) — la copie par hash est le seul mode, et le
magic-bytes est la barrière d'import ; ffprobe reste la couche moteur.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import stat
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

__all__ = [
    "Asset",
    "AssetError",
    "AssetRegistry",
    "ImportApproval",
    "KINDS",
    "DEFAULT_LIMITS",
    "sniff_content",
    "SniffedType",
]

KINDS = ("video", "audio", "image", "captions", "lut", "preset",
         "template", "project")

# Limites par défaut (octets). Surchargeables à la construction, mais
# jamais au-delà du plafond dur : une config piégée ne peut pas ouvrir
# un import illimité.
_MIB = 1024 * 1024
DEFAULT_LIMITS = {
    "video": 2048 * _MIB,
    "audio": 512 * _MIB,
    "image": 64 * _MIB,
    "captions": 10 * _MIB,
    "lut": 16 * _MIB,
    "preset": 5 * _MIB,
    "template": 16 * _MIB,
    "project": 64 * _MIB,
}
_HARD_CAP = 8 * 1024 * _MIB
_SAMPLE_BYTES = 64 * 1024
_CHUNK = _MIB

_ASSET_ID_RE = re.compile(r"^asset_[A-Za-z0-9_-]{32,64}$")
_PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_STORED_NAME_RE = re.compile(r"^([0-9a-f]{64})\.([a-z0-9]{2,5})$")
_PLAN_RE = re.compile(r"^ai-plan:[0-9a-f]{64}$")


class AssetError(ValueError):
    """Refus générique : ``code`` stable, message sans chemin ni nom."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _err(code: str, message: str) -> AssetError:
    return AssetError(code, message)


# ---------------------------------------------------------------------------
# Sondage par contenu (magic bytes)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SniffedType:
    format: str                 # ex. "mp4", "png", "webvtt", "json"
    ext: str                    # extension canonique, jamais celle d'origine
    kinds: frozenset            # kinds compatibles avec ce contenu
    mime: str


# Contenus toujours refusés, quelle que soit l'extension déclarée.
_EXECUTABLE_MAGICS = (
    b"MZ",                      # PE/Windows
    b"\x7fELF",                 # ELF
    b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe",   # Mach-O 32
    b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe",   # Mach-O 64
    b"\xca\xfe\xba\xbe",        # Mach-O universel / Java class
    b"#!",                      # script
    b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08",  # zip (bombe/traversal)
    b"\x1f\x8b",                # gzip
    b"Rar!\x1a\x07",            # rar
    b"7z\xbc\xaf\x27\x1c",      # 7z
    b"\xfd7zXZ\x00",            # xz
    b"BZh",                     # bzip2
)

_FTYP_VIDEO = {b"isom", b"iso2", b"iso3", b"iso4", b"iso5", b"iso6",
               b"avc1", b"mp41", b"mp42", b"dash", b"M4V ", b"3gp4",
               b"3gp5", b"3gpp"}
_FTYP_AUDIO = {b"M4A ", b"M4B ", b"M4P "}
_FTYP_IMAGE = {b"avif": ("avif", "image/avif"),
               b"avis": ("avif", "image/avif"),
               b"heic": ("heic", "image/heic"),
               b"heix": ("heic", "image/heic"),
               b"mif1": ("heic", "image/heic")}


def sniff_content(sample: bytes) -> SniffedType | None:
    """Type d'après le contenu seul. ``None`` = hors liste blanche."""
    s = sample
    if len(s) < 4:
        return None
    for magic in _EXECUTABLE_MAGICS:
        if s.startswith(magic):
            return None
    if len(s) >= 262 and s[257:262] == b"ustar":      # tar
        return None

    # --- conteneurs ISO-BMFF (mp4/mov/m4a/avif/heic) ---
    if len(s) >= 12 and s[4:8] == b"ftyp":
        brand = s[8:12]
        if brand in _FTYP_VIDEO:
            return SniffedType("mp4", "mp4", frozenset({"video"}), "video/mp4")
        if brand == b"qt  ":
            return SniffedType("mov", "mov", frozenset({"video"}),
                               "video/quicktime")
        if brand in _FTYP_AUDIO:
            return SniffedType("m4a", "m4a", frozenset({"audio"}), "audio/mp4")
        if brand in _FTYP_IMAGE:
            fmt, mime = _FTYP_IMAGE[brand]
            return SniffedType(fmt, fmt, frozenset({"image"}), mime)
        return None                                    # marque inconnue

    # --- RIFF (wav/avi/webp) ---
    if len(s) >= 12 and s[:4] == b"RIFF":
        tag = s[8:12]
        if tag == b"WAVE":
            return SniffedType("wav", "wav", frozenset({"audio"}), "audio/wav")
        if tag == b"AVI ":
            return SniffedType("avi", "avi", frozenset({"video"}),
                               "video/x-msvideo")
        if tag == b"WEBP":
            return SniffedType("webp", "webp", frozenset({"image"}),
                               "image/webp")
        return None

    if s.startswith(b"\x1a\x45\xdf\xa3"):              # EBML Matroska/WebM
        return SniffedType("matroska", "mkv",
                           frozenset({"video", "audio"}), "video/x-matroska")
    if s.startswith(b"OggS"):
        return SniffedType("ogg", "ogg", frozenset({"audio", "video"}),
                           "audio/ogg")
    if s.startswith(b"fLaC"):
        return SniffedType("flac", "flac", frozenset({"audio"}), "audio/flac")
    if s.startswith(b"ID3") or (len(s) >= 3 and s[0] == 0xFF
                                 and (s[1] & 0xE0) == 0xE0
                                 and (s[1] & 0x06) != 0):
        # ID3 ou trame MPEG audio (sync + layer non réservé) ; ADTS AAC a
        # layer == 0, distingué ci-dessous.
        if s.startswith(b"ID3") or (s[1] & 0x06) != 0:
            return SniffedType("mp3", "mp3", frozenset({"audio"}), "audio/mpeg")
    if len(s) >= 3 and s[0] == 0xFF and (s[1] & 0xF0) == 0xF0 \
            and (s[1] & 0x06) == 0:
        return SniffedType("aac", "aac", frozenset({"audio"}), "audio/aac")

    # --- images ---
    if s.startswith(b"\x89PNG\r\n\x1a\n"):
        return SniffedType("png", "png", frozenset({"image"}), "image/png")
    if s.startswith(b"\xff\xd8\xff"):
        return SniffedType("jpeg", "jpg", frozenset({"image"}), "image/jpeg")
    if s.startswith((b"GIF87a", b"GIF89a")):
        return SniffedType("gif", "gif", frozenset({"image"}), "image/gif")
    if s.startswith((b"II*\x00", b"MM\x00*")):
        return SniffedType("tiff", "tif", frozenset({"image"}), "image/tiff")
    if s.startswith(b"BM") and len(s) >= 14 and s[6:10] == b"\x00" * 4:
        return SniffedType("bmp", "bmp", frozenset({"image"}), "image/bmp")

    # --- texte structuré (captions / LUT / JSON) ---
    return _sniff_text(s)


_SRT_TIMING = re.compile(
    r"\d{1,2}:\d{2}:\d{2}[,.]\d{3}\s*-->\s*\d{1,2}:\d{2}:\d{2}[,.]\d{3}")
_CUBE_HEAD = re.compile(r"^\s*(TITLE\b|LUT_[13]D_SIZE\b|DOMAIN_MIN\b)",
                        re.MULTILINE)


def _decode_text(sample: bytes) -> str | None:
    """UTF-8 strict sans NUL ni contrôles (hors \\t\\r\\n), sinon None."""
    if b"\x00" in sample:
        return None
    # L'échantillon peut couper un caractère multi-octet en fin : on
    # tolère uniquement cette troncature, pas un UTF-8 invalide.
    try:
        text = sample.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = sample[:-3].decode("utf-8")
        except UnicodeDecodeError:
            return None
    if any(ord(c) < 0x20 and c not in "\t\r\n" for c in text):
        return None
    return text


def _sniff_text(sample: bytes) -> SniffedType | None:
    text = _decode_text(sample)
    if text is None:
        return None
    stripped = text.lstrip("\ufeff \t\r\n")
    if stripped.startswith("WEBVTT"):
        return SniffedType("webvtt", "vtt", frozenset({"captions"}),
                           "text/vtt")
    if _SRT_TIMING.search(text):
        return SniffedType("srt", "srt", frozenset({"captions"}),
                           "application/x-subrip")
    if _CUBE_HEAD.search(text):
        return SniffedType("cube", "cube", frozenset({"lut"}),
                           "application/x-cube-lut")
    if stripped[:1] in ("{", "["):
        # JSON : preset/template/project indiscernables par le contenu,
        # le kind déclaré tranchera ; le parse complet est fait à l'import.
        return SniffedType("json", "json",
                           frozenset({"preset", "template", "project"}),
                           "application/json")
    return None


def _validate_text_payload(fmt: str, data: bytes) -> bool:
    """Validation du fichier entier pour les formats texte (bornés)."""
    text = _decode_text(data)
    if text is None:
        return False
    if fmt == "json":
        try:
            return isinstance(json.loads(text.lstrip("\ufeff")), dict)
        except (ValueError, RecursionError):
            return False
    if fmt == "webvtt":
        return text.lstrip("\ufeff \t\r\n").startswith("WEBVTT")
    if fmt == "srt":
        return bool(_SRT_TIMING.search(text))
    if fmt == "cube":
        return bool(_CUBE_HEAD.search(text))
    return False


# ---------------------------------------------------------------------------
# Approbation et asset public
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ImportApproval:
    """Preuve d'approbation d'import. Un booléen ne suffit pas.

    ``approved_by`` vaut ``"user"`` (sélecteur de fichier) ou
    ``"ai-plan:<sha256 du plan approuvé>"``. ``expected_sha256`` lie
    l'approbation au contenu exact approuvé : tout écart refuse.
    """
    approved_by: str
    expected_sha256: str | None = None
    licence: str | None = None

    def __post_init__(self):
        if self.approved_by != "user" and not _PLAN_RE.match(
                self.approved_by or ""):
            raise _err("not_approved", "import non approuvé")
        if self.expected_sha256 is not None and not _SHA256_RE.match(
                self.expected_sha256):
            raise _err("not_approved", "import non approuvé")
        if self.licence is not None and (
                not isinstance(self.licence, str)
                or len(self.licence) > 200
                or any(ord(c) < 0x20 for c in self.licence)):
            raise _err("not_approved", "import non approuvé")

    @classmethod
    def by_user(cls, licence: str | None = None) -> "ImportApproval":
        return cls("user", licence=licence)

    @classmethod
    def by_plan(cls, plan_hash: str, expected_sha256: str,
                licence: str | None = None) -> "ImportApproval":
        if not _SHA256_RE.match(plan_hash or ""):
            raise _err("not_approved", "import non approuvé")
        return cls(f"ai-plan:{plan_hash}",
                   expected_sha256=expected_sha256, licence=licence)


@dataclass(frozen=True)
class Asset:
    """Vue publique d'un asset : métadonnées seulement, jamais de chemin."""
    asset_id: str
    project_id: str
    display_name: str
    kind: str
    format: str
    sha256: str
    size: int
    imported_by: str
    imported_at: str
    licence: str | None = None
    storage: str = "copied"
    revoked: bool = False

    def to_public_dict(self) -> dict:
        """Sérialisable vers l'IA/MCP : aucun chemin, aucune racine."""
        return {
            "asset_id": self.asset_id,
            "project_id": self.project_id,
            "display_name": self.display_name,
            "kind": self.kind,
            "format": self.format,
            "sha256": self.sha256,
            "size": self.size,
            "imported_by": self.imported_by,
            "imported_at": self.imported_at,
            "licence": self.licence,
            "storage": self.storage,
            "revoked": self.revoked,
        }


def _clean_display_name(name: str | None, fallback: str) -> str:
    """Nom d'affichage seul : basename, sans contrôle, borné. Jamais un chemin."""
    if not isinstance(name, str):
        return fallback
    base = re.split(r"[/\\]", name)[-1]
    base = "".join(c for c in base if ord(c) >= 0x20 and c != "\x7f").strip()
    base = base.lstrip(".")[:120].strip()
    return base or fallback


def _validate_project_id(project_id) -> str:
    if not isinstance(project_id, str) or not _PROJECT_ID_RE.match(project_id):
        raise _err("invalid_id", "identifiant invalide")
    return project_id


def _validate_asset_id(asset_id) -> str:
    if not isinstance(asset_id, str) or not _ASSET_ID_RE.match(asset_id):
        raise _err("invalid_id", "identifiant invalide")
    return asset_id


# ---------------------------------------------------------------------------
# Registre
# ---------------------------------------------------------------------------

class AssetRegistry:
    """Registre local du noyau, un par racine ``<projet>.yourcut/``.

    ``root`` est connu du seul noyau ; il n'apparaît dans aucune sortie.
    """

    def __init__(self, root, *, limits: dict | None = None,
                 max_total_bytes_per_project: int | None = None):
        self._root = Path(root)
        self._assets_dir = self._root / "assets"
        self._registry_file = self._root / "registry.json"
        self._limits = dict(DEFAULT_LIMITS)
        for kind, value in (limits or {}).items():
            if kind not in DEFAULT_LIMITS or type(value) is not int \
                    or not 0 < value <= _HARD_CAP:
                raise _err("invalid_limit", "limite invalide")
            self._limits[kind] = value
        if max_total_bytes_per_project is not None and (
                type(max_total_bytes_per_project) is not int
                or max_total_bytes_per_project <= 0):
            raise _err("invalid_limit", "limite invalide")
        self._quota = max_total_bytes_per_project
        self._lock = threading.RLock()
        try:
            self._assets_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            raise _err("registry_corrupt", "registre illisible") from None
        self._chmod_quiet(self._root, 0o700)
        self._chmod_quiet(self._assets_dir, 0o700)
        self._records: dict[str, dict] = {}
        self._load()

    def __repr__(self) -> str:                     # jamais la racine
        return f"AssetRegistry(assets={len(self._records)})"

    # -- persistance ------------------------------------------------------
    @staticmethod
    def _chmod_quiet(path: Path, mode: int) -> None:
        try:
            os.chmod(path, mode)
        except OSError:
            pass                                    # ex. système sans POSIX

    def _load(self) -> None:
        if not self._registry_file.exists():
            return
        try:
            data = json.loads(self._registry_file.read_text("utf-8"))
            if data.get("version") != 1 or not isinstance(
                    data.get("assets"), list):
                raise ValueError
            for rec in data["assets"]:
                self._validate_record(rec)
                if rec["asset_id"] in self._records:
                    raise ValueError
                self._records[rec["asset_id"]] = rec
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            # Fail closed : un registre illisible ne rouvre aucun accès.
            raise _err("registry_corrupt", "registre illisible") from None

    @staticmethod
    def _validate_record(rec) -> None:
        if not isinstance(rec, dict):
            raise ValueError
        _validate_asset_id(rec["asset_id"])
        _validate_project_id(rec["project_id"])
        if rec["kind"] not in KINDS or rec["storage"] != "copied":
            raise ValueError
        if not _SHA256_RE.match(rec["sha256"]):
            raise ValueError
        m = _STORED_NAME_RE.match(rec["stored_name"])
        if not m or m.group(1) != rec["sha256"]:
            raise ValueError
        if not isinstance(rec["size"], int) or rec["size"] <= 0:
            raise ValueError
        if not isinstance(rec["revoked"], bool):
            raise ValueError
        for field in ("display_name", "format", "imported_by", "imported_at"):
            if not isinstance(rec[field], str) or not rec[field]:
                raise ValueError
        if rec.get("licence") is not None and not isinstance(
                rec["licence"], str):
            raise ValueError

    def _save_locked(self) -> None:
        payload = json.dumps(
            {"version": 1, "assets": list(self._records.values())},
            ensure_ascii=False, sort_keys=True).encode("utf-8")
        fd, tmp = tempfile.mkstemp(dir=self._root, prefix=".registry-")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, self._registry_file)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # -- import -----------------------------------------------------------
    def import_asset(self, source, *, project_id: str,
                     approval: ImportApproval, kind: str | None = None,
                     display_name: str | None = None) -> Asset:
        """Importe un fichier approuvé, copié par hash. Noyau seulement.

        ``source`` est le chemin choisi par l'utilisateur (ou nommé par
        le plan approuvé) : il n'est ni stocké ni renvoyé. ``kind``
        déclaré, s'il est fourni, doit concorder avec le contenu sondé ;
        pour le JSON il est obligatoire (preset/template/project).
        """
        if not isinstance(approval, ImportApproval):
            raise _err("not_approved", "import non approuvé")
        _validate_project_id(project_id)
        if kind is not None and kind not in KINDS:
            raise _err("kind_mismatch", "type non autorisé")
        with self._lock:
            return self._import_locked(source, project_id, approval,
                                       kind, display_name)

    def _import_locked(self, source, project_id, approval, kind,
                       display_name) -> Asset:
        src = Path(source)
        # Jamais réimporter le registre ni un asset déjà copié.
        try:
            if src.resolve().is_relative_to(self._root.resolve()):
                raise _err("unsupported_type", "type non autorisé")
        except (OSError, RuntimeError):
            raise _err("unsupported_type", "type non autorisé") from None

        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) \
            | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
        try:
            fd = os.open(src, flags)
        except OSError:
            # Lien symbolique, absent, illisible : même erreur générique,
            # aucun chemin dans le message.
            raise _err("unreadable", "fichier illisible") from None
        tmp_path = None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise _err("not_regular_file", "fichier non autorisé")
            if info.st_size == 0:
                raise _err("empty", "fichier vide")
            with os.fdopen(fd, "rb") as fh:
                fd = None
                sample = fh.read(_SAMPLE_BYTES)
                sniffed = sniff_content(sample)
                if sniffed is None:
                    raise _err("unsupported_type", "type non autorisé")
                resolved_kind = self._resolve_kind(sniffed, kind)
                limit = self._limits[resolved_kind]
                if info.st_size > limit:
                    raise _err("too_large", "fichier trop volumineux")
                self._check_quota_locked(project_id, info.st_size)
                digest, size, tmp_path = self._copy_to_temp(
                    fh, sample, limit)
            if approval.expected_sha256 is not None \
                    and digest != approval.expected_sha256:
                raise _err("hash_mismatch", "contenu différent de l'approuvé")
            if sniffed.format in ("json", "webvtt", "srt", "cube"):
                if not _validate_text_payload(
                        sniffed.format, Path(tmp_path).read_bytes()):
                    raise _err("unsupported_type", "type non autorisé")
            ext = sniffed.ext
            if sniffed.format == "matroska" and resolved_kind == "audio":
                ext = "mka"
            stored_name = f"{digest}.{ext}"
            self._publish_temp(tmp_path, stored_name, digest)
            tmp_path = None
            return self._register_locked(
                project_id, approval, resolved_kind, sniffed, digest, size,
                stored_name,
                _clean_display_name(
                    display_name if display_name is not None else src.name,
                    f"asset.{ext}"))
        finally:
            if fd is not None:
                os.close(fd)
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    @staticmethod
    def _resolve_kind(sniffed: SniffedType, kind: str | None) -> str:
        if kind is not None:
            if kind not in sniffed.kinds:
                raise _err("kind_mismatch", "type non autorisé")
            return kind
        if len(sniffed.kinds) == 1:
            return next(iter(sniffed.kinds))
        raise _err("kind_mismatch", "type ambigu, kind requis")

    def _check_quota_locked(self, project_id: str, incoming: int) -> None:
        if self._quota is None:
            return
        used = sum(r["size"] for r in self._records.values()
                   if r["project_id"] == project_id and not r["revoked"])
        if used + incoming > self._quota:
            raise _err("quota_exceeded", "quota du projet dépassé")

    def _copy_to_temp(self, fh, sample: bytes, limit: int):
        """Copie en flux vers un temporaire du dossier assets, hash+borne."""
        hasher = hashlib.sha256()
        total = 0
        fd, tmp = tempfile.mkstemp(dir=self._assets_dir, prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as out:
                chunk = sample
                while chunk:
                    total += len(chunk)
                    if total > limit:      # fichier qui grossit pendant
                        raise _err("too_large", "fichier trop volumineux")
                    hasher.update(chunk)
                    out.write(chunk)
                    chunk = fh.read(_CHUNK)
                out.flush()
                os.fsync(out.fileno())
            os.chmod(tmp, 0o600)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return hasher.hexdigest(), total, tmp

    def _publish_temp(self, tmp_path: str, stored_name: str,
                      digest: str) -> None:
        """Publie sans jamais écraser : lien dur atomique ou dédup vérifiée."""
        final = self._assets_dir / stored_name
        try:
            os.link(tmp_path, final)
        except FileExistsError:
            # Même nom = même hash annoncé : revérifier le contenu réel,
            # un fichier remplacé/piégé ne doit pas être adopté en silence.
            if self._hash_stored(final) != digest:
                raise _err("hash_mismatch", "contenu altéré") from None
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    @staticmethod
    def _hash_stored(path: Path) -> str | None:
        try:
            if not stat.S_ISREG(os.lstat(path).st_mode):
                return None                 # lien symbolique refusé
            hasher = hashlib.sha256()
            with open(path, "rb") as fh:
                for chunk in iter(lambda: fh.read(_CHUNK), b""):
                    hasher.update(chunk)
            return hasher.hexdigest()
        except OSError:
            return None

    def _register_locked(self, project_id, approval, kind, sniffed, digest,
                         size, stored_name, display_name) -> Asset:
        for rec in self._records.values():          # dédup même projet
            if rec["project_id"] == project_id and rec["sha256"] == digest \
                    and rec["kind"] == kind and not rec["revoked"]:
                return self._to_asset(rec)
        rec = {
            "asset_id": "asset_" + secrets.token_urlsafe(24),
            "project_id": project_id,
            "display_name": display_name,
            "kind": kind,
            "format": sniffed.format,
            "sha256": digest,
            "size": size,
            "stored_name": stored_name,
            "imported_by": approval.approved_by,
            "imported_at": datetime.now(timezone.utc).isoformat(),
            "licence": approval.licence,
            "storage": "copied",
            "revoked": False,
        }
        self._records[rec["asset_id"]] = rec
        try:
            self._save_locked()
        except BaseException:
            del self._records[rec["asset_id"]]      # rollback mémoire
            raise _err("registry_corrupt", "registre illisible") from None
        return self._to_asset(rec)

    # -- consultation / résolution ---------------------------------------
    @staticmethod
    def _to_asset(rec: dict) -> Asset:
        return Asset(
            asset_id=rec["asset_id"], project_id=rec["project_id"],
            display_name=rec["display_name"], kind=rec["kind"],
            format=rec["format"], sha256=rec["sha256"], size=rec["size"],
            imported_by=rec["imported_by"], imported_at=rec["imported_at"],
            licence=rec["licence"], storage=rec["storage"],
            revoked=rec["revoked"])

    def _lookup_locked(self, asset_id, project_id) -> dict:
        _validate_asset_id(asset_id)
        _validate_project_id(project_id)
        rec = self._records.get(asset_id)
        # Forgé, d'un autre projet (IDOR) ou inconnu : même refus.
        if rec is None or rec["project_id"] != project_id:
            raise _err("not_found", "asset introuvable")
        return rec

    def get(self, asset_id: str, *, project_id: str) -> Asset:
        with self._lock:
            return self._to_asset(self._lookup_locked(asset_id, project_id))

    def list_assets(self, *, project_id: str,
                    include_revoked: bool = False) -> tuple[Asset, ...]:
        _validate_project_id(project_id)
        with self._lock:
            return tuple(self._to_asset(r) for r in self._records.values()
                         if r["project_id"] == project_id
                         and (include_revoked or not r["revoked"]))

    def revoke(self, asset_id: str, *, project_id: str) -> Asset:
        """Révoque l'accès ; le fichier copié n'est pas supprimé (il peut
        être partagé par hash avec un autre projet)."""
        with self._lock:
            rec = self._lookup_locked(asset_id, project_id)
            rec["revoked"] = True
            try:
                self._save_locked()
            except BaseException:
                rec["revoked"] = False
                raise _err("registry_corrupt", "registre illisible") from None
            return self._to_asset(rec)

    def resolve_for_engine(self, asset_id: str, *, project_id: str) -> Path:
        """INTERNE noyau→moteur : chemin résolu, hash revérifié.

        Ne jamais sérialiser ce résultat vers l'IA/MCP (t19-a §1).
        Refuse révoqué, autre projet, lien symbolique et hash divergent
        (fichier remplacé après import).
        """
        with self._lock:
            rec = self._lookup_locked(asset_id, project_id)
            if rec["revoked"]:
                raise _err("revoked", "asset révoqué")
            path = self._assets_dir / rec["stored_name"]
            try:
                info = os.lstat(path)
            except OSError:
                raise _err("not_found", "asset introuvable") from None
            if not stat.S_ISREG(info.st_mode) or info.st_size != rec["size"] \
                    or self._hash_stored(path) != rec["sha256"]:
                raise _err("hash_mismatch", "contenu altéré")
            return path
