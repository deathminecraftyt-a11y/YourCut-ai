"""G1 prototype — validation pure avant lancement d'un processus externe.

Logique pure de référence pour le lot G1 (voir
``docs/catalogue/g1-processus-prototype.md`` et la baseline
``docs/catalogue/g0-baseline.md`` §3/G1). Ce module ne lance aucun
processus, ne lit ni ``os.environ`` ni le disque : l'hôte injecte le
mapping d'environnement parent et applique le résultat *pendant*
l'exécution (drain en streaming, kill de groupe, surveillance des
fichiers de sortie), comme le fait déjà ``engines/_proc.run_bounded``
pour ses appelants actuels.

Trois familles de refus, toutes fail-closed et sans recopier la valeur
attaquante dans l'erreur (code stable seulement) :

1. **Timeout** : fini, strictement positif, plafonné à 3600 s.
   ``NaN``/``inf``/booléen/chaîne refusés — un timeout ``NaN`` rend
   toute comparaison de deadline fausse et désactive silencieusement
   la borne (trou P0-2 de la baseline). Le plafond demandé par
   l'appelant ne peut pas dépasser 3600 s non plus.
2. **Plafonds de sortie/entrée** : entiers stricts (booléen et float,
   même intégral, refusés), positifs, eux-mêmes plafonnés
   (64 Mio/flux, 64 Gio/fichier, 16 Mio/stdin). :class:`StreamCaps`
   modélise le drain borné : la mémoire conservée ne dépasse jamais
   le plafond, quel que soit le débit, et le dépassement est signalé
   dès le chunk fautif, pas après capture complète.
3. **Environnement enfant en allowlist** : aucun héritage de secret
   ni de hook chargeur/interpréteur/moteur, ``HOME`` jamais hérité
   (ajout hôte absolu seulement, dossier de job), ``PATH`` expurgé
   des entrées vides/``.``/relatives/UNC et dédupliqué, ajouts hôte
   en allowlist à valeurs fermées pour les interrupteurs headless.

Constantes alignées sur l'oracle ``yourcut/catalogue/p0_mlt/policy.py``
(timeout ``]0, 3600]`` s, stdout 8 Mio, stderr 16 Mio, plafond dur
64 Mio/flux, sortie 8 Gio, stdin 1 Mio) : les changer est une décision
produit à consigner, pas un choix d'implémenteur.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

__all__ = [
    "ValidationError",
    "MAX_TIMEOUT_S", "DEFAULT_TIMEOUT_S",
    "DEFAULT_MAX_STDOUT_BYTES", "DEFAULT_MAX_STDERR_BYTES",
    "MAX_STREAM_BYTES", "DEFAULT_MAX_OUTPUT_FILE_BYTES",
    "MAX_OUTPUT_FILE_BYTES", "DEFAULT_MAX_INPUT_BYTES",
    "MAX_INPUT_BYTES", "PROBE_MAX_STREAM_BYTES",
    "validate_timeout", "validate_cap", "ProcessSpec",
    "validate_watch_files", "check_input_size", "check_output_size",
    "build_child_env", "StreamCaps", "ValidatedRun",
    "validate_run_request", "make_deadline", "remaining_s",
]

MAX_TIMEOUT_S = 3600.0
DEFAULT_TIMEOUT_S = 600.0
DEFAULT_MAX_STDOUT_BYTES = 8 * 1024**2
DEFAULT_MAX_STDERR_BYTES = 16 * 1024**2
MAX_STREAM_BYTES = 64 * 1024**2
DEFAULT_MAX_OUTPUT_FILE_BYTES = 8 * 1024**3
MAX_OUTPUT_FILE_BYTES = 64 * 1024**3
DEFAULT_MAX_INPUT_BYTES = 1024**2
MAX_INPUT_BYTES = 16 * 1024**2
# Probe (ex. ``melt -version``) : plafond bas, cf. plan G1 étape 3.
PROBE_MAX_STREAM_BYTES = 64 * 1024

_MAX_ENV_VALUE_BYTES = 64 * 1024
_MAX_WATCH_FILES = 4096


class ValidationError(ValueError):
    """Refus de validation, code stable, sans valeur recopiée."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# ------------------------------------------------------------------- nombres
