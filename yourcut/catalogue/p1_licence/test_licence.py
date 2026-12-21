"""Tests purs P1 licence/notices : aucune E/S, aucun réseau, aucun dépôt.

Lancer : python3 -m unittest yourcut.catalogue.p1_licence.test_licence
"""

import unittest

from yourcut.catalogue.p1_licence.licence import (
    CrateEntry, LicenceError, audit_installers, audit_metainfo,
    classify_expression, merge_inventory, parse_cargo_lock,
    parse_cargo_toml_licence, parse_deny_exceptions,
    render_notices_inventory, source_label, summarize,
)

LOCK = """
[[package]]
name = "serde"
version = "1.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"

[[package]]
name = "craft-foo"
version = "0.1.0"
source = "git+https://github.com/storytold/craft-libs?rev=52b9746cbc2f5e2952f63bedda247643cd0614fa#52b9746cbc2f5e2952f63bedda247643cd0614fa"

[[package]]
name = "filmcraft"
version = "0.1.0"
"""

EXC = {"symphonia": {"MPL-2.0"}, "webpki-roots": {"MPL-2.0",
                                                   "CDLA-Permissive-2.0"}}


def entry(name="serde", licence="MIT OR Apache-2.0", texts=("LICENSE-MIT",),
          present=True, source="registry+x"):
    e = CrateEntry(name, "1.0.0", source, {"filmcraft"})
    e.licence, e.notice_files, e.source_present = licence, texts, present
    return e


class TestLockEtFusion(unittest.TestCase):
    def test_parse_lock_ne_prouve_aucune_licence(self):
        entries = parse_cargo_lock(LOCK, "filmcraft")
        self.assertEqual(len(entries), 3)
        self.assertTrue(all(e.licence is None for e in entries))
        self.assertEqual(entries[2].status(), "workspace_local")
        self.assertEqual(entries[0].status(), "source_absente_locale")

    def test_lock_illisible_refuse(self):
        with self.assertRaises(LicenceError):
            parse_cargo_lock("[[package]]\nname = 3\n", "x")
        with self.assertRaises(LicenceError):
            parse_cargo_lock("pas du toml [[", "x")

    def test_fusion_deduplique_et_garde_les_apps(self):
        a = parse_cargo_lock(LOCK, "filmcraft")
        b = parse_cargo_lock(LOCK, "effectcraft")
        merged = merge_inventory([a, b])
        self.assertEqual(len(merged), 3)
        self.assertEqual(merged[0].apps, {"filmcraft", "effectcraft"}
                         if merged[0].name == "craft-foo" else
                         merged[0].apps)
        serde = [e for e in merged if e.name == "serde"][0]
        self.assertEqual(serde.apps, {"filmcraft", "effectcraft"})

    def test_preuve_contradictoire_refusee(self):
        with self.assertRaises(LicenceError) as ctx:
            merge_inventory([[entry()], [entry(licence="GPL-3.0-only")]])
        self.assertEqual(ctx.exception.code, "preuve_contradictoire")

    def test_source_label(self):
        self.assertEqual(source_label(""), "workspace local")
        self.assertEqual(
            source_label("registry+https://github.com/rust-lang/"
                         "crates.io-index"), "crates.io")
        self.assertIn("@52b9746cbc2f", source_label(
            "git+https://github.com/storytold/craft-libs"
            "?rev=52b9746cbc2f5e29#52b9746c"))


class TestCargoTomlEtDeny(unittest.TestCase):
    def test_licence_directe_et_fichier(self):
        info = parse_cargo_toml_licence(
            '[package]\nname="x"\nlicense="MIT"\n')
        self.assertEqual(info["licence"], "MIT")
        info = parse_cargo_toml_licence(
            '[package]\nname="x"\nlicense-file="LICENSE.txt"\n')
        self.assertEqual(info["licence_file"], "LICENSE.txt")

    def test_heritage_workspace_jamais_devine(self):
        text = '[package]\nname="x"\nlicense.workspace=true\n'
        info = parse_cargo_toml_licence(text)
        self.assertIsNone(info["licence"])
        self.assertTrue(info["heritee_non_resolue"])
        info = parse_cargo_toml_licence(
            text, workspace_licence="MIT OR Apache-2.0")
        self.assertEqual(info["licence"], "MIT OR Apache-2.0")

    def test_exceptions_deny_deux_formats(self):
        exc = parse_deny_exceptions(
            '[licenses]\nexceptions=[\n'
            '{crate="symphonia", allow=["MPL-2.0"]},\n'
            '{allow=["MPL-2.0"], name="colored", version="2.2.0"}]\n')
        self.assertEqual(exc, {"symphonia": {"MPL-2.0"},
                               "colored": {"MPL-2.0"}})


