import unittest
from yourcut.mcp.jobs_render import RenderEngine

class RenderEffectsProTest(unittest.TestCase):
    def test_effects_chain(self):
        seg={"duration_s":0.67,"effects":[(k,0.8,{"amplitude_px":20,"frequency_hz":15,"angle_deg":5,"text":"GOJO","opacity":0.8,"font_size":96}) for k in ("punch_zoom","shake","rotation","whip","flash","text_center")]}
        chain=",".join(RenderEngine._video_effects(seg,1080,1920))
        for token in ("eval=frame","sin(2*PI","rotate=","gblur","brightness","drawtext","white@0.80","(h-text_h)*0.46"):
            self.assertIn(token,chain)
if __name__=="__main__":
    unittest.main()

class VelocityCurveUnitsTest(unittest.TestCase):
    def test_setpts_timebase_units_not_inverted(self):
        # Régression 2026-12-22 : TB inversé gelait les clips
        # velocity_curve (« suite de photos » v2 Gojo).
        import pathlib
        # setpts velocity vit dans effect_render (P0-4).
        src = pathlib.Path(__file__).resolve().parents[1].joinpath(
            "effect_render.py").read_text(encoding="utf-8")
        self.assertIn("((PTS-STARTPTS)*TB)", src)
        self.assertNotIn("*(PTS-STARTPTS)/TB", src)
