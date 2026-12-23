"""Ops MIDI/instruments/ducking SoundCraft : validation + moteur réel.

Module disjoint ``soundcraft_midi_ops`` (vague 2 agent 03). Tests
ciblés et rapides : aucune suite lente, moteur réel seulement si
``soundcraft-cli`` est présent (skip honnête sinon, jamais de faux
succès). Les commandes traduites sont exécutées telles quelles par le
CLI, comme le fera l'intégrateur dans ``audio_session_update``.
"""
import json
import math
import pathlib
import struct
import subprocess
import tempfile
import unittest
import wave

from yourcut.mcp import soundcraft_midi_ops as mo
from yourcut.mcp import soundcraft_tools as sc

HAS_ENGINE = sc.find_binary() is not None


def write_wav(path, seconds=1.0, freq=440.0, rate=48000):
    frames = b"".join(
        struct.pack("<hh", int(12000 * math.sin(
            2 * math.pi * freq * i / rate)),
            int(12000 * math.sin(2 * math.pi * freq * i / rate)))
        for i in range(int(seconds * rate)))
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(frames)


class ValidationTest(unittest.TestCase):
    def assert_invalid(self, op, **kwargs):
        with self.assertRaises(mo.MidiOpError):
            mo.translate_midi_op(op, **kwargs)

    def test_notes_create_lot_512(self):
        notes = [{"pitch": 36 + i % 8, "start_ticks": i * 240}
                 for i in range(512)]
        commands = mo.translate_midi_op(
            {"kind": "midi_notes_create", "clip_id": 3,
             "notes": notes})
        self.assertEqual(len(commands), 512)
        self.assertTrue(all(c == "midi.note_add" for c, _ in commands))
        self.assert_invalid({"kind": "midi_notes_create",
                             "clip_id": 3, "notes": notes + notes[:1]})

    def test_step_pattern(self):
        commands = mo.translate_midi_op({
            "kind": "midi_step_pattern_create", "clip_id": 3,
            "pitch": 36, "steps": "x...x...x...x...",
            "step_ticks": 240, "repeat": 4, "velocity": 110})
        self.assertEqual(len(commands), 16)
        starts = [p["start_ticks"] for _, p in commands]
        self.assertEqual(starts[:4], [0, 960, 1920, 2880])
        self.assertEqual(starts[-1], 3 * 3840 + 2880)
        self.assert_invalid({
            "kind": "midi_step_pattern_create", "clip_id": 3,
            "pitch": 36, "steps": "x?.."})
        self.assert_invalid({
            "kind": "midi_step_pattern_create", "clip_id": 3,
            "pitch": 36, "steps": "...."})

    def test_refus_stricts(self):
        # Clé inconnue / chemin appelant : refus, jamais ignoré.
        self.assert_invalid(
            {"kind": "sampler_load", "track_id": 1,
             "asset_id": "a", "path": "/etc/passwd"},
            asset_paths={"a": pathlib.Path("/confined/x.wav")})
        # Plugin tiers hors allowlist built-in.
        self.assert_invalid({"kind": "instrument_set", "track_id": 1,
                             "instrument_id": "clap:evil"})
        # Paramètre hors plage réelle du catalogue moteur.
        self.assert_invalid({"kind": "instrument_set", "track_id": 1,
                             "instrument_id": "subtractive_synth",
                             "params": {"cutoff": 99999}})
        self.assert_invalid({"kind": "instrument_param_set",
                             "track_id": 1,
                             "instrument_id": "drum_synth",
                             "param": "cutoff", "value": 100})
        # Booléen là où un nombre est attendu.
        self.assert_invalid({"kind": "midi_transpose",
                             "clip_ids": [3], "semitones": True})
        # Exactement un mode.
        self.assert_invalid({"kind": "midi_velocity_change",
                             "clip_ids": [3], "set": 90, "add": 5})
        self.assert_invalid({"kind": "midi_notes_velocity",
                             "clip_id": 3, "indices": [0, 1],
                             "values": [90]})
        # Grille, mesure, tonalité.
        self.assert_invalid({"kind": "midi_quantize",
                             "clip_ids": [3], "grid": "1/3"})
        self.assert_invalid({"kind": "meter_set", "numerator": 3,
                             "denominator": 3})
        self.assert_invalid({"kind": "key_change_create",
                             "key": "H major"})
        # Ducking : mêmes pistes, bornes moteur.
        self.assert_invalid({"kind": "ducking_automation_create",
                             "track_id": 1, "voice_track_id": 1})
        self.assert_invalid({"kind": "ducking_automation_create",
                             "track_id": 1, "voice_track_id": 2,
                             "amount_db": 30})
        # Export sans destination confinée de l'intégrateur.
        with self.assertRaises(mo.MidiOpError) as ctx:
            mo.translate_midi_op({"kind": "midi_export"})
        self.assertEqual(ctx.exception.code, "export_path_required")
        # Asset inconnu.
        self.assert_invalid({"kind": "midi_import",
                             "asset_id": "absent"})

    def test_traductions(self):
        self.assertEqual(
            mo.translate_midi_op({"kind": "midi_quantize",
                                  "clip_ids": [3], "grid": "1/16",
                                  "strength": 100, "swing": 10}),
            [("event.quantize", {"clips": [3], "strength": 100,
                                 "swing": 10, "grid": "1/16"})])
        self.assertEqual(
            mo.translate_midi_op({"kind": "meter_set", "numerator": 3,
                                  "denominator": 4, "at_s": 2.0}),
            [("event.meter", {"numerator": 3, "denominator": 4,
                              "at": {"seconds": 2.0}})])
        self.assertEqual(
            mo.translate_midi_read_op(
                {"kind": "midi_notes_list", "clip_id": 3}),
            ("midi.notes", {"clip": 3}))
        # Ducking sans options : aucune clé null vers le moteur.
        [(cmd, params)] = mo.translate_midi_op(
            {"kind": "ducking_automation_create", "track_id": 1,
             "voice_track_id": 2})
        self.assertEqual((cmd, params),
                         ("automation.ducking",
                          {"track": 1, "voice_track": 2}))
        ops = [{"kind": "midi_transpose", "clip_ids": [3],
                "semitones": 12},
               {"kind": "sampler_load", "track_id": 1,
                "asset_id": "a"}]
        self.assertEqual(mo.validate_midi_operations(ops), ops)

    def test_analyse_notes(self):
        notes = [
            {"pitch": 60, "start": 0, "length": 960, "velocity": 100,
             "channel": 0},
            {"pitch": 60, "start": 0, "length": 960, "velocity": 90,
             "channel": 0},
            {"pitch": 64, "start": 480, "length": 960,
             "velocity": 80, "channel": 0},
            {"pitch": 60, "start": 720, "length": 480,
             "velocity": 70, "channel": 0},
        ]
        result = mo.analyse_midi_notes(notes)
        self.assertEqual(result["total"], 4)
        self.assertEqual(result["duplicate_notes"], 1)
        self.assertEqual(result["overlapping_notes"], 2)
        self.assertEqual(result["pitch_classes"][0], 3)
        self.assertEqual(result["pitch_classes"][4], 1)
        self.assertEqual(mo.analyse_midi_notes([])["total"], 0)

    def test_fenetres_ducking_voix_tardive(self):
        # Voix à 2,5 s (constat P0 agent-04 : l'ancien code mesurait
        # 0-1 s). Tranches de 100 ms, fenêtre 1 s.
        rms = [-50.0] * 25 + [-12.0] * 10 + [-48.0] * 15
        plan = mo.plan_ducking_windows(rms, hop_s=0.1, window_s=1.0)
        self.assertEqual(plan["voice_window"], (2.5, 1.0))
        self.assertIsNotNone(plan["quiet_window"])
        self.assertLess(plan["quiet_window"][0], 2.5)
        self.assertEqual(plan["warnings"], [])
        silent = mo.plan_ducking_windows([None] * 20, hop_s=0.1)
        self.assertIsNone(silent["voice_window"])
        self.assertTrue(silent["warnings"])
        constant = mo.plan_ducking_windows([-15.0] * 40, hop_s=0.1)
        self.assertIsNone(constant["quiet_window"])
        self.assertTrue(constant["warnings"])


