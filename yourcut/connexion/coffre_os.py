"""Coffre OS du refresh token Quantum (fail-closed, sans repli).

Le refresh token OAuth ne doit exister qu'à deux endroits : en
mémoire pendant la session, et dans le coffre du système
d'exploitation de l'utilisateur :

- Windows : Credential Manager (``CredWriteW``/``CredReadW``/
  ``CredDeleteW`` via ``ctypes``, type générique, persistance locale) ;
- macOS : Trousseau via le CLI ``security`` (secret par stdin,
  jamais dans argv, visible dans ``ps``) ;
- Linux : Secret Service via ``secret-tool`` (libsecret, secret
  par stdin).

**Aucun repli** : si le coffre est absent, verrouillé ou en échec,
on refuse (``ErreurCoffre``) — jamais de fichier (même ``0600``),
jamais de variable d'environnement, jamais de journal. Ce module
n'ouvre aucun fichier et ne lit aucune variable d'environnement ;
un test le vérifie par scan du source. Android (Keystore) n'est pas
un backend Python : il relève du contrat écrans natifs Rust
(``docs/connexion/contrat-ecrans-natifs-rust.md``).

L'enveloppe stockée est un JSON strict et borné
``{"v":1,"client_id":…,"scopes":[…],"refresh_token":…}`` : le
``client_id`` (public, pré-enregistré) et les scopes demandés
servent à revalider la réponse du grant ``refresh_token`` à la
restauration (scopes accordés ⊆ scopes stockés). Toute enveloppe
mal formée, clé en trop, scope inconnu ou ``client_id`` différent
de celui demandé = refus, jamais une session approximative.
Aucun secret n'apparaît dans les erreurs ni les ``repr``.

``platform``, ``runner`` et ``which`` sont injectables pour les
tests : aucun test n'écrit dans le vrai trousseau de l'utilisateur.
Python stdlib uniquement.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys

from .modele import ConnexionError

SERVICE_COFFRE = "yourcut-quantum-oauth"
_ETIQUETTE = "YourCut AI (compte Quantum)"

_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,127}$")
# YourCut seulement (même allowlist que accueil.SCOPES_AUTORISES) :
# une enveloppe trafiquée portant un scope d'un autre service ou
# quantum:full est refusée à l'écriture comme à la lecture.
_SCOPE_RE = re.compile(r"^quantum:yourcut:(?:read|write)$")
_TOKEN_RE = re.compile(r"^[^\s]{16,8192}$")
_SECRET_MAX = 16 * 1024
_CLES_ENVELOPPE = frozenset({"v", "client_id", "scopes", "refresh_token"})


class ErreurCoffre(ConnexionError):
    """Coffre OS indisponible ou enveloppe refusée. Message générique,
    jamais de secret ni de détail système."""

    code = "coffre_os"


def _valider_client_id(client_id) -> str:
    if not isinstance(client_id, str) or not _CLIENT_ID_RE.match(client_id):
        raise ErreurCoffre("client OAuth invalide pour le coffre")
    return client_id


def _valider_scopes(scopes) -> tuple:
    if isinstance(scopes, str):
        scopes = scopes.split()
    try:
        liste = list(scopes)
    except TypeError:
        raise ErreurCoffre("scopes invalides pour le coffre") from None
    if not liste or any(not isinstance(s, str) or not _SCOPE_RE.match(s)
                        for s in liste):
        raise ErreurCoffre("scopes invalides pour le coffre")
    return tuple(dict.fromkeys(liste))


def _valider_secret(secret) -> str:
    if not isinstance(secret, str) or not secret \
            or len(secret.encode("utf-8")) > _SECRET_MAX \
            or any(ord(c) < 0x20 for c in secret):
        raise ErreurCoffre("secret refusé par le coffre")
    return secret


def _runner_defaut(argv, stdin_texte):
    """Exécute le CLI du coffre : secret par stdin seulement,
    sortie capturée, jamais journalisée, timeout borné."""
    try:
        proc = subprocess.run(
            list(argv), input=stdin_texte, capture_output=True,
            text=True, timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise ErreurCoffre("coffre du système indisponible") from None
    return proc.returncode, proc.stdout


class CoffreOS:
    """Accès au coffre OS pour le refresh token Quantum.

    ``enregistrer``/``lire``/``effacer`` sont le niveau bas (compte =
    ``client_id``) ; ``enregistrer_refresh``/``lire_refresh``/
    ``effacer_refresh`` portent l'enveloppe validée. Tout échec de
    backend lève ``ErreurCoffre`` : l'appelant décide de l'abandon,
    ce module ne retombe sur rien d'autre.
    """

    def __init__(self, service=SERVICE_COFFRE, *, platform=None,
                 runner=None, which=shutil.which):
        if not isinstance(service, str) \
                or not re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$",
                                service):
            raise ErreurCoffre("service de coffre invalide")
        self.service = service
        self._platform = platform or sys.platform
        self._runner = runner or _runner_defaut
        self._which = which

    def __repr__(self):
        return f"CoffreOS(service={self.service!r}, backend={self.backend()!r})"

    def backend(self):
        """Nom du coffre utilisable ici, ou ``None`` (fail-closed)."""
        if self._platform.startswith("win"):
            return "windows-credential-manager"
        if self._platform == "darwin":
            return "macos-keychain" if self._which("security") else None
        if self._platform.startswith("linux"):
            return "secret-service" if self._which("secret-tool") else None
        return None

    # -- niveau bas ------------------------------------------------------
    def enregistrer(self, compte, secret) -> None:
        compte = _valider_client_id(compte)
        secret = _valider_secret(secret)
        backend = self.backend()
        if backend is None:
            raise ErreurCoffre("coffre du système indisponible")
        if backend == "windows-credential-manager":
            _windows_enregistrer(self.service, compte, secret)
            return
        if backend == "macos-keychain":
            # -U : met à jour si présent. -w sans valeur : le secret
            # est lu sur stdin, jamais passé dans argv.
            rc, _ = self._runner(
                ["security", "add-generic-password", "-U",
                 "-s", self.service, "-a", compte, "-w"],
                secret + "\n")
        else:  # secret-service
            rc, _ = self._runner(
                ["secret-tool", "store", f"--label={_ETIQUETTE}",
                 "service", self.service, "account", compte],
                secret + "\n")
        if rc != 0:
            raise ErreurCoffre("enregistrement au coffre refusé")

    def lire(self, compte):
        """Secret stocké, ou ``None`` si absent/illisible (aucune
        session ne naîtra d'un ``None``). Backend absent = refus."""
        compte = _valider_client_id(compte)
        backend = self.backend()
        if backend is None:
            raise ErreurCoffre("coffre du système indisponible")
        if backend == "windows-credential-manager":
            return _windows_lire(self.service, compte)
        if backend == "macos-keychain":
            rc, sortie = self._runner(
                ["security", "find-generic-password",
                 "-s", self.service, "-a", compte, "-w"], None)
        else:
            rc, sortie = self._runner(
                ["secret-tool", "lookup",
                 "service", self.service, "account", compte], None)
        if rc != 0 or not isinstance(sortie, str):
            return None
        secret = sortie.strip()
        return secret or None

    def effacer(self, compte) -> bool:
        """``True`` seulement si le backend confirme l'effacement.
        Backend absent = ``ErreurCoffre`` (jamais un faux succès)."""
        compte = _valider_client_id(compte)
        backend = self.backend()
        if backend is None:
            raise ErreurCoffre("coffre du système indisponible")
        if backend == "windows-credential-manager":
            return _windows_effacer(self.service, compte)
        if backend == "macos-keychain":
            rc, _ = self._runner(
                ["security", "delete-generic-password",
                 "-s", self.service, "-a", compte], None)
        else:
            rc, _ = self._runner(
                ["secret-tool", "clear",
                 "service", self.service, "account", compte], None)
        return rc == 0

    # -- enveloppe refresh token ------------------------------------------
    def enregistrer_refresh(self, client_id, scopes, refresh_token) -> None:
        client_id = _valider_client_id(client_id)
        scopes = _valider_scopes(scopes)
        if not isinstance(refresh_token, str) \
                or not _TOKEN_RE.match(refresh_token):
            raise ErreurCoffre("refresh token refusé par le coffre")
        enveloppe = json.dumps(
            {"v": 1, "client_id": client_id, "scopes": list(scopes),
             "refresh_token": refresh_token},
            separators=(",", ":"), ensure_ascii=True)
        self.enregistrer(client_id, enveloppe)

    def lire_refresh(self, client_id):
        """Enveloppe validée ``{client_id, scopes, refresh_token}``
        ou ``None`` si rien n'est stocké. Enveloppe présente mais
        mal formée/étrangère = ``ErreurCoffre`` (refus, pas de
        session approximative)."""
        client_id = _valider_client_id(client_id)
        brut = self.lire(client_id)
        if brut is None:
            return None
        try:
            enveloppe = json.loads(brut)
        except ValueError:
            raise ErreurCoffre("enveloppe du coffre illisible") from None
        if not isinstance(enveloppe, dict) \
                or set(enveloppe) != _CLES_ENVELOPPE \
                or enveloppe.get("v") != 1 \
                or enveloppe.get("client_id") != client_id:
            raise ErreurCoffre("enveloppe du coffre refusée")
        scopes = _valider_scopes(enveloppe.get("scopes"))
        refresh = enveloppe.get("refresh_token")
        if not isinstance(refresh, str) or not _TOKEN_RE.match(refresh):
            raise ErreurCoffre("enveloppe du coffre refusée")
        return {"client_id": client_id, "scopes": scopes,
                "refresh_token": refresh}

    def effacer_refresh(self, client_id) -> bool:
        return self.effacer(_valider_client_id(client_id))


def coffre_os_par_defaut() -> CoffreOS:
    """Coffre de la plateforme courante. Ne garantit pas sa
    disponibilité : ``backend()`` peut valoir ``None``, et chaque
    opération refuse alors (fail-closed, aucun repli)."""
    return CoffreOS()


# -- Windows : Credential Manager via ctypes (stdlib) --------------------
# Non exécutable hors Windows : gardé minimal, toute erreur devient
# ErreurCoffre sans détail système ni secret.

def _windows_credential(service, compte):
    import ctypes
    from ctypes import wintypes

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_byte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    return ctypes, CREDENTIAL, f"{service}:{compte}"


def _windows_enregistrer(service, compte, secret) -> None:
    try:
        ctypes, classe, cible = _windows_credential(service, compte)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        blob = secret.encode("utf-16-le")
        tampon = ctypes.create_string_buffer(blob, len(blob))
        cred = classe()
        cred.Type = 1  # CRED_TYPE_GENERIC
        cred.TargetName = cible
        cred.CredentialBlobSize = len(blob)
        cred.CredentialBlob = ctypes.cast(
            tampon, ctypes.POINTER(ctypes.c_byte))
        cred.Persist = 2  # CRED_PERSIST_LOCAL_MACHINE
        cred.UserName = compte
        if not advapi32.CredWriteW(ctypes.byref(cred), 0):
            raise ErreurCoffre("enregistrement au coffre refusé")
    except ErreurCoffre:
        raise
    except Exception:
        raise ErreurCoffre("coffre du système indisponible") from None


def _windows_lire(service, compte):
    try:
        ctypes, classe, cible = _windows_credential(service, compte)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        ptr = ctypes.POINTER(classe)()
        if not advapi32.CredReadW(cible, 1, 0, ctypes.byref(ptr)):
            return None
        try:
            cred = ptr.contents
            brut = ctypes.string_at(cred.CredentialBlob,
                                    cred.CredentialBlobSize)
            return brut.decode("utf-16-le") or None
        finally:
            advapi32.CredFree(ptr)
    except Exception:
        raise ErreurCoffre("coffre du système indisponible") from None


def _windows_effacer(service, compte) -> bool:
    try:
        ctypes, _classe, cible = _windows_credential(service, compte)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        return bool(advapi32.CredDeleteW(cible, 1, 0))
    except Exception:
        raise ErreurCoffre("coffre du système indisponible") from None
