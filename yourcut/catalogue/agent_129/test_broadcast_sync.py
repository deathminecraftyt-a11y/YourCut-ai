import unittest
from .broadcast_sync import (BroadcastError, Take, compare_versions,
                            conform_edl, conform_xml, format_timecode,
                            ltc_offset, parse_timecode, select_best_takes,
                            sync_external, sync_recorders)

EDL = """TITLE: TEST
FCM: NON-DROP FRAME
001  REEL001 V     C        01:00:00:00 01:00:05:00 00:00:00:00 00:00:05:00
002  REEL002 V     C        02:00:00:00 02:00:03:00 00:00:05:00 00:00:08:00
003  MISSING V     C        03:00:00:00 03:00:02:00 00:00:08:00 00:00:10:00
"""
XML = """<xmeml><sequence><media><video><track>
<clipitem name="REEL001" start="0" end="125" in="90000" out="90125"/>
<clipitem name="REEL002" start="125" end="200" in="180000" out="180075"/>
</track></video></media></sequence></xmeml>"""
ASSETS = [{"id": "a1", "reel": "REEL001", "name": "prise1"},
          {"id": "a2", "reel": "REEL002", "name": "prise2"}]


class TC(unittest.TestCase):
    def test_parse_format(self):
        self.assertEqual(parse_timecode("01:00:00:00", 25), 90000)
        self.assertEqual(format_timecode(90000, 25), "01:00:00:00")
        for f in (0, 1, 1799, 1800, 107892, 200000):
            tc = format_timecode(f, 29.97, drop=True)
            self.assertEqual(parse_timecode(tc, 29.97), f, tc)
        self.assertEqual(parse_timecode("00:01:00;02", 29.97), 1800)
    def test_invalid(self):
        for tc, fps in [("00:00:00:25", 25), ("00:60:00:00", 25),
                        ("00:01:00;00", 29.97), ("x", 25), ("00:00:00:00", 0)]:
            with self.assertRaises(BroadcastError):
                parse_timecode(tc, fps)


class Sync(unittest.TestCase):
    def test_ltc_drift(self):
        r = ltc_offset("01:00:00:00", "00:00:00:00", 25,
                       drift_ppm=100, duration_s=3600)
        self.assertEqual(r["offset_frames"], -90000)
        self.assertTrue(r["needs_resync"])  # 9 frames/h
    def test_external_overlap(self):
        out = sync_external(
            [{"id": "b", "source_tc": "01:00:04:00", "duration_frames": 50},
             {"id": "a", "source_tc": "01:00:00:00", "duration_frames": 125}],
            "01:00:00:00", 25)
        self.assertEqual([c["id"] for c in out], ["a", "b"])
        self.assertTrue(out[1]["overlaps_previous"])
    def test_recorders(self):
        r = sync_recorders(
            [{"id": "cam", "start_tc": "01:00:00:00", "duration_frames": 2500},
             {"id": "snd", "start_tc": "01:00:02:00", "duration_frames": 2000,
              "drift_ppm": 600}], 25)
        self.assertEqual(r["recorders"][1]["offset_frames"], 50)
        self.assertEqual(r["common_window"], [50, 2050])
        self.assertTrue(r["recorders"][1]["needs_resync"])
        with self.assertRaises(BroadcastError):
            sync_recorders([{"id": "x", "start_tc": "01:00:00:00",
                             "duration_frames": 1}], 25)


class TakesVersions(unittest.TestCase):
    def test_best(self):
        r = select_best_takes([
            Take("t1", "S1", "P1", 1, "ok", 5, 10, -6),
            Take("t2", "S1", "P1", 2, "circled", 3, 10, -6),
            Take("t3", "S1", "P2", 1, "reject", 5, 10, -6)])
        self.assertEqual(r["chosen"]["S1/P1"]["take_id"], "t2")
        self.assertEqual(r["no_usable_take"], ["S1/P2"])
        with self.assertRaises(BroadcastError):
            Take("x", "S", "P", 1, "best")
    def test_compare(self):
        a = [{"id": "c1", "asset": "a1", "start_frames": 0,
              "source_in_frames": 0, "duration_frames": 50},
             {"id": "c2", "asset": "a2", "start_frames": 50,
              "source_in_frames": 0, "duration_frames": 50}]
        b = [{"id": "c1", "asset": "a1", "start_frames": 0,
              "source_in_frames": 5, "duration_frames": 45},
             {"id": "c3", "asset": "a3", "start_frames": 45,
              "source_in_frames": 0, "duration_frames": 50}]
        r = compare_versions(a, b)
        self.assertEqual((r["added"], r["removed"]), (["c3"], ["c2"]))
        self.assertEqual(r["changed"][0]["delta_frames"]["source_in_frames"], 5)
        self.assertTrue(compare_versions(a, a)["identical"])


class Conform(unittest.TestCase):
    def test_edl(self):
        r = conform_edl(EDL, ASSETS, 25, handles_frames=12)
        self.assertEqual(len(r["plan"]), 2)
        self.assertEqual(r["unmatched"][0]["reel"], "MISSING")
        self.assertFalse(r["complete"])
        self.assertEqual(r["plan"][0]["source_in_frames"], 90000 - 12)
    def test_xml_and_xxe(self):
        r = conform_xml(XML, ASSETS, 25)
        self.assertTrue(r["complete"])
        self.assertEqual(r["plan"][1]["asset_id"], "a2")
        with self.assertRaises(BroadcastError):
            conform_xml('<!DOCTYPE x [<!ENTITY e "x">]><x/>', ASSETS, 25)
        with self.assertRaises(BroadcastError):
            conform_edl("001 BAD\n", ASSETS, 25)


if __name__ == "__main__":
    unittest.main()
