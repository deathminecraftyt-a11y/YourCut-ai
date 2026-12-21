"""Tests du statut ``burned`` (logique pure, clé de test publique).

Chaque garantie de la mission a son test nommé : burn supplantée/
rejetée/révoquée non exécutable, ``verify_consumed`` et re-consume
en ``jti_revoked``, idempotence sans mutation, refus après
consommation sans mutation, migration tombstone depuis un vrai
instantané ``jti_store_v2`` (import de test seulement, lecture).
"""
import copy
import hashlib
import unittest
from concurrent.futures import ThreadPoolExecutor

from yourcut.catalogue.jti_burned_status.store import (
    BURN_REASONS, BurnedJtiStore, JtiError, binding_fingerprint,
)
from yourcut.catalogue.jti_store_v2.store import JtiStoreV2

NOW = 1_800_000_000
KEY = b"cle-de-test-publique-jti-v2-0123456789"  # aucun secret réel
OTHER_KEY = b"autre-cle-de-test-publique-0123456789ab"
HASH = "sha256:" + "a" * 64
WRITE = "yourcut.mcp.write_path.approve"
SUB = "quantum:user-42"
SID = "sess-123"


def jti(n=0):
    return hashlib.sha256(f"test-jti-{n}".encode()).hexdigest()[:32]


JTI = jti(0)


def binding(store=None, **kw):
    base = dict(scope=WRITE, plan_id="plan-1", plan_hash=HASH,
                project_id="proj-1", tool="yourcut.plan_preview",
                approval_level="plan", actor_id="agent:claude")
    merged = {**base, **kw}
    if store is not None:
        return store.binding_fingerprint(**merged)
    return binding_fingerprint(KEY, **merged)


def args(store, **kw):
    base = dict(scope=WRITE, binding=binding(store), sub=SUB, sid=SID,
                iat=NOW, exp=NOW + 300, now=NOW, signature_verified=True)
    return {**base, **kw}


