"""Démo SIMULATION : ``python3 -m yourcut.catalogue.proof_inbox_sim.demo``

Signature factice (zéros) + vérificateur stub qui n'accepte que ce
marqueur : rien ici n'est une vraie preuve, rien n'est utilisable hors
de cette démo. Montre acceptation, rejeu refusé, expiration refusée et
lignes de log sans secret.
"""
from __future__ import annotations

import json

from .inbox import (
    BoundedReplayRegistry,
    ExpectedBinding,
    InboxEntry,
    ProofInbox,
)

NOW = 1_800_000_000
PLAN_HASH = "sha256:" + "a" * 64
DUMMY = "00" * 64  # factice, SIMULATION uniquement


def _envelope(proof_id: str, expires_at: int) -> bytes:
    return json.dumps({
        "v": 1, "kind": "yourcut.proof_inbox.sim.v1",
        "proof_id": proof_id, "plan_id": "plan-sim-1",
        "plan_hash": PLAN_HASH, "issued_at": NOW - 10,
        "expires_at": expires_at, "kid": "kid-sim-1",
        "signature": DUMMY,
    }, sort_keys=True).encode("utf-8")


def main() -> None:
    inbox = ProofInbox(
        verifier=lambda _c, sig, _k: sig == DUMMY,  # stub SIMULATION
        replay_registry=BoundedReplayRegistry(),
    )
    expected = ExpectedBinding("plan-sim-1", PLAN_HASH)
    cases = [
        ("valide (sim)", InboxEntry("a.proof.json", _envelope("p-1", NOW + 300))),
        ("rejeu même fichier", InboxEntry("a.proof.json", _envelope("p-1", NOW + 300))),
        ("expirée", InboxEntry("b.proof.json", _envelope("p-2", NOW - 1))),
        ("trop grosse", InboxEntry("c.proof.json", b"x" * 8193)),
    ]
    for label, entry in cases:
        result = inbox.intake(entry, expected, NOW)
        print(f"{label:22s} public={result.public_code:8s} {result.log_line()}")


if __name__ == "__main__":
    main()
