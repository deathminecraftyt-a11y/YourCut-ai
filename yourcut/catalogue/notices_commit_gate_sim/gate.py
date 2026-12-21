"""Garde du lot notices avant commit — logique pure, aucun git réel.

Objet : garantir qu'un commit du lot « notices craft-libs » ne contient
QUE les 9 fichiers déclarés, avec exactement les hash SHA-256 déclarés.
Le staging exact est exigé : tout fichier en trop (extra), tout fichier
absent (manquant), tout hash différent, tout doublon et tout chemin non
canonique font échouer la garde.

Ce module ne lit ni le disque, ni l'index git, ni le réseau : l'appelant
fournit la liste des entrées stagées ``(chemin, sha256)`` (par exemple
extraite plus tard de ``git diff --cached`` — ce câblage n'existe pas
ici et n'est pas prouvé). La garde ne normalise rien en silence : une
variante de casse, un ``./`` ou un hash en majuscules sont refusés,
pas corrigés.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Mapping, Tuple, Union

# Les 9 fichiers du lot, hash SHA-256 déclarés.
# Recalculés sur disque le 2026-12-21 (sha256sum LICENSES/craft/craft-libs-*)
# et cohérents avec PINNED_SHA256 de notices_bundle_gate. Si un fichier
# du lot change légitimement, ce manifeste doit être mis à jour dans le
# même commit — sinon la garde refuse, c'est son rôle.
DECLARED_LOT: Tuple[Tuple[str, str], ...] = (
    ("LICENSES/craft/craft-libs-ATTRIBUTION-effectcraft-a754ce6.md",
     "4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e"),
    ("LICENSES/craft/craft-libs-ATTRIBUTION-filmcraft-52b9746.md",
     "07f8e3bf19f68eafdc0f993776ff22354ad7122a8fc80c720dc601681f2dcd33"),
    ("LICENSES/craft/craft-libs-ATTRIBUTION-soundcraft-abe14c9.md",
     "4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e"),
    ("LICENSES/craft/craft-libs-MIT-effectcraft-a754ce6.txt",
     "2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26"),
    ("LICENSES/craft/craft-libs-MIT-filmcraft-52b9746.txt",
     "2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26"),
    ("LICENSES/craft/craft-libs-MIT-soundcraft-abe14c9.txt",
     "2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26"),
    ("LICENSES/craft/craft-libs-NOTICE-effectcraft-a754ce6.txt",
     "03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54"),
    ("LICENSES/craft/craft-libs-NOTICE-filmcraft-52b9746.txt",
     "03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54"),
    ("LICENSES/craft/craft-libs-NOTICE-soundcraft-abe14c9.txt",
     "03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54"),
)

DECLARED_PATHS: Tuple[str, ...] = tuple(p for p, _ in DECLARED_LOT)
DECLARED_HASHES: Dict[str, str] = dict(DECLARED_LOT)

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class Violation:
    code: str
    path: str
    detail: str = ""


@dataclass(frozen=True)
class GateResult:
    ok: bool
    violations: Tuple[Violation, ...]

    def codes(self) -> Tuple[str, ...]:
        return tuple(v.code for v in self.violations)


def _path_violation(path: object) -> str:
    """Retourne un détail si le chemin n'est pas canonique, sinon ''.

    Canonique = relatif, séparateurs '/', ASCII imprimable, sans segment
    vide, '.' ou '..', sans espace en bord. Aucune normalisation : tout
    écart est un refus explicite, pour qu'un chemin « presque pareil »
    ne passe jamais pour un fichier du lot.
    """
    if not isinstance(path, str):
        return "chemin non textuel"
    if not path:
        return "chemin vide"
    if path != path.strip():
        return "espaces en bord de chemin"
    if "\\" in path:
        return "séparateur antislash"
    if path.startswith("/"):
        return "chemin absolu"
    if any(ord(c) < 0x21 or ord(c) > 0x7E for c in path):
        return "caractère non ASCII imprimable"
    for segment in path.split("/"):
        if segment in ("", ".", ".."):
            return "segment non canonique: %r" % segment
    return ""


def check_staging(
    entries: Union[Mapping[str, str], Iterable[Tuple[str, str]]],
) -> GateResult:
    """Vérifie qu'un staging est exactement le lot déclaré.

    ``entries`` : mapping chemin -> sha256, ou itérable de paires
    (chemin, sha256) — la forme paires permet de détecter les doublons.
    Accepté ssi : les 9 chemins déclarés, chacun une seule fois, chacun
    avec son hash déclaré, et rien d'autre.
    """
    if isinstance(entries, Mapping):
        pairs: List[Tuple[object, object]] = list(entries.items())
    else:
        pairs = [tuple(e) if not isinstance(e, str) else (e,)  # type: ignore[arg-type]
                 for e in entries]

    violations: List[Violation] = []
    seen: Dict[str, str] = {}

    for pair in pairs:
        if len(pair) != 2:
            violations.append(Violation(
                "ENTRY_MALFORMED", repr(pair),
                "entrée attendue: (chemin, sha256)"))
            continue
        path, digest = pair
        detail = _path_violation(path)
        if detail:
            violations.append(Violation(
                "PATH_NOT_CANONICAL", repr(path), detail))
            continue
        assert isinstance(path, str)
        if path in seen:
            violations.append(Violation(
                "DUPLICATE_PATH", path,
                "chemin stagé plusieurs fois"))
            continue
        if not isinstance(digest, str) or not _SHA256_RE.fullmatch(digest):
            violations.append(Violation(
                "HASH_MALFORMED", path,
                "sha256 attendu: 64 hex minuscules"))
            # On enregistre quand même le chemin pour ne pas ajouter un
            # MISSING_FILE redondant par-dessus le vrai problème.
            seen[path] = ""
            continue
        seen[path] = digest

    for path in sorted(seen):
        if path not in DECLARED_HASHES:
            violations.append(Violation(
                "EXTRA_FILE", path,
                "hors du lot déclaré de 9 fichiers"))
        elif seen[path] and seen[path] != DECLARED_HASHES[path]:
            violations.append(Violation(
                "HASH_MISMATCH", path,
                "déclaré %s, stagé %s" % (DECLARED_HASHES[path], seen[path])))

    for path in DECLARED_PATHS:
        if path not in seen:
            violations.append(Violation(
                "MISSING_FILE", path,
                "fichier du lot absent du staging"))

    return GateResult(ok=not violations, violations=tuple(violations))
