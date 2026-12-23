"""Bounce/stems SoundCraft : validation, QA loudness BS.1770, chemins.

Module disjoint vague2-agent-04 : tests purs (aucun moteur, aucun ffmpeg),
confinement vérifié sur vrai système de fichiers temporaire, symlink inclus.
"""
import os
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.soundcraft_bounce_qa import (
    BounceQaError, compare_measurements, plan_loudness_gain,
    plan_stem_names, qa_loudness, validate_bounce_artifacts,
    validate_bounce_request)


class ValidateRequestTest(unittest.TestCase):
    def test_mix_preset_normalise(self):
        out = validate_bounce_request({
            "mode": "mix", "format": "flac", "bit_depth": 32,
            "loudness_preset": "shorts-youtube",
            "start_s": 1, "end_s": 11.5})
        self.assertEqual(out["loudness_target"]["target_lufs"], -14.0)
        self.assertTrue(out["bit_depth_is_float"])
        self.assertEqual(out["dither"], True)

    def test_stems_preset_refuse_pas_ignore(self):
        # Agent-03 §2.3 : le moteur ignorerait le preset en stems.
        for extra in ({"loudness_preset": "podcast"},
                      {"normalize": True}):
            with self.assertRaises(BounceQaError) as ctx:
                validate_bounce_request({"mode": "stems", **extra})
            self.assertEqual(ctx.exception.code, "unsupported_combination")

    def test_preset_et_normalize_refuses(self):
        with self.assertRaises(BounceQaError):
            validate_bounce_request({"loudness_preset": "podcast",
                                     "normalize": True})

    def test_chemins_libres_refuses(self):
        for key in ("path", "dir", "output_path", "source", "url"):
            with self.assertRaises(BounceQaError) as ctx:
                validate_bounce_request({key: "/etc/passwd"})
            self.assertEqual(ctx.exception.code, "free_path_refused")
            self.assertNotIn("/etc", ctx.exception.message_fr)

    def test_catalogue_strict_sans_coercition(self):
        bad = [
            # mp3 accepté depuis vague 13 (transcodage déclaré) ;
            # ogg toujours hors catalogue fermé.
            {"mode": "master"}, {"format": "ogg"},
            {"bit_depth": 8}, {"bit_depth": "16"}, {"bit_depth": True},
            {"bit_depth": 20},  # moteur retomberait en 24 en silence
            {"loudness_preset": "-14"}, {"loudness_preset": "youtube"},
            {"normalize": 1}, {"fold_down": "mono"},
            {"start_s": -1}, {"start_s": "0"}, {"start_s": float("nan")},
            {"start_s": 5, "end_s": 5}, {"start_s": 6, "end_s": 5},
            {"start_s": 0, "end_s": 4 * 3600 + 1},
            {"tail_s": 2}, {"tracks": ["Kick"]},  # non supportés moteur
        ]
        for params in bad:
            with self.assertRaises(BounceQaError, msg=str(params)):
                validate_bounce_request(params)

    def test_stems_valide_sans_cible(self):
        out = validate_bounce_request({"mode": "stems", "format": "wav",
                                       "bit_depth": "32f"})
        self.assertIsNone(out["loudness_target"])
        self.assertEqual(out["bit_depth"], 32)


