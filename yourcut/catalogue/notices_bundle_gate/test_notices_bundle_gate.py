"""Tests garde bundle notices — listings 100 % simulés, aucun artefact."""
import unittest

from yourcut.catalogue.notices_bundle_gate import (
    CHANNELS,
    CRAFT_LIBS_NOTICES,
    PINNED_SHA256,
    REQUIRED_PATHS,
    NoticesGateError,
    UnknownChannelError,
    check_listing,
)
from yourcut.catalogue.notices_bundle_gate.fixtures import (
    simulated_listing,
    simulated_observed_sha256,
)


class TestAcceptation(unittest.TestCase):
    def test_constantes(self):
        self.assertEqual(len(CRAFT_LIBS_NOTICES), 9)
        self.assertEqual(len(REQUIRED_PATHS), 13)
        self.assertEqual(len(PINNED_SHA256), 10)  # 9 craft-libs + Apache
        self.assertEqual(len(set(REQUIRED_PATHS)), 13)

    def test_chaque_canal_listing_simule_complet(self):
        for channel in CHANNELS:
            with self.subTest(channel=channel):
                result = check_listing(simulated_listing(channel), channel)
                self.assertEqual(result.found, REQUIRED_PATHS)
                self.assertEqual(result.hashes_checked, 0)

    def test_tarball_sans_dossier_racine_et_point_slash(self):
        listing = ["./share/doc/yourcut/" + p for p in REQUIRED_PATHS]
        result = check_listing(listing, "linux-tarball")
        self.assertEqual(result.prefix, "share/doc/yourcut")

    def test_zip_racine_sans_prefixe(self):
        result = check_listing(list(REQUIRED_PATHS), "zip")
        self.assertEqual(result.prefix, "")

    def test_msi_casse_libre(self):
        listing = [line.upper() for line in simulated_listing("windows-msi")]
        check_listing(listing, "windows-msi")  # ne lève pas

    def test_hashes_observes_conformes(self):
        result = check_listing(
            simulated_listing("linux-tarball"), "linux-tarball",
            observed_sha256=simulated_observed_sha256())
        self.assertEqual(result.hashes_checked, 10)

    def test_license_homonyme_ailleurs_ignoree(self):
        listing = simulated_listing("linux-tarball")
        listing.append("share/doc/autre-paquet/LICENSE")
        check_listing(listing, "linux-tarball")


class TestRefusFailClosed(unittest.TestCase):
    def test_chaque_chemin_requis_manquant_refuse(self):
        for omit in REQUIRED_PATHS:
            with self.subTest(omit=omit):
                with self.assertRaises(NoticesGateError):
                    check_listing(
                        simulated_listing("linux-tarball", omit=omit),
                        "linux-tarball")

    def test_manquant_msi_et_zip(self):
        for channel in ("windows-msi", "zip"):
            with self.subTest(channel=channel):
                with self.assertRaises(NoticesGateError):
                    check_listing(
                        simulated_listing(
                            channel,
                            omit="LICENSES/craft/"
                                 "craft-libs-MIT-filmcraft-52b9746.txt"),
                        channel)

    def test_canal_inconnu(self):
        with self.assertRaises(UnknownChannelError):
            check_listing(simulated_listing("zip"), "snap")

    def test_listing_vide_ou_dossiers_seuls(self):
        for listing in ([], ["share/doc/yourcut/"], ["", "  "]):
            with self.subTest(listing=listing):
                with self.assertRaises(NoticesGateError):
                    check_listing(listing, "linux-tarball")

    def test_entree_non_chaine(self):
        with self.assertRaises(NoticesGateError):
            check_listing([None], "zip")  # type: ignore[list-item]

    def test_apache_duplique_refuse(self):
        listing = simulated_listing("linux-tarball")
        listing.append("autre/LICENSES/Apache-2.0.txt")
        with self.assertRaises(NoticesGateError):
            check_listing(listing, "linux-tarball")

    def test_notice_dupliquee_sous_prefixe_refusee(self):
        listing = simulated_listing("zip")
        listing.append("YourCut/LICENSE")
        with self.assertRaises(NoticesGateError):
            check_listing(listing, "zip")

    def test_notice_craft_libs_perimee_refusee(self):
        listing = simulated_listing("linux-tarball")
        listing.append(
            "yourcut-0.1.0/share/doc/yourcut/LICENSES/craft/"
            "craft-libs-NOTICE-filmcraft-0000000.txt")
        with self.assertRaises(NoticesGateError):
            check_listing(listing, "linux-tarball")

    def test_prefixes_eparpilles_refuses(self):
        listing = simulated_listing("zip")
        listing = [line.replace("YourCut/LICENSES/Apache-2.0.txt",
                                 "Ailleurs/LICENSES/Apache-2.0.txt")
                   for line in listing]
        with self.assertRaises(NoticesGateError):
            check_listing(listing, "zip")

    def test_mauvais_emplacement_canal_refuse(self):
        # Bundle complet mais pas sous share/doc/yourcut : refus tarball.
        listing = ["opt/yourcut/" + p for p in REQUIRED_PATHS]
        with self.assertRaises(NoticesGateError):
            check_listing(listing, "linux-tarball")
        # Le même listing en zip (préfixe libre) est accepté.
        check_listing(listing, "zip")

    def test_casse_exacte_exigee_hors_windows(self):
        listing = [line.replace("LICENSES/craft/craft-libs-MIT-",
                                 "LICENSES/craft/CRAFT-LIBS-MIT-")
                   for line in simulated_listing("linux-tarball")]
        with self.assertRaises(NoticesGateError):
            check_listing(listing, "linux-tarball")

    def test_traversee_refusee(self):
        listing = simulated_listing("zip")
        listing.append("../evil/LICENSE")
        with self.assertRaises(NoticesGateError):
            check_listing(listing, "zip")

    def test_dossier_ne_prouve_pas_un_fichier(self):
        listing = simulated_listing(
            "linux-tarball", omit="LICENSES/Apache-2.0.txt")
        listing.append(
            "yourcut-0.1.0/share/doc/yourcut/LICENSES/Apache-2.0.txt/")
        with self.assertRaises(NoticesGateError):
            check_listing(listing, "linux-tarball")

    def test_hash_divergent_refuse(self):
        observed = simulated_observed_sha256()
        observed["LICENSES/Apache-2.0.txt"] = "0" * 64
        with self.assertRaises(NoticesGateError):
            check_listing(simulated_listing("zip"), "zip",
                          observed_sha256=observed)

    def test_hash_manquant_ou_surnumeraire_refuse(self):
        observed = simulated_observed_sha256()
        del observed["LICENSES/craft/craft-libs-MIT-soundcraft-abe14c9.txt"]
        with self.assertRaises(NoticesGateError):
            check_listing(simulated_listing("zip"), "zip",
                          observed_sha256=observed)
        observed = simulated_observed_sha256()
        observed["LICENSE"] = "a" * 64  # non épinglé : surnuméraire
        with self.assertRaises(NoticesGateError):
            check_listing(simulated_listing("zip"), "zip",
                          observed_sha256=observed)

    def test_hash_mal_forme_refuse(self):
        observed = simulated_observed_sha256()
        observed["LICENSES/Apache-2.0.txt"] = "XYZ"
        with self.assertRaises(NoticesGateError):
            check_listing(simulated_listing("zip"), "zip",
                          observed_sha256=observed)


if __name__ == "__main__":
    unittest.main()
