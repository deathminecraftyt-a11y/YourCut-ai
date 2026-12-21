"""Tests du prototype pur « contrat suppression silences IA »."""

import copy
import unittest
from fractions import Fraction

from yourcut.catalogue.silence_cut_sim import (
    SilenceCutError,
    SilenceCutParams,
    SilenceCutSession,
    SilenceSegment,
    preview_silence_cut,
    validate_preview_dict,
)

F = Fraction


def seg(start, end, **kw):
    return SilenceSegment(start, end, **kw)


class PreviewMathTest(unittest.TestCase):
    def test_basic_cut_exact_rationals(self):
        # Silence [2,5), marges 3/20 de chaque côté -> coupe [43/20, 97/20).
        p = preview_silence_cut("asset-1", 10, [seg(2, 5)])
        self.assertEqual(len(p.cuts), 1)
        cut = p.cuts[0]
        self.assertEqual(cut.source_start_s, F(43, 20))
        self.assertEqual(cut.source_end_s, F(97, 20))
        self.assertEqual(cut.removed_s, F(27, 10))
        self.assertEqual(cut.dest_at_s, F(43, 20))
        self.assertEqual(p.removed_s, F(27, 10))
        self.assertEqual(p.duration_after_s, F(73, 10))
        self.assertEqual(
            [(k.source_start_s, k.source_end_s, k.dest_start_s, k.dest_end_s)
             for k in p.keeps],
            [(F(0), F(43, 20), F(0), F(43, 20)),
             (F(97, 20), F(10), F(43, 20), F(73, 10))],
        )
        self.assertEqual(p.skipped, ())
        self.assertFalse(p.to_dict()["applied"])

    def test_two_cuts_dest_mapping(self):
        params = SilenceCutParams(margin_before_s=0, margin_after_s=0)
        p = preview_silence_cut("a", 20, [seg(2, 4), seg(10, 13)], params)
        self.assertEqual([c.dest_at_s for c in p.cuts], [F(2), F(8)])
        self.assertEqual(p.duration_after_s, F(15))
        self.assertEqual(
            [(k.dest_start_s, k.dest_end_s) for k in p.keeps],
            [(F(0), F(2)), (F(2), F(8)), (F(8), F(15))],
        )

    def test_rational_string_inputs(self):
        p = preview_silence_cut(
            "a", "10.5", [seg("1/3", "4/3")],
            SilenceCutParams(margin_before_s="0.1", margin_after_s="1/10"),
        )
        self.assertEqual(p.duration_s, F(21, 2))
        self.assertEqual(p.cuts[0].source_start_s, F(1, 3) + F(1, 10))

    def test_no_segments_is_explicit_noop(self):
        p = preview_silence_cut("a", 10, [])
        self.assertEqual(p.cuts, ())
        self.assertEqual(p.duration_after_s, F(10))
        self.assertEqual(len(p.keeps), 1)

    def test_skipped_reasons(self):
        params = SilenceCutParams(min_silence_s=1, min_confidence="4/5")
        p = preview_silence_cut("a", 30, [
            seg(1, 3, confidence="1/2"),      # confiance insuffisante
            seg(5, F(11, 2)),                 # trop court (< 1 s)
            seg(28, 30),                      # bord final préservé
        ], params)
        self.assertEqual(p.cuts, ())
        self.assertEqual(
            [(s.segment_index, s.reason) for s in p.skipped],
            [(0, "confiance_insuffisante"), (1, "silence_trop_court"),
             (2, "bord_preserve")],
        )

    def test_margins_absorb_segment(self):
        params = SilenceCutParams(margin_before_s=1, margin_after_s=1,
                                  min_silence_s=0)
        p = preview_silence_cut("a", 10, [seg(2, F(7, 2))], params)
        self.assertEqual(p.cuts, ())
        self.assertEqual(p.skipped[0].reason, "marges_absorbent")

    def test_trim_edges_keeps_only_speech_side_margin(self):
        params = SilenceCutParams(trim_edges=True)
        p = preview_silence_cut("a", 10, [seg(0, 3), seg(8, 10)], params)
        # Début : coupe [0, 3-3/20) ; fin : coupe [8+3/20, 10).
        self.assertEqual(
            [(c.source_start_s, c.source_end_s) for c in p.cuts],
            [(F(0), F(57, 20)), (F(163, 20), F(10))],
        )
        self.assertEqual(p.keeps[0].source_start_s, F(57, 20))
        self.assertEqual(p.keeps[0].dest_start_s, F(0))


