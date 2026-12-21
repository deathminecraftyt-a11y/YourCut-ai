"""Collecteur notices craft-libs — logique pure, lecture seule par design.

Prototype suivant ``docs/catalogue/notices-bundle-prototype.md`` : le
manifeste (``yourcut.catalogue.notices_bundle``) recevait entrées et
mesures injectées ; ce module est l'étape d'avant, toujours sans E/S :

1. ``parse_cargo_lock`` extrait la révision craft-libs épinglée d'un
   texte ``Cargo.lock`` **injecté** (sources
   ``git+https://github.com/storytold/craft-libs?rev=<40hex>#<40hex>``) ;
2. ``resolve_checkout`` choisit, dans un listing de cache Cargo
   **injecté**, le checkout correspondant à une révision
   (``craft-libs-<hash>/<rev7>``) ;
3. ``collect_entries`` combine révisions parsées et mesures
   **injectées** ``(app, document) -> (sha256, taille)`` en entrées
   ``NoticeEntry`` puis en manifeste dédupliqué ;
4. ``collect_and_verify`` confronte en plus la collecte aux entrées
   déclarées (fixtures citées) : dérive de révision ou de hash refusée.

Aucun fichier n'est lu, copié ou écrit ici, aucun réseau, **aucune
copie dans ``LICENSES/``** : un futur exécutant lira les ``Cargo.lock``
et le cache en lecture seule, mesurera (``measure_content`` sur octets
injectés) et passera les résultats à ces fonctions. La copie éventuelle
reste la décision du coordinateur, propriétaire de ``LICENSES/``.

Refus fail-closed : source craft-libs absente, mal formée (révision
courte, ``branch=``/``tag=`` au lieu de ``rev=``, fragment différent du
``rev=``), deux révisions distinctes dans un même lock (une app épingle
une seule révision), checkout absent ou ambigu, mesure manquante ou
surnuméraire, document qui n'est pas un nom de fichier simple.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Iterable, Mapping, Tuple, Union

from yourcut.catalogue.notices_bundle.manifest import (
    Manifest,
    NoticeEntry,
    ObservedContent,
    build_manifest,
    verify_observed,
)

__all__ = [
    "DEFAULT_DOCUMENTS",
    "DEFAULT_REPO_URL",
    "AmbiguousCheckoutError",
    "AmbiguousRevisionError",
    "CheckoutNotFoundError",
    "CollecteurError",
    "Collection",
    "LockParseError",
    "MeasureError",
    "PinnedRevision",
    "RevisionDriftError",
    "collect_and_verify",
    "collect_entries",
    "document_path",
    "measure_content",
    "parse_app_revisions",
    "parse_cargo_lock",
    "resolve_checkout",
]

DEFAULT_REPO_URL = "https://github.com/storytold/craft-libs"
DEFAULT_DOCUMENTS = (
    "ATTRIBUTION.md", "LICENSE-APACHE", "LICENSE-MIT", "NOTICE")

_APP_RE = re.compile(r"^[a-z][a-z0-9_-]*$")
_REVISION_RE = re.compile(r"^[0-9a-f]{40}$")
_DOCUMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
# Toute ligne source mentionnant le dépôt, pour ne rien laisser passer
# en silence : une source craft-libs non conforme est refusée, pas ignorée.
_SOURCE_LINE_RE = re.compile(r'^\s*source\s*=\s*"(?P<source>[^"]*)"\s*$',
                             re.MULTILINE)
_CHECKOUT_PARENT_RE = re.compile(r"^craft-libs-[0-9a-f]+$")


class CollecteurError(ValueError):
    """Base : toute collecte refusée par le prototype."""


class LockParseError(CollecteurError):
    """Cargo.lock injecté illisible ou source craft-libs mal formée."""


class AmbiguousRevisionError(CollecteurError):
    """Deux révisions craft-libs distinctes dans un même Cargo.lock."""


class CheckoutNotFoundError(CollecteurError):
    """Aucun checkout du cache injecté pour la révision demandée."""


class AmbiguousCheckoutError(CollecteurError):
    """Plusieurs checkouts du cache injecté pour la même révision."""


class MeasureError(CollecteurError):
    """Mesures injectées manquantes, surnuméraires ou illisibles."""


class RevisionDriftError(CollecteurError):
    """Révision parsée différente de la révision déclarée pour l'app."""


