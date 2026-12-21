"""Tests du prototype association Windows (logique pure, dry-run).

Aucun MSI, aucun Windows réel, aucun fichier packaging/ touché.
Lancer : python3 -m unittest yourcut.catalogue.windows_assoc_sim.test_windows_assoc_sim
"""
import dataclasses
import unittest
import xml.etree.ElementTree as ET

from .assoc import (
    ARP_ICON_ID,
    SISTER_DECISION,
    UNDECIDED_EXTENSIONS,
    AssocError,
    Scope,
    UndecidedDecisionError,
    build_open_command,
    default_yourcut_spec,
    generate_association,
    generate_collection,
    sister_variant_specs,
    validate_collection,
    validate_open_command,
    validate_wix_fragment,
)

# Reproduction statique du défaut actuel (yourcut.wxs l.32-34, audit §2) :
# ProgId + Extension, aucun Verb, aucune icône ProgId.
CURRENT_DEFECT_FRAGMENT = """<Fragment xmlns="http://wixtoolset.org/schemas/v4/wxs">
  <Icon Id="YourCutIcon.ico" SourceFile="$(var.IconPath)" />
  <ProgId Id="YourCut.Project" Description="Projet YourCut AI by Quantum">
    <Extension Id="yourcut" ContentType="application/x-yourcut-project" />
  </ProgId>
</Fragment>"""


def spec(**overrides):
    return dataclasses.replace(default_yourcut_spec(), **overrides)


class TestGenerationDecided(unittest.TestCase):
    def test_yourcut_per_machine_fragment(self):
        gen = generate_association(default_yourcut_spec(),
                                   scope=Scope.PER_MACHINE)
        self.assertFalse(gen.simulation_only)
        self.assertIn('<ProgId Id="YourCut.Project"', gen.progid_wix)
        self.assertIn('<Extension Id="yourcut" '
                      'ContentType="application/x-yourcut-project" />',
                      gen.progid_wix)
        self.assertIn('<Verb Id="open" Command="Ouvrir" '
                      'TargetFile="YourCutExe" Argument="&quot;%1&quot;" />',
                      gen.progid_wix)
        self.assertIn('Icon="YourCutProjectIcon.ico"', gen.progid_wix)
        self.assertIn('<Icon Id="YourCutProjectIcon.ico" '
                      'SourceFile="$(var.IconPath)" />', gen.icon_wix)
        self.assertNotIn(f'Id="{ARP_ICON_ID}"', gen.icon_wix)
        self.assertEqual(gen.registry_root, r"HKLM\Software\Classes")
        self.assertEqual(
            gen.open_command,
            r'"C:\Program Files\Quantum\YourCut\yourcut-montage.exe" "%1"')

    def test_generated_fragment_roundtrips_through_validator(self):
        gen = generate_association(default_yourcut_spec(),
                                   scope=Scope.PER_USER)
        wrapped = f"<Fragment>{gen.icon_wix}{gen.progid_wix}</Fragment>"
        self.assertEqual(validate_wix_fragment(wrapped), ("YourCut.Project",))
        ET.fromstring(wrapped)  # XML bien formé, échappement correct

    def test_per_user_scope_explicit(self):
        gen = generate_association(default_yourcut_spec(), scope=Scope.PER_USER)
        self.assertEqual(gen.registry_root, r"HKCU\Software\Classes")
        self.assertTrue(all(k.startswith(r"HKCU\Software\Classes")
                            for k in gen.uninstall_keys))

    def test_per_user_or_machine_warns_both_scopes_to_prove(self):
        gen = generate_association(default_yourcut_spec(),
                                   scope=Scope.PER_USER_OR_MACHINE)
        self.assertIn("HKMU", gen.registry_root)
        self.assertTrue(any("P1-F" in w for w in gen.warnings))

    def test_scope_is_mandatory_and_typed(self):
        with self.assertRaises(TypeError):
            generate_association(default_yourcut_spec())  # noqa: scope omis
        with self.assertRaises(AssocError):
            generate_association(default_yourcut_spec(), scope="perMachine")

    def test_uninstall_cleanup_keys_owned_only(self):
        gen = generate_association(default_yourcut_spec(),
                                   scope=Scope.PER_MACHINE)
        self.assertEqual(gen.uninstall_keys, (
            r"HKLM\Software\Classes\.yourcut",
            r"HKLM\Software\Classes\YourCut.Project",
            r"HKLM\Software\Classes\YourCut.Project\DefaultIcon",
            r"HKLM\Software\Classes\YourCut.Project\shell\open\command",
        ))
        self.assertTrue(any("UserChoice" in w for w in gen.warnings))
        self.assertFalse(any("UserChoice" in k for k in gen.uninstall_keys))

    def test_xml_escaping_of_description(self):
        gen = generate_association(
            spec(description='Projet <YourCut> & "Quantum"'),
            scope=Scope.PER_MACHINE)
        wrapped = f"<Fragment>{gen.icon_wix}{gen.progid_wix}</Fragment>"
        self.assertEqual(validate_wix_fragment(wrapped), ("YourCut.Project",))
        self.assertNotIn("<YourCut>", gen.progid_wix)


