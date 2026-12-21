"""Tests durabilité fichier du magasin jti v2 (tmp uniquement).

Prouve sur le vrai système de fichiers temporaire : création explicite,
écriture atomique 0o600 + fsync avant acquittement (relecture par une
nouvelle instance), verrou inter-processus (processus réels), refus
fail-closed (absent, altéré, permissions, lien symbolique).
Aucun secret réel : clé de test publique.
"""
import hashlib
import multiprocessing
import os
import stat
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from yourcut.catalogue.jti_store_v2.durable import DurableJtiStore
from yourcut.catalogue.jti_store_v2.store import JtiError

NOW = 1_800_000_000
KEY = b"cle-de-test-publique-jti-v2-0123456789"
OTHER_KEY = b"autre-cle-de-test-publique-0123456789ab"
HASH = "sha256:" + "a" * 64
WRITE = "yourcut.mcp.write_path.approve"
SUB = "quantum:user-42"
SID = "sess-123"


def jti(n=0):
    return hashlib.sha256(f"test-jti-{n}".encode()).hexdigest()[:32]


JTI = jti(0)


def binding(store):
    return store.binding_fingerprint(
        scope=WRITE, plan_id="plan-1", plan_hash=HASH,
        project_id="proj-1", tool="yourcut.plan_preview",
        approval_level="plan", actor_id="agent:claude")


def consume_args(store, **kw):
    base = dict(scope=WRITE, binding=binding(store), sub=SUB, sid=SID,
                iat=NOW, exp=NOW + 300, now=NOW, signature_verified=True)
    return {**base, **kw}