class LoudnessQaTest(unittest.TestCase):
    def test_gain_plafonne_true_peak_honnete(self):
        # Quiet + transient chaud (agent-03 §3.2.2) : cible inatteignable.
        plan = plan_loudness_gain(-30.0, -0.5, "shorts-youtube")
        self.assertTrue(plan["limited_by_true_peak"])
        self.assertEqual(plan["applied_gain_db"], -0.5)
        self.assertFalse(plan["within_tolerance"])
        self.assertEqual(plan["predicted_true_peak_dbtp"], -1.0)

    def test_gain_atteint_cible(self):
        plan = plan_loudness_gain(-20.0, -9.0, "podcast")
        self.assertFalse(plan["limited_by_true_peak"])
        self.assertEqual(plan["predicted_lufs"], -16.0)
        self.assertTrue(plan["within_tolerance"])

    def test_silence_jamais_un_pass(self):
        self.assertFalse(plan_loudness_gain(-144.0, -90.0,
                                            "podcast")["applicable"])
        verdict = qa_loudness({"lufs": -80.0, "true_peak_db": -70.0},
                              "shorts-youtube")
        self.assertEqual(verdict["status"], "silent")

    def test_verdicts_preset(self):
        ok = qa_loudness({"lufs": -14.4, "true_peak_db": -1.2},
                         "shorts-youtube", bit_depth=24)
        self.assertEqual(ok["status"], "pass")
        warn = qa_loudness({"lufs": -15.6, "true_peak_db": -1.0},
                           "shorts-youtube")
        self.assertEqual(warn["status"], "warn")
        fail = qa_loudness({"lufs": -20.0, "true_peak_db": -0.2},
                           "broadcast-ebu-r128")
        self.assertEqual(fail["status"], "fail")
        self.assertEqual(fail["target_lufs"], -23.0)

    def test_sans_mesure_ou_sans_preset(self):
        self.assertEqual(qa_loudness({})["status"], "unmeasured")
        self.assertEqual(qa_loudness({"lufs": float("inf"),
                                      "true_peak_db": -1.0})["status"],
                         "unmeasured")
        no_target = qa_loudness({"lufs": -9.0, "true_peak_db": -1.5})
        self.assertEqual(no_target["status"], "pass")
        self.assertIsNone(no_target["target_lufs"])
        self.assertIn("Aucun loudness_preset", no_target["reasons"][0])

    def test_clipping_entier_refuse_float_tolere(self):
        clipped = qa_loudness({"lufs": -14.0, "true_peak_db": -1.0,
                               "peak_db": 0.0}, "shorts-youtube",
                              bit_depth=16)
        self.assertEqual(clipped["status"], "fail")
        floated = qa_loudness({"lufs": -14.0, "true_peak_db": -1.0,
                               "peak_db": 0.0}, "shorts-youtube",
                              bit_depth=32)
        self.assertEqual(floated["status"], "pass")

    def test_re_mesure_fichier(self):
        engine = {"lufs": -14.0, "true_peak_db": -1.1}
        self.assertEqual(compare_measurements(
            engine, {"lufs": -14.2, "true_peak_db": -1.0})["status"],
            "pass")
        self.assertEqual(compare_measurements(
            engine, {"lufs": -15.0, "true_peak_db": -1.0})["status"],
            "fail")
        self.assertEqual(compare_measurements(engine, {})["status"],
                         "unmeasured")


class StemsArtifactsTest(unittest.TestCase):
    def test_noms_homonymes_et_separateurs(self):
        names = plan_stem_names("Mon/Projet", ["Kick", "kick", "../etc",
                                                "Vox"], "wav")
        self.assertEqual(names, ["Mon-Projet - Kick.wav",
                                 "Mon-Projet - kick (2).wav",
                                 "Mon-Projet - etc.wav",
                                 "Mon-Projet - Vox.wav"])
        self.assertEqual(len(set(n.casefold() for n in names)), 4)

    def test_confinement_reel(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            work.mkdir()
            good = work / "bounce.wav"
            good.write_bytes(b"RIFF....")
            out = validate_bounce_artifacts([good], work, mode="mix",
                                            fmt="wav")
            self.assertEqual(out, [good.resolve()])

            outside = Path(tmp) / "dehors.wav"
            outside.write_bytes(b"RIFF....")
            with self.assertRaises(BounceQaError) as ctx:
                validate_bounce_artifacts([outside], work, mode="mix",
                                          fmt="wav")
            self.assertEqual(ctx.exception.code, "free_path_refused")

            link = work / "lien.wav"
            os.symlink(outside, link)
            with self.assertRaises(BounceQaError) as ctx:
                validate_bounce_artifacts([link], work, mode="mix",
                                          fmt="wav")
            self.assertEqual(ctx.exception.code, "free_path_refused")

    def test_part_vide_extension_doublons(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            part = work / "bounce.wav.part"
            part.write_bytes(b"x")
            empty = work / "vide.wav"
            empty.write_bytes(b"")
            wrong = work / "bounce.flac"
            wrong.write_bytes(b"x")
            for files, fmt in (([part], "wav"), ([empty], "wav"),
                               ([wrong], "wav")):
                with self.assertRaises(BounceQaError):
                    validate_bounce_artifacts(files, work, mode="mix",
                                              fmt=fmt)
            stem = work / "a.wav"
            stem.write_bytes(b"x")
            with self.assertRaises(BounceQaError):  # mix != 2 fichiers
                validate_bounce_artifacts([stem, stem], work, mode="mix",
                                          fmt="wav")
            with self.assertRaises(BounceQaError):  # stems doublon
                validate_bounce_artifacts([stem, stem], work,
                                          mode="stems", fmt="wav")
            with self.assertRaises(BounceQaError):  # aucun fichier
                validate_bounce_artifacts([], work, mode="stems",
                                          fmt="wav")


if __name__ == "__main__":
    unittest.main()
