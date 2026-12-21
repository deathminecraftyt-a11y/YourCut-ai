"""Prototype garde fetch JWKS — logique pure, transport injecté, aucun réseau.

Zone séparée, **aucun câblage produit** (voir
``docs/catalogue/jwks-fetch-gate.md``). Ferme la « surface réseau nouvelle »
de ``plan-corrections-qa-a1.md`` §1 et le non-vérifié fetch de
``approval-verifier-v2.md`` (HTTPS, timeout 3 s, réponse ≤ 64 Kio,
redirections) sous forme de garde testable sans réseau réel :

- **issuer épinglé** : l'URL JWKS est construite depuis la constante
  ``ISSUER_PINNED`` (même valeur que le vérificateur v2) et un chemin fixe
  validé ; aucun autre issuer, aucun ``http``, aucun userinfo/query/fragment
  n'est accepté, y compris via un paramètre constructeur. Changer d'issuer
  = changer le code, jamais l'environnement/la config au point d'appel.
- **timeout total** : 3 s de bout en bout sur horloge monotone injectée,
  vérifié avant l'appel transport, à son retour et entre chaque chunk ;
  un résultat arrivé après l'échéance est jeté, même valide. La garde ne
  peut pas interrompre un transport bloqué : le contrat transport exige
  qu'il applique ``request.timeout_seconds`` à ses sockets (voir doc) ;
  la garde borne ce qu'elle *accepte*, le transport borne ce qu'il *attend*.
- **taille bornée en streaming** : corps lu par chunks, cumul > 64 Kio =
  abandon immédiat sans consommer la suite ; ``Content-Length`` annoncé
  > borne refusé avant lecture, incohérent avec le réel refusé après.
  ``Content-Encoding`` autre qu'identité refusé (pas de décompression
  non bornée ici), ``Content-Type`` JSON/JWK-set exigé.
- **redirections refusées** : tout statut 3xx est un refus, même
  same-origin HTTPS (choix strict du plan : « refusées ou URL finale
  contrôlée ») ; un ``final_url`` rapporté différent de l'URL épinglée
  (downgrade HTTPS→HTTP, cross-origin, chemin altéré) est refusé aussi.
  Seul 200 sert.
- **JSON borné** : UTF-8 strict sans BOM, clés dupliquées et constantes
  ``NaN``/``Infinity`` refusées, profondeur ≤ 16 contrôlée par scan
  itératif avant ``json.loads`` (un ``[[[[…`` de 64 Kio ne doit pas
  dépendre de ``RecursionError``), ``keys`` liste de 1 à 256 entrées
  (aligné ``JWKS_MAX_ENTRIES`` v2 ; le filtrage Ed25519 et le plafond de
  retenues restent au vérificateur, la garde ne pré-filtre pas un JWKS
  mixte), nœuds JSON bornés.
- **cooldown / single-flight** (sémantique D6 du v2, au niveau fetch) :
  tout essai tenté — succès ou échec — pose l'horodatage monotone de
  référence ; aucun nouvel essai transport avant +60 s. Pendant le
  cooldown, le dernier succès est resservi (copie) si le dernier essai a
  réussi, sinon refus codé — jamais de stale-if-error : un cache dont le
  dernier essai a échoué n'est pas servi. Appels concurrents : un seul
  essai transport, les autres attendent (borné par le timeout) puis
  relisent l'état ; réentrée du transport refusée codée, pas de deadlock.
  La garde n'a **pas** de TTL de cache propre : passé le cooldown, chaque
  ``fetch()`` retente le transport, pour ne pas masquer le refresh forcé
  sur ``kid`` inconnu du vérificateur (double cache = rotation invisible).

Erreurs : :class:`JwksFetchError` codée, alignée v2 —
``approval_jwks_unavailable`` (transport, statut, redirection, timeout,
cooldown, horloge) ou ``approval_jwks_invalid`` (taille, type de contenu,
JSON, forme). Messages génériques : ni URL de redirection, ni corps, ni
en-tête, ni exception transport ne fuitent dans le message ; ``reason``
est un identifiant interne stable, sans donnée distante.

Aucun import réseau ici (pas d'``urllib``/``socket``) : le transport est
injecté, les tests n'ouvrent aucune connexion.
"""
from __future__ import annotations

