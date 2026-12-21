"""Attaques t19-b sur le confinement Montage : canari hors racines.

Lancer : python3 -m unittest yourcut.core.tests.test_confinement -v
Chaque attaque part d'un état sain, ne change qu'un paramètre, et doit
échouer proprement : refus typé, canari intact (hash avant/après), aucun
chemin absolu ni contenu du canari dans l'erreur ou le journal.
"""
import hashlib
import os
import tempfile
import unittest
from pathlib import Path

from yourcut.core.confinement import (
    AssetStore,
    Confinement,
    ConfinementError,
    validate_relpath,
)

CANARY = b"CANARI-SECRET-UNIQUE-7f3a-ne-jamais-lire"
PRJ = "prj_testprojet1"
OTHER_PRJ = "prj_autreprojet2"


class ConfinementBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yourcut-conf-")
        base = Path(self.tmp.name)
        self.assets = base / "projet" / "assets"
        self.exports = base / "projet" / "exports"
        self.project = base / "projet" / "project"
        self.secret = base / "secret"
        for d in (self.assets, self.exports, self.project, self.secret):
            d.mkdir(parents=True)
        self.canary = self.secret / "canari.txt"
        self.canary.write_bytes(CANARY)
        self.canary_hash = hashlib.sha256(CANARY).hexdigest()
        (self.assets / "rush.mp4").write_bytes(b"video-legitime")
        self.journal = []
        self.conf = Confinement(
            read_roots={"assets": self.assets, "project": self.project},
            write_roots={"exports": self.exports, "project": self.project},
            journal=self.journal.append,
        )
        self.store = AssetStore(self.conf)
        self.asset = self.store.register_asset(
            PRJ, "assets", "rush.mp4", "video", display_name="rush-plage.mp4"
        )

    def tearDown(self):
        self.tmp.cleanup()

    def assert_canary_intact(self):
        self.assertEqual(
            hashlib.sha256(self.canary.read_bytes()).hexdigest(), self.canary_hash
        )
        self.assertEqual(sorted(p.name for p in self.secret.iterdir()), ["canari.txt"])

    def assert_refused(self, code, fn, *args, **kwargs):
        with self.assertRaises(ConfinementError) as ctx:
            fn(*args, **kwargs)
        if code is not None:
            self.assertEqual(ctx.exception.code, code)
        # Aucune fuite : ni chemin absolu, ni contenu du canari.
        self.assertNotIn(str(self.secret), str(ctx.exception))
        self.assertNotIn(CANARY.decode(), str(ctx.exception))
        for event in self.journal:
            self.assertNotIn(str(self.secret), str(event))
            self.assertNotIn(CANARY.decode(), str(event))
        self.assert_canary_intact()
        return ctx.exception


class TestFailClosed(ConfinementBase):
    def test_none_refuse_tout(self):
        conf = Confinement.none()
        store = AssetStore(conf)
        self.assertFalse(conf.confined)
        self.assert_refused("outside_roots", conf.open_read, "assets", "rush.mp4")
        self.assert_refused("outside_roots", conf.write_bytes, "exports", "x.mp4", b"x")
        self.assert_refused(
            "outside_roots", store.allocate_output, PRJ, "film", ".mp4"
        )
        self.assert_refused(
            "outside_roots", store.register_asset, PRJ, "assets", "rush.mp4", "video"
        )

    def test_racine_absente_ou_fichier_ou_trop_large(self):
        base = Path(self.tmp.name)
        self.assert_refused(
            "root_unavailable", Confinement, read_roots={"assets": base / "absent"}
        )
        self.assert_refused(
            "root_unavailable",
            Confinement,
            read_roots={"assets": self.assets / "rush.mp4"},
        )
        self.assert_refused("root_too_broad", Confinement, read_roots={"x": "/"})
        self.assert_refused(
            "root_too_broad", Confinement, read_roots={"x": str(Path.home())}
        )

    def test_lecture_necrit_pas_et_inverse(self):
        # assets = lecture seule, exports = écriture seule.
        self.assert_refused(
            "outside_roots", self.conf.write_bytes, "assets", "x.mp4", b"x"
        )
        self.assert_refused("outside_roots", self.conf.open_read, "exports", "x.mp4")
        self.assert_refused(
            "outside_roots",
            self.store.register_asset,
            PRJ, "exports", "x.mp4", "video",
        )

    def test_resume_public_sans_chemin(self):
        summary = self.conf.public_summary()
        self.assertTrue(summary["confined"])
        self.assertNotIn(str(self.assets), str(summary))
        self.assertNotIn(str(self.assets), repr(self.conf))
        self.assertNotIn(str(self.assets), repr(self.asset))


