import unittest

from yourcut.catalogue.agent_149.integrations import (
    FEATURES, PANEL_STYLE, validate_integration_plan, validate_panel_style)

H = "a" * 64


class TestIntegrations(unittest.TestCase):
    def test_registry_covers_slice(self):
        self.assertEqual(sorted(FEATURES), list(range(1303, 1312)))

    def test_local_voice_and_transcription_ok(self):
        for fid in (1304, 1305):
            r = validate_integration_plan(fid, {"mode": "local",
                                                "language": "fr"})
            self.assertTrue(r["ready"]); self.assertFalse(r["external"])

    def test_external_needs_consent_and_cost(self):
        with self.assertRaises(ValueError):
            validate_integration_plan(1309, {"mode": "byok_cloud"})
        with self.assertRaises(ValueError):
            validate_integration_plan(1309, {"mode": "byok_cloud",
                                             "consent": True})
        r = validate_integration_plan(1309, {"mode": "byok_cloud",
                                             "consent": True,
                                             "cost_ack": True})
        self.assertTrue(r["external"])

    def test_stock_needs_verified_licence(self):
        base = {"mode": "stock_licence", "consent": True}
        for fid in (1306, 1307, 1308):
            with self.assertRaises(ValueError):
                validate_integration_plan(fid, dict(base))
            r = validate_integration_plan(
                fid, {**base, "licence_verified": True,
                      "licence_id": "CC0-1.0"})
            self.assertTrue(r["ready"])

    def test_generator_needs_storyboard_and_closed_output(self):
        base = {"mode": "local", "output_kind": "video",
                "prompt": "orbite lente"}
        with self.assertRaises(ValueError):
            validate_integration_plan(1303, dict(base))
        with self.assertRaises(ValueError):
            validate_integration_plan(1303, {**base, "output_kind": "3d",
                                             "storyboard_validated": True})
        self.assertTrue(validate_integration_plan(
            1303, {**base, "storyboard_validated": True})["ready"])

    def test_voice_cloud_needs_voice_consent(self):
        base = {"mode": "byok_cloud", "consent": True, "cost_ack": True,
                "language": "fr"}
        with self.assertRaises(ValueError):
            validate_integration_plan(1304, dict(base))
        self.assertTrue(validate_integration_plan(
            1304, {**base, "voice_consent": True})["ready"])

    def test_publish_needs_hash_and_approver(self):
        base = {"mode": "byok_cloud", "consent": True, "cost_ack": True}
        with self.assertRaises(ValueError):
            validate_integration_plan(1310, dict(base))
        with self.assertRaises(ValueError):
            validate_integration_plan(1310, {**base, "approval_hash": "x",
                                             "approver": "Nlox"})
        self.assertTrue(validate_integration_plan(
            1310, {**base, "approval_hash": H, "approver": "Nlox"})["ready"])

    def test_secret_and_unknown_keys_refused(self):
        with self.assertRaises(ValueError):
            validate_integration_plan(1305, {"mode": "local",
                                             "language": "fr",
                                             "api_key": "sk-x"})
        with self.assertRaises(ValueError):
            validate_integration_plan(1305, {"mode": "local",
                                             "language": "fr", "url": "x"})
        with self.assertRaises(ValueError):
            validate_integration_plan(9999, {"mode": "local"})

    def test_wrong_mode_refused(self):
        with self.assertRaises(ValueError):
            validate_integration_plan(1306, {"mode": "local"})

    def test_panel_style_royal_glass(self):
        self.assertTrue(validate_panel_style(dict(PANEL_STYLE)))
        for bad in ({**PANEL_STYLE, "accent_light": "#FF0000"},
                    {**PANEL_STYLE, "reduced_motion": False},
                    {**PANEL_STYLE, "mascot": True},
                    {**PANEL_STYLE, "glass_blur_px": 2}):
            with self.assertRaises(ValueError):
                validate_panel_style(bad)


if __name__ == "__main__":
    unittest.main()