def _finite_number(value, code: str) -> float:
    """Float fini depuis int/float ; booléen et tout le reste refusés."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(code)
    try:
        number = float(value)
    except (OverflowError, ValueError):  # int géant, ex. 10**400
        raise ValidationError(code) from None
    if not math.isfinite(number):  # NaN, +inf, -inf
        raise ValidationError(code)
    return number


def validate_timeout(value, *, maximum: float = MAX_TIMEOUT_S) -> float:
    """Timeout dans ``]0, maximum]`` s, ``maximum`` lui-même ≤ 3600.

    Refuse ``None``, booléen, chaîne, ``NaN``, ``inf``, zéro, négatif
    et tout dépassement du plafond — y compris un ``maximum`` hostile
    qui tenterait d'élargir la borne au-delà de 3600 s.
    """
    cap = _finite_number(maximum, "invalid_timeout")
    if not 0 < cap <= MAX_TIMEOUT_S:
        raise ValidationError("invalid_timeout")
    timeout = _finite_number(value, "invalid_timeout")
    if not 0 < timeout <= cap:
        raise ValidationError("invalid_timeout")
    return timeout


def validate_cap(value, *, maximum: int) -> int:
    """Plafond en octets : entier strict dans ``]0, maximum]``.

    Booléen, float (même ``1024.0``), ``NaN``/``inf``, chaîne, zéro et
    négatif refusés : un plafond ``NaN`` rendrait ``len(buf) > cap``
    toujours faux, donc le plafond inopérant.
    """
    if isinstance(maximum, bool) or not isinstance(maximum, int) \
            or maximum <= 0:
        raise ValidationError("invalid_output_cap")
    if isinstance(value, bool) or not isinstance(value, int) \
            or not 0 < value <= maximum:
        raise ValidationError("invalid_output_cap")
    return value


@dataclass(frozen=True)
class ProcessSpec:
    """Bornes validées d'un processus externe, figées à la construction.

    Défauts = oracle P0 / ``engines/_proc.py`` actuels. Les fabriques
    ``probe``/``mlt_render``/``craft`` portent les valeurs déjà en
    vigueur chez les appelants visés par le mapping (voir le doc du
    prototype) ; elles ne créent aucune borne nouvelle.
    """

    timeout_s: float = DEFAULT_TIMEOUT_S
    max_stdout_bytes: int = DEFAULT_MAX_STDOUT_BYTES
    max_stderr_bytes: int = DEFAULT_MAX_STDERR_BYTES
    max_output_file_bytes: int = DEFAULT_MAX_OUTPUT_FILE_BYTES
    max_input_bytes: int = DEFAULT_MAX_INPUT_BYTES

    def __post_init__(self):
        object.__setattr__(self, "timeout_s",
                           validate_timeout(self.timeout_s))
        validate_cap(self.max_stdout_bytes, maximum=MAX_STREAM_BYTES)
        validate_cap(self.max_stderr_bytes, maximum=MAX_STREAM_BYTES)
        validate_cap(self.max_output_file_bytes,
                     maximum=MAX_OUTPUT_FILE_BYTES)
        validate_cap(self.max_input_bytes, maximum=MAX_INPUT_BYTES)

    @classmethod
    def probe(cls, timeout_s: float = 10.0) -> "ProcessSpec":
        """Sonde courte (``melt -version``) : flux plafonnés à 64 Kio."""
        return cls(timeout_s=timeout_s,
                   max_stdout_bytes=PROBE_MAX_STREAM_BYTES,
                   max_stderr_bytes=PROBE_MAX_STREAM_BYTES)

    @classmethod
    def mlt_render(cls, timeout_s: float = 600.0) -> "ProcessSpec":
        """Rendu melt : défauts oracle, timeout 600 s plafonné 3600."""
        return cls(timeout_s=timeout_s)

    @classmethod
    def craft(cls, timeout_s: float = 120.0,
              max_output_bytes: int = 16 * 1024**2) -> "ProcessSpec":
        """CLI Craft : plafond unique actuel (16 Mio) appliqué par flux."""
        return cls(timeout_s=timeout_s,
                   max_stdout_bytes=max_output_bytes,
                   max_stderr_bytes=max_output_bytes)


def check_input_size(payload, spec: ProcessSpec) -> int:
    """Taille stdin (str UTF-8 ou bytes) bornée par ``spec`` ; retourne n."""
    if payload is None:
        return 0
    if isinstance(payload, str):
        try:
            size = len(payload.encode("utf-8"))
        except UnicodeEncodeError:  # surrogates isolés
            raise ValidationError("invalid_input") from None
    elif isinstance(payload, (bytes, bytearray)):
        size = len(payload)
    else:
        raise ValidationError("invalid_input")
    if size > spec.max_input_bytes:
        raise ValidationError("input_too_large")
    return size


def check_output_size(size_bytes, spec: ProcessSpec) -> int:
    """Taille du fichier produit, à surveiller pendant l'exécution."""
    if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) \
            or size_bytes < 0:
        raise ValidationError("invalid_output_cap")
    if size_bytes > spec.max_output_file_bytes:
        raise ValidationError("output_too_large")
    return size_bytes


