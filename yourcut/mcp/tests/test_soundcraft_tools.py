"""SoundCraft DAW branché MCP : session, édition pro, bounce réels.

Moteur réel craft/soundcraft (soundcraft-cli) sur bundle fixture et
asset synthétique ffmpeg. Skip honnête si le binaire est absent
(image sans moteur) : jamais de faux succès.
"""
import hashlib
import json
import pathlib
import subprocess
import tempfile
import unittest
import wave

from yourcut.mcp import soundcraft_tools as sc
from yourcut.mcp.registry_tools import (
    CanonicalToolError, CanonicalTools, execute_write,
    validate_write_params)
from yourcut.mcp.tests.test_registry_tools import make_bundle

HAS_ENGINE = sc.find_binary() is not None
HAS_FFMPEG = subprocess.run(
    ["ffmpeg", "-version"], capture_output=True).returncode == 0


@unittest.skipUnless(HAS_ENGINE and HAS_FFMPEG,
                     "soundcraft-cli/ffmpeg absent")
class SoundcraftToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bundle = make_bundle(self.tmp.name)
        self.tools = CanonicalTools(self.tmp.name)
        # Asset audio réel du bundle, hash déclaré vérifié.
        media = self.bundle / "media"
        media.mkdir()
        tone = media / "tone.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             "sine=frequency=440:duration=2", "-ar", "48000",
             str(tone)], check=True)
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        doc["assets"] = [{
            "id": "a_tone", "kind": "audio",
            "paths": ["media/tone.wav"],
            "sha256": hashlib.sha256(tone.read_bytes()).hexdigest(),
        }]
        (self.bundle / "yourcut.json").write_text(json.dumps(doc))

    def _write(self, name, args):
        params = validate_write_params(
            f"yourcut.{name}", self.tmp.name,
            {"project_id": "yc_demo", "expected_revision": 3,
             "idempotency_key": f"k-{name}", **args})
        return execute_write(f"yourcut.{name}", self.tmp.name, params)

    def test_catalogues_reels(self):
        plugins = self.tools.call("yourcut.audio_plugin_list", {})
        self.assertEqual(plugins["total"], 32)
        ids = {p["id"] for p in plugins["plugins"]}
        self.assertTrue({"eq_7band", "compressor", "room_reverb",
                         "subtractive_synth"} <= ids)
        catalog = self.tools.call(
            "yourcut.audio_command_list", {"query": "mix.", "limit": 5})
        self.assertEqual(catalog["engine_commands_total"], 524)
        self.assertIn("insert_create", catalog["typed_operations"])

    def test_session_edition_pro_bounce(self):
        before = self.tools.call(
            "yourcut.audio_session_get", {"project_id": "yc_demo"})
        self.assertFalse(before["exists"])
        created = self._write("audio_session_create",
                              {"name": "Mix Test"})
        self.assertEqual(created["session"]["sample_rate"], 48000)
        # P0 vague 2 : nom conservé, bit_depth entier (pas "Int24").
        self.assertEqual(created["session"]["name"], "Mix Test")
        self.assertEqual(created["session"]["bit_depth"], 24)
        updated = self._write("audio_session_update", {"operations": [
            {"kind": "tempo_set", "bpm": 128},
            {"kind": "track_create", "track_kind": "audio",
             "format": "stereo", "name": "Vox"},
            {"kind": "track_create", "track_kind": "aux",
             "format": "stereo", "name": "Reverb"},
            {"kind": "track_create", "track_kind": "instrument",
             "name": "Synth", "instrument": "subtractive_synth"},
        ]})
        tracks = updated["session"]["tracks"]
        vox, aux, synth = (t["id"] for t in tracks)
        updated = self._write("audio_session_update", {"operations": [
            {"kind": "clip_import", "asset_id": "a_tone",
             "track_id": vox},
            {"kind": "track_mix", "track_id": vox,
             "volume_db": -6, "pan": -0.5},
            {"kind": "insert_create", "track_id": vox, "slot": 0,
             "plugin_id": "eq_7band",
             "params": {"high_shelf_gain": 3}},
            {"kind": "insert_create", "track_id": vox, "slot": 1,
             "plugin_id": "compressor",
             "params": {"threshold": -18, "ratio": 4}},
            {"kind": "bus_create", "name": "ReverbBus",
             "format": "stereo"},
            {"kind": "track_input", "track_id": aux,
             "input": "ReverbBus"},
            {"kind": "insert_create", "track_id": aux, "slot": 0,
             "plugin_id": "room_reverb", "params": {"mix": 35}},
            {"kind": "send_create", "track_id": vox, "slot": 0,
             "bus": "ReverbBus", "level_db": -12},
            {"kind": "automation_set", "track_id": vox,
             "param": "volume", "at_samples": 48000, "value": -3},
            {"kind": "marker_create", "name": "Drop", "at_s": 1},
            {"kind": "midi_clip_create", "track_id": synth,
             "length_samples": 96000},
        ]})
        clip = updated["session"]["tracks"][0]["clips"][0]["id"]
        midi_clip = updated["session"]["tracks"][2]["clips"][0]["id"]
        self._write("audio_session_update", {"operations": [
            {"kind": "clip_gain", "clip_id": clip, "gain_db": -3},
            {"kind": "fade_create", "clip_id": clip, "side": "in",
             "length_samples": 4800},
            {"kind": "fade_create", "clip_id": clip, "side": "out",
             "length_samples": 4800, "shape": "s-curve"},
            {"kind": "midi_note_create", "clip_id": midi_clip,
             "pitch": 60, "start_ticks": 0},
            {"kind": "process_apply", "process": "normalize",
             "clip_id": clip, "params": {"target_db": -3}},
        ]})
        got = self.tools.call(
            "yourcut.audio_session_get", {"project_id": "yc_demo"})
        self.assertTrue(got["exists"])
        self.assertEqual(len(got["session"]["tracks"]), 3)
        bounced = self._write(
            "audio_bounce_create",
            {"loudness_preset": "shorts-youtube"})
        self.assertEqual(len(bounced["artifacts"]), 1)
        artifact = bounced["artifacts"][0]
        self.assertGreater(artifact["size_bytes"], 0)
        self.assertAlmostEqual(
            bounced["measurements"]["lufs"], -14.0, delta=1.0)
        produced = (self.bundle / "exports"
                    / f"{artifact['artifact_id']}.wav")
        self.assertTrue(produced.is_file())

    # -- P0 vague 2 (audit agent 01) -------------------------------------

    def _create_tracks(self):
        self._write("audio_session_create", {"name": "Mix Test"})
        updated = self._write("audio_session_update", {"operations": [
            {"kind": "track_create", "track_kind": "audio",
             "format": "mono", "name": "Mono"},
            {"kind": "track_create", "track_kind": "audio",
             "format": "stereo", "name": "Stereo"},
        ]})
        return [t["id"] for t in updated["session"]["tracks"]]

    def test_positions_en_secondes(self):
        mono, stereo = self._create_tracks()
        updated = self._write("audio_session_update", {"operations": [
            {"kind": "clip_import", "asset_id": "a_tone",
             "track_id": stereo, "at_s": 2.5},
            {"kind": "marker_create", "name": "Drop", "at_s": 2},
            {"kind": "tempo_set", "bpm": 128, "at_s": 2},
        ]})
        session = updated["session"]
        clip = session["tracks"][1]["clips"][0]
        self.assertEqual(clip["start"], 120000)  # 2,5 s à 48 kHz
        self.assertEqual(session["markers"][0]["start"], 96000)
        self.assertIn({"bpm": 128.0, "tick": 3840}, session["tempo"])
        # Bounce de plage en secondes : 2,5 s -> 3,5 s = 1 s exacte.
        bounced = self._write("audio_bounce_create",
                              {"start_s": 2.5, "end_s": 3.5})
        artifact = bounced["artifacts"][0]
        produced = (self.bundle / "exports"
                    / f"{artifact['artifact_id']}.wav")
        with wave.open(str(produced)) as wav:
            self.assertEqual(wav.getnframes(), 48000)
            self.assertEqual(wav.getframerate(), 48000)

    def test_pan_mono_stereo_et_send_level_zero(self):
        mono, stereo = self._create_tracks()
        updated = self._write("audio_session_update", {"operations": [
            {"kind": "track_mix", "track_id": mono, "pan": -0.5},
            {"kind": "track_mix", "track_id": stereo, "pan": -0.5},
            {"kind": "bus_create", "name": "ReverbBus",
             "format": "stereo"},
            {"kind": "send_create", "track_id": stereo, "slot": 0,
             "bus": "ReverbBus", "level_db": 0},
            {"kind": "send_create", "track_id": stereo, "slot": 1,
             "bus": "ReverbBus"},
        ]})
        tracks = updated["session"]["tracks"]
        self.assertEqual(tracks[0]["pan"], [-0.5])       # mono : 1 panner
        self.assertEqual(tracks[1]["pan"], [-1.0, 0.0])  # balance, largeur
        sends = {s["slot"]: s for s in tracks[1]["sends"]}
        self.assertEqual(sends[0]["level_db"], 0.0)   # 0 reste 0 dB
        self.assertEqual(sends[1]["level_db"], -12.0)  # défaut documenté
        # Panners explicites (module ; champ schéma registre à ajouter).
        result = sc.apply_operations(self.bundle, [
            {"kind": "track_mix", "track_id": stereo,
             "pan_left": -0.25, "pan_right": 0.75}], {})
        self.assertEqual(result["session"]["tracks"][1]["pan"],
                         [-0.25, 0.75])
        with self.assertRaises(sc.SoundcraftError):
            sc.apply_operations(self.bundle, [
                {"kind": "track_mix", "track_id": mono,
                 "pan_right": 0.5}], {})
        with self.assertRaises(sc.SoundcraftError):
            sc.validate_operations([
                {"kind": "track_mix", "track_id": stereo, "pan": 0,
                 "pan_left": 0}])

    def test_undo_redo_entre_lots(self):
        self._write("audio_session_create", {"name": "Undo Test"})
        with self.assertRaises(CanonicalToolError) as ctx:
            self._write("audio_session_update",
                        {"operations": [{"kind": "undo"}]})
        self.assertEqual(ctx.exception.code, "nothing_to_undo")
        self._write("audio_session_update", {"operations": [
            {"kind": "track_create", "track_kind": "audio",
             "format": "stereo", "name": "Vox"}]})
        undone = self._write("audio_session_update",
                             {"operations": [{"kind": "undo"}]})
        self.assertEqual(undone["session"]["tracks"], [])
        self.assertEqual(undone["session"]["history"],
                         {"undo_available": 0, "redo_available": 1})
        redone = self._write("audio_session_update",
                             {"operations": [{"kind": "redo"}]})
        self.assertEqual(
            [t["name"] for t in redone["session"]["tracks"]], ["Vox"])
        # Undo mélangé à un lot : refusé avant approbation.
        with self.assertRaises(CanonicalToolError):
            validate_write_params(
                "yourcut.audio_session_update", self.tmp.name,
                {"project_id": "yc_demo", "expected_revision": 3,
                 "idempotency_key": "k-undo-mix",
                 "operations": [{"kind": "undo"},
                                {"kind": "tempo_set", "bpm": 90}]})
        # Lot en échec moteur : snapshot retiré, historique inchangé.
        bad_asset = self.bundle / "media" / "bad.txt"
        bad_asset.write_text("pas de l'audio")
        before = sc.inspect_session(self.bundle)["session"]["history"]
        with self.assertRaises(sc.SoundcraftError):
            sc.apply_operations(self.bundle, [
                {"kind": "clip_import", "asset_id": "bad",
                 "track_id": redone["session"]["tracks"][0]["id"]}],
                {"bad": bad_asset})
        after = sc.inspect_session(self.bundle)["session"]
        self.assertEqual(after["history"], before)
        self.assertEqual(after["tracks"][0]["clips"], [])

    def test_nom_session_et_legacy(self):
        created = sc.create_session(
            self.bundle, name="Mix/Test: 1", sample_rate=48000,
            bit_depth=32, replace=False)
        self.assertEqual(created["session"]["name"], "Mix/Test: 1")
        self.assertEqual(created["session"]["bit_depth"], 32)
        got = sc.inspect_session(self.bundle)
        self.assertEqual(got["session"]["name"], "Mix/Test: 1")
        # Replace sous un autre nom : ancien fichier retiré.
        sc.create_session(self.bundle, name="Autre", sample_rate=44100,
                          bit_depth=16, replace=True)
        audio = self.bundle / "audio"
        self.assertEqual(
            sorted(p.name for p in audio.glob("*.scraft")),
            ["Autre.scraft"])
        # Session legacy session.scraft sans pointeur : toujours lue.
        (audio / "Autre.scraft").rename(audio / "session.scraft")
        (audio / "session.pointer.json").unlink()
        legacy = sc.inspect_session(self.bundle)
        self.assertTrue(legacy["exists"])
        self.assertEqual(legacy["session"]["sample_rate"], 44100)

    def test_validation_catalogue_avant_approbation(self):
        def refuse(ops):
            with self.assertRaises(CanonicalToolError):
                validate_write_params(
                    "yourcut.audio_session_update", self.tmp.name,
                    {"project_id": "yc_demo", "expected_revision": 3,
                     "idempotency_key": "k-val",
                     "operations": ops})
        refuse([{"kind": "insert_create", "track_id": 1,
                 "plugin_id": "nope_plugin"}])
        refuse([{"kind": "insert_create", "track_id": 1,
                 "plugin_id": "eq_7band",
                 "params": {"parametre_inconnu": 1}}])
        refuse([{"kind": "insert_create", "track_id": 1,
                 "plugin_id": "eq_7band",
                 "params": {"high_shelf_gain": 999}}])
        refuse([{"kind": "insert_create", "track_id": 1,
                 "plugin_id": "de_esser", "params": {"listen": 1}}])
        refuse([{"kind": "insert_create", "track_id": 1,
                 "plugin_id": "subtractive_synth"}])
        refuse([{"kind": "process_apply", "process": "nope_process",
                 "clip_id": 1}])
        refuse([{"kind": "process_apply", "process": "normalize",
                 "clip_id": 1, "params": {"bogus": 1}}])
        refuse([{"kind": "track_create", "track_kind": "instrument",
                 "instrument": "eq_7band"}])
        refuse([{"kind": "automation_set", "track_id": 1,
                 "param": "volume", "at_samples": 0, "value": 200}])
        refuse([{"kind": "automation_set", "track_id": 1,
                 "param": "pan", "at_samples": 0, "value": 2}])
        # Champs inconnus / types faux : refusés au niveau module.
        with self.assertRaises(sc.SoundcraftError):
            sc.validate_operations([{"kind": "tempo_set", "bpm": 120,
                                     "champ_libre": 1}])
        with self.assertRaises(sc.SoundcraftError):
            sc.validate_operations([
                {"kind": "send_create", "track_id": 1, "bus": "B",
                 "pre_fader": "false"}])
        with self.assertRaises(sc.SoundcraftError):
            sc.validate_operations([
                {"kind": "bus_create", "name": "B",
                 "format": "surround"}])

    def test_validation_prevol_etat_session(self):
        mono, stereo = self._create_tracks()
        # Entrée matérielle libre : refusée, session inchangée.
        with self.assertRaises(CanonicalToolError) as ctx:
            self._write("audio_session_update", {"operations": [
                {"kind": "track_input", "track_id": stereo,
                 "input": "Microphone USB"}]})
        self.assertEqual(ctx.exception.code, "invalid_argument")
        # Ids devinés, bus absent, slot vide : refusés en pré-vol.
        for ops in (
                [{"kind": "track_mix", "track_id": 9999, "pan": 0}],
                [{"kind": "clip_gain", "clip_id": 9999,
                  "gain_db": -3}],
                [{"kind": "send_create", "track_id": stereo,
                  "bus": "BusAbsent", "level_db": 0}],
                [{"kind": "insert_update", "track_id": stereo,
                  "slot": 3, "params": {"threshold": -18}}],
                [{"kind": "send_update", "track_id": stereo,
                  "slot": 3, "level_db": -6}]):
            with self.assertRaises(sc.SoundcraftError):
                sc.apply_operations(self.bundle, ops, {})
        # Insert réel puis update hors bornes / automation plugin.
        self._write("audio_session_update", {"operations": [
            {"kind": "insert_create", "track_id": stereo, "slot": 0,
             "plugin_id": "compressor",
             "params": {"threshold": -18, "ratio": 4}}]})
        for ops in (
                [{"kind": "insert_update", "track_id": stereo,
                  "slot": 0, "params": {"threshold": 50}}],
                [{"kind": "insert_update", "track_id": stereo,
                  "slot": 0, "params": {"inconnu": 1}}],
                [{"kind": "automation_set", "track_id": stereo,
                  "param": "plugin:a:threshold", "at_samples": 0,
                  "value": 50}],
                [{"kind": "automation_set", "track_id": stereo,
                  "param": "plugin:b:threshold", "at_samples": 0,
                  "value": -20}]):
            with self.assertRaises(sc.SoundcraftError):
                sc.apply_operations(self.bundle, ops, {})
        ok = sc.apply_operations(self.bundle, [
            {"kind": "automation_set", "track_id": stereo,
             "param": "plugin:a:threshold", "at_samples": 0,
             "value": -20}], {})
        self.assertEqual(ok["operations_applied"], 1)
        # validate_operations(bundle=...) : mêmes contrôles avant
        # approbation (branchement registre = une ligne, hors zone).
        with self.assertRaises(sc.SoundcraftError):
            sc.validate_operations([
                {"kind": "track_input", "track_id": stereo,
                 "input": "Microphone USB"}], bundle=self.bundle)
        with self.assertRaises(sc.SoundcraftError):
            sc.validate_operations([
                {"kind": "insert_update", "track_id": stereo,
                 "slot": 0, "params": {"threshold": 50}}],
                bundle=self.bundle)

    def test_contrat_bypass_end_samples_pan_midi_stems_reels(self):
        # Cycle 6 : les 5 points du contrat prouvés sur moteur réel
        # via le registre (schéma fermé inclus), pas seulement en
        # traduction d'ops. insert_bypass relu, automation bornée
        # end_samples acceptée, pan stéréo relu [-1,+1], notes MIDI
        # relues via audio_session_get, stems réels identifiés.
        self._write("audio_session_create", {"name": "Contrat Test"})
        updated = self._write("audio_session_update", {"operations": [
            {"kind": "track_create", "track_kind": "audio",
             "format": "stereo", "name": "Vox"},
            {"kind": "track_create", "track_kind": "audio",
             "format": "stereo", "name": "Music"},
            {"kind": "track_create", "track_kind": "instrument",
             "name": "Synth", "instrument": "subtractive_synth"},
        ]})
        vox, music, synth = (t["id"]
                             for t in updated["session"]["tracks"])
        updated = self._write("audio_session_update", {"operations": [
            {"kind": "clip_import", "asset_id": "a_tone",
             "track_id": vox},
            {"kind": "clip_import", "asset_id": "a_tone",
             "track_id": music},
            {"kind": "insert_create", "track_id": vox, "slot": 0,
             "plugin_id": "compressor",
             "params": {"threshold": -18, "ratio": 4}},
            {"kind": "midi_clip_create", "track_id": synth,
             "length_samples": 96000},
        ]})
        midi_clip = updated["session"]["tracks"][2]["clips"][0]["id"]
        audio_clip = updated["session"]["tracks"][0]["clips"][0]["id"]
        updated = self._write("audio_session_update", {"operations": [
            {"kind": "insert_bypass", "track_id": vox, "slot": 0,
             "bypass": True},
            {"kind": "strip_update", "track_id": vox, "pan": 0},
            {"kind": "automation_write_range", "track_id": vox,
             "lane": "volume", "value": -10, "start_samples": 0,
             "end_samples": 48000},
            {"kind": "midi_notes_create", "clip_id": midi_clip,
             "notes": [
                 {"pitch": 60, "start_ticks": 0,
                  "length_ticks": 480, "velocity": 100},
                 {"pitch": 64, "start_ticks": 480,
                  "length_ticks": 480, "velocity": 90}]},
        ]})
        vox_track = updated["session"]["tracks"][0]
        self.assertEqual(vox_track["pan"], [-1.0, 1.0])
        self.assertTrue(vox_track["inserts"][0]["bypass"])
        # automation_clear borné par end_samples (schéma + moteur).
        self._write("audio_session_update", {"operations": [
            {"kind": "automation_clear", "track_id": vox,
             "lane": "volume", "start_samples": 0,
             "end_samples": 48000}]})
        # Relecture MIDI + carte tempo/meter, session inchangée.
        got = self.tools.call("yourcut.audio_session_get", {
            "project_id": "yc_demo", "midi_clip_id": midi_clip,
            "include_time_ops": True})
        notes = got["midi_notes"]["notes"]
        self.assertEqual(
            [(n["pitch"], n["start"], n["length"], n["velocity"])
             for n in notes],
            [(60, 0, 480, 100), (64, 480, 480, 90)])
        self.assertEqual(got["midi_notes"]["analysis"]["total"], 2)
        self.assertEqual(got["time_ops"]["tempos"],
                         [{"bpm": 120.0, "tick": 0}])
        self.assertEqual(got["time_ops"]["meters"][0]["numerator"], 4)
        # Id deviné ou clip audio : refus typé, pas de notes vides.
        for bad in (999999, audio_clip):
            with self.assertRaises(CanonicalToolError):
                self.tools.call("yourcut.audio_session_get", {
                    "project_id": "yc_demo", "midi_clip_id": bad})
        # Stems réels multi-pistes : 1 artefact identifié par piste,
        # fichiers présents et re-mesurés non silencieux.
        bounced = self._write("audio_bounce_create",
                              {"mode": "stems"})
        self.assertEqual(
            sorted(a["file_name"] for a in bounced["artifacts"]),
            ["Contrat Test - Music.wav", "Contrat Test - Synth.wav",
             "Contrat Test - Vox.wav"])
        for artifact in bounced["artifacts"]:
            produced = (self.bundle / "exports"
                        / f"{artifact['artifact_id']}.wav")
            self.assertTrue(produced.is_file())
            self.assertGreater(artifact["size_bytes"], 0)
        remeasured = bounced["measurements"]["qa"]["remeasured"]
        self.assertEqual(len(remeasured), 3)
        self.assertTrue(all(not r["silent"] for r in remeasured))

    def test_bounce_stems_preset_refuse(self):
        self._create_tracks()
        with self.assertRaises(sc.SoundcraftError) as ctx:
            sc.bounce(self.bundle, mode="stems", fmt="wav",
                      bit_depth=24,
                      loudness_preset="shorts-youtube",
                      normalize=False, start_s=None, end_s=None,
                      work_dir=pathlib.Path(self.tmp.name) / "stems")
        # Vague 5 : code typé bounce_qa, plus précis qu'invalid_argument.
        self.assertEqual(ctx.exception.code,
                         "unsupported_combination")

    def test_refus_typed_sans_session_ni_op_inconnue(self):
        with self.assertRaises(CanonicalToolError) as ctx:
            self._write("audio_session_update", {"operations": [
                {"kind": "track_create", "track_kind": "audio"}]})
        self.assertEqual(ctx.exception.code, "session_not_found")
        with self.assertRaises(CanonicalToolError):
            validate_write_params(
                "yourcut.audio_session_update", self.tmp.name,
                {"project_id": "yc_demo", "expected_revision": 3,
                 "idempotency_key": "k-x",
                 "operations": [{"kind": "shell_run"}]})


if __name__ == "__main__":
    unittest.main()