import copy
import json
import math
import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Optional
from urllib.parse import urlsplit

# Même constante que approval_verifier_v2.ISSUER_PINNED, recopiée pour ne
# créer aucun couplage d'import entre prototypes ; l'égalité est à prouver
# par test au câblage (constante source unique, plan-corrections §5).
ISSUER_PINNED = "https://quantum-mcp-nlox.vercel.app"
# Chemin conventionnel ; l'émetteur réel (lot C) n'existe pas encore, ce
# chemin est à confirmer contre lui avant tout câblage.
JWKS_PATH_DEFAULT = "/.well-known/jwks.json"

FETCH_TIMEOUT_SECONDS = 3.0
FETCH_MAX_BYTES = 64 * 1024
FETCH_COOLDOWN_SECONDS = 60.0
JWKS_MAX_ENTRIES = 256  # aligné approval_verifier_v2
JSON_MAX_DEPTH = 16
JSON_MAX_NODES = 8192
MAX_CHUNKS = 4096
MAX_HEADERS = 64
_HEADER_VALUE_MAX = 2048
_ALLOWED_CONTENT_TYPES = frozenset(
    {"application/json", "application/jwk-set+json"})
_ALLOWED_CHARSETS = frozenset({"utf-8", "us-ascii"})
_PATH_RE = re.compile(r"^/[A-Za-z0-9._~/-]+$")


class JwksFetchError(Exception):
    """Refus typé ; ``code`` est le contrat stable, sans donnée distante."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__("JWKS indisponible" if code.endswith("unavailable")
                         else "JWKS invalide")
        self.code = code
        self.reason = reason


def _unavailable(reason: str) -> JwksFetchError:
    return JwksFetchError("approval_jwks_unavailable", reason)


def _invalid(reason: str) -> JwksFetchError:
    return JwksFetchError("approval_jwks_invalid", reason)


@dataclass(frozen=True)
class FetchRequest:
    """Requête remise au transport injecté. Aucun secret, aucun cookie."""

    url: str
    method: str
    headers: tuple  # tuple[tuple[str, str], ...], figés par la garde
    timeout_seconds: float  # budget total restant, à appliquer aux sockets
    max_bytes: int  # borne à ne pas dépasser côté transport non plus
    follow_redirects: bool  # toujours False : 3xx = réponse, pas un suivi


@dataclass(frozen=True)
class FetchResponse:
    """Réponse attendue du transport injecté (duck-typing toléré).

    ``body`` : ``bytes`` ou itérable de chunks ``bytes`` (streaming borné
    par la garde). ``headers`` : mapping ou itérable de paires.
    ``final_url`` : URL finale si le transport la connaît ; différente de
    l'URL demandée = refus. Un transport qui suit les redirections sans
    rapporter ``final_url`` viole le contrat (non vérifiable ici).
    """

    status: int
    headers: Any
    body: Any
    final_url: Optional[str] = None


def build_jwks_url(issuer: str = ISSUER_PINNED,
                   jwks_path: str = JWKS_PATH_DEFAULT) -> str:
    """URL JWKS épinglée, ou ``ValueError``. Aucune normalisation silencieuse."""
    if type(issuer) is not str or issuer != ISSUER_PINNED:
        raise ValueError("issuer non épinglé refusé")
    parts = urlsplit(issuer)
    if (parts.scheme != "https" or not parts.hostname
            or parts.username or parts.password or parts.query
            or parts.fragment or parts.path not in ("", "/")):
        raise ValueError("issuer épinglé malformé")
    if (type(jwks_path) is not str or not _PATH_RE.match(jwks_path)
            or ".." in jwks_path or "//" in jwks_path
            or jwks_path.endswith("/")):
        raise ValueError("chemin JWKS refusé")
    return issuer + jwks_path


def _check_depth(text: str) -> None:
    """Profondeur d'imbrication JSON, scan itératif conscient des chaînes."""
    depth = 0
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "[{":
            depth += 1
            if depth > JSON_MAX_DEPTH:
                raise _invalid("json_too_deep")
        elif char in "]}":
            depth -= 1
            if depth < 0:
                raise _invalid("json_malformed")


