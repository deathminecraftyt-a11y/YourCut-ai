"""Tests du plan de normalisation : fixtures synthétiques, lecture seule.

Aucun fichier du vrai catalogue n'est importé. La mesure réelle est
opt-in (``YOURCUT_CATALOGUE_REEL=1``), comme ``ci_gate``.
"""

import hashlib
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from .plan import build_plan, simulate

PREFIX = "pkg.catalogue"


class PlanFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="normalisation-imports-")
        self.root = Path(self.tmp) / "catalogue"
        self.root.mkdir()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def write(self, relative, content):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def plan(self):
        return build_plan(self.root, prefix=PREFIX)

    def hashes(self):
        return {
            str(p.relative_to(self.root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(self.root.rglob("*"))
            if p.is_file()
        }


class TestCleanTree(PlanFixture):
    def test_arbre_propre_plan_vide(self):
        self.write("__init__.py", '"""Racine."""\n')
        self.write("agent_001/__init__.py", "")
        self.write("agent_001/logic.py", "VALUE = 1\n")
        self.write(
            "agent_001/test_logic.py",
            "import unittest\n"
            "from pkg.catalogue.agent_001.logic import VALUE\n"
            "from .logic import VALUE as V2\n",
        )
        plan = self.plan()
        self.assertTrue(plan.applicable, plan.refusals)
        self.assertEqual(plan.actions, ())
        self.assertEqual(plan.bare_imports, 0)

    def test_racine_invalide_leve(self):
        with self.assertRaises(FileNotFoundError):
            build_plan(self.root / "absent", prefix=PREFIX)


class TestInitCreation(PlanFixture):
    def test_init_manquants_racine_et_agents(self):
        self.write("agent_001/logic.py", "VALUE = 1\n")
        self.write("agent_002/__init__.py", "# existant, ne pas toucher\n")
        self.write("agent_002/logic.py", "VALUE = 2\n")
        plan = self.plan()
        self.assertTrue(plan.applicable, plan.refusals)
        self.assertEqual(plan.missing_init, (".", "agent_001"))
        creations = {a.path: a for a in plan.actions if a.kind == "create_init"}
        self.assertEqual(set(creations), {"__init__.py", "agent_001/__init__.py"})
        self.assertIn("Catalogue 1320", creations["__init__.py"].after)
        self.assertEqual(creations["agent_001/__init__.py"].after, "")


class TestBareRewrites(PlanFixture):
    def test_formes_bare(self):
        self.write("__init__.py", "")
        self.write("agent_001/__init__.py", "")
        self.write("agent_001/logic.py", "VALUE = 1\n")
        self.write("agent_001/sub/__init__.py", "")
        self.write("agent_001/sub/deep.py", "DEEP = 1\n")
        self.write(
            "agent_001/test_logic.py",
            "import unittest\n"
            "from logic import (\n"
            "    VALUE,\n"
            ")\n"
            "from logic import *\n"
            "from sub.deep import DEEP\n"
            "import logic as lg\n"
            "class T(unittest.TestCase):\n"
            "    def test_x(self):\n"
            "        from logic import VALUE as V\n"
            "        self.assertEqual(V, lg.VALUE)\n",
        )
        plan = self.plan()
        self.assertTrue(plan.applicable, plan.refusals)
        self.assertEqual(plan.bare_imports, 5)
        self.assertEqual(plan.bare_files, 1)
        afters = [a.after for a in plan.actions if a.kind == "rewrite_import"]
        self.assertIn(
            "from pkg.catalogue.agent_001.logic import (\n    VALUE,\n)", afters
        )
        self.assertIn("from pkg.catalogue.agent_001.logic import *", afters)
        self.assertIn("from pkg.catalogue.agent_001.sub.deep import DEEP", afters)
        self.assertIn("from pkg.catalogue.agent_001 import logic as lg", afters)
        self.assertIn(
            "        from pkg.catalogue.agent_001.logic import VALUE as V", afters
        )
        simulation = simulate(plan)
        self.assertTrue(simulation.clean, simulation)

    def test_import_mixte_avec_stdlib(self):
        # Forme réelle agent_025 : import unittest, transform_plan as t
        self.write("__init__.py", "")
        self.write("agent_025/__init__.py", "")
        self.write("agent_025/transform_plan.py", "def flip():\n    return 1\n")
        self.write(
            "agent_025/test_transform_plan.py",
            "import unittest, transform_plan as t\n",
        )
        plan = self.plan()
        self.assertTrue(plan.applicable, plan.refusals)
        (action,) = [a for a in plan.actions if a.kind == "rewrite_import"]
        self.assertEqual(
            action.after,
            "import unittest\nfrom pkg.catalogue.agent_025 import transform_plan as t",
        )

    def test_import_sous_module_sans_alias_refuse(self):
        self.write("__init__.py", "")
        self.write("agent_001/__init__.py", "")
        self.write("agent_001/sub/__init__.py", "")
        self.write("agent_001/test_x.py", "import sub.deep\n")
        plan = self.plan()
        self.assertFalse(plan.applicable)
        self.assertTrue(any("sans alias" in r.reason for r in plan.refusals))


class TestHacksAndFallback(PlanFixture):
    def test_hack_et_elagage_imports_inutiles(self):
        # Forme réelle agent_027/029.
        self.write("__init__.py", "")
        self.write("agent_027/__init__.py", "")
        self.write("agent_027/reframe.py", "VALUE = 1\n")
        self.write(
            "agent_027/test_reframe.py",
            "import unittest, sys, pathlib\n"
            "sys.path.insert(0,str(pathlib.Path(__file__).parent))\n"
            "from reframe import VALUE\n",
        )
        plan = self.plan()
        self.assertTrue(plan.applicable, plan.refusals)
        kinds = [a.kind for a in plan.actions]
        self.assertEqual(kinds.count("remove_sys_path"), 1)
        self.assertEqual(kinds.count("trim_unused_import"), 1)
        self.assertEqual(kinds.count("rewrite_import"), 1)
        trim = next(a for a in plan.actions if a.kind == "trim_unused_import")
        self.assertEqual(trim.after, "import unittest")
        self.assertTrue(simulate(plan).clean)

    def test_import_conserve_si_utilise_ailleurs(self):
        # Forme réelle agent_117 : Path ressert plus bas.
        self.write("__init__.py", "")
        self.write("agent_117/__init__.py", "")
        self.write("agent_117/logic.py", "VALUE = 1\n")
        self.write(
            "agent_117/test_logic.py",
            "import sys, unittest\n"
            "from pathlib import Path\n"
            "sys.path.insert(0, str(Path(__file__).parent))\n"
            "from logic import VALUE\n"
            "DATA = Path(__file__).parent\n"
            "VERSION = sys.version\n",
        )
        plan = self.plan()
        self.assertTrue(plan.applicable, plan.refusals)
        self.assertEqual(plan.count("remove_sys_path"), 1)
        self.assertEqual(plan.count("trim_unused_import"), 0)

    def test_import_cite_en_chaine_non_elague(self):
        # Annotation différée : sys cité en chaîne, élagage refusé par prudence.
        self.write("__init__.py", "")
        self.write("agent_001/__init__.py", "")
        self.write("agent_001/logic.py", "VALUE = 1\n")
        self.write(
            "agent_001/test_logic.py",
            "import sys, unittest\n"
            "sys.path.insert(0, '.')\n"
            "from logic import VALUE\n"
            "ANNOTATION = 'sys.version'\n",
        )
        plan = self.plan()
        self.assertTrue(plan.applicable, plan.refusals)
        self.assertEqual(plan.count("remove_sys_path"), 1)
        self.assertEqual(plan.count("trim_unused_import"), 0)

    def test_hack_imbrique_refuse(self):
        self.write("__init__.py", "")
        self.write("agent_001/__init__.py", "")
        self.write(
            "agent_001/test_x.py",
            "import sys\n"
            "def setup():\n"
            "    sys.path.insert(0, '.')\n",
        )
        plan = self.plan()
        self.assertFalse(plan.applicable)
        self.assertTrue(any("sys.path" in r.reason for r in plan.refusals))

    def test_fallback_equivalent(self):
        # Forme réelle agent_091.
        self.write("__init__.py", "")
        self.write("agent_091/__init__.py", "")
        self.write("agent_091/audio_formats.py", "plan = None\nFORMATS = {}\n")
        self.write(
            "agent_091/test_audio_formats.py",
            "import unittest\n"
            "try:\n"
            "    from audio_formats import plan, FORMATS\n"
            "except ImportError:\n"
            "    from pkg.catalogue.agent_091.audio_formats import plan, FORMATS\n",
        )
        plan = self.plan()
        self.assertTrue(plan.applicable, plan.refusals)
        self.assertEqual(plan.bare_imports, 1)
        (action,) = [a for a in plan.actions if a.kind == "remove_fallback"]
        self.assertEqual(
            action.after,
            "from pkg.catalogue.agent_091.audio_formats import plan, FORMATS",
        )
        self.assertTrue(simulate(plan).clean)

    def test_fallback_non_equivalent_refuse(self):
        self.write("__init__.py", "")
        self.write("agent_091/__init__.py", "")
        self.write("agent_091/audio_formats.py", "plan = None\n")
        self.write(
            "agent_091/test_audio_formats.py",
            "try:\n"
            "    from audio_formats import plan\n"
            "except ImportError:\n"
            "    from pkg.catalogue.agent_091.audio_formats import plan as autre\n",
        )
        plan = self.plan()
        self.assertFalse(plan.applicable)
        self.assertTrue(any("fallback" in r.reason for r in plan.refusals))


class TestCollisions(PlanFixture):
    def test_homonymes_entre_dossiers_benins(self):
        # Plan §4 : export_plan x3 — bénin sous noms qualifiés.
        self.write("__init__.py", "")
        for agent in ("agent_095", "agent_096", "agent_099"):
            self.write(f"{agent}/export_plan.py", "VALUE = 1\n")
            self.write(f"{agent}/test_export_plan.py", "from export_plan import VALUE\n")
        plan = self.plan()
        self.assertTrue(plan.applicable, plan.refusals)
        stems = {c.stem for c in plan.benign_collisions}
        self.assertIn("export_plan", stems)
        self.assertIn("test_export_plan", stems)
        targets = {
            a.after for a in plan.actions if a.kind == "rewrite_import"
        }
        self.assertEqual(len(targets), 3)  # trois cibles qualifiées distinctes

    def test_collision_module_package_refusee(self):
        self.write("__init__.py", "")
        self.write("agent_001/logic.py", "VALUE = 1\n")
        self.write("agent_001/logic/__init__.py", "")
        self.write("agent_001/test_logic.py", "from logic import VALUE\n")
        plan = self.plan()
        self.assertFalse(plan.applicable)
        self.assertTrue(any("module/package" in r.reason for r in plan.refusals))

    def test_masquage_stdlib_refuse(self):
        self.write("__init__.py", "")
        self.write("agent_001/__init__.py", "")
        self.write("agent_001/json.py", "VALUE = 1\n")
        self.write("agent_001/test_x.py", "import json\n")
        plan = self.plan()
        self.assertFalse(plan.applicable)
        self.assertTrue(any("stdlib" in r.reason for r in plan.refusals))

    def test_homonyme_sans_frere_refuse(self):
        self.write("__init__.py", "")
        self.write("agent_001/__init__.py", "")
        self.write("agent_001/export_plan.py", "VALUE = 1\n")
        self.write("agent_002/__init__.py", "")
        self.write("agent_002/test_x.py", "from export_plan import VALUE\n")
        plan = self.plan()
        self.assertFalse(plan.applicable)
        self.assertTrue(any("sans frère" in r.reason for r in plan.refusals))

    def test_collision_nom_lie_refusee(self):
        self.write("__init__.py", "")
        self.write("agent_001/__init__.py", "")
        self.write("agent_001/logic.py", "VALUE = 1\n")
        self.write(
            "agent_001/test_logic.py",
            "from logic import VALUE\n"
            "from pkg.catalogue.agent_001.logic import VALUE\n",
        )
        plan = self.plan()
        self.assertFalse(plan.applicable)
        self.assertTrue(any("doublon" in r.reason for r in plan.refusals))

    def test_collision_casse_refusee(self):
        self.write("__init__.py", "")
        self.write("agent_001/__init__.py", "")
        self.write("agent_001/Logic.py", "VALUE = 1\n")
        self.write("agent_001/logic.py", "VALUE = 2\n")
        plan = self.plan()
        self.assertFalse(plan.applicable)
        self.assertTrue(any("casse" in r.reason for r in plan.refusals))

    def test_dossier_non_identifiant_refuse(self):
        self.write("__init__.py", "")
        self.write("mon-dossier/logic.py", "VALUE = 1\n")
        plan = self.plan()
        self.assertFalse(plan.applicable)
        self.assertTrue(any("non-identifiant" in r.reason for r in plan.refusals))

    def test_erreur_parse_refusee(self):
        self.write("__init__.py", "")
        self.write("agent_001/__init__.py", "")
        self.write("agent_001/test_x.py", "def casse(:\n")
        plan = self.plan()
        self.assertFalse(plan.applicable)
        self.assertTrue(any("parse" in r.reason for r in plan.refusals))


class TestDocstrings(PlanFixture):
    def test_docstrings_lancement_bare(self):
        # Formes réelles agent_004 et agent_081.
        self.write("__init__.py", "")
        self.write("agent_004/__init__.py", "")
        self.write("agent_004/workspace_prefs.py", "VALUE = 1\n")
        self.write(
            "agent_004/test_workspace_prefs.py",
            '"""Tests agent 004 — lancer : python3 -m unittest discover '
            '-s yourcut/catalogue/agent_004"""\n'
            "from workspace_prefs import VALUE\n",
        )
        self.write("agent_081/__init__.py", "")
        self.write("agent_081/library.py", "VALUE = 1\n")
        self.write(
            "agent_081/test_library.py",
            '"""Tests agent 081 — lancer : python3 -m unittest test_library -v (ici)."""\n'
            "from library import VALUE\n",
        )
        plan = self.plan()
        self.assertTrue(plan.applicable, plan.refusals)
        fixes = {a.path: a.after for a in plan.actions if a.kind == "fix_docstring"}
        self.assertIn(
            "python3 -m unittest pkg.catalogue.agent_004.test_workspace_prefs -v",
            fixes["agent_004/test_workspace_prefs.py"],
        )
        self.assertIn(
            "python3 -m unittest pkg.catalogue.agent_081.test_library -v.",
            fixes["agent_081/test_library.py"],
        )

    def test_docstring_canonique_intacte(self):
        self.write("__init__.py", "")
        self.write("agent_001/__init__.py", "")
        self.write(
            "agent_001/test_x.py",
            '"""Lancer : python3 -m unittest discover -s yourcut/catalogue -t ."""\n'
            "import unittest\n",
        )
        plan = self.plan()
        self.assertEqual(plan.count("fix_docstring"), 0)


class TestSimulation(PlanFixture):
    def test_aucun_fichier_modifie_et_idempotence(self):
        self.write("agent_001/logic.py", "VALUE = 1\n")
        self.write(
            "agent_001/test_logic.py",
            "import sys, unittest\n"
            "sys.path.insert(0, '.')\n"
            "from logic import VALUE\n",
        )
        before = self.hashes()
        plan = self.plan()
        simulation = simulate(plan)
        self.assertEqual(self.hashes(), before)  # dry-run strict
        self.assertTrue(plan.applicable, plan.refusals)
        self.assertTrue(simulation.clean, simulation)

        # Arbre simulé écrit dans un autre dossier temporaire :
        # re-planifier doit donner un plan vide (idempotence).
        simulated_root = Path(self.tmp) / "simule"
        shutil.copytree(self.root, simulated_root)
        for relative, text in simulation.modified_texts.items():
            (simulated_root / relative).write_text(text, encoding="utf-8")
        for relative in simulation.created_inits:
            target = simulated_root / relative
            content = next(
                a.after for a in plan.actions
                if a.kind == "create_init" and a.path == relative
            )
            target.write_text(content, encoding="utf-8")
        second = build_plan(simulated_root, prefix=PREFIX)
        self.assertTrue(second.applicable, second.refusals)
        self.assertEqual(second.actions, ())
        self.assertEqual(second.bare_imports, 0)


@unittest.skipUnless(
    os.environ.get("YOURCUT_CATALOGUE_REEL") == "1",
    "mesure réelle opt-in : YOURCUT_CATALOGUE_REEL=1",
)
class TestRealCatalogue(unittest.TestCase):
    def test_catalogue_reel_plan_applicable(self):
        root = Path(__file__).resolve().parents[1]
        plan = build_plan(root)
        # Chiffres plan-tests-ci §1.1 (2026-12-21) : 105 bare / 99 fichiers,
        # 74 __init__ manquants ; l'arbre bouge (zones parallèles), donc
        # bornes basses, mais zéro refus et simulation propre exigés.
        self.assertGreaterEqual(plan.bare_imports, 105)
        self.assertGreaterEqual(plan.bare_files, 99)
        self.assertGreaterEqual(len(plan.missing_init), 74)
        self.assertEqual(plan.refusals, ())
        self.assertTrue(simulate(plan).clean)


if __name__ == "__main__":
    unittest.main()
