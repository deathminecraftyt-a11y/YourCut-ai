"""Tests du magasin jti v2 (logique pure, clé de test publique).

Chaque constat QA F1–F7 a son test de non-régression nommé ; la
durabilité fichier est dans ``test_durable.py``.
"""
import hashlib
import json
import unittest
from concurrent.futures import ThreadPoolExecutor

from yourcut.catalogue.jti_store_v2.store import (
    CLOCK_SKEW, JtiError, JtiStoreV2, binding_fingerprint,
)

NOW = 1_800_000_000
KEY = b"cle-de-test-publique-jti-v2-0123456789"  # aucun secret réel
OTHER_KEY = b"autre-cle-de-test-publique-0123456789ab"
HASH = "sha256:" + "a" * 64
WRITE = "yourcut.mcp.write_path.approve"
PUBLISH = "yourcut.export.publish.approve"
SUB = "quantum:user-42"
SID = "sess-123"


def jti(n=0):
    # Forme jeton CSPRNG hex 32 car. (>= 128 bits), déterministe en test.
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


def consume_args(store, **kw):
    base = dict(scope=WRITE, binding=binding(store), sub=SUB, sid=SID,
                iat=NOW, exp=NOW + 300, now=NOW, signature_verified=True)
    return {**base, **kw}


