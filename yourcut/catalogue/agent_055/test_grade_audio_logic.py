import unittest
from .grade_audio_logic import (temporal_denoise, color_mask, selective_sharpen,
    tracked_correction, grade_version_create, grade_version_diff,
    audio_import_plan, voice_recording_plan, analyze_voice_take,
    mic_capture_plan, multitrack_record_plan)

class TestGradeAudio(unittest.TestCase):
    def test_temporal_denoise_blends_noise_protects_motion(self):
        f1=[(100,100,100),(0,0,0)]; f2=[(110,90,100),(255,255,255)]
        r=temporal_denoise([f1,f2],2,strength=0.5)
        self.assertEqual(r["frames"][1][0],(105,95,100))
        self.assertEqual(r["frames"][1][1],(255,255,255))  # mouvement protégé
        self.assertEqual((r["blended_pixels"],r["motion_protected_pixels"]),(1,1))
    def test_color_mask_red_only(self):
        r=color_mask([(255,0,0),(0,255,0),(128,128,128)],3,0,60)
        self.assertEqual(r["weights"],[1.0,0.0,0.0]); self.assertEqual(r["selected"],1)
    def test_selective_sharpen_masked(self):
        px=[(100,100,100)]*4+[(200,200,200)]+[(100,100,100)]*4
        r=selective_sharpen(px,3,amount=1.0,mask_weights=[0]*4+[1]+[0]*4)
        self.assertGreater(r["pixels"][4][0],200); self.assertEqual(r["pixels"][0],(100,100,100))
        self.assertEqual(r["touched"],1)
    def test_tracked_correction_interpolates(self):
        r=tracked_correction([(0,0,0),(10,20,10)],11)
        self.assertEqual(r["offsets"][5],(10.0,5.0)); self.assertEqual(r["offsets"][10],(20.0,10.0))
    def test_grade_versions_immutable_and_diff(self):
        params={"exposure":0.5}; v=grade_version_create([],"v1",params); params["exposure"]=9
        self.assertEqual(v[0]["params"]["exposure"],0.5)
        v=grade_version_create(v,"v2",{"exposure":1.0,"contrast":10})
        self.assertEqual(set(grade_version_diff(v,"v1","v2")),{"exposure","contrast"})
        with self.assertRaises(ValueError): grade_version_create(v,"v1",{})
    def test_audio_import_plan(self):
        p=audio_import_plan("asset_1","WAV",44100,2,12.5)
        self.assertTrue(p["resample_needed"]); self.assertEqual(p["approval"],"enhanced")
        with self.assertRaises(ValueError): audio_import_plan("../x","wav",48000,2,1)
        with self.assertRaises(ValueError): audio_import_plan("a","exe",48000,2,1)
    def test_voice_plan_and_qa(self):
        p=voice_recording_plan("trk_voix",10.0,preroll_s=2.0,punch_out_s=20.0)
        self.assertEqual(p["capture_start_s"],8.0); self.assertFalse(p["keeps_preroll_audio"])
        ok=analyze_voice_take([0.5,-0.5]*4800)
        self.assertTrue(ok["qa_ok"]); self.assertAlmostEqual(ok["peak_dbfs"],-6.02,places=1)
        self.assertFalse(analyze_voice_take([0.0]*100)["qa_ok"])
    def test_mic_blocked_without_permission_or_approval(self):
        self.assertFalse(mic_capture_plan("mic_1")["ready"])
        self.assertTrue(mic_capture_plan("mic_1",True,True)["ready"])
    def test_multitrack_conflicts(self):
        tracks=[{"track_id":"a","kind":"audio","armed":True,"input_channel":1},
                {"track_id":"b","kind":"audio","armed":True,"input_channel":2},
                {"track_id":"c","kind":"audio","armed":False,"input_channel":1}]
        self.assertEqual(multitrack_record_plan(tracks)["armed_track_ids"],["a","b"])
        bad=[dict(tracks[0]),{"track_id":"b","kind":"audio","armed":True,"input_channel":1}]
        with self.assertRaises(ValueError): multitrack_record_plan(bad)
    def test_invalid_inputs(self):
        with self.assertRaises(ValueError): temporal_denoise([[(0,0,0)]],1)
        with self.assertRaises(ValueError): tracked_correction([(5,0,0)],5)
        with self.assertRaises(ValueError): voice_recording_plan("t",10,punch_out_s=5)

if __name__=="__main__": unittest.main()