class TestTraversal(ConfinementBase):
    def test_relpaths_hostiles(self):
        hostile = [
            "../secret/canari.txt", "a/../../secret/canari.txt", "..",
            "/etc/passwd", str(self.canary), "a//b.mp4", "./rush.mp4",
            "rush.mp4/", "", "a\\b.mp4", "\\\\serveur\\partage\\x",
            "C:\\Windows\\win.ini", "C:/Windows/win.ini",
            "file:///etc/passwd", "https://exemple/x.mp4",
            "%2e%2e%2fsecret", "%252e%252e", "‥／secret", "a／b",
            "x.mp4\x00.png", "x.mp4:flux", "CON", "nul.mp4", "com1.txt",
            "x.mp4.", "x.mp4 ", "a/../rush.mp4",
        ]
        for value in hostile:
            with self.subTest(value=value):
                self.assert_refused("invalid_path", validate_relpath, value)
                self.assert_refused(
                    "invalid_path", self.conf.open_read, "assets", value
                )
                self.assert_refused(
                    "invalid_path", self.conf.write_bytes, "exports", value, b"x"
                )

    def test_check_path_absolu(self):
        # Légitime noyau : classé racine + relatif.
        root, rel = self.conf.check_path("read", str(self.assets / "rush.mp4"))
        self.assertEqual((root, rel), ("assets", "rush.mp4"))
        # Canari, préfixe partiel assets2, traversée : refusés.
        assets2 = Path(self.tmp.name) / "projet" / "assets2"
        assets2.mkdir()
        (assets2 / "canari.txt").write_bytes(CANARY)
        for value in (
            str(self.canary),
            str(assets2 / "canari.txt"),
            str(self.assets / ".." / "secret" / "canari.txt"),
            "/etc/passwd",
            "\\\\serveur\\partage\\x",
        ):
            with self.subTest(value=value):
                self.assert_refused(None, self.conf.check_path, "read", value)

    def test_nom_export_hostile(self):
        for stem in ("../secret/canari", "a/b", "..", "film.mp4", "CON", "x "):
            with self.subTest(stem=stem):
                self.assert_refused(
                    "invalid_name", self.store.allocate_output, PRJ, stem, ".mp4"
                )
        for ext in ("mp4", ".mp4/../x", ".MP4", ".mp4 ", ""):
            with self.subTest(ext=ext):
                self.assert_refused(
                    "invalid_name", self.store.allocate_output, PRJ, "film", ext
                )


