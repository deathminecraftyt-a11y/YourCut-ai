"""P1 connexion — révocation serveur, pont d'approbation, appairage QR.

Contrat en logique pure (stdlib, aucun réseau, aucun secret) :
voir ``docs/catalogue/p1-connexion.md``. Zone exclusive de l'audit
P1 ; branchement transport/MCP à décider par le coordinateur, en
toute dernière étape (décision Nlox : MCP en dernier).
"""

from .appairage_qr import (
    MAX_CLAIM_ATTEMPTS,
    MAX_PAIRING_TTL_SECONDS,
    PAIRING_ORIGIN,
    QrPairingPayload,
    build_qr_payload,
    claim_decision,
    parse_qr_payload,
)
from .approbation import (
    MAX_APPROVAL_TTL_SECONDS,
    ApprovalBridge,
    ApprovalDecision,
    ApprovalRequest,
    ApprovalStatus,
    DecisionKind,
    approval_from_dict,
    approval_status_at,
    approval_to_dict,
    create_approval_request,
    decide,
    is_approved_for,
)
from .commun import CONTRACT_VERSION, P1Error, short_fingerprint
from .revocation import (
    RevocationAck,
    RevocationReason,
    RevocationRequest,
    RevocationScope,
    RevocationState,
    RevocationStatus,
    apply_ack,
    apply_send_failure,
    create_revocation,
    local_access_allowed,
    next_retry_delay_seconds,
    revocation_from_dict,
    revocation_to_dict,
    token_epoch_valid,
    ui_state,
)

__all__ = [
    "CONTRACT_VERSION",
    "MAX_APPROVAL_TTL_SECONDS",
    "MAX_CLAIM_ATTEMPTS",
    "MAX_PAIRING_TTL_SECONDS",
    "PAIRING_ORIGIN",
    "ApprovalBridge",
    "ApprovalDecision",
    "ApprovalRequest",
    "ApprovalStatus",
    "DecisionKind",
    "P1Error",
    "QrPairingPayload",
    "RevocationAck",
    "RevocationReason",
    "RevocationRequest",
    "RevocationScope",
    "RevocationState",
    "RevocationStatus",
    "apply_ack",
    "apply_send_failure",
    "approval_from_dict",
    "approval_status_at",
    "approval_to_dict",
    "build_qr_payload",
    "claim_decision",
    "create_approval_request",
    "create_revocation",
    "decide",
    "is_approved_for",
    "local_access_allowed",
    "next_retry_delay_seconds",
    "parse_qr_payload",
    "revocation_from_dict",
    "revocation_to_dict",
    "short_fingerprint",
    "token_epoch_valid",
    "ui_state",
]
