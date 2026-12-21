"""Démo du store persistant simulé — tmp seulement, aucune voix réelle.

Lancer : ``python3 -m yourcut.catalogue.consent_store_sim.demo``
Chaque étape est assertée ; la démo échoue bruyamment si une propriété
(révocation immédiate inter-instances, survie au redémarrage,
expiration à la borne, step-up commercial déclaré, fail-closed sur
corruption) ne tient pas.
"""

from __future__ import annotations

import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .store import ConsentRefused, ConsentStoreSim

T0 = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
ACCT = "qacct_demo0001"
VOICE = "voice_demo0001"  # identifiant factice, aucune voix réelle


def check(label: str, condition: bool) -> None:
    print(f"{'OK  ' if condition else 'FAIL'} {label}")
    assert condition, label


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="consent-store-sim-") as td:
        path = Path(td) / "consents.json"
        store = ConsentStoreSim(path)

        store.grant(consent_id="consent_demo0001", account_id=ACCT,
                    voice_id=VOICE, usages={"preview_internal",
                                            "publication_noncommercial"},
                    granted_at=T0, expires_at=T0 + timedelta(days=90),
                    now=T0)
        d = store.authorize(consent_id="consent_demo0001", account_id=ACCT,
                            voice_id=VOICE,
                            usage="publication_noncommercial", now=T0)
        check("octroi non commercial -> autorisé", d.allowed)

        d = store.authorize(consent_id="consent_demo0001", account_id=ACCT,
                            voice_id=VOICE, usage="publication_commercial",
                            now=T0)
        check("commercial non couvert -> usage_not_covered_commercial",
              not d.allowed and d.code == "usage_not_covered_commercial")

        try:
            store.grant(consent_id="consent_demo0002", account_id=ACCT,
                        voice_id=VOICE, usages={"publication_commercial"},
                        granted_at=T0, expires_at=T0 + timedelta(days=90),
                        step_up_declared=False, now=T0)
            check("commercial sans step-up déclaré refusé", False)
        except ConsentRefused as exc:
            check("commercial sans step-up déclaré refusé",
                  exc.code == "commercial_requires_step_up_declared")

        store.grant(consent_id="consent_demo0002", account_id=ACCT,
                    voice_id=VOICE, usages={"publication_commercial"},
                    granted_at=T0, expires_at=T0 + timedelta(days=90),
                    step_up_declared=True, now=T0)
        d = store.authorize(consent_id="consent_demo0002", account_id=ACCT,
                            voice_id=VOICE, usage="publication_commercial",
                            now=T0)
        check("commercial avec step-up DÉCLARÉ (non vérifié) -> autorisé",
              d.allowed)

        # Révocation immédiate vue par une autre instance.
        other = ConsentStoreSim(path)
        store.revoke(consent_id="consent_demo0001", account_id=ACCT,
                     now=T0 + timedelta(hours=1))
        d = other.authorize(consent_id="consent_demo0001", account_id=ACCT,
                            voice_id=VOICE, usage="preview_internal",
                            now=T0 + timedelta(hours=1))
        check("révocation immédiate vue par autre instance",
              not d.allowed and d.code == "consent_revoked")

        # Redémarrage simulé : nouvelle instance, révocation conservée.
        restarted = ConsentStoreSim(path)
        d = restarted.authorize(consent_id="consent_demo0001",
                                account_id=ACCT, voice_id=VOICE,
                                usage="preview_internal",
                                now=T0 + timedelta(hours=2))
        check("après redémarrage, révocation toujours effective",
              not d.allowed and d.code == "consent_revoked")
        d = restarted.authorize(consent_id="consent_demo0002",
                                account_id=ACCT, voice_id=VOICE,
                                usage="publication_commercial",
                                now=T0 + timedelta(hours=2))
        check("après redémarrage, octroi valide toujours autorisé",
              d.allowed)

        # Expiration à la borne incluse.
        d = restarted.authorize(consent_id="consent_demo0002",
                                account_id=ACCT, voice_id=VOICE,
                                usage="publication_commercial",
                                now=T0 + timedelta(days=90))
        check("now == expires_at -> consent_expired",
              not d.allowed and d.code == "consent_expired")

        # Corruption : fail-closed, jamais écrasée par un octroi.
        path.write_bytes(b"{pas du json")
        d = restarted.authorize(consent_id="consent_demo0002",
                                account_id=ACCT, voice_id=VOICE,
                                usage="publication_commercial", now=T0)
        check("fichier corrompu -> store_corrupt (fail-closed)",
              not d.allowed and d.code == "store_corrupt")
        before = path.read_bytes()
        try:
            restarted.grant(consent_id="consent_demo0003", account_id=ACCT,
                            voice_id=VOICE, usages={"preview_internal"},
                            granted_at=T0,
                            expires_at=T0 + timedelta(days=1), now=T0)
            check("octroi sur fichier corrompu refusé sans écrasement",
                  False)
        except Exception:
            check("octroi sur fichier corrompu refusé sans écrasement",
                  path.read_bytes() == before)

    print("Démo OK — prototype tmp seulement, aucune voix réelle, "
          "juridique non tranché.")


if __name__ == "__main__":
    main()
