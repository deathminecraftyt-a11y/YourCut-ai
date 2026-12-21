"""Tests tmp seulement : aucun geste réel dépôt, aucune régénération."""
import io
import json
import os
import shutil
import stat
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

from yourcut.catalogue.cloture_executor_sim import (
    ClotureRefusee, ExecuteurSimule, Journal, assert_canonique,
    creer_fixture_tmp, extraire_tar_sur, generer_shell_sur,
    plan_depuis_noms, reserver_atomique, sha256_octets,
)
from yourcut.catalogue.cloture_executor_sim.executor import NON_PADDES

HORO = "20261221-163000-CET"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cloture-exec-sim-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.fx = creer_fixture_tmp(self.tmp)
        self.rapport = self.tmp / "docs/catalogue/managers/cloture-2026-12-21.md"
        self.exe = ExecuteurSimule(self.fx, HORO)


class TestComplet(Base):
    def test_g0_a_g6_tmp_puis_rollback_journalise(self):
        avant_tests = {p.name: p.read_bytes() for p in self.fx.tests}
        res = self.exe.executer_tout(self.rapport)
        self.assertEqual(res.etapes, ["G0", "G1", "G2", "G3", "G4", "G5", "G6"])
        noms = sorted(p.name for p in self.fx.agents.iterdir())
        self.assertEqual(noms, [f"agent-{n:03d}.json" for n in range(1, 151)])
        plan = plan_depuis_noms(noms)
        self.assertEqual(plan.renommages, ())          # P1-S1 tuple
        self.assertNotEqual(plan.renommages, [])        # () == [] est False
        assert_canonique(plan, 150)
        self.assertEqual(json.loads(self.fx.queue.read_text())["agents_done"], 150)
        self.assertEqual(stat.S_IMODE(os.lstat(self.fx.queue).st_mode), 0o660)
        self.assertTrue(res.archive_queue.is_file())
        self.assertFalse((self.tmp / ".cache/cloture-managers-reservation").exists())
        journal = res.journal.lire()
        for marque in ("RESERVATION", "G0 sauvegarde=", "restauration-essai prouvee",
                       "G1 manifeste=", "G4 archive=", "G5 queue", "LIBERATION"):
            self.assertIn(marque, journal)
        # Rollback complet journalisé avant étape 1, retour exact.
        self.exe.rollback_journalise()
        noms = sorted(p.name for p in self.fx.agents.iterdir())
        self.assertIn("agent-18.json", noms)
        self.assertNotIn("agent-018.json", noms)
        hashes = {p.name: sha256_octets(p.read_bytes())
                  for p in self.fx.agents.iterdir()}
        self.assertEqual(hashes, self.fx.hashes_avant)
        self.assertEqual(self.fx.queue.read_bytes(), self.fx.queue_perimee)
        self.assertEqual(stat.S_IMODE(os.lstat(self.fx.queue).st_mode), 0o660)
        for p in self.fx.tests:
            self.assertEqual(p.read_bytes(), avant_tests[p.name])
        self.assertFalse(self.rapport.exists())
        self.assertTrue(list(self.rapport.parent.glob("cloture-2026-12-21-annule-*.md")))
        journal = res.journal.lire()
        self.assertLess(journal.index("ROLLBACK intention"),
                        journal.index("ROLLBACK etape1"))
        self.assertIn("etat_cible=rollback_complet", journal)

    def test_rollback_reprise_queue_deja_absente(self):
        self.exe.executer_tout(self.rapport)
        os.unlink(self.fx.queue)  # crash après préservation simulé
        self.exe.rollback_journalise()
        self.assertEqual(self.fx.queue.read_bytes(), self.fx.queue_perimee)
        self.assertIn("reprise: queue deja absente", self.exe.journal.lire())


class TestAssertionsAvantMutation(Base):
    def test_g4_hash_faux_arrete_avant_mkdir(self):
        self.exe.g0_reserver_et_sauvegarder(self.rapport)
        self.exe.g1_manifeste(self.tmp / ".cache/cloture-managers-manifeste-x.json")
        self.exe.g2_renommer(); self.exe.g3_verifier()
        self.fx.queue.write_bytes(b"queue quelconque")
        with self.assertRaises(ClotureRefusee):
            self.exe.g4_archiver_queue()
        self.assertFalse((self.fx.queue.parent / "archive").exists())  # rien muté

    def test_g5_contenu_bouge_rien_ecrit(self):
        self.exe.g0_reserver_et_sauvegarder(self.rapport)
        self.exe.g1_manifeste(self.tmp / ".cache/cloture-managers-manifeste-x.json")
        self.exe.g2_renommer(); self.exe.g3_verifier(); self.exe.g4_archiver_queue()
        cible = self.fx.agents / "agent-001.json"
        cible.write_bytes(cible.read_bytes() + b"\n")  # ids inchangés, hash bougé
        with self.assertRaises(ClotureRefusee):
            self.exe.g5_regenerer_queue()
        self.assertEqual(self.fx.queue.read_bytes(), self.fx.queue_perimee)

    def test_rapport_preexistant_et_manifeste_placeholder_refuses(self):
        self.rapport.write_text("déjà là")
        with self.assertRaises(ClotureRefusee):
            self.exe.g0_reserver_et_sauvegarder(self.rapport)
        with self.assertRaises(ClotureRefusee):
            self.exe.g1_manifeste(Path(".cache/cloture-managers-<sha>.json"))

    def test_symlink_agent_refuse(self):
        os.unlink(self.fx.agents / "agent-001.json")
        os.symlink(self.fx.agents / "agent-002.json", self.fx.agents / "agent-001.json")
        with self.assertRaises(ClotureRefusee):  # refusé dès G0 (sauvegarde)
            self.exe.g0_reserver_et_sauvegarder(self.rapport)