class TestSisterExtensionsUndecided(unittest.TestCase):
    def test_decision_declared_not_decided_with_options(self):
        self.assertEqual(SISTER_DECISION["status"], "non_tranchée")
        self.assertEqual(SISTER_DECISION["extensions"], UNDECIDED_EXTENSIONS)
        self.assertEqual(len(SISTER_DECISION["options"]), 3)
        self.assertIn("non vérifié", SISTER_DECISION["recommendation"])

    def test_sister_refused_as_decided(self):
        for sister in sister_variant_specs():
            with self.assertRaises(UndecidedDecisionError):
                generate_association(sister, scope=Scope.PER_MACHINE)

    def test_sister_variants_simulation_only(self):
        gens = generate_collection(
            [default_yourcut_spec(), *sister_variant_specs()],
            scope=Scope.PER_MACHINE, simulation_only=True)
        self.assertEqual([g.spec.extension for g in gens],
                         ["yourcut", "yourcut-effets", "yourcut-audio"])
        self.assertTrue(all(g.simulation_only for g in gens))
        self.assertTrue(all("SIMULATION" in g.fragment_wix for g in gens))
        for gen in gens:
            wrapped = f"<Fragment>{gen.icon_wix}{gen.progid_wix}</Fragment>"
            self.assertEqual(validate_wix_fragment(wrapped),
                             (gen.spec.progid,))


class TestFailClosedSpec(unittest.TestCase):
    def assert_refused(self, **overrides):
        with self.assertRaises(AssocError):
            generate_association(spec(**overrides), scope=Scope.PER_MACHINE)

    def test_unquoted_verb_argument_refused(self):
        self.assert_refused(verb_argument="%1")

    def test_star_argument_refused(self):
        self.assert_refused(verb_argument='"%*"')

    def test_extra_argument_refused(self):
        self.assert_refused(verb_argument='"%1" --safe')

    def test_verb_absent_refused(self):
        self.assert_refused(verb_id=None)
        self.assert_refused(verb_id="")

    def test_verb_not_open_refused(self):
        self.assert_refused(verb_id="edit")

    def test_relative_exe_path_refused(self):
        self.assert_refused(exe_path=r"YourCut\yourcut-montage.exe")
        self.assert_refused(exe_path="yourcut-montage.exe")

    def test_exe_path_traversal_and_slash_refused(self):
        self.assert_refused(exe_path=r"C:\Program Files\..\evil.exe")
        self.assert_refused(exe_path="C:/Program Files/YourCut/app.exe")

    def test_exe_not_exe_refused(self):
        self.assert_refused(exe_path=r"C:\Program Files\YourCut\app.bat")

    def test_malformed_extensions_refused(self):
        for ext in ("", ".yourcut", "yourcut.", "your cut", "your/cut",
                    "-yourcut", "yourcut-", "YOURCUT", "*.yourcut", "your_cut"):
            with self.subTest(ext=ext):
                self.assert_refused(extension=ext)

    def test_missing_icon_refused(self):
        self.assert_refused(icon_id="")
        self.assert_refused(icon_source="")

    def test_icon_collision_with_arp_refused(self):
        self.assert_refused(icon_id=ARP_ICON_ID)

    def test_relative_icon_source_refused(self):
        self.assert_refused(icon_source=r"assets\logo\yourcut.ico")
        self.assert_refused(icon_source=r"C:\icons\yourcut.png")

    def test_unc_exe_path_refused(self):
        self.assert_refused(exe_path=r"\\serveur\partage\yourcut-montage.exe")

    def test_malformed_progid_and_content_type_refused(self):
        self.assert_refused(progid="YourCut Project")
        self.assert_refused(progid="YourCut")
        self.assert_refused(content_type="yourcut-project")
        self.assert_refused(description="  ")


class TestFailClosedCollection(unittest.TestCase):
    def test_duplicate_progid_refused_case_insensitive(self):
        dup = spec(extension="yourcut2", icon_id="OtherIcon.ico")
        with self.assertRaises(AssocError):
            validate_collection([default_yourcut_spec(),
                                 dataclasses.replace(dup, progid="yourcut.project")])

    def test_duplicate_extension_refused(self):
        dup = spec(progid="YourCut.Other", icon_id="OtherIcon.ico")
        with self.assertRaises(AssocError):
            validate_collection([default_yourcut_spec(), dup])

    def test_duplicate_icon_refused(self):
        dup = spec(extension="yourcut2", progid="YourCut.Other")
        with self.assertRaises(AssocError):
            validate_collection([default_yourcut_spec(), dup])

    def test_empty_collection_refused(self):
        with self.assertRaises(AssocError):
            validate_collection([])