class T(unittest.TestCase):
    def setUp(self):
        self.store = BurnedJtiStore(KEY)

    def burn(self, value=JTI, store=None, **kw):
        store = store or self.store
        return store.burn(value, **args(store, **kw))

    def consume(self, value=JTI, store=None, **kw):
        store = store or self.store
        return store.consume(value, **args(store, **kw))

    def code(self, fn, *a, **kw):
        with self.assertRaises(JtiError) as ctx:
            fn(*a, **kw)
        return ctx.exception.code

    def assert_non_executable(self, store=None, value=JTI):
        store = store or self.store
        self.assertEqual(
            self.code(store.verify_consumed, value,
                      binding=binding(store), now=NOW),
            "jti_revoked")
        self.assertEqual(
            self.code(lambda: self.consume(value, store=store)),
            "jti_revoked")

    # -- burn de base : non exécutable des deux côtés -----------------------

    def test_burn_supplantee_non_executable(self):
        receipt = self.burn(reason="superseded")
        self.assertEqual(receipt.status, "burned")
        self.assertEqual(receipt.burn_reason, "superseded")
        self.assertEqual(receipt.burned_at, NOW)
        self.assertIsNone(receipt.consumed_at)
        self.assertIsNone(receipt.revoked_at)
        self.assertFalse(receipt.already)
        # Contrat reçu attendu par le vérificateur v2 (_check_receipt).
        self.assertEqual(receipt.binding_fingerprint, binding())
        self.assertEqual(receipt.expires_at, NOW + 300)
        self.assert_non_executable()

    def test_burn_chaque_raison_non_executable(self):
        self.assertEqual(
            BURN_REASONS,
            frozenset({"superseded", "rejected", "revoked",
                       "expired_replaced"}))
        for n, reason in enumerate(sorted(BURN_REASONS)):
            with self.subTest(reason=reason):
                store = BurnedJtiStore(KEY)
                receipt = self.burn(jti(n), store=store, reason=reason)
                self.assertEqual(receipt.status, "burned")
                self.assertEqual(receipt.burn_reason, reason)
                self.assert_non_executable(store, jti(n))

    def test_burn_raison_invalide_aucune_mutation(self):
        # Liste/dict/bool : invalid_argument, jamais TypeError (F1 v2).
        for bad in ("nope", [], {}, None, True, 1):
            with self.subTest(reason=bad):
                before = self.store.to_dict()
                self.assertEqual(
                    self.code(lambda: self.burn(reason=bad)),
                    "invalid_argument")
                self.assertEqual(self.store.to_dict(), before)
        # Rien n'a été brûlé : la présentation légitime passe.
        self.assertEqual(self.consume().status, "consumed")

    def test_burn_non_verifie_ne_brule_rien(self):
        # Une présentation non authentifiée ne grille pas la preuve.
        for bad in (False, None, 1, "true"):
            with self.subTest(signature_verified=bad):
                self.assertEqual(
                    self.code(lambda: self.burn(
                        signature_verified=bad)),
                    "approval_unverified")
        self.assertEqual(self.consume().status, "consumed")

    def test_burn_expired_replaced_dans_le_skew(self):
        # Brûlable après exp, dans l'horizon exp+skew ; verify rend
        # jti_revoked (terminal prime sur l'expiration).
        receipt = self.burn(iat=NOW - 300, exp=NOW, now=NOW + 10,
                            reason="expired_replaced")
        self.assertEqual(receipt.status, "burned")
        self.assertEqual(
            self.code(self.store.verify_consumed, JTI,
                      binding=binding(self.store), now=NOW + 10),
            "jti_revoked")

    def test_burn_fenetre_invalide_aucune_mutation(self):
        before = self.store.to_dict()
        self.assertEqual(
            self.code(lambda: self.burn(iat=NOW - 331, exp=NOW - 31)),
            "approval_expired")  # au-delà de exp+skew
        self.assertEqual(
            self.code(lambda: self.burn(iat=NOW + 31, exp=NOW + 331)),
            "approval_unverified")
        self.assertEqual(
            self.code(lambda: self.burn(exp=NOW + 601)),
            "approval_unverified")  # TTL write > 600
        self.assertEqual(self.store.to_dict(), before)
        self.assertEqual(self.consume().status, "consumed")

    # -- idempotence ----------------------------------------------------------

    def test_burn_idempotent_sans_mutation(self):
        first = self.burn(reason="superseded")
        before = self.store.to_dict()
        again = self.burn(reason="superseded", now=NOW + 10)
        self.assertTrue(again.already)
        self.assertEqual(again.burned_at, first.burned_at)
        self.assertEqual(self.store.to_dict(), before)  # génération incluse

    def test_burn_idempotent_raison_origine_conservee(self):
        self.burn(reason="rejected")
        before = self.store.to_dict()
        again = self.burn(reason="superseded", now=NOW + 10)
        self.assertTrue(again.already)
        self.assertEqual(again.burn_reason, "rejected")
        self.assertEqual(self.store.to_dict(), before)

    def test_burn_idempotent_apres_expiration_non_purge(self):
        self.burn(reason="superseded")
        again = self.burn(reason="superseded", now=NOW + 300)  # exp atteint
        self.assertTrue(again.already)
        self.assertEqual(
            self.code(self.store.verify_consumed, JTI,
                      binding=binding(self.store), now=NOW + 300),
            "jti_revoked")

    def test_burn_idempotent_magasin_plein(self):
        store = BurnedJtiStore(KEY, max_records=1)
        self.burn(store=store)
        self.assertTrue(self.burn(store=store).already)
        self.assertEqual(
            self.code(lambda: self.burn(jti(1), store=store)),
            "jti_store_full")
        self.assert_non_executable(store)

    def test_burn_conflit_sans_mutation(self):
        self.burn()
        before = self.store.to_dict()
        for kw in (dict(binding=binding(self.store, plan_id="plan-2")),
                   dict(sub="quantum:user-99"), dict(sid="sess-999"),
                   dict(iat=NOW - 10), dict(exp=NOW + 301)):
            with self.subTest(**kw):
                self.assertEqual(self.code(lambda: self.burn(**kw)),
                                 "jti_conflict")
        self.assertEqual(self.store.to_dict(), before)
        self.assert_non_executable()

    # -- refus après consommation, sans mutation ------------------------------

    def test_burn_apres_consommation_refuse_sans_mutation(self):
        self.consume()
        before = self.store.to_dict()
        self.assertEqual(
            self.code(lambda: self.burn(reason="superseded")),
            "approval_already_consumed")
        self.assertEqual(self.store.to_dict(), before)
        # État consommé intact : exécutable, rejeu toujours un rejeu.
        receipt = self.store.verify_consumed(
            JTI, binding=binding(self.store), now=NOW)
        self.assertEqual(receipt.status, "consumed")
        self.assertEqual(self.code(lambda: self.consume()),
                         "approval_replay")

    def test_burn_apres_revocation_post_consommation_sans_mutation(self):
        self.consume()
        self.store.revoke(JTI, revoker_sub=SUB, now=NOW + 5,
                          signature_verified=True)
        before = self.store.to_dict()
        self.assertEqual(
            self.code(lambda: self.burn(reason="revoked", now=NOW + 6)),
            "approval_already_consumed")
        self.assertEqual(self.store.to_dict(), before)
        self.assert_non_executable()

    # -- interactions revoke / session / purge --------------------------------

    def test_burn_convertit_tombstone_revoked(self):
        tomb = self.store.revoke(
            JTI, revoker_sub=SUB, now=NOW, signature_verified=True,
            scope=WRITE, binding=binding(self.store), sub=SUB, sid=SID,
            iat=NOW, exp=NOW + 300)
        self.assertEqual(tomb.status, "revoked")
        receipt = self.burn(reason="superseded", now=NOW + 10)
        self.assertEqual(receipt.status, "burned")
        self.assertEqual(receipt.burned_at, NOW)  # instant d'origine
        self.assertFalse(receipt.already)          # conversion = mutation
        self.assertTrue(self.burn(now=NOW + 11).already)
        self.assert_non_executable()

    def test_revoke_apres_burn_preserve_burn(self):
        self.burn(reason="rejected")
        before = self.store.to_dict()
        receipt = self.store.revoke(JTI, revoker_sub=SUB, now=NOW + 5,
                                    signature_verified=True)
        self.assertEqual(receipt.status, "burned")
        self.assertEqual(receipt.burn_reason, "rejected")
        self.assertTrue(receipt.already)
        self.assertEqual(self.store.to_dict(), before)
        self.assertEqual(
            self.code(self.store.revoke, JTI,
                      revoker_sub="quantum:user-99", now=NOW + 5,
                      signature_verified=True),
            "approval_refused")
        self.assert_non_executable()

    def test_burn_session_revoquee_enregistre_quand_meme(self):
        self.store.revoke_session(SID, until=NOW + 630, now=NOW,
                                  signature_verified=True)
        receipt = self.burn(reason="revoked")
        self.assertEqual(receipt.status, "burned")
        # verify_consumed : burned prime sur la session (ordre F6).
        self.assertEqual(
            self.code(self.store.verify_consumed, JTI,
                      binding=binding(self.store), now=NOW),
            "jti_revoked")

    def test_purge_burned_horizon_exp_plus_skew(self):
        self.burn()
        self.assertEqual(self.store.purge(NOW + 330), 0)  # exp+skew inclus
        self.assertEqual(
            self.code(self.store.verify_consumed, JTI,
                      binding=binding(self.store), now=NOW + 330),
            "jti_revoked")
        self.assertEqual(self.store.purge(NOW + 331), 1)
        # Après purge, l'assertion est expirée : jamais exécutable.
        self.assertEqual(
            self.code(lambda: self.consume(now=NOW + 331)),
            "approval_expired")

    def test_parite_consommation_et_tombstone(self):
        # Non-régression v2 : consume/verify/rejeu, tombstone F6.
        self.assertEqual(self.consume().status, "consumed")
        self.assertEqual(
            self.store.verify_consumed(
                JTI, binding=binding(self.store), now=NOW).status,
            "consumed")
        self.assertEqual(self.code(lambda: self.consume()),
                         "approval_replay")
        store = BurnedJtiStore(KEY)
        store.revoke(JTI, revoker_sub=SUB, now=NOW,
                     signature_verified=True, scope=WRITE,
                     binding=binding(store), sub=SUB, sid=SID,
                     iat=NOW, exp=NOW + 300)
        self.assert_non_executable(store)
        self.assertEqual(
            self.code(store.verify_consumed, jti(9),
                      binding=binding(store), now=NOW),
            "approval_unverified")  # inconnu != burned

    # -- instantané v3 ----------------------------------------------------------

    def test_snapshot_v3_roundtrip_et_canaris(self):
        self.burn(reason="superseded")
        self.consume(jti(1))
        raw = self.store.to_json()
        for canary in (JTI, SUB, SID):
            self.assertNotIn(canary, raw)
        restored = BurnedJtiStore.from_json(raw, key=KEY)
        self.assertEqual(restored.to_dict(), self.store.to_dict())
        self.assert_non_executable(restored)
        self.assertTrue(self.burn(store=restored).already)

    def test_snapshot_v3_burned_incoherent_refuse(self):
        self.burn()
        snap = self.store.to_dict()

        def mutated(**changes):
            data = copy.deepcopy(snap)
            data["records"][0].update(changes)
            return data

        for changes in (dict(consumed_at=NOW),          # burned consommé
                        dict(revoked_at=NOW),
                        dict(burned_at=None),
                        dict(burn_reason=None),
                        dict(burn_reason=["superseded"]),  # F1
                        dict(burn_reason="nope"),
                        dict(status="consumed"),         # burned_at présent
                        dict(burned_at=NOW + 331)):      # hors fenêtre
            with self.subTest(**changes):
                self.assertEqual(
                    self.code(BurnedJtiStore.from_dict,
                              mutated(**changes), key=KEY),
                    "jti_store_corrupt")
        tampered = mutated(burn_reason="rejected")  # schéma ok, MAC faux
        self.assertEqual(
            self.code(BurnedJtiStore.from_dict, tampered, key=KEY),
            "jti_store_integrity")
        self.assertEqual(
            self.code(BurnedJtiStore.from_dict, snap, key=OTHER_KEY),
            "jti_store_key_mismatch")

    # -- migration tombstone depuis jti_store_v2 -------------------------------

    def _v2_snapshot(self):
        """Vrai instantané v2 : consommé, révoqué après consommation,
        tombstone jamais consommé (ancien burn par revoke)."""
        v2 = JtiStoreV2(KEY)
        b = v2.binding_fingerprint(
            scope=WRITE, plan_id="plan-1", plan_hash=HASH,
            project_id="proj-1", tool="yourcut.plan_preview",
            approval_level="plan", actor_id="agent:claude")
        base = dict(scope=WRITE, binding=b, sub=SUB, sid=SID,
                    iat=NOW, exp=NOW + 300, now=NOW,
                    signature_verified=True)
        v2.consume(jti(1), **base)
        v2.consume(jti(2), **base)
        v2.revoke(jti(2), revoker_sub=SUB, now=NOW + 5,
                  signature_verified=True)
        v2.revoke(JTI, revoker_sub=SUB, now=NOW + 2,
                  signature_verified=True, scope=WRITE, binding=b,
                  sub=SUB, sid=SID, iat=NOW, exp=NOW + 300)
        return v2, v2.to_dict()

    def test_migration_tombstone_v2_vers_burned(self):
        v2, snap = self._v2_snapshot()
        original = copy.deepcopy(snap)
        store = BurnedJtiStore.migrate_v2_dict(snap, key=KEY)
        self.assertEqual(snap, original)  # entrée non mutée
        self.assertEqual(store.generation, v2.generation + 1)
        # Empreintes compatibles v2 : même liaison, aucun rejeu rouvert.
        self.assertEqual(binding(store), binding())
        self.assert_non_executable(store)                    # tombstone
        receipt = self.burn(store=store, reason="superseded",
                            now=NOW + 10)
        self.assertTrue(receipt.already)                     # déjà burned
        self.assertEqual(receipt.burn_reason, "revoked")     # origine v2
        self.assertEqual(receipt.burned_at, NOW + 2)
        # Consommé intact et exécutable ; révoqué après consommation
        # reste revoked (pas converti), burn refusé sans mutation.
        self.assertEqual(
            store.verify_consumed(jti(1), binding=binding(store),
                                  now=NOW).status, "consumed")
        before = store.to_dict()
        self.assertEqual(
            self.code(lambda: self.burn(jti(2), store=store)),
            "approval_already_consumed")
        self.assertEqual(store.to_dict(), before)
        self.assert_non_executable(store, jti(2))
        # L'instantané migré est un v3 rechargeable, statuts distincts.
        statuses = {r["status"] for r in store.to_dict()["records"]}
        self.assertEqual(statuses, {"consumed", "revoked", "burned"})
        restored = BurnedJtiStore.from_dict(store.to_dict(), key=KEY)
        self.assert_non_executable(restored)

    def test_migration_sans_tombstone_generation_preservee(self):
        v2 = JtiStoreV2(KEY)
        v2.consume(JTI, **args(v2))
        store = BurnedJtiStore.migrate_v2_json(v2.to_json(), key=KEY)
        self.assertEqual(store.generation, v2.generation)
        self.assertEqual(
            store.verify_consumed(JTI, binding=binding(store),
                                  now=NOW).status, "consumed")

    def test_migration_refus_explicites(self):
        _v2, snap = self._v2_snapshot()
        # v2 dans from_dict (v3) et v3 dans migrate : refus, pas de
        # conversion silencieuse dans un sens ni dans l'autre.
        self.assertEqual(
            self.code(BurnedJtiStore.from_dict, snap, key=KEY),
            "jti_store_corrupt")
        self.burn()
        self.assertEqual(
            self.code(BurnedJtiStore.migrate_v2_dict,
                      self.store.to_dict(), key=KEY),
            "jti_store_corrupt")
        self.assertEqual(
            self.code(BurnedJtiStore.migrate_v2_dict, snap,
                      key=OTHER_KEY),
            "jti_store_key_mismatch")
        tampered = copy.deepcopy(snap)
        tampered["generation"] += 1  # schéma valide, MAC faux
        self.assertEqual(
            self.code(BurnedJtiStore.migrate_v2_dict, tampered, key=KEY),
            "jti_store_integrity")  # MAC v2 vérifié avant conversion
        self.assertEqual(
            self.code(BurnedJtiStore.migrate_v2_dict, snap, key=KEY,
                      min_generation=snap["generation"] + 1),
            "jti_store_rollback")

    # -- concurrence ----------------------------------------------------------

    def test_concurrence_burns_idempotents_un_createur(self):
        with ThreadPoolExecutor(max_workers=16) as pool:
            receipts = list(pool.map(
                lambda _i: self.burn(reason="superseded"), range(32)))
        self.assertEqual(sum(not r.already for r in receipts), 1)
        self.assertTrue(all(r.status == "burned" for r in receipts))
        self.assert_non_executable()

    def test_concurrence_burn_contre_consume_un_seul_gagnant(self):
        def attempt(n):
            try:
                if n % 2:
                    return ("burn", self.burn(reason="superseded"))
                return ("consume", self.consume())
            except JtiError as exc:
                return ("refus", exc.code)

        with ThreadPoolExecutor(max_workers=16) as pool:
            results = list(pool.map(attempt, range(32)))
        winners = [kind for kind, _r in results if kind != "refus"]
        # Soit un consommé (burns refusés already_consumed), soit un
        # burn créateur (consumes refusés jti_revoked, burns
        # idempotents) : jamais les deux, jamais exécutable après burn.
        if "consume" in winners:
            self.assertEqual(winners.count("consume"), 1)
            self.assertNotIn("burn", winners)
            self.assertEqual(
                self.store.verify_consumed(
                    JTI, binding=binding(self.store), now=NOW).status,
                "consumed")
        else:
            self.assertIn("burn", winners)
            self.assert_non_executable()


if __name__ == "__main__":
    unittest.main()