@dataclass(frozen=True)
class PinnedRevision:
    """Révision unique épinglée par un Cargo.lock + occurrences vues."""

    revision: str
    occurrences: int

    def __post_init__(self) -> None:
        if not isinstance(self.revision, str) \
                or not _REVISION_RE.match(self.revision):
            raise LockParseError(
                f"révision invalide: {self.revision!r} "
                "(40 hex minuscules requis)")
        if isinstance(self.occurrences, bool) \
                or not isinstance(self.occurrences, int) \
                or self.occurrences <= 0:
            raise LockParseError(
                f"occurrences invalides: {self.occurrences!r}")

    @property
    def short(self) -> str:
        """Forme courte (7 hex) : nom du dossier de checkout Cargo."""
        return self.revision[:7]


@dataclass(frozen=True)
class Collection:
    """Résultat d'une collecte : révisions parsées, entrées, manifeste."""

    revisions: Tuple[Tuple[str, PinnedRevision], ...]
    entries: Tuple[NoticeEntry, ...]
    manifest: Manifest

    def revision_of(self, app: str) -> str:
        for name, pinned in self.revisions:
            if name == app:
                return pinned.revision
        raise CollecteurError(f"app inconnue dans la collecte: {app!r}")

    def to_dict(self) -> dict:
        return {
            "schema_version": 1,
            "kind": "notices-collecteur-prototype",
            "revisions": {
                app: {"revision": pinned.revision,
                      "occurrences": pinned.occurrences}
                for app, pinned in self.revisions
            },
            "manifest": self.manifest.to_dict(),
        }


def _strict_source_re(repo_url: str) -> re.Pattern:
    return re.compile(
        r"^git\+" + re.escape(repo_url)
        + r"\?rev=(?P<rev>[0-9a-f]{40})#(?P<fragment>[0-9a-f]{40})$")


def parse_cargo_lock(lock_text: str,
                     repo_url: str = DEFAULT_REPO_URL) -> PinnedRevision:
    """Révision craft-libs épinglée dans un texte Cargo.lock injecté.

    Toutes les sources du dépôt doivent être strictement
    ``git+<repo_url>?rev=<40hex>#<même 40hex>`` et porter la même
    révision (une app épingle une seule révision, répétée par package).
    Les sources d'autres dépôts/registres sont ignorées.
    """
    if not isinstance(lock_text, str) or not lock_text.strip():
        raise LockParseError("Cargo.lock injecté vide ou non-texte")
    if not isinstance(repo_url, str) or not repo_url.startswith("https://"):
        raise LockParseError(f"repo_url invalide: {repo_url!r}")
    strict = _strict_source_re(repo_url)
    revisions = {}
    for match in _SOURCE_LINE_RE.finditer(lock_text):
        source = match.group("source")
        if repo_url not in source:
            continue
        parsed = strict.match(source)
        if parsed is None:
            raise LockParseError(
                f"source craft-libs mal formée, refusée: {source!r} "
                "(attendu git+<repo>?rev=<40hex>#<40hex>)")
        if parsed.group("rev") != parsed.group("fragment"):
            raise LockParseError(
                f"source craft-libs incohérente: rev="
                f"{parsed.group('rev')[:7]}… mais fragment "
                f"#{parsed.group('fragment')[:7]}…")
        revision = parsed.group("rev")
        revisions[revision] = revisions.get(revision, 0) + 1
    if not revisions:
        raise LockParseError(
            f"aucune source {repo_url} dans le Cargo.lock injecté")
    if len(revisions) > 1:
        raise AmbiguousRevisionError(
            "plusieurs révisions craft-libs épinglées dans un même "
            "Cargo.lock: " + ", ".join(sorted(r[:7] for r in revisions)))
    revision, occurrences = next(iter(revisions.items()))
    return PinnedRevision(revision=revision, occurrences=occurrences)


