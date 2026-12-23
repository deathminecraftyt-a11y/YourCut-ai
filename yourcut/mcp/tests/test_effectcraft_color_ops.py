"""Tests vague2-08 : validation/traduction couleur-LUT-reframe.

Ciblés mais réels : bornes des sources (LUMETRI_PARAMS,
validate_effect_params, plan_reframe), traduction ColorOperation,
graphes FFmpeg réels (timeline cover + autonome miroir) et un rendu
FFmpeg minuscule du graphe miroir quand ffmpeg est présent.
"""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.core.operations import validate_effect_params
from yourcut.mcp.craft_adapter_operations import LUMETRI_PARAMS
from yourcut.mcp.effectcraft_color_ops import (
    COLOR_PRESETS,
    ColorGradeRequest,
    ColorMatchRequest,
    EffectcraftColorError,
    LutApplyRequest,
    ReframeRequest,
    catalog,
    legacy_color_intensity_factors,
    parse_unified_request,
    validate_asset_id,
)


class IdEtCheminsTest(unittest.TestCase):
    def test_asset_id_opaque_ok(self):
        self.assertEqual(validate_asset_id("lut_1"), "lut_1")
        self.assertEqual(validate_asset_id("img-2.v3"), "img-2.v3")

    def test_chemins_et_fichiers_refuses(self):
        for bad in ("/tmp/x.cube", "../secret", "a/b", "a\\b",
                    "look.cube", "clip.mp4", "", "avec espace", None, 42):
            with self.assertRaises(EffectcraftColorError, msg=repr(bad)):
                validate_asset_id(bad)

    def test_cle_chemin_refusee_partout(self):
        for payload in (
                {"kind": "lut_apply", "project_id": "p1",
                 "asset_id": "a1", "lut_asset_id": "l1",
                 "lut_path": "/tmp/x.cube"},
                {"kind": "reframe", "mode": "ai_outpaint",
                 "model_path": "/tmp/m.onnx"},
                {"kind": "color_grade", "clip_id": "c1",
                 "values": {"path": "/tmp/x"}}):
            with self.assertRaises(EffectcraftColorError) as ctx:
                parse_unified_request(payload)
            self.assertEqual(ctx.exception.code, "free_path_forbidden")


class CouleurTest(unittest.TestCase):
    def test_preset_resolu_et_surcharge(self):
        req = ColorGradeRequest("clip_1", {"temperature": 20},
                                preset="chaud")
        self.assertEqual(req.values["temperature"], 20.0)
        self.assertEqual(req.values["saturation"], 105.0)
        for preset, values in COLOR_PRESETS.items():
            for name, value in values.items():
                lo, hi = LUMETRI_PARAMS[name]
                self.assertTrue(lo <= value <= hi, (preset, name))

    def test_bornes_lumetri_reelles_sans_clamp(self):
        ColorGradeRequest("c1", {"exposure": 5, "saturation": 0})
        for values in ({"exposure": 5.01}, {"saturation": 201},
                       {"temperature": True}, {"contrast": float("nan")},
                       {"inconnu": 1}):
            with self.assertRaises(EffectcraftColorError, msg=str(values)):
                ColorGradeRequest("c1", values)

    def test_vide_et_section_inconnue_refuses(self):
        with self.assertRaises(EffectcraftColorError):
            ColorGradeRequest("c1")
        with self.assertRaises(EffectcraftColorError):
            ColorGradeRequest("c1", {"contrast": 1}, section="nope")

    def test_traduction_craft_reelle(self):
        op = ColorGradeRequest(
            "clip_1", {"temperature": 10, "saturation": 120}
        ).to_craft_operation()
        self.assertEqual(op.tool, "yourcut.color_update")
        preview = op.preview()
        commands = [c["command_id"] for c in preview.planned_calls]
        self.assertEqual(commands[0], "lumetri.setSection")
        self.assertIn("effects.setParam", commands)

    def test_traduction_timeline_et_gaps_nommes(self):
        req = ColorGradeRequest(
            "clip_1", {"saturation": 150, "contrast": -20,
                       "temperature": 30})
        out = req.to_timeline_effects("fx1")
        self.assertFalse(out["fully_representable_in_timeline"])
        self.assertEqual(len(out["operations"]), 2)
        self.assertTrue(any("temperature" in g for g in out["gaps"]))
        kinds = {op["params"]["effect_kind"]
                 for op in out["operations"]}
        self.assertEqual(kinds, {"saturation", "brightness_contrast"})
        # Chaque op repasse la validation core réelle.
        for op in out["operations"]:
            params = {k: v for k, v in op["params"].items()
                      if k not in ("effect_id", "clip_id",
                                   "effect_kind", "intensity")}
            validate_effect_params(op["params"]["effect_kind"], params)
        sat = next(op for op in out["operations"]
                   if op["params"]["effect_kind"] == "saturation")
        self.assertEqual(sat["params"]["saturation_amount"], 1.5)

    def test_curseur_legacy_honnete(self):
        factors = legacy_color_intensity_factors(0.5)
        self.assertEqual(factors["saturation_factor"], 1.5)
        self.assertAlmostEqual(factors["contrast_factor"], 1.1)
        self.assertFalse(factors["can_desaturate"])
        with self.assertRaises(EffectcraftColorError):
            legacy_color_intensity_factors(1.5)


