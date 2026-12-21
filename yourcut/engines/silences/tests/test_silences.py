"""Tests synthétiques auto-editor silences (tâche 35, vague 4).

Signaux générés par ffmpeg lavfi (sine / anullsrc concaténés) : aucun
média réel. On prouve la détection, les marges, le JSON, et surtout que
rien n'est jamais appliqué ni écrit.
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.silences import (CutProposal, SilenceJob, SilenceParams,
                                      SilencesEngine, SilencesError,
                                      parse_silencedetect)

HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
ASSET = "asset_silences_test01"


def make_wav(path, segments):
    """segments: [(kind, secondes)] kind = tone|silence -> wav PCM 48 kHz."""
    args = ["ffmpeg", "-hide_banner", "-y"]
    for kind, dur in segments:
        src = (f"sine=frequency=440:sample_rate=48000:duration={dur}"
               if kind == "tone" else
               f"anullsrc=channel_layout=mono:sample_rate=48000")
        args += ["-f", "lavfi", "-t", str(dur), "-i", src]
    labels = "".join(f"[{i}:a]" for i in range(len(segments)))
    args += ["-filter_complex", f"{labels}concat=n={len(segments)}:v=0:a=1[out]",
             "-map", "[out]", "-c:a", "pcm_s16le", str(path)]
    subprocess.run(args, check=True, capture_output=True)


class ValidationTests(unittest.TestCase):
    def test_asset_id_traversee_refuse(self):
        for bad in ("../secret", "/etc/passwd", "a/b", "", None, 42):
            with self.assertRaises(ValueError):
                SilenceJob(bad)

    def test_params_hors_bornes_refuses(self):
        for kwargs in ({"noise_db": 10}, {"noise_db": -200},
                       {"min_silence_s": 0}, {"min_silence_s": float("nan")},
                       {"margin_s": -1}, {"margin_s": True},
                       {"min_cut_s": float("inf")}):
            with self.assertRaises(ValueError):
                SilenceParams(**kwargs)

    def test_proposition_jamais_pre_approuvee(self):
        base = dict(proposal_id="cut_001", asset_id=ASSET, start_s=1.0,
                    end_s=2.0, silence_start_s=0.9, silence_end_s=2.1,
                    position="internal", reason_fr="test")
        self.assertFalse(CutProposal(**base).applied)
        for override in ({"applied": True}, {"status": "approved"},
                         {"requires_approval": False}):
            with self.assertRaises(ValueError):
                CutProposal(**{**base, **override})

    def test_parse_trailing_sans_end_et_fusion(self):
        stderr = ("[silencedetect @ 0x1] silence_start: 1.0\n"
                  "[silencedetect @ 0x1] silence_end: 2.5 | silence_duration: 1.5\n"
                  "[silencedetect @ 0x1] silence_start: 4.0\n")  # jusqu'à la fin
        self.assertEqual(parse_silencedetect(stderr, 6.0, 0.8),
                         [(1.0, 2.5), (4.0, 6.0)])
        self.assertEqual(parse_silencedetect("", 6.0, 0.8), [])
        self.assertEqual(  # trop court après filtre
            parse_silencedetect("silence_start: 1\nsilence_end: 1.4", 6.0, 0.8), [])


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg absent")
class SyntheticTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def engine_for(self, name="src.wav"):
        return SilencesEngine(self.root, {ASSET: name})

    def test_deux_silences_internes_proposes_pas_appliques(self):
        # tone 1s | silence 2s | tone 1s | silence 1.5s | tone 1s = 6.5s
        make_wav(self.root / "src.wav",
                 [("tone", 1), ("silence", 2), ("tone", 1),
                  ("silence", 1.5), ("tone", 1)])
        before = hashlib.sha256((self.root / "src.wav").read_bytes()).hexdigest()
        files_before = sorted(p.name for p in self.root.iterdir())
        report = self.engine_for().run(SilenceJob(ASSET))
        data = json.loads(report.to_json())  # JSON valide, aller-retour
        print(f"\n[synth] silences={[(s['start_s'], s['end_s']) for s in data['silences']]}"
              f" coupes={[(p['start_s'], p['end_s']) for p in data['proposals']]}"
              f" retiré={data['summary']['removed_s']}s"
              f" estimé={data['summary']['estimated_duration_after_s']}s")
        self.assertEqual(data["schema"], "yourcut.silences.report/1")
        self.assertEqual(data["asset_id"], ASSET)
        self.assertNotIn(str(self.root), report.to_json())  # aucun chemin fuité
        self.assertEqual(len(data["silences"]), 2)
        self.assertAlmostEqual(data["silences"][0]["start_s"], 1.0, delta=0.15)
        self.assertAlmostEqual(data["silences"][0]["end_s"], 3.0, delta=0.15)
        self.assertAlmostEqual(data["silences"][1]["start_s"], 4.0, delta=0.15)
        self.assertAlmostEqual(data["silences"][1]["end_s"], 5.5, delta=0.15)
        self.assertEqual(len(data["proposals"]), 2)
        for p in data["proposals"]:
            self.assertEqual(p["status"], "pending_approval")
            self.assertFalse(p["applied"])
            self.assertTrue(p["requires_approval"])
            self.assertEqual(p["start_ms"], round(p["start_s"] * 1000))
            # marge de respiration 0,12 s conservée des deux côtés
            self.assertAlmostEqual(p["start_s"] - p["silence_start_s"], 0.12, delta=0.02)
            self.assertAlmostEqual(p["silence_end_s"] - p["end_s"], 0.12, delta=0.02)
        self.assertEqual(data["approval"],
                         {"required": True, "applied": False,
                          "status": "pending_approval"})
        self.assertAlmostEqual(data["summary"]["removed_s"], 3.5 - 0.48, delta=0.1)
        self.assertAlmostEqual(data["summary"]["estimated_duration_after_s"],
                               6.5 - data["summary"]["removed_s"], delta=0.05)
        self.assertEqual(len(data["keep_segments"]), 3)
        # rien appliqué, rien écrit, source intacte
        self.assertEqual(hashlib.sha256(
            (self.root / "src.wav").read_bytes()).hexdigest(), before)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), files_before)

    def test_bords_leading_trailing(self):
        make_wav(self.root / "src.wav",
                 [("silence", 1.2), ("tone", 1), ("silence", 1.2)])
        data = self.engine_for().run(SilenceJob(ASSET)).to_dict()
        self.assertEqual([s["position"] for s in data["silences"]],
                         ["leading", "trailing"])
        self.assertEqual(data["proposals"][0]["start_s"], 0.0)
        self.assertAlmostEqual(data["proposals"][1]["end_s"],
                               data["duration_s"], delta=0.05)
        self.assertEqual(len(data["keep_segments"]), 1)

    def test_sans_silence_aucune_proposition(self):
        make_wav(self.root / "src.wav", [("tone", 2)])
        data = self.engine_for().run(SilenceJob(ASSET)).to_dict()
        self.assertEqual(data["silences"], [])
        self.assertEqual(data["proposals"], [])
        self.assertEqual(data["summary"]["removed_s"], 0.0)

    def test_piste_entierement_silencieuse_aucune_coupe(self):
        make_wav(self.root / "src.wav", [("silence", 2)])
        data = self.engine_for().run(SilenceJob(ASSET)).to_dict()
        self.assertEqual(data["silences"][0]["position"], "full")
        self.assertEqual(data["proposals"], [])
        self.assertTrue(any("entièrement silencieuse" in w
                            for w in data["warnings"]))

    def test_silence_court_filtre_par_seuils(self):
        make_wav(self.root / "src.wav",
                 [("tone", 1), ("silence", 0.4), ("tone", 1)])
        strict = self.engine_for().run(SilenceJob(ASSET)).to_dict()
        self.assertEqual(strict["proposals"], [])  # 0,4 s < min 0,8 s
        sensible = self.engine_for().run(SilenceJob(
            ASSET, SilenceParams(min_silence_s=0.2, margin_s=0.05,
                                 min_cut_s=0.1))).to_dict()
        self.assertEqual(len(sensible["proposals"]), 1)

    def test_video_sans_audio_rapport_sans_coupe(self):
        subprocess.run(
            ["ffmpeg", "-hide_banner", "-y", "-f", "lavfi",
             "-i", "testsrc2=size=320x240:rate=30:duration=1",
             "-c:v", "libx264", "-preset", "ultrafast", "-an",
             str(self.root / "src.mp4")], check=True, capture_output=True)
        data = self.engine_for("src.mp4").run(SilenceJob(ASSET)).to_dict()
        self.assertEqual(data["proposals"], [])
        self.assertTrue(any("aucune piste audio" in w for w in data["warnings"]))

    def test_asset_inconnu_et_evasion_refuses(self):
        engine = SilencesEngine(self.root, {"evil": "../outside.wav"})
        with self.assertRaises(SilencesError):
            engine.run(SilenceJob(ASSET))       # inconnu du registre
        with self.assertRaises(SilencesError):
            engine.run(SilenceJob("evil"))      # évasion assets_root


if __name__ == "__main__":
    unittest.main()
