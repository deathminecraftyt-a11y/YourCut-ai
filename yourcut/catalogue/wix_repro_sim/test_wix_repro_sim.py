"""Tests du prototype reproductibilité WiX + SHA256SUMS LF (P1-D/E).

Chaque refus a son test négatif. Les artefacts sont synthétiques
(octets témoins, aucun MSI réel) : ces tests prouvent la logique,
pas WiX ni un installeur Windows.
"""
import hashlib
import unittest

from .repro import (
    build_sha256sums,
    check_build_args,
    check_ui_extension,
    check_wix_version,
    evaluate_repro,
    verify_sha256sums,
)

MSI = "YourCut-0.1.0-x64.msi"
ARTEFACTS = {MSI: b"faux-msi-temoin", "NON-SIGNE.txt": b"non signe\n"}
GOOD_ARGS = ["build", "yourcut.wxs", "-arch", "x64",
             "-ext", "WixToolset.UI.wixext", "-pdbtype", "none",
             "-o", MSI]
GOOD_UI_LIST = "WixToolset.UI.wixext 5.0.2\n"


def codes(issues):
    return [i.code for i in issues]


class TestWixVersion(unittest.TestCase):
    def test_exacte_acceptee(self):
        self.assertEqual(check_wix_version("5.0.2"), [])
        self.assertEqual(check_wix_version("5.0.2\r\n"), [])
        # Métadonnée de build : même version semver.
        self.assertEqual(check_wix_version("5.0.2+abc123"), [])

    def test_preinstallee_differente_refusee(self):
        for raw in ("5.0.1", "5.0.3", "6.0.0", "4.0.5", "5.0.2-beta"):
            with self.subTest(raw=raw):
                self.assertEqual(codes(check_wix_version(raw)),
                                 ["WIX_VERSION_DIFFERENTE"])

    def test_absente_refusee(self):
        for raw in (None, "", "  \n"):
            with self.subTest(raw=raw):
                self.assertEqual(codes(check_wix_version(raw)),
                                 ["WIX_VERSION_ABSENTE"])

    def test_illisible_refusee(self):
        for raw in ("v5.0.2", "5.0", "5.0.2.1", "WiX 5.0.2",
                    "5.0.2\nbanniere", "inconnu"):
            with self.subTest(raw=raw):
                self.assertEqual(codes(check_wix_version(raw)),
                                 ["WIX_VERSION_ILLISIBLE"])


class TestUiExtension(unittest.TestCase):
    def test_formes_acceptees(self):
        for raw in (GOOD_UI_LIST, "WixToolset.UI.wixext/5.0.2",
                    "WixToolset.UI.wixext=5.0.2", "5.0.2",
                    "Autre.Ext 1.2.3\nWixToolset.UI.wixext 5.0.2\n"):
            with self.subTest(raw=raw):
                self.assertEqual(check_ui_extension(raw), [])

    def test_preinstallee_differente_refusee(self):
        # Le trou actuel : le nom seul suffisait au script.
        for raw in ("WixToolset.UI.wixext 5.0.1",
                    "WixToolset.UI.wixext/6.0.0", "5.0.1",
                    "WixToolset.UI.wixext 5.0.2-beta",
                    "WixToolset.UI.wixext 5.0.20"):
            with self.subTest(raw=raw):
                self.assertEqual(codes(check_ui_extension(raw)),
                                 ["UI_EXT_VERSION_DIFFERENTE"])

    def test_absente_refusee(self):
        for raw in (None, "", "Autre.Ext 5.0.2\n",
                    # Ni préfixe ni suffixe d'un autre identifiant.
                    "WixToolset.UI.wixext.Foo 5.0.2",
                    "NotWixToolset.UI.wixext 5.0.2"):
            with self.subTest(raw=raw):
                self.assertEqual(codes(check_ui_extension(raw)),
                                 ["UI_EXT_ABSENTE"])

    def test_nom_sans_version_refuse(self):
        for raw in ("WixToolset.UI.wixext",
                    "WixToolset.UI.wixext\n5.0.2",  # version ligne suivante
                    "WixToolset.UI.wixext 5.0.2.1"):  # 4 composantes
            with self.subTest(raw=raw):
                self.assertEqual(codes(check_ui_extension(raw)),
                                 ["UI_EXT_VERSION_ILLISIBLE"])

    def test_entrees_contradictoires_refusees(self):
        raw = "WixToolset.UI.wixext 5.0.2\nWixToolset.UI.wixext 5.0.1\n"
        self.assertEqual(codes(check_ui_extension(raw)), ["UI_EXT_AMBIGUE"])