def _process_consume(path, queue):
    """Ouvre le magasin dans un autre processus et tente de consommer."""
    try:
        store = DurableJtiStore.open(path, KEY)
        store.consume(JTI, **consume_args(store))
        queue.put("ok")
    except JtiError as exc:
        queue.put(exc.code)
    except Exception as exc:  # remonter, ne pas masquer
        queue.put(f"erreur:{type(exc).__name__}")


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "jti-store.json"

    def create(self, **kw):
        return DurableJtiStore.create(self.path, KEY, **kw)

    def open(self, **kw):
        return DurableJtiStore.open(self.path, kw.pop("key", KEY), **kw)

    def code(self, fn, *args, **kw):
        with self.assertRaises(JtiError) as ctx:
            fn(*args, **kw)
        return ctx.exception.code

    def test_creation_explicite_ouverture_fail_closed(self):
        # Absent : open refuse, jamais de magasin vide silencieux (F2).
        self.assertEqual(self.code(self.open), "jti_store_missing")
        store = self.create()
        self.assertTrue(self.path.is_file())
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        # Recréer par-dessus : refusé (rouvrirait le rejeu).
        self.assertEqual(self.code(self.create), "jti_store_exists")
        self.assertEqual(store.generation, 0)
        # Mauvaise clé : explicite, pas un magasin vide.
        self.assertEqual(self.code(self.open, key=OTHER_KEY),
                         "jti_store_key_mismatch")

    def test_consommation_durable_avant_acquittement(self):
        store = self.create()
        receipt = store.consume(JTI, **consume_args(store))
        self.assertEqual(receipt.status, "consumed")
        # Nouvelle instance (redémarrage) : rejeu refusé, fichier 0o600,
        # aucun temporaire résiduel.
        reopened = self.open()
        self.assertEqual(
            self.code(reopened.consume, JTI, **consume_args(reopened)),
            "approval_replay")
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        leftovers = [p.name for p in Path(self.tmp.name).iterdir()
                     if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])
        # Révocation + session durables aussi.
        store.revoke(JTI, revoker_sub=SUB, now=NOW + 10,
                     signature_verified=True)
        store.revoke_session("sess-777", until=NOW + 600, now=NOW,
                             signature_verified=True)
        reopened = self.open()
        self.assertEqual(
            self.code(reopened.verify_consumed, JTI,
                      binding=binding(reopened), now=NOW + 20),
            "jti_revoked")
        self.assertEqual(
            self.code(reopened.consume, jti(1), sid="sess-777",
                      **{k: v for k, v in consume_args(reopened).items()
                         if k != "sid"}),
            "session_revoked")
        # Aucun identifiant ni clé en clair sur disque.
        raw = self.path.read_text(encoding="utf-8")
        for canary in (JTI, SUB, SID, KEY.decode()):
            self.assertNotIn(canary, raw)

    def test_fichier_altere_efface_ou_vide_ferme_le_chemin(self):
        store = self.create()
        store.consume(JTI, **consume_args(store))
        original = self.path.read_bytes()
        # Effacé : missing, pas de repartie à vide.
        self.path.unlink()
        self.assertEqual(self.code(self.open), "jti_store_missing")
        # Vidé / tronqué / forgé : corrupt ou integrity, fichier intact.
        for payload, expected in (
                (b"", "jti_store_corrupt"),
                (original[: len(original) // 2], "jti_store_corrupt"),
                (b'{"v":1,"records":[],"revoked_sessions":[]}',
                 "jti_store_corrupt")):
            self.path.write_bytes(payload)
            os.chmod(self.path, 0o600)
            self.assertEqual(self.code(self.open), expected)
            self.assertEqual(self.path.read_bytes(), payload)
        # Altération d'un octet authentifié : MAC invalide.
        tampered = original.replace(b'"generation":1', b'"generation":9')
        self.assertNotEqual(tampered, original)
        self.path.write_bytes(tampered)
        os.chmod(self.path, 0o600)
        self.assertEqual(self.code(self.open), "jti_store_integrity")
        # Restauration de l'authentique : rouvre, rejeu toujours refusé.
        self.path.write_bytes(original)
        os.chmod(self.path, 0o600)
        reopened = self.open()
        self.assertEqual(
            self.code(reopened.consume, JTI, **consume_args(reopened)),
            "approval_replay")

    def test_rollback_detectable_par_generation(self):
        store = self.create()
        store.consume(JTI, **consume_args(store))
        old_snapshot = self.path.read_bytes()
        old_generation = store.generation
        store.consume(jti(2), **consume_args(store))
        self.assertGreater(store.generation, old_generation)
        # Rollback vers l'ancien instantané authentique…
        self.path.write_bytes(old_snapshot)
        os.chmod(self.path, 0o600)
        # …refusé avec ancre de génération, accepté sans (limite dite).
        self.assertEqual(
            self.code(self.open, min_generation=old_generation + 1),
            "jti_store_rollback")
        self.assertEqual(self.open().generation, old_generation)

    def test_permissions_et_lien_symbolique_refuses(self):
        store = self.create()
        store.consume(JTI, **consume_args(store))
        os.chmod(self.path, 0o644)
        self.assertEqual(self.code(self.open), "jti_store_permissions")
        os.chmod(self.path, 0o600)
        target = Path(self.tmp.name) / "cible.json"
        self.path.rename(target)
        self.path.symlink_to(target)
        self.assertEqual(self.code(self.open), "jti_store_integrity")
        self.assertEqual(self.code(self.create), "jti_store_exists")

    def test_temporaire_residuel_ignore(self):
        # Crash simulé pendant une écriture : le temporaire orphelin
        # n'affecte ni l'ouverture ni la consommation.
        store = self.create()
        orphan = Path(self.tmp.name) / ".jti-store.json.crash.tmp"
        orphan.write_bytes(b"ecriture interrompue")
        store.consume(JTI, **consume_args(store))
        reopened = self.open()
        self.assertEqual(
            self.code(reopened.consume, JTI, **consume_args(reopened)),
            "approval_replay")

    def test_refus_qui_purge_persiste_la_purge(self):
        store = self.create()
        store.consume(JTI, **consume_args(store))
        store.revoke_session(SID, until=NOW + 630, now=NOW,
                             signature_verified=True)
        generation = store.generation
        later = NOW + 301 + 30
        # Nouvelle assertion d'une session révoquée : la purge de
        # l'enregistrement expiré a lieu, puis refus — purge durable.
        self.assertEqual(
            self.code(store.consume, jti(3),
                      **consume_args(store, iat=later, exp=later + 300,
                                     now=later)),
            "session_revoked")
        self.assertGreater(store.generation, generation)
        self.assertEqual(self.open().generation, store.generation)

    def test_concurrence_threads_un_seul_gagnant(self):
        store = self.create()

        def attempt(_):
            try:
                store.consume(JTI, **consume_args(store))
                return "ok"
            except JtiError as exc:
                return exc.code
        with ThreadPoolExecutor(max_workers=16) as pool:
            results = list(pool.map(attempt, range(64)))
        self.assertEqual(results.count("ok"), 1)
        self.assertEqual(results.count("approval_replay"), 63)
        reopened = self.open()
        self.assertEqual(
            self.code(reopened.consume, JTI, **consume_args(reopened)),
            "approval_replay")

    def test_concurrence_processus_un_seul_gagnant(self):
        self.create()
        ctx = multiprocessing.get_context("fork")
        queue = ctx.Queue()
        processes = [ctx.Process(target=_process_consume,
                                 args=(str(self.path), queue))
                     for _ in range(8)]
        for proc in processes:
            proc.start()
        results = [queue.get(timeout=30) for _ in processes]
        for proc in processes:
            proc.join(timeout=30)
            self.assertEqual(proc.exitcode, 0)
        self.assertEqual(results.count("ok"), 1, results)
        self.assertEqual(results.count("approval_replay"), 7, results)
        reopened = self.open()
        self.assertEqual(
            self.code(reopened.consume, JTI, **consume_args(reopened)),
            "approval_replay")

    def test_deux_instances_voient_les_revocations(self):
        first = self.create()
        second = self.open()
        first.consume(JTI, **consume_args(first))
        # La seconde instance relit le disque : rejeu vu, révocation vue.
        self.assertEqual(
            self.code(second.consume, JTI, **consume_args(second)),
            "approval_replay")
        first.revoke(JTI, revoker_sub=SUB, now=NOW + 10,
                     signature_verified=True)
        self.assertEqual(
            self.code(second.verify_consumed, JTI,
                      binding=binding(second), now=NOW + 20),
            "jti_revoked")


if __name__ == "__main__":
    unittest.main()