class TestClassification(unittest.TestCase):
    def test_permissives_et_legacy_slash(self):
        for expr in ("MIT", "MIT OR Apache-2.0", "MIT/Apache-2.0",
                     "Apache-2.0 WITH LLVM-exception OR MIT",
                     "(MIT OR Apache-2.0) AND Unicode-3.0",
                     "(MIT OR Apache-2.0) AND OFL-1.1 AND "
                     "Ubuntu-font-1.0", "BSD-3-Clause AND MIT"):
            self.assertEqual(classify_expression(expr, "x", EXC),
                             "permissif", expr)

    def test_mpl_exception_nommee_seulement(self):
        self.assertEqual(classify_expression("MPL-2.0", "symphonia", EXC),
                         "exception_nommee")
        self.assertEqual(classify_expression("MPL-2.0", "autre", EXC),
                         "copyleft_impose")
        self.assertEqual(
            classify_expression("CDLA-Permissive-2.0", "webpki-roots",
                                EXC), "permissif")

    def test_alternative_copyleft_a_documenter(self):
        self.assertEqual(classify_expression(
            "MIT OR Apache-2.0 OR LGPL-2.1-or-later", "r-efi", EXC),
            "alternative_copyleft_non_choisie")
        self.assertEqual(classify_expression(
            "Apache-2.0 OR GPL-2.0-only", "self_cell", EXC),
            "alternative_copyleft_non_choisie")
        self.assertEqual(entry(
            "self_cell", "Apache-2.0 OR GPL-2.0-only").status(EXC),
            "choix_permissif_a_documenter")

    def test_copyleft_impose_et_inconnu_fail_closed(self):
        for expr, want in (("GPL-3.0-only", "copyleft_impose"),
                           ("MIT AND GPL-2.0-only", "copyleft_impose"),
                           ("", "inconnu"), ("Licence-Maison", "inconnu"),
                           ("MIT OR", "inconnu"), ("((MIT)", "inconnu")):
            self.assertEqual(classify_expression(expr, "x", EXC), want,
                             expr)


class TestStatutsEtRendu(unittest.TestCase):
    def test_statuts_honnetes(self):
        self.assertEqual(entry().status(EXC), "licence_et_texte_presents")
        self.assertEqual(entry(texts=()).status(EXC),
                         "licence_declaree_sans_texte")
        self.assertEqual(entry(licence=None).status(EXC),
                         "sans_champ_licence")
        self.assertEqual(entry(present=False).status(EXC),
                         "source_absente_locale")
        self.assertEqual(entry("symphonia", "MPL-2.0").status(EXC),
                         "licence_et_texte_presents")

    def test_resume_et_rendu_deterministes(self):
        entries = [entry(), entry("symphonia", "MPL-2.0"),
                   entry("absent", None, (), False),
                   CrateEntry("local", "0.1.0", "", {"filmcraft"})]
        summary = summarize(entries, EXC)
        self.assertEqual(summary["externes_uniques"], 3)
        self.assertEqual(summary["workspace_local"], 1)
        md = render_notices_inventory(entries, EXC, generated="2026-12-21")
        self.assertIn("ne prouve pas", md)
        self.assertIn("| symphonia | 1.0.0 |", md)
        self.assertIn("source_absente_locale", md)
        self.assertEqual(md, render_notices_inventory(
            entries, EXC, generated="2026-12-21"))


BUNDLE_LINES = 'cp LICENSE NOTICE THIRD-PARTY.md "$STAGE/"\n' \
               'cp -R LICENSES "$STAGE/LICENSES"\n'


