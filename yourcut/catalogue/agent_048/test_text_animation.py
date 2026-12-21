import unittest
from .text_animation import (auto_position, karaoke, progressive_reveal,
                            typewriter, validate_text_preset, word_animation)


class TestTextAnimation(unittest.TestCase):
    def test_progressive(self):
        f = progressive_reveal("Titre", 900)
        self.assertEqual((f[0]["opacity"], f[-1]["opacity"]), (0.0, 1.0))
        self.assertTrue(all(x["offset_y_px"] == 0 for x in
                            progressive_reveal("T", 100, reduced_motion=True)))

    def test_typewriter(self):
        e = typewriter("Salut", chars_per_second=10)
        self.assertEqual([x["visible_text"] for x in e],
                         ["S", "Sa", "Sal", "Salu", "Salut"])
        self.assertEqual(e[1]["at_ms"], 100)

    def test_karaoke(self):
        k = karaoke([{"word": "bon", "start_ms": 0, "end_ms": 200},
                     {"word": "jour", "start_ms": 200, "end_ms": 500}])
        self.assertEqual(k[1]["active_index"], 1)
        with self.assertRaises(ValueError):
            karaoke([{"word": "a", "start_ms": 0, "end_ms": 300},
                     {"word": "b", "start_ms": 100, "end_ms": 400}])

    def test_word_animation_stagger(self):
        w = word_animation("un deux trois", 400, stagger_ms=90)
        self.assertEqual([x["start_ms"] for x in w], [0, 90, 180])

    def test_preset_closed_schema(self):
        p = validate_text_preset({"name": "Royal", "effect": "karaoke"})
        self.assertEqual(p["accent"], "#3B82F6")
        with self.assertRaises(ValueError):
            validate_text_preset({"name": "x", "effect": "fade",
                                  "font_id": "https://evil.example/f.ttf"})
        with self.assertRaises(ValueError):
            validate_text_preset({"name": "x", "effect": "fade", "shell": "rm"})

    def test_auto_position_avoids(self):
        pos = auto_position("portrait_9_16", 0.6, 0.1)
        self.assertLessEqual(pos["y"] + pos["h"], 0.72 + 1e-9)  # zone sûre portrait
        blocked_bottom = [(0.0, 0.55, 1.0, 0.2)]
        pos2 = auto_position("portrait_9_16", 0.6, 0.1, avoid=blocked_bottom)
        self.assertEqual(pos2["anchor"], "top_center")
        with self.assertRaises(ValueError):
            auto_position("portrait_9_16", 0.95, 0.1)


if __name__ == "__main__":
    unittest.main()
