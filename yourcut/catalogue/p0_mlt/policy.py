"""Politique P0 pure : confinement MLT + processus externes bornés.

Logique pure de référence (audit Notion, 2026-12-21) pour les équipes
``engines/`` — ce module ne lance aucun processus, ne lit ni l'environnement
ni le disque. L'hôte injecte ce qui touche au réel :

- ``realpath`` (ex. ``os.path.realpath``) pour la résolution des liens
  symboliques avant ouverture par melt/ffmpeg ;
- le mapping d'environnement parent pour :func:`minimal_env` ;
- l'exécution bornée elle-même (``yourcut.engines._proc.run_bounded``),
  qui doit appliquer :class:`ProcessLimits` *pendant* l'exécution
  (streaming), jamais un plafond vérifié après ``communicate()``.

Règles portées ici :

1. L'IA fournit un ``asset_id`` opaque, jamais un chemin ni une URL.
   Le registre ``asset_id -> chemin relatif`` est résolu sous une racine
   d'assets absolue ; toute évasion (``..``, absolu, lien symbolique via
   ``realpath``) est refusée, sans jamais recopier la valeur attaquante
   dans l'erreur.
2. Toute ressource fichier destinée à melt/avformat refuse les protocoles
   (n'importe quel schéma ``xxx:`` — http, file, concat, pipe, subfile,
   crypto, data, fd, tcp...), les chemins UNC/réseau, les antislashs,
   ``?``/``#`` (ambiguïté d'analyse avformat), les caractères de contrôle,
   un ``-`` initial (injection d'option), ``~``, et les extensions
   playlist/projet imbriquées. Par défaut, seules les extensions média
   connues passent (allowlist, pas denylist) : un ``.env`` sous la racine
   n'est pas une ressource média. L'hôte peut élargir l'allowlist par
   configuration — jamais l'entrée IA.
3. Environnement enfant minimal en allowlist : aucun secret, aucun hook
   de chargeur/interpréteur (``LD_*``, ``DYLD_*``, ``MLT_*``,
   ``FREI0R_*``, ``PYTHON*``...), ``HOME`` jamais hérité (l'hôte le force
   dans le dossier de job), ``PATH`` expurgé des entrées relatives/``.``
   (détournement par le cwd).
4. Plafonds finis et plafonnés eux-mêmes : timeout dans ``]0, 3600]`` s,
   stdout/stderr bornés en streaming (:class:`StreamCap`), taille du
   fichier de sortie et de l'entrée stdin bornées. ``NaN``/``inf``/bool
   sont refusés — un timeout ``NaN`` rendrait toute comparaison de
   deadline fausse et désactiverait silencieusement la borne.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

__all__ = [
    "PolicyError", "REFUSED_PROTOCOLS", "MEDIA_EXTENSIONS",
    "NESTED_EXTENSIONS", "validate_asset_id", "validate_output_name",
    "validate_resource_ref", "validate_assets_root", "confine_resource",
    "resolve_asset", "validate_registry", "minimal_env",
    "ProcessLimits", "validate_timeout", "StreamCap", "validate_argv",
    "make_deadline", "remaining_s", "is_expired", "check_output_size",
    "MAX_TIMEOUT_S", "DEFAULT_MAX_STDOUT_BYTES",
    "DEFAULT_MAX_STDERR_BYTES", "MAX_STREAM_BYTES",
]


class PolicyError(ValueError):
    """Refus de politique, code stable, sans valeur attaquante recopiée."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


