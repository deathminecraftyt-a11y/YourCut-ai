"""Prototype d'enveloppe sûre queue_manager (tmp seulement).

Voir ``docs/catalogue/queue-manager-wrapper.md``. Inventaire total,
refus nommé sans écriture ni code 0, écriture atomique, ``--check``,
sérialisation au SHA de référence préservée. Le ``queue_manager.py``
réel et ``managers/queue.json`` réel ne sont ni exécutés ni modifiés :
la racine réelle du catalogue est refusée nommément.
"""

from .enveloppe import (
    CODE_OK,
    CODE_REFUS,
    SHA_QUEUE_150,
    ErreurEnveloppe,
    executer,
    main,
    serialiser_queue,
)

__all__ = [
    "CODE_OK",
    "CODE_REFUS",
    "SHA_QUEUE_150",
    "ErreurEnveloppe",
    "executer",
    "main",
    "serialiser_queue",
]
