"""Fixtures TEST ONLY — aucune vraie preuve signée.

La « signature » est un marqueur factice (64 octets zéro en hex) que
seul le stub ci-dessous accepte. Elle n'est valide pour aucun
vérificateur réel, aucun produit, aucun MCP. Ne jamais importer ce
module hors des tests de ``proof_inbox_sim``.
"""
from __future__ import annotations

import json

NOW = 1_800_000_000
PLAN_ID = "plan-sim-1"
PLAN_HASH = "sha256:" + "a" * 64
DUMMY_SIGNATURE = "00" * 64  # factice, TEST ONLY


def envelope_bytes(**overrides) -> bytes:
    doc = {
        "v": 1,
        "kind": "yourcut.proof_inbox.sim.v1",
        "proof_id": "proof-sim-1",
        "plan_id": PLAN_ID,
        "plan_hash": PLAN_HASH,
        "issued_at": NOW - 10,
        "expires_at": NOW + 300,
        "kid": "kid-sim-1",
        "signature": DUMMY_SIGNATURE,
    }
    doc.update(overrides)
    return json.dumps(doc, sort_keys=True).encode("utf-8")


class StubVerifier:
    """Vérificateur factice TEST ONLY : accepte le seul marqueur dummy."""

    def __init__(self) -> None:
        self.calls: list[tuple[bytes, str, str]] = []

    def __call__(self, canonical: bytes, signature: str, kid: str) -> bool:
        self.calls.append((canonical, signature, kid))
        return signature == DUMMY_SIGNATURE