_ASSET_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | \
    {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_DRIVE_ABS = re.compile(r"^[A-Za-z]:/")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_ENV_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_LOCALE = re.compile(r"^[A-Za-z0-9_.@-]+$")

# Documentation : tout schéma est refusé, pas seulement cette liste.
REFUSED_PROTOCOLS = frozenset({
    "http", "https", "ftp", "ftps", "rtsp", "rtmp", "rtmps", "srt",
    "rist", "tcp", "udp", "file", "concat", "pipe", "subfile", "crypto",
    "data", "fd", "lavf", "avio", "hls", "dash", "mmsh", "gopher",
})

MEDIA_EXTENSIONS = frozenset({
    ".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".mpg", ".mpeg",
    ".ts", ".m2ts", ".wmv", ".flv", ".3gp",
    ".mp3", ".wav", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".aac",
    ".aiff", ".aif",
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff",
})
NESTED_EXTENSIONS = frozenset({
    ".m3u", ".m3u8", ".pls", ".xspf", ".asx", ".wpl", ".smil",
    ".mlt", ".xml", ".kdenlive", ".ffconcat", ".txt", ".json",
    ".env", ".key", ".pem",
})


def validate_asset_id(value) -> str:
    if not isinstance(value, str) or not _ASSET_ID.match(value):
        raise PolicyError("invalid_asset_id")
    return value


def validate_output_name(value) -> str:
    if not isinstance(value, str) or not _SAFE_NAME.match(value) \
            or value.upper() in _WINDOWS_RESERVED:
        raise PolicyError("invalid_output_name")
    return value


# ------------------------------------------------------------------ chemins
def _split_absolute(path: str):
    """(préfixe, segments) pour un chemin absolu POSIX ou ``C:/...``."""
    if path.startswith("/"):
        return "/", path.split("/")
    if _DRIVE_ABS.match(path):
        return path[:3], path[3:].split("/")
    return None, path.split("/")


def _normalize(prefix: str, segments) -> str | None:
    """Normalise ``.``/``..`` lexicalement ; None si évasion au-dessus."""
    stack: list[str] = []
    for seg in segments:
        if seg in ("", "."):
            continue
        if seg == "..":
            if not stack:
                return None
            stack.pop()
        else:
            stack.append(seg)
    return prefix + "/".join(stack)


def _check_path_text(raw, code: str) -> str:
    if not isinstance(raw, str) or not raw or raw != raw.strip():
        raise PolicyError(code)
    if _CONTROL.search(raw) or "\\" in raw or "\x00" in raw:
        raise PolicyError(code)
    return raw


def validate_assets_root(root) -> str:
    """Racine d'assets : absolue, normalisée, jamais ``/`` ni ``~``.

    L'hôte résout d'abord les chemins relatifs (cwd) et les liens
    symboliques, puis passe le résultat ici : une racine relative ou la
    racine du système de fichiers confinerait à tout le disque.
    """
    _check_path_text(root, "invalid_assets_root")
    if root.startswith(("~", "//")) or "?" in root or "#" in root:
        raise PolicyError("invalid_assets_root")
    prefix, segments = _split_absolute(root)
    if prefix is None:
        raise PolicyError("invalid_assets_root")
    normalized = _normalize(prefix, segments)
    if normalized is None or normalized == prefix.rstrip("/") \
            or normalized in ("/", ""):
        raise PolicyError("invalid_assets_root")
    return normalized


def validate_resource_ref(raw, *, allowed_extensions=MEDIA_EXTENSIONS) -> str:
    """Valide une ressource fichier melt/avformat (relative ou absolue).

    Refuse protocoles, UNC, antislashs, ``?#``, contrôle, ``-``/``~``
    initiaux, extensions imbriquées et, par défaut, toute extension hors
    allowlist média. Ne confine pas : voir :func:`confine_resource`.
    """
    _check_path_text(raw, "invalid_resource")
    if raw.startswith(("//", "\\\\", "-", "~")) or raw == "-":
        raise PolicyError("resource_refused")
    if "?" in raw or "#" in raw or "|" in raw:
        raise PolicyError("resource_refused")
    if not _DRIVE_ABS.match(raw):
        # Tout schéma (http:, file:, concat:, pipe:, C:relatif...) refusé,
        # ainsi qu'un ':' dans le premier segment (ambiguïté avformat).
        if _SCHEME.match(raw) or ":" in raw.split("/", 1)[0]:
            raise PolicyError("protocol_refused")
    name = raw.rsplit("/", 1)[-1]
    dot = name.rfind(".")
    ext = name[dot:].lower() if dot > 0 else ""
    if ext in NESTED_EXTENSIONS:
        raise PolicyError("nested_resource_refused")
    if allowed_extensions is not None and ext not in allowed_extensions:
        raise PolicyError("resource_extension_refused")
    return raw


def _is_inside(root: str, path: str) -> bool:
    return path != root and path.startswith(root.rstrip("/") + "/")


def confine_resource(root, raw, *, realpath=None,
                     allowed_extensions=MEDIA_EXTENSIONS) -> str:
    """Confine ``raw`` sous ``root`` ; retourne le chemin à ouvrir.

    Confinement lexical d'abord (``..`` normalisés, évasion refusée).
    Si ``realpath`` est fourni (hôte), racine et cible sont résolues
    (liens symboliques) et le confinement est revérifié sur les chemins
    réels : le fichier validé est alors exactement le fichier ouvert.
    Reste un TOCTOU si un attaquant peut échanger un lien entre la
    validation et l'ouverture — la racine doit donc être un dossier de
    job non inscriptible par l'entrée non fiable (voir le doc P0).
    """
    root_n = validate_assets_root(root)
    validate_resource_ref(raw, allowed_extensions=allowed_extensions)
    prefix, segments = _split_absolute(raw)
    if prefix is not None:
        candidate = _normalize(prefix, segments)
    else:
        rprefix, rsegments = _split_absolute(root_n)
        candidate = _normalize(rprefix, rsegments + segments)
    if candidate is None or not _is_inside(root_n, candidate):
        raise PolicyError("resource_escapes_root")
    if realpath is None:
        return candidate
    real_root = validate_assets_root(_real(realpath, root_n))
    real_candidate = _real(realpath, candidate)
    prefix, segments = _split_absolute(real_candidate)
    if prefix is None:
        raise PolicyError("resource_escapes_root")
    real_candidate = _normalize(prefix, segments)
    if real_candidate is None or not _is_inside(real_root, real_candidate):
        raise PolicyError("resource_escapes_root")
    return real_candidate


def _real(realpath, path: str) -> str:
    try:
        resolved = realpath(path)
    except Exception:
        raise PolicyError("resource_escapes_root") from None
    _check_path_text(resolved, "resource_escapes_root")
    return resolved


def resolve_asset(asset_id, registry, root, *, realpath=None,
                  allowed_extensions=MEDIA_EXTENSIONS) -> str:
    """``asset_id`` opaque -> chemin confiné sous ``root``.

    L'entrée du registre doit être relative : un registre contenant un
    chemin absolu, une URL ou ``../`` est un registre compromis, refusé
    même si la cible finale retomberait sous la racine.
    """
    validate_asset_id(asset_id)
    if not isinstance(registry, dict) or asset_id not in registry:
        raise PolicyError("unknown_asset_id")
    entry = registry[asset_id]
    _check_path_text(entry, "invalid_registry_entry")
    prefix, _ = _split_absolute(entry)
    if prefix is not None or entry.startswith(("~", "-")):
        raise PolicyError("invalid_registry_entry")
    return confine_resource(root, entry, realpath=realpath,
                            allowed_extensions=allowed_extensions)


def validate_registry(registry, root, *, realpath=None,
                      allowed_extensions=MEDIA_EXTENSIONS,
                      max_entries: int = 10_000) -> dict:
    """Valide tout le registre d'un coup (tout ou rien), borné en taille."""
    if not isinstance(registry, dict) or len(registry) > max_entries:
        raise PolicyError("invalid_registry")
    return {asset_id: resolve_asset(
        asset_id, registry, root, realpath=realpath,
        allowed_extensions=allowed_extensions) for asset_id in registry}


# -------------------------------------------------------------- environnement
_ENV_PARENT_ALLOWLIST = (
    "PATH", "PATHEXT", "COMSPEC", "SystemRoot", "WINDIR",
    "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "TZ",
)
# Ajouts hôte seulement (constantes du code, dossier de job) — jamais
# des valeurs venues de l'entrée IA.
_ENV_EXTRA_ALLOWLIST = frozenset({
    "HOME", "TMPDIR", "TEMP", "TMP", "LANG", "LC_ALL", "LC_CTYPE",
    "LC_NUMERIC", "TZ", "SDL_VIDEODRIVER", "SDL_AUDIODRIVER",
    "QT_QPA_PLATFORM", "BLENDER_USER_CONFIG", "BLENDER_USER_SCRIPTS",
    "PYTHONNOUSERSITE",
})
_ENV_EXTRA_VALUES = {
    "SDL_VIDEODRIVER": {"dummy", "offscreen"},
    "SDL_AUDIODRIVER": {"dummy"},
    "QT_QPA_PLATFORM": {"offscreen", "minimal"},
    "PYTHONNOUSERSITE": {"1"},
    "LC_NUMERIC": {"C", "C.UTF-8"},
}
_ENV_FORBIDDEN_PREFIXES = (
    "LD_", "DYLD_", "MLT_", "FREI0R_", "GAVL_", "QT_PLUGIN", "PYTHON",
    "NODE_", "JAVA_", "JDK_", "PERL", "RUBY", "AWS_", "GOOGLE_",
    "OPENAI", "ANTHROPIC", "YOURCUT_",
)
_ENV_SECRET_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD",
                     "CREDENTIAL", "AUTH", "COOKIE", "SESSION")