def parse_app_revisions(
        lock_texts: Mapping[str, str],
        repo_url: str = DEFAULT_REPO_URL,
) -> Tuple[Tuple[str, PinnedRevision], ...]:
    """Révisions épinglées par app, triées par app. Fail-closed."""
    if not isinstance(lock_texts, Mapping) or not lock_texts:
        raise LockParseError("aucun Cargo.lock injecté (mapping vide)")
    parsed = []
    for app in sorted(lock_texts):
        if not isinstance(app, str) or not _APP_RE.match(app):
            raise LockParseError(f"app invalide: {app!r}")
        try:
            pinned = parse_cargo_lock(lock_texts[app], repo_url=repo_url)
        except CollecteurError as exc:
            raise type(exc)(f"{app}: {exc}") from exc
        parsed.append((app, pinned))
    return tuple(parsed)


def resolve_checkout(revision: str, checkout_listing: Iterable[str]) -> str:
    """Checkout du cache pour une révision, depuis un listing injecté.

    ``checkout_listing`` contient des chemins relatifs du type
    ``craft-libs-d830b991a08c6c3d/52b9746`` (le suffixe du dossier
    parent est un hash interne Cargo, non dérivable ici : d'où le
    listing injecté). Exactement un candidat ``craft-libs-*/<rev7>``
    est exigé ; les autres entrées sont ignorées, les chemins absolus
    ou avec ``..`` refusés.
    """
    if not isinstance(revision, str) or not _REVISION_RE.match(revision):
        raise LockParseError(
            f"révision invalide: {revision!r} (40 hex minuscules requis)")
    short = revision[:7]
    candidates = []
    for entry in checkout_listing:
        if not isinstance(entry, str) or not entry:
            raise CollecteurError(f"entrée de listing invalide: {entry!r}")
        cleaned = entry.rstrip("/")
        if cleaned.startswith("/") or ".." in cleaned.split("/"):
            raise CollecteurError(
                f"chemin de checkout refusé (absolu ou ..): {entry!r}")
        parts = cleaned.split("/")
        if len(parts) == 2 and _CHECKOUT_PARENT_RE.match(parts[0]) \
                and parts[1] == short:
            candidates.append(cleaned)
    if not candidates:
        raise CheckoutNotFoundError(
            f"aucun checkout craft-libs-*/{short} dans le listing injecté "
            "(cache absent ou révision non récupérée)")
    if len(set(candidates)) > 1:
        raise AmbiguousCheckoutError(
            f"plusieurs checkouts pour {short}: {sorted(set(candidates))}")
    return candidates[0]


def document_path(checkout: str, document: str) -> str:
    """Chemin relatif d'un document dans un checkout résolu (pur)."""
    if not isinstance(document, str) or not _DOCUMENT_RE.match(document) \
            or ".." in document:
        raise CollecteurError(
            f"document invalide: {document!r} "
            "(nom de fichier simple requis, sans chemin)")
    if not isinstance(checkout, str) or not checkout \
            or checkout.startswith("/") or ".." in checkout.split("/"):
        raise CollecteurError(f"checkout invalide: {checkout!r}")
    return f"{checkout.rstrip('/')}/{document}"


def measure_content(content: bytes) -> ObservedContent:
    """Mesure (sha256, taille) d'octets injectés, sans les conserver."""
    if not isinstance(content, (bytes, bytearray)) or not content:
        raise MeasureError(
            f"contenu à mesurer invalide: {type(content).__name__} "
            "(bytes non vides requis)")
    data = bytes(content)
    return ObservedContent(
        sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data))


