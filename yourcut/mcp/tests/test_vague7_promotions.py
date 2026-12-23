"""Régressions vague 7 (promotions matrice + bug plan_id).

Bug prouvé par le harnais vague 7 : un plan_id token_urlsafe nu peut
commencer par "-" (1/64) ; la CLI d'approbation documentée
(``yourcut approve show <id>``) le lit alors comme une option
argparse et l'approbation devient impossible. Correctif racine :
préfixe ``plan_`` sur les nouveaux plan_id (comme req_/asset_).
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from yourcut.core.plan import PlanStore

REPO = Path(__file__).resolve().parents[3]
BASE = {"tracks": [{"id": "V1", "clips": [
    {"id": "c1", "start": 0, "end": 300}]}], "title": "Intro"}
PROPOSED = {"tracks": [{"id": "V1", "clips": [
    {"id": "c1", "start": 0, "end": 240}]}], "title": "Intro"}
OPS = [{"op": "clip_trim", "clip_id": "c1", "end_tick": 240}]


class PlanIdPrefixTest(unittest.TestCase):
    def test_plan_id_prefixe_plan_jamais_tiret(self):
        store = PlanStore()
        for _ in range(5):
            preview = store.plan_preview(
                project_id="proj-1", base_revision=42,
                current_state=BASE, proposed_state=PROPOSED,
                operations=OPS, summary="vague7")
            self.assertTrue(preview.plan_id.startswith("plan_"),
                            preview.plan_id)
            self.assertFalse(preview.plan_id.startswith("-"))

    def test_approve_cli_separateur_ancien_id_tiret(self):
        # Un ancien plan_id commençant par "-" reste adressable
        # avec le séparateur -- (pas d'erreur d'usage argparse ;
        # l'id inconnu donne un refus métier propre).
        with tempfile.TemporaryDirectory() as root:
            proc = subprocess.run(
                [sys.executable, "-m", "yourcut.cli", "--root", root,
                 "approve", "show", "--", "-ancienPlanId"],
                capture_output=True, text=True, encoding="utf-8",
                cwd=REPO, timeout=60)
        sortie = proc.stdout + proc.stderr
        self.assertNotIn("arguments are required", sortie)
        self.assertNotIn("unrecognized arguments", sortie)


if __name__ == "__main__":
    unittest.main()