class LutTest(unittest.TestCase):
    def test_lut_apply_args_registre(self):
        req = parse_unified_request(
            {"kind": "lut_apply", "project_id": "p1", "asset_id": "a1",
             "lut_asset_id": "l1", "intensity": 0.7})
        self.assertIsInstance(req, LutApplyRequest)
        self.assertEqual(req.to_registry_args(), {
            "tool": "yourcut.lut_apply",
            "args": {"project_id": "p1", "asset_id": "a1",
                     "lut_asset_id": "l1", "intensity": 0.7}})

    def test_lut_refus(self):
        for kwargs in ({"intensity": 1.2}, {"intensity": -0.1}):
            with self.assertRaises(EffectcraftColorError):
                LutApplyRequest("p1", "a1", "l1", **kwargs)
        with self.assertRaises(EffectcraftColorError):  # même asset
            LutApplyRequest("p1", "a1", "a1")
        with self.assertRaises(EffectcraftColorError):  # champ inconnu
            parse_unified_request(
                {"kind": "lut_apply", "project_id": "p1",
                 "asset_id": "a1", "lut_asset_id": "l1", "extra": 1})

    def test_color_match_bornes(self):
        req = ColorMatchRequest("p1", "a1", "ref1", at_ms=1000,
                                strength=0.5)
        self.assertEqual(req.to_registry_args()["tool"],
                         "yourcut.color_match_apply")
        for kwargs in ({"at_ms": -1}, {"at_ms": 24 * 3600 * 1000 + 1},
                       {"at_ms": 1.5}, {"strength": 2}):
            with self.assertRaises(EffectcraftColorError, msg=str(kwargs)):
                ColorMatchRequest("p1", "a1", "ref1", **kwargs)
        with self.assertRaises(EffectcraftColorError):
            ColorMatchRequest("p1", "a1", "a1")


class ReframeTest(unittest.TestCase):
    def test_timeline_preset_et_focal(self):
        req = ReframeRequest("timeline_blur_fill",
                             preset="nlox_reframe_blur", focal_x=0.25)
        op = req.to_timeline_effect("clip_1", "fx1")
        self.assertEqual(op["params"]["effect_kind"], "reframe_fill")
        self.assertEqual(op["params"]["reframe_mode"], "blur_fill")
        self.assertEqual(op["params"]["blur_sigma"], 24.0)
        self.assertEqual(op["params"]["focal_x"], 0.25)
        graph = req.timeline_filter_graph(1080, 1920)
        self.assertTrue(any("gblur" in part for part in graph))
        self.assertTrue(any("(iw-ow)*0.2500" in part for part in graph))

    def test_parametres_sans_effet_refuses(self):
        for kwargs in (
                {"mode": "timeline_fill", "blur_sigma": 24},
                {"mode": "blur_mirror", "focal_x": 0.5},
                {"mode": "timeline_blur_fill", "target_w": 1080,
                 "target_h": 1920},
                {"mode": "blur_mirror", "target_w": 1000,
                 "target_h": 1000},
                {"mode": "blur_mirror", "preset": "nlox_reframe_blur"},
                {"mode": "inconnu"},
                {"mode": "blur_cover", "blur_sigma": 0},
                {"mode": "timeline_blur_fill", "focal_y": 1.5}):
            with self.assertRaises(EffectcraftColorError, msg=str(kwargs)):
                ReframeRequest(**kwargs)

    def test_plan_autonome_miroir_reel(self):
        plan = ReframeRequest("blur_mirror").to_reframe_plan(1920, 1080)
        self.assertEqual((plan.target_w, plan.target_h), (1080, 1920))
        self.assertEqual(plan.bg_style, "mirror")
        self.assertGreater(plan.band_h, 0)
        graph = ReframeRequest("blur_mirror").autonomous_filter_complex(
            1920, 1080)
        self.assertIn("vflip", graph)
        self.assertIn("vstack=inputs=3", graph)
        cover = ReframeRequest("blur_cover").autonomous_filter_complex(
            1920, 1080)
        self.assertNotIn("vflip", cover)

    def test_modes_non_interchangeables(self):
        with self.assertRaises(EffectcraftColorError):
            ReframeRequest("blur_mirror").to_timeline_effect("c1", "f1")
        with self.assertRaises(EffectcraftColorError):
            ReframeRequest("timeline_fill").to_reframe_plan(1920, 1080)
        with self.assertRaises(EffectcraftColorError):
            ReframeRequest("ai_outpaint").autonomous_filter_complex(
                1920, 1080)

    def test_outpaint_preflight_sans_chemin(self):
        req = ReframeRequest("ai_outpaint")
        with self.assertRaises(EffectcraftColorError) as ctx:
            req.check_outpaint_available(status={
                "available": False, "kind": None,
                "model_present": False, "runtime": {},
                "model_path": "/secret/modele.onnx",
                "reasons": ["aucun modèle configuré"]})
        self.assertEqual(ctx.exception.code, "outpaint_unavailable")
        self.assertNotIn("/secret", str(ctx.exception))
        ok = req.check_outpaint_available(status={
            "available": True, "kind": "migan_onnx",
            "model_present": True, "runtime": {"onnxruntime": True},
            "model_path": "/secret/modele.onnx", "reasons": []})
        self.assertTrue(ok["available"])
        self.assertNotIn("model_path", ok)
        self.assertFalse(ok["temporal_coherence_guaranteed"])

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg absent")
    def test_rendu_miroir_reel_dimensions(self):
        graph = ReframeRequest(
            "blur_mirror", target_w=180, target_h=320
        ).autonomous_filter_complex(160, 90)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.png"
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi",
                 "-i", "color=c=red:s=160x90:d=0.1",
                 "-filter_complex", graph, "-map", "[vout]",
                 "-frames:v", "1", str(out)],
                check=True, capture_output=True, timeout=60)
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=width,height",
                 "-of", "csv=p=0", str(out)],
                check=True, capture_output=True, text=True, timeout=30)
            self.assertEqual(probe.stdout.strip(), "180,320")


