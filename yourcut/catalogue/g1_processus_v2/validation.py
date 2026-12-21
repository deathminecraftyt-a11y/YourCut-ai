"""G1 prototype v2 — validation pure avant lancement d'un processus.

Successeur du prototype ``g1_processus`` (non touché, non branché) :
même logique pure — aucun processus lancé, ni ``os.environ`` ni disque
lus, l'hôte injecte le mapping parent — avec les six écarts de la QA
``docs/catalogue/qa-g1-processus.md`` §4 fermés :

1. **Parent validé comme l'extra** : ``TEMP``/``TMP``/``TMPDIR``
   hérités seulement si dossiers absolus non-racine sans ``..``
   (normalisés), ``TZ``/``LANG``/``LC_*`` seulement en formes
   canoniques (voir ci-dessous), ``COMSPEC`` seulement chemin absolu
   vers ``cmd.exe`` (UNC refusé), ``PATHEXT`` normalisé,
   ``SystemRoot``/``WINDIR`` absolus non-racine. Une valeur parent
   invalide est **abandonnée** (jamais héritée verbatim, comme les
   secrets/hooks), une valeur extra invalide est **refusée** (erreur).
2. **``extra`` type strict** : ``None`` ou ``dict`` seulement ;
   ``[]``, ``""``, ``0``, ``False`` refusés, pas ignorés.
3. **``validate_cap`` plafond non élargissable** : ``maximum``
   lui-même ≤ ``MAX_CAP_BYTES`` (64 Gio, plus grand plafond oracle),
   comme ``validate_timeout`` plafonne déjà ``maximum`` à 3600 s.
4. **``watch_files`` chemins absolus non-racine** : relatif, ``./``,
   segment ``..`` (``/`` ou ``\\``), ``/``, racine de lecteur, ``~``
   et UNC refusés ; doublons détectés après normalisation.
5. **``TZ``/``LANG``/``PATH`` normalisés** : TZ en ``UTC``/``GMT``,
   ``Etc/UTC``/``Etc/GMT±n`` ou ``Zone/Ville[/Sous-zone]`` seulement
   (``/etc/shadow``, ``:/etc/shadow``, POSIX ``CET-1CEST,…`` refusés) ;
   locale ``C``/``POSIX``/``ll[_TT][.charset][@modifieur]`` avec
   charset canonique (``utf8`` → ``UTF-8``), ``..`` refusé ; ``PATH``
   expurge en plus toute entrée contenant un segment ``..`` et la
   racine, replie ``//`` et le slash final, déduplique (insensible à
   la casse sous Windows).
6. **Entiers/floats géants sans ``OverflowError``** : timeout,
   ``maximum``, deadline (finitude de la somme contrôlée),
   ``remaining_s``, caps et tailles ``10**400`` refusés en
   ``ValidationError`` propre, jamais en exception d'arithmétique.
   Idem chaînes à surrogates isolés (``UnicodeEncodeError`` rattrapée).

Constantes inchangées, alignées oracle ``p0_mlt`` (timeout ]0, 3600] s,
stdout 8 Mio, stderr 16 Mio, dur 64 Mio/flux, sortie 8 Gio/64 Gio,
stdin 1 Mio/16 Mio). Erreurs à code stable, sans recopier la valeur
refusée. Skill : ``vibe-coding-security-audit`` points 1/4, 13, 20.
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
    "MAX_INPUT_BYTES", "PROBE_MAX_STREAM_BYTES", "MAX_CAP_BYTES",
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
PROBE_MAX_STREAM_BYTES = 64 * 1024
# Plus grand plafond oracle (fichier de sortie) : aucun appelant de
# validate_cap ne peut élargir une borne au-delà, même via maximum.
MAX_CAP_BYTES = MAX_OUTPUT_FILE_BYTES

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
    """Timeout dans ``]0, maximum]`` s, ``maximum`` lui-même ≤ 3600."""
    cap = _finite_number(maximum, "invalid_timeout")
    if not 0 < cap <= MAX_TIMEOUT_S:
        raise ValidationError("invalid_timeout")
    timeout = _finite_number(value, "invalid_timeout")
    if not 0 < timeout <= cap:
        raise ValidationError("invalid_timeout")
    return timeout


def validate_cap(value, *, maximum: int) -> int:
    """Plafond en octets : entier strict dans ``]0, maximum]``.

    ``maximum`` est lui-même plafonné à ``MAX_CAP_BYTES`` (64 Gio) :
    ``validate_cap(10**12, maximum=10**12)`` est refusé, le plafond
    n'est pas élargissable par l'appelant. Entiers géants comparés
    sans conversion float, donc sans ``OverflowError``.
    """
    if isinstance(maximum, bool) or not isinstance(maximum, int) \
            or not 0 < maximum <= MAX_CAP_BYTES:
        raise ValidationError("invalid_output_cap")
    if isinstance(value, bool) or not isinstance(value, int) \
            or not 0 < value <= maximum:
        raise ValidationError("invalid_output_cap")
    return value


@dataclass(frozen=True)
class ProcessSpec:
    """Bornes validées d'un processus externe, figées à la construction."""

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


