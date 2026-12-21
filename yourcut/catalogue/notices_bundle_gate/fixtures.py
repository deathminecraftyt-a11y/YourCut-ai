"""Fixtures de listings SIMULÉS — aucun artefact réel.

Ces listings sont fabriqués pour les tests : ils ne proviennent d'aucun
tarball, zip ou MSI réel et ne prouvent aucun embarquement. L'embarquement
reste à prouver par canal sur artefact réel re-téléchargé (listing +
sha256 extraits), comme l'exigent les rapports notices.
"""
from __future__ import annotations

from typing import List

from .gate import PINNED_SHA256, REQUIRED_PATHS

# Préfixe simulé par canal (formes de listing du plan copie notices).
SIMULATED_PREFIX = {
    "linux-tarball": "yourcut-0.1.0/share/doc/yourcut",
    "flatpak": "/app/share/doc/yourcut",
    "linux-deb-rpm": "/usr/share/doc/yourcut",
    "macos-dmg": "YourCut.app/Contents/Resources",
    "windows-msi": r"C:\Program Files\YourCut AI by Quantum",
    "zip": "YourCut",
}


def simulated_listing(channel: str, omit: str = "") -> List[str]:
    """Listing simulé complet du canal, plus quelques fichiers banals.

    ``omit`` retire un chemin relatif requis (fixture négative).
    Séparateurs ``\\`` pour le MSI, ``/`` sinon, dossiers inclus.
    """
    prefix = SIMULATED_PREFIX[channel]
    sep = "\\" if channel == "windows-msi" else "/"
    lines = [prefix + sep]  # entrée dossier
    for rel in REQUIRED_PATHS:
        if rel == omit:
            continue
        lines.append(prefix + sep + rel.replace("/", sep))
    lines.append(prefix + sep + "LICENSES" + sep + "README.md")
    lines.append("bin" + sep + "yourcut-film" if channel != "windows-msi"
                 else prefix + sep + "yourcut-film.exe")
    return lines


def simulated_observed_sha256() -> dict:
    """Hashes « observés » simulés = hashes épinglés des rapports.

    Ne prouve rien sur un artefact : sert uniquement à exercer le
    chemin d'acceptation du contrôle de contenu.
    """
    return dict(PINNED_SHA256)
