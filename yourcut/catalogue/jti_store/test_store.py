"""Tests du prototype magasin jti (logique pure, aucun secret réel).

La durabilité est modélisée par sérialisation/restauration
(« redémarrage ») et l'atomicité par concurrence de threads dans un
processus : ce n'est pas une preuve inter-processus ni fsync, et les
tests ne prétendent pas l'inverse.
"""
import json
import unittest
from concurrent.futures import ThreadPoolExecutor

from yourcut.catalogue.jti_store.store import (
    CLOCK_SKEW, JtiError, JtiStore, binding_fingerprint,
)

NOW = 1_800_000_000
HASH = "sha256:" + "a" * 64
WRITE = "yourcut.mcp.write_path.approve"
PUBLISH = "yourcut.export.publish.approve"
JTI = "jti-0123456789abcdef"
SUB = "quantum:user-42"
SID = "sess-123"


def binding(**kw):
    base = dict(scope=WRITE, plan_id="plan-1", plan_hash=HASH,
                project_id="proj-1", tool="yourcut.plan_preview",
                approval_level="plan", actor_id="agent:claude")
    return binding_fingerprint(**{**base, **kw})


def consume_args(**kw):
    base = dict(scope=WRITE, binding=binding(), sub=SUB, sid=SID,
                iat=NOW, exp=NOW + 300, now=NOW,
                signature_verified=True)
    return {**base, **kw}


