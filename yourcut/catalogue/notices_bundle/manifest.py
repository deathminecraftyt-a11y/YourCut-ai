"""Manifeste notices bundle — logique pure (aucune E/S, aucun réseau).

Prototype issu de ``docs/catalogue/attribution-craft-libs.md`` et de
l'étape 1 de ``docs/catalogue/plan-licence-suite.md`` : les notices
amont épinglées par app (révision du ``Cargo.lock``) sont décrites par
des entrées ``(app, révision, document, sha256, taille)``. Le manifeste
déduplique les contenus byte-identiques (même sha256) en un seul
« blob » tout en gardant la table de correspondance app → blob, et
refuse (fail-closed) :

- doublon ``(app, document)``, même identique ou avec une autre
  révision — une app épingle une seule révision, un document par app ;
- une même app déclarée avec deux révisions différentes ;
- même sha256 mais tailles différentes (incohérence de contenu) ;
- hash ou taille observés différents de l'entrée déclarée
  (``verify_content`` sur octets injectés, ``verify_observed`` sur
  mesures injectées) ;
- formats invalides (révision non 40-hex, sha256 non 64-hex,
  taille non positive, document qui n'est pas un nom de fichier simple).

Aucun contenu de notice n'est lu, copié ou embarqué ici : seuls des
métadonnées (hash/taille) circulent. Le nom de fichier proposé pour un
blob est dérivé du hash ; la destination réelle dans ``LICENSES/``
reste la décision du coordinateur (propriétaire de cette zone).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence, Tuple, Union

__all__ = [
    "Blob",
    "DuplicateEntryError",
    "HashMismatchError",
    "InconsistentContentError",
    "InconsistentRevisionError",
    "InvalidEntryError",
    "Manifest",
    "NoticeEntry",
    "NoticesBundleError",
    "ObservedContent",
    "SizeMismatchError",
    "build_manifest",
    "entries_from_dicts",
    "render_markdown",
    "verify_content",
    "verify_observed",
]

_APP_RE = re.compile(r"^[a-z][a-z0-9_-]*$")
_REVISION_RE = re.compile(r"^[0-9a-f]{40}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DOCUMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_PREFIX_RE = re.compile(r"^[a-z][a-z0-9-]*$")


class NoticesBundleError(ValueError):
    """Base : toute entrée/manifeste refusé par le prototype."""


class InvalidEntryError(NoticesBundleError):
    """Format invalide ou manifeste vide."""


class DuplicateEntryError(NoticesBundleError):
    """Deux entrées pour le même (app, document)."""


class InconsistentRevisionError(NoticesBundleError):
    """Une même app déclarée avec plusieurs révisions épinglées."""


class InconsistentContentError(NoticesBundleError):
    """Même sha256, tailles différentes (ou collision de nom proposé)."""


class HashMismatchError(NoticesBundleError):
    """Hash observé différent du hash déclaré."""


class SizeMismatchError(NoticesBundleError):
    """Taille observée différente de la taille déclarée."""


def _check_size(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise InvalidEntryError(
            f"{label}: taille invalide {value!r} (entier > 0 requis)")
    return value


@dataclass(frozen=True)
class NoticeEntry:
    """Une notice amont épinglée : app, révision, document, hash, taille."""

    app: str
    revision: str
    document: str
    sha256: str
    size_bytes: int

    def __post_init__(self) -> None:
        if not isinstance(self.app, str) or not _APP_RE.match(self.app):
            raise InvalidEntryError(f"app invalide: {self.app!r}")
        if not isinstance(self.revision, str) \
                or not _REVISION_RE.match(self.revision):
            raise InvalidEntryError(
                f"{self.app}/{self.document}: révision invalide "
                f"{self.revision!r} (40 hex minuscules requis)")
        if not isinstance(self.document, str) \
                or not _DOCUMENT_RE.match(self.document) \
                or ".." in self.document:
            raise InvalidEntryError(
                f"document invalide: {self.document!r} "
                "(nom de fichier simple requis, sans chemin)")
        if not isinstance(self.sha256, str) \
                or not _SHA256_RE.match(self.sha256):
            raise InvalidEntryError(
                f"{self.app}/{self.document}: sha256 invalide "
                f"{self.sha256!r} (64 hex minuscules requis)")
        _check_size(self.size_bytes, f"{self.app}/{self.document}")

    @property
    def key(self) -> Tuple[str, str]:
        return (self.app, self.document)

    def to_dict(self) -> dict:
        return {
            "app": self.app,
            "revision": self.revision,
            "document": self.document,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
        }


@dataclass(frozen=True)
class ObservedContent:
    """Mesure injectée d'un contenu réel (hash + taille), sans les octets."""

    sha256: str
    size_bytes: int

    def __post_init__(self) -> None:
        if not isinstance(self.sha256, str) \
                or not _SHA256_RE.match(self.sha256):
            raise InvalidEntryError(
                f"sha256 observé invalide: {self.sha256!r}")
        _check_size(self.size_bytes, "contenu observé")


