"""Démo du prototype transport d'aperçu (simulation, aucun produit).

Les PNG ci-dessous sont des fixtures synthétiques décodables, générées
ici uniquement pour la démo/les tests : le prototype lui-même n'invente
jamais d'image — sans octets réels fournis, il refuse.

Lancer : ``python3 -m yourcut.catalogue.preview_transport_sim.demo``
"""

from __future__ import annotations

import hashlib
import struct
import zlib

from .transport import (
    PreviewTransportGate,
    TransportRefusal,
    build_manifest,
    manifest_to_dict,
)


def synthetic_png(width: int, height: int, rgb: tuple) -> bytes:
    """PNG RGB 8 bits décodable, couleur unie (fixture démo/tests)."""

    def chunk(kind: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes(rgb) * width
    idat = zlib.compress(row * height)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", idat)
        + chunk(b"IEND", b"")
    )


def main() -> int:
    before = synthetic_png(320, 180, (40, 40, 90))
    after = synthetic_png(320, 180, (30, 80, 200))
    plan_hash = "sha256:" + hashlib.sha256(b"plan-demo").hexdigest()
    manifest = build_manifest(
        before,
        after,
        plan_hash=plan_hash,
        timecode_ticks=48,
        fps=(25, 1),
        created_at=1_000,
        ttl_seconds=300,
    )
    print("manifeste:", manifest.manifest_hash)
    print("avant    :", manifest.before.asset_id, manifest.before.size_bytes, "octets")
    print("après    :", manifest.after.asset_id, manifest.after.size_bytes, "octets")
    print("descripteur sans octets/chemin/URL:", sorted(manifest_to_dict(manifest)))

    gate = PreviewTransportGate()

    # 1. Approbation sans livraison déclarée : refus, même hash copié exact.
    try:
        gate.authorize_approval(
            "session-demo", manifest, approval_id="appr-1",
            seen_manifest_hash=manifest.manifest_hash, now=1_010,
        )
        print("ERREUR: approbation sans livraison acceptée")
        return 1
    except TransportRefusal as exc:
        print("sans livraison déclarée -> refus:", exc.code)

    # 2. Livraison déclarée avec les octets exacts, puis approbation unique.
    delivery = gate.declare_delivery(
        "session-demo", manifest, before_bytes=before, after_bytes=after, now=1_020
    )
    print("livraison déclarée:", delivery.declared_at, "expire", delivery.expires_at)
    receipt = gate.authorize_approval(
        "session-demo", manifest, approval_id="appr-1",
        seen_manifest_hash=manifest.manifest_hash, now=1_030,
    )
    print("approbation:", receipt.approval_id, "à", receipt.approved_at)

    # 3. Rejeu du même aperçu : refus.
    try:
        gate.authorize_approval(
            "session-demo", manifest, approval_id="appr-2",
            seen_manifest_hash=manifest.manifest_hash, now=1_040,
        )
        print("ERREUR: rejeu accepté")
        return 1
    except TransportRefusal as exc:
        print("rejeu -> refus:", exc.code)

    # 4. Aucune image inventée : côté manquant = refus, pas de placeholder.
    try:
        build_manifest(
            before, None, plan_hash=plan_hash, timecode_ticks=48,
            fps=(25, 1), created_at=1_050, ttl_seconds=60,
        )
        print("ERREUR: manifeste sans image après accepté")
        return 1
    except TransportRefusal as exc:
        print("image après absente -> refus:", exc.code)

    # 5. Expiration à la borne exacte.
    gate2 = PreviewTransportGate()
    gate2.declare_delivery(
        "session-demo", manifest, before_bytes=before, after_bytes=after, now=1_100
    )
    try:
        gate2.authorize_approval(
            "session-demo", manifest, approval_id="appr-3",
            seen_manifest_hash=manifest.manifest_hash, now=manifest.expires_at,
        )
        print("ERREUR: approbation expirée acceptée")
        return 1
    except TransportRefusal as exc:
        print("à expires_at -> refus:", exc.code)
    print("démo OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
