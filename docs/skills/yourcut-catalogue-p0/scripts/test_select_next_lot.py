"""Tests du sélecteur de lot P0 (skill yourcut-catalogue-p0).

Lancer depuis la racine du dépôt :
    python3 -m unittest discover -s docs/skills/yourcut-catalogue-p0/scripts -v
"""

import json
import pathlib
import subprocess
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import select_next_lot as sel  # noqa: E402

REPO = pathlib.Path(__file__).resolve().parents[4]

SAMPLE = """# Matrice
| id | fonctionnalité | statut | outil IA | preuve | action | agent |
|---|---|---|---|---|---|---|
| 876 | Priorité des tâches. | a_creer | yourcut.job_set_priority | x | y | agent 100 |
| 997 | Gestion des tâches prioritaires. | a_creer | yourcut.jobs_set_priority | x | y | agent 114 |
| 1 | Créer un projet. | disponible_prouvee_ia | yourcut.project_create | x | y | agent 1 |
| 23 | Mode compact. | a_creer | yourcut.workspace_mode_set mode=compact | x | y | agent 3 |
"""


class ParseTest(unittest.TestCase):
    def test_parse_rows_and_tools(self):
        rows = sel.parse_matrix(SAMPLE)
        self.assertEqual([r["id"] for r in rows], [876, 997, 1, 23])
        self.assertEqual(rows[0]["tools"], ["job_set_priority"])
        self.assertEqual(rows[0]["status"], "a_creer")

    def test_signature_regroupe_singulier_pluriel_et_ordre(self):
        sig = sel.tool_signature("job_priority_set")
        self.assertEqual(sig, sel.tool_signature("job_set_priority"))
        self.assertEqual(sig, sel.tool_signature("jobs_set_priority"))
        self.assertNotEqual(sig, sel.tool_signature("job_cancel"))

    def test_doublon_876_997_un_seul_groupe(self):
        groups = sel.duplicate_groups(sel.parse_matrix(SAMPLE))
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["ids"], [876, 997])
        self.assertEqual(groups[0]["tools"],
                         ["job_set_priority", "jobs_set_priority"])


class RealRepoTest(unittest.TestCase):
    def test_matrice_reelle_1320(self):
        rows = sel.parse_matrix(
            (REPO / "docs/catalogue/MATRICE-1320.md")
            .read_text(encoding="utf-8"))
        self.assertEqual(len(rows), 1320)
        self.assertEqual(len({r["id"] for r in rows}), 1320)
        groups = sel.duplicate_groups(rows)
        self.assertTrue(any(g["ids"] == [876, 997] for g in groups),
                        "le doublon 876/997 doit être regroupé")

    def test_cli_json_et_code_retour(self):
        proc = subprocess.run(
            [sys.executable,
             str(pathlib.Path(__file__).parent / "select_next_lot.py"),
             "--repo", str(REPO)],
            capture_output=True, text=True, timeout=120)
        self.assertIn(proc.returncode, (0, 3), proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["matrix_rows"], 1320)
        self.assertEqual(
            sum(report["matrix_status_counts"].values()), 1320)
        for lot in report["canonical_remaining"]:
            self.assertTrue(lot["tool"].startswith("yourcut."))
        if report["next_lot"] is None:
            self.assertEqual(proc.returncode, 3)
            # Aucun lot libre = chacun est revendiqué ou bloqué.
            for lot in report["canonical_remaining"]:
                self.assertTrue(lot["claimed"] or lot["blocked"], lot)
        else:
            self.assertEqual(proc.returncode, 0)
            self.assertFalse(report["next_lot"]["claimed"])
            self.assertFalse(report["next_lot"]["blocked"])

    def test_help(self):
        proc = subprocess.run(
            [sys.executable,
             str(pathlib.Path(__file__).parent / "select_next_lot.py"),
             "--help"], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--repo", proc.stdout)


if __name__ == "__main__":
    unittest.main()