class T(unittest.TestCase):
    def setUp(self):
        self.store = JtiStoreV2(KEY)

    def consume(self, value=JTI, store=None, **kw):
        store = store or self.store
        return store.consume(value, **consume_args(store, **kw))

    def code(self, fn, *args, **kw):
        with self.assertRaises(JtiError) as ctx:
            fn(*args, **kw)
        return ctx.exception.code

    def restore(self, raw=None, **kw):
        return JtiStoreV2.from_json(
            self.store.to_json() if raw is None else raw,
            key=kw.pop("key", KEY), **kw)

    # -- logique métier reprise de v1 --------------------------------------

    def test_consommation_unique_puis_rejeu_conflit(self):
        self.assertEqual(self.consume().status, "consumed")
        self.assertEqual(self.code(self.consume), "approval_replay")
        self.assertEqual(
            self.code(self.consume, binding=binding(self.store,
                                                    plan_id="plan-2")),
            "jti_conflict")
        self.assertEqual(
            self.code(self.consume, sub="quantum:user-99"), "jti_conflict")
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

    def test_signature_non_verifiee_ne_brule_pas(self):
        for bad in (False, None, 1, "yes", []):
            self.assertEqual(
                self.code(self.consume, signature_verified=bad),
                "approval_unverified")
        self.assertEqual(self.consume().status, "consumed")

    def test_expiration_ttl_scope_purge_capacite(self):
        self.assertEqual(
            self.code(self.consume, iat=NOW - 300, exp=NOW),
            "approval_expired")
        self.assertEqual(
            self.code(self.consume, exp=NOW + 601), "approval_unverified")
        self.assertEqual(
            self.code(self.consume, scope=PUBLISH,
                      binding=binding(self.store, scope=PUBLISH),
                      exp=NOW + 301),
            "approval_unverified")
        self.assertEqual(
            self.code(self.consume, iat=NOW + CLOCK_SKEW + 1,
                      exp=NOW + CLOCK_SKEW + 301),
            "approval_unverified")
        self.consume()
        self.assertEqual(self.store.purge(NOW + 300 + CLOCK_SKEW), 0)
        self.assertEqual(self.store.purge(NOW + 301 + CLOCK_SKEW), 1)
        self.assertEqual(
            self.code(self.consume, now=NOW + 301 + CLOCK_SKEW),
            "approval_expired")
        small = JtiStoreV2(KEY, max_records=1)
        self.consume(jti(1), store=small)
        self.assertEqual(self.code(self.consume, jti(2), store=small),
                         "jti_store_full")
        self.assertEqual(self.code(self.consume, jti(1), store=small),
                         "approval_replay")

    def test_revocation_et_session(self):
        self.consume()
        self.assertEqual(
            self.code(self.store.revoke, JTI,
                      revoker_sub="quantum:user-99", now=NOW + 10,
                      signature_verified=True),
            "approval_refused")
        receipt = self.store.revoke(JTI, revoker_sub=SUB, now=NOW + 10,
                                    signature_verified=True)
        self.assertEqual(receipt.status, "revoked")
        self.assertEqual(
            self.code(self.store.verify_consumed, JTI,
                      binding=binding(self.store), now=NOW + 20),
            "jti_revoked")
        again = self.store.revoke(JTI, revoker_sub=SUB, now=NOW + 30,
                                  signature_verified=True)
        self.assertTrue(again.already)
        self.store.revoke_session(SID, until=NOW + 600, now=NOW + 5,
                                  signature_verified=True)
        self.assertEqual(self.code(self.consume, jti(3), now=NOW + 10),
                         "session_revoked")
        self.assertEqual(
            self.consume(jti(4), sid="sess-999", now=NOW + 10).status,
            "consumed")

    def test_verify_consumed_nominal_inconnu_expire(self):
        self.assertEqual(
            self.code(self.store.verify_consumed, JTI,
                      binding=binding(self.store), now=NOW),
            "approval_unverified")
        self.consume()
        self.assertEqual(
            self.store.verify_consumed(
                JTI, binding=binding(self.store), now=NOW + 60).status,
            "consumed")
        self.assertEqual(
            self.code(self.store.verify_consumed, JTI,
                      binding=binding(self.store), now=NOW + 300),
            "approval_expired")

    # -- F1 : types non hashables -------------------------------------------

    def test_f1_types_non_hashables_refus_types(self):
        for bad in ([], {}, ["x"], {"a": 1}, None, 42, True):
            self.assertEqual(self.code(self.consume, scope=bad),
                             "invalid_argument", repr(bad))
            self.assertEqual(self.code(self.consume, binding=bad),
                             "invalid_argument", repr(bad))
            self.assertEqual(self.code(self.consume, bad),
                             "invalid_argument", repr(bad))
        # Aucune mutation : la consommation légitime passe ensuite.
        self.assertEqual(self.consume().status, "consumed")
        # Révocation : scope présent mais non hashable, is_admin non bool.
        self.assertEqual(
            self.code(self.store.revoke, jti(9), revoker_sub=SUB,
                      now=NOW, signature_verified=True, scope=[],
                      binding=binding(self.store), sub=SUB, sid=SID,
                      iat=NOW, exp=NOW + 300),
            "invalid_argument")
        self.assertEqual(
            self.code(self.store.revoke, JTI, revoker_sub=SUB, now=NOW,
                      is_admin=[], signature_verified=True),
            "invalid_argument")
        self.assertEqual(
            self.code(self.store.revoke_session, [], until=NOW + 60,
                      now=NOW, signature_verified=True),
            "invalid_argument")
        # Liaison : champs non str refusés, pas sérialisés en douce.
        self.assertEqual(self.code(binding, self.store, plan_id=[]),
                         "invalid_argument")
        self.assertEqual(self.code(binding, self.store, tool={}),
                         "invalid_argument")

    def test_f1_instantane_types_non_hashables(self):
        self.consume()
        good = json.loads(self.store.to_json())
        for field, bad in (("scope", []), ("status", {}),
                           ("jti", []), ("iat", []),
                           ("consumed_at", {})):
            data = json.loads(json.dumps(good))
            data["records"][0][field] = bad
            self.assertEqual(
                self.code(JtiStoreV2.from_dict, data, key=KEY),
                "jti_store_corrupt", field)
        data = json.loads(json.dumps(good))
        data["revoked_sessions"] = [{"sid": [], "until": NOW + 60,
                                     "revoked_at": NOW}]
        self.assertEqual(self.code(JtiStoreV2.from_dict, data, key=KEY),
                         "jti_store_corrupt")

    # -- F2 : MAC / intégrité -------------------------------------------------

    def test_f2_instantane_altere_ou_forge_refuse(self):
        self.consume()
        raw = self.store.to_json()
        # Effacement (le rejeu rouvert de v1) : sans clé, MAC invalide.
        forged_empty = json.dumps({
            "v": 2, "key_id": self.store.key_id, "generation": 0,
            "records": [], "revoked_sessions": [],
            "mac": "hmac-sha256:" + "0" * 64})
        self.assertEqual(self.code(self.restore, forged_empty),
                         "jti_store_integrity")
        # Altération d'un champ authentifié.
        data = json.loads(raw)
        data["records"][0]["status"] = "revoked"
        data["records"][0]["revoked_at"] = NOW + 1
        self.assertEqual(self.code(JtiStoreV2.from_dict, data, key=KEY),
                         "jti_store_integrity")
        # Instantané v1 (sans MAC) refusé.
        self.assertEqual(
            self.code(self.restore,
                      '{"v":1,"records":[],"revoked_sessions":[]}'),
            "jti_store_corrupt")
        # Aller-retour authentique stable, rejeu toujours refusé.
        restored = self.restore(raw)
        self.assertEqual(restored.to_json(), raw)
        self.assertEqual(
            self.code(restored.consume, JTI,
                      **consume_args(restored)),
            "approval_replay")

    def test_f2_mauvaise_cle_explicite_et_generation(self):
        self.consume()
        raw_v1 = self.store.to_json()
        self.assertEqual(self.code(self.restore, raw_v1, key=OTHER_KEY),
                         "jti_store_key_mismatch")
        gen = self.store.generation
        self.consume(jti(5))
        self.assertGreater(self.store.generation, gen)
        # Rollback vers l'ancien instantané authentique : refusé si
        # l'appelant fournit la génération minimale attendue…
        self.assertEqual(
            self.code(self.restore, raw_v1,
                      min_generation=self.store.generation),
            "jti_store_rollback")
        # …accepté sans ancre externe (limite documentée, détectable
        # par la génération relue).
        rolled = self.restore(raw_v1)
        self.assertEqual(rolled.generation, gen)
        self.assertLess(rolled.generation, self.store.generation)

    def test_cle_injectee_validee_jamais_serialisee(self):
        for bad in (None, "secret-en-clair-0123456789abcdef", b"court",
                    [], 42, True):
            self.assertEqual(self.code(JtiStoreV2, bad),
                             "invalid_argument", repr(bad))
        self.consume()
        raw = self.store.to_json()
        self.assertNotIn(KEY.decode(), raw)
        self.assertNotIn(KEY.decode(), repr(self.store))
        self.assertIn(self.store.key_id, raw)

    # -- F3 : empreintes HMAC + entropie jti ----------------------------------

    def test_f3_empreintes_non_recalculables_par_dictionnaire(self):
        self.consume(sub="quantum:canary-sub", sid="canary-session")
        raw = self.store.to_json()
        # La sonde v1 : SHA-256 à préfixe de domaine, sans clé.
        for domain, value in (("sub", "quantum:canary-sub"),
                              ("sid", "canary-session"),
                              ("jti", JTI)):
            guess = "sha256:" + hashlib.sha256(
                f"yourcut.jti-store.v1:{domain}\n{value}".encode()
            ).hexdigest()
            self.assertNotIn(guess, raw)
            plain = hashlib.sha256(value.encode()).hexdigest()
            self.assertNotIn(plain, raw)
        for canary in (JTI, "canary-sub", "canary-session", "plan-1",
                       HASH, "agent:claude"):
            self.assertNotIn(canary, raw)
        # Même sub, autre clé : empreinte différente (salée par la clé).
        other = JtiStoreV2(OTHER_KEY)
        self.consume(store=other)
        self.assertNotEqual(json.loads(raw)["records"][0]["sub"],
                            json.loads(other.to_json())
                            ["records"][0]["sub"])
        # Liaison : fonction libre et méthode concordent, autre clé diffère.
        self.assertEqual(binding(), binding(self.store))
        self.assertNotEqual(
            binding(),
            binding_fingerprint(OTHER_KEY, scope=WRITE, plan_id="plan-1",
                                plan_hash=HASH, project_id="proj-1",
                                tool="yourcut.plan_preview",
                                approval_level="plan",
                                actor_id="agent:claude"))

    def test_f3_jti_entropie_exigee(self):
        for bad in ("aaaaaaaaaaaaaaaaaaaaaaaa", "abcabcabcabcabcabcabca",
                    "court", "jti-0123456789abcdef"):  # 20 car. < 22
            self.assertEqual(self.code(self.consume, bad),
                             "invalid_argument", bad)
        self.assertEqual(self.consume().status, "consumed")

    # -- F4 : révocation de session bornée --------------------------------------

    def test_f4_revocation_session_bornee_renouvelable(self):
        self.assertEqual(
            self.code(self.store.revoke_session, SID,
                      until=NOW + 10 * 365 * 86400, now=NOW,
                      signature_verified=True),
            "invalid_argument")
        self.assertEqual(
            self.code(self.store.revoke_session, SID, until=NOW + 631,
                      now=NOW, signature_verified=True),
            "invalid_argument")
        # Au plafond exact : acceptée, bloque, puis renouvelable.
        self.store.revoke_session(SID, until=NOW + 630, now=NOW,
                                  signature_verified=True)
        self.assertEqual(
            self.code(self.consume, jti(6), iat=NOW + 600,
                      exp=NOW + 900, now=NOW + 600),
            "session_revoked")
        self.store.revoke_session(SID, until=NOW + 1200, now=NOW + 600,
                                  signature_verified=True)
        self.assertEqual(
            self.code(self.consume, jti(7), iat=NOW + 900,
                      exp=NOW + 1200, now=NOW + 900),
            "session_revoked")
        # L'instantané après renouvellement reste rechargeable (F7).
        restored = self.restore()
        self.assertEqual(restored.to_json(), self.store.to_json())
        # Plafond configurable, borné durement.
        wide = JtiStoreV2(KEY, max_session_revoke_seconds=3600)
        wide.revoke_session(SID, until=NOW + 3600, now=NOW,
                            signature_verified=True)
        self.assertEqual(
            self.code(JtiStoreV2, KEY, max_session_revoke_seconds=999999),
            "invalid_argument")
        self.assertEqual(
            self.code(JtiStoreV2, KEY, max_session_revoke_seconds=[]),
            "invalid_argument")

    # -- F5/F6 : tombstone -------------------------------------------------------

    def test_f5_tombstone_iat_futur_refuse(self):
        self.assertEqual(
            self.code(self.store.revoke, JTI, revoker_sub=SUB, now=NOW,
                      signature_verified=True, scope=WRITE,
                      binding=binding(self.store), sub=SUB, sid=SID,
                      iat=NOW + 10000, exp=NOW + 10300),
            "approval_unverified")
        # Dans le skew : accepté, comme consume.
        receipt = self.store.revoke(
            JTI, revoker_sub=SUB, now=NOW, signature_verified=True,
            scope=WRITE, binding=binding(self.store), sub=SUB, sid=SID,
            iat=NOW + CLOCK_SKEW, exp=NOW + CLOCK_SKEW + 300)
        self.assertEqual(receipt.status, "revoked")
        self.assertEqual(self.restore().to_json(), self.store.to_json())

    def test_f6_verify_tombstone_rend_jti_revoked(self):
        self.store.revoke(JTI, revoker_sub=SUB, now=NOW,
                          signature_verified=True, scope=WRITE,
                          binding=binding(self.store), sub=SUB, sid=SID,
                          iat=NOW, exp=NOW + 300)
        self.assertEqual(
            self.code(self.store.verify_consumed, JTI,
                      binding=binding(self.store), now=NOW),
            "jti_revoked")
        # Autre liaison : conflit d'abord, comme consume.
        self.assertEqual(
            self.code(self.store.verify_consumed, JTI,
                      binding=binding(self.store, plan_id="plan-2"),
                      now=NOW),
            "jti_conflict")
        self.assertEqual(self.code(self.consume), "jti_revoked")
        # Tombstone sans liaison complète : refus, rien de posé.
        self.assertEqual(
            self.code(self.store.revoke, jti(8), revoker_sub=SUB,
                      now=NOW, signature_verified=True),
            "approval_unverified")

    # -- F7 : cohérence d'instantané ----------------------------------------------

    def test_f7_coherence_instantane(self):
        self.consume()
        self.store.revoke(JTI, revoker_sub=SUB, now=NOW + 10,
                          signature_verified=True)
        good = json.loads(self.store.to_json())

        def corrupt(mutator):
            data = json.loads(json.dumps(good))
            mutator(data)
            return self.code(JtiStoreV2.from_dict, data, key=KEY)

        cases = [
            lambda d: d["records"][0].update(consumed_at=NOW - 99999),
            lambda d: d["records"][0].update(consumed_at=NOW + 300),
            lambda d: d["records"][0].update(revoked_at=NOW + 99999),
            lambda d: d["records"][0].update(revoked_at=NOW - 1),
            lambda d: d["records"][0].update(status="consumed"),
            lambda d: d["records"][0].update(exp=True),
            lambda d: d["records"].append(d["records"][0]),
            lambda d: d.update(generation=-1),
            lambda d: d.update(generation=[]),
            lambda d: d.update(signature="abc"),
            lambda d: d["records"][0].update(token="abc"),
            lambda d: d["revoked_sessions"].append({
                "sid": "hmac-sha256:" + "b" * 64,
                "until": NOW + 10 * 365 * 86400, "revoked_at": NOW}),
            lambda d: d["revoked_sessions"].append({
                "sid": "hmac-sha256:" + "b" * 64,
                "until": NOW, "revoked_at": NOW}),
        ]
        for mutator in cases:
            self.assertEqual(corrupt(mutator), "jti_store_corrupt")
        # Clés JSON dupliquées : refusées, pas « dernier gagne ».
        raw = self.store.to_json()
        duplicated = raw.replace('"v":2', '"v":9,"v":2', 1)
        self.assertEqual(self.code(self.restore, duplicated),
                         "jti_store_corrupt")
        self.assertEqual(self.code(self.restore, "{pas du json"),
                         "jti_store_corrupt")
        self.assertEqual(
            self.code(JtiStoreV2.from_json, None, key=KEY),
            "jti_store_corrupt")
        self.assertEqual(
            self.code(JtiStoreV2.from_json, b"{}", key=KEY),
            "jti_store_corrupt")
        # L'authentique passe toujours.
        self.assertEqual(self.restore().to_json(), raw)

    def test_horloge_qui_recule_instantane_rechargeable(self):
        self.consume(now=NOW + 100, iat=NOW + 100, exp=NOW + 400)
        receipt = self.store.revoke(JTI, revoker_sub=SUB, now=NOW,
                                    signature_verified=True)
        self.assertGreaterEqual(receipt.revoked_at, receipt.consumed_at)
        self.assertEqual(self.restore().to_json(), self.store.to_json())


if __name__ == "__main__":
    unittest.main()
