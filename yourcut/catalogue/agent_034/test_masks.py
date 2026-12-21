import unittest
from .masks import validate_mask, contains, flatten, simplify_freehand, plan_mask

class TestMasks(unittest.TestCase):
    def test_rect_circle_ellipse(self):
        r = validate_mask("rectangle", {"x": .1, "y": .1, "width": .5, "height": .4})
        self.assertTrue(contains(r, (.3, .3))); self.assertFalse(contains(r, (.9, .3)))
        c = validate_mask("circle", {"center": [.5, .5], "radius_x": .2})
        self.assertTrue(contains(c, (.5, .65))); self.assertFalse(contains(c, (.75, .5)))
        e = validate_mask("ellipse", {"center": [.5, .5], "radius_x": .4, "radius_y": .1})
        self.assertTrue(contains(e, (.85, .5))); self.assertFalse(contains(e, (.5, .75)))
    def test_polygon_freehand_bezier(self):
        p = validate_mask("polygon", {"points": [[0,0],[1,0],[.5,1]]})
        self.assertTrue(contains(p, (.5,.3))); self.assertFalse(contains(p, (.05,.9)))
        raw = [(i/50, .5+.3*((i/50-.5)**2)*4) for i in range(51)] + [(.5,0)]
        self.assertLess(len(simplify_freehand(raw, .01)), len(raw))
        f = validate_mask("freehand", {"points": [[0,0],[.5,.02],[1,0],[1,1],[0,1]], "tolerance": .05})
        self.assertTrue(contains(f, (.5,.5)))
        b = validate_mask("bezier", {"vertices": [
            {"anchor":[.5,0],"in":[.2,0],"out":[.8,0]},
            {"anchor":[1,.5],"in":[1,.2],"out":[1,.8]},
            {"anchor":[.5,1],"in":[.8,1],"out":[.2,1]},
            {"anchor":[0,.5],"in":[0,.8],"out":[0,.2]}]})
        self.assertTrue(contains(b, (.5,.5))); self.assertFalse(contains(b, (.02,.02)))
        self.assertGreaterEqual(len(flatten(b)), 12)
    def test_validation_and_plan(self):
        with self.assertRaises(ValueError): validate_mask("rectangle", {"x":0,"y":0,"width":0,"height":1})
        with self.assertRaises(ValueError): validate_mask("polygon", {"points":[[0,0],[1,1]]})
        with self.assertRaises(ValueError): plan_mask("../x", "circle", {"center":[.5,.5],"radius_x":.2})
        plan = plan_mask("asset_1", "circle", {"center":[.5,.5],"radius_x":.2,"feather":.02})
        self.assertTrue(plan["approval_required"]); self.assertFalse(plan["render_proven"])

if __name__ == "__main__":
    unittest.main()