class TestInstalleurs(unittest.TestCase):
    def test_bundle_avec_action(self):
        scripts = {c: BUNDLE_LINES for c in
                   ("linux_tarball", "flatpak", "macos_dmg")}
        scripts["windows_msi"] = \
            'Copy-Item LICENSE, NOTICE, THIRD-PARTY.md $Stage\n' \
            'Copy-Item -Recurse LICENSES $Stage\n'
        scripts["linux_nfpm"] = \
            "# doc/yourcut/{LICENSE,NOTICE,THIRD-PARTY.md,LICENSES/}\n"
        findings = audit_installers(scripts)
        by_code = {(f.code, f.message.split(":")[0]) for f in findings}
        self.assertIn(("bundle_embarque_par_script", "linux_tarball"),
                      by_code)
        self.assertIn(("contrat_seulement", "linux_nfpm"), by_code)
        self.assertFalse([f for f in findings if f.level == "erreur"])

    def test_commentaire_seul_n_est_pas_une_preuve(self):
        scripts = {"linux_tarball":
                   "# LICENSE NOTICE THIRD-PARTY.md LICENSES\n"}
        findings = audit_installers(scripts)
        codes = {f.code for f in findings}
        self.assertIn("contrat_seulement", codes)
        self.assertIn("canal_absent", codes)   # autres canaux manquants

    def test_bundle_incomplet_erreur(self):
        findings = audit_installers({"flatpak": "install LICENSE /app\n"})
        err = [f for f in findings if f.code == "bundle_incomplet"]
        self.assertEqual(len(err), 1)
        self.assertIn("THIRD-PARTY.md", err[0].message)


METAINFO_OK = """<?xml version="1.0"?>
<component type="desktop-application">
  <id>io.github.deathminecraftyt_a11y.YourCut</id>
  <metadata_license>CC0-1.0</metadata_license>
  <project_license>LicenseRef-YourCut-Permanent-No-Sale AND Apache-2.0</project_license>
  <name>YourCut AI by Quantum</name>
  <summary>Studio de montage alpha piloté par IA</summary>
  <description>
    <p>Version alpha : pas encore de version stable, fonctions incomplètes.</p>
    <p>La vente du logiciel est interdite pour toujours. Aucun filigrane
    dans les vidéos. Based on YourCut AI by Quantum, created by Nlox.</p>
    <p>Base reprise sous MIT ou Apache-2.0 ; polices sous OFL-1.1 ;
    moteurs externes en processus séparés, licences propres.</p>
  </description>
  <releases><release version="0.1.0" type="development"/></releases>
</component>"""


class TestMetainfo(unittest.TestCase):
    def test_honnete_avec_omissions_dites(self):
        findings = audit_metainfo(
            METAINFO_OK,
            "LicenseRef-YourCut-Permanent-No-Sale AND Apache-2.0")
        self.assertFalse([f for f in findings if f.level == "erreur"],
                         findings)
        codes = [f.code for f in findings]
        self.assertEqual(codes.count("expression_resumee"), 3)
        self.assertIn("metadata_cc0", codes)

    def test_deshonnete_detecte(self):
        bad = METAINFO_OK.replace(
            "Studio de montage alpha", "Studio complet et stable") \
            .replace("La vente du logiciel est interdite pour toujours.",
                     "Logiciel open source gratuit.")
        codes = {f.code for f in audit_metainfo(bad)}
        self.assertIn("alpha_non_dit", codes)
        self.assertIn("vente_interdite_non_dite", codes)
        self.assertIn("affirmation_deshonnete", codes)

    def test_vides_et_incoherences(self):
        bad = METAINFO_OK.replace(
            "</component>",
            "<content_rating type=\"oars-1.1\"/></component>") \
            .replace('type="development"', 'type="stable"')
        codes = {f.code for f in audit_metainfo(bad, "MIT")}
        self.assertIn("content_rating_vide", codes)
        self.assertIn("release_non_alpha", codes)
        self.assertIn("project_license_incoherent", codes)

    def test_illisible(self):
        findings = audit_metainfo("<component")
        self.assertEqual(findings[0].code, "metainfo_illisible")


if __name__ == "__main__":
    unittest.main()
