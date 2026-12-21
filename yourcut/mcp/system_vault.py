"""Coffre système pour le jeton d'appareil YourCut (jamais un fichier).

Le jeton d'appareil émis par l'appairage au MCP Quantum unique
(``POST /yourcut/pair/claim``, voir ``relay.py`` et
``docs/connexion/systeme.md``) ne doit exister qu'à deux endroits :
en mémoire pendant l'appel, et dans le coffre de l'OS de l'utilisateur
(Windows Credential Manager, Trousseau macOS, Secret Service Linux).
Jamais dans le chat, le code, un fichier de configuration, une variable
d'environnement persistée ou un journal.

Fail-closed : si aucun coffre système n'est disponible, on refuse
(``vault_unavailable``) plutôt que de retomber sur un stockage en clair.
Aucune valeur secrète n'apparaît dans les erreurs, les ``repr`` ou les
arguments de processus (le secret passe par stdin quand un CLI est
utilisé, jamais par argv qui est visible dans ``ps``).

Backends (stdlib uniquement, aucune dépendance à installer) :

- Windows : ``ctypes`` vers ``CredWriteW/CredReadW/CredDeleteW``
  (advapi32), type ``CRED_TYPE_GENERIC``, persistance locale machine.
- macOS : CLI ``security`` ; le secret est fourni par stdin
  (``add-generic-password -w`` sans valeur = invite lue sur stdin),
  lecture par ``find-generic-password -w`` (stdout capturé, jamais
  journalisé par ce module).
- Linux : ``secret-tool`` (libsecret) ; secret par stdin à
  l'enregistrement, stdout capturé à la lecture.

Le ``runner`` injectable sert aux tests : aucun test n'a besoin d'un
vrai trousseau, et aucun test ne doit écrire dans celui de l'utilisateur.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from typing import Callable, Optional, Sequence

__all__ = [
    "SERVICE",
    "SystemVault",
    "VaultError",
    "default_vault",
]

SERVICE = "quantum-yourcut-device"
_ACCOUNT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_MAX_SECRET_BYTES = 4096

# runner(argv, stdin_text) -> (returncode, stdout_text)
Runner = Callable[[Sequence[str], Optional[str]], "tuple[int, str]"]


class VaultError(Exception):
    """Refus typé du coffre ; ``code`` stable, sans secret ni chemin."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _check_account(account: str) -> str:
    if not isinstance(account, str) or not _ACCOUNT_RE.match(account):
        raise VaultError("invalid_account")
    return account


def _check_secret(secret: str) -> str:
    if (not isinstance(secret, str) or not secret
            or len(secret.encode()) > _MAX_SECRET_BYTES
            or any(ord(ch) < 0x20 for ch in secret)):
        raise VaultError("invalid_secret")
    return secret


