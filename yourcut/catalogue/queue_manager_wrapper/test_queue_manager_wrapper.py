"""Tests de l'enveloppe sûre queue_manager — fixtures tmp seulement.

Chaque test construit une arborescence jetable (``TemporaryDirectory``) :
``agents/`` + ``slices-150.json`` + ``managers/queue.json``. Aucun test
n'écrit la queue réelle ; le seul contact avec le réel est le refus
nommé de sa racine (hash asserté inchangé avant/après).
"""

import hashlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yourcut.catalogue.queue_alignement import nom_canonique, regenerer_queue
from yourcut.catalogue.queue_manager_wrapper import (
    SHA_QUEUE_150,
    executer,
    main,
    serialiser_queue,
)

QUEUE_PERIMEE = b'{"perimee": true}'


def tranches_synthetiques():
    return [{"agent": n, "features": [{"id": 2 * n - 1}, {"id": 2 * n}]}
            for n in range(1, 151)]


def rapport(agent):
    return json.dumps([{"id": 2 * agent - 1}, {"id": 2 * agent}])


class FixtureTmp(unittest.TestCase):
    """Racine tmp : 150 rapports conformes + queue périmée, par défaut."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.racine = Path(self._tmp.name)
        (self.racine / "agents").mkdir()
        (self.racine / "managers").mkdir()
        self.ecrire_tranches(tranches_synthetiques())
        for n in range(1, 151):
            self.ecrire_rapport(nom_canonique(n), rapport(n))
        self.queue = self.racine / "managers" / "queue.json"
        self.queue.write_bytes(QUEUE_PERIMEE)
        os.utime(self.queue, ns=(1_000_000_000, 1_000_000_000))

    def ecrire_tranches(self, tranches):
        (self.racine / "slices-150.json").write_text(
            json.dumps(tranches), encoding="utf-8")

    def ecrire_rapport(self, nom, contenu):
        chemin = self.racine / "agents" / nom
        if isinstance(contenu, bytes):
            chemin.write_bytes(contenu)
        else:
            chemin.write_text(contenu, encoding="utf-8")
        return chemin

    _DEFAUT = object()

    def lancer(self, check=False, racine=_DEFAUT):
        sortie, erreurs = io.StringIO(), io.StringIO()
        code = executer(self.racine if racine is self._DEFAUT else racine,
                        check=check, stdout=sortie, stderr=erreurs)
        return code, sortie.getvalue(), erreurs.getvalue()

    def assertQueueInchangee(self):
        self.assertEqual(self.queue.read_bytes(), QUEUE_PERIMEE)
        self.assertEqual(self.queue.stat().st_mtime_ns, 1_000_000_000)
        self.assertResidusAbsents()

    def assertResidusAbsents(self):
        residus = [p.name for p in (self.racine / "managers").iterdir()
                   if p.name != "queue.json"]
        self.assertEqual(residus, [])


class TestSuccesEtSerialisation(FixtureTmp):
    def test_150_sur_150_sha_reference_preserve(self):
        code, sortie, erreurs = self.lancer()
        self.assertEqual(code, 0, erreurs)
        self.assertEqual(erreurs, "")
        octets = self.queue.read_bytes()
        self.assertEqual(hashlib.sha256(octets).hexdigest(), SHA_QUEUE_150)
        self.assertFalse(octets.endswith(b"\n"))  # pas de newline final
        self.assertIn("audit qualité".encode("utf-8"), octets)
        self.assertNotIn(b"\\u", octets)  # ensure_ascii=False
        compteurs = json.loads(sortie)
        self.assertEqual(
            (compteurs["agents_done"], compteurs["agents_missing"],
             compteurs["agents_invalid"]), (150, 0, 0))
        self.assertEqual(compteurs["queue_sha256"], SHA_QUEUE_150)
        self.assertEqual((compteurs["check"], compteurs["ecrit"]),
                         (False, True))
        self.assertResidusAbsents()

    def test_serialisation_unitaire_identique_au_prototype(self):
        inventaire = {nom_canonique(n): rapport(n) for n in range(1, 151)}
        queue = regenerer_queue(inventaire, tranches_synthetiques()).queue
        self.assertEqual(
            hashlib.sha256(serialiser_queue(queue)).hexdigest(),
            SHA_QUEUE_150)

    def test_idempotence_deux_lancers_meme_sha(self):
        self.assertEqual(self.lancer()[0], 0)
        premier = self.queue.read_bytes()
        self.assertEqual(self.lancer()[0], 0)
        self.assertEqual(self.queue.read_bytes(), premier)

    def test_mode_preserve(self):
        os.chmod(self.queue, 0o640)
        self.assertEqual(self.lancer()[0], 0)
        self.assertEqual(stat.S_IMODE(self.queue.stat().st_mode), 0o640)

    def test_creation_managers_et_queue_absents(self):
        self.queue.unlink()
        (self.racine / "managers").rmdir()
        code, _, erreurs = self.lancer()
        self.assertEqual(code, 0, erreurs)
        self.assertEqual(
            hashlib.sha256(self.queue.read_bytes()).hexdigest(),
            SHA_QUEUE_150)
        # Création restrictive (temporaire 0o600), jamais élargie.
        self.assertEqual(stat.S_IMODE(self.queue.stat().st_mode), 0o600)
        self.assertResidusAbsents()

    def test_etats_legitimes_manquant_et_invalide_ecrits_code_0(self):
        (self.racine / "agents" / "agent-018.json").unlink()
        self.ecrire_rapport("agent-001.json", "{pas du json")
        code, sortie, erreurs = self.lancer()
        self.assertEqual(code, 0, erreurs)
        compteurs = json.loads(sortie)
        self.assertEqual(
            (compteurs["agents_done"], compteurs["agents_missing"],
             compteurs["agents_invalid"]), (148, 1, 1))
        queue = json.loads(self.queue.read_text(encoding="utf-8"))
        self.assertEqual(queue["managers"][1]["missing_reassigned_next"],
                         [18])
        self.assertEqual(queue["managers"][0]["invalid_to_fix"], [1])


    def test_agents_vide_tous_manquants_legitime(self):
        # agents/ présent mais vide ≠ agents/ absent : état de queue
        # légitime 0/150/0, écrit avec code 0.
        for rapport_path in (self.racine / "agents").iterdir():
            rapport_path.unlink()
        code, sortie, erreurs = self.lancer()
        self.assertEqual(code, 0, erreurs)
        compteurs = json.loads(sortie)
        self.assertEqual(
            (compteurs["agents_done"], compteurs["agents_missing"],
             compteurs["agents_invalid"]), (0, 150, 0))


class TestRefusRienEcrit(FixtureTmp):
    def assertRefus(self, code_attendu_dans_stderr, check=False):
        code, sortie, erreurs = self.lancer(check=check)
        self.assertEqual(code, 1, (sortie, erreurs))
        self.assertEqual(sortie, "")  # pas de compteurs sur refus
        self.assertIn(f"refus: {code_attendu_dans_stderr}", erreurs)
        self.assertQueueInchangee()
        return erreurs

    def test_nom_non_padde_refus_nomme(self):
        (self.racine / "agents" / "agent-018.json").rename(
            self.racine / "agents" / "agent-18.json")
        erreurs = self.assertRefus("nom_non_padde agent-18.json")
        self.assertIn("agent-018.json", erreurs)  # nom attendu nommé

    def test_inventaire_total_parasites(self):
        cas = [
            ("README.md", "nom_non_conforme README.md"),
            ("agent-151.json", "numero_hors_plage agent-151.json"),
            ("agent-0018.json", "nom_sur_padde agent-0018.json"),
            (".DS_Store", "nom_non_conforme .DS_Store"),
        ]
        for nom, attendu in cas:
            with self.subTest(nom=nom):
                parasite = self.ecrire_rapport(nom, rapport(18))
                try:
                    self.assertRefus(attendu)
                finally:
                    parasite.unlink()

    def test_doublon_numero_padde_et_non_padde(self):
        self.ecrire_rapport("agent-18.json", rapport(18))
        erreurs = self.assertRefus("doublon_numero")
        self.assertIn("nom_non_padde agent-18.json", erreurs)

    def test_sous_repertoire_et_symlink_dans_agents(self):
        sous = self.racine / "agents" / "archive"
        sous.mkdir()
        self.assertRefus("entree_non_reguliere archive")
        sous.rmdir()
        lien = self.racine / "agents" / "agent-151.json"
        lien.symlink_to(self.racine / "agents" / "agent-001.json")
        self.assertRefus("lien_symbolique_interdit agent-151.json")

    def test_agents_symlink_refuse(self):
        reel = self.racine / "agents-reel"
        (self.racine / "agents").rename(reel)
        (self.racine / "agents").symlink_to(reel, target_is_directory=True)
        self.assertRefus("lien_symbolique_interdit agents")

    def test_slices_absent_non_utf8_json_invalide(self):
        slices = self.racine / "slices-150.json"
        slices.unlink()
        self.assertRefus("slices_illisible")
        slices.write_bytes(b"\xff\xfe{}")
        self.assertRefus("slices_non_utf8")
        slices.write_text("{pas du json", encoding="utf-8")
        self.assertRefus("slices_json_invalide")
        copie = self.racine / "slices-copie.json"
        copie.write_text(json.dumps(tranches_synthetiques()),
                         encoding="utf-8")
        slices.unlink()
        slices.symlink_to(copie)
        self.assertRefus("lien_symbolique_interdit slices-150.json")

    def test_agents_absent_refuse_pas_tous_manquants(self):
        for rapport_path in (self.racine / "agents").iterdir():
            rapport_path.unlink()
        (self.racine / "agents").rmdir()
        self.assertRefus("agents_absent agents")

    def test_tranches_incoherentes_refusees(self):
        tranches = tranches_synthetiques()
        del tranches[17]
        self.ecrire_tranches(tranches)
        self.assertRefus("tranche_manquante")

    def test_cible_symlink_managers_fichier_queue_repertoire(self):
        cible = self.racine / "ailleurs.json"
        cible.write_bytes(QUEUE_PERIMEE)
        self.queue.unlink()
        self.queue.symlink_to(cible)
        code, _, erreurs = self.lancer()
        self.assertEqual(code, 1)
        self.assertIn("refus: lien_symbolique_interdit managers/queue.json",
                      erreurs)
        self.assertEqual(cible.read_bytes(), QUEUE_PERIMEE)
        self.queue.unlink()
        self.queue.mkdir()
        code, _, erreurs = self.lancer()
        self.assertEqual(code, 1)
        self.assertIn("refus: cible_non_reguliere", erreurs)
        self.queue.rmdir()
        (self.racine / "managers").rmdir()
        (self.racine / "managers").write_text("pas un répertoire")
        code, _, erreurs = self.lancer()
        self.assertEqual(code, 1)
        self.assertIn("refus: managers_non_repertoire", erreurs)


class TestCheck(FixtureTmp):
    def test_check_conforme_code_0_rien_ecrit(self):
        self.assertEqual(self.lancer()[0], 0)  # écrit la bonne queue
        octets = self.queue.read_bytes()
        os.utime(self.queue, ns=(2_000_000_000, 2_000_000_000))
        code, sortie, erreurs = self.lancer(check=True)
        self.assertEqual(code, 0, erreurs)
        compteurs = json.loads(sortie)
        self.assertEqual((compteurs["check"], compteurs["ecrit"]),
                         (True, False))
        self.assertEqual(self.queue.read_bytes(), octets)
        self.assertEqual(self.queue.stat().st_mtime_ns, 2_000_000_000)
        self.assertResidusAbsents()

    def test_check_perimee_code_1_rien_ecrit(self):
        code, sortie, erreurs = self.lancer(check=True)
        self.assertEqual(code, 1)
        self.assertEqual(sortie, "")
        self.assertIn("refus: queue_differente managers/queue.json", erreurs)
        self.assertIn(SHA_QUEUE_150, erreurs)  # SHA régénéré nommé
        self.assertQueueInchangee()

    def test_check_absente_code_1_managers_non_cree(self):
        self.queue.unlink()
        (self.racine / "managers").rmdir()
        code, _, erreurs = self.lancer(check=True)
        self.assertEqual(code, 1)
        self.assertIn("refus: queue_absente", erreurs)
        self.assertFalse((self.racine / "managers").exists())

    def test_check_refus_nom_non_padde(self):
        (self.racine / "agents" / "agent-018.json").rename(
            self.racine / "agents" / "agent-18.json")
        code, _, erreurs = self.lancer(check=True)
        self.assertEqual(code, 1)
        self.assertIn("refus: nom_non_padde agent-18.json", erreurs)
        self.assertQueueInchangee()


class TestAtomicite(FixtureTmp):
    def test_echec_replace_cible_inchangee_sans_residu(self):
        with mock.patch(
                "yourcut.catalogue.queue_manager_wrapper.enveloppe"
                ".os.replace",
                side_effect=OSError("panne simulée")):
            code, sortie, erreurs = self.lancer()
        self.assertEqual(code, 1)
        self.assertEqual(sortie, "")
        self.assertIn("refus: ecriture_impossible managers/queue.json",
                      erreurs)
        self.assertQueueInchangee()


class TestGardeTmpSeulement(FixtureTmp):
    def setUp(self):
        super().setUp()
        self.reel = (Path(__file__).resolve().parents[3]
                     / "docs" / "catalogue")
        self.queue_reelle = self.reel / "managers" / "queue.json"
        self.hash_reel = (hashlib.sha256(self.queue_reelle.read_bytes())
                          .hexdigest()
                          if self.queue_reelle.exists() else None)

    def tearDown(self):
        if self.hash_reel is not None:
            self.assertEqual(
                hashlib.sha256(self.queue_reelle.read_bytes()).hexdigest(),
                self.hash_reel,
                "la queue réelle a été modifiée !")

    def test_racine_reelle_et_parents_refuses(self):
        for racine in (self.reel, self.reel.parent, self.reel.parents[1],
                       self.reel / "managers"):
            with self.subTest(racine=str(racine)):
                code, _, erreurs = self.lancer(racine=racine)
                self.assertEqual(code, 1)
                self.assertIn("refus: cible_reelle_interdite", erreurs)
                code, _, erreurs = self.lancer(check=True, racine=racine)
                self.assertEqual(code, 1)
                self.assertIn("refus: cible_reelle_interdite", erreurs)

    def test_symlink_racine_vers_reel_refuse(self):
        lien = self.racine / "lien-reel"
        lien.symlink_to(self.reel, target_is_directory=True)
        code, _, erreurs = self.lancer(racine=lien)
        self.assertEqual(code, 1)
        self.assertIn("refus: cible_reelle_interdite", erreurs)

    def test_managers_symlink_vers_reel_refuse(self):
        self.queue.unlink()
        (self.racine / "managers").rmdir()
        (self.racine / "managers").symlink_to(
            self.reel / "managers", target_is_directory=True)
        code, _, erreurs = self.lancer()
        self.assertEqual(code, 1)
        self.assertIn("cible_reelle_interdite", erreurs)
        self.assertIn("lien_symbolique_interdit managers", erreurs)

    def test_racine_absente_vide_ou_none(self):
        for racine in (None, "", "   ", 42, self.racine / "inexistant",
                       self.queue):  # un fichier, pas un répertoire
            with self.subTest(racine=repr(racine)):
                code, _, erreurs = self.lancer(racine=racine)
                self.assertEqual(code, 1)
                self.assertIn("refus: racine_absente", erreurs)
        self.assertQueueInchangee()


class TestCli(FixtureTmp):
    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-B", "-m",
             "yourcut.catalogue.queue_manager_wrapper", *args],
            capture_output=True, text=True,
            cwd=Path(__file__).resolve().parents[3], timeout=60)

    def test_cli_succes_puis_check_puis_refus(self):
        resultat = self.cli("--root", str(self.racine))
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertEqual(
            hashlib.sha256(self.queue.read_bytes()).hexdigest(),
            SHA_QUEUE_150)
        resultat = self.cli("--root", str(self.racine), "--check")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        (self.racine / "agents" / "agent-018.json").rename(
            self.racine / "agents" / "agent-18.json")
        avant = self.queue.read_bytes()
        resultat = self.cli("--root", str(self.racine))
        self.assertEqual(resultat.returncode, 1)
        self.assertIn("refus: nom_non_padde agent-18.json", resultat.stderr)
        self.assertEqual(self.queue.read_bytes(), avant)

    def test_cli_root_obligatoire_sans_defaut(self):
        resultat = self.cli()
        self.assertEqual(resultat.returncode, 2)  # argparse
        self.assertIn("--root", resultat.stderr)

    def test_main_en_memoire(self):
        sortie, erreurs = io.StringIO(), io.StringIO()
        code = main(["--root", str(self.racine), "--check"],
                    stdout=sortie, stderr=erreurs)
        self.assertEqual(code, 1)  # queue périmée de la fixture
        self.assertIn("queue_differente", erreurs.getvalue())
        self.assertQueueInchangee()


if __name__ == "__main__":
    unittest.main()