class TestReservationAtomique(Base):
    def test_un_seul_gagnant_et_liberation_jeton(self):
        journal = Journal(self.tmp)
        r1 = reserver_atomique(self.tmp, journal, "a", ("agents/",))
        with self.assertRaises(ClotureRefusee):
            reserver_atomique(self.tmp, journal, "b", ("agents/",))
        r1.jeton = "mauvais"
        with self.assertRaises(ClotureRefusee):
            r1.liberer(journal, "abandon")
        r1.jeton = json.loads(
            (r1.dossier / "proprietaire.json").read_text())["jeton"]
        r1.liberer(journal, "abandon_avant_g2")
        r2 = reserver_atomique(self.tmp, journal, "b", ("agents/",))
        r2.liberer(journal, "abandon_avant_g2")


class TestTarSur(Base):
    def _tar(self, membres):
        archive = self.tmp / "test.tar"
        with tarfile.open(archive, "w") as tf:
            for nom, type_, contenu, lien in membres:
                info = tarfile.TarInfo(nom)
                info.type = type_
                if lien:
                    info.linkname = lien
                if contenu is not None:
                    info.size = len(contenu)
                    tf.addfile(info, io.BytesIO(contenu))
                else:
                    tf.addfile(info)
        return archive, sha256_octets(archive.read_bytes())

    def test_traversee_absolu_symlink_hardlink_refuses_avant_extraction(self):
        cas = [
            [("catalogue/../evil.txt", tarfile.REGTYPE, b"x", "")],
            [("/etc/evil", tarfile.REGTYPE, b"x", "")],
            [("catalogue/lien", tarfile.SYMTYPE, None, "/etc")],
            [("catalogue/lien", tarfile.LNKTYPE, None, "catalogue/a")],
            [("autre/a.txt", tarfile.REGTYPE, b"x", "")],
            [("catalogue/fifo", tarfile.FIFOTYPE, None, "")],
        ]
        for i, membres in enumerate(cas):
            with self.subTest(cas=i):
                archive, sha = self._tar(membres)
                dest = self.tmp / f"essai-{i}"
                with self.assertRaises(ClotureRefusee):
                    extraire_tar_sur(archive, dest, "catalogue", sha)
                self.assertFalse(dest.exists())  # nettoyé borné, rien extrait
                archive.unlink()

    def test_tar_sain_extrait_sans_permissions_archive(self):
        archive, sha = self._tar(
            [("catalogue/agents/agent-001.json", tarfile.REGTYPE, b"{}\n", "")])
        extraits = extraire_tar_sur(archive, self.tmp / "essai-ok", "catalogue", sha)
        self.assertEqual(extraits, ["catalogue/agents/agent-001.json"])
        p = self.tmp / "essai-ok/catalogue/agents/agent-001.json"
        self.assertEqual(stat.S_IMODE(os.lstat(p).st_mode), 0o600)
        with self.assertRaises(ClotureRefusee):  # hash archive faux
            extraire_tar_sur(archive, self.tmp / "essai-2", "catalogue", "0" * 64)


class TestShellSur(unittest.TestCase):
    def test_shell_assertions_programmees_et_syntaxe(self):
        script = generer_shell_sur("a" * 64, "b" * 64, HORO)
        self.assertIn("set -eu", script)
        self.assertIn('test "$(sha256sum "$queue"', script)
        self.assertLess(script.index('test "$(sha256sum "$queue"'),
                        script.index("mkdir -p"))
        self.assertIn("plan.renommages == ()", script)
        self.assertNotIn("renommages == []", script)
        self.assertIn("grep -c", script)
        self.assertIn('test "$(tar -tf', script)  # compte asserté, pas affiché
        for ligne in script.splitlines():
            nu = ligne.strip()
            self.assertFalse(nu.startswith("sha256sum "),
                             f"sha256sum d'affichage seul: {ligne}")
        proc = subprocess.run(["bash", "-n"], input=script.encode(),
                              capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode())

    def test_shell_g4_execute_en_tmp_arrete_avant_mkdir(self):
        # Preuve d'exécution : hash faux -> exit != 0, archive/ non créé.
        with tempfile.TemporaryDirectory(prefix="cloture-shell-") as td:
            racine = Path(td)
            (racine / "docs/catalogue/managers").mkdir(parents=True)
            (racine / "docs/catalogue/managers/queue.json").write_bytes(b"autre")
            script = generer_shell_sur("a" * 64, "b" * 64, HORO)
            proc = subprocess.run(["bash", "-c", script], cwd=racine,
                                  capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((racine / "docs/catalogue/managers/archive").exists())

    def test_racine_hors_tmp_refusee(self):
        with self.assertRaises(ClotureRefusee):
            creer_fixture_tmp(Path.home() / "workspace" / "YourCut-ai")


if __name__ == "__main__":
    unittest.main()