_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def validate_watch_files(watch_files, spec: ProcessSpec) -> tuple:
    """Normalise ``[(chemin, plafond), ...]`` pour la surveillance.

    Chemin = chaîne non vide sans caractère de contrôle (l'hôte
    convertit ses ``Path``), plafond = entier strict borné par
    ``spec.max_output_file_bytes``, doublons et listes démesurées
    refusés. Aucun accès disque : l'existence relève de l'hôte.
    """
    if watch_files is None:
        return ()
    if isinstance(watch_files, (str, bytes)) \
            or not hasattr(watch_files, "__iter__"):
        raise ValidationError("invalid_watch_files")
    normalized = []
    seen = set()
    for entry in watch_files:
        if len(normalized) >= _MAX_WATCH_FILES:
            raise ValidationError("invalid_watch_files")
        if not isinstance(entry, (tuple, list)) or len(entry) != 2:
            raise ValidationError("invalid_watch_files")
        path, limit = entry
        if not isinstance(path, str) or not path or path != path.strip() \
                or _CONTROL.search(path):
            raise ValidationError("invalid_watch_files")
        validate_cap(limit, maximum=spec.max_output_file_bytes)
        if path in seen:
            raise ValidationError("invalid_watch_files")
        seen.add(path)
        normalized.append((path, limit))
    return tuple(normalized)


# -------------------------------------------------------------- environnement
_ENV_PARENT_ALLOWLIST = (
    "PATH", "PATHEXT", "COMSPEC", "SystemRoot", "SYSTEMROOT", "WINDIR",
    "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "TZ",
)
# Ajouts hôte seulement (constantes du code, dossier de job) — jamais
# des valeurs venues de l'entrée IA. ``PATH`` y figure pour la
# migration Blender (qui le passe en extra aujourd'hui) mais il est
# expurgé comme le PATH parent, jamais repris tel quel.
_ENV_EXTRA_ALLOWLIST = frozenset({
    "PATH", "HOME", "TMPDIR", "TEMP", "TMP", "LANG", "LC_ALL",
    "LC_CTYPE", "LC_NUMERIC", "TZ", "SDL_VIDEODRIVER", "SDL_AUDIODRIVER",
    "QT_QPA_PLATFORM", "BLENDER_USER_CONFIG", "BLENDER_USER_SCRIPTS",
    "PYTHONNOUSERSITE",
})
_ENV_EXTRA_VALUES = {
    "SDL_VIDEODRIVER": frozenset({"dummy", "offscreen"}),
    "SDL_AUDIODRIVER": frozenset({"dummy"}),
    "QT_QPA_PLATFORM": frozenset({"offscreen", "minimal"}),
    "PYTHONNOUSERSITE": frozenset({"1"}),
    "LC_NUMERIC": frozenset({"C", "C.UTF-8"}),
}
_ENV_JOB_DIRS = frozenset({
    "HOME", "TMPDIR", "TEMP", "TMP",
    "BLENDER_USER_CONFIG", "BLENDER_USER_SCRIPTS",
})
_ENV_FORBIDDEN_PREFIXES = (
    "LD_", "DYLD_", "MLT_", "FREI0R_", "GAVL_", "QT_PLUGIN", "PYTHON",
    "NODE_", "JAVA_", "JDK_", "PERL", "RUBY", "AWS_", "GOOGLE_",
    "OPENAI", "ANTHROPIC", "YOURCUT_",
)
_ENV_SECRET_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD",
                     "CREDENTIAL", "AUTH", "COOKIE", "SESSION")
_ENV_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_LOCALE = re.compile(r"^[A-Za-z0-9_.@-]+$")
_DRIVE_ABS = re.compile(r"^[A-Za-z]:[/\\]")


