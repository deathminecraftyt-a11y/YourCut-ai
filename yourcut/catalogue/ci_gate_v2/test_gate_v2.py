"""Tests du garde CI catalogue v2 — fixtures synthétiques, lecture seule.

Aucun fichier du vrai catalogue n'est importé ni modifié ; la mesure
réelle est opt-in (``YOURCUT_CATALOGUE_REEL=1``) et n'exige pas un arbre
stable (des zones parallèles écrivent en continu).
"""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from .__main__ import main
from .gate import (
    DEFAULT_FLOOR,
    build_manifest,
    check,
    diff_manifests,
    propose_ci_step,
    scan,
    simulate_discover,
    snapshot,
)


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _clean_tree(root: Path, functions: int = 3) -> None:
    """Mini-catalogue conforme au plan §2 : packages + imports absolus."""
    _write(root, "__init__.py", '"""Catalogue."""\n')
    _write(root, "agent_001/__init__.py", "")
    _write(root, "agent_001/logic.py", "def valeur():\n    return 1\n")
    body = "".join(
        f"    def test_cas_{index}(self):\n        self.assertEqual(valeur(), 1)\n"
        for index in range(functions)
    )
    _write(
        root,
        "agent_001/test_logic.py",
        "import unittest\n"
        "from yourcut.catalogue.agent_001.logic import valeur\n\n"
        "class TestLogic(unittest.TestCase):\n" + body,
    )


class TestCleanTree(unittest.TestCase):
    def test_strict_passes_and_discover_simulation_counts_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _clean_tree(root, functions=3)
            outcome = check(root, floor=3)
            self.assertTrue(outcome.result.passed, outcome.result.failures)
            self.assertEqual(outcome.report.test_functions, 3)
            self.assertEqual(outcome.simulation.discovered_cases, 3)
            self.assertEqual(
                outcome.simulation.discovered_files, ("agent_001/test_logic.py",)
            )
            self.assertFalse(outcome.result.tree_moved)

    def test_floor_exact_passes_below_fails_both_floors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _clean_tree(root, functions=2)
            self.assertTrue(check(root, floor=2).result.passed)
            result = check(root, floor=3).result
            self.assertFalse(result.passed)
            self.assertTrue(any("plancher non atteint" in f for f in result.failures))
            self.assertTrue(any("découvert simulé" in f for f in result.failures))

    def test_default_floor_is_1300(self):
        self.assertEqual(DEFAULT_FLOOR, 1300)


