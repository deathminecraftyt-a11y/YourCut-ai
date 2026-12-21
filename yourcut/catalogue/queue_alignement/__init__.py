"""Prototype d'alignement queue_manager <-> catalogue (logique pure).

Voir ``docs/catalogue/queue-alignement-prototype.md``. Aucune E/S :
la queue est régénérée en mémoire, ``managers/queue.json`` réel et
``queue_manager.py`` ne sont pas touchés.
"""

from .alignement import (
    AGENTS_PAR_MANAGER,
    NOMBRE_MANAGERS,
    NUMEROS_CATALOGUE,
    ErreurAlignement,
    QueueAlignementRefuseError,
    ResultatAlignement,
    nom_canonique,
    regenerer_queue,
)

__all__ = [
    "AGENTS_PAR_MANAGER",
    "NOMBRE_MANAGERS",
    "NUMEROS_CATALOGUE",
    "ErreurAlignement",
    "QueueAlignementRefuseError",
    "ResultatAlignement",
    "nom_canonique",
    "regenerer_queue",
]
