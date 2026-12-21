"""Prototype manifeste notices bundle — logique pure, fixtures citées.

Voir ``docs/catalogue/notices-bundle-prototype.md``. Aucune copie dans
``LICENSES/``, aucun branchement packaging : intégration au coordinateur.
"""

from .fixtures import (  # noqa: F401
    ATTRIBUTION_ENTRIES, CRAFT_LIBS_ENTRIES, REVISIONS,
)
from .manifest import (  # noqa: F401
    Blob, DuplicateEntryError, HashMismatchError,
    InconsistentContentError, InconsistentRevisionError,
    InvalidEntryError, Manifest, NoticeEntry, NoticesBundleError,
    ObservedContent, SizeMismatchError, build_manifest,
    entries_from_dicts, render_markdown, verify_content,
    verify_observed,
)
