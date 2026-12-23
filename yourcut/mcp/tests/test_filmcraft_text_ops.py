"""FilmCraft texte/captions/keyframes vague 2 agent 06.

Manques agent-12 + écarts prouvés par exécution : text_get dédié,
application en lot de l'artefact captions, validation croisée
(text opacity/reveal, captions chevauchantes, keyframes hors bornes
rendu) refusée avant le plan approuvé, lot applicable tel quel par
AtomicHistory (chemin réel).

Lancer : python3 -m unittest yourcut.mcp.tests.test_filmcraft_text_ops -v
"""

import unittest

from yourcut.core.operations import AtomicHistory
from yourcut.mcp.filmcraft_text_ops import (
    TextOpsError, captions_artifact_operations, check_text_overlaps,
    text_get, texts_get, validate_caption_operations,
    validate_keyframe_operations, validate_text_operation)

TPM = 254_016_000  # ticks par milliseconde
TPS = TPM * 1000


def bundle_doc():
    return {"project_id": "yc_demo", "revision": 3, "texts": [
        {"id": "txt_1", "track": "T1", "start_ticks": 0,
         "end_ticks": 3000 * TPM, "text": "Titre",
         "position": "center", "template": "title-royal-center"},
        {"id": "txt_2", "track": "T2", "start_ticks": 4000 * TPM,
         "end_ticks": 6000 * TPM, "text": "Bas",
         "position": "lower_third", "reveal": "pop",
         "pop_frames": 6, "opacity": 0.9},
    ]}


def artifact(cues=None, qa=None):
    return {"schema": "yourcut.captions/1", "language": "fr",
            "qa": qa if qa is not None else
            {"warnings": [], "overlaps": 0, "glue_endings": []},
            "captions": cues if cues is not None else [
                {"id": "c001", "text": "BONJOUR LE", "start_s": 0.0,
                 "end_s": 1.0, "start_tick": 0, "end_tick": TPS,
                 "ink_width_pct": 40.0, "safe_zone": True},
                {"id": "c002", "text": "MONDE.", "start_s": 1.0,
                 "end_s": 2.0, "start_tick": TPS, "end_tick": 2 * TPS,
                 "ink_width_pct": 30.0, "safe_zone": True},
            ]}


class TextsGet(unittest.TestCase):
    def test_lecture_typee_filtres_et_unitaire(self):
        got = texts_get(bundle_doc())
        self.assertEqual(got["total"], 2)
        self.assertEqual(got["texts"][0]["start_ms"], 0)
        self.assertEqual(got["texts"][0]["template_id"],
                         "title-royal-center")
        self.assertEqual(got["texts"][1]["reveal"], "pop")
        self.assertEqual(got["texts"][1]["opacity"], 0.9)
        self.assertEqual(
            texts_get(bundle_doc(), track_id="T2")["total"], 1)
        self.assertEqual(
            texts_get(bundle_doc(), position="center")["total"], 1)
        page = texts_get(bundle_doc(), limit=1)
        self.assertTrue(page["truncated"])
        self.assertEqual(text_get(bundle_doc(), "txt_2")["text"], "Bas")

    def test_refus_explicites(self):
        with self.assertRaises(TextOpsError):
            text_get(bundle_doc(), "absent")
        doc = bundle_doc()
        doc["texts"].append(dict(doc["texts"][0]))  # id dupliqué
        with self.assertRaises(TextOpsError):
            texts_get(doc)
        doc = bundle_doc()  # chevauchement même position = refus rendu
        doc["texts"][1].update(position="center",
                               start_ticks=1000 * TPM)
        with self.assertRaises(TextOpsError):
            texts_get(doc)
        with self.assertRaises(TextOpsError):
            texts_get(bundle_doc(), position="milieu")
        self.assertEqual(texts_get({"texts": []})["total"], 0)


class ValidateText(unittest.TestCase):
    BASE = {"text_id": "t1", "track_id": "T1", "start_ms": 0,
            "end_ms": 1000, "text": "Hi"}

    def test_valide_et_reveals_coherents(self):
        self.assertEqual(validate_text_operation(self.BASE).kind,
                         "text.set")
        op = validate_text_operation({**self.BASE, "reveal": "pop",
                                      "pop_scale": 0.6, "opacity": 0.9})
        self.assertEqual(op.params["pop_scale"], 0.6)
        validate_text_operation({**self.BASE,
                                 "reveal": "word_by_word",
                                 "reveal_frames": 20, "opacity": 0.82})

    def test_incoherences_acceptees_par_core_refusees(self):
        for extra in ({"opacity": 0.0, "reveal": "pop"},
                      {"opacity": 0.9},                      # sans reveal
                      {"pop_scale": 0.5},                    # sans pop
                      {"reveal_frames": 20, "reveal": "pop"},
                      {"pop_frames": 6, "reveal": "word_by_word"},
                      {"template_id": "inconnu"},
                      {"text": "x" * 501}):
            with self.assertRaises(TextOpsError, msg=str(extra)):
                validate_text_operation({**self.BASE, **extra})

    def test_chevauchements_piste_et_position(self):
        existing = {"t0": {"track_id": "T1", "start_ms": 0,
                           "end_ms": 2000, "position": "top"}}
        with self.assertRaises(TextOpsError):  # même piste
            check_text_overlaps(existing, {**self.BASE,
                                           "position": "center"})
        with self.assertRaises(TextOpsError):  # même position, autre piste
            check_text_overlaps(existing, {**self.BASE,
                                           "track_id": "T9",
                                           "position": "top"})
        check_text_overlaps(existing, {**self.BASE, "track_id": "T9",
                                       "position": "center"})
        check_text_overlaps(existing, {**self.BASE, "text_id": "t0"})


