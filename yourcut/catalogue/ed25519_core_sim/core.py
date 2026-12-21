"""Simulation d'extraction ``core/ed25519.py`` — vérification seule.

Prototype catalogue (zone ``ed25519_core_sim``), **aucun câblage produit**.
Il simule le module partagé visé par le lot A1.1 / porte G3 de
``docs/catalogue/plan-corrections-qa-a1.md`` : extraire la vérification
Ed25519 de ``yourcut/engines/voice/consent.py`` (et du prototype
``approval_verifier_v2``) vers un core unique, en corrigeant au passage
les défauts prouvés par reproduction le 2026-12-21 :

1. **Contrat de types** : ``consent._ed25519_verify`` lève ``TypeError``
   sur ``public=None``/``signature=None``/``int`` (``len()`` sans garde),
   sur ``message`` non-bytes (concaténation du hash) et sur
   ``signature=memoryview`` (``memoryview + bytes``), alors qu'il accepte
   ``memoryview`` pour la clé et le message. Ici : toute entrée malformée,
   types compris, rend ``False`` — jamais d'exception.
2. **``x == 0`` et bit de signe** : dans ``consent._decode_point`` le
   contrôle ``x == 0 and sign`` est testé **après** ``x = _Q - x``, donc
   mort (``x`` vaut alors ``_Q``, jamais 0) ; les encodages ``y=1, signe=1``
   et ``y=q-1, signe=1`` sont acceptés par le décodeur et ne sont rattrapés
   que par le test small-order en aval. Ici le contrôle précède le
   retournement, et le ré-encodage canonique est comparé aux octets reçus.
3. **Small-order / ordre mixte** : ``consent`` ne teste que ``[8]P`` ;
   un point d'ordre mixte (composante d'ordre premier + torsion) passe.
   Ici ``A`` et ``R`` doivent être dans le sous-groupe d'ordre premier :
   non-identité et ``[L]P == identité`` (comme ``approval_verifier_v2``).

**Aucun mint, aucune signature, aucune seed dans ce module** : ni
``sign`` ni dérivation de clé publique depuis une seed. Le signataire
(consentement voix, émetteur d'approbation) reste hors du core de
vérification ; dans ce prototype il vit uniquement dans
``tests/fixtures_test_only.py`` (TEST ONLY). Ainsi le code MCP qui
importera le core ne pourra pas signer, même par accident (garde G3 :
``ed25519_sign``/``_scalarmult``/``_B`` absents de ``yourcut/mcp/``).

Équation : cofactorless RFC 8032, ``[S]B == R + [k]A`` avec
``k = SHA-512(R || A || M) mod L`` et ``S < L``. Plus stricte que
ZIP215 : une signature ZIP215-valide à ``A``/``R`` hors sous-groupe est
refusée ici — c'est voulu (émetteur de confiance, fail-closed), pas une
preuve formelle. Données publiques uniquement ; le scalarmult Python
n'est pas à temps constant (risque faible : aucun secret manipulé).
"""
from __future__ import annotations

import hashlib
from typing import Any, Optional

__all__ = [
    "Ed25519PublicKey",
    "ed25519_validate_public_key",
    "ed25519_verify",
]

