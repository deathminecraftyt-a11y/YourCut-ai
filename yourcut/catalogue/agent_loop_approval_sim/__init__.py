"""Simulation mémoire du recâblage agent_loop — approbation signée.

Voir ``docs/catalogue/agent-loop-approval-sim.md``. Prototype catalogue :
aucun code produit modifié ni importé, aucune émission, aucune E/S,
fail-closed sans vérificateur injecté.
"""

from .simulateur import (
    ACTIONS_SANS_PLAN,
    IDS_CONDITIONNELS,
    MAX_PROOF_FILE_BYTES,
    OUTIL_DEMANDE_PLAN,
    SCOPE_WRITE,
    AgentLoopSim,
    Demande,
    ErreurSimulation,
    McpServerSim,
    ResultatIds,
    analyser_proof_file,
    construire_chaine,
    evaluer_ids_conditionnels,
    simuler_ids_conditionnels,
)

__all__ = [
    "ACTIONS_SANS_PLAN",
    "IDS_CONDITIONNELS",
    "MAX_PROOF_FILE_BYTES",
    "OUTIL_DEMANDE_PLAN",
    "SCOPE_WRITE",
    "AgentLoopSim",
    "Demande",
    "ErreurSimulation",
    "McpServerSim",
    "ResultatIds",
    "analyser_proof_file",
    "construire_chaine",
    "evaluer_ids_conditionnels",
    "simuler_ids_conditionnels",
]