class FailClosedTest(unittest.TestCase):
    def assert_code(self, code, fn):
        with self.assertRaises(SilenceCutError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)

    def test_float_and_bool_refused(self):
        self.assert_code("type_invalide",
                         lambda: preview_silence_cut("a", 10.0, []))
        self.assert_code("type_invalide", lambda: seg(1.5, 3))
        self.assert_code("type_invalide",
                         lambda: SilenceCutParams(margin_before_s=True))
        self.assert_code("type_invalide",
                         lambda: SilenceCutParams(trim_edges=1))

    def test_asset_id_is_not_a_path(self):
        self.assert_code("asset_id_invalide",
                         lambda: preview_silence_cut("/tmp/x.wav", 10, []))
        self.assert_code("asset_id_invalide",
                         lambda: preview_silence_cut("", 10, []))

    def test_invalid_segments_refused(self):
        self.assert_code("segment_invalide", lambda: seg(3, 3))
        self.assert_code("hors_bornes", lambda: seg(-1, 3))
        self.assert_code("segment_hors_duree",
                         lambda: preview_silence_cut("a", 10, [seg(8, 11)]))
        self.assert_code(
            "segments_chevauchants",
            lambda: preview_silence_cut("a", 20, [seg(2, 6), seg(5, 9)]))
        self.assert_code(  # tangents : fusion à la charge de l'appelant
            "segments_chevauchants",
            lambda: preview_silence_cut("a", 20, [seg(2, 6), seg(6, 9)]))
        self.assert_code(
            "segments_chevauchants",
            lambda: preview_silence_cut("a", 20, [seg(8, 9), seg(2, 3)]))

    def test_params_out_of_bounds_not_clamped(self):
        self.assert_code("hors_bornes",
                         lambda: SilenceCutParams(margin_before_s=6))
        self.assert_code("hors_bornes",
                         lambda: SilenceCutParams(max_removed_ratio=0))
        self.assert_code("hors_bornes",
                         lambda: SilenceCutParams(min_confidence="3/2"))

    def test_empty_result_refused(self):
        params = SilenceCutParams(trim_edges=True, margin_before_s=0,
                                  margin_after_s=0, max_removed_ratio=1)
        self.assert_code("resultat_vide",
                         lambda: preview_silence_cut("a", 10, [seg(0, 10)],
                                                     params))

    def test_removal_ratio_ceiling(self):
        params = SilenceCutParams(margin_before_s=0, margin_after_s=0)
        self.assert_code("ratio_suppression_excede",
                         lambda: preview_silence_cut(
                             "a", 10, [seg(F(1, 4), F(39, 4))], params))

    def test_tiny_keep_fragment_refused(self):
        # Parole de 1/20 s entre deux silences, marges nulles.
        params = SilenceCutParams(margin_before_s=0, margin_after_s=0,
                                  min_keep_s="1/10")
        self.assert_code(
            "fragment_conserve_trop_court",
            lambda: preview_silence_cut(
                "a", 20, [seg(2, 5), seg(F(101, 20), 9)], params))

    def test_giant_rational_refused(self):
        self.assert_code("hors_bornes",
                         lambda: seg("1/99999999999999999999", 3))
        self.assert_code("hors_bornes", lambda: seg(10 ** 30, 10 ** 30 + 1))

    def test_tiny_clip_without_cut_is_valid_noop(self):
        p = preview_silence_cut("a", "1/20", [])
        self.assertEqual(p.duration_after_s, F(1, 20))

    def test_too_many_segments(self):
        many = [seg(2 * i, 2 * i + 1) for i in range(10_001)]
        self.assert_code("trop_de_segments",
                         lambda: preview_silence_cut("a", 30_000, many))


class SerializationTest(unittest.TestCase):
    def test_roundtrip_and_units(self):
        p = preview_silence_cut("asset-1", 10, [seg(2, 5, source="detector")])
        data = p.to_dict()
        self.assertEqual(data["units"]["time"], "s")
        self.assertEqual(data["cuts"][0]["removed_s"], "27/10")
        again = validate_preview_dict(copy.deepcopy(data))
        self.assertEqual(again.fingerprint, p.fingerprint)

    def test_tampered_preview_refused(self):
        data = preview_silence_cut("a", 10, [seg(2, 5)]).to_dict()
        tampered = copy.deepcopy(data)
        tampered["cuts"][0]["source_end_s"] = "99/20"
        with self.assertRaises(SilenceCutError) as ctx:
            validate_preview_dict(tampered)
        self.assertEqual(ctx.exception.code, "apercu_divergent")
        extra = copy.deepcopy(data)
        extra["surprise"] = True
        with self.assertRaises(SilenceCutError) as ctx:
            validate_preview_dict(extra)
        self.assertEqual(ctx.exception.code, "champs_invalides")


class SessionUndoTest(unittest.TestCase):
    def setUp(self):
        self.preview = preview_silence_cut("a", 10, [seg(2, 5)])

    def test_apply_then_undo_restores(self):
        session = SilenceCutSession(self.preview)
        result = session.apply(approved=True,
                               fingerprint=self.preview.fingerprint)
        self.assertEqual(session.state, "applied")
        self.assertEqual(result.duration_after_s, F(73, 10))
        restored = session.undo(undo_token=result.undo_token)
        self.assertEqual(session.state, "undone")
        self.assertEqual(restored.duration_s, F(10))
        self.assertEqual(restored.keeps[0].source_end_s, F(10))
        self.assertEqual(restored.keeps[0].dest_end_s, F(10))

    def test_apply_requires_approval_and_exact_fingerprint(self):
        session = SilenceCutSession(self.preview)
        for kwargs, code in [
            (dict(approved=False, fingerprint=self.preview.fingerprint),
             "approbation_requise"),
            (dict(approved=1, fingerprint=self.preview.fingerprint),
             "approbation_requise"),
            (dict(approved=True, fingerprint="0" * 64),
             "empreinte_divergente"),
        ]:
            with self.assertRaises(SilenceCutError) as ctx:
                session.apply(**kwargs)
            self.assertEqual(ctx.exception.code, code)
            self.assertEqual(session.state, "previewed")  # rien appliqué

    def test_state_machine_refusals(self):
        session = SilenceCutSession(self.preview)
        with self.assertRaises(SilenceCutError) as ctx:
            session.undo(undo_token="undo:x")
        self.assertEqual(ctx.exception.code, "etat_invalide")
        result = session.apply(approved=True,
                               fingerprint=self.preview.fingerprint)
        with self.assertRaises(SilenceCutError):
            session.apply(approved=True,
                          fingerprint=self.preview.fingerprint)
        with self.assertRaises(SilenceCutError) as ctx:
            session.undo(undo_token="undo:faux")
        self.assertEqual(ctx.exception.code, "jeton_undo_invalide")
        self.assertEqual(session.state, "applied")
        session.undo(undo_token=result.undo_token)
        with self.assertRaises(SilenceCutError):
            session.undo(undo_token=result.undo_token)


if __name__ == "__main__":
    unittest.main()