# --- Paramètres RFC 8032 ---------------------------------------------------
_P = 2 ** 255 - 19  # premier du corps
_L = 2 ** 252 + 27742317777372353535851937790883648493  # ordre du sous-groupe
_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_I = pow(2, (_P - 1) // 4, _P)  # sqrt(-1)


def _xrecover(y: int) -> int:
    """Racine ``x`` de la courbe pour ce ``y``, ou ``ValueError``.

    Rend une des deux racines (``x`` ou ``-x``) sans parité imposée ;
    l'appelant applique le bit de signe. Pour ``x == 0`` les deux racines
    coïncident : c'est là que le bit de signe doit être refusé s'il vaut 1.
    """
    xx = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P:
        x = x * _I % _P
    if (x * x - xx) % _P:
        raise ValueError("point hors courbe")
    return x


_BY = 4 * pow(5, _P - 2, _P) % _P
_BX = _xrecover(_BY)
if _BX & 1:  # point de base RFC 8032 : x pair (encodage 5866…66)
    _BX = _P - _BX
# Coordonnées étendues (X, Y, Z, T), a = -1 — même ordre que
# approval_verifier_v2. ATTENTION extraction : consent.py utilise
# (X, Y, T, Z) ; ne jamais mélanger les deux conventions.
_B = (_BX, _BY, 1, _BX * _BY % _P)
_IDENTITY = (0, 1, 1, 0)
_IDENTITY_ENCODED = bytes([1]) + bytes(31)


def _add(pt, qt):
    x1, y1, z1, t1 = pt
    x2, y2, z2, t2 = qt
    a = (y1 - x1) * (y2 - x2) % _P
    b = (y1 + x1) * (y2 + x2) % _P
    c = 2 * _D * t1 * t2 % _P
    d = 2 * z1 * z2 % _P
    e, f, g, h = (b - a) % _P, (d - c) % _P, (d + c) % _P, (b + a) % _P
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _scalarmult(pt, e: int):
    result = _IDENTITY
    while e:
        if e & 1:
            result = _add(result, pt)
        pt = _add(pt, pt)
        e >>= 1
    return result


def _encode_point(pt) -> bytes:
    x, y, z, _t = pt
    zi = pow(z, _P - 2, _P)
    ax, ay = x * zi % _P, y * zi % _P
    bits = [(ay >> i) & 1 for i in range(255)] + [ax & 1]
    return bytes(sum(bits[i * 8 + j] << j for j in range(8))
                 for i in range(32))


def _decode_point(data: bytes):
    """Décode un point **canonique** ou lève ``ValueError``.

    Canonique : 32 octets, ``y < P``, bit de signe refusé si ``x == 0``
    (contrôlé **avant** le retournement de signe — correction G3 : après
    ``x = P - x`` le test serait mort, ``x`` valant ``P``), ré-encodage
    identique aux octets d'entrée. Ne dit rien du sous-groupe : voir
    :func:`_decode_subgroup_point`.
    """
    if len(data) != 32:
        raise ValueError("point: 32 octets requis")
    y = int.from_bytes(data, "little") & ((1 << 255) - 1)
    sign = data[31] >> 7
    if y >= _P:
        raise ValueError("point non canonique")
    x = _xrecover(y)
    if x == 0 and sign:
        raise ValueError("point non canonique: signe avec x=0")
    if x & 1 != sign:
        x = _P - x
    point = (x, y, 1, x * y % _P)
    if _encode_point(point) != data:
        raise ValueError("point non canonique")
    return point


def _decode_subgroup_point(data: bytes):
    """Point canonique **dans le sous-groupe d'ordre premier**, ou refus.

    Rejette l'identité et tout point tel que ``[L]P != identité`` : couvre
    les small-order purs (ordres 1, 2, 4, 8 — torsion du cofacteur) **et**
    l'ordre mixte, qu'un test ``[8]P`` (consent actuel) ou une liste noire
    d'encodages laisseraient passer.
    """
    point = _decode_point(data)
    if data == _IDENTITY_ENCODED:
        raise ValueError("point identité refusé")
    if _encode_point(_scalarmult(point, _L)) != _IDENTITY_ENCODED:
        raise ValueError("point hors sous-groupe d'ordre premier")
    return point


# --- Contrat de types --------------------------------------------------------
def _as_bytes(value: Any) -> Optional[bytes]:
    """Snapshot ``bytes`` si ``value`` est bytes-like accepté, sinon None.

    Acceptés : ``bytes`` (sous-classes incluses, copiées), ``bytearray``
    (copié : une mutation ultérieure par l'appelant ne change rien),
    ``memoryview`` 1-D orientée octet (formats ``B``/``b``/``c``/défaut).
    Refusés : ``str``, ``int``/``bool``/``float``, ``list``/``tuple``/
    ``dict``, ``array``, objets à ``__bytes__``/``__len__``, memoryview
    multi-dimension ou non-octet, ``None``. Liste blanche explicite,
    pas de duck-typing : le contrat ne dépend pas de ce qu'un objet
    prétend savoir faire.
    """
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    if isinstance(value, memoryview):
        if value.ndim != 1 or value.format not in (None, "B", "b", "c"):
            return None
        return value.tobytes()
    return None


class Ed25519PublicKey:
    """Clé publique validée une fois (canonique + sous-groupe), réutilisable.

    Sert le chemin JWKS du vérificateur : ``parse_jwks`` valide ``A`` à la
    réception (défense en profondeur P1-a/G3) et cache cet objet ; le
    chemin ``verify`` ne repaie pas le ``[L]A`` à chaque appel. À
    l'inverse, :func:`ed25519_verify` sur octets bruts revalide ``A`` à
    chaque appel — aucune clé non pré-validée n'est crue sur parole.

    Construction uniquement via :meth:`parse` (jeton privé) : un objet
    forgé de l'extérieur ne peut pas prétendre « déjà validé » par le
    simple constructeur. Forger via ``object.__new__`` reste possible en
    processus — hors modèle de menace (qui exécute du code dans le
    processus peut aussi patcher la fonction) ; ce n'est pas une
    frontière de sécurité, c'est une frontière d'usage.
    """

    __slots__ = ("_raw", "_point")
    _TOKEN = object()

    def __init__(self, raw: bytes, point, _token=None) -> None:
        if _token is not Ed25519PublicKey._TOKEN:
            raise TypeError(
                "Ed25519PublicKey se construit via Ed25519PublicKey.parse()")
        object.__setattr__(self, "_raw", raw)
        object.__setattr__(self, "_point", point)

    def __setattr__(self, name, value):  # immuable après parse
        raise AttributeError("Ed25519PublicKey est immuable")

    @classmethod
    def parse(cls, data: Any) -> Optional["Ed25519PublicKey"]:
        """``Ed25519PublicKey`` si ``data`` est une clé valide, sinon None.

        Ne lève jamais, types malformés compris (même contrat que
        :func:`ed25519_verify`).
        """
        raw = _as_bytes(data)
        if raw is None or len(raw) != 32:
            return None
        try:
            point = _decode_subgroup_point(raw)
        except Exception:
            return None
        return cls(raw, point, _token=cls._TOKEN)

    @property
    def raw(self) -> bytes:
        """Encodage canonique 32 octets de la clé (pour JWKS/hash/affichage)."""
        return self._raw

    def verify(self, message: Any, signature: Any) -> bool:
        """Vérifie ``signature`` sur ``message`` ; ``False`` si malformé.

        Ne lève jamais. ``R`` est validé sous-groupe à chaque appel,
        ``S < L`` exigé, équation RFC 8032 cofactorless.
        """
        msg = _as_bytes(message)
        sig = _as_bytes(signature)
        if msg is None or sig is None or len(sig) != 64:
            return False
        return _verify_equation(self._point, self._raw, msg, sig)

    def __eq__(self, other):
        return isinstance(other, Ed25519PublicKey) \
            and self._raw == other._raw

    def __hash__(self):
        return hash(self._raw)

    def __repr__(self):
        return f"Ed25519PublicKey({self._raw.hex()[:16]}…)"


def _verify_equation(a_point, public_key: bytes, message: bytes,
                     signature: bytes) -> bool:
    """Équation RFC 8032, ``A`` déjà validé sous-groupe par l'appelant.

    Ordre anti-CPU : ``S < L`` (gratuit) avant le ``[L]R`` (cher).
    """
    r_bytes, s_bytes = signature[:32], signature[32:]
    s = int.from_bytes(s_bytes, "little")
    if s >= _L:
        return False
    try:
        r_point = _decode_subgroup_point(r_bytes)
    except Exception:
        return False
    k = int.from_bytes(
        hashlib.sha512(r_bytes + public_key + message).digest(),
        "little") % _L
    return _encode_point(_scalarmult(_B, s)) == _encode_point(
        _add(r_point, _scalarmult(a_point, k)))


def ed25519_verify(public_key: Any, message: Any, signature: Any) -> bool:
    """Vérification Ed25519 stricte. **Ne lève jamais.**

    Contrat de types (porte G3) : ``public_key`` = bytes-like 32 octets
    ou :class:`Ed25519PublicKey` déjà parsée ; ``message`` = bytes-like
    de longueur quelconque (aucune borne ici : borner est le rôle de
    l'appelant, ex. preuve ≤ 8 Kio côté vérificateur d'approbation) ;
    ``signature`` = bytes-like 64 octets. Bytes-like acceptés :
    ``bytes``/``bytearray``/``memoryview`` octet 1-D (voir
    :func:`_as_bytes`). **Toute** autre entrée — ``None``, ``str``,
    ``int``, liste, longueurs fausses, point non canonique (dont
    ``x == 0`` avec bit de signe), ``A``/``R`` small-order ou d'ordre
    mixte, ``S >= L`` — rend ``False``.
    """
    try:
        if isinstance(public_key, Ed25519PublicKey):
            return public_key.verify(message, signature)
        key = Ed25519PublicKey.parse(public_key)
        if key is None:
            return False
        return key.verify(message, signature)
    except Exception:
        return False


def ed25519_validate_public_key(public_key: Any) -> bool:
    """``True`` si la clé est canonique et dans le sous-groupe. Ne lève pas.

    Pour la défense en profondeur à la réception (``parse_jwks`` : refuser
    l'identité/small-order dès l'entrée, pas seulement à ``verify``).
    Accepte les mêmes types que :func:`ed25519_verify` ; une
    :class:`Ed25519PublicKey` déjà parsée rend ``True``.
    """
    try:
        if isinstance(public_key, Ed25519PublicKey):
            return True
        return Ed25519PublicKey.parse(public_key) is not None
    except Exception:
        return False