def _check_env_value(value) -> str:
    if not isinstance(value, str) or not value \
            or _CONTROL.search(value) \
            or len(value.encode("utf-8")) > _MAX_ENV_VALUE_BYTES:
        raise ValidationError("invalid_environment")
    return value


def _sanitize_path(value: str, windows: bool) -> str:
    sep = ";" if windows else ":"
    kept: list[str] = []
    for entry in value.split(sep):
        entry = entry.strip()
        # Vides, "." ou relatives : détournement du binaire via le cwd.
        # UNC (//serveur, \\\\serveur) : binaire réseau, refusé aussi.
        if not entry or entry == "." or entry.startswith(("//", "\\\\")):
            continue
        if not (entry.startswith("/") or _DRIVE_ABS.match(entry)):
            continue
        if _CONTROL.search(entry) or entry in kept:
            continue
        kept.append(entry)
    return sep.join(kept)


def _validate_job_dir(value: str) -> str:
    """Dossier de job : absolu, jamais ``/``, ``~`` ni relatif."""
    if value.startswith(("~", "//", "\\\\")) or "?" in value \
            or "#" in value or value != value.strip():
        raise ValidationError("invalid_environment")
    if value.startswith("/"):
        normalized = "/" + "/".join(
            seg for seg in value.split("/") if seg not in ("", "."))
        # ``..`` lexical refusé plutôt que résolu : l'hôte passe un
        # chemin déjà résolu (dossier de job), pas une expression.
        if ".." in value.split("/") or normalized == "/":
            raise ValidationError("invalid_environment")
        return normalized
    if _DRIVE_ABS.match(value):
        if ".." in re.split(r"[/\\]", value) or len(value) <= 3:
            raise ValidationError("invalid_environment")
        return value
    raise ValidationError("invalid_environment")


def build_child_env(parent, *, extra=None,
                    default_path: str = "/usr/bin:/bin") -> dict:
    """Environnement enfant minimal depuis le mapping ``parent`` injecté.

    Allowlist stricte côté parent (``HOME`` jamais hérité, secrets et
    hooks abandonnés sans erreur), ``PATH`` expurgé avec repli sur
    ``default_path`` lui-même expurgé. Ajouts hôte en allowlist
    exacte (casse comprise : ``home``/``Ld_Preload`` refusés, les
    environnements Windows étant insensibles à la casse), valeurs
    fermées pour les interrupteurs headless, dossiers de job absolus.
    Toute clé d'ajout hors allowlist est refusée, pas ignorée.
    """
    if not isinstance(parent, dict):
        raise ValidationError("invalid_environment")
    windows = any(k in parent for k in ("SystemRoot", "SYSTEMROOT",
                                         "WINDIR"))
    env: dict[str, str] = {}
    for name in _ENV_PARENT_ALLOWLIST:
        value = parent.get(name)
        if isinstance(value, str) and value and not _CONTROL.search(value) \
                and len(value.encode("utf-8")) <= _MAX_ENV_VALUE_BYTES:
            # SystemRoot/SYSTEMROOT : une seule forme canonique gardée.
            env.setdefault("SystemRoot" if name == "SYSTEMROOT" else name,
                           value)
    env["PATH"] = _sanitize_path(env.get("PATH", ""), windows) \
        or _sanitize_path(_check_env_value(default_path), windows)
    if not env["PATH"]:
        raise ValidationError("invalid_environment")
    if extra:
        if not isinstance(extra, dict):
            raise ValidationError("invalid_environment")
        for name, value in extra.items():
            if not isinstance(name, str) or not _ENV_KEY.match(name):
                raise ValidationError("invalid_environment")
            _check_env_value(value)
            if name not in _ENV_EXTRA_ALLOWLIST:
                upper = name.upper()
                if upper.startswith(_ENV_FORBIDDEN_PREFIXES) \
                        or any(hint in upper for hint in _ENV_SECRET_HINTS):
                    raise ValidationError("env_extra_forbidden")
                raise ValidationError("env_extra_not_allowlisted")
            allowed = _ENV_EXTRA_VALUES.get(name)
            if allowed is not None and value not in allowed:
                raise ValidationError("env_extra_value_refused")
            if name == "PATH":
                cleaned = _sanitize_path(value, windows)
                if not cleaned:
                    raise ValidationError("invalid_environment")
                env[name] = cleaned
            elif name in _ENV_JOB_DIRS:
                env[name] = _validate_job_dir(value)
            elif name in ("LANG", "LC_ALL", "LC_CTYPE") \
                    and not _LOCALE.match(value):
                raise ValidationError("env_extra_value_refused")
            elif name == "TZ" and (
                    not re.match(r"^[A-Za-z0-9_.@+\-/]+$", value)
                    or ".." in value):
                raise ValidationError("env_extra_value_refused")
            else:
                env[name] = value
    return env


