import unittest
from .edit_ops import *
def base():
    return [Clip("a","asset1","V1",0,100,10,1000),
            Clip("b","asset2","V1",100,100,0,1000),
            Clip("c","asset3","V1",200,100,0,1000)]
def by(clips,i): return [x for x in clips if x.clip_id==i][0]
class T(unittest.TestCase):
    def test_split_frame(self):
        o=split_at_frame(base(),"a",40,"a2")
        self.assertEqual((by(o,"a").duration_frames,by(o,"a2").start_frame,by(o,"a2").source_in_frame),(40,40,50))
    def test_timecode(self):
        self.assertEqual(parse_timecode("00:01:02:12",25),(62*25)+12)
        self.assertEqual(format_timecode(62*25+12,25),"00:01:02:12")
        with self.assertRaises(ValueError): parse_timecode("00:00:00:25",25)
        o=split_at_timecode(base(),"b","00:00:06:00",25,"b2")  # frame 150
        self.assertEqual(by(o,"b2").start_frame,150)
    def test_ripple_out_and_in(self):
        o=ripple_trim(base(),"a","out",10)
        self.assertEqual((by(o,"a").duration_frames,by(o,"b").start_frame,by(o,"c").start_frame),(110,110,210))
        o=ripple_trim(base(),"a","in",10)
        self.assertEqual((by(o,"a").start_frame,by(o,"a").duration_frames,by(o,"a").source_in_frame,by(o,"b").start_frame),(0,90,20,90))
    def test_roll(self):
        o=roll(base(),"a","b",10)
        self.assertEqual((by(o,"a").duration_frames,by(o,"b").start_frame,by(o,"b").duration_frames,by(o,"b").source_in_frame),(110,110,90,10))
    def test_slip(self):
        o=slip(base(),"b",15)
        self.assertEqual((by(o,"b").start_frame,by(o,"b").source_in_frame),(100,15))
        with self.assertRaises(ValueError): slip(base(),"a",-20)
    def test_slide(self):
        o=slide(base(),"b",10)
        self.assertEqual((by(o,"a").duration_frames,by(o,"b").start_frame,by(o,"c").start_frame,by(o,"c").duration_frames),(110,110,210,90))
    def test_insert_inside(self):
        o=insert(base(),Clip("n","asset9","V1",50,20))
        self.assertEqual(by(o,"n").start_frame,50)
        self.assertEqual(by(o,"a__r").start_frame,70); self.assertEqual(by(o,"b").start_frame,120)
    def test_replace(self):
        o=replace_clip(base(),"b","asset9",30,1000)
        self.assertEqual((by(o,"b").asset_id,by(o,"b").start_frame,by(o,"b").duration_frames,by(o,"b").source_in_frame),("asset9",100,100,30))
    def test_overwrite_straddle(self):
        o=overwrite(base(),Clip("n","asset9","V1",50,100))
        self.assertEqual(by(o,"a").duration_frames,50)
        self.assertEqual(by(o,"c").start_frame,200)  # c intact, b écrasé
        self.assertEqual((by(o,"b").start_frame,by(o,"b").duration_frames),(150,50))
        o2=overwrite(base(),Clip("n","asset9","V1",50,200))
        self.assertEqual((by(o2,"c").start_frame,by(o2,"c").duration_frames),(250,50))
if __name__=="__main__": unittest.main()
