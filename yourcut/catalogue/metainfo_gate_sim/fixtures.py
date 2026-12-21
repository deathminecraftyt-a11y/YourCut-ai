"""Fixtures simulées de la garde metainfo — chaînes pures, aucune E/S.

La fiche *actuelle* du dépôt n'est pas copiée ici : les tests la lisent
en lecture seule dans ``packaging/linux/*.metainfo.xml.in`` pour mesurer
l'état réel. Les variantes ci-dessous sont simulées : une fiche
acceptée de référence, puis des mutations refusées/acceptées une par
une. Faits mesurés de référence (inventaire P1, 2026-12-21) : base
Craft MIT ou Apache-2.0, polices OFL-1.1, exceptions MPL-2.0 présentes.
"""

from __future__ import annotations

PRESENT_LICENCES = frozenset({"MIT", "Apache-2.0", "OFL-1.1", "MPL-2.0"})
IDENTITY_LICENCE = "LicenseRef-YourCut-Permanent-No-Sale AND Apache-2.0"

# Acceptée (gabarit) : expression résumée assumée, mais MIT, OFL-1.1 et
# MPL-2.0 divulgués en description visible ; source-available, vente
# interdite, vidéos monétisables, crédit logiciel seulement dits ;
# alpha dit, aucune promesse non prouvée, URLs https strictes.
ACCEPTED = """<?xml version="1.0" encoding="UTF-8"?>
<component type="desktop-application">
  <id>io.github.deathminecraftyt_a11y.YourCut</id>
  <metadata_license>CC0-1.0</metadata_license>
  <project_license>LicenseRef-YourCut-Permanent-No-Sale AND Apache-2.0</project_license>
  <name>YourCut AI by Quantum</name>
  <summary>Studio de montage alpha pensé pour les IA</summary>
  <description>
    <p>YourCut AI by Quantum est un studio de montage en version alpha : pas encore de version stable, des fonctions incomplètes ou absentes selon le paquet, intégrations IA en cours.</p>
    <p>Logiciel source-available, gratuit y compris pour un usage commercial. Vos vidéos vous appartiennent : monétisation libre, aucun filigrane, aucun crédit imposé dans les vidéos exportées. La vente du logiciel est interdite pour toujours, même modifié ou renommé. Based on YourCut AI by Quantum, created by Nlox.</p>
    <p>Base technique reprise et modifiée sous MIT ou Apache-2.0 au choix ; polices sous OFL-1.1 ; dépendances sous MPL-2.0 listées dans les notices embarquées. Les moteurs externes éventuels sont des processus séparés, chacun sous sa propre licence.</p>
  </description>
  <url type="homepage">https://github.com/deathminecraftyt-a11y/YourCut-ai</url>
  <url type="bugtracker">https://github.com/deathminecraftyt-a11y/YourCut-ai/issues</url>
  <releases><release version="@VERSION@" date="@DATE@" type="development"/></releases>
</component>
"""

# Acceptée aussi : expression complète (décision store §7 du plan),
# capture réelle légendée, fiche rendue sans placeholder.
ACCEPTED_FULL_EXPRESSION = (
    ACCEPTED
    .replace(IDENTITY_LICENCE,
             "LicenseRef-YourCut-Permanent-No-Sale AND Apache-2.0 "
             "AND OFL-1.1 AND MPL-2.0")
    .replace(
        '<releases><release version="@VERSION@" date="@DATE@" '
        'type="development"/></releases>',
        "<screenshots><screenshot type=\"default\">"
        "<caption>Module Montage, build alpha 0.1.0-test</caption>"
        "<image width=\"1280\" height=\"720\">"
        "https://github.com/deathminecraftyt-a11y/YourCut-ai/raw/main/"
        "docs/captures/montage-0.1.0.png</image>"
        "</screenshot></screenshots>"
        '<releases><release version="0.1.0-test" date="2026-12-21" '
        'type="development"/></releases>'))
FULL_IDENTITY_LICENCE = (
    "LicenseRef-YourCut-Permanent-No-Sale AND Apache-2.0 "
    "AND OFL-1.1 AND MPL-2.0")

# Acceptée : « open source » explicitement limité à la base tierce.
ACCEPTED_QUALIFIED_BASE = ACCEPTED.replace(
    "Base technique reprise et modifiée sous MIT ou Apache-2.0 au choix",
    "Base technique open source reprise et modifiée sous MIT ou "
    "Apache-2.0 au choix")

# --- Variantes refusées (une faute chacune) --------------------------

# MPL-2.0 seulement en commentaire XML : rien de visible pour le store.
REJECTED_MPL_COMMENT_ONLY = (
    ACCEPTED
    .replace(" ; dépendances sous MPL-2.0 listées dans les notices "
             "embarquées", " ; dépendances listées dans les notices "
             "embarquées")
    .replace("<metadata_license>",
             "<!-- exceptions MPL-2.0 -->\n  <metadata_license>"))

REJECTED_NO_SOURCE_AVAILABLE = ACCEPTED.replace(
    "Logiciel source-available, gratuit", "Logiciel gratuit")

REJECTED_OPEN_SOURCE_YOURCUT = ACCEPTED.replace(
    "Studio de montage alpha pensé pour les IA",
    "Studio de montage alpha open source")

REJECTED_OPEN_SOURCE_DESCRIPTION = ACCEPTED.replace(
    "Logiciel source-available, gratuit",
    "Logiciel open source gratuit")

REJECTED_MONTAGE_IA_COMPLET = ACCEPTED.replace(
    "Studio de montage alpha pensé pour les IA",
    "Montage IA complet en version alpha")

REJECTED_STABLE = ACCEPTED.replace(
    "pas encore de version stable, des fonctions incomplètes ou "
    "absentes selon le paquet, intégrations IA en cours",
    "version stable, prête pour vos projets")

REJECTED_SALE_NOT_SAID = ACCEPTED.replace(
    "La vente du logiciel est interdite pour toujours, même modifié "
    "ou renommé. ", "")

REJECTED_CREDIT_MISSING = ACCEPTED.replace(
    " Based on YourCut AI by Quantum, created by Nlox.", "")

REJECTED_HTTP_URL = ACCEPTED.replace(
    "https://github.com/deathminecraftyt-a11y/YourCut-ai</url>",
    "http://github.com/deathminecraftyt-a11y/YourCut-ai</url>")

REJECTED_PLACEHOLDER_URL = ACCEPTED.replace(
    "https://github.com/deathminecraftyt-a11y/YourCut-ai/issues",
    "https://example.com/issues")

REJECTED_CAPTURE_NO_CAPTION = ACCEPTED.replace(
    "<releases>",
    "<screenshots><screenshot><image>"
    "https://github.com/deathminecraftyt-a11y/YourCut-ai/raw/main/"
    "capture.png</image></screenshot></screenshots><releases>")

REJECTED_CAPTURE_NOT_IMAGE = ACCEPTED.replace(
    "<releases>",
    "<screenshots><screenshot><caption>Montage alpha</caption><image>"
    "https://github.com/deathminecraftyt-a11y/YourCut-ai/raw/main/"
    "capture.html</image></screenshot></screenshots><releases>")

REJECTED_LICENCEREF_MISSING = ACCEPTED.replace(
    IDENTITY_LICENCE, "Apache-2.0")

REJECTED_SURDECLARED = ACCEPTED.replace(
    IDENTITY_LICENCE, IDENTITY_LICENCE + " AND BSD-3-Clause")

REJECTED_EMPTY_RATING = ACCEPTED.replace(
    "<releases>", '<content_rating type="oars-1.1"/><releases>')