def _count_nodes(document: Any) -> None:
    stack = [document]
    count = 0
    while stack:
        node = stack.pop()
        count += 1
        if count > JSON_MAX_NODES:
            raise _invalid("json_too_many_nodes")
        if isinstance(node, dict):
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)


def _no_duplicates(pairs: list) -> dict:
    document = {}
    for key, value in pairs:
        if key in document:
            raise _invalid("json_duplicate_key")
        document[key] = value
    return document


def parse_bounded_jwks(body: bytes) -> dict:
    """Corps JWKS borné → dict, ou :class:`JwksFetchError` codée.

    Ne filtre aucune clé : forme globale et bornes seulement, le filtrage
    Ed25519/mixte appartient au vérificateur (``parse_jwks`` v2).
    """
    if type(body) is not bytes:
        raise _invalid("body_type")
    if len(body) > FETCH_MAX_BYTES:
        raise _invalid("body_too_large")
    if body.startswith(b"\xef\xbb\xbf"):
        raise _invalid("body_bom")
    try:
        text = body.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise _invalid("body_not_utf8") from None
    _check_depth(text)

    def _reject_constant(_name: str) -> Any:
        raise _invalid("json_constant")

    try:
        document = json.loads(text, object_pairs_hook=_no_duplicates,
                              parse_constant=_reject_constant)
    except JwksFetchError:
        raise
    except (ValueError, RecursionError):
        raise _invalid("json_malformed") from None
    _count_nodes(document)
    if type(document) is not dict:
        raise _invalid("jwks_not_object")
    keys = document.get("keys")
    if type(keys) is not list or not 1 <= len(keys) <= JWKS_MAX_ENTRIES:
        raise _invalid("jwks_keys_shape")
    return document


def _normalize_headers(headers: Any) -> dict:
    if headers is None:
        raise _unavailable("headers_missing")
    if isinstance(headers, Mapping):
        pairs = list(headers.items())
    elif isinstance(headers, Iterable) and not isinstance(
            headers, (str, bytes)):
        try:
            pairs = list(headers)
        except Exception:
            raise _unavailable("headers_type") from None
    else:
        raise _unavailable("headers_type")
    if len(pairs) > MAX_HEADERS:
        raise _unavailable("headers_too_many")
    normalized: dict = {}
    for pair in pairs:
        if not (isinstance(pair, (tuple, list)) and len(pair) == 2):
            raise _unavailable("headers_type")
        name, value = pair
        if type(name) is not str or type(value) is not str:
            raise _unavailable("headers_type")
        name = name.strip().lower()
        value = value.strip()
        if (not name or len(value) > _HEADER_VALUE_MAX
                or any(ord(c) < 0x20 or ord(c) == 0x7F for c in value)):
            raise _unavailable("headers_value")
        if name in normalized and normalized[name] != value:
            raise _unavailable("headers_conflicting_duplicate")
        normalized[name] = value
    return normalized


def _check_content_headers(headers: dict, max_bytes: int) -> Optional[int]:
    """Valide type/encodage/longueur annoncée ; rend la longueur ou None."""
    content_type = headers.get("content-type")
    if content_type is None:
        raise _invalid("content_type_missing")
    parts = [part.strip() for part in content_type.split(";")]
    if parts[0].lower() not in _ALLOWED_CONTENT_TYPES:
        raise _invalid("content_type_refused")
    for parameter in parts[1:]:
        if not parameter:
            continue
        name, sep, value = parameter.partition("=")
        if not sep or name.strip().lower() != "charset":
            raise _invalid("content_type_parameter")
        if value.strip().strip('"').lower() not in _ALLOWED_CHARSETS:
            raise _invalid("content_type_charset")
    encoding = headers.get("content-encoding")
    if encoding is not None and encoding.lower() != "identity":
        raise _invalid("content_encoding_refused")
    declared = headers.get("content-length")
    if declared is None:
        return None
    if not declared.isdigit():
        raise _invalid("content_length_malformed")
    length = int(declared)
    if length > max_bytes:
        raise _invalid("body_too_large_announced")
    return length