def _check_spec(spec) -> ProcessSpec:
    if not isinstance(spec, ProcessSpec):
        raise ValidationError("invalid_output_cap")
    return spec


def check_input_size(payload, spec: ProcessSpec) -> int:
    """Taille stdin (str UTF-8 ou bytes) bornée par ``spec`` ; retourne n."""
    _check_spec(spec)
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
    """Taille du fichier produit, à surveiller pendant l'exécution.

    Un entier géant (``10**400``) donne ``output_too_large``, pas un
    ``OverflowError`` : aucune conversion float sur ce chemin.
    """
    _check_spec(spec)
    if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) \
            or size_bytes < 0:
        raise ValidationError("invalid_output_cap")
    if size_bytes > spec.max_output_file_bytes:
        raise ValidationError("output_too_large")
    return size_bytes


# --------------------------------------------------------------- chemins purs
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_DRIVE_ABS = re.compile(r"^([A-Za-z]):[/\\]")


def _normalize_abs_path(value, code: str, *, reject_query: bool) -> str:
    """Chemin absolu non-racine normalisé, ou ``ValidationError(code)``.

    Refuse relatif, ``./``, ``~``, UNC (``//``/``\\\\``), racine ``/``
    ou ``C:\\``, et tout segment ``..`` (séparateurs ``/`` et ``\\``
    confondus : un ``..\\`` est un traversal sous Windows, un nom
    piégé sous POSIX). Replie segments vides et ``.`` ; l'hôte passe
    un chemin déjà résolu, pas une expression à résoudre ici.
    """
    if not isinstance(value, str) or not value \
            or value != value.strip() or _CONTROL.search(value) \
            or value.startswith(("~", "//", "\\\\")) \
            or (reject_query and ("?" in value or "#" in value)):
        raise ValidationError(code)
    if value.startswith("/"):
        segments = re.split(r"[/\\]", value)
        if ".." in segments:
            raise ValidationError(code)
        kept = [seg for seg in segments if seg not in ("", ".")]
        if not kept:  # "/" (ou "/." ) : racine refusée
            raise ValidationError(code)
        return "/" + "/".join(kept)
    drive = _DRIVE_ABS.match(value)
    if drive:
        segments = re.split(r"[/\\]", value[2:])
        if ".." in segments:
            raise ValidationError(code)
        kept = [seg for seg in segments if seg not in ("", ".")]
        if not kept:  # "C:\\" : racine de lecteur refusée
            raise ValidationError(code)
        sep = "\\" if "\\" in value else "/"
        return drive.group(1).upper() + ":" + sep + sep.join(kept)
    raise ValidationError(code)


