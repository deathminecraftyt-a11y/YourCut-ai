"""P0-2 : recommandations de cuts beat par beat (edit Gojo 2026-12-22).

Test d'acceptation du §2 de PROBLEME-YOURCUT-A-CORRIGER.md : sur le
fichier Gojo (fixture = sortie réelle de music_analyze), couvrir les
beats 0-37, signaler le build 10,0-12,5 s, ne jamais produire de
clip > 1,5 beat avant le drop sans alerte.
"""

import json
import unittest
from pathlib import Path

from yourcut.engines.music.cut_recommendations import recommend_cuts

FIXTURE = Path(__file__).parent / "fixtures" / "gojo_music_analysis.json"


def gojo():
    j = json.loads(FIXTURE.read_text())
    return j, recommend_cuts(
        j["beats"], j["downbeats"], j["accents"], j["drop"],
        j["sections"], fps=30.0, duration=j["dur_s"], bpm=j["bpm"])


class GojoAcceptanceTests(unittest.TestCase):
    def test_chaque_beat_classe_avec_raison(self):
        j, rec = gojo()
        self.assertEqual(len(rec["beat_cuts"]), len(j["beats"]))
        for i, entry in enumerate(rec["beat_cuts"]):
            beat, _t, cut, reason, _s = entry
            self.assertEqual(beat, i)
            self.assertIn(cut, (0, 1))
            self.assertIn(reason, rec["reason_legend"])

    def test_beats_0_a_37_coupes_outro_tenu(self):
        _j, rec = gojo()
        cuts = {e[0]: e for e in rec["beat_cuts"]}
        for i in range(38):  # beats 0..37 : cut (tableau v2)
            self.assertEqual(cuts[i][2], 1, f"beat {i} non coupé")
        self.assertEqual(cuts[20][3], "drop")
        self.assertEqual(cuts[38][2], 0)
        self.assertEqual(cuts[38][3], "outro_faible")

    def test_build_10_12_5_signale_et_coupe(self):
        _j, rec = gojo()
        self.assertIsNotNone(rec["build"])
        self.assertAlmostEqual(rec["build"]["from_s"], 10.0, delta=0.15)
        self.assertAlmostEqual(rec["build"]["to_s"], 12.5, delta=0.15)
        self.assertEqual(rec["build"]["beats"], [16, 19])
        for i in range(16, 20):  # accents faibles 0,28-0,47 : coupés
            self.assertEqual(rec["beat_cuts"][i][2], 1)
            self.assertEqual(rec["beat_cuts"][i][3], "build")

    def test_aucun_clip_long_avant_drop_sans_alerte(self):
        j, rec = gojo()
        period = 60.0 / j["bpm"]
        drop_t = rec["beat_cuts"][20][1]
        points = [0.0] + [c for c in rec["cuts_s"] if c <= drop_t]
        for a, b in zip(points, points[1:]):
            self.assertLessEqual(
                (b - a) / period, 1.5,
                f"clip {a}->{b} = {(b - a) / period:.2f} beats "
                "avant le drop (ancien trou : 2,93 s)")
        # Le seul trou > 1,5 beat restant (outro) est alerté.
        self.assertTrue(rec["alerts"])
        for alert in rec["alerts"]:
            self.assertGreater(alert["beats"], 1.5)
            self.assertGreaterEqual(alert["from_s"], drop_t)

    def test_demi_beats_forts_comme_v2(self):
        _j, rec = gojo()
        halves = [h[0] for h in rec["half_beat_cuts"]]
        self.assertEqual(halves, [1.5, 2.5, 10.5, 13.5, 14.5, 15.5,
                                  22.5, 25.5, 26.5, 27.5, 29.5,
                                  30.5, 33.5, 34.5, 35.5])
        for _pos, t, _s, reason in rec["half_beat_cuts"]:
            self.assertIn(t, rec["cuts_s"])
            self.assertEqual(reason, "demi_beat_fort")

    def test_anticipations_16e_signalees_sans_clip_flash(self):
        _j, rec = gojo()
        self.assertTrue(rec["anticipations_16e"])
        for t, _s, reason in rec["anticipations_16e"]:
            self.assertEqual(reason, "anticipation_16e")
            self.assertNotIn(t, rec["cuts_s"])

    def test_kick_fort_prefere_au_faible_qui_precede(self):
        _j, rec = gojo()
        self.assertTrue(rec["suppressed"])
        for t, s, reason, kick_t in rec["suppressed"]:
            self.assertEqual(reason, "kick_fort_prefere")
            self.assertLess(t, kick_t)
            self.assertLessEqual(kick_t - t, 0.38)  # fenêtre 0,35 + frame
            self.assertNotIn(t, rec["cuts_s"])
        # L'accent faible 12,399 avant le kick du drop est écarté,
        # le beat du drop est coupé.
        self.assertIn(12.4, [e[0] for e in rec["suppressed"]])
        self.assertIn(rec["beat_cuts"][20][1], rec["cuts_s"])


class SyntheticTests(unittest.TestCase):
    def test_trou_repare_en_section_active(self):
        # Beats faibles au milieu d'un groove : pas de clip de
        # 3 beats, réparation anti_trou explicite.
        beats = [i * 0.5 for i in range(12)]
        accents = [[0.0, 0.9, "kick"], [2.5, 0.9, "kick"],
                   [5.0, 0.9, "kick"]]
        rec = recommend_cuts(beats, beats[::4], accents, None,
                             [[0, 6, "groove", 0.8]],
                             fps=30.0, duration=6.0, bpm=120.0)
        points = [0.0] + rec["cuts_s"] + [6.0]
        for a, b in zip(points, points[1:]):
            self.assertLessEqual(b - a, 0.5 * 1.51)
        self.assertTrue(any(e[3] == "anti_trou"
                            for e in rec["beat_cuts"]))

    def test_break_long_alerte_pas_silencieux(self):
        beats = [i * 0.5 for i in range(12)]
        accents = [[0.0, 0.9, "kick"], [5.0, 0.9, "kick"]]
        rec = recommend_cuts(beats, beats[::4], accents, None,
                             [[0, 6, "break", 0.1]],
                             fps=30.0, duration=6.0, bpm=120.0)
        self.assertTrue(rec["alerts"])
        self.assertTrue(any(e[3] == "break_faible"
                            for e in rec["beat_cuts"]))

    def test_format_accent_dict_t_grid_p0_1(self):
        # Coordination P0-1 : t_grid (recalé) prime sur t brut biaisé.
        beats = [i * 0.5 for i in range(8)]
        accents = [{"t": 1.09, "t_grid": 1.0, "strength": 0.9,
                    "kind": "kick"},
                   {"t": 1.75, "t_grid": 1.75, "force": 0.8,
                    "type": "accent"}]
        rec = recommend_cuts(beats, beats[::4], accents,
                             {"t": 1.05}, [[0, 4, "groove", 0.8]],
                             fps=30.0, duration=4.0, bpm=120.0)
        self.assertEqual(rec["beat_cuts"][2][3], "drop")
        self.assertEqual([h[0] for h in rec["half_beat_cuts"]], [3.5])

    def test_vide_et_silence(self):
        rec = recommend_cuts([], [], [], None, [],
                             fps=30.0, duration=4.0, bpm=120.0)
        self.assertEqual(rec["cuts_s"], [])
        self.assertEqual(rec["beat_cuts"], [])
        json.dumps(rec, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
