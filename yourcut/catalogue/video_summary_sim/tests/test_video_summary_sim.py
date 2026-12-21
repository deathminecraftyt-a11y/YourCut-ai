"""Tests du prototype « résumé vidéo IA » — logique pure, aucun modèle."""

import copy
import hashlib
import unittest

from yourcut.catalogue.video_summary_sim import contract
from yourcut.catalogue.video_summary_sim.contract import (
    PreparedSummary, Segment, SummaryError, SummaryGate, SummaryPoint,
    SummaryRequest, TranscriptInput, attach_preview, prepare_summary,
    render_preview_fr, summary_from_dict, summary_to_dict,
)
from yourcut.catalogue.video_summary_sim.fixtures import (
    EXPECTED_POINT_IDS, fixture_request, fixture_transcript,
)


def _code(fn):
    try:
        fn()
    except SummaryError as exc:
        return exc.code
    raise AssertionError("aucun refus levé")


class TestPreparation(unittest.TestCase):
    def setUp(self):
        self.transcript = fixture_transcript()
        self.summary = prepare_summary(self.transcript, fixture_request())

    def test_selection_extractive_chronologique(self):
        self.assertEqual(
            tuple(p.segment_id for p in self.summary.points), EXPECTED_POINT_IDS)
        by_id = {s.segment_id: s for s in self.transcript.segments}
        for point in self.summary.points:  # aucun texte inventé
            self.assertEqual(point.quote, by_id[point.segment_id].text)
            self.assertEqual(
                (point.start_ms, point.end_ms),
                (by_id[point.segment_id].start_ms,
                 by_id[point.segment_id].end_ms))

    def test_deterministe(self):
        again = prepare_summary(fixture_transcript(), fixture_request())
        self.assertEqual(again, self.summary)
        self.assertEqual(again.summary_hash, self.summary.summary_hash)

    def test_budget_caracteres_reduit_les_points(self):
        summary = prepare_summary(
            self.transcript, SummaryRequest(max_points=5, max_total_chars=60))
        self.assertLess(len(summary.points), 5)
        self.assertLessEqual(summary.total_chars, 60)
        self.assertIn("points_reduits_budget", summary.warnings)

    def test_budget_inatteignable_refuse_sans_inventer(self):
        long_only = TranscriptInput(
            "asset_long_001", 10_000, "fr",
            (Segment("seg_long_001", 0, 10_000, "x" * 200, 900),))
        self.assertEqual(
            _code(lambda: prepare_summary(
                long_only, SummaryRequest(max_points=1, max_total_chars=50))),
            "budget_inatteignable")

    def test_segment_trop_long_ignore_avec_avertissement(self):
        transcript = TranscriptInput(
            "asset_mix_001", 20_000, "fr",
            (Segment("seg_long_001", 0, 10_000, "y" * 400, 1000),
             Segment("seg_court_01", 10_000, 20_000, "Point court.", 100)))
        summary = prepare_summary(transcript, SummaryRequest(max_points=2))
        self.assertEqual([p.segment_id for p in summary.points], ["seg_court_01"])
        self.assertIn("segments_trop_longs_ignores", summary.warnings)

    def test_aucune_fonction_publication_ou_application(self):
        for name in ("publish", "apply", "export", "upload", "post"):
            self.assertFalse(hasattr(contract, name), name)


