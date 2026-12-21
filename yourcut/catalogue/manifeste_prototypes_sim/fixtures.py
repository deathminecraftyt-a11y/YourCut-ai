"""Fixtures déterministes du manifeste prototypes (données fictives).

Aucun chemin ci-dessous n'est un inventaire réel : ce sont des
déclarations d'exemple couvrant les quatre statuts (canonique, gelé,
archivé, réservoir). Les hash sont dérivés d'étiquettes fictives par
SHA-256 pour avoir un format réaliste — ils ne correspondent à aucun
fichier du dépôt et ne prouvent rien sur l'arbre réel.
"""
from __future__ import annotations

import hashlib

from .manifeste import Entree


def _hash_fictif(etiquette: str) -> str:
    return hashlib.sha256(f"fixture-fictive:{etiquette}".encode()).hexdigest()


def manifeste_valide() -> tuple[tuple[Entree, ...], tuple[str, ...]]:
    """Manifeste + inventaire déclaré cohérents (doit passer, 100 %)."""
    entrees = (
        Entree(
            chemin="yourcut/catalogue/exemple_verificateur_v2",
            type="prototype", famille="securite-approbation",
            fonction="verification-approbation", statut="canonique",
            raison="canonique-retenu",
            cible_integration="yourcut/mcp/approve.py",
            fichiers=4, lignes_py=1109,
            sha256_arbre=_hash_fictif("verificateur-v2"),
            decision="exemple fictif : cartographie §4.1",
        ),
        Entree(
            chemin="yourcut/catalogue/exemple_verificateur",
            type="prototype", famille="securite-approbation",
            fonction="verification-approbation", statut="gelé",
            raison="doublon-version",
            remplace_par="yourcut/catalogue/exemple_verificateur_v2",
            cible_integration="yourcut/mcp/approve.py",
            fichiers=4, lignes_py=365,
            sha256_arbre=_hash_fictif("verificateur-v1"),
            date_gel="2026-12-21",
            decision="exemple fictif : doublon v1/v2",
            rollback="statut -> canonique (aucun déplacement à défaire)",
        ),
        Entree(
            chemin="archive/prototypes-catalogue/meta-revue/exemple_plan_v1",
            type="prototype", famille="meta-revue",
            statut="archivé", raison="meta-revue",
            fichiers=2, lignes_py=120,
            sha256_arbre=_hash_fictif("plan-v1-archive"),
            date_gel="2026-12-21",
            decision="exemple fictif : archivage physique phase 3",
            rollback="git revert du commit du lot, statut -> gele",
            chemin_origine="yourcut/catalogue/exemple_plan_v1",
        ),
        Entree(
            chemin="yourcut/catalogue/agent_001",
            type="prototype", famille="reservoir-agent",
            statut="réservoir", raison="reservoir-agent",
            fichiers=3, lignes_py=210,
            sha256_arbre=_hash_fictif("agent-001"),
            date_gel="2026-12-21",
            decision="exemple fictif : réservoir gelé en bloc",
            rollback="extraction ponctuelle vers un canonique, sans réveil",
        ),
        Entree(
            chemin="docs/catalogue/exemple-decisions-v3.md",
            type="document", famille="meta-revue",
            fonction="decisions", statut="canonique",
            raison="reference",
            cible_integration="docs/catalogue/INDEX.md",
            fichiers=1, lignes_py=0,
            sha256_arbre=_hash_fictif("decisions-v3"),
            decision="exemple fictif : dernière version lisible",
        ),
    )
    inventaire = tuple(e.chemin for e in entrees)
    return entrees, inventaire


def manifeste_casse() -> tuple[tuple[Entree, ...], tuple[str, ...]]:
    """Manifeste incohérent : une violation par famille (démo/doc)."""
    hash_partage = _hash_fictif("copie-identique")
    entrees = (
        # Canonique sans cible + fonction portée par deux canoniques.
        Entree(
            chemin="yourcut/catalogue/exemple_a",
            type="prototype", famille="audio", fonction="loudness",
            statut="canonique", raison="canonique-retenu",
            fichiers=3, lignes_py=400, sha256_arbre=hash_partage,
            decision="exemple fictif cassé",
        ),
        Entree(
            chemin="yourcut/catalogue/exemple_b",
            type="prototype", famille="audio", fonction="loudness",
            statut="canonique", raison="canonique-retenu",
            cible_integration="yourcut/qa/loudness.py",
            fichiers=3, lignes_py=400, sha256_arbre=hash_partage,
            decision="exemple fictif cassé",
        ),
        # Doublon de chemin (même ligne déclarée deux fois).
        Entree(
            chemin="yourcut/catalogue/exemple_b",
            type="prototype", famille="audio", fonction="loudness",
            statut="canonique", raison="canonique-retenu",
            cible_integration="yourcut/qa/loudness.py",
            fichiers=3, lignes_py=400,
            sha256_arbre=_hash_fictif("exemple-b-bis"),
            decision="exemple fictif cassé",
        ),
        # Gelé avant diff, sans date ni rollback, remplaçant absent.
        Entree(
            chemin="yourcut/catalogue/exemple_ancien",
            type="prototype", famille="audio", statut="gele",
            raison="doublon-version",
            remplace_par="yourcut/catalogue/exemple_absent",
            diff_requis_avant_gel=True,
            fichiers=2, lignes_py=900,
            sha256_arbre=_hash_fictif("exemple-ancien"),
            decision="exemple fictif cassé",
        ),
        # Archivé sans chemin d'origine.
        Entree(
            chemin="archive/prototypes-catalogue/audio/exemple_archive",
            type="prototype", famille="audio", statut="archive",
            raison="archive-physique",
            fichiers=2, lignes_py=50,
            sha256_arbre=_hash_fictif("exemple-archive"),
            date_gel="2026-12-21", decision="exemple fictif cassé",
            rollback="git revert du lot",
        ),
        # Fantôme : absent de l'inventaire ci-dessous.
        Entree(
            chemin="yourcut/catalogue/exemple_fantome",
            type="prototype", famille="audio", statut="reservoir",
            raison="matiere-premiere",
            fichiers=1, lignes_py=10,
            sha256_arbre=_hash_fictif("exemple-fantome"),
            date_gel="2026-12-21", decision="exemple fictif cassé",
            rollback="statut -> gele",
        ),
    )
    # Inventaire : il manque exemple_fantome (fantôme) et il contient
    # exemple_non_classe (non classé), en double de surcroît.
    inventaire = (
        "yourcut/catalogue/exemple_a",
        "yourcut/catalogue/exemple_b",
        "yourcut/catalogue/exemple_ancien",
        "archive/prototypes-catalogue/audio/exemple_archive",
        "yourcut/catalogue/exemple_non_classe",
        "yourcut/catalogue/exemple_non_classe",
    )
    return entrees, inventaire
