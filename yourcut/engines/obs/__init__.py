"""Moteur de capture OBS (obs-websocket v5), bibliothèque standard seule.

Mot de passe via l'environnement uniquement, approbations séparées
enregistrement/direct, direct refusé sans approbation explicite.
Voir README.md du dossier.
"""
from .client import ObsClient
from .types import (EventSubscription, ObsApprovalRequired, ObsAuthError,
                    ObsConnectionError, ObsError, ObsEvent, ObsProtocolError,
                    ObsRequestError, ObsStateError, ObsVersion, RecordApproval,
                    RecordStatus, Scene, SceneList, StreamApproval, StreamStatus,
                    approve_record, approve_stream)

__all__ = [
    "ObsClient",
    "approve_record", "approve_stream", "RecordApproval", "StreamApproval",
    "EventSubscription", "ObsEvent", "ObsVersion", "RecordStatus",
    "StreamStatus", "Scene", "SceneList",
    "ObsError", "ObsConnectionError", "ObsProtocolError", "ObsAuthError",
    "ObsApprovalRequired", "ObsStateError", "ObsRequestError",
]
