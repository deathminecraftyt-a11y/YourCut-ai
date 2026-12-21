"""Durabilité coupure électrique du noyau YourCut (tâche 4c).

Kill -9 ne perd que le processus ; une coupure électrique perd aussi
tout ce que le système de fichiers n'a pas confirmé sur le support :

1. le **contenu** d'un fichier temporaire doit être fsyncé *avant*
   ``os.replace``/``os.link``/``os.rename`` qui le publie, sinon le nom
   durable peut pointer sur des octets jamais écrits ;
2. l'**entrée de dossier** créée/déplacée/supprimée par la publication
   doit être fsyncée *après* (fsync du dossier parent), sinon le nom
   peut disparaître — ou l'ancien nom réapparaître — au redémarrage ;
3. les **dossiers parents nouvellement créés** ont eux-mêmes une
   entrée dans leur propre parent : sans fsync de la chaîne, tout un
   sous-arbre pourtant fsyncé feuille par feuille peut s'évanouir.

Politique d'erreur : un fsync qui échoue pour une vraie raison d'E/S
(EIO…) **propage** — rapporter un succès non durable serait une perte
silencieuse. Seuls les refus « non supporté » (EINVAL/ENOTSUP/
EOPNOTSUPP/ENOSYS, certains stockages réseau/cloud/exFAT) sont tolérés
et signalés par le retour ``False`` : l'atomicité du rename subsiste,
la durabilité coupure n'est alors pas garantie sur ce support.

Limites plateforme assumées, non prouvées ici (Linux seulement) :

- Windows : Python ne sait pas ouvrir un dossier pour le fsyncer
  (il faudrait ``CreateFile`` + ``FlushFileBuffers`` en ctypes, non
  testé) ; ``fsync_dir`` y est un no-op ``False``. Le fsync fichier,
  lui, vaut ``FlushFileBuffers``.
- macOS : ``fsync`` ne vide pas le cache du disque ; on demande
  ``F_FULLFSYNC`` quand il est disponible, repli ``fsync`` sinon.
- Un support qui ment sur ses fsync (cache volatile non protégé,
  firmware) reste hors de portée logicielle.
"""
from __future__ import annotations

import errno
import os
import sys
from pathlib import Path

__all__ = [
    "ensure_dir",
    "fsync_chain",
    "fsync_dir",
    "fsync_dir_fd",
    "fsync_fd",
]

_UNSUPPORTED = frozenset(
    code for code in (errno.EINVAL, getattr(errno, "ENOTSUP", None),
                      getattr(errno, "EOPNOTSUPP", None), errno.ENOSYS)
    if code is not None)

# macOS <sys/fcntl.h> : F_FULLFSYNC force l'écriture jusqu'au support.
_F_FULLFSYNC = 51


def fsync_fd(fd: int) -> None:
    """Fsync d'un fichier (ou dossier) ouvert ; propage toute erreur."""
    if sys.platform == "darwin":  # pragma: no cover - non testé ici
        try:
            import fcntl
            fcntl.fcntl(fd, _F_FULLFSYNC)
            return
        except OSError as exc:
            if exc.errno not in _UNSUPPORTED:
                raise
    os.fsync(fd)


def fsync_dir_fd(fd: int) -> bool:
    """Fsync d'un dossier déjà ouvert (descripteur épinglé).

    ``True`` si confirmé, ``False`` si le support ne sait pas fsyncer
    un dossier ; toute autre erreur E/S propage.
    """
    if os.name == "nt":  # pragma: no cover - Windows non testé ici
        return False
    try:
        fsync_fd(fd)
    except OSError as exc:
        if exc.errno in _UNSUPPORTED:
            return False
        raise
    return True


def fsync_dir(path) -> bool:
    """Fsync du dossier ``path`` : persiste ses entrées (créations,
    renames, suppressions) et ses métadonnées. Voir ``fsync_dir_fd``."""
    if os.name == "nt":  # pragma: no cover - Windows non testé ici
        return False
    try:
        fd = os.open(path, os.O_RDONLY
                     | getattr(os, "O_DIRECTORY", 0)
                     | getattr(os, "O_CLOEXEC", 0))
    except OSError as exc:
        if exc.errno in _UNSUPPORTED:
            return False
        raise
    try:
        return fsync_dir_fd(fd)
    finally:
        os.close(fd)


def fsync_chain(path, stop=None) -> bool:
    """Fsync ``path`` puis chaque ancêtre jusqu'à ``stop`` inclus.

    Sans ``stop``, seul ``path`` est fsyncé. ``stop`` doit être
    ``path`` ou un de ses ancêtres (comparaison lexicale absolue, sans
    résolution de liens : l'appelant désigne sa frontière, ex. la
    racine du bundle et son parent). Retourne ``False`` si au moins un
    dossier de la chaîne n'a pas pu être confirmé (non supporté).
    """
    cursor = Path(path).absolute()
    boundary = Path(stop).absolute() if stop is not None else cursor
    if boundary != cursor and boundary not in cursor.parents:
        raise ValueError("fsync_chain : stop n'est pas un ancêtre de path")
    durable = True
    while True:
        durable = fsync_dir(cursor) and durable
        if cursor == boundary:
            return durable
        cursor = cursor.parent


def ensure_dir(path) -> tuple:
    """Crée ``path`` et ses parents manquants, entrées fsyncées.

    Retourne le tuple des dossiers créés (du plus haut au plus bas),
    ``()`` s'ils existaient déjà. Chaque dossier créé voit son entrée
    confirmée par un fsync de son parent, du haut vers le bas. Si un
    fsync échoue, les dossiers créés (encore vides) sont retirés au
    mieux avant de propager : un nouvel essai recrée et re-fsynce au
    lieu de croire durable une chaîne qui ne l'est pas.
    """
    target = Path(path).absolute()
    if target.is_dir():
        return ()
    missing = []
    cursor = target
    while not os.path.lexists(cursor):
        missing.append(cursor)
        if cursor.parent == cursor:
            break
        cursor = cursor.parent
    target.mkdir(parents=True, exist_ok=True)
    if not target.is_dir():
        raise NotADirectoryError(f"dossier non créable : {target}")
    created = tuple(reversed(missing))
    try:
        for directory in created:
            fsync_dir(directory.parent)
            fsync_dir(directory)
    except BaseException:
        for directory in reversed(created):
            try:
                directory.rmdir()
            except OSError:
                pass
        raise
    return created