class CatalogueEtParseTest(unittest.TestCase):
    def test_catalogue_bornes_reelles_et_gaps(self):
        cat = catalog()
        self.assertEqual(cat["color_grade"]["params"]["exposure"],
                         list(LUMETRI_PARAMS["exposure"]))
        # Vague 5 : catalogue honnête branché — Lumetri non câblé,
        # couleur timeline réelle nommée avec ses paramètres fins.
        self.assertFalse(cat["color_grade"]["lumetri_wired"])
        self.assertIsNone(cat["color_grade"]["craft_tool"])
        self.assertEqual(cat["color_grade"]["timeline_tool"],
                         "yourcut.color_update")
        self.assertTrue(cat["lut_apply"]["asset_id_only"])
        self.assertEqual(cat["ui_style"]["accent_light"], "#1D4ED8")
        self.assertEqual(cat["ui_style"]["accent_dark"], "#3B82F6")
        self.assertFalse(cat["ui_style"]["mascot"])

    def test_parse_refus(self):
        for payload in ({"kind": "nope"}, {"kind": "reframe"},
                        {"kind": "color_grade", "values": {}},
                        "pas un objet"):
            with self.assertRaises(EffectcraftColorError, msg=repr(payload)):
                parse_unified_request(payload)
        req = parse_unified_request(
            {"kind": "color_grade", "clip_id": "c1",
             "preset": "neutre_plus"})
        self.assertIsInstance(req, ColorGradeRequest)


if __name__ == "__main__":
    unittest.main()


class LumetriCompletTest(unittest.TestCase):
    def test_roues_courbes_hsl_emis_en_setparam(self):
        op = ColorGradeRequest("7", {
            "wheel_shadows": [0.3, -0.2], "wheel_shadows_l": 10,
            "curve_red": [[0, 0], [0.5, 0.6], [1, 1]],
            "hsl_on": True, "hsl_hue": 210, "hsl_sat": 130,
            "look": "Warm Film", "shadow_tint": [0.4, 0.5, 0.6, 1],
        }, section="wheels").to_craft_operation()
        params = {c["caller_params"]["param"]: c["caller_params"]["value"]
                  for c in op.preview().planned_calls
                  if c["command_id"] == "effects.setParam"}
        self.assertEqual(params["wheel_shadows"], [0.3, -0.2])
        self.assertEqual(params["curve_red"][1], [0.5, 0.6])
        self.assertEqual(params["look"], "Warm Film")

    def test_refus_sans_clamp(self):
        for values in ({"wheel_shadows": [0.9, 0.9]},
                       {"curve_luma": [[0.5, 0], [0.5, 1]]},
                       {"hsl_sat_max": 50}, {"input_lut": "/tmp/x.cube"},
                       {"hsl_luma_min": 90, "hsl_luma_max": 10},
                       {"look": "Nope"}, {"hsl_on": 1}):
            with self.assertRaises(EffectcraftColorError, msg=str(values)):
                ColorGradeRequest("7", values)

    def test_catalogue_honnete(self):
        cat = catalog()["color_grade"]
        self.assertFalse(cat["lumetri_wired"])
        self.assertFalse(cat["aces_wired"])
        self.assertFalse(cat["node_graph_wired"])
        self.assertIn("wheel_shadows", cat["wheels"])