class TestBuildArgs(unittest.TestCase):
    def test_pdbtype_none_accepte(self):
        self.assertEqual(check_build_args(GOOD_ARGS), [])
        self.assertEqual(check_build_args(["-pdbtype=none"]), [])
        self.assertEqual(check_build_args(["-pdbtype", "None"]), [])

    def test_absent_refuse(self):
        # Arguments actuels du script : aucun -pdbtype.
        args = ["build", "yourcut.wxs", "-arch", "x64",
                "-ext", "WixToolset.UI.wixext", "-o", MSI]
        self.assertEqual(codes(check_build_args(args)),
                         ["PDBTYPE_NONE_ABSENT"])
        self.assertEqual(codes(check_build_args([])),
                         ["PDBTYPE_NONE_ABSENT"])
        self.assertEqual(codes(check_build_args(["--pdbtype", "none"])),
                         ["PDBTYPE_NONE_ABSENT"])

    def test_valeur_non_none_refusee(self):
        for value in ("full", "embed", "pdbonly", ""):
            with self.subTest(value=value):
                self.assertIn("PDBTYPE_NON_NONE",
                              codes(check_build_args(["-pdbtype", value])))
        self.assertIn("PDBTYPE_NON_NONE",
                      codes(check_build_args(["-pdbtype=full"])))

    def test_none_plus_full_refuse(self):
        args = ["-pdbtype", "none", "-pdbtype", "full"]
        result = codes(check_build_args(args))
        self.assertIn("PDBTYPE_DUPLIQUE", result)
        self.assertIn("PDBTYPE_NON_NONE", result)

    def test_doublon_none_refuse(self):
        args = ["-pdbtype", "none", "-pdbtype=none"]
        self.assertEqual(codes(check_build_args(args)), ["PDBTYPE_DUPLIQUE"])

    def test_valeur_manquante_refusee(self):
        self.assertEqual(codes(check_build_args(["build", "-pdbtype"])),
                         ["PDBTYPE_VALEUR_MANQUANTE"])


class TestBuildSha256sums(unittest.TestCase):
    def test_format_canonique_lf_et_tri(self):
        data = build_sha256sums(ARTEFACTS)
        self.assertNotIn(b"\r", data)
        self.assertTrue(data.endswith(b"\n"))
        lines = data.decode("ascii").splitlines()
        # Tri par point de code : 'N' (78) avant 'Y' (89).
        self.assertTrue(lines[0].endswith("  NON-SIGNE.txt"))
        self.assertTrue(lines[1].endswith(f"  {MSI}"))
        self.assertEqual(
            lines[1].split("  ")[0],
            hashlib.sha256(ARTEFACTS[MSI]).hexdigest())

    def test_vecteur_connu(self):
        data = build_sha256sums({"a.msi": b"abc"})
        self.assertEqual(
            data,
            b"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
            b"  a.msi\n")

    def test_tri_deterministe_quel_que_soit_l_ordre_insertion(self):
        inverse = dict(reversed(list(ARTEFACTS.items())))
        self.assertEqual(build_sha256sums(ARTEFACTS),
                         build_sha256sums(inverse))

    def test_pdb_refuse_a_la_construction(self):
        for name in ("YourCut.wixpdb", "YourCut.PDB"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, "PDB_DANS_ARTEFACTS"):
                    build_sha256sums({**ARTEFACTS, name: b"pdb"})

    def test_construction_refuse_invalides(self):
        cas = [
            ({**ARTEFACTS, "SHA256SUMS": b"x"},
             "SHA256SUMS_AUTO_REFERENCE"),
            ({MSI: b""}, "ARTEFACT_VIDE"),
            ({"NON-SIGNE.txt": b"x"}, "MSI_ABSENT"),
            ({MSI: b"x", "Autre.msi": b"y"}, "MSI_MULTIPLE"),
            ({"sous/dossier.msi": b"x"}, "NOM_ARTEFACT_INVALIDE"),
            ({"nom avec espace.msi": b"x"}, "NOM_ARTEFACT_INVALIDE"),
            ({"-cache.msi": b"x"}, "NOM_ARTEFACT_INVALIDE"),
            ({MSI: b"x", MSI.lower(): b"y"}, "ARTEFACT_DOUBLON_CASSE"),
        ]
        for artefacts, code in cas:
            with self.subTest(code=code):
                with self.assertRaisesRegex(ValueError, code):
                    build_sha256sums(artefacts)


