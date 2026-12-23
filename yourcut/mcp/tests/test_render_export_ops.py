"""Vague 2 agent 14 — module disjoint render_export_ops (non branché).

Lancer : python3 -m unittest yourcut.mcp.tests.test_render_export_ops -v
"""
import unittest

from yourcut.mcp.render_export_ops import (
    VOICE_DOUBLON, format_batch_partial_failure,
    map_voice_generate_to_synthesize, rollback_started_jobs)


class RollbackHonneteTest(unittest.TestCase):
    def test_job_deja_reussi_pas_compte_annule(self):
        # Reproduction du faux succès actuel : JobManager.cancel renvoie
        # le job terminal tel quel, le rollback partagé le dit « annulé ».
        out = rollback_started_jobs(
            ["job_done"], lambda j: {"job_id": j, "status": "succeeded"})
        self.assertEqual(out["cancelled"], [])
        self.assertEqual(out["already_terminal"], ["job_done"])

    def test_classement_complet(self):
        outcomes = {
            "a": {"status": "cancelled"},
            "b": {"status": "running", "cancel_requested": True},
            "c": {"status": "failed"},
            "d": None,          # non vérifiable (ex. list.append)
            "e": False,
        }
        def canceller(job_id):
            if job_id == "f":
                raise RuntimeError("cancel impossible")
            return outcomes[job_id]
        out = rollback_started_jobs(list("abcdef"), canceller)
        self.assertEqual(out["cancelled"], ["a"])
        self.assertEqual(out["cancel_requested"], ["b"])
        self.assertEqual(out["already_terminal"], ["c"])
        self.assertEqual(out["cancel_failed"], ["d", "e", "f"])

    def test_canceller_absent_et_true(self):
        self.assertEqual(
            rollback_started_jobs(["x"], None)["cancel_failed"], ["x"])
        self.assertEqual(
            rollback_started_jobs(["x"], lambda j: True)
            ["cancel_requested"], ["x"])

    def test_message_honnete(self):
        rollback = rollback_started_jobs(
            ["job_done"], lambda j: {"status": "succeeded"})
        msg = format_batch_partial_failure(
            1, "engine_failed", "boom", ["job_done"], rollback)
        self.assertIn("annulés prouvés (rollback) : aucun", msg)
        self.assertIn("déjà terminés avant annulation", msg)
        self.assertIn("job_done", msg)


class VoiceDoublonTest(unittest.TestCase):
    def test_canonique(self):
        self.assertEqual(VOICE_DOUBLON["canonical"], "voice_synthesize")
        self.assertEqual(
            VOICE_DOUBLON["deprecated_candidate"], "voice_generate")

    def test_conversion_valide(self):
        mapped = map_voice_generate_to_synthesize({
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "v1", "text": "Bonjour",
            "voice_id": "ff_siwis", "language": "fr", "speed": 1.1})
        self.assertEqual(mapped["voice_id"], "ff_siwis")
        self.assertEqual(mapped["language"], "fr")
        self.assertEqual(mapped["speed"], 1.1)
        self.assertNotIn("output_name", mapped)

    def test_refus_explicites(self):
        base = {"project_id": "p", "text": "x"}
        with self.assertRaises(ValueError):  # voix hors enum fermé
            map_voice_generate_to_synthesize(
                {**base, "voice_id": "zf_autre", "language": "fr"})
        with self.assertRaises(ValueError):  # output_name sans équivalent
            map_voice_generate_to_synthesize(
                {**base, "voice_id": "ff_siwis", "language": "fr",
                 "output_name": "voix.wav"})
        with self.assertRaises(ValueError):  # langue incompatible
            map_voice_generate_to_synthesize(
                {**base, "voice_id": "ff_siwis", "language": "en"})


if __name__ == "__main__":
    unittest.main()
