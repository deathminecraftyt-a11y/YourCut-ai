"""Tests du prototype exécuteur sauvegarde tmp (positifs + négatifs).

Lancement depuis la racine du dépôt :
    python3 -m unittest yourcut.catalogue.sauvegarde_executor_sim.test_executor -v
"""

from __future__ import annotations

import hashlib
import io
import tarfile
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from .executor import (
    ArchiveInvalide,
    ArbreChange,
    HorsPerimetre,
    Manifest,
    ManifestEntry,
    SecretDetecte,
    comparer_projection,
    creer_archive,
    geler_manifeste,
    restaurer_projection,
    verifier_archive,
)


class SauvegardeExecutorSimTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.source = self.root / "source"
        (self.source / "sous" / "dossier").mkdir(parents=True)
        (self.source / "a.txt").write_text("alpha\n", encoding="utf-8")
        (self.source / "sous" / "b.bin").write_bytes(bytes(range(256)) * 40)
        (self.source / "sous" / "dossier" / "café.txt").write_text(
            "unicode ✓\n", encoding="utf-8"
        )
        script = self.source / "run.sh"
        script.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
        script.chmod(0o755)
        self.archive = self.root / "sauvegarde.tar"
        self.dest = self.root / "restaure"

    def _gel_et_archive(self):
        manifest = geler_manifeste(self.source)
        result = creer_archive(self.source, manifest, self.archive)
        return manifest, result

    # --- Chemin nominal ------------------------------------------------------

    def test_gel_archive_restauration_projection_exacte(self) -> None:
        manifest, result = self._gel_et_archive()
        self.assertEqual(result.entries, 4)
        self.assertEqual(result.manifest_sha256, manifest.manifest_sha256)
        self.assertEqual(
            result.sha256,
            hashlib.sha256(self.archive.read_bytes()).hexdigest(),
        )
        self.assertEqual(verifier_archive(self.archive, manifest), result.sha256)

        restored = restaurer_projection(
            self.archive,
            manifest,
            self.dest,
            expected_archive_sha256=result.sha256,
        )
        self.assertEqual(restored.entries, 4)
        self.assertEqual(comparer_projection(self.dest, manifest), ())
        self.assertEqual(
            (self.dest / "sous" / "dossier" / "café.txt").read_text(
                encoding="utf-8"
            ),
            "unicode ✓\n",
        )
        self.assertTrue((self.dest / "run.sh").stat().st_mode & 0o100)

    def test_archive_deterministe(self) -> None:
        manifest = geler_manifeste(self.source)
        first = creer_archive(self.source, manifest, self.root / "un.tar")
        second = creer_archive(self.source, manifest, self.root / "deux.tar")
        self.assertEqual(first.sha256, second.sha256)
        self.assertEqual(first.size, second.size)

    def test_arbre_vide(self) -> None:
        empty = self.root / "vide"
        empty.mkdir()
        manifest = geler_manifeste(empty)
        self.assertEqual(manifest.entries, ())
        result = creer_archive(empty, manifest, self.root / "vide.tar")
        restored = restaurer_projection(
            self.root / "vide.tar", manifest, self.root / "vide-restaure"
        )
        self.assertEqual((result.entries, restored.entries), (0, 0))

    def test_manifeste_trie_et_hash_stable(self) -> None:
        one = geler_manifeste(self.source)
        two = geler_manifeste(self.source)
        self.assertEqual(one, two)
        paths = [e.path for e in one.entries]
        self.assertEqual(paths, sorted(paths))

    # --- Refus : arbre changé ------------------------------------------------

    def test_refus_fichier_modifie_apres_gel(self) -> None:
        manifest = geler_manifeste(self.source)
        (self.source / "a.txt").write_text("changé\n", encoding="utf-8")
        with self.assertRaises(ArbreChange):
            creer_archive(self.source, manifest, self.archive)
        self.assertFalse(self.archive.exists())

    def test_refus_fichier_ajoute_apres_gel(self) -> None:
        manifest = geler_manifeste(self.source)
        (self.source / "nouveau.txt").write_text("x", encoding="utf-8")
        with self.assertRaises(ArbreChange):
            creer_archive(self.source, manifest, self.archive)

    def test_refus_fichier_supprime_apres_gel(self) -> None:
        manifest = geler_manifeste(self.source)
        (self.source / "a.txt").unlink()
        with self.assertRaises(ArbreChange):
            creer_archive(self.source, manifest, self.archive)

    def test_refus_bit_executable_change_apres_gel(self) -> None:
        manifest = geler_manifeste(self.source)
        (self.source / "a.txt").chmod(0o755)
        with self.assertRaises(ArbreChange):
            creer_archive(self.source, manifest, self.archive)

    # --- Refus : secrets -----------------------------------------------------

    def test_refus_secret_contenu_cle_privee(self) -> None:
        (self.source / "fuite.txt").write_text(
            "-----BEGIN RSA PRIVATE" + " KEY-----\nabc\n", encoding="utf-8"
        )
        with self.assertRaises(SecretDetecte):
            geler_manifeste(self.source)

    def test_refus_secret_contenu_jetons(self) -> None:
        samples = [
            "AKIA" + "ABCDEFGHIJKLMNOP",
            "ghp_" + "A" * 36,
            "sk-" + "B" * 32,
            "xoxb-" + "1234567890-abcdef",
            'api_key = "' + "C" * 24 + '"',
        ]
        for index, sample in enumerate(samples):
            with self.subTest(sample=index):
                leak = self.source / f"fuite{index}.txt"
                leak.write_text(sample, encoding="utf-8")
                try:
                    with self.assertRaises(SecretDetecte):
                        geler_manifeste(self.source)
                finally:
                    leak.unlink()

    def test_refus_secret_nom_de_fichier(self) -> None:
        for name in (".env", ".env.local", "id_rsa", "cert.pem", "cle.key"):
            with self.subTest(name=name):
                leak = self.source / name
                leak.write_text("contenu anodin", encoding="utf-8")
                try:
                    with self.assertRaises(SecretDetecte):
                        geler_manifeste(self.source)
                finally:
                    leak.unlink()

    # --- Refus : hors périmètre ----------------------------------------------

    def test_refus_source_hors_tmp(self) -> None:
        with self.assertRaises(HorsPerimetre):
            geler_manifeste(Path.home())

    def test_refus_racine_tmp_fournie_hors_tmp(self) -> None:
        with self.assertRaises(HorsPerimetre):
            geler_manifeste(self.source, tmp_root=Path.home())

    def test_refus_archive_hors_tmp(self) -> None:
        manifest = geler_manifeste(self.source)
        with self.assertRaises(HorsPerimetre):
            creer_archive(
                self.source, manifest, Path.home() / "sauvegarde-interdite.tar"
            )

    def test_refus_destination_hors_tmp(self) -> None:
        manifest, _ = self._gel_et_archive()
        with self.assertRaises(HorsPerimetre):
            restaurer_projection(
                self.archive, manifest, Path.home() / "restauration-interdite"
            )

    def test_refus_archive_dans_source(self) -> None:
        manifest = geler_manifeste(self.source)
        with self.assertRaises(HorsPerimetre):
            creer_archive(self.source, manifest, self.source / "dedans.tar")

    def test_refus_ecrasement_archive_existante(self) -> None:
        manifest, _ = self._gel_et_archive()
        with self.assertRaises(HorsPerimetre):
            creer_archive(self.source, manifest, self.archive)

    def test_refus_destination_non_vide(self) -> None:
        manifest, _ = self._gel_et_archive()
        self.dest.mkdir()
        (self.dest / "deja-la.txt").write_text("x", encoding="utf-8")
        with self.assertRaises(HorsPerimetre):
            restaurer_projection(self.archive, manifest, self.dest)

    def test_refus_lien_symbolique_fichier_source(self) -> None:
        (self.source / "lien.txt").symlink_to(self.source / "a.txt")
        with self.assertRaises(HorsPerimetre):
            geler_manifeste(self.source)

    def test_refus_lien_symbolique_dossier_source(self) -> None:
        (self.source / "lien-dossier").symlink_to(
            self.source / "sous", target_is_directory=True
        )
        with self.assertRaises(HorsPerimetre):
            geler_manifeste(self.source)

    def test_refus_source_lien_symbolique(self) -> None:
        link = self.root / "source-lien"
        link.symlink_to(self.source, target_is_directory=True)
        with self.assertRaises(HorsPerimetre):
            geler_manifeste(link)

    # --- Refus : archive / manifeste altérés ---------------------------------

    def _tar_sur_mesure(self, members: list[tuple[str, bytes, bytes]]) -> Path:
        """Construit un tar artisanal : (nom, type, contenu)."""
        path = self.root / "artisanal.tar"
        with tarfile.open(path, "w") as tar:
            for name, member_type, data in members:
                info = tarfile.TarInfo(name=name)
                info.type = member_type
                info.size = len(data) if member_type == tarfile.REGTYPE else 0
                info.mtime = 0
                if member_type == tarfile.SYMTYPE:
                    info.linkname = data.decode()
                    tar.addfile(info)
                else:
                    tar.addfile(info, io.BytesIO(data))
        return path

    def _manifest_simple(self) -> Manifest:
        data = b"alpha\n"
        entry = ManifestEntry(
            path="a.txt",
            size=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
        )
        from .executor import _canonical_manifest_sha256

        return Manifest(
            entries=(entry,),
            manifest_sha256=_canonical_manifest_sha256((entry,)),
        )

    def test_refus_membre_traversal(self) -> None:
        manifest = self._manifest_simple()
        evil = self._tar_sur_mesure(
            [("../evil.txt", tarfile.REGTYPE, b"alpha\n")]
        )
        with self.assertRaises(ArchiveInvalide):
            verifier_archive(evil, manifest)
        with self.assertRaises(ArchiveInvalide):
            restaurer_projection(evil, manifest, self.dest)
        self.assertFalse((self.root / "evil.txt").exists())

    def test_refus_membre_absolu(self) -> None:
        manifest = self._manifest_simple()
        evil = self._tar_sur_mesure(
            [("/tmp/evil.txt", tarfile.REGTYPE, b"alpha\n")]
        )
        with self.assertRaises(ArchiveInvalide):
            verifier_archive(evil, manifest)

    def test_refus_membre_lien_symbolique(self) -> None:
        manifest = self._manifest_simple()
        evil = self._tar_sur_mesure(
            [("a.txt", tarfile.SYMTYPE, b"/etc/passwd")]
        )
        with self.assertRaises(ArchiveInvalide):
            verifier_archive(evil, manifest)

    def test_refus_membre_surnumeraire(self) -> None:
        manifest = self._manifest_simple()
        evil = self._tar_sur_mesure(
            [
                ("a.txt", tarfile.REGTYPE, b"alpha\n"),
                ("extra.txt", tarfile.REGTYPE, b"x"),
            ]
        )
        with self.assertRaises(ArchiveInvalide):
            verifier_archive(evil, manifest)

    def test_refus_membre_duplique(self) -> None:
        manifest = self._manifest_simple()
        evil = self._tar_sur_mesure(
            [
                ("a.txt", tarfile.REGTYPE, b"alpha\n"),
                ("a.txt", tarfile.REGTYPE, b"alpha\n"),
            ]
        )
        with self.assertRaises(ArchiveInvalide):
            verifier_archive(evil, manifest)

    def test_refus_contenu_altere_meme_taille(self) -> None:
        manifest = self._manifest_simple()
        evil = self._tar_sur_mesure(
            [("a.txt", tarfile.REGTYPE, b"omega\n")]
        )
        with self.assertRaises(ArchiveInvalide):
            verifier_archive(evil, manifest)

    def test_refus_membre_manquant(self) -> None:
        manifest, _ = self._gel_et_archive()
        partial = self._tar_sur_mesure(
            [("a.txt", tarfile.REGTYPE, b"alpha\n")]
        )
        with self.assertRaises(ArchiveInvalide):
            verifier_archive(partial, manifest)

    def test_refus_hash_archive_attendu_different(self) -> None:
        manifest, _ = self._gel_et_archive()
        with self.assertRaises(ArchiveInvalide):
            restaurer_projection(
                self.archive,
                manifest,
                self.dest,
                expected_archive_sha256="0" * 64,
            )
        self.assertFalse(self.dest.exists())

    def test_refus_manifeste_altere(self) -> None:
        manifest = geler_manifeste(self.source)
        tampered = replace(manifest, manifest_sha256="f" * 64)
        with self.assertRaises(ArchiveInvalide):
            creer_archive(self.source, tampered, self.archive)

    def test_refus_manifeste_chemin_traversal(self) -> None:
        from .executor import _canonical_manifest_sha256

        entry = ManifestEntry(
            path="../evil.txt",
            size=1,
            sha256=hashlib.sha256(b"x").hexdigest(),
        )
        manifest = Manifest(
            entries=(entry,),
            manifest_sha256=_canonical_manifest_sha256((entry,)),
        )
        with self.assertRaises(ArchiveInvalide):
            creer_archive(self.source, manifest, self.archive)

    # --- Projection divergente ------------------------------------------------

    def test_projection_detecte_surnumeraire_manquant_modifie(self) -> None:
        manifest, _ = self._gel_et_archive()
        restaurer_projection(self.archive, manifest, self.dest)
        (self.dest / "extra.txt").write_text("x", encoding="utf-8")
        (self.dest / "a.txt").write_text("autre\n", encoding="utf-8")
        (self.dest / "run.sh").unlink()
        divergences = comparer_projection(self.dest, manifest)
        self.assertIn("surnuméraire:extra.txt", divergences)
        self.assertIn("modifié:a.txt", divergences)
        self.assertIn("manquant:run.sh", divergences)

    def test_refus_membre_lien_dur_et_dossier(self) -> None:
        manifest = self._manifest_simple()
        for member_type in (tarfile.LNKTYPE, tarfile.DIRTYPE):
            with self.subTest(member_type=member_type):
                evil = self._tar_sur_mesure(
                    [("a.txt", member_type, b"a.txt")]
                )
                with self.assertRaises(ArchiveInvalide):
                    verifier_archive(evil, manifest)

    def test_refus_secret_dans_archive_meme_si_manifeste_coherent(self) -> None:
        from .executor import _canonical_manifest_sha256

        data = ("ghp_" + "D" * 36).encode()
        entry = ManifestEntry(
            path="a.txt",
            size=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
        )
        manifest = Manifest(
            entries=(entry,),
            manifest_sha256=_canonical_manifest_sha256((entry,)),
        )
        evil = self._tar_sur_mesure([("a.txt", tarfile.REGTYPE, data)])
        with self.assertRaises(SecretDetecte):
            verifier_archive(evil, manifest)

    def test_refus_source_racine_tmp_elle_meme(self) -> None:
        import tempfile as _tempfile

        with self.assertRaises(HorsPerimetre):
            geler_manifeste(Path(_tempfile.gettempdir()))

    def test_refus_manifeste_composant_secret(self) -> None:
        from .executor import _canonical_manifest_sha256

        entry = ManifestEntry(
            path=".env/x.txt",
            size=1,
            sha256=hashlib.sha256(b"x").hexdigest(),
        )
        manifest = Manifest(
            entries=(entry,),
            manifest_sha256=_canonical_manifest_sha256((entry,)),
        )
        with self.assertRaises(SecretDetecte):
            creer_archive(self.source, manifest, self.archive)

    # --- Aucun upload ----------------------------------------------------------

    def test_aucun_code_reseau_dans_le_prototype(self) -> None:
        source_code = Path(__file__).with_name("executor.py").read_text(
            encoding="utf-8"
        )
        for forbidden in (
            "import socket",
            "import urllib",
            "import requests",
            "import http",
            "extractall",
        ):
            self.assertNotIn(forbidden, source_code)


if __name__ == "__main__":
    unittest.main()
