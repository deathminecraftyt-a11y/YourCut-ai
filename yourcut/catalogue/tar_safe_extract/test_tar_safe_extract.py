"""Tests tmp seulement : aucune archive du dépôt n'est extraite."""
from __future__ import annotations

import hashlib
import io
import os
import stat
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yourcut.catalogue.tar_safe_extract import (
    ExtractionRefusee, Limites, extraire_tar_sur,
    supprimer_extraction_bornee,
)
from yourcut.catalogue.tar_safe_extract import tar_safe


def _membre(nom, donnees=b"", type_=tarfile.REGTYPE, mode=0o644,
            linkname=""):
    info = tarfile.TarInfo(nom)
    info.type = type_
    info.mode = mode
    info.linkname = linkname
    info.mtime = 0
    info.uid = info.gid = 12345
    info.uname = info.gname = "attaquant"
    if type_ in (tarfile.REGTYPE, tarfile.AREGTYPE):
        info.size = len(donnees)
        return info, io.BytesIO(donnees)
    info.size = 0
    return info, None


class BaseTmp(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="tar-safe-")
        self.racine = Path(self._tmp.name)
        self.compteur = 0

    def tearDown(self):
        self._tmp.cleanup()

    def archive(self, membres, mode="w"):
        """Crée une archive synthétique en tmp, retourne (chemin, sha)."""
        self.compteur += 1
        chemin = self.racine / f"archive-{self.compteur}.tar"
        with tarfile.open(chemin, mode) as tf:
            for info, flux in membres:
                tf.addfile(info, flux)
        sha = hashlib.sha256(chemin.read_bytes()).hexdigest()
        return chemin, sha

    def dest(self):
        self.compteur += 1
        return self.racine / f"dest-{self.compteur}"

    def refuse_sans_rien_creer(self, membres, code=None, **kw):
        chemin, sha = self.archive(membres)
        destination = self.dest()
        with self.assertRaises(ExtractionRefusee) as ctx:
            extraire_tar_sur(chemin, destination, sha, **kw)
        if code is not None:
            self.assertEqual(ctx.exception.code, code)
        self.assertFalse(os.path.lexists(destination),
                         "archive refusée mais destination créée")
        return ctx.exception


class TestExtractionSaine(BaseTmp):
    def test_saine_modes_forces_et_manifeste(self):
        chemin, sha = self.archive([
            _membre("catalogue/", type_=tarfile.DIRTYPE, mode=0o777),
            _membre("catalogue/agents/agent-001.json", b'{"id": 1}',
                    mode=0o4755),          # setuid + exécutable : abandonnés
            _membre("catalogue/vide.txt", b"", mode=0o777),
            _membre("catalogue/dossier-vide/", type_=tarfile.DIRTYPE,
                    mode=0o000),
        ])
        destination = self.dest()
        resultat = extraire_tar_sur(chemin, destination, sha,
                                    prefixe="catalogue")
        self.assertEqual(resultat.sha256_archive, sha)
        fichier = destination / "catalogue/agents/agent-001.json"
        self.assertEqual(fichier.read_bytes(), b'{"id": 1}')
        self.assertEqual(stat.S_IMODE(os.lstat(fichier).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.lstat(destination).st_mode), 0o700)
        for dossier in ("catalogue", "catalogue/agents",
                        "catalogue/dossier-vide"):
            self.assertEqual(
                stat.S_IMODE(os.lstat(destination / dossier).st_mode), 0o700)
        entrees = {e.chemin: e for e in resultat.entrees}
        self.assertEqual(
            entrees["catalogue/agents/agent-001.json"].sha256,
            hashlib.sha256(b'{"id": 1}').hexdigest())
        self.assertEqual(entrees["catalogue/agents"].type, "dossier")
        self.assertEqual(resultat.octets_total, len(b'{"id": 1}'))
        # Manifeste trié, tuple (pas liste).
        self.assertIsInstance(resultat.entrees, tuple)
        self.assertEqual([e.chemin for e in resultat.entrees],
                         sorted(entrees))

    def test_gzip_sain(self):
        chemin, sha = self.archive(
            [_membre("a/b.txt", b"bonjour")], mode="w:gz")
        destination = self.dest()
        resultat = extraire_tar_sur(chemin, destination, sha)
        self.assertEqual((destination / "a/b.txt").read_bytes(), b"bonjour")
        self.assertEqual(resultat.octets_total, 7)

    def test_dossier_implicite_puis_explicite_accepte(self):
        chemin, sha = self.archive([
            _membre("a/b.txt", b"x"),
            _membre("a/", type_=tarfile.DIRTYPE),
        ])
        destination = self.dest()
        resultat = extraire_tar_sur(chemin, destination, sha)
        self.assertEqual([e.chemin for e in resultat.entrees],
                         ["a", "a/b.txt"])


