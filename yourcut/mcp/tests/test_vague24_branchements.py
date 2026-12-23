"""Vague 24 — branchements prouvés par exécution mesurée.

Candidates matrice : 461 gestion colorimétrique avancée
(color_space_convert enum fermé, filtre ffmpeg colorspace), 463
HDR (hdr_delivery off/pq/hlg, zscale BT.2020 PQ/HLG), 464 SDR
(sdr_delivery off/from_pq/from_hlg vers BT.709), 456 comparaison
de LUT (lut_diff_get), 451 grading par calques (deux effets color
empilés). Ici : bornes/refus fermés et filtres ; rendu mesuré au
harnais vague24.
"""
import unittest


class EspaceHdrSdrTest(unittest.TestCase):
    def test_resolve_et_filtres(self):
        from yourcut.core.operations import resolve_effect_params
        from yourcut.mcp.effect_render import color_filters
        params = resolve_effect_params("color", 0.5, {
            "color_space_convert": "bt709_to_bt2020",
            "hdr_delivery": "pq"})
        self.assertEqual(params["saturation_amount"], 1.0)
        chain = color_filters(params)
        self.assertTrue(any(
            "colorspace=all=bt2020:iall=bt709" in c for c in chain),
            chain)
        self.assertTrue(any(
            "transfer=smpte2084" in c for c in chain), chain)
        sdr = color_filters(resolve_effect_params(
            "color", 0.5, {"sdr_delivery": "from_hlg"}))
        self.assertTrue(any(
            "transferin=arib-std-b67" in c
            and "tonemap=tonemap=hable" in c for c in sdr), sdr)
        neutre = color_filters(resolve_effect_params("color", 0.5, {}))
        self.assertFalse(any(
            "colorspace=" in c or "zscale=" in c for c in neutre),
            neutre)

    def test_refus_fermes(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        base = {"effect_id": "e1", "clip_id": "c1",
                "effect_kind": "color", "intensity": 0.5}
        for extra in ({"color_space_convert": "aces"},
                      {"hdr_delivery": "dolby_vision"},
                      {"sdr_delivery": "bt709"},
                      {"hdr_delivery": "pq",
                       "sdr_delivery": "from_pq"},
                      {"custom_primaries": "0.68,0.32"},
                      {"color_space_expression": "lum(X,Y)"}):
            with self.assertRaises(OperationValidationError,
                                   msg=extra):
                Operation("effect.add", {**base, **extra})
        Operation("effect.add", {**base,
                                 "color_space_convert":
                                     "bt601_to_bt709",
                                 "hdr_delivery": "hlg"})

    def test_schema_mcp_borne(self):
        from yourcut.mcp.server import _EFFECT_FINE_PROPS
        self.assertEqual(
            _EFFECT_FINE_PROPS["color_space_convert"]["enum"],
            ["bt2020_to_bt709", "bt601_to_bt709",
             "bt709_to_bt2020", "off"])
        self.assertEqual(_EFFECT_FINE_PROPS["hdr_delivery"]["enum"],
                         ["hlg", "off", "pq"])
        self.assertEqual(_EFFECT_FINE_PROPS["sdr_delivery"]["enum"],
                         ["from_hlg", "from_pq", "off"])


if __name__ == "__main__":
    unittest.main()