class TestApercuEtGate(unittest.TestCase):
    def setUp(self):
        self.summary = prepare_summary(fixture_transcript(), fixture_request())
        self.preview = attach_preview(
            self.summary, preview_id="preview_demo_001",
            created_at_s=1_000, ttl_s=600)

    def test_apercu_francais_lie_au_hash(self):
        text = render_preview_fr(self.summary)
        self.assertIn("Résumé préparé (simulation, non publié)", text)
        self.assertIn("[00:08–00:20]", text)
        self.assertIn(self.summary.summary_hash, text)
        self.assertEqual(
            self.preview.preview_hash,
            hashlib.sha256(text.encode("utf-8")).hexdigest())
        self.assertEqual(self.preview.summary_hash, self.summary.summary_hash)

    def test_apercu_paragraphe(self):
        summary = prepare_summary(
            fixture_transcript(),
            SummaryRequest(max_points=2, style="paragraphe"))
        text = render_preview_fr(summary)
        self.assertNotIn("\n- [", text)
        self.assertIn("Style : paragraphe", text)

    def test_approbation_et_recu_usage_unique(self):
        gate = SummaryGate()
        receipt = gate.approve(
            self.summary, self.preview,
            seen_preview_hash=self.preview.preview_hash, now_s=1_100)
        self.assertEqual(receipt.scope, "prepared_only")
        self.assertEqual(gate.verify_and_consume(receipt), receipt)
        self.assertEqual(_code(lambda: gate.verify_and_consume(receipt)),
                         "recu_deja_utilise")

    def test_approbation_sans_apercu_vu_refusee(self):
        gate = SummaryGate()
        self.assertEqual(
            _code(lambda: gate.approve(
                self.summary, self.preview,
                seen_preview_hash="0" * 64, now_s=1_100)),
            "apercu_non_vu")

    def test_apercu_expire_refuse(self):
        gate = SummaryGate()
        self.assertEqual(
            _code(lambda: gate.approve(
                self.summary, self.preview,
                seen_preview_hash=self.preview.preview_hash, now_s=1_601)),
            "apercu_expire")

    def test_apercu_d_un_autre_resume_refuse(self):
        other = prepare_summary(
            fixture_transcript(), SummaryRequest(max_points=1))
        gate = SummaryGate()
        self.assertEqual(
            _code(lambda: gate.approve(
                other, self.preview,
                seen_preview_hash=self.preview.preview_hash, now_s=1_100)),
            "apercu_non_lie")

    def test_recu_inconnu_refuse(self):
        gate = SummaryGate()
        receipt = gate.approve(
            self.summary, self.preview,
            seen_preview_hash=self.preview.preview_hash, now_s=1_100)
        self.assertEqual(
            _code(lambda: SummaryGate().verify_and_consume(receipt)),
            "recu_inconnu")


class TestRefusFailClosed(unittest.TestCase):
    def setUp(self):
        self.transcript = fixture_transcript()
        self.summary = prepare_summary(self.transcript, fixture_request())
        self.payload = summary_to_dict(self.summary)

    def test_aller_retour_dict(self):
        self.assertEqual(
            summary_from_dict(copy.deepcopy(self.payload), self.transcript),
            self.summary)

    def test_cle_inconnue_refusee(self):
        payload = copy.deepcopy(self.payload)
        payload["command"] = "rm -rf /"
        self.assertEqual(
            _code(lambda: summary_from_dict(payload, self.transcript)),
            "cles_invalides")

    def test_citation_hallucinee_refusee(self):
        payload = copy.deepcopy(self.payload)
        payload["points"][0]["quote"] = "Texte jamais prononcé dans la vidéo."
        self.assertEqual(
            _code(lambda: summary_from_dict(payload, self.transcript)),
            "citation_hallucinee")

    def test_horodatage_divergent_refuse(self):
        payload = copy.deepcopy(self.payload)
        payload["points"][0]["start_ms"] += 1
        self.assertEqual(
            _code(lambda: summary_from_dict(payload, self.transcript)),
            "horodatage_divergent")

    def test_segment_cite_inconnu_refuse(self):
        payload = copy.deepcopy(self.payload)
        payload["points"][0]["segment_id"] = "seg_inconnu_99"
        self.assertEqual(
            _code(lambda: summary_from_dict(payload, self.transcript)),
            "citation_inconnue")

    def test_hash_falsifie_refuse(self):
        payload = copy.deepcopy(self.payload)
        payload["summary_hash"] = "0" * 64
        self.assertEqual(
            _code(lambda: summary_from_dict(payload, self.transcript)),
            "hash_incoherent")

    def test_source_divergente_refusee(self):
        other = TranscriptInput(
            "asset_autre_001", 60_000, "fr-BE", self.transcript.segments)
        self.assertEqual(
            _code(lambda: summary_from_dict(
                copy.deepcopy(self.payload), other)),
            "source_divergente")

    def test_types_non_hashables_refuses_proprement(self):
        # Régression critic-loop : TypeError ne doit pas fuiter.
        self.assertEqual(
            _code(lambda: SummaryRequest(style=["points"])), "style_invalide")
        payload = copy.deepcopy(self.payload)
        payload["warnings"] = [["x"]]
        self.assertEqual(
            _code(lambda: summary_from_dict(payload, self.transcript)),
            "avertissement_invalide")
        payload = copy.deepcopy(self.payload)
        payload["points"][0]["start_ms"] = True
        self.assertEqual(
            _code(lambda: summary_from_dict(payload, self.transcript)),
            "horodatage_divergent")

    def test_citation_dupliquee_et_ordre_refuses(self):
        point = self.summary.points[0]
        self.assertEqual(
            _code(lambda: PreparedSummary(
                self.summary.asset_id, self.summary.language, "points",
                (point, point), self.summary.source_hash)),
            "citation_dupliquee")
        reversed_points = tuple(reversed(self.summary.points))
        self.assertEqual(
            _code(lambda: PreparedSummary(
                self.summary.asset_id, self.summary.language, "points",
                reversed_points, self.summary.source_hash)),
            "ordre_non_chronologique")