class TestHashEtGardes(BaseTmp):
    def test_hash_faux_rien_cree(self):
        chemin, _ = self.archive([_membre("a.txt", b"x")])
        destination = self.dest()
        with self.assertRaises(ExtractionRefusee) as ctx:
            extraire_tar_sur(chemin, destination, "0" * 64)
        self.assertEqual(ctx.exception.code, "hash")
        self.assertFalse(os.path.lexists(destination))

    def test_hash_non_rempli_refuse(self):
        chemin, _ = self.archive([_membre("a.txt", b"x")])
        for mauvais in ("", "<sha256>", "ABC" * 21 + "A", None):
            with self.subTest(mauvais=mauvais):
                destination = self.dest()
                with self.assertRaises(ExtractionRefusee):
                    extraire_tar_sur(chemin, destination, mauvais)
                self.assertFalse(os.path.lexists(destination))

    def test_destination_preexistante_refusee_intacte(self):
        chemin, sha = self.archive([_membre("a.txt", b"x")])
        for genre in ("dossier", "fichier", "symlink-casse"):
            with self.subTest(genre=genre):
                destination = self.dest()
                if genre == "dossier":
                    destination.mkdir()
                    (destination / "temoin").write_bytes(b"intact")
                elif genre == "fichier":
                    destination.write_bytes(b"intact")
                else:
                    os.symlink(self.racine / "cible-absente", destination)
                with self.assertRaises(ExtractionRefusee) as ctx:
                    extraire_tar_sur(chemin, destination, sha)
                self.assertEqual(ctx.exception.code, "destination")
                if genre == "dossier":
                    self.assertEqual(
                        (destination / "temoin").read_bytes(), b"intact")
                elif genre == "fichier":
                    self.assertEqual(destination.read_bytes(), b"intact")

    def test_archive_symlink_refusee(self):
        chemin, sha = self.archive([_membre("a.txt", b"x")])
        lien = self.racine / "lien.tar"
        os.symlink(chemin, lien)
        destination = self.dest()
        with self.assertRaises(ExtractionRefusee):
            extraire_tar_sur(lien, destination, sha)
        self.assertFalse(os.path.lexists(destination))

    def test_hors_tmp_refuse_sans_creation(self):
        # Aucune création hors tmp : chemins sous ~ seulement nommés.
        chemin, sha = self.archive([_membre("a.txt", b"x")])
        destination_hors_tmp = Path.home() / "tar-safe-dest-inexistante"
        self.assertFalse(os.path.lexists(destination_hors_tmp))
        with self.assertRaises(ExtractionRefusee):
            extraire_tar_sur(chemin, destination_hors_tmp, sha)
        self.assertFalse(os.path.lexists(destination_hors_tmp))
        with self.assertRaises(ExtractionRefusee):
            extraire_tar_sur(Path.home() / "tar-safe-archive-absente.tar",
                             self.dest(), sha)

    def test_parent_destination_absent_refuse_propre(self):
        chemin, sha = self.archive([_membre("a.txt", b"x")])
        destination = self.racine / "parent-absent" / "dest"
        with self.assertRaises(ExtractionRefusee):
            extraire_tar_sur(chemin, destination, sha)
        self.assertFalse(os.path.lexists(destination.parent))

    def test_archive_vide_refusee(self):
        self.refuse_sans_rien_creer([], code="vide")


