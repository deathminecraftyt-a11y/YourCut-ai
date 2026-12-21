"""Fixtures réelles citées — métadonnées seulement, aucun contenu copié.

Sources (mesures du 2026-12-21, re-mesurées en lecture seule dans le
cache Cargo local le même jour, concordantes) :

- ``docs/catalogue/attribution-craft-libs.md`` : tableau des 3
  révisions épinglées craft-libs et sha256/tailles d'``ATTRIBUTION.md``
  (filmcraft différent ; effectcraft et soundcraft byte-identiques,
  soit 3 entrées pour 2 contenus), plus le contraste ``NOTICE``
  (46 793 o), ``LICENSE-MIT`` (1 102 o) et ``LICENSE-APACHE``
  (10 174 o) identiques aux 3 révisions.
- ``docs/catalogue/plan-licence-suite.md`` §1 : sha256 complets de
  ``NOTICE``, ``LICENSE-MIT`` et ``LICENSE-APACHE``.

Révisions = celles épinglées dans les ``Cargo.lock`` des 3 apps
(source ``git+https://github.com/storytold/craft-libs?rev=…``).
"""

from __future__ import annotations

from .manifest import NoticeEntry

REVISIONS = {
    "filmcraft": "52b9746cbc2f5e2952f63bedda247643cd0614fa",
    "effectcraft": "a754ce614e68eaa6f767c8ede383085666f89264",
    "soundcraft": "abe14c9628064da59e386335f6ae2a4ecc97b016",
}

# ATTRIBUTION.md : 2 contenus distincts pour 3 révisions.
_ATTRIBUTION = {
    "filmcraft": (
        "07f8e3bf19f68eafdc0f993776ff22354ad7122a8fc80c720dc601681f2dcd33",
        54345),
    "effectcraft": (
        "4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e",
        53810),
    "soundcraft": (
        "4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e",
        53810),
}

# Identiques aux 3 révisions : 1 contenu chacun.
_IDENTICAL = {
    "NOTICE": (
        "03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54",
        46793),
    "LICENSE-MIT": (
        "2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26",
        1102),
    "LICENSE-APACHE": (
        "0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594",
        10174),
}

ATTRIBUTION_ENTRIES = tuple(
    NoticeEntry(app=app, revision=REVISIONS[app],
                document="ATTRIBUTION.md",
                sha256=sha256, size_bytes=size)
    for app, (sha256, size) in sorted(_ATTRIBUTION.items())
)

CRAFT_LIBS_ENTRIES = ATTRIBUTION_ENTRIES + tuple(
    NoticeEntry(app=app, revision=revision, document=document,
                sha256=sha256, size_bytes=size)
    for document, (sha256, size) in sorted(_IDENTICAL.items())
    for app, revision in sorted(REVISIONS.items())
)
