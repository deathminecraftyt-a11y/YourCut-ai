"""Tests v2 : fixtures synthétiques, dry-run strict, mesure réelle opt-in.

Aucun fichier du vrai catalogue n'est modifié ni importé hors opt-in
(``YOURCUT_CATALOGUE_REEL=1``), comme la v1 et ``ci_gate``.
"""

import hashlib
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from .application import (
    application_refusals,
    build_manifest,
    diff_manifests,
    prepare,
    simulate_importability,
    simulate_rollback,
)

PREFIX = "pkg.catalogue"


class V2Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="normalisation-imports-v2-")
        self.root = Path(self.tmp) / "catalogue"
        self.root.mkdir()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def write(self, relative, content):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def hashes(self):
        return {
            str(p.relative_to(self.root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(self.root.rglob("*"))
            if p.is_file()
        }

    def catalogue_casse(self):
        """Bare + hack sys.path + fallback + __init__ manquants (mini §1.1)."""
        self.write("agent_001/logic.py", "VALUE = 1\n")
        self.write(
            "agent_001/test_logic.py",
            "import sys\n"
            "import unittest\n"
            "sys.path.insert(0, '.')\n"
            "from logic import VALUE\n"
            "\n"
            "class TestLogic(unittest.TestCase):\n"
            "    def test_value(self):\n"
            "        self.assertEqual(VALUE, 1)\n",
        )
        self.write("agent_002/__init__.py", "")
        self.write("agent_002/logic.py", "VALUE = 2\n")
        self.write(
            "agent_002/test_logic.py",
            "import unittest\n"
            "try:\n"
            "    from logic import VALUE\n"
            "except ImportError:\n"
            "    from pkg.catalogue.agent_002.logic import VALUE\n"
            "\n"
            "class TestLogic(unittest.TestCase):\n"
            "    def test_value(self):\n"
            "        self.assertEqual(VALUE, 2)\n",
        )


class TestManifest(V2Fixture):
    def test_manifeste_deterministe_et_diff(self):
        self.catalogue_casse()
        first = build_manifest(self.root)
        second = build_manifest(self.root)
        self.assertEqual(first.tree_hash, second.tree_hash)
        self.assertEqual(diff_manifests(first, second), ())
        self.assertEqual(len(first.entries), 5)

        self.write("agent_001/logic.py", "VALUE = 99\n")
        self.write("agent_003/logic.py", "VALUE = 3\n")
        (self.root / "agent_002/logic.py").unlink()
        diffs = diff_manifests(first, build_manifest(self.root))
        self.assertIn("fichier modifié : agent_001/logic.py", diffs)
        self.assertIn("fichier ajouté : agent_003/logic.py", diffs)
        self.assertIn("fichier supprimé : agent_002/logic.py", diffs)
        self.assertIn("dossier ajouté : agent_003", diffs)

    def test_non_python_hors_manifeste(self):
        self.catalogue_casse()
        before = build_manifest(self.root)
        self.write("agent_001/spec.json", "{}\n")
        self.assertEqual(diff_manifests(before, build_manifest(self.root)), ())

    def test_racine_invalide_leve(self):
        with self.assertRaises(FileNotFoundError):
            build_manifest(self.root / "absent")


class TestPrepareEtRollback(V2Fixture):
    def test_prepare_complet_sans_ecriture(self):
        self.catalogue_casse()
        before = self.hashes()
        prepared = prepare(self.root, prefix=PREFIX)
        self.assertEqual(self.hashes(), before)  # dry-run strict
        self.assertEqual(prepared.plan.bare_imports, 2)
        self.assertEqual(prepared.plan.bare_files, 2)
        self.assertEqual(prepared.plan.count("remove_sys_path"), 1)
        self.assertEqual(prepared.plan.count("remove_fallback"), 1)
        self.assertEqual(set(prepared.plan.missing_init), {".", "agent_001"})
        self.assertTrue(prepared.simulation.clean, prepared.simulation)
        self.assertEqual(prepared.simulation.residual_bare, 0)
        self.assertEqual(prepared.simulation.residual_hacks, 0)
        self.assertEqual(application_refusals(prepared), ())

    def test_rollback_simule_revient_au_manifeste(self):
        self.catalogue_casse()
        prepared = prepare(self.root, prefix=PREFIX)
        rollback = simulate_rollback(prepared)
        self.assertTrue(rollback.clean, rollback.mismatches)
        self.assertEqual(rollback.restored_files, 2)
        self.assertEqual(rollback.deleted_inits, 2)
        kinds = {entry.kind for entry in prepared.rollback}
        self.assertEqual(kinds, {"restore_file", "delete_created"})
        for entry in prepared.rollback:
            if entry.kind == "restore_file":
                original = prepared.manifest.entry(entry.path)
                self.assertEqual(entry.restored_sha256, original.sha256)
                self.assertNotEqual(entry.expected_sha256, entry.restored_sha256)
            else:
                self.assertEqual(entry.restored_sha256, "")
                self.assertIsNone(prepared.manifest.entry(entry.path))


class TestRefusArbreChange(V2Fixture):
    def test_modification_apres_prepare_refusee(self):
        self.catalogue_casse()
        prepared = prepare(self.root, prefix=PREFIX)
        self.assertEqual(application_refusals(prepared), ())
        self.write("agent_001/logic.py", "VALUE = 42\n")
        refusals = application_refusals(prepared)
        self.assertTrue(
            any("arbre changé" in r and "agent_001/logic.py" in r for r in refusals),
            refusals,
        )

    def test_ajout_apres_prepare_refuse(self):
        self.catalogue_casse()
        prepared = prepare(self.root, prefix=PREFIX)
        self.write("agent_009/test_logic.py", "import unittest\n")
        refusals = application_refusals(prepared)
        self.assertTrue(any("fichier ajouté" in r for r in refusals), refusals)


class TestImportabiliteSimulee(V2Fixture):
    def test_arbre_normalise_virtuel_importable_sans_toucher_le_disque(self):
        self.catalogue_casse()
        before = self.hashes()
        prepared = prepare(self.root, prefix=PREFIX)
        result = simulate_importability(self.root, prefix=PREFIX, prepared=prepared)
        self.assertEqual(self.hashes(), before)
        self.assertTrue(result.clean, result)
        self.assertEqual(result.test_modules, 2)
        self.assertEqual(result.imported_ok, 2)
        self.assertEqual(result.test_cases, 2)
        self.assertEqual(result.blocked_missing_init, ())
        self.assertEqual(result.failures, ())

    def test_arbre_brut_non_importable_controle_negatif(self):
        self.catalogue_casse()
        result = simulate_importability(self.root, prefix=PREFIX, prepared=None)
        self.assertFalse(result.clean)
        # Racine + agent_001 sans __init__ : les 2 tests sont bloqués
        # à la découverte, et l'import qualifié échoue.
        self.assertEqual(len(result.blocked_missing_init), 2)
        self.assertEqual(result.imported_ok, 0)
        self.assertEqual(len(result.failures), 2)

    def test_module_utilisant_file_a_l_import(self):
        # Cas réels agent_095 / p1_interface : __file__ lu au niveau module.
        self.write("agent_001/logic.py", "VALUE = 1\n")
        self.write(
            "agent_001/test_logic.py",
            "import pathlib\n"
            "import unittest\n"
            "HERE = pathlib.Path(__file__).parent\n"
            "from logic import VALUE\n"
            "\n"
            "class TestLogic(unittest.TestCase):\n"
            "    def test_value(self):\n"
            "        self.assertEqual(VALUE, 1)\n",
        )
        prepared = prepare(self.root, prefix=PREFIX)
        result = simulate_importability(self.root, prefix=PREFIX, prepared=prepared)
        self.assertTrue(result.clean, result.failures)

    def test_instantane_coherent_malgre_ajout_disque(self):
        # Un fichier ajouté après prepare (zone parallèle) n'entre pas
        # dans l'arbre virtuel : la preuve reste celle du plan, et le
        # gate manifeste refuse l'application.
        self.catalogue_casse()
        prepared = prepare(self.root, prefix=PREFIX)
        self.write("agent_009/test_logic.py", "import unittest\n")
        result = simulate_importability(self.root, prefix=PREFIX, prepared=prepared)
        self.assertTrue(result.clean, result.failures)
        self.assertEqual(result.test_modules, 2)
        self.assertTrue(application_refusals(prepared))

    def test_fichier_modifie_apres_prepare_preuve_sur_instantane(self):
        # La preuve porte sur l'instantané du manifeste (cohérente),
        # mais le gate refuse l'application sur l'arbre modifié.
        self.catalogue_casse()
        prepared = prepare(self.root, prefix=PREFIX)
        self.write("agent_001/logic.py", "VALUE = 42\n")
        result = simulate_importability(self.root, prefix=PREFIX, prepared=prepared)
        self.assertTrue(result.clean, result.failures)
        refusals = application_refusals(prepared)
        self.assertTrue(any("arbre changé" in r for r in refusals), refusals)

    def test_collision_homonyme_resolue_par_nom_qualifie(self):
        # logic.py dans deux dossiers (plan §4) : chaque test doit
        # importer SON module, pas celui du voisin.
        self.catalogue_casse()
        prepared = prepare(self.root, prefix=PREFIX)
        result = simulate_importability(self.root, prefix=PREFIX, prepared=prepared)
        self.assertTrue(result.clean, result.failures)
        texts = prepared.simulation.modified_texts
        self.assertIn("pkg.catalogue.agent_001.logic", texts["agent_001/test_logic.py"])
        self.assertIn("pkg.catalogue.agent_002.logic", texts["agent_002/test_logic.py"])


@unittest.skipUnless(
    os.environ.get("YOURCUT_CATALOGUE_REEL") == "1",
    "mesure réelle opt-in : YOURCUT_CATALOGUE_REEL=1",
)
class TestRealCatalogue(unittest.TestCase):
    def test_catalogue_reel_dry_run_complet(self):
        root = Path(__file__).resolve().parents[1]
        prepared = prepare(root)
        # Normalisation appliquée le 2026-12-21 (audit catalogue) :
        # les 111 imports frères nus des tests sont devenus relatifs,
        # les 74 __init__ manquants et les 5 hacks sys.path des tests
        # ont été corrigés, ainsi que les replis try/except en import
        # nu (fixtures + video_summary_sim). Ce test est désormais une
        # porte : zéro import nu, zéro refus.
        self.assertEqual(prepared.plan.bare_imports, 0)
        self.assertEqual(prepared.plan.bare_files, 0)
        self.assertLessEqual(len(prepared.plan.missing_init), 1)
        self.assertEqual(prepared.plan.refusals, ())
        self.assertTrue(prepared.simulation.clean, prepared.simulation)
        self.assertTrue(simulate_rollback(prepared).clean)
        result = simulate_importability(root, prepared=prepared)
        self.assertTrue(result.clean, result.failures[:5])
        self.assertGreaterEqual(result.test_cases, 1300)


if __name__ == "__main__":
    unittest.main()
