"""Vague 18 — branchements prouvés par exécution mesurée.

Candidates matrice : 441 roues chromatiques (wheel_* -1..1 par
canal, colorbalance), 443 correction secondaire sélective
(selective_range enum fermé + CMYK -1..1, selectivecolor, aucun
psfile libre), 1159 détection des erreurs de synchronisation A/V
(qa_sync av_sync : offset médian + dérive). Ici : bornes/refus
fermés et mesure pure ; le rendu mesuré est au harnais vague18.
"""
import unittest


class RouesSecondaireTest(unittest.TestCase):
    def test_resolve_et_filtres(self):
        from yourcut.core.operations import resolve_effect_params
        from yourcut.mcp.effect_render import color_filters
        params = resolve_effect_params("color", 0.5, {
            "wheel_shadows_red": 0.5, "wheel_highlights_blue": -0.25,
            "selective_range": "blues", "selective_cyan": -0.5})
        # Paramètre fin explicite : les autres restent neutres.
        self.assertEqual(params["saturation_amount"], 1.0)
        self.assertEqual(params["wheel_midtones_green"], 0.0)
        chain = color_filters(params)
        self.assertTrue(any(c.startswith("colorbalance=rs=0.5000")
                            and "bh=-0.2500" in c for c in chain),
                        chain)
        self.assertTrue(any(c.startswith("selectivecolor=blues=")
                            for c in chain), chain)
        # Neutre : aucun filtre roue/secondaire ajouté.
        neutre = color_filters(resolve_effect_params("color", 0.5, {}))
        self.assertFalse(any("selectivecolor" in c for c in neutre))

    def test_refus_fermes(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        base = {"effect_id": "e1", "clip_id": "c1",
                "effect_kind": "color", "intensity": 0.5}
        for extra in ({"wheel_shadows_red": 2.0},
                      {"selective_cyan": -2.0},
                      {"selective_range": "../../etc"},
                      {"selective_range": "psfile"},
                      {"selective_psfile": "/tmp/x.asv"}):
            with self.assertRaises(OperationValidationError, msg=extra):
                Operation("effect.add", {**base, **extra})
        # Enum fermé valide accepté.
        Operation("effect.add", {**base, "selective_range": "reds",
                                 "selective_cyan": 1.0,
                                 "wheel_midtones_blue": -1.0})

    def test_schema_mcp_borne(self):
        from yourcut.mcp.server import _EFFECT_FINE_PROPS
        for key in ("wheel_shadows_red", "wheel_highlights_blue",
                    "selective_cyan", "selective_black"):
            schema = _EFFECT_FINE_PROPS[key]
            self.assertEqual(schema["minimum"], -1.0, key)
            self.assertEqual(schema["maximum"], 1.0, key)
            self.assertEqual(schema["multipleOf"], 0.001, key)
        self.assertEqual(
            sorted(_EFFECT_FINE_PROPS["selective_range"]["enum"]),
            ["blacks", "blues", "cyans", "greens", "magentas",
             "neutrals", "reds", "whites", "yellows"])


class SyncAvTest(unittest.TestCase):
    def test_offset_et_derive_mesures(self):
        from yourcut.qa.sync import measure_av_sync
        decale = measure_av_sync([1, 2, 3, 4],
                                 [1.12, 2.13, 3.14, 4.15])
        self.assertEqual(decale["matched"], 4)
        self.assertAlmostEqual(decale["median_offset_ms"], 135.0,
                               delta=0.1)
        self.assertGreater(decale["drift_ms_per_min"], 100)
        self.assertIn(decale["verdict"], ("warn", "fail"))
        aligne = measure_av_sync([1, 2, 3, 4], [1.01, 2.0, 2.99, 4.02])
        self.assertEqual(aligne["verdict"], "pass")
        self.assertLessEqual(abs(aligne["median_offset_ms"]), 80)

    def test_sans_appariement_fail_honnete(self):
        from yourcut.qa.sync import measure_av_sync
        vide = measure_av_sync([1, 2], [5.0])
        self.assertEqual(vide["verdict"], "fail")
        self.assertIsNone(vide["median_offset_ms"])
        self.assertEqual(vide["unmatched_video_s"], [1, 2])

    def test_av_sync_sans_rendu_refuse(self):
        from yourcut.qa.sync import QaSyncError, qa_sync
        with self.assertRaises(QaSyncError):
            qa_sync([1.0, 2.0], beats_s=[1.0, 2.0], av_sync=True)
        with self.assertRaises(QaSyncError):
            measure_bad = __import__("yourcut.qa.sync", fromlist=["x"])
            measure_bad.measure_av_sync([1], [1],
                                        tolerance_ms=99999)


if __name__ == "__main__":
    unittest.main()