class TestVerifySha256sums(unittest.TestCase):
    def setUp(self):
        self.good = build_sha256sums(ARTEFACTS)

    def verify(self, data, artefacts=ARTEFACTS):
        return verify_sha256sums(data, artefacts)

    def test_relecture_valide(self):
        result = self.verify(self.good)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(result.sha256sums_expected, self.good)

    def test_avec_sums_dans_artefacts_identique(self):
        result = self.verify(self.good, {**ARTEFACTS, "SHA256SUMS": self.good})
        self.assertTrue(result.ok, result.errors)

    def test_crlf_refuse(self):
        # Écriture Set-Content pwsh : le défaut P1-E.
        result = self.verify(self.good.replace(b"\n", b"\r\n"))
        self.assertEqual(result.codes(), ("SHA256SUMS_CRLF",))
        result = self.verify(self.good.replace(b"\n", b"\r", 1))
        self.assertIn("SHA256SUMS_CRLF", result.codes())

    def test_bom_vide_non_ascii_sans_lf_final_refuses(self):
        self.assertEqual(self.verify(b"\xef\xbb\xbf" + self.good).codes(),
                         ("SHA256SUMS_BOM",))
        self.assertIn("SHA256SUMS_VIDE", self.verify(b"").codes())
        self.assertEqual(self.verify(self.good + "é\n".encode()).codes(),
                         ("SHA256SUMS_NON_ASCII",))
        self.assertEqual(self.verify(self.good.rstrip(b"\n")).codes(),
                         ("SHA256SUMS_SANS_LF_FINAL",))

    def test_ligne_vide_refusee(self):
        self.assertIn("SHA256SUMS_LIGNE_VIDE",
                      self.verify(self.good + b"\n").codes())
        self.assertIn("SHA256SUMS_LIGNE_VIDE",
                      self.verify(b"\n" + self.good).codes())

    def test_format_ligne_strict(self):
        digest = hashlib.sha256(ARTEFACTS[MSI]).hexdigest()
        variantes = [
            f"{digest} {MSI}\n",          # un seul espace
            f"{digest}\t{MSI}\n",         # tabulation
            f"{digest} *{MSI}\n",         # marqueur binaire GNU
            f"{digest.upper()}  {MSI}\n",  # majuscules non canoniques
            f"{digest[:63]}  {MSI}\n",    # hash tronqué
            f"{digest}  {MSI} \n",        # espace final
            f"{digest}  {MSI}",           # (sans LF : autre code)
        ]
        for ligne in variantes[:-1]:
            with self.subTest(ligne=ligne):
                self.assertIn("SHA256SUMS_FORMAT_LIGNE",
                              self.verify(ligne.encode()).codes())

    def test_hash_divergent_relecture(self):
        # Artefact modifié après écriture : la relecture l'attrape,
        # là où re-hacher sans relire ne voyait rien.
        tampered = {**ARTEFACTS, MSI: b"faux-msi-modifie"}
        self.assertEqual(self.verify(self.good, tampered).codes(),
                         ("HASH_DIVERGENT",))
        # Hash falsifié dans le fichier relu.
        ligne = self.good.decode().splitlines()
        faux = ("0" if ligne[1][0] != "0" else "1") + ligne[1][1:]
        data = ("\n".join([ligne[0], faux]) + "\n").encode()
        self.assertEqual(self.verify(data).codes(), ("HASH_DIVERGENT",))

    def test_couverture_totale_exigee(self):
        # NON-SIGNE.txt non hashé : le trou de couverture actuel.
        seulement_msi = build_sha256sums({MSI: ARTEFACTS[MSI]})
        self.assertEqual(self.verify(seulement_msi).codes(),
                         ("COUVERTURE_SHA_MANQUANTE",))
        # Artefact surprise non listé.
        extra = {**ARTEFACTS, "notes.txt": b"surprise"}
        self.assertIn("COUVERTURE_SHA_MANQUANTE",
                      self.verify(self.good, extra).codes())

    def test_liste_absent_refuse(self):
        data = build_sha256sums({**ARTEFACTS, "Fantome.txt": b"x"})
        # Retirer Fantome des artefacts, garder sa ligne (tri respecté :
        # Fantome < NON-SIGNE < YourCut).
        self.assertEqual(self.verify(data).codes(),
                         ("ARTEFACT_LISTE_ABSENT",))

    def test_pdb_refuse_meme_couvert(self):
        artefacts = {**ARTEFACTS, "YourCut.wixpdb": b"pdb"}
        digest = hashlib.sha256(b"pdb").hexdigest()
        lignes = self.good.decode().splitlines()
        lignes.append(f"{digest}  YourCut.wixpdb")
        data = ("\n".join(sorted(lignes, key=lambda l: l.split("  ")[1]))
                + "\n").encode()
        self.assertEqual(self.verify(data, artefacts).codes(),
                         ("PDB_DANS_ARTEFACTS",))

    def test_tri_non_deterministe_refuse(self):
        lignes = self.good.decode().splitlines()
        data = ("\n".join(reversed(lignes)) + "\n").encode()
        self.assertEqual(self.verify(data).codes(),
                         ("SHA256SUMS_TRI_NON_DETERMINISTE",))

    def test_doublons_refuses(self):
        ligne = self.good.decode().splitlines()[0]
        data = (ligne + "\n" + self.good.decode()).encode()
        self.assertIn("SHA256SUMS_DOUBLON", self.verify(data).codes())
        # Même nom à la casse près.
        digest = hashlib.sha256(b"x").hexdigest()
        data = self.good + f"{digest}  non-signe.txt\n".encode()
        self.assertIn("SHA256SUMS_DOUBLON_CASSE", self.verify(data).codes())

    def test_auto_reference_refusee(self):
        digest = hashlib.sha256(self.good).hexdigest()
        data = f"{digest}  SHA256SUMS\n".encode() + self.good
        self.assertIn("SHA256SUMS_AUTO_REFERENCE",
                      self.verify(data).codes())

    def test_sums_artefact_divergent_refuse(self):
        autre = build_sha256sums({MSI: b"autre", "NON-SIGNE.txt": b"y"})
        result = self.verify(self.good, {**ARTEFACTS, "SHA256SUMS": autre})
        self.assertEqual(result.codes(), ("SHA256SUMS_DIVERGENT",))

    def test_artefacts_invalides_refuses_a_la_relecture(self):
        cas = [
            ({MSI: b"", "NON-SIGNE.txt": b"x"}, "ARTEFACT_VIDE"),
            ({"NON-SIGNE.txt": b"x"}, "MSI_ABSENT"),
            ({MSI: b"x", "Autre.msi": b"y"}, "MSI_MULTIPLE"),
            ({MSI: b"x", MSI.lower(): b"y"}, "ARTEFACT_DOUBLON_CASSE"),
            ({"nom espace.msi": b"x"}, "NOM_ARTEFACT_INVALIDE"),
        ]
        for artefacts, code in cas:
            with self.subTest(code=code):
                self.assertIn(code, self.verify(self.good, artefacts).codes())

    def test_type_non_octets(self):
        with self.assertRaises(TypeError):
            verify_sha256sums(self.good.decode(), ARTEFACTS)


