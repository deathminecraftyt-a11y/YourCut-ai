"""Confinement Montage YourCut — racines lecture/écriture + ``asset_id``.

Implémente la double couche conçue en tâche 19 (``docs/taches20/t19-a.md``
et attaques ``t19-b.md``), côté noyau YourCut :

1. **Côté IA : ``asset_id`` / ``output_id`` seulement.** Aucune API publique
   de ce module ne demande un chemin à l'IA. Le noyau enregistre un asset
   (``AssetStore.register_asset``, geste noyau/utilisateur), l'IA ne manipule
   ensuite que l'identifiant opaque, scopé par ``project_id`` (IDOR refusé
   sans distinguer « existe » / « n'existe pas » / « révoqué »).
2. **Côté moteur/noyau : racines obligatoires, fail-closed.** Sans racines,
   tout est refusé (``Confinement.none()``). Racine inexistante, trop large
   (``/``, domicile) ou remplacée après approbation : refus, jamais de repli
   non confiné. Lecture et écriture sont des racines nommées séparées ;
   ``deny_write`` protège un dossier (réglages/token) même à l'intérieur
   d'une racine écriture.

Anti-traversée / symlink / TOCTOU (best effort, honnête) :

- Chemins relatifs stricts : ``..``, absolus, UNC/device/verbatim Windows,
  lecteurs ``C:``, URL, encodages ``%2e``…, slashs unicode, octet nul,
  ADS ``x:flux``, noms réservés Windows, point/espace final : refusés par
  le nom, avant tout accès disque.
- Aucun composant symlink n'est traversé, même pointant à l'intérieur
  (plus strict que SoundCraft : les assets sont des copies, pas des liens).
  Lien mort, boucle, FIFO/périphérique, hardlink d'asset : refusés.
- Sur POSIX, l'ouverture marche composant par composant avec
  ``openat(dir_fd)`` + ``O_NOFOLLOW`` : le descripteur de dossier épingle
  l'ancêtre, un échange fichier↔symlink entre contrôle et ouverture ne
  peut pas rediriger l'accès (ferme l'essentiel de S4). Le hash SHA-256 de
  l'asset est revérifié depuis le descripteur ouvert, avant chaque usage.
- Écriture : ``O_CREAT|O_EXCL|O_NOFOLLOW`` par défaut (jamais d'écrasement
  silencieux) ; écrasement approuvé = fichier temporaire dans le même
  dossier épinglé + ``renameat`` atomique, donc un partiel n'est jamais
  présenté comme terminé et un symlink cible n'est jamais suivi.
- Limite assumée : ``asset_path_for_engine`` rend un chemin (un moteur
  externe l'exige) après revérification hash ; entre ce retour et
  l'ouverture par le moteur, la course TOCTOU redevient théoriquement
  possible contre un autre programme local. C'est pour cela que le moteur
  doit *aussi* recevoir les racines (``roots_for_engine``) et les appliquer
  de son côté (couche 2 de t19-a). Hors POSIX (Windows), repli
  résolution+contrôle+ouverture, non prouvé ici : à tester sur Windows réel.

Erreurs : ``ConfinementError`` typée par ``code``, message générique — aucun
chemin absolu, aucun contenu, aucune existence d'asset tiers ne fuit dans
l'erreur ni dans le journal (callback optionnel, événements structurés).
"""
from __future__ import annotations

import errno
import hashlib
import os
import re
import secrets
import stat
import threading
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Callable, Iterator, Mapping, Optional, Sequence

try:
    from . import durability
except ImportError:  # module chargé par fichier / top-level (tests)
    try:
        import durability  # type: ignore
    except ImportError:
        import importlib.util as _ilu_d
        import sys as _sys_d
        _spec_d = _ilu_d.spec_from_file_location(
            "_yourcut_core_durability",
            Path(__file__).resolve().parent / "durability.py")
        durability = _ilu_d.module_from_spec(_spec_d)
        _sys_d.modules.setdefault(_spec_d.name, durability)
        _spec_d.loader.exec_module(durability)

__all__ = [
    "ASSET_KINDS",
    "AssetRecord",
    "AssetStore",
    "Confinement",
    "ConfinementError",
    "OutputRecord",
    "validate_asset_id",
    "validate_display_name",
    "validate_output_id",
    "validate_project_id",
    "validate_relpath",
]

ASSET_KINDS = frozenset(
    {"video", "audio", "image", "captions", "lut", "preset", "template", "project"}
)