class TestBornesSegments(unittest.TestCase):
    def test_chevauchement_refuse_touche_autorise(self):
        self.assertEqual(
            _code(lambda: TranscriptInput(
                "asset_demo_001", 20_000, "fr",
                (Segment("seg_aaa_001", 0, 10_000, "A."),
                 Segment("seg_bbb_001", 9_999, 20_000, "B.")))),
            "segment_chevauchement")
        ok = TranscriptInput(
            "asset_demo_001", 20_000, "fr",
            (Segment("seg_aaa_001", 0, 10_000, "A."),
             Segment("seg_bbb_001", 10_000, 20_000, "B.")))
        self.assertEqual(len(ok.segments), 2)

    def test_hors_duree_et_vide_refuses(self):
        self.assertEqual(
            _code(lambda: TranscriptInput(
                "asset_demo_001", 5_000, "fr",
                (Segment("seg_aaa_001", 0, 10_000, "A."),))),
            "segment_hors_duree")
        self.assertEqual(
            _code(lambda: TranscriptInput("asset_demo_001", 5_000, "fr", ())),
            "segments_vides")

    def test_temps_flottant_ou_bool_refuse(self):
        self.assertEqual(
            _code(lambda: Segment("seg_aaa_001", 0.0, 1_000, "A.")),
            "type_invalide")
        self.assertEqual(
            _code(lambda: Segment("seg_aaa_001", True, 1_000, "A.")),
            "type_invalide")

    def test_asset_chemin_ou_url_refuse(self):
        for bad in ("/home/user/video.mp4", "https://example.com/v", ".."):
            self.assertEqual(
                _code(lambda bad=bad: TranscriptInput(
                    bad, 5_000, "fr",
                    (Segment("seg_aaa_001", 0, 1_000, "A."),))),
                "identifiant_invalide")

    def test_texte_controle_bidi_et_vide_refuses(self):
        self.assertEqual(
            _code(lambda: Segment("seg_aaa_001", 0, 1_000, "A\u202eB")),
            "texte_controle")
        self.assertEqual(
            _code(lambda: Segment("seg_aaa_001", 0, 1_000, "   ")),
            "texte_vide")

    def test_langue_importance_style_bornes(self):
        self.assertEqual(
            _code(lambda: TranscriptInput(
                "asset_demo_001", 5_000, "und",
                (Segment("seg_aaa_001", 0, 1_000, "A."),))),
            "langue_invalide")
        self.assertEqual(
            _code(lambda: Segment("seg_aaa_001", 0, 1_000, "A.", 1001)),
            "borne_depassee")
        self.assertEqual(
            _code(lambda: SummaryRequest(style="tweet")), "style_invalide")
        self.assertEqual(
            _code(lambda: SummaryRequest(max_points=21)), "borne_depassee")
        self.assertEqual(
            _code(lambda: SummaryRequest(max_total_chars=49)), "borne_depassee")

    def test_trop_de_segments_refuse(self):
        segments = tuple(
            Segment(f"seg_{i:05d}", i * 10, i * 10 + 10, "A.")
            for i in range(contract.MAX_SEGMENTS + 1))
        self.assertEqual(
            _code(lambda: TranscriptInput(
                "asset_demo_001", contract.MAX_DURATION_MS, "fr", segments)),
            "borne_depassee")


if __name__ == "__main__":
    unittest.main()