@dataclass(frozen=True)
class Blob:
    """Un contenu distinct (un sha256), référencé par 1..n entrées."""

    sha256: str
    size_bytes: int
    documents: Tuple[str, ...]
    references: Tuple[NoticeEntry, ...]
    proposed_filename: str

    def to_dict(self) -> dict:
        return {
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "documents": list(self.documents),
            "proposed_filename": self.proposed_filename,
            "references": [
                {"app": e.app, "revision": e.revision,
                 "document": e.document}
                for e in self.references
            ],
        }


@dataclass(frozen=True)
class Manifest:
    """Entrées triées + blobs dédupliqués, totaux dérivés."""

    entries: Tuple[NoticeEntry, ...]
    blobs: Tuple[Blob, ...]

    @property
    def bytes_naive(self) -> int:
        """Somme si chaque entrée était copiée séparément."""
        return sum(e.size_bytes for e in self.entries)

    @property
    def bytes_deduped(self) -> int:
        """Somme des contenus distincts réellement à embarquer."""
        return sum(b.size_bytes for b in self.blobs)

    @property
    def bytes_saved(self) -> int:
        return self.bytes_naive - self.bytes_deduped

    def blob_for(self, app: str, document: str) -> Blob:
        for blob in self.blobs:
            for entry in blob.references:
                if entry.key == (app, document):
                    return blob
        raise NoticesBundleError(
            f"aucune entrée {app}/{document} dans le manifeste")

    def to_dict(self) -> dict:
        return {
            "schema_version": 1,
            "kind": "notices-bundle-manifest-prototype",
            "entries": [e.to_dict() for e in self.entries],
            "blobs": [b.to_dict() for b in self.blobs],
            "totals": {
                "entries": len(self.entries),
                "blobs": len(self.blobs),
                "bytes_naive": self.bytes_naive,
                "bytes_deduped": self.bytes_deduped,
                "bytes_saved": self.bytes_saved,
            },
        }


def _proposed_filename(prefix: str, document: str, sha256: str) -> str:
    stem, dot, suffix = document.rpartition(".")
    if not dot or not stem:
        stem, suffix = document, ""
    else:
        suffix = "." + suffix
    return f"{prefix}-{stem}-{sha256[:12]}{suffix}"


def build_manifest(entries: Iterable[NoticeEntry],
                   prefix: str = "craft-libs") -> Manifest:
    """Valide les entrées et déduplique par sha256. Fail-closed."""
    if not isinstance(prefix, str) or not _PREFIX_RE.match(prefix):
        raise InvalidEntryError(f"préfixe invalide: {prefix!r}")
    entries = tuple(entries)
    if not entries:
        raise InvalidEntryError("manifeste vide: aucune entrée")
    for entry in entries:
        if not isinstance(entry, NoticeEntry):
            raise InvalidEntryError(f"entrée non NoticeEntry: {entry!r}")

    seen_keys = set()
    revision_by_app = {}
    size_by_hash = {}
    for entry in entries:
        if entry.key in seen_keys:
            raise DuplicateEntryError(
                f"doublon {entry.app}/{entry.document}: une seule "
                "entrée par app et document (révision épinglée unique)")
        seen_keys.add(entry.key)
        known_revision = revision_by_app.setdefault(entry.app,
                                                    entry.revision)
        if known_revision != entry.revision:
            raise InconsistentRevisionError(
                f"{entry.app}: deux révisions épinglées "
                f"({known_revision[:7]} et {entry.revision[:7]})")
        known_size = size_by_hash.setdefault(entry.sha256,
                                             entry.size_bytes)
        if known_size != entry.size_bytes:
            raise InconsistentContentError(
                f"sha256 {entry.sha256[:12]}…: tailles incohérentes "
                f"({known_size} et {entry.size_bytes} octets)")

    ordered = tuple(sorted(entries, key=lambda e: (e.app, e.document)))
    by_hash = {}
    for entry in ordered:
        by_hash.setdefault(entry.sha256, []).append(entry)

    blobs = []
    seen_filenames = {}
    for sha256 in sorted(by_hash):
        references = tuple(by_hash[sha256])
        documents = tuple(sorted({e.document for e in references}))
        filename = _proposed_filename(prefix, documents[0], sha256)
        other = seen_filenames.setdefault(filename, sha256)
        if other != sha256:
            raise InconsistentContentError(
                f"collision de nom proposé {filename} entre "
                f"{other[:12]}… et {sha256[:12]}…")
        blobs.append(Blob(
            sha256=sha256,
            size_bytes=references[0].size_bytes,
            documents=documents,
            references=references,
            proposed_filename=filename,
        ))
    blobs.sort(key=lambda b: (b.documents[0], b.sha256))
    return Manifest(entries=ordered, blobs=tuple(blobs))