class TestMembresHostiles(BaseTmp):
    def test_traversee_et_chemins(self):
        cas = [
            "../evil.txt", "a/../../evil.txt", "/absolu.txt",
            "a\\..\\evil.txt", "C:/evil.txt", "a//b.txt", "./a.txt",
            "a/./b.txt", "CON.txt", "a/NUL", "a/fin.", "a/fin ",
            "a/\x01controle.txt",
        ]
        for nom in cas:
            with self.subTest(nom=nom):
                self.refuse_sans_rien_creer([_membre(nom, b"x")])
        self.assertFalse((self.racine.parent / "evil.txt").exists())

    def test_liens_devices_types(self):
        cas = [
            _membre("lien", type_=tarfile.SYMTYPE, linkname="/etc/passwd"),
            _membre("dur", type_=tarfile.LNKTYPE, linkname="a.txt"),
            _membre("dev", type_=tarfile.CHRTYPE),
            _membre("bloc", type_=tarfile.BLKTYPE),
            _membre("fifo", type_=tarfile.FIFOTYPE),
            _membre("sparse", type_=tarfile.GNUTYPE_SPARSE),
            _membre("contigu", type_=tarfile.CONTTYPE),
        ]
        for membre in cas:
            with self.subTest(nom=membre[0].name):
                self.refuse_sans_rien_creer([membre])

    def test_doublons_et_conflits(self):
        cas = [
            [_membre("a.txt", b"1"), _membre("a.txt", b"2")],
            [_membre("a/", type_=tarfile.DIRTYPE),
             _membre("a/", type_=tarfile.DIRTYPE)],
            [_membre("A.txt", b"1"), _membre("a.txt", b"2")],
            [_membre("A/b.txt", b"1"), _membre("a/c.txt", b"2")],
            [_membre("A/b.txt", b"1"),
             _membre("a/", type_=tarfile.DIRTYPE)],
            [_membre("a", b"1"), _membre("a/b.txt", b"2")],
            [_membre("a/b.txt", b"1"), _membre("a", b"2")],
            [_membre("a/", type_=tarfile.DIRTYPE), _membre("a", b"2")],
            # é NFC contre e + accent combinant (NFD) : même nom sur
            # FS insensible à la normalisation.
            [_membre("caf\u00e9.txt", b"1"),
             _membre("cafe\u0301.txt", b"2")],
        ]
        for membres in cas:
            with self.subTest(noms=[m[0].name for m in membres]):
                self.refuse_sans_rien_creer(membres)

    def test_hors_prefixe(self):
        self.refuse_sans_rien_creer(
            [_membre("catalogue/a.txt", b"x"),
             _membre("autre/b.txt", b"y")],
            code="prefixe", prefixe="catalogue")
        # Préfixe lui-même en fichier : refusé (le préfixe est un dossier).
        self.refuse_sans_rien_creer(
            [_membre("catalogue", b"x")], code="prefixe",
            prefixe="catalogue")

    def test_quotas(self):
        self.refuse_sans_rien_creer(
            [_membre("a.txt", b"x"), _membre("b.txt", b"y")],
            code="quota", limites=Limites(max_membres=1))
        self.refuse_sans_rien_creer(
            [_membre("a.txt", b"12345")],
            code="quota", limites=Limites(max_octets_fichier=4))
        self.refuse_sans_rien_creer(
            [_membre("a.txt", b"123"), _membre("b.txt", b"456")],
            code="quota", limites=Limites(max_octets_total=5))
        self.refuse_sans_rien_creer(
            [_membre("a/b/c.txt", b"x")],
            code="quota", limites=Limites(max_profondeur=2))
        chemin, sha = self.archive([_membre("a.txt", b"x" * 100)])
        destination = self.dest()
        with self.assertRaises(ExtractionRefusee) as ctx:
            extraire_tar_sur(chemin, destination, sha,
                             limites=Limites(max_octets_archive=10))
        self.assertEqual(ctx.exception.code, "quota")
        self.assertFalse(os.path.lexists(destination))


class TestEchecEtSuppression(BaseTmp):
    def test_echec_en_cours_nettoie_destination(self):
        chemin, sha = self.archive([
            _membre("a/b.txt", b"contenu"),
            _membre("a/c.txt", b"autre"),
        ])
        destination = self.dest()
        vrai_fsync = os.fsync
        appels = {"n": 0}

        def fsync_qui_echoue(fd):
            appels["n"] += 1
            if appels["n"] == 1:
                raise OSError("panne simulée")
            return vrai_fsync(fd)

        with mock.patch.object(tar_safe.os, "fsync", fsync_qui_echoue):
            with self.assertRaises(OSError):
                extraire_tar_sur(chemin, destination, sha)
        self.assertFalse(os.path.lexists(destination),
                         "échec en cours : destination non nettoyée")

    def test_suppression_bornee_ne_suit_pas_symlink(self):
        chemin, sha = self.archive([_membre("a/b.txt", b"x")])
        destination = self.dest()
        extraire_tar_sur(chemin, destination, sha)
        dehors = self.racine / "dehors.txt"
        dehors.write_bytes(b"intact")
        os.symlink(dehors, destination / "a" / "lien")
        supprimer_extraction_bornee(destination)
        self.assertFalse(os.path.lexists(destination))
        self.assertEqual(dehors.read_bytes(), b"intact")

    def test_suppression_racine_symlink_refusee(self):
        cible = self.racine / "cible"
        cible.mkdir()
        lien = self.racine / "lien-racine"
        os.symlink(cible, lien)
        with self.assertRaises(ExtractionRefusee):
            supprimer_extraction_bornee(lien)
        self.assertTrue(cible.is_dir())


if __name__ == "__main__":
    unittest.main()
