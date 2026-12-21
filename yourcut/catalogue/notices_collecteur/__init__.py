"""Prototype collecteur notices craft-libs — logique pure, lecture seule.

Voir ``docs/catalogue/notices-collecteur-prototype.md``. Parse les
révisions épinglées des ``Cargo.lock`` injectés, résout les checkouts
du cache depuis un listing injecté, collecte depuis des mesures
injectées. Aucune E/S, aucune copie dans ``LICENSES/`` : intégration
au coordinateur.
"""

from .collecteur import (  # noqa: F401
    DEFAULT_DOCUMENTS,
    DEFAULT_REPO_URL,
    AmbiguousCheckoutError,
    AmbiguousRevisionError,
    CheckoutNotFoundError,
    CollecteurError,
    Collection,
    LockParseError,
    MeasureError,
    PinnedRevision,
    RevisionDriftError,
    collect_and_verify,
    collect_entries,
    document_path,
    measure_content,
    parse_app_revisions,
    parse_cargo_lock,
    resolve_checkout,
)