def validate_watch_files(watch_files, spec: ProcessSpec) -> tuple:
    """Normalise ``[(chemin, plafond), ...]`` pour la surveillance.

    Chemin absolu non-racine sans ``..`` (voir
    :func:`_normalize_abs_path`) : un chemin relatif se résoudrait
    contre le cwd de l'hôte, pas celui de l'enfant — plafond appliqué
    au mauvais fichier. Plafond borné par ``spec``, doublons détectés
    après normalisation, listes démesurées refusées. Aucun accès
    disque : l'existence relève de l'hôte.
    """
    _check_spec(spec)
    if watch_files is None:
        return ()
    if isinstance(watch_files, (str, bytes, dict)) \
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
        path = _normalize_abs_path(path, "invalid_watch_files",
                                   reject_query=False)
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
# TZ : formes fermées seulement. Zone/Ville[/Sous-zone], segments
# capitalisés (Europe/Brussels, America/Port-au-Prince,
# America/North_Dakota/New_Salem) ; pas de chemin, pas de POSIX.
_TZ_ZONE = re.compile(
    r"^[A-Z][A-Za-z]+(?:/[A-Z][A-Za-z0-9_+\-]*){1,2}$")
# Plages tzdb réelles : Etc/GMT+12 … Etc/GMT-14.
_TZ_ETC = re.compile(
    r"^Etc/(?:UTC|GMT|GMT\+(?:[0-9]|1[0-2])|GMT-(?:[0-9]|1[0-4]))$")
# Locale : C/POSIX ou ll[_TT][.charset][@modifieur], casse stricte
# (langue minuscule, territoire majuscule), charset canonisé ensuite.
_LOCALE = re.compile(
    r"^([a-z]{2,3})(?:_([A-Z]{2}|[0-9]{3}))?"
    r"(?:\.([A-Za-z0-9][A-Za-z0-9\-]*))?(?:@([a-z]+))?$")
_PATHEXT_SEG = re.compile(r"^\.[A-Za-z0-9]+$")


def _utf8_len(value: str) -> int:
    try:
        return len(value.encode("utf-8"))
    except UnicodeEncodeError:  # surrogates isolés
        raise ValidationError("invalid_environment") from None


def _check_env_value(value) -> str:
    if not isinstance(value, str) or not value \
            or _CONTROL.search(value) \
            or _utf8_len(value) > _MAX_ENV_VALUE_BYTES:
        raise ValidationError("invalid_environment")
    return value


def _normalize_tz(value: str) -> str:
    if value in ("UTC", "GMT"):
        return value
    if value.startswith("Etc/"):
        # Pas de repli sur le motif Zone/Ville générique, qui
        # accepterait Etc/GMT+15 ou Etc/NimporteQuoi.
        if _TZ_ETC.match(value):
            return value
        raise ValidationError("invalid_environment")
    if _TZ_ZONE.match(value):
        return value
    raise ValidationError("invalid_environment")


def _normalize_locale(value: str) -> str:
    if value in ("C", "POSIX"):
        return value
    if value in ("C.UTF-8", "C.utf8", "C.UTF8"):
        return "C.UTF-8"
    match = _LOCALE.match(value)
    if not match:
        raise ValidationError("invalid_environment")
    lang, territory, charset, modifier = match.groups()
    normalized = lang
    if territory:
        normalized += "_" + territory
    if charset:
        normalized += "." + ("UTF-8" if charset.upper() in
                             ("UTF8", "UTF-8") else charset.upper())
    if modifier:
        normalized += "@" + modifier
    return normalized


def _normalize_pathext(value: str) -> str:
    kept: list[str] = []
    for segment in value.split(";"):
        segment = segment.strip().upper()
        if _PATHEXT_SEG.match(segment) and segment not in kept:
            kept.append(segment)
    if not kept:
        raise ValidationError("invalid_environment")
    return ";".join(kept)


def _normalize_comspec(value: str) -> str:
    """COMSPEC : chemin absolu non-UNC vers ``cmd.exe`` seulement."""
    normalized = _normalize_abs_path(value, "invalid_environment",
                                     reject_query=True)
    basename = re.split(r"[/\\]", normalized)[-1]
    if basename.lower() != "cmd.exe":
        raise ValidationError("invalid_environment")
    return normalized