def _check_documents(documents: Iterable[str]) -> Tuple[str, ...]:
    documents = tuple(documents)
    if not documents:
        raise MeasureError("aucun document à collecter")
    for document in documents:
        if not isinstance(document, str) \
                or not _DOCUMENT_RE.match(document) or ".." in document:
            raise MeasureError(
                f"document invalide: {document!r} "
                "(nom de fichier simple requis, sans chemin)")
    if len(set(documents)) != len(documents):
        raise MeasureError(f"documents en double: {documents!r}")
    return tuple(sorted(documents))


def collect_entries(
        lock_texts: Mapping[str, str],
        measures: Mapping[Tuple[str, str],
                          Union[ObservedContent, Tuple[str, int]]],
        documents: Iterable[str] = DEFAULT_DOCUMENTS,
        repo_url: str = DEFAULT_REPO_URL,
) -> Collection:
    """Entrées + manifeste depuis locks et mesures injectés.

    ``measures`` est indexé par ``(app, document)`` et doit couvrir
    exactement apps × documents : manquant ou surnuméraire refusé.
    Aucune lecture réelle : l'exécutant mesure les fichiers du cache
    en lecture seule et injecte les mesures ici.
    """
    documents = _check_documents(documents)
    revisions = parse_app_revisions(lock_texts, repo_url=repo_url)
    expected = {(app, document)
                for app, _ in revisions for document in documents}
    if not isinstance(measures, Mapping):
        raise MeasureError("mesures injectées non-mapping")
    extra = sorted(set(measures) - expected)
    if extra:
        raise MeasureError(
            "mesures surnuméraires: "
            + ", ".join(f"{app}/{doc}" for app, doc in extra))
    missing = sorted(expected - set(measures))
    if missing:
        raise MeasureError(
            "mesures manquantes: "
            + ", ".join(f"{app}/{doc}" for app, doc in missing))
    entries = []
    for app, pinned in revisions:
        for document in documents:
            measure = measures[(app, document)]
            if not isinstance(measure, ObservedContent):
                try:
                    sha256, size_bytes = measure
                except (TypeError, ValueError) as exc:
                    raise MeasureError(
                        f"{app}/{document}: mesure illisible {measure!r}"
                    ) from exc
                measure = ObservedContent(sha256=sha256,
                                          size_bytes=size_bytes)
            entries.append(NoticeEntry(
                app=app, revision=pinned.revision, document=document,
                sha256=measure.sha256, size_bytes=measure.size_bytes))
    entries = tuple(entries)
    return Collection(revisions=revisions, entries=entries,
                      manifest=build_manifest(entries))


def collect_and_verify(
        lock_texts: Mapping[str, str],
        measures: Mapping[Tuple[str, str],
                          Union[ObservedContent, Tuple[str, int]]],
        declared_entries: Iterable[NoticeEntry],
        documents: Iterable[str] = DEFAULT_DOCUMENTS,
        repo_url: str = DEFAULT_REPO_URL,
) -> Collection:
    """Collecte confrontée aux entrées déclarées (fixtures citées).

    Refuse d'abord toute dérive de révision (lock bumpé sans mise à
    jour des fixtures), puis tout écart hash/taille via
    ``verify_observed`` du manifeste. C'est le contrôle à passer avant
    toute copie éventuelle dans ``LICENSES/`` (hors prototype).
    """
    declared_entries = tuple(declared_entries)
    collection = collect_entries(lock_texts, measures,
                                 documents=documents, repo_url=repo_url)
    declared_revision = {}
    for entry in declared_entries:
        known = declared_revision.setdefault(entry.app, entry.revision)
        if known != entry.revision:
            raise RevisionDriftError(
                f"{entry.app}: entrées déclarées à deux révisions "
                f"({known[:7]} et {entry.revision[:7]})")
    for app, pinned in collection.revisions:
        if app not in declared_revision:
            raise RevisionDriftError(
                f"{app}: aucune entrée déclarée pour cette app")
        if declared_revision[app] != pinned.revision:
            raise RevisionDriftError(
                f"{app}: révision épinglée {pinned.revision[:7]}… "
                f"différente de la déclarée "
                f"{declared_revision[app][:7]}… (bump non répercuté)")
    verify_observed(declared_entries, measures)
    return collection