def verify_content(entry: NoticeEntry, content: bytes) -> None:
    """Refuse si les octets injectés ne sont pas le contenu déclaré."""
    if not isinstance(content, (bytes, bytearray)):
        raise InvalidEntryError(
            f"{entry.app}/{entry.document}: contenu non-bytes "
            f"{type(content).__name__}")
    if len(content) != entry.size_bytes:
        raise SizeMismatchError(
            f"{entry.app}/{entry.document}: taille observée "
            f"{len(content)} != déclarée {entry.size_bytes}")
    digest = hashlib.sha256(bytes(content)).hexdigest()
    if digest != entry.sha256:
        raise HashMismatchError(
            f"{entry.app}/{entry.document}: sha256 observé {digest} "
            f"!= déclaré {entry.sha256}")


def verify_observed(
        entries: Iterable[NoticeEntry],
        observed: Mapping[Tuple[str, str],
                          Union[ObservedContent, Tuple[str, int]]],
        prefix: str = "craft-libs") -> Manifest:
    """Refuse manquant, surnuméraire, ou hash/taille observés divergents.

    ``observed`` est indexé par ``(app, document)`` : c'est la mesure
    qu'un collecteur (hors prototype) ferait sur les fichiers réels
    avant copie. Retourne le manifeste validé.
    """
    manifest = build_manifest(entries, prefix=prefix)
    declared = {e.key: e for e in manifest.entries}
    for key in sorted(observed):
        if key not in declared:
            raise NoticesBundleError(
                f"contenu observé surnuméraire {key[0]}/{key[1]}: "
                "aucune entrée déclarée")
    for key, entry in sorted(declared.items()):
        if key not in observed:
            raise NoticesBundleError(
                f"contenu observé manquant {key[0]}/{key[1]}: "
                "entrée déclarée non mesurée")
        measure = observed[key]
        if not isinstance(measure, ObservedContent):
            try:
                sha256, size_bytes = measure
            except (TypeError, ValueError) as exc:
                raise InvalidEntryError(
                    f"{key[0]}/{key[1]}: mesure illisible {measure!r}"
                ) from exc
            measure = ObservedContent(sha256=sha256,
                                      size_bytes=size_bytes)
        if measure.size_bytes != entry.size_bytes:
            raise SizeMismatchError(
                f"{key[0]}/{key[1]}: taille observée "
                f"{measure.size_bytes} != déclarée {entry.size_bytes}")
        if measure.sha256 != entry.sha256:
            raise HashMismatchError(
                f"{key[0]}/{key[1]}: sha256 observé {measure.sha256} "
                f"!= déclaré {entry.sha256}")
    return manifest


_ENTRY_KEYS = frozenset(
    {"app", "revision", "document", "sha256", "size_bytes"})


def entries_from_dicts(rows: Sequence[Mapping]) -> Tuple[NoticeEntry, ...]:
    """Relit des entrées sérialisées ; clés inconnues/manquantes refusées."""
    entries = []
    for row in rows:
        if not isinstance(row, Mapping):
            raise InvalidEntryError(f"entrée non-mapping: {row!r}")
        keys = frozenset(row)
        if keys != _ENTRY_KEYS:
            raise InvalidEntryError(
                f"clés d'entrée invalides {sorted(keys)} "
                f"(attendu {sorted(_ENTRY_KEYS)})")
        entries.append(NoticeEntry(
            app=row["app"], revision=row["revision"],
            document=row["document"], sha256=row["sha256"],
            size_bytes=row["size_bytes"]))
    return tuple(entries)


def render_markdown(manifest: Manifest) -> str:
    """Table de correspondance app → blob, déterministe."""
    lines = [
        "| App | Révision | Document | Taille (o) | sha256 | Blob |",
        "|---|---|---|---:|---|---|",
    ]
    for entry in manifest.entries:
        blob = manifest.blob_for(entry.app, entry.document)
        lines.append(
            f"| {entry.app} | `{entry.revision[:7]}` "
            f"| {entry.document} | {entry.size_bytes} "
            f"| `{entry.sha256[:12]}…` | `{blob.proposed_filename}` |")
    lines.append("")
    lines.append(
        f"{len(manifest.entries)} entrées, {len(manifest.blobs)} "
        f"contenus distincts, {manifest.bytes_deduped} o dédupliqués "
        f"(contre {manifest.bytes_naive} o en copies par entrée, "
        f"{manifest.bytes_saved} o économisés).")
    return "\n".join(lines) + "\n"