def _validate_job_dir(value: str) -> str:
    """Dossier de job : absolu, jamais racine, ``~``, relatif ou ``..``."""
    return _normalize_abs_path(value, "invalid_environment",
                               reject_query=True)


def _sanitize_path(value: str, windows: bool) -> str:
    """PATH expurgé/normalisé : entrées absolues non-racine sans ``..``.

    Vides, ``.``, relatives, ``~``, UNC, racine et toute entrée
    contenant un segment ``..`` sont retirées (jamais résolues
    lexicalement : ``/usr/bin/../evil`` disparaît, il ne devient pas
    ``/usr/evil``). ``//`` et slash final repliés, doublons retirés
    (insensible à la casse sous Windows).
    """
    sep = ";" if windows else ":"
    kept: list[str] = []
    seen: set[str] = set()
    for entry in value.split(sep):
        entry = entry.strip()
        if not entry or _CONTROL.search(entry):
            continue
        try:
            normalized = _normalize_abs_path(
                entry, "invalid_environment", reject_query=False)
        except ValidationError:
            continue
        key = normalized.lower() if windows else normalized
        if key in seen:
            continue
        seen.add(key)
        kept.append(normalized)
    return sep.join(kept)


def _parent_normalized(name: str, value) -> str | None:
    """Valeur parent héritable normalisée, ou ``None`` si abandonnée.

    Même rigueur que l'extra (dossiers, TZ, locale, COMSPEC,
    PATHEXT, SystemRoot/WINDIR) mais abandon silencieux au lieu
    d'erreur : le parent est l'environnement de l'hôte, pas une
    entrée à refuser en bloc — l'extra hôte peut toujours fournir la
    valeur de job correcte par-dessus.
    """
    if not isinstance(value, str) or not value \
            or _CONTROL.search(value):
        return None
    try:
        if _utf8_len(value) > _MAX_ENV_VALUE_BYTES:
            return None
        if name in ("TEMP", "TMP", "TMPDIR", "SystemRoot", "SYSTEMROOT",
                    "WINDIR"):
            return _validate_job_dir(value)
        if name in ("LANG", "LC_ALL", "LC_CTYPE"):
            return _normalize_locale(value)
        if name == "TZ":
            return _normalize_tz(value)
        if name == "COMSPEC":
            return _normalize_comspec(value)
        if name == "PATHEXT":
            return _normalize_pathext(value)
    except ValidationError:
        return None
    return None


