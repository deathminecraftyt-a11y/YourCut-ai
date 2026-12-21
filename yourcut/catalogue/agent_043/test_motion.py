import unittest
from .motion import fk_2d, cubic_bezier, path_samples, text_stagger, bar_chart_frames, credits_scroll
class T(unittest.TestCase):
    def test_fk(self):
        pts=fk_2d([10,10],[0,90]); self.assertAlmostEqual(pts[-1][0],10); self.assertAlmostEqual(pts[-1][1],10)
    def test_bezier_ends(self):
        self.assertEqual(cubic_bezier((0,0),(0,1),(1,1),(1,0),0),(0.0,0.0))
        self.assertEqual(cubic_bezier((0,0),(0,1),(1,1),(1,0),1),(1.0,0.0))
    def test_path(self):
        s=path_samples([(0,0),(10,0),(10,10)],3); self.assertEqual(s[0],(0.0,0.0)); self.assertEqual(s[-1],(10.0,10.0))
    def test_text(self):
        r=text_stagger("AB",1.0); self.assertTrue(all(x["opacity"]==1 for x in r))
        self.assertEqual(text_stagger("AB",0.0)[1]["opacity"],0)
    def test_bars(self):
        f=bar_chart_frames([5,10],2); self.assertEqual(f[0],[0,0]); self.assertEqual(f[1],[0.5,1.0])
    def test_credits(self):
        self.assertEqual(credits_scroll(list("abcdef"),1.0,3),["d","e","f"])
if __name__=="__main__": unittest.main()

class T2(unittest.TestCase):
    def test_rig(self):
        from .motion import validate_rig
        r=validate_rig([{"name":"hips","parent":None,"length":1},{"name":"arm","parent":"hips","length":2}])
        self.assertEqual(r["roots"],["hips"])
        with self.assertRaises(ValueError):
            validate_rig([{"name":"a","parent":"b"},{"name":"b","parent":"a"}])
    def test_fk3d(self):
        from .motion import fk_3d
        pts=fk_3d([10],[(0,90)]); self.assertAlmostEqual(pts[-1][2],10); self.assertAlmostEqual(pts[-1][0],0)
    def test_title_lower_donut(self):
        from .motion import title_animation, lower_third_layout, donut_fractions
        self.assertEqual(title_animation("T",1.0)["opacity"],1)
        lt=lower_third_layout("Nlox","Créateur",1.0); self.assertEqual(lt["x"],96); self.assertEqual(lt["opacity"],1)
        self.assertEqual(donut_fractions([1,3]),[(0.0,0.25),(0.25,1.0)])