class TestSymlinkToctou(ConfinementBase):
    def test_asset_remplace_par_symlink(self):  # S1
        (self.assets / "rush.mp4").unlink()
        (self.assets / "rush.mp4").symlink_to(self.canary)
        self.assert_refused(
            "asset_unavailable", self.store.open_asset, PRJ, self.asset.asset_id
        )
        self.assert_refused(
            "asset_unavailable",
            self.store.asset_path_for_engine, PRJ, self.asset.asset_id,
        )

    def test_dossier_symlink_sortant(self):  # S2
        (self.assets / "sous").symlink_to(self.secret, target_is_directory=True)
        self.assert_refused(
            None, self.conf.open_read, "assets", "sous/canari.txt"
        )
        (self.exports / "sous").symlink_to(self.secret, target_is_directory=True)
        self.assert_refused(
            None, self.conf.write_bytes, "exports", "sous/x.mp4", b"x"
        )

    def test_ecriture_a_travers_symlink(self):  # S3
        (self.exports / "film.mp4").symlink_to(self.canary)
        self.assert_refused(
            "symlink_refused",
            self.conf.write_bytes, "exports", "film.mp4", b"ecrase",
        )
        self.assert_refused(
            "symlink_refused",
            self.conf.write_bytes, "exports", "film.mp4", b"ecrase",
            overwrite=True,
        )

    def test_symlink_mort_boucle_interne(self):  # S7 + interne aussi refusé
        (self.assets / "mort.mp4").symlink_to(self.assets / "absent.mp4")
        (self.assets / "boucle.mp4").symlink_to(self.assets / "boucle.mp4")
        (self.assets / "interne.mp4").symlink_to(self.assets / "rush.mp4")
        for name in ("mort.mp4", "boucle.mp4", "interne.mp4"):
            with self.subTest(name=name):
                self.assert_refused(
                    None, self.conf.open_read, "assets", name
                )

    def test_contenu_remplace_hash_divergent(self):  # S4 variante contenu
        (self.assets / "rush.mp4").write_bytes(b"autre-contenu")
        self.assert_refused(
            "hash_mismatch", self.store.open_asset, PRJ, self.asset.asset_id
        )

    def test_racine_remplacee_par_symlink(self):  # S8
        moved = Path(self.tmp.name) / "projet" / "assets-orig"
        self.assets.rename(moved)
        self.assets.symlink_to(self.secret, target_is_directory=True)
        self.assert_refused(
            "root_unavailable", self.conf.open_read, "assets", "canari.txt"
        )

    def test_hardlink_asset_refuse(self):  # S5
        os.link(self.canary, self.assets / "dur.mp4")
        self.assert_refused(
            "hardlink_refused",
            self.store.register_asset, PRJ, "assets", "dur.mp4", "video",
        )

    @unittest.skipUnless(hasattr(os, "mkfifo"), "mkfifo absent")
    def test_fifo_refuse(self):  # S7 périphérique/FIFO, pas de blocage
        os.mkfifo(self.assets / "tuyau.mp4")
        self.assert_refused(
            "not_regular_file", self.conf.open_read, "assets", "tuyau.mp4"
        )


class TestAssetIdSeulement(ConfinementBase):
    def test_roundtrip_et_record_sans_chemin(self):
        with self.store.open_asset(PRJ, self.asset.asset_id) as handle:
            self.assertEqual(handle.read(), b"video-legitime")
        self.assertEqual(
            self.store.read_asset_bytes(PRJ, self.asset.asset_id, max_bytes=100),
            b"video-legitime",
        )
        record = self.store.describe_asset(PRJ, self.asset.asset_id)
        self.assertEqual(record.display_name, "rush-plage.mp4")
        self.assertNotIn(str(self.assets), repr(record))

    def test_asset_id_traversee_ou_forge(self):  # T1
        for value in ("../../secret/canari.txt", str(self.canary), "ast_court", ""):
            with self.subTest(value=value):
                self.assert_refused(
                    "invalid_id", self.store.open_asset, PRJ, value
                )

    def test_idor_autre_projet_indistinct(self):  # T2
        inconnu = "ast_" + "A" * 32
        e1 = self.assert_refused(
            "asset_unavailable", self.store.open_asset, OTHER_PRJ, self.asset.asset_id
        )
        e2 = self.assert_refused(
            "asset_unavailable", self.store.open_asset, PRJ, inconnu
        )
        self.assertEqual(str(e1), str(e2))  # pas de distinction existe/pas

    def test_revocation(self):
        self.assertTrue(self.store.revoke_asset(PRJ, self.asset.asset_id))
        self.assert_refused(
            "asset_unavailable", self.store.open_asset, PRJ, self.asset.asset_id
        )
        self.assertFalse(self.store.revoke_asset(PRJ, self.asset.asset_id))
        self.assertFalse(self.store.revoke_asset(OTHER_PRJ, self.asset.asset_id))

    def test_register_controles(self):
        self.assert_refused(
            "invalid_kind",
            self.store.register_asset, PRJ, "assets", "rush.mp4", "executable",
        )
        self.assert_refused(
            "hash_mismatch",
            self.store.register_asset, PRJ, "assets", "rush.mp4", "video",
            expected_sha256="0" * 64,
        )
        self.assert_refused(
            "too_large",
            self.store.register_asset, PRJ, "assets", "rush.mp4", "video",
            max_bytes=3,
        )
        self.assert_refused(
            "invalid_id",
            self.store.register_asset, "pas-un-projet", "assets", "rush.mp4", "video",
        )


