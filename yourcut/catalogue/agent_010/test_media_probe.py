import unittest
from .media_probe import normalize_probe, find_duplicates, search_by_name, search_by_type
RAW={"streams":[
 {"codec_type":"video","codec_name":"h264","width":1920,"height":1080,
  "avg_frame_rate":"30000/1001","side_data_list":[{"rotation":-90}]},
 {"codec_type":"audio","codec_name":"aac","channels":2,
  "channel_layout":"stereo","sample_rate":"48000"}],
 "format":{"duration":"12.5"}}
ASSETS=[{"asset_id":"a1","display_name":"Rush Plage.mp4","kind":"video","format":"mp4","sha256":"ab"*32},
{"asset_id":"a2","display_name":"copie.mp4","kind":"video","format":"mp4","sha256":"sha256:"+"ab"*32},
{"asset_id":"a3","display_name":"Voix off.wav","kind":"audio","format":"wav","sha256":"cd"*32}]
class T(unittest.TestCase):
 def test_probe(self):
  p=normalize_probe(RAW)
  self.assertEqual((p["display_width"],p["display_height"],p["orientation"]),(1080,1920,"portrait"))
  self.assertEqual(p["resolution"],"1080x1920"); self.assertAlmostEqual(p["fps"]["value"],29.97,2)
  self.assertEqual((p["video_codec"],p["audio_codec"],p["duration_s"],p["audio_channels"]),("h264","aac",12.5,2))
 def test_empty(self):
  p=normalize_probe({}); self.assertIsNone(p["orientation"]); self.assertIsNone(p["fps"])
 def test_dup(self):
  self.assertEqual(find_duplicates(ASSETS),[{"sha256":"ab"*32,"asset_ids":["a1","a2"]}])
 def test_search(self):
  self.assertEqual([a["asset_id"] for a in search_by_name(ASSETS,"PLAGE")],["a1"])
  self.assertEqual([a["asset_id"] for a in search_by_type(ASSETS,kind="audio")],["a3"])
  self.assertEqual(len(search_by_type(ASSETS,format="mp4")),2)
  with self.assertRaises(ValueError): search_by_name(ASSETS," ")
if __name__=="__main__": unittest.main()
