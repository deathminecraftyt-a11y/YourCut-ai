"""Base commune du contrat P1 connexion — logique pure, stdlib seule.

Aucun réseau, aucun fichier, aucun secret : les identifiants sont des
références opaques (``device_id``, ``token_family_id``…), jamais des
jetons. Horloge toujours injectée (``now`` explicite, timezone
obligatoire) pour des tests déterministes. Voir
``docs/catalogue/p1-connexion.md``.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from typing import Any, Mapping

__all__ = [
    "CONTRACT_VERSION",
    "P1Error",
    "assert_no_secret_fields",
    "check_fingerprint",
    "check_id",
    "check_label",
    "check_now",
    "check_scopes",
    "fail",
    "iso",
    "parse_iso",
    "short_fingerprint",
    "strict_keys",
]

CONTRACT_VERSION = 1

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$")
_FINGERPRINT_RE = re.compile(r"^sha256:[0-9a-f]{64}$")

# Scopes que l'app YourCut peut demander (docs/connexion-quantum.md §6) :
# read par défaut, write en escalade, jamais ``quantum:full``, jamais les
# scopes d'un autre service.
ALLOWED_SCOPES = ("quantum:yourcut:read", "quantum:yourcut:write")

# Noms de champs interdits partout (normalisés : minuscules, sans
# ``-``/``_``/espace). Un payload qui en contient un, même imbriqué, est
# rejeté plutôt qu'ignoré : un secret ne transite pas par cette couche.
_FORBIDDEN_KEYS = frozenset({
    "password", "passwd", "pwd", "passphrase", "secret", "token",
    "accesstoken", "refreshtoken", "idtoken", "apikey", "authorization",
    "privatekey", "credential", "credentials", "cookie", "sessioncookie",
    "otp", "pin", "pairingcode", "sharedsecret", "codeverifier",
})


class P1Error(ValueError):
    """Refus typé du contrat ; ``code`` stable, message sans secret."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": str(self)}


def fail(code: str, message: str) -> P1Error:
    return P1Error(code, message)


def check_id(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise fail("invalid_id", "%s invalide." % field)
    return value


def check_label(value: Any, field: str = "label", max_len: int = 80) -> str:
    """Texte d'affichage borné, sans caractère de contrôle ni bidi.

    Le libellé est affiché à l'utilisateur lors d'une approbation ou
    d'un appairage : un caractère de contrôle ou un override bidi
    (U+202A–U+202E, U+2066–U+2069) permettrait de tromper l'œil sur
    ce qui est approuvé. Refus, pas nettoyage silencieux.
    """
    if not isinstance(value, str):
        raise fail("invalid_label", "%s invalide." % field)
    text = unicodedata.normalize("NFC", value).strip()
    if not text or len(text) > max_len:
        raise fail("invalid_label", "%s vide ou trop long." % field)
    for ch in text:
        if unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Co") \
                or ord(ch) in (0x202A,0x202B,0x202C,0x202D,0x202E,0x2066,0x2067,0x2068,0x2069):
            raise fail("invalid_label",
                       "%s contient un caractère interdit." % field)
    return text


def check_fingerprint(value: Any) -> str:
    if not isinstance(value, str) or not _FINGERPRINT_RE.match(value):
        raise fail("invalid_fingerprint",
                   "Empreinte attendue au format sha256:<64 hex minuscules>.")
    return value


def short_fingerprint(fingerprint: str) -> str:
    """Forme courte à comparer des deux côtés : ``AB12-CD34-EF56-7890``."""
    check_fingerprint(fingerprint)
    hexpart = fingerprint[len("sha256:"):][:16].upper()
    return "-".join(hexpart[i:i + 4] for i in range(0, 16, 4))


def check_now(value: Any, field: str = "now") -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None \
            or value.utcoffset() is None:
        raise fail("invalid_datetime",
                   "%s doit être un datetime avec timezone." % field)
    return value.astimezone(timezone.utc)


def check_scopes(scopes: Any, *, allow_empty: bool = False) -> tuple:
    if isinstance(scopes, (str, bytes)) or scopes is None:
        raise fail("invalid_scopes", "Scopes : liste attendue.")
    try:
        items = list(scopes)
    except TypeError:
        raise fail("invalid_scopes", "Scopes : liste attendue.")
    if not items and not allow_empty:
        raise fail("invalid_scopes", "Au moins un scope est requis.")
    for item in items:
        if item not in ALLOWED_SCOPES:
            raise fail("scope_not_allowed",
                       "Scope refusé pour YourCut : %r." % (item,))
    # Ordre canonique du registre, doublons retirés.
    return tuple(s for s in ALLOWED_SCOPES if s in items)


def assert_no_secret_fields(payload: Any, _path: str = "$") -> None:
    if isinstance(payload, Mapping):
        for key, value in payload.items():
            if not isinstance(key, str):
                raise fail("invalid_payload", "Clé non textuelle à %s." % _path)
            normalized = re.sub(r"[-_ ]", "", key.lower())
            if normalized in _FORBIDDEN_KEYS:
                raise fail("secret_field_forbidden",
                           "Champ secret interdit : %s.%s" % (_path, key))
            assert_no_secret_fields(value, "%s.%s" % (_path, key))
    elif isinstance(payload, (list, tuple)):
        for index, value in enumerate(payload):
            assert_no_secret_fields(value, "%s[%d]" % (_path, index))


def strict_keys(payload: Any, expected: frozenset, what: str) -> Mapping:
    assert_no_secret_fields(payload)
    if not isinstance(payload, Mapping):
        raise fail("invalid_payload", "%s : objet attendu." % what)
    keys = set(payload.keys())
    if keys != set(expected):
        raise fail("invalid_payload",
                   "%s : champs %s, attendu %s."
                   % (what, sorted(keys), sorted(expected)))
    return payload


def iso(moment: datetime) -> str:
    return check_now(moment).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value: Any, field: str) -> datetime:
    if not isinstance(value, str):
        raise fail("invalid_datetime", "%s invalide." % field)
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        raise fail("invalid_datetime", "%s invalide." % field)
    return parsed.replace(tzinfo=timezone.utc)
