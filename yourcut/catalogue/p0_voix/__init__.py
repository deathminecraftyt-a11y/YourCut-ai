"""Zone exclusive P0 : consentement vocal authentifié (compte Quantum)."""
from .consentement import (
    ALGORITHMES, FINALITES, SCHEMA, SCHEMA_REVOCATION, CleCompte,
    ConsentementError, ConsentementVerifie, RegistreConfiance,
    analyser_document, appliquer_revocation, autoriser,
    cle_publique_ed25519, creer_document, creer_revocation,
    empreinte_audio, empreinte_audio_octets, signer_document,
    signer_revocation,
)

__all__ = [
    "ALGORITHMES", "FINALITES", "SCHEMA", "SCHEMA_REVOCATION",
    "CleCompte", "ConsentementError", "ConsentementVerifie",
    "RegistreConfiance", "analyser_document", "appliquer_revocation",
    "autoriser", "cle_publique_ed25519", "creer_document",
    "creer_revocation", "empreinte_audio", "empreinte_audio_octets",
    "signer_document", "signer_revocation",
]