class TestEvaluateRepro(unittest.TestCase):
    def evaluate(self, **overrides):
        kwargs = dict(wix_version_raw="5.0.2", ui_extension_raw=GOOD_UI_LIST,
                      build_args=GOOD_ARGS, artefacts=ARTEFACTS,
                      sha256sums_bytes=build_sha256sums(ARTEFACTS))
        kwargs.update(overrides)
        return evaluate_repro(**kwargs)

    def test_chaine_complete_valide(self):
        result = self.evaluate()
        self.assertTrue(result.ok, result.errors)

    def test_etat_actuel_du_script_refuse(self):
        # Reproduit l'état audité : wix préinstallé autre version accepté,
        # extension au nom seul, pas de -pdbtype, SHA256SUMS CRLF ne
        # couvrant que le MSI. Tous les refus en une passe, ordre stable.
        seulement_msi = build_sha256sums({MSI: ARTEFACTS[MSI]})
        result = self.evaluate(
            wix_version_raw="6.0.0",
            ui_extension_raw="WixToolset.UI.wixext",
            build_args=["build", "yourcut.wxs", "-o", MSI],
            sha256sums_bytes=seulement_msi.replace(b"\n", b"\r\n"))
        self.assertFalse(result.ok)
        self.assertEqual(result.codes(), (
            "WIX_VERSION_DIFFERENTE",
            "UI_EXT_VERSION_ILLISIBLE",
            "PDBTYPE_NONE_ABSENT",
            "SHA256SUMS_CRLF",
        ))

    def test_aller_retour_ecriture_relecture(self):
        # Écrire (build), relire les octets, vérifier : puis un octet
        # d'artefact change entre écriture et relecture -> refus.
        data = build_sha256sums(ARTEFACTS)
        self.assertTrue(self.evaluate(sha256sums_bytes=data).ok)
        modifies = {**ARTEFACTS, "NON-SIGNE.txt": b"modifie\n"}
        result = self.evaluate(artefacts=modifies, sha256sums_bytes=data)
        self.assertEqual(result.codes(), ("HASH_DIVERGENT",))


if __name__ == "__main__":
    unittest.main()