class TestDiscoverSimulation(unittest.TestCase):
    def test_missing_root_init_makes_start_not_importable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _clean_tree(root)
            (root / "__init__.py").unlink()
            outcome = check(root, floor=1)
            self.assertTrue(outcome.simulation.start_not_importable)
            self.assertEqual(outcome.simulation.discovered_cases, 0)
            self.assertEqual(len(outcome.simulation.undiscovered_files), 1)
            self.assertFalse(outcome.result.passed)
            self.assertTrue(
                any("not importable" in f for f in outcome.result.failures)
            )
            # Plancher seul : l'AST passe, mais le rapport ne prétend pas
            # que le catalogue est découvrable.
            self.assertTrue(check(root, floor=1, strict=False).result.passed)

    def test_missing_subdir_init_silently_skips_only_that_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _clean_tree(root, functions=2)
            _write(root, "agent_002/logic.py", "X = 1\n")  # pas de __init__
            _write(
                root,
                "agent_002/test_logic.py",
                "import unittest\nclass T(unittest.TestCase):\n"
                "    def test_a(self): pass\n    def test_b(self): pass\n",
            )
            outcome = check(root, floor=2)
            self.assertEqual(outcome.report.test_functions, 4)
            self.assertEqual(outcome.simulation.discovered_cases, 2)
            self.assertEqual(
                outcome.simulation.undiscovered_files, ("agent_002/test_logic.py",)
            )
            self.assertFalse(outcome.result.passed)
            self.assertTrue(any("sauté" in f for f in outcome.result.failures))

    def test_bare_without_hack_predicts_failed_test(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _clean_tree(root, functions=1)
            _write(
                root,
                "agent_001/test_logic.py",
                "import unittest\nfrom logic import valeur\n"
                "class T(unittest.TestCase):\n"
                "    def test_a(self): self.assertEqual(valeur(), 1)\n",
            )
            outcome = check(root, floor=1)
            self.assertEqual(
                outcome.simulation.predicted_failed_files,
                ("agent_001/test_logic.py",),
            )
            self.assertEqual(outcome.simulation.discovered_cases, 0)
            self.assertEqual(outcome.report.bare_import_count, 1)

    def test_bare_with_hack_is_fragile_not_predicted_failed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _clean_tree(root, functions=1)
            _write(
                root,
                "agent_001/test_logic.py",
                "import sys, unittest\nsys.path.insert(0, '.')\n"
                "from logic import valeur\n"
                "class T(unittest.TestCase):\n"
                "    def test_a(self): self.assertEqual(valeur(), 1)\n",
            )
            outcome = check(root, floor=1)
            self.assertEqual(outcome.simulation.predicted_failed_files, ())
            self.assertEqual(
                outcome.simulation.fragile_files, ("agent_001/test_logic.py",)
            )
            self.assertEqual(outcome.simulation.discovered_cases, 1)
            self.assertFalse(outcome.result.passed)  # bare + hack interdits

    def test_bare_in_try_fallback_is_fragile_not_predicted_failed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _clean_tree(root, functions=1)
            _write(
                root,
                "agent_001/test_logic.py",
                "import unittest\n"
                "try:\n    from logic import valeur\n"
                "except ImportError:\n"
                "    from yourcut.catalogue.agent_001.logic import valeur\n"
                "class T(unittest.TestCase):\n"
                "    def test_a(self): self.assertEqual(valeur(), 1)\n",
            )
            outcome = check(root, floor=1)
            self.assertEqual(outcome.report.bare_import_count, 1)
            self.assertTrue(outcome.report.bare_imports[0].in_try)
            self.assertEqual(outcome.simulation.predicted_failed_files, ())
            self.assertEqual(len(outcome.simulation.fragile_files), 1)
            self.assertFalse(outcome.result.passed)  # fallback interdit §2.3


class TestBareAndHacks(unittest.TestCase):
    def test_bare_forms_vs_absolute_relative_stdlib_other_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "__init__.py", "")
            _write(root, "agent_001/__init__.py", "")
            _write(root, "agent_001/logic.py", "X = 1\n")
            _write(root, "agent_002/__init__.py", "")
            _write(root, "agent_002/autre.py", "Y = 2\n")
            _write(
                root,
                "agent_001/test_logic.py",
                "import json\n"  # stdlib
                "import logic\n"  # bare import
                "from logic import *\n"  # bare from *
                "from .logic import X\n"  # relatif : OK
                "from yourcut.catalogue.agent_001.logic import X as X2\n"  # absolu
                "from autre import Y\n"  # frère d'un autre dossier : pas bare ici
                "import unittest\nclass T(unittest.TestCase):\n"
                "    def test_a(self): pass\n",
            )
            report = scan(root)
            self.assertEqual(report.bare_import_count, 2)
            self.assertEqual(
                {item.kind for item in report.bare_imports}, {"import", "from"}
            )

    def test_sys_path_hack_forms_insert_append_extend_augassign(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _clean_tree(root, functions=1)
            _write(
                root,
                "agent_001/test_logic.py",
                "import sys, unittest\n"
                "sys.path.insert(0, '.')\n"
                "sys.path.append('.')\n"
                "sys.path.extend(['.'])\n"
                "sys.path += ['.']\n"
                "class T(unittest.TestCase):\n"
                "    def test_a(self): pass\n",
            )
            report = scan(root)
            self.assertEqual(len(report.sys_path_hacks), 4)

    def test_parse_error_blocks_even_floor_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _clean_tree(root, functions=1)
            _write(root, "agent_001/casse.py", "def oops(:\n")
            outcome = check(root, floor=1, strict=False)
            self.assertEqual(len(outcome.report.parse_errors), 1)
            self.assertFalse(outcome.result.passed)


class TestMovingTree(unittest.TestCase):
    def test_modification_during_measure_refuses_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _clean_tree(root, functions=1)

            def mutate():
                _write(root, "agent_001/logic.py", "def valeur():\n    return 2\n")

            outcome = check(root, floor=1, between=mutate)
            self.assertTrue(outcome.result.tree_moved)
            self.assertFalse(outcome.result.passed)
            self.assertTrue(
                any("modifié" in diff for diff in outcome.result.tree_diffs)
            )
            # Même en plancher seul : une mesure sur arbre bougé ne prouve rien.
            _clean_tree(root, functions=1)
            outcome = check(root, floor=1, strict=False, between=mutate)
            self.assertFalse(outcome.result.passed)

    def test_added_file_and_directory_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _clean_tree(root, functions=1)

            def mutate():
                _write(root, "agent_999/__init__.py", "")
                _write(root, "agent_999/test_x.py", "import unittest\n")

            outcome = check(root, floor=1, between=mutate)
            self.assertFalse(outcome.result.passed)
            self.assertTrue(
                any("dossier ajouté" in d for d in outcome.result.tree_diffs)
            )
            self.assertTrue(
                any("fichier ajouté" in d for d in outcome.result.tree_diffs)
            )

    def test_non_python_change_does_not_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _clean_tree(root, functions=1)
            _write(root, "agent_001/spec.json", "{}\n")

            def mutate():
                _write(root, "agent_001/spec.json", '{"change": true}\n')

            outcome = check(root, floor=1, between=mutate)
            self.assertTrue(outcome.result.passed, outcome.result.failures)

    def test_manifest_deterministic_and_diff_kinds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _clean_tree(root, functions=1)
            before = build_manifest(root)
            self.assertEqual(before.tree_hash, build_manifest(root).tree_hash)
            self.assertEqual(diff_manifests(before, build_manifest(root)), ())
            (root / "agent_001/logic.py").unlink()
            diffs = diff_manifests(before, build_manifest(root))
            self.assertEqual(diffs, ("fichier supprimé : agent_001/logic.py",))

    def test_snapshot_manifest_matches_report_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _clean_tree(root, functions=1)
            snap = snapshot(root)
            self.assertEqual(snap.manifest.tree_hash, build_manifest(root).tree_hash)
            self.assertEqual(len(snap.manifest.entries), snap.report.python_files)


class TestExclusionsAndRoot(unittest.TestCase):
    def test_tool_dirs_excluded_from_scan_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _clean_tree(root, functions=1)
            for tool in ("ci_gate", "ci_gate_v2", "normalisation_imports_v2"):
                _write(root, f"{tool}/__init__.py", "")
                _write(
                    root,
                    f"{tool}/test_outil.py",
                    "import unittest\nclass T(unittest.TestCase):\n"
                    "    def test_a(self): pass\n    def test_b(self): pass\n",
                )
            outcome = check(root, floor=1)
            self.assertEqual(outcome.report.test_functions, 1)
            self.assertTrue(outcome.result.passed, outcome.result.failures)

    def test_invalid_root_raises_and_cli_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "absent")
            with self.assertRaises(FileNotFoundError):
                scan(missing)
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main([missing]), 2)


