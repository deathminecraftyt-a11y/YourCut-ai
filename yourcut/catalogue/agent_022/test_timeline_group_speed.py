import copy, unittest
from yourcut.catalogue.agent_022.timeline_group_speed import *

def clip(cid, track="v1", start=0, dur=100, **kw):
    return {"id": cid, "track_id": track, "asset_id": kw.pop("asset_id", "asset_a"),
            "start_ticks": start, "duration_ticks": dur, "source_in_ticks": kw.pop("source_in_ticks", 0),
            "speed": kw.pop("speed", {"num": 1, "den": 1}),
            "properties": kw.pop("properties", {}), "effects": kw.pop("effects", []), **kw}

class T(unittest.TestCase):
    def setUp(self):
        self.clips = [clip("a", start=0, properties={"opacity": 0.5, "gain": -3},
                           effects=[{"id": "fx1", "type": "blur", "params": {"r": 2}}],
                           link_group="g1", sync_offset_ticks=0),
                      clip("b", start=100, link_group="g1", sync_offset_ticks=100),
                      clip("c", track="a1", start=105, asset_id="asset_b",
                           link_group="g1", sync_offset_ticks=100)]
    def test_185_overlap(self):
        self.assertEqual(detect_overlaps(self.clips), [])  # adjacents OK
        bad = [clip("a", start=0), clip("b", start=90), clip("c", track="a1", start=0)]
        self.assertEqual(detect_overlaps(bad), [{"track_id": "v1", "clip_a": "a", "clip_b": "b", "overlap_ticks": 10}])
    def test_185_overlap_non_adjacent(self):
        bad = [clip("a", start=0, dur=300), clip("b", start=100), clip("c", start=200)]
        pairs = {(o["clip_a"], o["clip_b"]) for o in detect_overlaps(bad)}
        self.assertEqual(pairs, {("a", "b"), ("a", "c")})
    def test_186_sync(self):
        self.assertEqual(detect_out_of_sync(self.clips), [{"link_group": "g1", "clip_id": "c", "anchor_id": "a", "drift_ticks": 5}])
        self.assertEqual(detect_out_of_sync(self.clips, tolerance_ticks=5), [])
    def test_187_select(self):
        self.assertEqual(multi_select(self.clips, track_ids=["v1"]), ["a", "b"])
        self.assertEqual(multi_select(self.clips, range_ticks=(150, 300)), ["b", "c"])
        self.assertEqual(multi_select(self.clips, asset_id="asset_b"), ["c"])
    def test_188_group(self):
        out = group_edit(self.clips, ["a", "b"], delta_ticks=0, property_updates={"opacity": 1})
        self.assertEqual([c["properties"]["opacity"] for c in out[:2]], [1, 1])
        with self.assertRaises(ValueError): group_edit(self.clips, ["b"], delta_ticks=-50)
        self.assertEqual(self.clips[1]["start_ticks"], 100)  # entrée intacte
    def test_189_190_copy(self):
        out = copy_properties(self.clips, "a", ["b"], ["opacity"])
        self.assertEqual(out[1]["properties"], {"opacity": 0.5})
        out = copy_effects(self.clips, "a", ["b", "c"])
        self.assertEqual(out[1]["effects"][0]["id"], "fx1@b")
        out[1]["effects"][0]["params"]["r"] = 9
        self.assertEqual(self.clips[0]["effects"][0]["params"]["r"], 2)  # copie profonde
    def test_191_replace(self):
        out = replace_media(self.clips, "a", "asset_new", new_source_duration_ticks=100)
        self.assertEqual((out[0]["asset_id"], out[0]["replaced_from_asset_id"], out[0]["properties"]["opacity"]),
                         ("asset_new", "asset_a", 0.5))
        with self.assertRaises(ValueError): replace_media(self.clips, "a", "x", new_source_duration_ticks=50)
    def test_192_speed(self):
        solo = [clip("a", start=0)]
        self.assertEqual(set_speed(solo, "a", 1, 2)[0]["duration_ticks"], 200)  # ralenti x0.5
        self.assertEqual(set_speed(solo, "a", 2)[0]["duration_ticks"], 50)      # accéléré x2
        with self.assertRaises(ValueError): set_speed(self.clips, "a", 1, 2)     # chevaucherait b
    def test_193_variable(self):
        segs = [{"source_duration_ticks": 100, "speed_num": 1, "speed_den": 2},
                {"source_duration_ticks": 100, "speed_num": 2}]
        m = variable_speed_map(segs)
        self.assertEqual((m["total_source_ticks"], m["total_timeline_ticks"]), (200, 250.0))
        self.assertEqual(source_time_at(segs, 200), 100.0)
        self.assertEqual(source_time_at(segs, 250), 200.0)
        with self.assertRaises(ValueError): source_time_at(segs, 251)

if __name__ == "__main__":
    unittest.main()