class TestOpenCommand(unittest.TestCase):
    def test_build_and_validate_roundtrip(self):
        cmd = build_open_command(r"C:\Program Files\Quantum\YourCut\yourcut-montage.exe")
        self.assertEqual(validate_open_command(cmd),
                         r"C:\Program Files\Quantum\YourCut\yourcut-montage.exe")

    def test_unquoted_exe_refused(self):
        with self.assertRaises(AssocError):
            validate_open_command(
                r'C:\Program Files\Quantum\YourCut\yourcut-montage.exe "%1"')

    def test_unquoted_percent1_refused(self):
        with self.assertRaises(AssocError):
            validate_open_command(r'"C:\YourCut\yourcut-montage.exe" %1')

    def test_relative_exe_in_command_refused(self):
        with self.assertRaises(AssocError):
            validate_open_command(r'"yourcut-montage.exe" "%1"')

    def test_star_and_extra_args_refused(self):
        for cmd in (r'"C:\YourCut\app.exe" "%*"',
                    r'"C:\YourCut\app.exe" "%1" extra',
                    r'"C:\YourCut\app.exe"',
                    ""):
            with self.subTest(cmd=cmd):
                with self.assertRaises(AssocError):
                    validate_open_command(cmd)


class TestValidateWixFragment(unittest.TestCase):
    def test_current_defect_reproduced_statically(self):
        # Le fragment actuel (sans Verb ni icône) doit être refusé.
        with self.assertRaises(AssocError):
            validate_wix_fragment(CURRENT_DEFECT_FRAGMENT)

    def test_verb_absent_refused_even_with_icon(self):
        frag = ('<Fragment><Icon Id="P.ico" SourceFile="x" />'
                '<ProgId Id="YourCut.Project" Icon="P.ico">'
                '<Extension Id="yourcut" '
                'ContentType="application/x-yourcut-project" />'
                '</ProgId></Fragment>')
        with self.assertRaisesRegex(AssocError, "Verb absent"):
            validate_wix_fragment(frag)

    def test_unquoted_argument_in_fragment_refused(self):
        gen = generate_association(default_yourcut_spec(),
                                   scope=Scope.PER_MACHINE)
        bad = gen.progid_wix.replace('Argument="&quot;%1&quot;"',
                                     'Argument="%1"')
        with self.assertRaisesRegex(AssocError, "non quoté"):
            validate_wix_fragment(f"<Fragment>{gen.icon_wix}{bad}</Fragment>")

    def test_icon_not_declared_refused(self):
        gen = generate_association(default_yourcut_spec(),
                                   scope=Scope.PER_MACHINE)
        with self.assertRaisesRegex(AssocError, "non déclarée"):
            validate_wix_fragment(f"<Fragment>{gen.progid_wix}</Fragment>")

    def test_duplicate_progid_in_fragment_refused(self):
        gen = generate_association(default_yourcut_spec(),
                                   scope=Scope.PER_MACHINE)
        frag = (f"<Fragment>{gen.icon_wix}{gen.progid_wix}"
                f"{gen.progid_wix}</Fragment>")
        with self.assertRaisesRegex(AssocError, "doublon ProgId"):
            validate_wix_fragment(frag)

    def test_duplicate_extension_and_icon_id_in_fragment_refused(self):
        gen = generate_association(default_yourcut_spec(),
                                   scope=Scope.PER_MACHINE)
        other = generate_association(
            spec(progid="YourCut.Other", icon_id="OtherIcon.ico"),
            scope=Scope.PER_MACHINE)
        frag = (f"<Fragment>{gen.icon_wix}{other.icon_wix}"
                f"{gen.progid_wix}{other.progid_wix}</Fragment>")
        with self.assertRaisesRegex(AssocError, "doublon extension"):
            validate_wix_fragment(frag)
        frag2 = (f"<Fragment>{gen.icon_wix}{gen.icon_wix}"
                 f"{gen.progid_wix}</Fragment>")
        with self.assertRaisesRegex(AssocError, "doublon d'Id Icon"):
            validate_wix_fragment(frag2)

    def test_per_user_program_files_warning(self):
        gen = generate_association(default_yourcut_spec(), scope=Scope.PER_USER)
        self.assertTrue(any("Program Files" in w for w in gen.warnings))

    def test_malformed_xml_and_no_progid_refused(self):
        with self.assertRaises(AssocError):
            validate_wix_fragment("<Fragment><ProgId")
        with self.assertRaises(AssocError):
            validate_wix_fragment("<Fragment />")
        with self.assertRaises(AssocError):
            validate_wix_fragment("")


if __name__ == "__main__":
    unittest.main()