class TestCiStepProposal(unittest.TestCase):
    def test_separate_steps_timeouts_and_warnings(self):
        proposal = propose_ci_step(gate_seconds=20, floor=1300)
        self.assertEqual(proposal.gate_timeout_minutes, 3)  # ceil(80/60)+1=3
        self.assertEqual(proposal.discover_timeout_minutes, 10)  # non mesuré
        self.assertEqual(proposal.job_timeout_minutes, 18)
        self.assertTrue(any("non mesurée" in w for w in proposal.warnings))
        self.assertTrue(any("job check" in w for w in proposal.warnings))
        self.assertIn("- name: Garde catalogue 1320", proposal.yaml)
        self.assertIn("- name: Tests catalogue 1320 (unittest discover)", proposal.yaml)
        self.assertIn("python3 -m yourcut.catalogue.ci_gate_v2 --floor 1300", proposal.yaml)
        self.assertIn(
            "python3 -m unittest discover -s yourcut/catalogue -t . -p 'test_*.py'",
            proposal.yaml,
        )
        self.assertNotIn("pip install", proposal.yaml)
        # Garde avant discover, steps séparés (attribution d'échec claire).
        self.assertLess(
            proposal.yaml.index("ci_gate_v2"), proposal.yaml.index("unittest discover")
        )

    def test_measured_discover_duration_drives_timeout(self):
        proposal = propose_ci_step(gate_seconds=5, discover_seconds=240)
        self.assertEqual(proposal.discover_timeout_minutes, 10)  # ceil(480/60)+2
        self.assertFalse(any("non mesurée" in w for w in proposal.warnings))
        slow = propose_ci_step(gate_seconds=200, discover_seconds=30)
        self.assertEqual(slow.gate_timeout_minutes, 10)  # borné
        self.assertTrue(any("garde lent" in w for w in slow.warnings))


class TestCli(unittest.TestCase):
    def test_cli_exit_codes_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _clean_tree(root, functions=2)
            out = io.StringIO()
            with redirect_stdout(out):
                code = main([str(root), "--floor", "2", "--json", "--propose-ci-step"])
            self.assertEqual(code, 0)
            payload = json.loads(out.getvalue())
            self.assertTrue(payload["gate"]["passed"])
            self.assertEqual(payload["discover_simulation"]["discovered_cases"], 2)
            self.assertIn("ci_step_proposal", payload)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main([str(root), "--floor", "3"]), 1)


@unittest.skipUnless(
    os.environ.get("YOURCUT_CATALOGUE_REEL") == "1",
    "mesure réelle opt-in : YOURCUT_CATALOGUE_REEL=1",
)
class TestRealCatalogue(unittest.TestCase):
    def test_real_catalogue_floor_and_simulation_coherence(self):
        root = Path(__file__).resolve().parents[1]
        outcome = check(root)  # strict, plancher 1300 ; arbre possiblement bougé
        self.assertGreaterEqual(outcome.report.test_functions, DEFAULT_FLOOR)
        self.assertEqual(outcome.report.parse_errors, ())
        self.assertLessEqual(
            outcome.simulation.discovered_cases, outcome.report.test_functions
        )
        # Avant normalisation : racine non importable ou, après, tout découvert.
        if outcome.simulation.start_not_importable:
            self.assertEqual(outcome.simulation.discovered_cases, 0)
            self.assertFalse(outcome.result.passed)


if __name__ == "__main__":
    unittest.main()
