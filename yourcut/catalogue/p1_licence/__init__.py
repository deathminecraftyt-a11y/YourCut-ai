"""P1 licence/notices — inventaire par crate, THIRD-PARTY installeurs,
metainfo honnête. Logique pure + collecte locale lecture seule.

Voir ``docs/catalogue/p1-licence.md``. Aucun branchement packaging ici :
zone exclusive de l'audit P1, intégration au coordinateur.
"""

from .licence import (  # noqa: F401
    ALLOW_PERMISSIVE, BUNDLE, CrateEntry, Finding, LicenceError,
    audit_installers, audit_metainfo, classify_expression,
    merge_inventory, parse_cargo_lock, parse_cargo_toml_licence,
    parse_deny_exceptions, render_notices_inventory, source_label,
    summarize,
)
