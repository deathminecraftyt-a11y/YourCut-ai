"""Manifeste de gel (prototype logique pure, entrées déclarées).

Voir ``docs/catalogue/manifeste-gel-sim.md``. Aucun scan, aucun git,
aucune écriture : validation, empreinte déterministe, verdict (ignorés
jugés un par un), refus secrets/chemins absolus, comparaison.
"""

from .manifeste import (
    VERSION,
    Changement,
    ClasseGit,
    Comparaison,
    Entree,
    ManifesteGel,
    ManifesteRefuse,
    Verdict,
    VerdictIgnore,
    comparer,
    juger_ignore,
    valider_chemin,
)

__all__ = [
    "VERSION",
    "Changement",
    "ClasseGit",
    "Comparaison",
    "Entree",
    "ManifesteGel",
    "ManifesteRefuse",
    "Verdict",
    "VerdictIgnore",
    "comparer",
    "juger_ignore",
    "valider_chemin",
]