def _sanitize_path(value: str, windows: bool) -> str:
    sep = ";" if windows else ":"
    kept: list[str] = []
    for entry in value.split(sep):
        entry = entry.strip()
        # Entrées vides, "." ou relatives : détournement via le cwd.
        if not entry or entry == ".":
            continue
        if not (entry.startswith("/") or _DRIVE_ABS.match(entry)):
            continue
        if _CONTROL.search(entry) or entry in kept:
            continue
        kept.append(entry)
    return sep.join(kept)


def minimal_env(parent, *, extra=None,
                default_path: str = "/usr/bin:/bin") -> dict:
    """Environnement enfant minimal depuis le mapping ``parent``.

    Allowlist stricte côté parent (``HOME`` non hérité, secrets et hooks
    de chargeur/interpréteur/moteur abandonnés), ``PATH`` expurgé,
    ajouts hôte en allowlist avec valeurs fermées pour les interrupteurs
    headless. Toute clé d'ajout hors allowlist est refusée, pas ignorée,
    pour qu'un appelant ne réintroduise pas un hook par accident.
    """
    if not isinstance(parent, dict):
        raise PolicyError("invalid_environment")
    windows = "SystemRoot" in parent or "WINDIR" in parent
    env: dict[str, str] = {}
    for name in _ENV_PARENT_ALLOWLIST:
        value = parent.get(name)
        if isinstance(value, str) and value and not _CONTROL.search(value):
            env[name] = value
    env["PATH"] = _sanitize_path(env.get("PATH", ""), windows) \
        or _sanitize_path(default_path, windows)
    if not env["PATH"]:
        raise PolicyError("invalid_environment")
    if extra:
        if not isinstance(extra, dict):
            raise PolicyError("invalid_environment")
        for name, value in extra.items():
            if not isinstance(name, str) or not _ENV_KEY.match(name) \
                    or not isinstance(value, str) or not value \
                    or _CONTROL.search(value):
                raise PolicyError("invalid_environment")
            upper = name.upper()
            # L'allowlist exacte prime sur les préfixes : PYTHONNOUSERSITE
            # (valeur fermée "1") passe, PYTHONPATH reste interdit.
            if name not in _ENV_EXTRA_ALLOWLIST:
                if upper.startswith(_ENV_FORBIDDEN_PREFIXES) \
                        or any(hint in upper for hint in _ENV_SECRET_HINTS):
                    raise PolicyError("env_extra_forbidden")
                raise PolicyError("env_extra_not_allowlisted")
            allowed = _ENV_EXTRA_VALUES.get(name)
            if allowed is not None and value not in allowed:
                raise PolicyError("env_extra_value_refused")
            if name in ("HOME", "TMPDIR", "TEMP", "TMP",
                        "BLENDER_USER_CONFIG", "BLENDER_USER_SCRIPTS"):
                validate_assets_root(value)
            if name in ("LANG", "LC_ALL", "LC_CTYPE", "TZ") \
                    and not _LOCALE.match(value):
                raise PolicyError("env_extra_value_refused")
            env[name] = value
    return env


