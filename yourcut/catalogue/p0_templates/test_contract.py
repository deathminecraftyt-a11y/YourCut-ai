"""Tests logique pure du contrat P0 templates Quantum Effets.

Aucun moteur, aucun fichier : on prouve la validation des paramètres,
le plan QA frame, l'acceptation/refus d'un résultat et les ressorts.
Un résultat « parfait » ici est synthétique — il ne prouve aucun rendu.
"""
import math
import unittest

from yourcut.catalogue.p0_templates.contract import (
    SCHEMA_RESULT, TEMPLATES, TemplateContractError, build_render_request,
    plan_qa_frames, spring_progress, validate_asset_id,
    validate_render_result,
)


def make_request(**overrides):
    kwargs = dict(template_id="title-royal-center",
                  props={"title": "Bonjour Quantum"},
                  output_asset_id="out-1")
    kwargs.update(overrides)
    return build_render_request(**kwargs)


def make_result(request, **overrides):
    result = {
        "schema": SCHEMA_RESULT,
        "output_asset_id": request["output_asset_id"],
        "fingerprint": request["fingerprint"],
        "width": request["canvas_px"][0],
        "height": request["canvas_px"][1],
        "fps": request["fps"],
        "frame_count": request["frame_count"],
        "qa_frames": [
            {"label": q["label"], "frame_index": q["frame_index"],
             "asset_id": f"qa-{q['label']}"}
            for q in request["qa_frames"]
        ],
        "measurements": {
            "median_frame_diff": 0.42,
            "frozen_frame_ratio": 0.10,
            "longest_frozen_s": 0.2,
            "min_contrast_ratio": 7.0,
            "min_secondary_text_px_1080": 44,
        },
    }
    result.update(overrides)
    return result


class CatalogueTest(unittest.TestCase):
    def test_six_templates_mirror_json(self):
        self.assertEqual(sorted(TEMPLATES), [
            "lower-third-royal-glass", "lower-third-royal-pill",
            "outro-royal-credits", "outro-royal-cta",
            "title-royal-center", "title-royal-chapter"])
        for spec in TEMPLATES.values():
            bounds = spec["duration_frames_at_30fps"]
            self.assertLessEqual(bounds["min"], bounds["default"])
            self.assertLessEqual(bounds["default"], bounds["max"])
            self.assertTrue(any(req for req, _ in spec["props"].values()))

    def test_every_template_builds_with_required_props_only(self):
        for template_id, spec in TEMPLATES.items():
            props = {name: "x" * min(3, max_chars)
                     for name, (req, max_chars) in spec["props"].items()
                     if req}
            request = build_render_request(
                template_id=template_id, props=props,
                output_asset_id="out-x")
            self.assertEqual(request["status"],
                             "contract_only_not_rendered")
            self.assertEqual(request["template_id"], template_id)


class AssetIdTest(unittest.TestCase):
    def test_accepts_opaque_ids(self):
        for value in ("out-1", "A_b-2", "a" * 128):
            self.assertEqual(validate_asset_id(value), value)

    def test_rejects_paths_urls_and_traversal(self):
        for value in ("../etc/passwd", "/tmp/x.mp4", "a/b", "a\\b",
                      "https://example.invalid/x", "x.mp4", "", " a",
                      "-leading", "a" * 129, None, 42):
            with self.assertRaises(TemplateContractError, msg=repr(value)):
                validate_asset_id(value)


class RequestTest(unittest.TestCase):
    def test_defaults_and_qa_plan(self):
        request = make_request()
        self.assertEqual(request["canvas_px"], [1920, 1080])
        self.assertEqual(request["frame_count"], 105)  # défaut @30 fps
        self.assertEqual(request["duration_s"], 3.5)
        self.assertEqual(request["compositing"], "standalone")
        self.assertEqual(request["omitted_optional_props"],
                         ["eyebrow", "subtitle"])
        labels = [q["label"] for q in request["qa_frames"]]
        self.assertEqual(labels, ["entrance", "mid", "settle", "exit"])
        indices = [q["frame_index"] for q in request["qa_frames"]]
        self.assertEqual(indices, sorted(indices))
        self.assertEqual(indices[-1], 104)

    def test_fps_conversion_and_portrait(self):
        request = make_request(format_id="portrait_9_16", fps=60,
                               duration_frames_at_30fps=90)
        self.assertEqual(request["canvas_px"], [1080, 1920])
        self.assertEqual(request["frame_count"], 180)
        self.assertEqual(request["duration_s"], 3.0)
        request24 = make_request(fps=24, duration_frames_at_30fps=75)
        self.assertEqual(request24["frame_count"], 60)

    def test_compositing_modes(self):
        lower = build_render_request(
            template_id="lower-third-royal-pill",
            props={"name": "Nlox"}, output_asset_id="out-2")
        self.assertEqual(lower["compositing"], "overlay_alpha")
        over = make_request(input_asset_id="bg-1")
        self.assertEqual(over["compositing"], "composite_over_input")

    def test_fingerprint_deterministic_and_sensitive(self):
        self.assertEqual(make_request()["fingerprint"],
                         make_request()["fingerprint"])
        self.assertNotEqual(
            make_request()["fingerprint"],
            make_request(props={"title": "Autre titre"})["fingerprint"])

    def test_rejects_bad_parameters(self):
        cases = [
            dict(template_id="title-inconnu"),
            dict(template_id="../title-royal-center"),
            dict(format_id="carre"),
            dict(fps=12), dict(fps=True),
            dict(duration_frames_at_30fps=74),
            dict(duration_frames_at_30fps=121),
            dict(duration_frames_at_30fps=105.0),
            dict(output_asset_id="../out"),
            dict(input_asset_id="out-1"),  # sortie == entrée
            dict(reduced_motion="oui"),
            dict(idempotency_key="clé avec espaces"),
            dict(props={"title": "ok", "inconnue": "x"}),
            dict(props={}),                       # requise absente
            dict(props={"title": "   "}),         # requise vide
            dict(props={"title": "x" * 49}),      # > max_chars 48
            dict(props={"title": 42}),
            dict(props={"title": "ligne1\nligne2"}),
            dict(props="pas un objet"),
        ]
        for overrides in cases:
            with self.assertRaises(TemplateContractError, msg=str(overrides)):
                make_request(**overrides)

    def test_props_trimmed_and_optional_empty_omitted(self):
        request = make_request(
            props={"title": "  Titre  ", "subtitle": "  "})
        self.assertEqual(request["props"], {"title": "Titre"})
        self.assertIn("subtitle", request["omitted_optional_props"])