@unittest.skipUnless(HAS_ENGINE, "soundcraft-cli absent")
class EngineRealTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.session = self.dir / "s.scraft"
        self.binary = str(sc.find_binary())

    def run_cli(self, commands, *, save=False, inspect=False):
        args = [self.binary, "run"]
        existed = self.session.is_file()
        if existed:
            args += ["--in", str(self.session)]
        for command, params in commands:
            args += ["--cmd", f"{command}={json.dumps(params)}"]
        if save:
            args += ["--save", str(self.session)]
            if existed:  # --in-place exige --in (création sinon)
                args += ["--in-place"]
        if inspect:
            args += ["--inspect", "--compact"]
        proc = subprocess.run(args, cwd=self.dir, capture_output=True,
                              text=True, timeout=120)
        self.assertEqual(proc.returncode, 0,
                         proc.stderr + proc.stdout)
        results = {}
        for line in proc.stdout.splitlines():
            if ": {" in line:
                name, payload = line.split(": ", 1)
                results.setdefault(name, []).append(json.loads(payload))
            elif line.startswith("{"):
                results["_inspect"] = [json.loads(line)]
        return results

    def apply_ops(self, ops, **kwargs):
        return self.run_cli(
            mo.translate_midi_operations(ops, **kwargs), save=True)

    def notes(self, clip):
        cmd, params = mo.translate_midi_read_op(
            {"kind": "midi_notes_list", "clip_id": clip})
        return self.run_cli([(cmd, params)])["midi.notes"][0]["notes"]

    def test_midi_instrument_sampler_ducking_reels(self):
        # Session + pistes + clip MIDI (commandes déjà exposées MCP).
        out = self.run_cli([
            ("session.new", {"name": "probe", "sample_rate": 48000,
                             "bit_depth": 24}),
            ("track.new", {"kind": "instrument", "name": "Synth",
                           "instrument": "subtractive_synth"}),
            ("track.new", {"kind": "audio", "name": "Vox",
                           "format": "stereo"}),
            ("track.new", {"kind": "instrument", "name": "Keys",
                           "instrument": "subtractive_synth"}),
        ], save=True)
        self.run_cli([("midi.new_clip",
                       {"track": 1, "start": 0, "length": 192000})],
                     save=True)
        clip = 4  # 3 pistes créées avant le clip (ids séquentiels)

        # Pattern drums 512 notes en 1 op / 1 lot, puis relecture.
        pattern = [{"pitch": 36 + (i % 4) * 2,
                    "start_ticks": i * 240 + (30 if i % 2 else 0),
                    "length_ticks": 200, "velocity": 90}
                   for i in range(512)]
        self.apply_ops([{"kind": "midi_notes_create",
                         "clip_id": clip, "notes": pattern}])
        notes = self.notes(clip)
        self.assertEqual(len(notes), 512)
        analysis = mo.analyse_midi_notes(notes)
        self.assertEqual(analysis["total"], 512)
        self.assertEqual(analysis["duplicate_notes"], 0)

        # Quantize grille 240 force 100 % : tous starts ≡ 0 mod 240.
        self.apply_ops([{"kind": "midi_quantize", "clip_ids": [clip],
                         "grid_ticks": 240, "strength": 100}])
        notes = self.notes(clip)
        self.assertTrue(all(n["start"] % 240 == 0 for n in notes))

        # Transpose +12, vélocité, durée, édition, suppression.
        self.apply_ops([
            {"kind": "midi_transpose", "clip_ids": [clip],
             "semitones": 12},
            {"kind": "midi_velocity_change", "clip_ids": [clip],
             "set": 100},
            {"kind": "midi_duration_change", "clip_ids": [clip],
             "set_ticks": 240},
            {"kind": "midi_note_edit", "clip_id": clip, "index": 0,
             "pitch": 69},
            {"kind": "midi_notes_delete", "clip_id": clip,
             "indices": [511]},
        ])
        notes = self.notes(clip)
        self.assertEqual(len(notes), 511)
        self.assertTrue(all(n["velocity"] == 100 for n in notes))
        self.assertTrue(all(n["length"] == 240 for n in notes))
        self.assertEqual(min(n["pitch"] for n in notes), 48)
        self.assertIn(69, {n["pitch"] for n in notes})

        # Instrument : synthé -> drums + paramètre, transfert, sampler.
        tone = self.dir / "tone.wav"
        write_wav(tone, seconds=0.5)
        self.apply_ops([
            {"kind": "instrument_set", "track_id": 1,
             "instrument_id": "drum_synth", "params": {"level": -9}},
            {"kind": "instrument_param_set", "track_id": 1,
             "instrument_id": "drum_synth", "param": "kick_decay",
             "value": 300},
            {"kind": "instrument_transfer", "track_id": 1,
             "to_track_id": 3, "copy": True},
            {"kind": "sampler_load", "track_id": 3,
             "asset_id": "a_tone",
             "params": {"root_note": 60, "key_low": 0,
                        "key_high": 127}},
            {"kind": "meter_set", "numerator": 3, "denominator": 4,
             "at_s": 2.0},
            {"kind": "key_change_create", "key": "D minor",
             "at_s": 0},
        ], asset_paths={"a_tone": tone})
        self.apply_ops([{"kind": "sampler_clear", "track_id": 3}])

        # Export .mid confiné puis réimport : notes relues > 0.
        exported = self.dir / "export.mid"
        self.apply_ops([{"kind": "midi_export", "track_ids": [1]}],
                       export_path=exported)
        self.assertTrue(exported.is_file()
                        and exported.stat().st_size > 0)
        self.apply_ops([{"kind": "midi_import",
                         "asset_id": "a_mid", "at_s": 10.0}],
                       asset_paths={"a_mid": exported})

        # Ducking moteur : voix importée sur la piste 2, automation
        # volume écrite sur la piste musique 1.
        voice = self.dir / "voice.wav"
        write_wav(voice, seconds=2.0, freq=220.0)
        self.run_cli([("file.import_audio",
                       {"path": str(voice), "new_tracks": False,
                        "track": 2, "at": 1.0})], save=True)
        out = self.apply_ops([{
            "kind": "ducking_automation_create", "track_id": 1,
            "voice_track_id": 2, "amount_db": 10,
            "attack_ms": 100, "release_ms": 400,
            "merge_gap_ms": 250}])
        ducking = out["automation.ducking"][0]
        self.assertEqual(ducking["track"], 1)
        self.assertEqual(ducking["voice_track"], 2)
        self.assertGreaterEqual(ducking["points"], 4)
        self.assertEqual(len(ducking["ranges"]), 1)


if __name__ == "__main__":
    unittest.main()
