"""Démo simulée : python3 -m yourcut.catalogue.jobs_store_sim.demo

Tout est fictif (payloads étiquetés sim), fichier sous /tmp, aucun job
réel exécuté. Montre : idempotence scopée, borne de concurrence,
redémarrage simulé sans renvoi silencieux, purge + tombstone.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from .store import JobsStoreSim

SCOPE = dict(project_id="projet-sim", tool="export_sim", actor="agent-sim")


def main() -> None:
    path = Path(tempfile.mkdtemp(prefix="jobs-store-sim-")) / "jobs.db"
    store = JobsStoreSim(path, max_running=2)
    a = store.create(**SCOPE, idempotency_key="cle-sim-0001",
                     payload={"sim": "a"})
    replay = store.create(**SCOPE, idempotency_key="cle-sim-0001",
                          payload={"sim": "a"})
    print(f"créé={a.job_id} created={a.created} | "
          f"rejeu même id={replay.job_id == a.job_id} "
          f"created={replay.created}")
    for i in (2, 3):
        store.create(**SCOPE, idempotency_key=f"cle-sim-000{i}",
                     payload={"sim": i})
    c1 = store.claim_next(worker_id="worker-1")
    c2 = store.claim_next(worker_id="worker-2")
    c3 = store.claim_next(worker_id="worker-3")
    print(f"claims: {c1.job_id} {c2.job_id} troisième={c3} "
          f"(borne max_running=2) capacity={store.capacity()}")
    store.close()

    # Redémarrage simulé : même fichier, ancien propriétaire arrêté.
    store = JobsStoreSim(path, max_running=2)
    print(f"reprise: {store.recover_on_startup(confirm_previous_stopped=True)}"
          " (2 running à effet de bord -> uncertain, 1 queued survit)")
    third = store.claim_next(worker_id="worker-3")
    print(f"claim après reprise: {third.job_id} state={third.state} "
          "(le queued, jamais un uncertain)")
    store.succeed(third.job_id, lease_token=third.lease_token,
                  result={"sim": "ok"})
    print(f"reconcile explicite: "
          f"{store.reconcile(c1.job_id, **SCOPE, confirmed_state='failed').state}")
    purged = store.purge_terminal(older_than_seconds=0,
                                  tombstone_retention_seconds=3600)
    tomb_replay = store.create(**SCOPE, idempotency_key="cle-sim-0003",
                               payload={"sim": 3})
    print(f"purge terminaux={purged} | rejeu sur tombstone: "
          f"created={tomb_replay.created} "
          f"error={tomb_replay.error_code} (pas de résurrection)")
    store.close()
    print(f"base de démo (tmp): {path}")


if __name__ == "__main__":
    main()