class QaPlanTest(unittest.TestCase):
    def test_short_clip_dedupes(self):
        plan = plan_qa_frames(2, 30)
        indices = [q["frame_index"] for q in plan]
        self.assertEqual(indices, sorted(set(indices)))
        self.assertTrue(all(0 <= i <= 1 for i in indices))

    def test_rejects_bad_counts(self):
        for count, fps in ((0, 30), (-1, 30), (10.5, 30), (True, 30),
                           (10, 12)):
            with self.assertRaises(TemplateContractError):
                plan_qa_frames(count, fps)


class ResultTest(unittest.TestCase):
    def test_perfect_synthetic_result_accepted(self):
        request = make_request()
        verdict = validate_render_result(request, make_result(request))
        self.assertEqual(verdict, {"ok": True, "failures": [], "waived": []})

    def test_missing_measurements_fail_closed(self):
        request = make_request()
        verdict = validate_render_result(
            request, make_result(request, measurements={}))
        self.assertFalse(verdict["ok"])
        self.assertEqual(len(verdict["failures"]), 5)

    def test_each_threshold_enforced(self):
        request = make_request()
        bad = [
            ("median_frame_diff", 0.29), ("frozen_frame_ratio", 0.26),
            ("longest_frozen_s", 0.5), ("min_contrast_ratio", 4.49),
            ("min_secondary_text_px_1080", 39),
            ("median_frame_diff", float("nan")),
        ]
        for name, value in bad:
            result = make_result(request)
            result["measurements"][name] = value
            verdict = validate_render_result(request, result)
            self.assertFalse(verdict["ok"], msg=f"{name}={value}")

    def test_identity_and_geometry_mismatch(self):
        request = make_request()
        for overrides in (dict(output_asset_id="autre"),
                          dict(fingerprint="0" * 64),
                          dict(width=1280), dict(fps=24),
                          dict(frame_count=104), dict(schema="autre")):
            verdict = validate_render_result(
                request, make_result(request, **overrides))
            self.assertFalse(verdict["ok"], msg=str(overrides))

    def test_qa_frames_required_exact_and_distinct(self):
        request = make_request()
        result = make_result(request)
        result["qa_frames"] = result["qa_frames"][:-1]  # exit manquante
        self.assertFalse(validate_render_result(request, result)["ok"])

        result = make_result(request)
        result["qa_frames"][1]["frame_index"] += 1      # mauvais index
        self.assertFalse(validate_render_result(request, result)["ok"])

        result = make_result(request)
        result["qa_frames"][0]["asset_id"] = "../frame.png"
        self.assertFalse(validate_render_result(request, result)["ok"])

        result = make_result(request)
        result["qa_frames"][0]["asset_id"] = request["output_asset_id"]
        self.assertFalse(validate_render_result(request, result)["ok"])

    def test_reduced_motion_waives_density_only(self):
        request = make_request(reduced_motion=True)
        result = make_result(request, measurements={
            "min_contrast_ratio": 7.0,
            "min_secondary_text_px_1080": 44})
        verdict = validate_render_result(request, result)
        self.assertTrue(verdict["ok"])
        self.assertEqual(sorted(verdict["waived"]),
                         ["frozen_frame_ratio", "longest_frozen_s",
                          "median_frame_diff"])
        result["measurements"]["min_contrast_ratio"] = 2.0
        self.assertFalse(validate_render_result(request, result)["ok"])


class SpringTest(unittest.TestCase):
    def test_starts_at_zero_and_settles_to_one(self):
        self.assertEqual(spring_progress(damping=9, stiffness=200, frame=0),
                         0.0)
        late = spring_progress(damping=9, stiffness=200, frame=300)
        self.assertAlmostEqual(late, 1.0, places=3)

    def test_overshoots_like_template_springs(self):
        values = [spring_progress(damping=9, stiffness=200, frame=f)
                  for f in range(0, 60)]
        self.assertGreater(max(values), 1.05)   # overshoot franc
        self.assertTrue(all(math.isfinite(v) for v in values))

    def test_delay_and_fps(self):
        self.assertEqual(spring_progress(damping=11, stiffness=190,
                                         frame=5, delay_frames=12), 0.0)
        at30 = spring_progress(damping=11, stiffness=190, frame=15, fps=30)
        at60 = spring_progress(damping=11, stiffness=190, frame=30, fps=60)
        self.assertAlmostEqual(at30, at60, places=9)

    def test_rejects_invalid(self):
        for kwargs in (dict(damping=0, stiffness=200, frame=1),
                       dict(damping=9, stiffness=-1, frame=1),
                       dict(damping=9, stiffness=200, frame=-1),
                       dict(damping=9, stiffness=200, frame=1, fps=12)):
            with self.assertRaises(TemplateContractError):
                spring_progress(**kwargs)


if __name__ == "__main__":
    unittest.main()