class JwksFetchGate:
    """Garde fetch JWKS : un essai borné, cooldown, single-flight.

    ``transport`` : callable ``FetchRequest -> FetchResponse`` injecté,
    seul endroit où du réseau pourrait exister au câblage ; il doit
    appliquer ``timeout_seconds``, ne pas suivre les redirections, ne pas
    décompresser, et rapporter ``final_url``. ``monotonic_clock`` :
    callable monotone injectée (distincte de l'horloge murale des claims).
    """

    def __init__(self, transport: Callable[[FetchRequest], Any], *,
                 issuer: str = ISSUER_PINNED,
                 jwks_path: str = JWKS_PATH_DEFAULT,
                 timeout_seconds: float = FETCH_TIMEOUT_SECONDS,
                 max_bytes: int = FETCH_MAX_BYTES,
                 cooldown_seconds: float = FETCH_COOLDOWN_SECONDS,
                 monotonic_clock: Callable[[], float] = time.monotonic
                 ) -> None:
        if not callable(transport):
            raise ValueError("transport non callable")
        # Bornes anti-affaiblissement : un câblage peut durcir les
        # constantes décidées (timeout plus court, cooldown plus long,
        # taille plus petite), jamais les relâcher.
        if not callable(monotonic_clock):
            raise ValueError("horloge monotone non callable")
        if (type(timeout_seconds) not in (int, float)
                or isinstance(timeout_seconds, bool)
                or not math.isfinite(timeout_seconds)
                or not 0 < timeout_seconds <= FETCH_TIMEOUT_SECONDS):
            raise ValueError("timeout hors bornes")
        if type(max_bytes) is not int or not 1024 <= max_bytes <= FETCH_MAX_BYTES:
            raise ValueError("taille max hors bornes")
        if (type(cooldown_seconds) not in (int, float)
                or isinstance(cooldown_seconds, bool)
                or not math.isfinite(cooldown_seconds)
                or not FETCH_COOLDOWN_SECONDS <= cooldown_seconds <= 3600):
            raise ValueError("cooldown hors bornes")
        self._url = build_jwks_url(issuer, jwks_path)
        self._transport = transport
        self._timeout = float(timeout_seconds)
        self._max_bytes = max_bytes
        self._cooldown = float(cooldown_seconds)
        self._clock = monotonic_clock
        self._lock = threading.Lock()
        self._owner_thread: Optional[int] = None
        self._cache: Optional[dict] = None
        self._last_attempt_at: Optional[float] = None
        self._last_attempt_succeeded = False
        self._last_clock_seen: Optional[float] = None
        self._fetch_count = 0

    @property
    def url(self) -> str:
        return self._url

    @property
    def fetch_count(self) -> int:
        """Essais transport tentés (succès ou échec), pour preuves/tests."""
        return self._fetch_count

    def __call__(self) -> dict:
        """Forme source JWKS zéro-arg (compatibilité de forme, non câblé)."""
        return self.fetch()

    def _now(self) -> float:
        try:
            value = self._clock()
        except Exception:
            raise _unavailable("clock_failed") from None
        if (type(value) not in (int, float) or isinstance(value, bool)
                or not math.isfinite(value)):
            raise _unavailable("clock_invalid")
        value = float(value)
        if self._last_clock_seen is not None and value < self._last_clock_seen:
            raise _unavailable("clock_not_monotonic")
        self._last_clock_seen = value
        return value

    def fetch(self) -> dict:
        """JWKS dict (copie), ou refus codé. Jamais d'exception brute."""
        if self._owner_thread == threading.get_ident():
            raise _unavailable("reentrant_fetch")
        with self._lock:
            self._owner_thread = threading.get_ident()
            try:
                return self._fetch_locked()
            finally:
                self._owner_thread = None

    def _fetch_locked(self) -> dict:
        now = self._now()
        if (self._last_attempt_at is not None
                and now - self._last_attempt_at < self._cooldown):
            if self._last_attempt_succeeded and self._cache is not None:
                return copy.deepcopy(self._cache)
            raise _unavailable("cooldown")
        # Tout essai tenté pose la référence du cooldown, succès ou échec,
        # dès le départ : un transport lent ne rouvre pas la fenêtre.
        self._last_attempt_at = now
        self._last_attempt_succeeded = False
        self._fetch_count += 1
        deadline = now + self._timeout
        request = FetchRequest(
            url=self._url,
            method="GET",
            headers=(("Accept", "application/jwk-set+json, application/json"),
                     ("Accept-Encoding", "identity")),
            timeout_seconds=self._timeout,
            max_bytes=self._max_bytes,
            follow_redirects=False,
        )
        try:
            response = self._transport(request)
        except JwksFetchError:
            raise _unavailable("transport_failed") from None
        except Exception:
            # TimeoutError/OSError/… : rabattu, rien de l'exception ne fuit.
            raise _unavailable("transport_failed") from None
        document = self._validate_response(response, deadline)
        if self._now() > deadline:
            raise _unavailable("timeout_total")
        self._cache = document
        self._last_attempt_succeeded = True
        return copy.deepcopy(document)

    def _validate_response(self, response: Any, deadline: float) -> dict:
        if self._now() > deadline:
            raise _unavailable("timeout_total")
        status = getattr(response, "status", None)
        if type(status) is not int:
            raise _unavailable("status_type")
        if 300 <= status < 400:
            raise _unavailable("redirect_refused")
        if status != 200:
            raise _unavailable("status_refused")
        final_url = getattr(response, "final_url", None)
        if final_url is not None and final_url != self._url:
            raise _unavailable("final_url_not_pinned")
        headers = _normalize_headers(getattr(response, "headers", None))
        declared = _check_content_headers(headers, self._max_bytes)
        body = self._read_body(getattr(response, "body", None), deadline)
        if declared is not None and declared != len(body):
            raise _invalid("content_length_mismatch")
        if len(body) > FETCH_MAX_BYTES:
            # max_bytes constructeur peut dépasser la borne JSON du parseur ;
            # le parseur reste l'autorité finale sur la taille acceptée.
            raise _invalid("body_too_large")
        return parse_bounded_jwks(body)

    def _read_body(self, body: Any, deadline: float) -> bytes:
        if isinstance(body, (bytes, bytearray, memoryview)):
            data = bytes(body)
            if len(data) > self._max_bytes:
                raise _invalid("body_too_large")
            return data
        if body is None or isinstance(body, (str, Mapping)):
            raise _invalid("body_type")
        try:
            iterator = iter(body)
        except TypeError:
            raise _invalid("body_type") from None
        chunks: list = []
        total = 0
        for _ in range(MAX_CHUNKS + 1):
            if self._now() > deadline:
                raise _unavailable("timeout_total")
            try:
                chunk = next(iterator)
            except StopIteration:
                break
            except Exception:
                raise _unavailable("transport_failed") from None
            if self._now() > deadline:
                raise _unavailable("timeout_total")
            if not isinstance(chunk, (bytes, bytearray, memoryview)):
                raise _invalid("chunk_type")
            total += len(chunk)
            if total > self._max_bytes:
                # Abandon immédiat : la suite du flux n'est pas consommée.
                raise _invalid("body_too_large")
            chunks.append(bytes(chunk))
        else:
            raise _invalid("too_many_chunks")
        return b"".join(chunks)