_ASSET_ID_RE = re.compile(r"ast_[A-Za-z0-9_-]{20,64}\Z")
_OUTPUT_ID_RE = re.compile(r"out_[A-Za-z0-9_-]{20,64}\Z")
_PROJECT_ID_RE = re.compile(r"prj_[A-Za-z0-9_-]{8,64}\Z")
_ROOT_NAME_RE = re.compile(r"[a-z][a-z0-9_-]{0,31}\Z")
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
_EXTENSION_RE = re.compile(r"\.[a-z0-9]{1,10}\Z")
_PERCENT_ENCODED_RE = re.compile(r"%[0-9a-fA-F]{2}")
_WINDOWS_RESERVED = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{i}" for i in range(1, 10)}
    | {f"lpt{i}" for i in range(1, 10)}
)
# Slashs/points unicode qui divergent entre parseurs (t19-b T5).
_UNICODE_SEPARATORS = "／＼⧸⧹╲∕∖‥…․"
_FORBIDDEN_CHARS = set('\\:*?"<>|') | set(_UNICODE_SEPARATORS)

_POSIX_FD = hasattr(os, "O_NOFOLLOW") and os.open in os.supports_dir_fd


class ConfinementError(Exception):
    """Refus de confinement typé. Le message ne contient jamais de chemin."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(f"confinement: {code}")


def _refuse(code: str) -> ConfinementError:
    return ConfinementError(code)


# --------------------------------------------------------------------------
# Validation de noms / identifiants (par le nom, avant tout accès disque)
# --------------------------------------------------------------------------

def _check_component(component: str) -> None:
    if component in ("", ".", ".."):
        raise _refuse("invalid_path")
    if len(component.encode("utf-8")) > 255:
        raise _refuse("invalid_path")
    if component.endswith((".", " ")):
        raise _refuse("invalid_path")  # troncature Windows (T6)
    stem = component.split(".", 1)[0].casefold()
    if stem in _WINDOWS_RESERVED:
        raise _refuse("invalid_path")


def _check_raw_text(value: object, *, code: str = "invalid_path") -> str:
    if not isinstance(value, str) or not value or len(value) > 1024:
        raise _refuse(code)
    # Forme canonique unique (NFC) : noyau et moteur voient le même nom,
    # aucune divergence de parseur ; un fichier NFD sur disque Linux
    # donnera not_found (fail-closed), jamais un autre fichier.
    value = unicodedata.normalize("NFC", value)
    for ch in value:
        if ord(ch) < 0x20 or ord(ch) == 0x7F or ch in _FORBIDDEN_CHARS:
            raise _refuse(code)
    if _PERCENT_ENCODED_RE.search(value):
        raise _refuse(code)  # %2e%2e%2f et doubles encodages (T5)
    return value


def validate_relpath(value: object) -> tuple[str, ...]:
    """Valide un chemin relatif strict ; rend ses composants.

    Refuse absolus, ``..``, ``.``, composants vides, backslash/UNC, ``:``
    (lecteur, ADS, URL), encodages et séparateurs unicode. Le résultat est
    sûr à joindre sous une racine : aucun composant ne peut en sortir.
    """
    text = _check_raw_text(value)
    if text.startswith("/") or text.endswith("/"):
        raise _refuse("invalid_path")
    parts = tuple(text.split("/"))
    for part in parts:
        _check_component(part)
    return parts


def validate_display_name(value: object) -> str:
    """Nom d'affichage d'export/asset : un seul composant, jamais un chemin."""
    text = _check_raw_text(value, code="invalid_name")
    if "/" in text or len(text) > 120:
        raise _refuse("invalid_name")
    try:
        _check_component(text)
    except ConfinementError:
        raise _refuse("invalid_name") from None
    return text


def validate_asset_id(value: object) -> str:
    if not isinstance(value, str) or not _ASSET_ID_RE.fullmatch(value):
        raise _refuse("invalid_id")
    return value


def validate_output_id(value: object) -> str:
    if not isinstance(value, str) or not _OUTPUT_ID_RE.fullmatch(value):
        raise _refuse("invalid_id")
    return value


def validate_project_id(value: object) -> str:
    if not isinstance(value, str) or not _PROJECT_ID_RE.fullmatch(value):
        raise _refuse("invalid_id")
    return value


def _new_id(prefix: str) -> str:
    return prefix + secrets.token_urlsafe(24)  # 32 caractères, non devinable


# --------------------------------------------------------------------------
# Racines
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class _Root:
    name: str
    canonical: Path
    dev: int
    ino: int


def _canonical_root(name: str, raw: object) -> _Root:
    if not isinstance(name, str) or not _ROOT_NAME_RE.fullmatch(name):
        raise _refuse("invalid_root")
    if not isinstance(raw, (str, os.PathLike)):
        raise _refuse("invalid_root")
    try:
        canonical = Path(raw).resolve(strict=True)
        st = canonical.stat()
    except (OSError, RuntimeError):  # absent, boucle de liens…
        raise _refuse("root_unavailable") from None
    if not stat.S_ISDIR(st.st_mode):
        raise _refuse("root_unavailable")
    # Racine trop large = pas de confinement. Fail-closed.
    home = Path.home().resolve()
    if canonical.parent == canonical or canonical == home or canonical in home.parents:
        raise _refuse("root_too_broad")
    return _Root(name, canonical, st.st_dev, st.st_ino)


class Confinement:
    """Racines lecture/écriture nommées d'une session, fail-closed.

    ``read_roots``/``write_roots`` : mapping nom → dossier existant
    (ex. ``{"assets": …, "project": …}`` / ``{"exports": …, "project": …}``).
    ``deny_write`` : dossiers jamais writable même dans une racine écriture
    (réglages/token, t19-a §2). ``journal`` : callback recevant des dicts
    structurés sans chemin (``{"event": "refusal", "code": …}``).
    """

    def __init__(
        self,
        read_roots: Optional[Mapping[str, object]] = None,
        write_roots: Optional[Mapping[str, object]] = None,
        deny_write: Sequence[object] = (),
        journal: Optional[Callable[[dict], None]] = None,
    ) -> None:
        self._read = {n: _canonical_root(n, p) for n, p in (read_roots or {}).items()}
        self._write = {n: _canonical_root(n, p) for n, p in (write_roots or {}).items()}
        self._deny_write: list[Path] = []
        for raw in deny_write:
            if not isinstance(raw, (str, os.PathLike)):
                raise _refuse("invalid_root")
            # Le dossier protégé peut ne pas encore exister ; on fige sa
            # forme résolue et on la re-résout à chaque écriture.
            self._deny_write.append(Path(raw).resolve(strict=False))
        self._journal = journal

    @classmethod
    def none(cls, journal: Optional[Callable[[dict], None]] = None) -> "Confinement":
        """Aucune racine : tout accès est refusé (fail-closed, t19-a §2)."""
        return cls(journal=journal)

    @classmethod
    def for_project(
        cls,
        project_dir: object,
        deny_write: Sequence[object] = (),
        journal: Optional[Callable[[dict], None]] = None,
    ) -> "Confinement":
        """Layout standard t19-a : assets/exports/previews/qa/project/cache.

        Les dossiers doivent exister (créés par le noyau à l'import) ;
        sinon refus de construction, pas de création silencieuse.
        """
        if not isinstance(project_dir, (str, os.PathLike)):
            raise _refuse("invalid_root")
        base = Path(project_dir)
        return cls(
            read_roots={"assets": base / "assets", "project": base / "project"},
            write_roots={
                "exports": base / "exports",
                "previews": base / "previews",
                "qa": base / "qa",
                "project": base / "project",
                "cache": base / "cache",
            },
            deny_write=deny_write,
            journal=journal,
        )

    def __repr__(self) -> str:  # aucun chemin, même en debug
        return (
            f"Confinement(read={sorted(self._read)}, write={sorted(self._write)}, "
            f"deny_write={len(self._deny_write)})"
        )

    @property
    def confined(self) -> bool:
        """Vrai seulement si au moins une racine borne la session."""
        return bool(self._read or self._write)

    def roots_for_engine(self) -> tuple[tuple[Path, ...], tuple[Path, ...]]:
        """Racines canoniques à passer au moteur (couche 2, noyau seulement).

        Ne jamais exposer à l'IA/MCP : ``agent_folders`` ne renvoie que
        ``confined`` et les noms de racines.
        """
        return (
            tuple(r.canonical for r in self._read.values()),
            tuple(r.canonical for r in self._write.values()),
        )

    def public_summary(self) -> dict:
        return {
            "confined": self.confined,
            "read_roots": sorted(self._read),
            "write_roots": sorted(self._write),
        }

    # -- journal ----------------------------------------------------------
    def _log_refusal(self, code: str, ident: Optional[str] = None) -> None:
        if self._journal is None:
            return
        event = {"event": "confinement_refusal", "code": code}
        if ident is not None:
            event["id"] = ident
        try:
            self._journal(event)
        except Exception:
            pass  # le journal ne doit jamais transformer un refus en accès

    # -- résolution de racine --------------------------------------------
    def _root(self, access: str, name: object) -> _Root:
        roots = self._read if access == "read" else self._write
        if not isinstance(name, str) or name not in roots:
            self._log_refusal("outside_roots")
            raise _refuse("outside_roots")
        return roots[name]

    def _verify_root_identity(self, root: _Root) -> None:
        """La racine approuvée n'a pas été remplacée (S8)."""
        try:
            st = os.lstat(root.canonical)
            resolved = root.canonical.resolve(strict=True)
        except (OSError, RuntimeError):
            raise _refuse("root_unavailable") from None
        if (
            stat.S_ISLNK(st.st_mode)
            or not stat.S_ISDIR(st.st_mode)
            or (st.st_dev, st.st_ino) != (root.dev, root.ino)
            or resolved != root.canonical  # un ancêtre est devenu un lien
        ):
            raise _refuse("root_unavailable")

    def _check_deny_write(self, root: _Root, parts: tuple[str, ...]) -> None:
        if not self._deny_write:
            return
        candidate = root.canonical.joinpath(*parts)
        for deny in self._deny_write:
            for target in (deny, deny.resolve(strict=False)):
                if candidate == target or target in candidate.parents:
                    self._log_refusal("write_denied")
                    raise _refuse("write_denied")

    # -- ouverture POSIX épinglée par descripteur -------------------------
    def _open_root_fd(self, root: _Root) -> int:
        self._verify_root_identity(root)
        fd = os.open(
            root.canonical,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0),
        )
        st = os.fstat(fd)
        if (st.st_dev, st.st_ino) != (root.dev, root.ino):
            os.close(fd)
            raise _refuse("root_unavailable")
        return fd

    def _walk_dirs(
        self, root: _Root, dir_parts: tuple[str, ...], *, create: bool
    ) -> int:
        """Descend ``dir_parts`` sans suivre aucun lien ; rend le fd du dossier.

        Avec ``create``, crée les dossiers manquants (mkdir relatif au fd
        épinglé, puis ouverture O_NOFOLLOW : un lien glissé entre les deux
        est refusé, jamais suivi).
        """
        fd = self._open_root_fd(root)
        try:
            for part in dir_parts:
                if create:
                    try:
                        os.mkdir(part, 0o700, dir_fd=fd)
                    except FileExistsError:
                        pass
                    except OSError:
                        raise _refuse("write_denied") from None
                    # Entrée du dossier (créé ou préexistant) confirmée
                    # dans son parent épinglé : la chaîne jusqu'à la
                    # racine survit à une coupure, pas seulement la
                    # feuille. Échec E/S = refus typé, pas un succès.
                    try:
                        durability.fsync_dir_fd(fd)
                    except OSError:
                        raise _refuse("durability_failed") from None
                try:
                    nxt = os.open(
                        part,
                        os.O_RDONLY
                        | os.O_DIRECTORY
                        | os.O_NOFOLLOW
                        | getattr(os, "O_CLOEXEC", 0),
                        dir_fd=fd,
                    )
                except FileNotFoundError:
                    raise _refuse("not_found") from None
                except OSError:
                    # ELOOP (symlink), ENOTDIR… : refus générique.
                    raise _refuse("symlink_refused") from None
                os.close(fd)
                fd = nxt
            return fd
        except BaseException:
            os.close(fd)
            raise

    # -- repli non-POSIX (résolution + contrôle, best effort) -------------
    def _resolve_checked(
        self, root: _Root, parts: tuple[str, ...], *, must_exist: bool
    ) -> Path:
        self._verify_root_identity(root)
        candidate = root.canonical.joinpath(*parts)
        # Aucun composant symlink existant, même interne.
        cursor = root.canonical
        for part in parts:
            cursor = cursor / part
            try:
                st = os.lstat(cursor)
            except FileNotFoundError:
                break
            if stat.S_ISLNK(st.st_mode):
                raise _refuse("symlink_refused")
        resolved = candidate.resolve(strict=False)
        if resolved != candidate or root.canonical not in resolved.parents:
            raise _refuse("outside_roots")
        if must_exist and not candidate.exists():
            raise _refuse("not_found")
        return candidate

    # -- lecture ----------------------------------------------------------
    def open_read(self, root_name: str, relpath: object) -> BinaryIO:
        """Ouvre un fichier régulier d'une racine lecture (noyau seulement).

        L'IA passe par ``AssetStore.open_asset`` ; ceci sert au noyau pour
        les documents projet déjà bornés par racine + chemin relatif validé.
        """
        root = self._root("read", root_name)
        try:
            parts = validate_relpath(relpath)
            if _POSIX_FD:
                dir_fd = self._walk_dirs(root, parts[:-1], create=False)
                try:
                    fd = os.open(
                        parts[-1],
                        os.O_RDONLY
                        | os.O_NOFOLLOW
                        | getattr(os, "O_NONBLOCK", 0)
                        | getattr(os, "O_CLOEXEC", 0),
                        dir_fd=dir_fd,
                    )
                except FileNotFoundError:
                    raise _refuse("not_found") from None
                except OSError:
                    raise _refuse("symlink_refused") from None
                finally:
                    os.close(dir_fd)
                try:
                    st = os.fstat(fd)
                    if not stat.S_ISREG(st.st_mode):
                        raise _refuse("not_regular_file")
                except BaseException:
                    os.close(fd)
                    raise
                return os.fdopen(fd, "rb")
            path = self._resolve_checked(root, parts, must_exist=True)
            fd = os.open(path, os.O_RDONLY)
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                os.close(fd)
                raise _refuse("not_regular_file")
            return os.fdopen(fd, "rb")
        except ConfinementError as exc:
            self._log_refusal(exc.code)
            raise

    def check_read(self, root_name: str, relpath: object) -> Path:
        """Préflight lecture : valide et rend le chemin canonique (noyau)."""
        root = self._root("read", root_name)
        try:
            parts = validate_relpath(relpath)
            with self.open_read(root_name, relpath):
                pass
            return root.canonical.joinpath(*parts)
        except ConfinementError:
            raise

    def check_write(
        self, root_name: str, relpath: object, *, create_parents: bool = False
    ) -> Path:
        """Préflight écriture sans rien écrire (lot batch, t19-a §2)."""
        root = self._root("write", root_name)
        try:
            parts = validate_relpath(relpath)
            self._check_deny_write(root, parts)
            if _POSIX_FD:
                # Ancêtres existants : aucun symlink. Les manquants ne sont
                # acceptés que si l'écriture créera les parents sous fd.
                fd = self._open_root_fd(root)
                try:
                    for part in parts[:-1]:
                        try:
                            nxt = os.open(
                                part,
                                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                dir_fd=fd,
                            )
                        except FileNotFoundError:
                            if create_parents:
                                break
                            raise _refuse("not_found") from None
                        except OSError:
                            raise _refuse("symlink_refused") from None
                        os.close(fd)
                        fd = nxt
                    else:
                        # Cible existante : symlink/dossier refusés d'avance.
                        try:
                            st = os.stat(parts[-1], dir_fd=fd, follow_symlinks=False)
                        except FileNotFoundError:
                            st = None
                        if st is not None and (
                            stat.S_ISLNK(st.st_mode) or stat.S_ISDIR(st.st_mode)
                        ):
                            raise _refuse("symlink_refused")
                finally:
                    os.close(fd)
            else:
                self._resolve_checked(root, parts, must_exist=False)
            return root.canonical.joinpath(*parts)
        except ConfinementError:
            raise

    def preflight(self, operations: Sequence[tuple[str, str, object]]) -> None:
        """Valide un lot ``(accès, racine, relpath)`` entier, sans écrire.

        Un seul pas hors racines refuse tout le lot (zéro écriture partielle
        par construction : ce préflight ne touche à rien).
        """
        for access, root_name, relpath in operations:
            if access == "read":
                self.check_read(root_name, relpath)
            elif access == "write":
                self.check_write(root_name, relpath, create_parents=True)
            else:
                raise _refuse("invalid_path")

    def check_path(self, access: str, absolute_path: object) -> tuple[str, str]:
        """Classe un chemin absolu noyau/moteur : ``(racine, relpath)``.

        Pour le préflight des commandes moteur à paramètre ``path`` : hors
        racines (ou préfixe partiel type ``assets2``), traversée, UNC,
        encodage, symlink : refus. Ne rend jamais le chemin à l'IA.
        """
        if access not in ("read", "write"):
            raise _refuse("invalid_path")
        text = _check_raw_text(absolute_path)
        if not text.startswith("/") or text.startswith("//"):
            raise _refuse("invalid_path")
        parts = tuple(text[1:].split("/"))
        for part in parts:
            _check_component(part)
        candidate = Path("/", *parts)
        roots = self._read if access == "read" else self._write
        for root in roots.values():
            root_parts = root.canonical.parts
            cand_parts = candidate.parts
            # Comparaison par composants entiers, jamais par préfixe texte.
            if len(cand_parts) > len(root_parts) and all(
                os.path.normcase(a) == os.path.normcase(b)
                for a, b in zip(cand_parts, root_parts)
            ):
                rel = "/".join(cand_parts[len(root_parts):])
                if access == "read":
                    self.check_read(root.name, rel)
                else:
                    self.check_write(root.name, rel, create_parents=True)
                return root.name, rel
        self._log_refusal("outside_roots")
        raise _refuse("outside_roots")

    # -- écriture ---------------------------------------------------------
    @contextmanager
    def open_write(
        self,
        root_name: str,
        relpath: object,
        *,
        overwrite: bool = False,
        create_parents: bool = True,
    ) -> Iterator[BinaryIO]:
        """Écriture confinée atomique.

        Sans ``overwrite`` : création exclusive, un existant (fichier ou
        symlink) refuse — l'écrasement exige l'approbation nommant la cible,
        traduite par l'appelant en ``overwrite=True``. Avec ``overwrite`` :
        temporaire dans le dossier épinglé + rename atomique à la sortie
        propre ; en cas d'erreur, l'original est intact et le temporaire
        supprimé. Un symlink cible est refusé dans les deux cas.
        """
        root = self._root("write", root_name)
        try:
            parts = validate_relpath(relpath)
            self._check_deny_write(root, parts)
        except ConfinementError as exc:
            self._log_refusal(exc.code)
            raise
        if not _POSIX_FD:  # repli best effort, voir docstring module
            path = self._resolve_checked(root, parts, must_exist=False)
            if path.is_symlink() or (path.exists() and not overwrite):
                raise _refuse("already_exists")
            if create_parents:
                try:
                    durability.ensure_dir(path.parent)
                except OSError:
                    raise _refuse("write_denied") from None
            tmp = path.with_name(f".yourcut-tmp-{secrets.token_hex(8)}")
            handle = open(tmp, "xb")
            try:
                yield handle
                handle.flush()
                durability.fsync_fd(handle.fileno())
                handle.close()
                os.replace(tmp, path)
                # Entrée publiée confirmée jusqu'à la racine approuvée.
                durability.fsync_chain(path.parent, stop=root.canonical)
            except ConfinementError:
                if not handle.closed:
                    handle.close()
                tmp.unlink(missing_ok=True)
                raise
            except OSError:
                if not handle.closed:
                    handle.close()
                tmp.unlink(missing_ok=True)
                raise _refuse("durability_failed") from None
            except BaseException:
                if not handle.closed:
                    handle.close()
                tmp.unlink(missing_ok=True)
                raise
            return
        try:
            dir_fd = self._walk_dirs(root, parts[:-1], create=create_parents)
        except ConfinementError as exc:
            self._log_refusal(exc.code)
            raise
        tmp_name = f".yourcut-tmp-{secrets.token_hex(8)}"
        try:
            try:
                st = os.stat(parts[-1], dir_fd=dir_fd, follow_symlinks=False)
            except FileNotFoundError:
                st = None
            if st is not None:
                if stat.S_ISLNK(st.st_mode) or stat.S_ISDIR(st.st_mode):
                    raise _refuse("symlink_refused")
                if not overwrite:
                    raise _refuse("already_exists")
            fd = os.open(
                tmp_name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                0o600,
                dir_fd=dir_fd,
            )
            handle = os.fdopen(fd, "wb")
            try:
                yield handle
                handle.flush()
                durability.fsync_fd(handle.fileno())
                handle.close()
                # Publication : sans overwrite, lien dur atomique
                # (EEXIST si la cible est apparue pendant l'écriture —
                # aucune fenêtre check→rename à exploiter). Avec
                # overwrite approuvé, re-contrôle symlink/dossier puis
                # rename atomique (rename ne suit jamais un lien).
                if not overwrite:
                    try:
                        os.link(tmp_name, parts[-1],
                                src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
                    except FileExistsError:
                        raise _refuse("already_exists") from None
                    except OSError as exc:
                        if exc.errno not in (errno.EPERM, errno.EOPNOTSUPP,
                                             errno.EXDEV, errno.EINVAL):
                            raise
                        # FS sans liens durs (exFAT…) : repli rename après
                        # re-contrôle, fenêtre résiduelle assumée.
                        try:
                            st = os.stat(parts[-1], dir_fd=dir_fd,
                                         follow_symlinks=False)
                        except FileNotFoundError:
                            st = None
                        if st is not None:
                            raise _refuse("already_exists") from None
                        os.rename(tmp_name, parts[-1],
                                  src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
                    else:
                        os.unlink(tmp_name, dir_fd=dir_fd)
                else:
                    try:
                        st = os.stat(parts[-1], dir_fd=dir_fd,
                                     follow_symlinks=False)
                    except FileNotFoundError:
                        st = None
                    if st is not None and (
                        stat.S_ISLNK(st.st_mode) or stat.S_ISDIR(st.st_mode)
                    ):
                        raise _refuse("already_exists")
                    os.rename(tmp_name, parts[-1],
                              src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
                # Publication (link/rename + unlink du temporaire)
                # confirmée dans le dossier épinglé : sans ce fsync,
                # le nom peut disparaître à la coupure alors que
                # l'écriture a été rapportée terminée. Échec E/S =
                # refus typé, issue honnêtement inconnue.
                try:
                    durability.fsync_dir_fd(dir_fd)
                except OSError:
                    raise _refuse("durability_failed") from None
            except BaseException:
                if not handle.closed:
                    handle.close()
                try:
                    os.unlink(tmp_name, dir_fd=dir_fd)
                except OSError:
                    pass
                raise
        except ConfinementError as exc:
            self._log_refusal(exc.code)
            raise
        finally:
            os.close(dir_fd)

    def write_bytes(
        self,
        root_name: str,
        relpath: object,
        data: bytes,
        *,
        overwrite: bool = False,
    ) -> None:
        if not isinstance(data, (bytes, bytearray)):
            raise _refuse("invalid_path")
        with self.open_write(root_name, relpath, overwrite=overwrite) as handle:
            handle.write(bytes(data))


# --------------------------------------------------------------------------
# Registre asset_id / output_id (surface IA)
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class AssetRecord:
    """Vue publique d'un asset : aucun chemin, jamais."""

    asset_id: str
    project_id: str
    display_name: str
    kind: str
    sha256: str
    size: int


@dataclass(frozen=True)
class OutputRecord:
    """Vue publique d'une sortie : identifiant + nom d'affichage seulement."""

    output_id: str
    project_id: str
    display_name: str


@dataclass
class _AssetEntry:
    record: AssetRecord
    root_name: str
    relpath: str  # noyau seulement, jamais sérialisé vers l'IA
    revoked: bool = False


@dataclass
class _OutputEntry:
    record: OutputRecord
    root_name: str
    relpath: str
    written: bool = False


def _hash_fd(handle: BinaryIO) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    fd = handle.fileno()
    if hasattr(os, "pread"):
        offset = 0
        while True:
            chunk = os.pread(fd, 1024 * 1024, offset)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
            offset += len(chunk)
    else:
        handle.seek(0)
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
        handle.seek(0)
    return digest.hexdigest(), size


class AssetStore:
    """Registre noyau ``asset_id → fichier confiné`` et ``output_id``.

    ``register_asset``/``allocate_output`` sont des gestes noyau (import
    approuvé, plan approuvé). Tout le reste ne prend que des identifiants
    opaques scopés par projet. Le chemin réel ne vit que dans ce registre
    local ; les records publics n'en contiennent pas.
    """

    def __init__(self, confinement: Confinement) -> None:
        self._conf = confinement
        self._assets: dict[str, _AssetEntry] = {}
        self._outputs: dict[str, _OutputEntry] = {}
        self._lock = threading.RLock()  # réentrant : open_asset sérialise révocation

    # -- assets -----------------------------------------------------------
    def register_asset(
        self,
        project_id: object,
        root_name: str,
        relpath: object,
        kind: str,
        *,
        display_name: Optional[object] = None,
        expected_sha256: Optional[object] = None,
        max_bytes: Optional[int] = None,
    ) -> AssetRecord:
        """Enregistre un fichier déjà copié dans une racine lecture.

        Hash calculé depuis le descripteur confiné ; écart avec
        ``expected_sha256``, hardlink, taille excessive, kind hors liste :
        refus, aucun asset créé.
        """
        project = validate_project_id(project_id)
        if kind not in ASSET_KINDS:
            raise _refuse("invalid_kind")
        if expected_sha256 is not None and (
            not isinstance(expected_sha256, str)
            or not _SHA256_RE.fullmatch(expected_sha256)
        ):
            raise _refuse("invalid_hash")
        parts = validate_relpath(relpath)
        name = (
            validate_display_name(display_name)
            if display_name is not None
            else validate_display_name(parts[-1])
        )
        with self._conf.open_read(root_name, relpath) as handle:
            st = os.fstat(handle.fileno())
            if st.st_nlink > 1:
                # Hardlink vers l'extérieur possible (S5) : refus strict,
                # les assets légitimes sont des copies à nom de hash.
                raise _refuse("hardlink_refused")
            sha256, size = _hash_fd(handle)
        if max_bytes is not None and size > max_bytes:
            raise _refuse("too_large")
        if expected_sha256 is not None and sha256 != expected_sha256:
            raise _refuse("hash_mismatch")
        record = AssetRecord(_new_id("ast_"), project, name, kind, sha256, size)
        with self._lock:
            self._assets[record.asset_id] = _AssetEntry(
                record, root_name, "/".join(parts)
            )
        return record

    def _entry(self, project_id: object, asset_id: object) -> _AssetEntry:
        project = validate_project_id(project_id)
        ident = validate_asset_id(asset_id)
        with self._lock:
            entry = self._assets.get(ident)
        # Inconnu, autre projet, révoqué : même refus, aucune distinction.
        if entry is None or entry.revoked or entry.record.project_id != project:
            self._conf._log_refusal("asset_unavailable", ident)
            raise _refuse("asset_unavailable")
        return entry

    def describe_asset(self, project_id: object, asset_id: object) -> AssetRecord:
        return self._entry(project_id, asset_id).record

    def revoke_asset(self, project_id: object, asset_id: object) -> bool:
        """Révoque ; ``False`` indistinct si inconnu/autre projet/déjà révoqué."""
        try:
            entry = self._entry(project_id, asset_id)
        except ConfinementError:
            return False
        with self._lock:
            entry.revoked = True
        return True

    def open_asset(
        self, project_id: object, asset_id: object, *, verify_hash: bool = True
    ) -> BinaryIO:
        """Ouvre l'asset confiné ; hash + hardlink revérifiés avant usage.

        Couvre S1/S4 : fichier remplacé par un symlink (refus d'ouverture),
        contenu remplacé (hash divergent), hardlink ajouté. Le descripteur
        rendu est épinglé : un échange ultérieur sur disque ne le redirige pas.
        ``verify_hash=False`` est réservé au noyau (ex. relecture immédiate
        d'un descripteur déjà vérifié) et ne doit jamais venir de l'IA.
        """
        # Révocation sérialisée avec l'ouverture : soit le descripteur est
        # obtenu avant la révocation (usage en cours légitime, épinglé),
        # soit la révocation gagne et l'ouverture est refusée.
        with self._lock:
            entry = self._entry(project_id, asset_id)
            try:
                handle = self._conf.open_read(entry.root_name, entry.relpath)
            except ConfinementError:
                self._conf._log_refusal("asset_unavailable",
                                        entry.record.asset_id)
                raise _refuse("asset_unavailable") from None
        try:
            st = os.fstat(handle.fileno())
            if st.st_nlink > 1:
                raise _refuse("hardlink_refused")
            if verify_hash:
                sha256, size = _hash_fd(handle)
                if sha256 != entry.record.sha256 or size != entry.record.size:
                    raise _refuse("hash_mismatch")
            handle.seek(0)
            return handle
        except BaseException as exc:
            handle.close()
            if isinstance(exc, ConfinementError):
                self._conf._log_refusal(exc.code, entry.record.asset_id)
            raise

    def read_asset_bytes(
        self, project_id: object, asset_id: object, *, max_bytes: int
    ) -> bytes:
        entry = self._entry(project_id, asset_id)
        if entry.record.size > max_bytes:
            raise _refuse("too_large")
        with self.open_asset(project_id, asset_id) as handle:
            data = handle.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise _refuse("too_large")
        return data

    def asset_path_for_engine(self, project_id: object, asset_id: object) -> Path:
        """Chemin résolu pour un moteur externe (noyau seulement, jamais IA).

        Hash revérifié depuis le descripteur juste avant le retour. Course
        résiduelle assumée : le moteur doit appliquer ses racines
        (``Confinement.roots_for_engine``) à l'ouverture, couche 2 t19-a.
        """
        entry = self._entry(project_id, asset_id)
        with self.open_asset(project_id, asset_id):
            pass
        root = self._conf._root("read", entry.root_name)
        return root.canonical.joinpath(*entry.relpath.split("/"))

    # -- sorties ----------------------------------------------------------
    def allocate_output(
        self,
        project_id: object,
        display_stem: object,
        extension: object,
        *,
        root_name: str = "exports",
    ) -> OutputRecord:
        """Alloue un ``output_id`` ; le noyau génère le nom de fichier.

        ``display_stem`` validé (aucun séparateur/traversée), extension
        imposée par le preset appelant, nom final ``<output_id>-<stem><ext>``
        dans la racine écriture — jamais dérivé librement d'un titre IA (T10).
        """
        project = validate_project_id(project_id)
        stem = validate_display_name(display_stem)
        if "." in stem:
            raise _refuse("invalid_name")  # l'extension vient du preset
        if not isinstance(extension, str) or not _EXTENSION_RE.fullmatch(extension):
            raise _refuse("invalid_name")
        self._conf._root("write", root_name)  # fail-closed si racine absente
        record = OutputRecord(
            _new_id("out_"), project, f"{stem}{extension}"
        )
        relpath = f"{record.output_id}-{stem}{extension}"
        validate_relpath(relpath)
        # Préflight complet dès l'allocation (racine, deny_write, liens
        # d'ancêtres) : pas d'output_id promis puis impossible à écrire.
        self._conf.check_write(root_name, relpath, create_parents=True)
        with self._lock:
            self._outputs[record.output_id] = _OutputEntry(record, root_name, relpath)
        return record

    def _output_entry(self, project_id: object, output_id: object) -> _OutputEntry:
        project = validate_project_id(project_id)
        ident = validate_output_id(output_id)
        with self._lock:
            entry = self._outputs.get(ident)
        if entry is None or entry.record.project_id != project:
            self._conf._log_refusal("output_unavailable", ident)
            raise _refuse("output_unavailable")
        return entry

    @contextmanager
    def open_output(
        self, project_id: object, output_id: object, *, overwrite: bool = False
    ) -> Iterator[BinaryIO]:
        """Écrit la sortie allouée, atomiquement, dans sa racine écriture."""
        entry = self._output_entry(project_id, output_id)
        with self._conf.open_write(
            entry.root_name, entry.relpath, overwrite=overwrite
        ) as handle:
            yield handle
        with self._lock:
            entry.written = True

    def write_output_bytes(
        self, project_id: object, output_id: object, data: bytes,
        *, overwrite: bool = False,
    ) -> OutputRecord:
        entry = self._output_entry(project_id, output_id)
        self._conf.write_bytes(
            entry.root_name, entry.relpath, data, overwrite=overwrite
        )
        with self._lock:
            entry.written = True
        return entry.record

    def output_path_for_engine(self, project_id: object, output_id: object) -> Path:
        """Chemin de sortie pour le moteur (noyau seulement, jamais IA)."""
        entry = self._output_entry(project_id, output_id)
        self._conf.check_write(entry.root_name, entry.relpath, create_parents=True)
        root = self._conf._root("write", entry.root_name)
        return root.canonical.joinpath(*entry.relpath.split("/"))