# ------------------------------------------------------------------- plafonds
MAX_TIMEOUT_S = 3600.0
DEFAULT_MAX_STDOUT_BYTES = 8 * 1024**2
DEFAULT_MAX_STDERR_BYTES = 16 * 1024**2
MAX_STREAM_BYTES = 64 * 1024**2
_MAX_OUTPUT_FILE_BYTES = 64 * 1024**3
_MAX_INPUT_BYTES = 16 * 1024**2


def validate_timeout(value, *, maximum: float = MAX_TIMEOUT_S) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(float(value)) \
            or not 0 < float(value) <= maximum:
        raise PolicyError("invalid_timeout")
    return float(value)


def _validate_cap(value, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) \
            or not 0 < value <= maximum:
        raise PolicyError("invalid_output_cap")
    return value


@dataclass(frozen=True)
class ProcessLimits:
    """Bornes d'un processus externe, validées à la construction.

    Défauts alignés sur ``engines/_proc.py`` (stdout 8 Mio, stderr
    16 Mio) ; timeout MLT par défaut 600 s, plafond dur 3600 s.
    """

    timeout_s: float = 600.0
    max_stdout_bytes: int = DEFAULT_MAX_STDOUT_BYTES
    max_stderr_bytes: int = DEFAULT_MAX_STDERR_BYTES
    max_output_file_bytes: int = 8 * 1024**3
    max_input_bytes: int = 1024**2

    def __post_init__(self):
        object.__setattr__(self, "timeout_s",
                           validate_timeout(self.timeout_s))
        _validate_cap(self.max_stdout_bytes, MAX_STREAM_BYTES)
        _validate_cap(self.max_stderr_bytes, MAX_STREAM_BYTES)
        _validate_cap(self.max_output_file_bytes, _MAX_OUTPUT_FILE_BYTES)
        _validate_cap(self.max_input_bytes, _MAX_INPUT_BYTES)


