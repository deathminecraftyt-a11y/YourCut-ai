"""Vague 6 : régressions trouvées par le harnais de promotions matrice.

1. Tout plan ``color_update`` à paramètres fins échouait :
   ``saturation_amount``/``temperature``/``tint``/``gamma`` (et les
   autres paramètres fins flottants) manquaient des tables
   milli-entières de ``write_path`` et ``craft_plan_mapping``
   (``invalid_plan`` puis ``internal_error``). Table unique
   ``FLOAT_PARAMS`` désormais partagée.
2. L'aller-retour FCPXML était cassé : l'export maison émet
   ``<!DOCTYPE fcpxml>`` que l'import refusait. DOCTYPE nu accepté
   (retiré avant parse), ENTITY/sous-ensemble/DTD externe refusés.
"""
import unittest

from yourcut.mcp.craft_plan_mapping import (
    FLOAT_PARAMS, operations_hash, validate_encoded_operations)
from yourcut.mcp.registry_tools import CanonicalToolError, _parse_fcpxml
from yourcut.mcp.write_path import (
    _decode_operations, encode_operations, parse_operations)


class PlanParametresFinsTest(unittest.TestCase):
    def test_color_update_fins_encode_decode_hash(self):
        ops = parse_operations([{"op": "effect.add", "params": {
            "effect_id": "e1", "clip_id": "c1",
            "effect_kind": "color", "intensity": 0.5,
            "saturation_amount": 0.0, "temperature": 1.0,
            "tint": -0.5, "gamma": 1.2, "brightness": 0.1,
            "contrast": -0.2}}])
        encoded = encode_operations(ops)
        params = encoded[0]["params"]
        self.assertEqual(params["saturation_amount_milli"], 0)
        self.assertEqual(params["temperature_milli"], 1000)
        self.assertEqual(params["tint_milli"], -500)
        # Aucun flottant dans la forme figée (hash canonique).
        self.assertFalse(any(isinstance(v, float)
                             for v in params.values()))
        self.assertEqual(validate_encoded_operations(encoded), encoded)
        self.assertTrue(operations_hash(encoded).startswith("sha256:"))
        decoded = _decode_operations(encoded)
        self.assertEqual(decoded[0].params["saturation_amount"], 0.0)
        self.assertEqual(decoded[0].params["temperature"], 1.0)

    def test_table_couvre_les_flottants_du_catalogue(self):
        # Chaque paramètre fin flottant du catalogue effect.add /
        # text.set doit avoir son encodage milli, sinon le plan
        # casse en production comme avant la vague 6.
        for name in ("temperature", "tint", "gamma", "brightness",
                     "contrast", "saturation_amount", "radius",
                     "angle_deg", "seed_x", "crop_left",
                     "scale_factor", "pos_x", "opacity_amount",
                     "similarity", "blend", "target_lufs",
                     "opacity", "pop_scale", "pop_overshoot"):
            self.assertIn(name, FLOAT_PARAMS)

    def test_flottant_brut_refuse_dans_forme_encodee(self):
        with self.assertRaises(Exception):
            validate_encoded_operations([{"op": "effect.add", "params": {
                "effect_id": "e1", "clip_id": "c1",
                "effect_kind": "color", "intensity_milli": 500,
                "saturation_amount": 0.0}}])


FCPXML = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE fcpxml>
<fcpxml version="1.11"><resources>
<asset id="r1" src="file:///media/clip.mp4"/></resources>
<library><event><project name="P"><sequence><spine>
<asset-clip ref="r1" name="clip" offset="0s" duration="2s"
 start="0s"/></spine></sequence></project></event></library>
</fcpxml>"""


class FcpxmlDoctypeTest(unittest.TestCase):
    def test_doctype_nu_standard_accepte(self):
        timeline, _captions, _losses = _parse_fcpxml(FCPXML)
        clips = timeline["tracks"][0]["clips"]
        self.assertEqual(len(clips), 1)
        self.assertEqual(clips[0]["duration_ms"], 2000)

    def test_entity_refusee(self):
        hostile = FCPXML.replace(
            "<!DOCTYPE fcpxml>",
            '<!DOCTYPE fcpxml [<!ENTITY x "y">]>')
        with self.assertRaises(CanonicalToolError):
            _parse_fcpxml(hostile)

    def test_dtd_externe_refusee(self):
        hostile = FCPXML.replace(
            "<!DOCTYPE fcpxml>",
            '<!DOCTYPE fcpxml SYSTEM "file:///etc/passwd">')
        with self.assertRaises(CanonicalToolError):
            _parse_fcpxml(hostile)


if __name__ == "__main__":
    unittest.main()