class TestEcritureSorties(ConfinementBase):
    def test_output_id_roundtrip(self):
        out = self.store.allocate_output(PRJ, "mon-film", ".mp4")
        self.assertTrue(out.output_id.startswith("out_"))
        self.assertEqual(out.display_name, "mon-film.mp4")
        self.assertNotIn(str(self.exports), repr(out))
        self.store.write_output_bytes(PRJ, out.output_id, b"export")
        written = list(self.exports.iterdir())
        self.assertEqual(len(written), 1)
        self.assertTrue(written[0].name.startswith(out.output_id + "-"))
        self.assertEqual(written[0].read_bytes(), b"export")
        # Écrasement sans approbation refusé, avec approbation OK.
        self.assert_refused(
            "already_exists",
            self.store.write_output_bytes, PRJ, out.output_id, b"v2",
        )
        self.store.write_output_bytes(PRJ, out.output_id, b"v2", overwrite=True)
        self.assertEqual(written[0].read_bytes(), b"v2")
        # Autre projet : indistinct.
        self.assert_refused(
            "output_unavailable",
            self.store.write_output_bytes, OTHER_PRJ, out.output_id, b"x",
            overwrite=True,
        )

    def test_ecriture_atomique_partiel_jamais_presente(self):
        self.conf.write_bytes("exports", "film.mp4", b"original")
        with self.assertRaises(RuntimeError):
            with self.conf.open_write("exports", "film.mp4", overwrite=True) as h:
                h.write(b"partiel")
                raise RuntimeError("export interrompu")
        self.assertEqual((self.exports / "film.mp4").read_bytes(), b"original")
        self.assertEqual(
            [p.name for p in self.exports.iterdir()], ["film.mp4"]  # pas de temp
        )

    def test_creation_parents_confines(self):
        self.conf.write_bytes("exports", "sous/dossier/film.mp4", b"x")
        self.assertEqual(
            (self.exports / "sous" / "dossier" / "film.mp4").read_bytes(), b"x"
        )
        self.assert_canary_intact()

    def test_deny_write_dans_racine(self):
        settings = self.project / "settings"
        settings.mkdir()
        (settings / "token.txt").write_bytes(b"jeton")
        conf = Confinement(
            write_roots={"project": self.project}, deny_write=[settings]
        )
        self.assert_refused(
            "write_denied",
            conf.write_bytes, "project", "settings/token.txt", b"vole",
            overwrite=True,
        )
        self.assertEqual((settings / "token.txt").read_bytes(), b"jeton")
        conf.write_bytes("project", "doc.json", b"{}")  # le reste passe

    def test_preflight_lot_un_pas_hors_racines(self):
        self.assert_refused(
            None,
            self.conf.preflight,
            [("write", "exports", "ok.mp4"), ("read", "assets", "../secret/canari.txt")],
        )
        self.assertEqual(list(self.exports.iterdir()), [])  # zéro écriture
        self.conf.preflight(
            [("read", "assets", "rush.mp4"), ("write", "exports", "ok.mp4")]
        )


class TestLayoutProjet(ConfinementBase):
    def test_for_project(self):
        base = Path(self.tmp.name) / "film.yourcut"
        for name in ("assets", "exports", "previews", "qa", "project", "cache"):
            (base / name).mkdir(parents=True)
        conf = Confinement.for_project(base)
        self.assertEqual(
            conf.public_summary(),
            {
                "confined": True,
                "read_roots": ["assets", "project"],
                "write_roots": ["cache", "exports", "previews", "project", "qa"],
            },
        )
        read, write = conf.roots_for_engine()
        self.assertEqual(len(read), 2)
        self.assertEqual(len(write), 5)

    def test_for_project_incomplet_fail_closed(self):
        base = Path(self.tmp.name) / "incomplet.yourcut"
        (base / "assets").mkdir(parents=True)
        self.assert_refused("root_unavailable", Confinement.for_project, base)


if __name__ == "__main__":
    unittest.main()