class ValidateCaptions(unittest.TestCase):
    def test_lot_valide_applicable_atomic_history(self):
        ops = validate_caption_operations([
            {"caption_id": "c2", "start_ms": 1000, "end_ms": 2000,
             "text": "MONDE."},
            {"caption_id": "c1", "start_ms": 0, "end_ms": 1000,
             "text": "BONJOUR"}])
        hist = AtomicHistory()
        hist.apply_batch("captions", ops)
        self.assertEqual(sorted(hist.state["captions"]), ["c1", "c2"])

    def test_refus(self):
        overlap = [{"caption_id": "c1", "start_ms": 0, "end_ms": 2000,
                    "text": "A"}, {"caption_id": "c2", "start_ms": 1000,
                                   "end_ms": 3000, "text": "B"}]
        with self.assertRaises(TextOpsError):
            validate_caption_operations(overlap)
        with self.assertRaises(TextOpsError):  # id dupliqué
            validate_caption_operations([overlap[0], overlap[0]])
        with self.assertRaises(TextOpsError):  # markup ASS
            validate_caption_operations(
                [{"caption_id": "c1", "start_ms": 0, "end_ms": 10,
                  "text": "{\\pos(0,0)}A"}])
        with self.assertRaises(TextOpsError):
            validate_caption_operations([])


class CaptionsArtifact(unittest.TestCase):
    def test_application_en_lot(self):
        ops, warnings = captions_artifact_operations(artifact())
        self.assertEqual(warnings, [])
        self.assertEqual([o.params["caption_id"] for o in ops],
                         ["cap_c001", "cap_c002"])
        self.assertEqual(ops[1].params["start_ms"], 1000)
        hist = AtomicHistory()
        hist.apply_batch("captions artefact", ops)
        self.assertEqual(hist.state["captions"]["cap_c002"]["text"],
                         "MONDE.")

    def test_secondes_seules_et_warnings_non_bloquants(self):
        cues = [{"id": "c001", "text": "UN DEUX TROIS QUATRE",
                 "start_s": 0.5, "end_s": 1.5}]
        ops, warnings = captions_artifact_operations(artifact(
            cues, qa={"warnings": [], "overlaps": 0,
                      "glue_endings": ["DE"]}))
        self.assertEqual(ops[0].params["start_ms"], 500)
        self.assertEqual(len(warnings), 2)  # glue + >3 mots, jamais tus

    def test_refus_qa_et_coherence(self):
        bad_qa = artifact(qa={"warnings": ["WARNING outside the "
                                           "Shorts safe zone: X"],
                              "overlaps": 0})
        with self.assertRaises(TextOpsError):
            captions_artifact_operations(bad_qa)
        with self.assertRaises(TextOpsError):
            captions_artifact_operations(
                artifact(qa={"warnings": [], "overlaps": 1}))
        cues = artifact()["captions"]
        cues[0]["safe_zone"] = False
        with self.assertRaises(TextOpsError):
            captions_artifact_operations(artifact(cues))
        cues = artifact()["captions"]
        cues[0]["ink_width_pct"] = 80.0
        with self.assertRaises(TextOpsError):
            captions_artifact_operations(artifact(cues))
        cues = artifact()["captions"]  # ticks vs secondes incohérents
        cues[0]["end_s"] = 5.0
        with self.assertRaises(TextOpsError):
            captions_artifact_operations(artifact(cues))
        with self.assertRaises(TextOpsError):
            captions_artifact_operations({"schema": "autre",
                                          "captions": []})


class ValidateKeyframes(unittest.TestCase):
    def ops(self, points, duration=4000):
        return validate_keyframe_operations(
            points, effect_id="fx", clip_id="clip_1",
            clip_duration_ms=duration)

    def test_lot_valide_applicable(self):
        ops = self.ops([
            {"property": "scale", "at_ms": 0, "value": 1.0},
            {"property": "scale", "at_ms": 2000, "value": 1.5,
             "interpolation": "bezier"},
            {"property": "opacity", "at_ms": 4000, "value": 0.5}])
        hist = AtomicHistory({
            "clips": {"clip_1": {"track_id": "V1", "asset_id": "a",
                                 "start_ms": 0, "duration_ms": 4000,
                                 "source_in_ms": 0,
                                 "speed": {"num": 1, "den": 1},
                                 "gain_db": 0.0}},
            "captions": {},
            "effects": {"fx": {"clip_id": "clip_1",
                               "effect_kind": "zoom",
                               "intensity": 0.5}}})
        hist.apply_batch("keyframes", ops)
        self.assertEqual(len(hist.state["effects"]["fx"]["keyframes"]), 3)

    def test_refus_bornes_rendu(self):
        cases = [
            [{"property": "scale", "at_ms": 0, "value": 9.0}],   # >4 rendu
            [{"property": "scale", "at_ms": 4001, "value": 1.0}],  # hors clip
            [{"property": "gain_db", "at_ms": 0, "value": -3.0}],  # non rendu
            [{"property": "x", "at_ms": 0, "value": 0.1234}],  # précision
            [{"property": "x", "at_ms": 0, "value": 0.1},
             {"property": "x", "at_ms": 0, "value": 0.2}],     # doublon
            [{"property": "x", "at_ms": i, "value": 0.1}
             for i in range(65)],                               # >64 points
            [{"property": "x", "at_ms": 0, "value": 0.1,
              "inconnu": 1}],
        ]
        for points in cases:
            with self.assertRaises(TextOpsError, msg=str(points)[:60]):
                self.ops(points)  # clip 4000 ms : 4001 = hors clip


if __name__ == "__main__":
    unittest.main()
