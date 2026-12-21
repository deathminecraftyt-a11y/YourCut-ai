"""Tests du garde CI catalogue : fixtures synthétiques, aucun test scanné exécuté.

Lancement : ``python3 -m unittest yourcut.catalogue.ci_gate.test_gate``
Mesure du vrai catalogue (lecture seule) seulement si
``YOURCUT_CATALOGUE_REEL=1``.
"""

import os
import tempfile
import unittest
from pathlib import Path

from .gate import DEFAULT_FLOOR, evaluate, scan


def build_tree(root: Path, files: dict[str, str]) -> Path:
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root


CLEAN_TREE = {
    "__init__.py": '"""Catalogue fixture."""\n',
    "agent_001/__init__.py": "",
    "agent_001/logic.py": "def answer():\n    return 42\n",
    "agent_001/test_logic.py": (
        "import unittest\n"
        "from yourcut.catalogue.agent_001.logic import answer\n"
        "\n"
        "class TestLogic(unittest.TestCase):\n"
        "    def test_answer(self):\n"
        "        self.assertEqual(answer(), 42)\n"
        "    async def test_async(self):\n"
        "        pass\n"
        "    def helper(self):\n"
        "        pass\n"
    ),
}


class TestScanCounts(unittest.TestCase):
    def test_clean_tree_counts_and_passes_strict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = build_tree(Path(tmp), CLEAN_TREE)
            report = scan(root)
            self.assertEqual(report.directories, 2)  # racine + agent_001
            self.assertEqual(report.missing_init, ())
            self.assertEqual(report.python_files, 4)
            self.assertEqual(report.test_files, 1)
            self.assertEqual(report.test_functions, 2)  # helper non compté
            self.assertEqual(report.bare_imports, ())
            self.assertEqual(report.sys_path_hacks, ())
            self.assertEqual(report.parse_errors, ())
            self.assertTrue(evaluate(report, floor=2).passed)

    def test_test_functions_only_in_test_files(self):
        files = dict(CLEAN_TREE)
        files["agent_001/logic.py"] = "def test_not_counted():\n    pass\n"
        with tempfile.TemporaryDirectory() as tmp:
            report = scan(build_tree(Path(tmp), files))
            self.assertEqual(report.test_functions, 2)

    def test_missing_init_root_and_subdir(self):
        files = {
            "agent_001/logic.py": "X = 1\n",
            "agent_002/__init__.py": "",
            "agent_002/logic.py": "X = 2\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            report = scan(build_tree(Path(tmp), files))
            self.assertEqual(report.directories, 3)
            self.assertEqual(report.missing_init, (".", "agent_001"))
            result = evaluate(report, floor=0)
            self.assertFalse(result.passed)
            # Le mode plancher seul ne bloque pas sur les __init__ manquants.
            self.assertTrue(evaluate(report, floor=0, strict=False).passed)


class TestBareImports(unittest.TestCase):
    def test_bare_forms_detected_absolute_relative_stdlib_ignored(self):
        files = {
            "__init__.py": "",
            "agent_001/__init__.py": "",
            "agent_001/logic.py": "X = 1\n",
            "agent_001/other.py": "Y = 2\n",
            "agent_001/test_logic.py": (
                "import json\n"  # stdlib : pas bare
                "import logic as bare_import\n"  # bare (import)
                "from other import *\n"  # bare (from *)
                "from logic.sub import thing\n"  # bare (sous-module frère)
                "from .logic import X\n"  # relatif : OK
                "from yourcut.catalogue.agent_001.logic import X as X2\n"  # absolu : OK\n"
                "def test_x():\n    pass\n"
            ),
            "agent_002/__init__.py": "",
            "agent_002/test_other.py": (
                # `logic` n'est pas un frère dans agent_002 : pas bare ici.
                "from logic import X\n"
                "def test_y():\n    pass\n"
            ),
        }
        with tempfile.TemporaryDirectory() as tmp:
            report = scan(build_tree(Path(tmp), files))
            self.assertEqual(report.bare_import_count, 3)
            self.assertEqual(report.bare_import_files, 1)
            self.assertEqual(
                [(item.kind, item.module) for item in report.bare_imports],
                [("import", "logic"), ("from", "other"), ("from", "logic.sub")],
            )
            self.assertFalse(evaluate(report, floor=0).passed)
            self.assertTrue(evaluate(report, floor=0, strict=False).passed)

    def test_sys_path_hack_detected(self):
        files = {
            "__init__.py": "",
            "agent_001/__init__.py": "",
            "agent_001/test_logic.py": (
                "import sys\n"
                "sys.path.insert(0, '.')\n"
                "sys.path.append('.')\n"
                "def test_x():\n    pass\n"
            ),
        }
        with tempfile.TemporaryDirectory() as tmp:
            report = scan(build_tree(Path(tmp), files))
            self.assertEqual(len(report.sys_path_hacks), 2)
            self.assertFalse(evaluate(report, floor=0).passed)


class TestFloorAndFailures(unittest.TestCase):
    def test_default_floor_is_1300(self):
        self.assertEqual(DEFAULT_FLOOR, 1300)

    def test_floor_boundary_equal_passes_below_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = scan(build_tree(Path(tmp), CLEAN_TREE))  # 2 fonctions
            self.assertTrue(evaluate(report, floor=2, strict=False).passed)
            result = evaluate(report, floor=3, strict=False)
            self.assertFalse(result.passed)
            self.assertIn("plancher", result.failures[0])

    def test_parse_error_fails_even_floor_only(self):
        files = dict(CLEAN_TREE)
        files["agent_001/broken.py"] = "def broken(:\n"
        with tempfile.TemporaryDirectory() as tmp:
            report = scan(build_tree(Path(tmp), files))
            self.assertEqual(len(report.parse_errors), 1)
            self.assertEqual(report.parse_errors[0].path, "agent_001/broken.py")
            self.assertFalse(evaluate(report, floor=0, strict=False).passed)

    def test_invalid_root_raises_instead_of_silent_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                scan(Path(tmp) / "absent")
            a_file = Path(tmp) / "file.py"
            a_file.write_text("X = 1\n", encoding="utf-8")
            with self.assertRaises(NotADirectoryError):
                scan(a_file)

    def test_ci_gate_and_pycache_excluded_from_own_scan(self):
        files = dict(CLEAN_TREE)
        files["ci_gate/__init__.py"] = ""
        files["ci_gate/test_gate.py"] = "def test_self():\n    pass\n" * 5
        files["agent_001/__pycache__/test_cached.py"] = "def test_c():\n    pass\n"
        with tempfile.TemporaryDirectory() as tmp:
            report = scan(build_tree(Path(tmp), files))
            self.assertEqual(report.directories, 2)
            self.assertEqual(report.test_files, 1)
            self.assertEqual(report.test_functions, 2)


@unittest.skipUnless(
    os.environ.get("YOURCUT_CATALOGUE_REEL") == "1",
    "mesure réelle seulement si YOURCUT_CATALOGUE_REEL=1",
)
class TestRealCatalogue(unittest.TestCase):
    def test_real_catalogue_above_floor_and_parseable(self):
        root = Path(__file__).resolve().parent.parent
        report = scan(root)
        self.assertGreaterEqual(report.test_functions, DEFAULT_FLOOR)
        self.assertEqual(report.parse_errors, ())


if __name__ == "__main__":
    unittest.main()
