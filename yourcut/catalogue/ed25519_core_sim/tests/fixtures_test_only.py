"""TEST ONLY — signataire Ed25519 double. NE JAMAIS livrer ni importer
hors tests : seeds fixes publiques et étiquetées, aucun secret réel.

Simule le contrat ``sign``/``public_key`` de la porte G3 (« lèvent sur
seed invalide ») **sans mettre de mint dans le core** : le module
``core.py`` du prototype ne contient ni signature ni dérivation depuis
une seed. Si l'extraction réelle garde un signataire partagé, il devra
vivre dans un module séparé que le MCP n'importe pas (voir
``docs/catalogue/ed25519-core-sim.md``) ; ici, ce fichier prouve le
contrat et génère les signatures de test.
"""
from __future__ import annotations

import hashlib
from typing import Any

from ..core import _B, _L, _add, _as_bytes, _decode_point, _encode_point, \
    _scalarmult

# TEST ONLY : seed déterministe publique, sans aucune valeur de secret.
TEST_SEED = hashlib.sha256(b"TEST ONLY yourcut ed25519 core sim").digest()
# TEST ONLY : second signataire (clé attaquante / mauvaise clé).
ATTACKER_SEED = hashlib.sha256(
    b"TEST ONLY attacker ed25519 core sim").digest()


def _checked_seed(seed: Any) -> bytes:
    """Contrat G3 simulé : TypeError si non bytes-like, ValueError si != 32.

    Contrairement à ``consent.ed25519_public_key`` actuel, une ``list``
    d'entiers ou un ``int`` ne sont pas silencieusement convertis par
    ``bytes(...)`` : le type est vérifié avant la longueur.
    """
    raw = _as_bytes(seed)
    if raw is None:
        raise TypeError("seed Ed25519: bytes-like requis")
    if len(raw) != 32:
        raise ValueError("seed Ed25519: 32 octets requis")
    return raw


def _checked_message(message: Any) -> bytes:
    raw = _as_bytes(message)
    if raw is None:
        raise TypeError("message Ed25519: bytes-like requis")
    return raw


def _keypair(seed: bytes):
    digest = hashlib.sha512(seed).digest()
    a_bytes = bytearray(digest[:32])
    a_bytes[0] &= 248
    a_bytes[31] &= 63
    a_bytes[31] |= 64
    a = int.from_bytes(a_bytes, "little")
    public = _encode_point(_scalarmult(_B, a))
    return a, digest[32:], public


def public_key_test_only(seed: Any) -> bytes:
    """TEST ONLY : clé publique pour une seed (lève si seed invalide)."""
    return _keypair(_checked_seed(seed))[2]


def sign_test_only(seed: Any, message: Any) -> bytes:
    """TEST ONLY : signature RFC 8032 (lève si seed/message invalides)."""
    seed = _checked_seed(seed)
    message = _checked_message(message)
    a, prefix, public = _keypair(seed)
    r = int.from_bytes(hashlib.sha512(prefix + message).digest(),
                       "little") % _L
    r_bytes = _encode_point(_scalarmult(_B, r))
    k = int.from_bytes(hashlib.sha512(
        r_bytes + public + message).digest(), "little") % _L
    s = (r + k * a) % _L
    return r_bytes + s.to_bytes(32, "little")


def torsion_point(order: int) -> bytes:
    """TEST ONLY : encodage d'un point de torsion d'ordre exact ``order``.

    Construit par propriété, pas recopié d'une liste noire : on prend un
    point de courbe déterministe ``Q``, ``[L]Q`` tombe dans la torsion
    (ordre divisant 8), puis on classe l'ordre exact par ``[2]``/``[4]``/
    ``[8]``. ``order`` ∈ {1, 2, 4, 8}.
    """
    if order == 1:
        return bytes([1]) + bytes(31)
    # y=2.. : premier Q dont [L]Q est d'ordre exactement 8, puis puissances.
    for y in range(2, 64):
        try:
            q = _decode_point(y.to_bytes(32, "little"))
        except ValueError:
            continue
        t = _scalarmult(q, _L)  # composante torsion de Q
        if _encode_point(_scalarmult(t, 4)) == bytes([1]) + bytes(31):
            continue  # ordre <= 4, pas un générateur de torsion d'ordre 8
        # t est d'ordre 8 ; [2]t ordre 4, [4]t ordre 2.
        if order == 8:
            return _encode_point(t)
        if order == 4:
            return _encode_point(_scalarmult(t, 2))
        if order == 2:
            return _encode_point(_scalarmult(t, 4))
        raise ValueError("order doit valoir 1, 2, 4 ou 8")
    raise AssertionError("aucun point de torsion trouvé (inattendu)")


def mixed_order_point(valid_public: bytes, order: int = 8) -> bytes:
    """TEST ONLY : clé valide + torsion = ordre mixte (hors sous-groupe)."""
    base = _decode_point(valid_public)
    torsion = _decode_point(torsion_point(order))
    return _encode_point(_add(base, torsion))