class T(unittest.TestCase):
    def setUp(self):
        self.store = JtiStore()

    def consume(self, jti=JTI, **kw):
        return self.store.consume(jti, **consume_args(**kw))

    def code(self, fn, *args, **kw):
        with self.assertRaises(JtiError) as ctx:
            fn(*args, **kw)
        return ctx.exception.code

    # -- usage unique / rejeu / conflit ------------------------------------

    def test_consommation_unique_puis_rejeu_refuse(self):
        receipt = self.consume()
        self.assertEqual(receipt.status, "consumed")
        self.assertEqual(self.code(self.consume), "approval_replay")

    def test_concurrence_exactement_un_gagnant(self):
        def attempt(_):
            try:
                self.consume()
                return "ok"
            except JtiError as exc:
                return exc.code
        with ThreadPoolExecutor(max_workers=16) as pool:
            results = list(pool.map(attempt, range(64)))
        self.assertEqual(results.count("ok"), 1)
        self.assertEqual(results.count("approval_replay"), 63)

    def test_conflit_liaison_ou_identite_ou_expiration(self):
        self.consume()
        autre_plan = binding(plan_id="plan-2")
        self.assertEqual(
            self.code(self.consume, binding=autre_plan), "jti_conflict")
        self.assertEqual(
            self.code(self.consume, sub="quantum:user-99"),
            "jti_conflict")
        self.assertEqual(
            self.code(self.consume, exp=NOW + 301), "jti_conflict")
        # Le conflit ne déplace pas l'original : rejeu toujours rejeu.
        self.assertEqual(self.code(self.consume), "approval_replay")

    def test_signature_non_verifiee_ne_brule_pas(self):
        for bad in (False, None, 1, "yes"):
            self.assertEqual(
                self.code(self.consume, signature_verified=bad),
                "approval_unverified")
        self.assertEqual(self.consume().status, "consumed")

    def test_jti_court_ou_malforme_refuse_sans_mutation(self):
        for bad in ("court", "", None, 42, "jti avec espaces 123456"):
            self.assertEqual(self.code(self.consume, bad),
                             "invalid_argument")
        self.assertEqual(self.consume().status, "consumed")

    # -- expiration -----------------------------------------------------------

    def test_expiree_refusee_sans_enregistrement(self):
        self.assertEqual(
            self.code(self.consume, iat=NOW - 300, exp=NOW),
            "approval_expired")
        # Rien enregistré : la même fenêtre encore valide passe.
        self.assertEqual(self.consume().status, "consumed")

    def test_ttl_plafonne_par_scope_et_pas_encore_valide(self):
        self.assertEqual(
            self.code(self.consume, exp=NOW + 601),
            "approval_unverified")
        publish_binding = binding(scope=PUBLISH)
        self.assertEqual(
            self.code(self.consume, scope=PUBLISH,
                      binding=publish_binding, exp=NOW + 301),
            "approval_unverified")
        self.assertEqual(
            self.code(self.consume, iat=NOW + CLOCK_SKEW + 1,
                      exp=NOW + CLOCK_SKEW + 301),
            "approval_unverified")
        self.assertEqual(
            self.code(self.consume, scope="yourcut.autre"),
            "invalid_argument")
        self.assertEqual(
            self.code(self.consume, exp=True), "invalid_argument")

    def test_purge_apres_exp_plus_skew_sans_resurrection(self):
        self.consume()
        self.assertEqual(self.store.purge(NOW + 300 + CLOCK_SKEW), 0)
        self.assertEqual(self.store.purge(NOW + 301 + CLOCK_SKEW), 1)
        # Après purge, l'assertion reste expirée : pas de rejeu rouvert.
        self.assertEqual(
            self.code(self.consume, now=NOW + 301 + CLOCK_SKEW),
            "approval_expired")

    def test_capacite_fail_closed_sans_eviction(self):
        store = JtiStore(max_records=2)
        for n in range(2):
            store.consume(f"jti-000000000000000{n}", **consume_args())
        self.assertEqual(
            self.code(store.consume, "jti-0000000000000009",
                      **consume_args()),
            "jti_store_full")
        # Les non-expirés sont toujours là : rejeu, pas ré-acceptation.
        self.assertEqual(
            self.code(store.consume, "jti-0000000000000000",
                      **consume_args()),
            "approval_replay")
        # Après expiration + skew, la place se libère.
        later = NOW + 301 + CLOCK_SKEW
        receipt = store.consume(
            "jti-0000000000000009",
            **consume_args(iat=later, exp=later + 300, now=later))
        self.assertEqual(receipt.status, "consumed")

    # -- révocation -------------------------------------------------------------

    def test_revocation_meme_sub_puis_refus_execution(self):
        self.consume()
        receipt = self.store.revoke(
            JTI, revoker_sub=SUB, now=NOW + 10,
            signature_verified=True)
        self.assertEqual(receipt.status, "revoked")
        self.assertEqual(
            self.code(self.store.verify_consumed, JTI,
                      binding=binding(), now=NOW + 20),
            "jti_revoked")
        self.assertEqual(self.code(self.consume, now=NOW + 20),
                         "jti_revoked")
        # Idempotente pour la même autorité.
        again = self.store.revoke(JTI, revoker_sub=SUB, now=NOW + 30,
                                  signature_verified=True)
        self.assertTrue(again.already)

    def test_revocation_autre_sub_refusee_admin_accepte(self):
        self.consume()
        self.assertEqual(
            self.code(self.store.revoke, JTI,
                      revoker_sub="quantum:user-99", now=NOW + 10,
                      signature_verified=True),
            "approval_refused")
        # Sans signature vérifiée, même le bon sub ne révoque pas.
        self.assertEqual(
            self.code(self.store.revoke, JTI, revoker_sub=SUB,
                      now=NOW + 10),
            "approval_unverified")
        receipt = self.store.revoke(
            JTI, revoker_sub="quantum:admin-1", now=NOW + 10,
            is_admin=True, signature_verified=True)
        self.assertEqual(receipt.status, "revoked")

    def test_tombstone_avant_consommation(self):
        receipt = self.store.revoke(
            JTI, revoker_sub=SUB, now=NOW, signature_verified=True,
            scope=WRITE, binding=binding(), sub=SUB, sid=SID,
            iat=NOW, exp=NOW + 300)
        self.assertEqual(receipt.status, "revoked")
        self.assertIsNone(receipt.consumed_at)
        self.assertEqual(self.code(self.consume), "jti_revoked")
        # Tombstone sans liaison complète : refus, pas de blocage éternel.
        self.assertEqual(
            self.code(self.store.revoke, "jti-aaaaaaaaaaaaaaaa",
                      revoker_sub=SUB, now=NOW,
                      signature_verified=True),
            "approval_unverified")

    def test_session_revoquee_bloque_consommation_et_execution(self):
        self.consume()
        self.store.revoke_session(SID, until=NOW + 600, now=NOW + 5,
                                  signature_verified=True)
        self.assertEqual(
            self.code(self.store.verify_consumed, JTI,
                      binding=binding(), now=NOW + 10),
            "session_revoked")
        self.assertEqual(
            self.code(self.consume, "jti-bbbbbbbbbbbbbbbb",
                      now=NOW + 10),
            "session_revoked")
        # Une autre session n'est pas affectée.
        receipt = self.consume("jti-cccccccccccccccc", sid="sess-999",
                               now=NOW + 10)
        self.assertEqual(receipt.status, "consumed")

    def test_verify_consumed_nominal_et_inconnu(self):
        self.assertEqual(
            self.code(self.store.verify_consumed, JTI,
                      binding=binding(), now=NOW),
            "approval_unverified")
        self.consume()
        receipt = self.store.verify_consumed(
            JTI, binding=binding(), now=NOW + 60)
        self.assertEqual(receipt.status, "consumed")
        self.assertEqual(
            self.code(self.store.verify_consumed, JTI,
                      binding=binding(plan_id="plan-2"), now=NOW + 60),
            "jti_conflict")
        self.assertEqual(
            self.code(self.store.verify_consumed, JTI,
                      binding=binding(), now=NOW + 300),
            "approval_expired")

    # -- sérialisation sans secret / redémarrage modélisé ----------------------

    def test_redemarrage_modele_rejeu_toujours_refuse(self):
        self.consume()
        self.store.revoke_session("sess-777", until=NOW + 600, now=NOW,
                                  signature_verified=True)
        restored = JtiStore.from_json(self.store.to_json())
        self.assertEqual(
            self.code(restored.consume, JTI, **consume_args()),
            "approval_replay")
        self.assertEqual(
            self.code(restored.consume, "jti-dddddddddddddddd",
                      **consume_args(sid="sess-777")),
            "session_revoked")
        # Instantané déterministe : aller-retour stable.
        self.assertEqual(restored.to_json(), self.store.to_json())

    def test_serialisation_sans_secret_ni_identifiant_clair(self):
        canary_jti = "jti-canary-secret-123456"
        self.consume(canary_jti, sub="quantum:canary-sub",
                     sid="canary-session")
        raw = self.store.to_json()
        for canary in (canary_jti, "canary-sub", "canary-session",
                       "plan-1", HASH, "agent:claude"):
            self.assertNotIn(canary, raw)
        self.assertNotIn(canary_jti, repr(self.store))

    def test_chargement_strict_fail_closed(self):
        self.consume()
        good = json.loads(self.store.to_json())

        def corrupt(mutator):
            data = json.loads(json.dumps(good))
            mutator(data)
            return self.code(JtiStore.from_dict, data)

        self.assertEqual(corrupt(lambda d: d.update(v=2)),
                         "jti_store_corrupt")
        self.assertEqual(
            corrupt(lambda d: d.update(signature="abc")),
            "jti_store_corrupt")
        self.assertEqual(
            corrupt(lambda d: d["records"][0].update(token="abc")),
            "jti_store_corrupt")
        self.assertEqual(
            corrupt(lambda d: d["records"].append(d["records"][0])),
            "jti_store_corrupt")
        self.assertEqual(
            corrupt(lambda d: d["records"][0].update(exp=True)),
            "jti_store_corrupt")
        self.assertEqual(
            corrupt(lambda d: d["records"][0].update(
                status="revoked")),
            "jti_store_corrupt")
        self.assertEqual(
            corrupt(lambda d: d["records"][0].update(
                jti="jti-en-clair-123456")),
            "jti_store_corrupt")
        self.assertEqual(self.code(JtiStore.from_json, "{pas du json"),
                         "jti_store_corrupt")
        self.assertEqual(self.code(JtiStore.from_json, None),
                         "jti_store_corrupt")


if __name__ == "__main__":
    unittest.main()
