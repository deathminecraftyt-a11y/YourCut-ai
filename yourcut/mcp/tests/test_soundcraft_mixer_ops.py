"""Validation typée mixer/automation/inserts SoundCraft (vague2-agent-02).

Pur Python, aucun moteur requis : bornes aux limites et hors limites,
refus fail-closed (plugin libre, NaN/bool/champ inconnu, listen=true,
automation volume +200 dB = trou P0 du rapport agent-02), traduction
vers les commandes moteur réelles de mix.rs.
"""
import math
import unittest

from yourcut.mcp import soundcraft_mixer_ops as ops


def ok(op):
    return ops.translate_mixer_operation(op)


def commands(op, pan_len=None):
    return ops.translate_mixer_operation(op, pan_len=pan_len)["commands"]


class MixerOpsTest(unittest.TestCase):
    def assert_refused(self, op, fragment=None):
        with self.assertRaises(ops.MixerOpsError) as caught:
            ops.translate_mixer_operation(op)
        self.assertEqual(caught.exception.code, "invalid_argument")
        if fragment:
            self.assertIn(fragment, caught.exception.message_fr)

    # -- strip ----------------------------------------------------------
    def test_strip_volume_pan_mute(self):
        cmds = commands({"kind": "strip_update", "track_id": 3,
                         "volume_db": -10, "pan": -0.5, "mute": True,
                         "automation_mode": "touch/latch"}, pan_len=2)
        self.assertEqual(cmds[0], ("mix.volume",
                                   {"tracks": [3], "db": -10}))
        # Pan sans index, stéréo : balance à largeur préservée,
        # valeurs assertées (pas seulement les index).
        self.assertEqual(cmds[1], ("mix.pan", {"tracks": [3],
                                               "pan": -1.0, "index": 0}))
        self.assertEqual(cmds[2], ("mix.pan", {"tracks": [3],
                                               "pan": 0.0, "index": 1}))
        self.assertEqual(cmds[3], ("mix.mute",
                                   {"tracks": [3], "value": True}))
        self.assertEqual(cmds[4][0], "mix.automation_mode")

    def test_strip_pan_mono_centre_et_index_explicite(self):
        # Mono : un seul panner, jamais d'index 1 (refus moteur).
        self.assertEqual(
            commands({"kind": "strip_update", "track_id": 1,
                      "pan": -0.5}, pan_len=1),
            [("mix.pan", {"tracks": [1], "pan": -0.5, "index": 0})])
        # Centre stéréo : largeur préservée, pas [0, 0].
        self.assertEqual(
            [c[1]["pan"] for c in commands(
                {"kind": "strip_update", "track_id": 1, "pan": 0},
                pan_len=2)], [-1.0, 1.0])
        # Sans session (forme seulement) : index 0 seul.
        self.assertEqual(
            commands({"kind": "strip_update", "track_id": 1,
                      "pan": 0.25}),
            [("mix.pan", {"tracks": [1], "pan": 0.25, "index": 0})])
        # Index explicite inchangé ; index 1 sur mono refusé ;
        # surround sans index refusé.
        self.assertEqual(
            commands({"kind": "strip_update", "track_id": 1,
                      "pan": 0.25, "pan_index": 1}, pan_len=2),
            [("mix.pan", {"tracks": [1], "pan": 0.25, "index": 1})])
        with self.assertRaises(ops.MixerOpsError):
            commands({"kind": "strip_update", "track_id": 1,
                      "pan": 0.25, "pan_index": 1}, pan_len=1)
        with self.assertRaises(ops.MixerOpsError):
            commands({"kind": "strip_update", "track_id": 1,
                      "pan": 0}, pan_len=6)

    def test_strip_bounds_refused(self):
        for op in (
                {"kind": "strip_update", "track_id": 1, "volume_db": 13},
                {"kind": "strip_update", "track_id": 1, "volume_db": -61},
                {"kind": "strip_update", "track_id": 1, "trim_db": 25},
                {"kind": "strip_update", "track_id": 1, "pan": 1.01},
                {"kind": "strip_update", "track_id": 1, "pan": 0,
                 "pan_index": 2},
                {"kind": "strip_update", "track_id": 1, "mute": 1},
                {"kind": "strip_update", "track_id": 1,
                 "volume_db": math.nan},
                {"kind": "strip_update", "track_id": 1,
                 "volume_db": True},
                {"kind": "strip_update", "track_id": 1, "volume_db": 0,
                 "champ_libre": 1},
                {"kind": "strip_update", "track_id": 1},
                {"kind": "strip_update", "track_id": "1",
                 "volume_db": 0},
                {"kind": "strip_update", "track_id": 1,
                 "automation_mode": "touch-latch"},
        ):
            self.assert_refused(op)

    # -- inserts : allowlist + bornes ------------------------------------
    def test_insert_eq_voice_recipe(self):
        result = ok({"kind": "insert_create", "track_id": 2, "slot": 0,
                     "plugin_id": "eq_7band",
                     "params": {"hpf_on": True, "hpf_freq": 80,
                                "hpf_slope": 18, "low_shelf_gain": -3,
                                "high_shelf_gain": 2}})
        self.assertEqual(result["commands"], [("mix.insert", {
            "track": 2, "plugin": "eq_7band", "slot": 0,
            "params": {"hpf_on": 1, "hpf_freq": 80, "hpf_slope": 2,
                       "low_shelf_gain": -3, "high_shelf_gain": 2}})])
        self.assertEqual(result["warnings"], [])

    def test_insert_free_plugin_refused(self):
        for plugin in ("vst3:quelque_chose", "/tmp/plugin.so", "chorus",
                       "synth", "", "EQ_7BAND", None, 42):
            self.assert_refused(
                {"kind": "insert_create", "track_id": 1,
                 "plugin_id": plugin})

    def test_insert_param_bounds(self):
        cases = [
            ("eq_7band", {"mid_gain": 18.1}),
            ("eq_7band", {"mid_q": 0.29}),
            ("eq_7band", {"low_shelf_q": 2.1}),
            ("eq_7band", {"hpf_slope": 15}),
            ("eq_7band", {"input_gain": 13}),
            ("eq_7band", {"param_inconnu": 1}),
            ("eq_1band", {"type": "bandpass"}),
            ("compressor", {"ratio": 21}),       # >20 = limiter
            ("compressor", {"threshold": -49}),
            ("compressor", {"makeup": 25}),
            ("compressor", {"attack": 0.05}),
            ("compressor", {"limiter": True}),   # route maximizer
            ("de_esser", {"listen": True}),      # P2 rapport
            ("de_esser", {"freq": 2000}),        # resserré 3000..12000
            ("de_esser", {"range": 21}),
            ("room_reverb", {"decay": 11}),
            ("plate_reverb", {"pre_delay": 251}),
            ("mod_delay", {"feedback": 91}),     # moteur ±99 resserré
            ("mod_delay", {"time": 0}),
            ("maximizer", {"ceiling": 0}),       # jamais > −0,3
            ("maximizer", {"ceiling": -0.2}),
            ("compressor", {"threshold": math.inf}),
            ("compressor", {"threshold": False}),
        ]
        for plugin, params in cases:
            self.assert_refused(
                {"kind": "insert_create", "track_id": 1,
                 "plugin_id": plugin, "params": params})

    def test_insert_limits_accepted_and_limiter_alias(self):
        result = ok({"kind": "insert_create", "track_id": 1, "slot": 9,
                     "plugin_id": "limiter",
                     "params": {"threshold": -6, "ceiling": -1.0,
                                "release": 100}})
        self.assertEqual(result["commands"][0][1]["plugin"], "maximizer")
        self.assertEqual(result["warnings"], [])
        # Ceiling −0,3 (défaut moteur) accepté mais averti (> −1 dBFS).
        warned = ok({"kind": "insert_create", "track_id": 1,
                     "plugin_id": "maximizer",
                     "params": {"ceiling": -0.3}})
        self.assertEqual(len(warned["warnings"]), 1)
        # Bornes exactes acceptées.
        ok({"kind": "insert_create", "track_id": 1,
            "plugin_id": "compressor",
            "params": {"ratio": 20, "threshold": -48, "makeup": 24}})
        ok({"kind": "insert_create", "track_id": 1,
            "plugin_id": "de_esser",
            "params": {"freq": 12000, "listen": False}})

    def test_insert_warnings(self):
        result = ok({"kind": "insert_create", "track_id": 1,
                     "plugin_id": "room_reverb",
                     "params": {"mix": 80, "low_cut": 40}})
        self.assertEqual(len(result["warnings"]), 2)
        eq = ok({"kind": "insert_create", "track_id": 1,
                 "plugin_id": "eq_7band",
                 "params": {"low_mid_gain": 9, "mid_gain": 9}})
        self.assertEqual(len(eq["warnings"]), 1)

    def test_insert_update_delete_bypass_move(self):
        self.assertEqual(
            commands({"kind": "insert_update", "track_id": 1, "slot": 2,
                      "plugin_id": "compressor",
                      "params": {"threshold": -18}}),
            [("mix.insert_params",
              {"track": 1, "slot": 2, "params": {"threshold": -18}})])
        # Sans plugin_id, bornes inconnues : refus (fail-closed).
        self.assert_refused({"kind": "insert_update", "track_id": 1,
                             "slot": 2, "params": {"threshold": -18}})
        self.assertEqual(
            commands({"kind": "insert_delete", "track_id": 1, "slot": 2}),
            [("mix.insert_remove", {"track": 1, "slot": 2})])
        self.assert_refused({"kind": "insert_delete", "track_id": 1,
                             "slot": 10})
        self.assertEqual(
            commands({"kind": "insert_bypass", "track_id": 1, "slot": 0,
                      "bypass": True}),
            [("mix.insert_bypass",
              {"track": 1, "slot": 0, "value": True})])
        # L'ancienne forme value (impossible via MCP) est refusée.
        self.assert_refused({"kind": "insert_bypass", "track_id": 1,
                             "slot": 0, "value": True})
        self.assert_refused({"kind": "insert_bypass", "track_id": 1,
                             "slot": 0})  # pas de bascule implicite
        self.assertEqual(
            commands({"kind": "insert_move", "track_id": 1,
                      "from_slot": 0, "to_slot": 3}),
            [("mix.insert_move", {"track": 1, "from": 0, "to": 3})])
        self.assert_refused({"kind": "insert_move", "track_id": 1,
                             "from_slot": 3, "to_slot": 3})

    # -- sends ------------------------------------------------------------
    def test_sends(self):
        self.assertEqual(
            commands({"kind": "send_create", "track_id": 1, "slot": 0,
                      "bus": "Reverb", "level_db": -12,
                      "pre_fader": False}),
            [("mix.send", {"track": 1, "bus": "Reverb", "slot": 0,
                           "level_db": -12, "pre_fader": False})])
        self.assertEqual(
            commands({"kind": "send_update", "track_id": 1, "slot": 0,
                      "level_db": -6, "pan": 0.25}),
            [("mix.send_level", {"track": 1, "slot": 0, "db": -6,
                                 "pan": 0.25})])
        self.assertEqual(
            commands({"kind": "send_delete", "track_id": 1, "slot": 0}),
            [("mix.send_remove", {"track": 1, "slot": 0})])
        for op in (
                {"kind": "send_create", "track_id": 1, "bus": "R",
                 "level_db": 7},               # resserré −60..+6
                {"kind": "send_create", "track_id": 1, "bus": ""},
                {"kind": "send_create", "track_id": 1, "bus": "a\nb"},
                {"kind": "send_update", "track_id": 1, "slot": 0},
                {"kind": "send_update", "track_id": 1, "slot": 0,
                 "pre_fader": "oui"},
        ):
            self.assert_refused(op)

    # -- automation bornée par lane ---------------------------------------
    def test_automation_volume_points(self):
        cmds = commands({"kind": "automation_set", "track_id": 1,
                         "lane": "volume",
                         "points": [{"at_samples": 0, "value": 0},
                                    {"at_samples": 48000, "value": -10},
                                    {"at_samples": 96000, "value": 0}]})
        self.assertEqual([c[0] for c in cmds],
                         ["automation.set_point"] * 3)
        self.assertEqual(cmds[1][1], {"track": 1, "param": "volume",
                                      "at": 48000, "value": -10})

    def test_automation_out_of_bounds_refused(self):
        # Trou P0 n°2 du rapport : +200 dB passait côté moteur.
        self.assert_refused(
            {"kind": "automation_set", "track_id": 1, "lane": "volume",
             "points": [{"at_samples": 0, "value": 200}]}, "[-60.0, 12.0]")
        cases = [
            {"kind": "automation_set", "track_id": 1, "lane": "pan",
             "points": [{"at_samples": 0, "value": 2}]},
            {"kind": "automation_set", "track_id": 1, "lane": "mute",
             "points": [{"at_samples": 0, "value": 2}]},
            {"kind": "automation_set", "track_id": 1,
             "lane": "send_level", "slot": 0,
             "points": [{"at_samples": 0, "value": 12}]},
            {"kind": "automation_set", "track_id": 1, "lane": "volume",
             "points": [{"at_samples": 10, "value": 0},
                        {"at_samples": 10, "value": -3}]},
            {"kind": "automation_set", "track_id": 1, "lane": "volume",
             "points": []},
            {"kind": "automation_set", "track_id": 1,
             "lane": "plugin:a:mid_gain",   # chaîne libre refusée
             "points": [{"at_samples": 0, "value": 3}]},
            {"kind": "automation_set", "track_id": 1, "lane": "plugin",
             "slot": 0, "plugin_id": "eq_7band", "param": "mid_gain",
             "points": [{"at_samples": 0, "value": 24}]},
            {"kind": "automation_set", "track_id": 1, "lane": "plugin",
             "slot": 0, "plugin_id": "plugin_libre", "param": "x",
             "points": [{"at_samples": 0, "value": 1}]},
            {"kind": "automation_set", "track_id": 1, "lane": "plugin",
             "slot": 0, "plugin_id": "eq_7band", "param": "hpf_slope",
             "points": [{"at_samples": 0, "value": 1}]},
        ]
        for op in cases:
            self.assert_refused(op)

    def test_automation_plugin_send_mute_lanes(self):
        cmds = commands({"kind": "automation_set", "track_id": 1,
                         "lane": "plugin", "slot": 2,
                         "plugin_id": "compressor", "param": "threshold",
                         "points": [{"at_samples": 0, "value": -20}]})
        self.assertEqual(cmds[0][1]["param"], "plugin:c:threshold")
        cmds = commands({"kind": "automation_set", "track_id": 1,
                         "lane": "send_level", "slot": 1,
                         "points": [{"at_samples": 0, "value": -12}]})
        self.assertEqual(cmds[0][1]["param"], "send_b_level")
        cmds = commands({"kind": "automation_set", "track_id": 1,
                         "lane": "mute",
                         "points": [{"at_samples": 0, "value": True}]})
        self.assertEqual(cmds[0][1]["value"], 1.0)

    def test_automation_write_range_clear_ducking(self):
        self.assertEqual(
            commands({"kind": "automation_write_range", "track_id": 1,
                      "lane": "volume", "value": -10,
                      "start_samples": 0, "end_samples": 48000}),
            [("automation.write_range",
              {"track": 1, "param": "volume", "value": -10,
               "start": 0, "end": 48000})])
        self.assert_refused(
            {"kind": "automation_write_range", "track_id": 1,
             "lane": "volume", "value": 0,
             "start_samples": 10, "end_samples": 5})
        self.assertEqual(
            commands({"kind": "automation_clear", "track_id": 1,
                      "lane": "pan"}),
            [("automation.clear", {"track": 1, "param": "pan"})])
        self.assertEqual(
            commands({"kind": "automation_ducking", "track_id": 2,
                      "voice_track_id": 1, "amount_db": 10,
                      "attack_ms": 100, "release_ms": 400,
                      "merge_gap_ms": 250}),
            [("automation.ducking",
              {"track": 2, "voice_track": 1, "amount_db": 10,
               "attack_ms": 100, "release_ms": 400,
               "merge_gap_ms": 250})])
        for op in (
                {"kind": "automation_ducking", "track_id": 1,
                 "voice_track_id": 1},
                {"kind": "automation_ducking", "track_id": 2,
                 "voice_track_id": 1, "amount_db": 25},
                {"kind": "automation_ducking", "track_id": 2,
                 "voice_track_id": 1, "attack_ms": 0},
        ):
            self.assert_refused(op)

    # -- catalogue / dispatcher -------------------------------------------
    def test_catalog_and_unknown_kind(self):
        catalog = ops.plugin_catalog()
        self.assertEqual(
            sorted(catalog["plugins"]),
            ["compressor", "de_esser", "eq_1band", "eq_7band",
             "maximizer", "mod_delay", "plate_reverb", "room_reverb"])
        self.assertEqual(catalog["aliases"], {"limiter": "maximizer"})
        self.assertEqual(len(catalog["plugins"]["eq_7band"]), 23)
        self.assert_refused({"kind": "mix.volume"}, "inconnue")
        self.assert_refused("mix.volume")
        self.assert_refused({"kind": "insert_create", "track_id": 1,
                             "plugin_id": "eq_7band",
                             "params": [("mid_gain", 3)]})


if __name__ == "__main__":
    unittest.main()