class StreamCap:
    """Comptabilité de plafond en streaming (modèle pur du drain borné).

    L'hôte alimente chaque chunk lu ; dès que le total dépasse la limite,
    :class:`PolicyError` est levée et l'hôte tue le groupe de processus.
    La mémoire conservée ne dépasse jamais la limite, quel que soit le
    débit du processus enfant.
    """

    def __init__(self, limit_bytes: int) -> None:
        self.limit = _validate_cap(limit_bytes, MAX_STREAM_BYTES)
        self.total = 0
        self._kept = bytearray()
        self.overflow = False

    def feed(self, chunk) -> None:
        if not isinstance(chunk, (bytes, bytearray)):
            raise PolicyError("invalid_output_cap")
        self.total += len(chunk)
        room = self.limit - len(self._kept)
        if room > 0:
            self._kept += chunk[:room]
        if self.total > self.limit:
            self.overflow = True
            raise PolicyError("output_too_large")

    @property
    def kept(self) -> bytes:
        return bytes(self._kept)


def check_output_size(size_bytes, limits: ProcessLimits) -> int:
    """Taille du fichier produit (à surveiller pendant, pas seulement après)."""
    if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) \
            or size_bytes < 0:
        raise PolicyError("invalid_output_cap")
    if size_bytes > limits.max_output_file_bytes:
        raise PolicyError("output_too_large")
    return size_bytes


def make_deadline(now_monotonic: float, timeout_s: float) -> float:
    if isinstance(now_monotonic, bool) \
            or not isinstance(now_monotonic, (int, float)) \
            or not math.isfinite(float(now_monotonic)):
        raise PolicyError("invalid_timeout")
    return float(now_monotonic) + validate_timeout(timeout_s)


def remaining_s(deadline: float, now_monotonic: float) -> float:
    for value in (deadline, now_monotonic):
        if isinstance(value, bool) \
                or not isinstance(value, (int, float)) \
                or not math.isfinite(float(value)):
            raise PolicyError("invalid_timeout")
    return max(0.0, float(deadline) - float(now_monotonic))


def is_expired(deadline: float, now_monotonic: float) -> bool:
    return remaining_s(deadline, now_monotonic) <= 0.0


def validate_argv(argv, *, allowed_binaries=None,
                  max_args: int = 256,
                  max_arg_bytes: int = 1024**2) -> tuple:
    """Argv sans shell : liste fermée de chaînes, binaire en allowlist.

    ``argv[0]`` est un nom nu (``melt``) ou un chemin absolu dont le nom
    de base est allowlisté ; ``./melt`` et ``bin/melt`` (relatifs au cwd)
    sont refusés. Les autres arguments refusent NUL et les tailles
    démesurées ; leur sémantique reste fermée par l'appelant (presets).
    """
    if not isinstance(argv, (list, tuple)) or not argv \
            or len(argv) > max_args:
        raise PolicyError("invalid_argv")
    for arg in argv:
        if not isinstance(arg, str) or "\x00" in arg \
                or len(arg.encode("utf-8")) > max_arg_bytes:
            raise PolicyError("invalid_argv")
    binary = argv[0]
    if not binary or binary != binary.strip() or _CONTROL.search(binary) \
            or "\\" in binary or binary.startswith("-"):
        raise PolicyError("invalid_argv")
    if allowed_binaries is not None:
        base = binary.rsplit("/", 1)[-1]
        if base not in allowed_binaries:
            raise PolicyError("binary_not_allowlisted")
        if "/" in binary and not binary.startswith("/"):
            raise PolicyError("binary_not_allowlisted")
    return tuple(argv)
