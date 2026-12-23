"""SoundCraft session/pistes/clips v2 : défauts corrigés + édition clip/piste.

Moteur réel craft/soundcraft (soundcraft-cli) sur bundle jetable et
asset synthétique ffmpeg. Skip honnête si le binaire est absent.
"""
import pathlib
import subprocess
import tempfile
import unittest

from yourcut.mcp import soundcraft_session_ops as ops
from yourcut.mcp import soundcraft_tools as sc

HAS_ENGINE = sc.find_binary() is not None
HAS_FFMPEG = subprocess.run(
    ["ffmpeg", "-version"], capture_output=True).returncode == 0


class TranslateUnitTest(unittest.TestCase):
    """Corrections prouvées au niveau traduction (sans moteur)."""

    def test_positions_en_secondes(self):
        cmds = ops.expand_operations([
            {"kind": "clip_import", "asset_id": "a", "track_id": 1,
             "at_s": 2.5},
            {"kind": "marker_create", "name": "Drop", "at_s": 2},
            {"kind": "tempo_set", "bpm": 128, "at_s": 2},
            {"kind": "marker_create", "name": "Zéro", "at_s": 0},
        ], {"a": pathlib.Path("/confined/tone.wav")}, None)
        self.assertEqual(cmds[0][1]["at"], {"seconds": 2.5})
        self.assertEqual(cmds[1][1]["at"], {"seconds": 2})
        self.assertEqual(cmds[2][1]["at"], {"seconds": 2})
        self.assertEqual(cmds[3][1]["at"], {"seconds": 0})

    def test_zero_honore(self):
        cmds = ops.expand_operations([
            {"kind": "send_create", "track_id": 1, "slot": 0,
             "bus": "B", "level_db": 0},
            {"kind": "send_update", "track_id": 1, "slot": 0,
             "level_db": 0},
            {"kind": "midi_note_create", "clip_id": 1, "pitch": 60,
             "start_ticks": 0, "channel": 0, "velocity": 1,
             "length_ticks": 1},
            {"kind": "insert_create", "track_id": 1, "slot": 0,
             "plugin_id": "eq_7band"},
        ], {}, None)
        self.assertEqual(cmds[0][1]["level_db"], 0)
        self.assertEqual(cmds[0][1]["slot"], 0)
        # Le moteur attend `db` ; `level_db` était ignoré en silence.
        self.assertEqual(cmds[1], ("mix.send_level",
                                   {"track": 1, "slot": 0, "db": 0}))
        self.assertEqual(cmds[2][1]["channel"], 0)
        self.assertEqual(cmds[2][1]["velocity"], 1)
        self.assertEqual(cmds[3][1]["slot"], 0)

    def test_pan_mono_et_stereo(self):
        mono = ops.pan_commands(1, "Mono", pan=-0.5)
        self.assertEqual(mono, [("mix.pan", {"tracks": [1],
                                             "pan": -0.5, "index": 0})])
        stereo = ops.pan_commands(2, "Stereo", pan=-0.5)
        self.assertEqual([c[1]["pan"] for c in stereo], [-1.0, 0.5])
        centre = ops.pan_commands(2, "Stereo", pan=0)
        self.assertEqual([c[1]["pan"] for c in centre], [-1.0, 1.0])
        explicite = ops.pan_commands(2, "Stereo", pan_left=-0.25,
                                     pan_right=0.75)
        self.assertEqual([c[1]["pan"] for c in explicite],
                         [-0.25, 0.75])

    def test_undo_redo_refuses(self):
        for kind in ("undo", "redo"):
            with self.assertRaises(sc.SoundcraftError):
                ops.validate_operations_v2([{"kind": kind}])

    def test_bit_depth_normalise(self):
        self.assertEqual(ops.normalize_bit_depth("Int24"), 24)
        self.assertEqual(ops.normalize_bit_depth("Float32"), 32)
        self.assertEqual(ops.normalize_bit_depth(16), 16)
        self.assertIsNone(ops.normalize_bit_depth(None))


@unittest.skipUnless(HAS_ENGINE and HAS_FFMPEG,
                     "soundcraft-cli/ffmpeg absent")
class SessionOpsRealEngineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bundle = pathlib.Path(self.tmp.name) / "demo.yourcut"
        self.bundle.mkdir(parents=True)
        tone = self.bundle / "tone.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             "sine=frequency=440:duration=2", "-ar", "48000",
             str(tone)], check=True)
        self.assets = {"a_tone": tone}

    def _apply(self, operations, **kwargs):
        return ops.apply_operations_v2(self.bundle, operations,
                                       self.assets, **kwargs)

    def _session(self):
        return ops.inspect_session_v2(self.bundle)["session"]

    def _track(self, session, track_id):
        return next(t for t in session["tracks"]
                    if t["id"] == track_id)

    def test_session_pistes_clips_bout_en_bout(self):
        created = ops.create_session_v2(
            self.bundle, name="Mix Audit", sample_rate=48000,
            bit_depth=24, replace=False)
        session = created["session"]
        # Défaut 5 : nom demandé conservé (display_name), bit_depth entier.
        self.assertEqual(session["display_name"], "Mix Audit")
        self.assertEqual(session["bit_depth"], 24)
        self.assertTrue(session["session_revision"])

        updated = self._apply([
            {"kind": "track_create", "track_kind": "audio",
             "format": "mono", "name": "Voix"},
            {"kind": "track_create", "track_kind": "audio",
             "format": "stereo", "name": "Musique"},
            {"kind": "track_create", "track_kind": "aux",
             "format": "stereo", "name": "Reverb"},
            {"kind": "bus_create", "name": "ReverbBus",
             "format": "stereo"},
        ])
        voix, musique, aux = (t["id"]
                              for t in updated["session"]["tracks"])

        # Défaut 1 : import à 2,5 s = sample 120000, marqueur/tempo à 2 s.
        updated = self._apply([
            {"kind": "clip_import", "asset_id": "a_tone",
             "track_id": voix, "at_s": 2.5},
            {"kind": "marker_create", "name": "Drop", "at_s": 2},
            {"kind": "tempo_set", "bpm": 128, "at_s": 2},
        ])
        session = updated["session"]
        clip = self._track(session, voix)["clips"][0]
        self.assertEqual(clip["start"], 120000)
        self.assertEqual(clip["length"], 96000)
        self.assertEqual(session["markers"][0]["start"], 96000)
        self.assertEqual(session["tempo"][-1]["bpm"], 128.0)
        self.assertGreater(session["tempo"][-1]["tick"], 0)
        clip_id = clip["id"]

        # Défaut 2 : pan mono OK, pan stéréo = balance largeur préservée.
        updated = self._apply([
            {"kind": "track_mix", "track_id": voix, "pan": -0.5},
            {"kind": "track_mix", "track_id": musique, "pan": -0.5},
        ])
        self.assertEqual(
            self._track(updated["session"], voix)["pan"], [-0.5])
        self.assertEqual(
            self._track(updated["session"], musique)["pan"],
            [-1.0, 0.5])

        # Défauts 3+7 : send level 0 honoré, send_update agit vraiment.
        updated = self._apply([
            {"kind": "track_input", "track_id": aux,
             "input": "ReverbBus"},
            {"kind": "send_create", "track_id": voix, "slot": 0,
             "bus": "ReverbBus", "level_db": 0},
        ])
        send = self._track(updated["session"], voix)["sends"][0]
        self.assertEqual(send["level_db"], 0.0)
        self.assertEqual(send["target"]["name"], "ReverbBus")
        self.assertEqual(
            self._track(updated["session"], aux)["input"]["name"],
            "ReverbBus")
        updated = self._apply([
            {"kind": "send_update", "track_id": voix, "slot": 0,
             "level_db": -6, "pre_fader": True},
        ])
        send = self._track(updated["session"], voix)["sends"][0]
        self.assertEqual(send["level_db"], -6.0)
        self.assertTrue(send["pre_fader"])

        # Édition clip : renommer, mute idempotent, gain, fade.
        self._apply([
            {"kind": "clip_rename", "clip_id": clip_id, "name": "VoxA"},
            {"kind": "clip_mute", "clip_id": clip_id, "muted": True},
            {"kind": "clip_gain", "clip_id": clip_id, "gain_db": -3},
            {"kind": "fade_create", "clip_id": clip_id, "side": "in",
             "length_s": 0.1},
        ])
        again = self._apply([
            {"kind": "clip_mute", "clip_id": clip_id, "muted": True}])
        self.assertTrue(again.get("no_op"))
        clip = self._track(self._session(), voix)["clips"][0]
        self.assertEqual(clip["name"], "VoxA")
        self.assertTrue(clip["muted"])
        self.assertEqual(clip["gain_db"], -3.0)
        self.assertEqual(clip["fade_in"], 4800)
        self._apply([
            {"kind": "clip_mute", "clip_id": clip_id, "muted": False},
            {"kind": "fade_delete", "clip_id": clip_id},
        ])
        clip = self._track(self._session(), voix)["clips"][0]
        self.assertFalse(clip["muted"])
        self.assertEqual(clip["fade_in"], 0)

        # Déplacer vers l'autre piste à 1 s, trimmer, couper à 1,5 s.
        self._apply([{"kind": "clip_move", "clip_id": clip_id,
                      "to_s": 1, "track_id": musique}])
        clip = self._track(self._session(), musique)["clips"][0]
        self.assertEqual((clip["start"], clip["length"]), (48000, 96000))
        self._apply([{"kind": "clip_trim", "clip_id": clip_id,
                      "start_s": 1.25, "end_s": 2.25}])
        clip = self._track(self._session(), musique)["clips"][0]
        self.assertEqual((clip["start"], clip["end"]), (60000, 108000))
        self._apply([{"kind": "clip_split", "clip_id": clip_id,
                      "at_s": 1.75}])
        clips = self._track(self._session(), musique)["clips"]
        self.assertEqual([(c["start"], c["length"]) for c in clips],
                         [(60000, 24000), (84000, 24000)])

        # Dupliquer la 2e moitié 2 fois (contigu), puis supprimer 1 copie.
        second = clips[1]["id"]
        self._apply([{"kind": "clip_duplicate", "clip_id": second,
                      "count": 2}])
        clips = self._track(self._session(), musique)["clips"]
        self.assertEqual([c["start"] for c in clips],
                         [60000, 84000, 108000, 132000])
        self._apply([{"kind": "clip_delete",
                      "clip_id": clips[-1]["id"]}])
        clips = self._track(self._session(), musique)["clips"]
        self.assertEqual([c["start"] for c in clips],
                         [60000, 84000, 108000])

        # Refus avant moteur : recouvrement, split hors clip,
        # plugin/process/input inconnus (révision inchangée).
        revision = ops.session_revision(self.bundle)
        refus = [
            [{"kind": "clip_move", "clip_id": clips[0]["id"],
              "to_s": 1.75}],  # sur la 2e moitié
            [{"kind": "clip_split", "track_id": musique, "at_s": 30}],
            [{"kind": "insert_create", "track_id": voix, "slot": 0,
              "plugin_id": "nope_plugin"}],
            [{"kind": "insert_create", "track_id": voix, "slot": 0,
              "plugin_id": "eq_7band",
              "params": {"high_shelf_gain": 999}}],
            [{"kind": "process_apply", "process": "nope_process",
              "clip_id": clips[0]["id"]}],
            [{"kind": "track_input", "track_id": voix,
              "input": "Microphone USB"}],
            [{"kind": "track_output", "track_id": voix,
              "output": "BusInexistant"}],
        ]
        for operations in refus:
            with self.assertRaises(sc.SoundcraftError, msg=str(operations)):
                self._apply(operations)
        self.assertEqual(ops.session_revision(self.bundle), revision)

        # Pistes : renommer, router vers bus, dupliquer, réordonner,
        # supprimer la copie, send_delete, insert + bypass.
        self._apply([
            {"kind": "track_rename", "track_id": voix,
             "name": "Voix Lead"},
            {"kind": "track_output", "track_id": musique,
             "output": "ReverbBus"},
            {"kind": "insert_create", "track_id": voix, "slot": 0,
             "plugin_id": "eq_7band",
             "params": {"high_shelf_gain": 3}},
            {"kind": "insert_bypass", "track_id": voix, "slot": 0,
             "bypass": True},
        ])
        session = self._session()
        self.assertEqual(self._track(session, voix)["name"], "Voix Lead")
        self.assertEqual(
            self._track(session, musique)["output"]["name"],
            "ReverbBus")
        insert = self._track(session, voix)["inserts"][0]
        self.assertEqual(insert["plugin"], "eq_7band")
        self.assertTrue(insert["bypass"])
        self.assertEqual(insert["params"]["high_shelf_gain"], 3.0)

        updated = self._apply([
            {"kind": "track_duplicate", "track_id": voix}])
        ids = [t["id"] for t in updated["session"]["tracks"]]
        self.assertEqual(len(ids), 4)
        copie = next(i for i in ids if i not in (voix, musique, aux))
        self._apply([{"kind": "track_move", "track_id": aux,
                      "to_index": 0}])
        self.assertEqual(self._session()["tracks"][0]["id"], aux)
        self._apply([
            {"kind": "track_delete", "track_id": copie},
            {"kind": "send_delete", "track_id": voix, "slot": 0},
            {"kind": "track_output", "track_id": musique,
             "output": "main"},
        ])
        session = self._session()
        self.assertEqual(len(session["tracks"]), 3)
        self.assertEqual(self._track(session, voix)["sends"], [])
        self.assertEqual(
            self._track(session, musique)["output"]["kind"], "main")

        # Révision : conflit refusé, bonne révision acceptée.
        with self.assertRaises(sc.SoundcraftError) as ctx:
            self._apply([{"kind": "marker_create", "name": "X",
                          "at_s": 0}],
                        expected_session_revision="0" * 64)
        self.assertEqual(ctx.exception.code,
                         "session_revision_conflict")
        self._apply([{"kind": "marker_create", "name": "Début",
                      "at_s": 0}],
                    expected_session_revision=ops.session_revision(
                        self.bundle))

        # Bounce plage en secondes : 1,25 -> 1,75 s = 0,5 s produite.
        work = pathlib.Path(self.tmp.name) / "bounce"
        bounced = ops.bounce_v2(
            self.bundle, mode="mix", fmt="wav", bit_depth=24,
            loudness_preset=None, normalize=False,
            start_s=1.25, end_s=1.75, work_dir=work)
        self.assertAlmostEqual(bounced["result"]["seconds"], 0.5,
                               places=3)
        self.assertTrue(bounced["files"][0].is_file())

        # Loop (copie contiguë), automation et MIDI en secondes.
        clips = self._track(self._session(), musique)["clips"]
        self._apply([{"kind": "clip_loop",
                      "clip_id": clips[-1]["id"], "count": 2}])
        clips = self._track(self._session(), musique)["clips"]
        self.assertEqual([c["start"] for c in clips],
                         [60000, 84000, 108000, 132000])
        updated = self._apply([
            {"kind": "automation_set", "track_id": musique,
             "param": "volume", "at_s": 1, "value": -3},
            {"kind": "track_create", "track_kind": "instrument",
             "name": "Synth", "instrument": "subtractive_synth"},
        ])
        automation = self._track(
            updated["session"], musique)["automation"]
        self.assertEqual(automation[0]["points"][0]["at"], 48000)
        synth = updated["session"]["tracks"][-1]["id"]
        updated = self._apply([
            {"kind": "midi_clip_create", "track_id": synth,
             "start_s": 1, "length_s": 2}])
        midi_clip = self._track(updated["session"], synth)["clips"][0]
        self.assertEqual((midi_clip["start"], midi_clip["length"]),
                         (48000, 96000))

        # Replace : snapshot conservé.
        replaced = ops.create_session_v2(
            self.bundle, name="Nouvelle", sample_rate=48000,
            bit_depth=24, replace=True)
        self.assertTrue(replaced["snapshot"].startswith(
            "audio/history/session-"))
        self.assertTrue((self.bundle / replaced["snapshot"]).is_file())
        self.assertEqual(replaced["session"]["display_name"],
                         "Nouvelle")
        self.assertEqual(replaced["session"]["tracks"], [])


if __name__ == "__main__":
    unittest.main()