def _default_runner(argv: Sequence[str],
                    stdin_text: Optional[str]) -> "tuple[int, str]":
    try:
        proc = subprocess.run(
            list(argv), input=stdin_text, capture_output=True, text=True,
            timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise VaultError("vault_unavailable") from None
    return proc.returncode, proc.stdout


class SystemVault:
    """Accès au coffre OS pour un service donné (défaut : YourCut).

    ``platform`` et ``runner`` sont injectables pour les tests. Sur
    Windows le backend ctypes ignore ``runner``.
    """

    def __init__(self, service: str = SERVICE, *,
                 platform: Optional[str] = None,
                 runner: Optional[Runner] = None,
                 which: Callable[[str], Optional[str]] = shutil.which):
        if not isinstance(service, str) or not _ACCOUNT_RE.match(service):
            raise VaultError("invalid_account")
        self.service = service
        self._platform = platform or sys.platform
        self._runner = runner or _default_runner
        self._which = which

    # -- API ---------------------------------------------------------------

    def backend_name(self) -> Optional[str]:
        """Nom du coffre utilisable ici, ou ``None`` (fail-closed)."""
        if self._platform.startswith("win"):
            return "windows-credential-manager"
        if self._platform == "darwin":
            return "macos-keychain" if self._which("security") else None
        if self._platform.startswith("linux"):
            return "secret-service" if self._which("secret-tool") else None
        return None

    def store(self, account: str, secret: str) -> None:
        account = _check_account(account)
        secret = _check_secret(secret)
        backend = self.backend_name()
        if backend is None:
            raise VaultError("vault_unavailable")
        if backend == "windows-credential-manager":
            _windows_store(self.service, account, secret)
        elif backend == "macos-keychain":
            # -U : met à jour si présent. ``-w`` sans valeur : le secret
            # est lu depuis l'invite stdin, jamais depuis argv.
            rc, _ = self._runner(
                ["security", "add-generic-password", "-U",
                 "-s", self.service, "-a", account, "-w"],
                secret + "\n")
            if rc != 0:
                raise VaultError("vault_store_failed")
        else:  # secret-service
            rc, _ = self._runner(
                ["secret-tool", "store", "--label=YourCut (Quantum MCP)",
                 "service", self.service, "account", account],
                secret + "\n")
            if rc != 0:
                raise VaultError("vault_store_failed")

    def load(self, account: str) -> Optional[str]:
        """Secret du compte, ou ``None`` s'il n'est pas appairé."""
        account = _check_account(account)
        backend = self.backend_name()
        if backend is None:
            raise VaultError("vault_unavailable")
        if backend == "windows-credential-manager":
            return _windows_load(self.service, account)
        if backend == "macos-keychain":
            rc, out = self._runner(
                ["security", "find-generic-password",
                 "-s", self.service, "-a", account, "-w"], None)
        else:
            rc, out = self._runner(
                ["secret-tool", "lookup",
                 "service", self.service, "account", account], None)
        if rc != 0:
            return None
        secret = out.strip()
        return secret or None

    def delete(self, account: str) -> bool:
        """Supprime le secret ; ``True`` s'il existait."""
        account = _check_account(account)
        backend = self.backend_name()
        if backend is None:
            raise VaultError("vault_unavailable")
        if backend == "windows-credential-manager":
            return _windows_delete(self.service, account)
        if backend == "macos-keychain":
            rc, _ = self._runner(
                ["security", "delete-generic-password",
                 "-s", self.service, "-a", account], None)
        else:
            rc, _ = self._runner(
                ["secret-tool", "clear",
                 "service", self.service, "account", account], None)
        return rc == 0


def default_vault() -> SystemVault:
    return SystemVault()


# -- Windows : Credential Manager via ctypes (stdlib) ----------------------
# Non exécutable/testable hors Windows : gardé minimal et fail-closed.
# Toute erreur devient VaultError sans détail système ni secret.

def _windows_credential(service: str, account: str):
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

    return ctypes, CREDENTIAL, f"{service}:{account}"


def _windows_store(service: str, account: str, secret: str) -> None:
    try:
        ctypes, credential_cls, target = _windows_credential(service, account)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        blob = secret.encode("utf-16-le")
        buffer = ctypes.create_string_buffer(blob, len(blob))
        cred = credential_cls()
        cred.Type = 1  # CRED_TYPE_GENERIC
        cred.TargetName = target
        cred.CredentialBlobSize = len(blob)
        cred.CredentialBlob = ctypes.cast(
            buffer, ctypes.POINTER(ctypes.c_byte))
        cred.Persist = 2  # CRED_PERSIST_LOCAL_MACHINE
        cred.UserName = account
        if not advapi32.CredWriteW(ctypes.byref(cred), 0):
            raise VaultError("vault_store_failed")
    except VaultError:
        raise
    except Exception:
        raise VaultError("vault_unavailable") from None


def _windows_load(service: str, account: str) -> Optional[str]:
    try:
        ctypes, credential_cls, target = _windows_credential(service, account)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        ptr = ctypes.POINTER(credential_cls)()
        if not advapi32.CredReadW(target, 1, 0, ctypes.byref(ptr)):
            return None
        try:
            cred = ptr.contents
            raw = ctypes.string_at(cred.CredentialBlob,
                                   cred.CredentialBlobSize)
            return raw.decode("utf-16-le") or None
        finally:
            advapi32.CredFree(ptr)
    except Exception:
        raise VaultError("vault_unavailable") from None


def _windows_delete(service: str, account: str) -> bool:
    try:
        ctypes, _cls, target = _windows_credential(service, account)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        return bool(advapi32.CredDeleteW(target, 1, 0))
    except Exception:
        raise VaultError("vault_unavailable") from None