# ------------------------------------------------------------------ streaming
class StreamCaps:
    """Comptabilité des plafonds stdout/stderr en streaming (modèle pur).

    L'hôte alimente chaque chunk lu ; dès qu'un flux dépasse son
    plafond, :class:`ValidationError` (``output_too_large``) est levée
    et l'hôte tue le groupe de processus. La mémoire conservée par
    flux ne dépasse jamais le plafond, même pour un chunk géant
    unique : seul le préfixe utile est copié. Après dépassement,
    tout nouvel ``feed`` est refusé (état terminal).
    """

    def __init__(self, spec: ProcessSpec) -> None:
        if not isinstance(spec, ProcessSpec):
            raise ValidationError("invalid_output_cap")
        self._limits = {"stdout": spec.max_stdout_bytes,
                        "stderr": spec.max_stderr_bytes}
        self._kept = {"stdout": bytearray(), "stderr": bytearray()}
        self._totals = {"stdout": 0, "stderr": 0}
        self.overflow_stream: str | None = None

    def feed(self, stream: str, chunk) -> None:
        if stream not in self._limits:
            raise ValidationError("invalid_output_cap")
        if self.overflow_stream is not None:
            raise ValidationError("output_too_large")
        if not isinstance(chunk, (bytes, bytearray, memoryview)):
            raise ValidationError("invalid_output_cap")
        self._totals[stream] += len(chunk)
        room = self._limits[stream] - len(self._kept[stream])
        if room > 0:
            self._kept[stream] += bytes(chunk[:room])
        if self._totals[stream] > self._limits[stream]:
            self.overflow_stream = stream
            raise ValidationError("output_too_large")

    def kept(self, stream: str) -> bytes:
        if stream not in self._limits:
            raise ValidationError("invalid_output_cap")
        return bytes(self._kept[stream])

    def total(self, stream: str) -> int:
        if stream not in self._limits:
            raise ValidationError("invalid_output_cap")
        return self._totals[stream]


# ------------------------------------------------------------------ agrégation
@dataclass(frozen=True)
class ValidatedRun:
    """Résultat du pré-contrôle pur, prêt à appliquer par l'hôte."""

    spec: ProcessSpec
    env: dict = field(default_factory=dict)
    input_bytes: int = 0
    watch_files: tuple = ()


def validate_run_request(*, parent_env, spec: ProcessSpec | None = None,
                         timeout_s=None, env_extra=None,
                         input_payload=None, watch_files=()) -> ValidatedRun:
    """Pré-contrôle complet avant spawn : spec + env + stdin + surveillance.

    ``timeout_s`` explicite remplace celui de ``spec`` (revalidé,
    plafonné 3600) ; sinon celui de ``spec`` (défaut oracle) s'applique.
    Aucun processus n'est lancé ici : l'hôte consomme ``ValidatedRun``
    dans son lanceur borné.
    """
    if spec is None:
        spec = ProcessSpec()
    if not isinstance(spec, ProcessSpec):
        raise ValidationError("invalid_timeout")
    if timeout_s is not None:
        spec = ProcessSpec(
            timeout_s=validate_timeout(timeout_s),
            max_stdout_bytes=spec.max_stdout_bytes,
            max_stderr_bytes=spec.max_stderr_bytes,
            max_output_file_bytes=spec.max_output_file_bytes,
            max_input_bytes=spec.max_input_bytes)
    return ValidatedRun(
        spec=spec,
        env=build_child_env(parent_env, extra=env_extra),
        input_bytes=check_input_size(input_payload, spec),
        watch_files=validate_watch_files(watch_files, spec))


# ------------------------------------------------------------------- deadline
def make_deadline(now_monotonic, timeout_s) -> float:
    """Deadline finie garantie : ``now`` et timeout validés d'abord."""
    now = _finite_number(now_monotonic, "invalid_timeout")
    return now + validate_timeout(timeout_s)


def remaining_s(deadline, now_monotonic) -> float:
    for value in (deadline, now_monotonic):
        _finite_number(value, "invalid_timeout")
    return max(0.0, float(deadline) - float(now_monotonic))