def build_child_env(parent, *, extra=None,
                    default_path: str = "/usr/bin:/bin") -> dict:
    """Environnement enfant minimal depuis le mapping ``parent`` injecté.

    Allowlist stricte des deux côtés. Parent : ``HOME`` jamais hérité,
    secrets/hooks abandonnés, valeurs héritées validées et normalisées
    (``TEMP``/``TMPDIR``/``TZ``/``COMSPEC``/locale/``PATHEXT``/
    ``SystemRoot`` — invalides abandonnées, jamais verbatim), ``PATH``
    expurgé avec repli sur ``default_path``. ``default_path`` est
    validé même si le ``PATH`` parent suffit (fail-closed, pas de
    valeur piégée en réserve). Extra : ``None`` ou ``dict`` strict
    (falsy non-dict refusé), allowlist exacte casse comprise, valeurs
    fermées headless, dossiers de job absolus, TZ/locale canoniques.
    Toute clé d'ajout hors allowlist est refusée, pas ignorée.
    """
    if not isinstance(parent, dict):
        raise ValidationError("invalid_environment")
    if extra is not None and not isinstance(extra, dict):
        raise ValidationError("invalid_environment")
    windows = any(k in parent for k in ("SystemRoot", "SYSTEMROOT",
                                         "WINDIR"))
    if not _sanitize_path(_check_env_value(default_path), windows):
        raise ValidationError("invalid_environment")
    env: dict[str, str] = {}
    for name in _ENV_PARENT_ALLOWLIST:
        if name == "PATH":
            continue
        normalized = _parent_normalized(name, parent.get(name))
        if normalized is not None:
            # SystemRoot/SYSTEMROOT : une seule forme canonique gardée,
            # première valeur *valide* gagnante.
            env.setdefault("SystemRoot" if name == "SYSTEMROOT" else name,
                           normalized)
    parent_path = parent.get("PATH")
    env["PATH"] = ""
    if isinstance(parent_path, str) and parent_path \
            and not _CONTROL.search(parent_path):
        try:
            if _utf8_len(parent_path) <= _MAX_ENV_VALUE_BYTES:
                env["PATH"] = _sanitize_path(parent_path, windows)
        except ValidationError:
            env["PATH"] = ""
    if not env["PATH"]:
        # Repli expurgé dans le séparateur de la plateforme détectée.
        env["PATH"] = _sanitize_path(_check_env_value(default_path),
                                     windows)
    if not env["PATH"]:
        raise ValidationError("invalid_environment")
    if extra:
        # Confinement par groupe : si l'hôte fournit un temp (ou une
        # locale) de job, les clés parent du même groupe ne survivent
        # pas — sinon TEMP parent contournerait TMPDIR de job sous
        # Windows, et LC_ALL parent écraserait LANG de job.
        for group in ({"TEMP", "TMP", "TMPDIR"},
                      {"LANG", "LC_ALL", "LC_CTYPE", "LC_NUMERIC"}):
            if group & extra.keys():
                for name in group - extra.keys():
                    env.pop(name, None)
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
            elif name in ("LANG", "LC_ALL", "LC_CTYPE"):
                try:
                    env[name] = _normalize_locale(value)
                except ValidationError:
                    raise ValidationError(
                        "env_extra_value_refused") from None
            elif name == "TZ":
                try:
                    env[name] = _normalize_tz(value)
                except ValidationError:
                    raise ValidationError(
                        "env_extra_value_refused") from None
            else:
                env[name] = value
    return env


# ------------------------------------------------------------------ streaming
class StreamCaps:
    """Comptabilité des plafonds stdout/stderr en streaming (modèle pur).

    Inchangé depuis v1 : mémoire conservée ≤ plafond même pour un
    chunk géant unique, dépassement signalé dès le chunk fautif, état
    terminal ensuite. L'hôte doit continuer à lire par chunks bornés
    (64 Kio dans ``_proc``) : ceci borne la mémoire *conservée*, pas
    le chunk déjà lu.
    """

    def __init__(self, spec: ProcessSpec) -> None:
        _check_spec(spec)
        self._limits = {"stdout": spec.max_stdout_bytes,
                        "stderr": spec.max_stderr_bytes}
        self._kept = {"stdout": bytearray(), "stderr": bytearray()}
        self._totals = {"stdout": 0, "stderr": 0}
        self.overflow_stream: str | None = None

    def _check_stream(self, stream) -> None:
        if not isinstance(stream, str) or stream not in self._limits:
            raise ValidationError("invalid_output_cap")

    def feed(self, stream: str, chunk) -> None:
        self._check_stream(stream)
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
        self._check_stream(stream)
        return bytes(self._kept[stream])

    def total(self, stream: str) -> int:
        self._check_stream(stream)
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
    """Pré-contrôle complet avant spawn : spec + env + stdin + surveillance."""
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
    """Deadline finie garantie.

    ``now``/timeout validés finis, et finitude de la somme contrôlée
    en défense : une deadline ``inf``/``NaN`` rendrait toute
    comparaison fausse et désactiverait la borne.
    """
    now = _finite_number(now_monotonic, "invalid_timeout")
    deadline = now + validate_timeout(timeout_s)
    if not math.isfinite(deadline):
        raise ValidationError("invalid_timeout")
    return deadline


def remaining_s(deadline, now_monotonic) -> float:
    """Secondes restantes ≥ 0 ; entrées et différence finies exigées."""
    end = _finite_number(deadline, "invalid_timeout")
    now = _finite_number(now_monotonic, "invalid_timeout")
    remaining = end - now
    if not math.isfinite(remaining):
        raise ValidationError("invalid_timeout")
    return max(0.0, remaining)
