import json, sys, unittest
from pathlib import Path
from .plugin_registry import PluginRegistry, PluginError, validate_manifest
from .theme_tokens import validate_theme, customize, contrast_ratio, ThemeError, REQUIRED
from .automation_log import summarize, filter_entries
from .script_compat import classify_external_script

MAN = {"plugin_id": "nlox.grain", "name": "Grain", "version": "1.0.0",
       "asset_id": "asset_abcd1234", "capabilities": ["effect.video"]}

class Plugins(unittest.TestCase):
    def test_register_disabled_by_default_and_manage(self):
        r = PluginRegistry(); p = r.register(dict(MAN))
        self.assertFalse(p.enabled)
        r.set_enabled("nlox.grain", True)
        self.assertEqual([x.plugin_id for x in r.list(enabled_only=True)], ["nlox.grain"])
        self.assertEqual(len(r.list(capability="effect.video")), 1)
        r.remove("nlox.grain"); self.assertEqual(r.list(), [])
    def test_third_party_origin(self):
        self.assertEqual(validate_manifest({**MAN, "origin": "third_party"}).origin, "third_party")
    def test_refusals(self):
        for bad in [{**MAN, "capabilities": ["shell"]}, {**MAN, "capabilities": ["network"]},
                    {**MAN, "asset_id": "/tmp/x.so"}, {**MAN, "asset_id": "https://x/y"},
                    {**MAN, "api_version": 99}, {**MAN, "version": "1.0"},
                    {**MAN, "capabilities": ["effect.video", "effect.video"]},
                    {**MAN, "name": "a\nb"}]:
            with self.assertRaises(PluginError): validate_manifest(bad)
    def test_duplicate_and_unknown(self):
        r = PluginRegistry(); r.register(dict(MAN))
        with self.assertRaises(PluginError): r.register(dict(MAN))
        with self.assertRaises(PluginError): r.set_enabled("inconnu.x", True)

class Scripts(unittest.TestCase):
    def test_never_execute(self):
        for name in ["a.py", "a.js", "a.jsx", "a.json", "a.sh", "a.exe", "a.xyz"]:
            self.assertFalse(classify_external_script("asset_abcd1234", name)["execute"])
        self.assertEqual(classify_external_script("asset_abcd1234", "a.jsx")["action"], "recipe_convert")
        self.assertEqual(classify_external_script("asset_abcd1234", "a.sh")["action"], "refuse")
    def test_path_refused(self):
        with self.assertRaises(ValueError): classify_external_script("asset_abcd1234", "../a.py")
        with self.assertRaises(ValueError): classify_external_script("/tmp/a.py", "a.py")

class Log(unittest.TestCase):
    E = [{"seq": 1, "type": "tx.prepared", "payload": {"tool": "yourcut.x"}},
         {"seq": 2, "type": "tx.committed", "payload": {"tool": "yourcut.x"}},
         {"seq": 3, "type": "event", "payload": {}}, {"seq": 4, "type": "???"},
         "garbage", {"seq": "5", "type": "tx.aborted", "payload": "garbage"}]
    def test_summarize(self):
        s = summarize(self.E)
        self.assertEqual(s["total"], 6); self.assertEqual(s["by_status"]["committed"], 1)
        self.assertEqual(s["by_status"]["unknown"], 2); self.assertEqual(s["by_tool"], {"yourcut.x": 2})
    def test_filter(self):
        self.assertEqual(len(filter_entries(self.E, tool="yourcut.x")), 2)
        self.assertEqual(len(filter_entries(self.E, status="event")), 1)
        self.assertEqual([e["seq"] for e in filter_entries(self.E, since_seq=2)], [2, 3, 4])
        with self.assertRaises(ValueError): filter_entries(self.E, limit=0)
        with self.assertRaises(ValueError): filter_entries(self.E, status="nope")

class Themes(unittest.TestCase):
    def base(self):
        raw = json.loads((Path(__file__).parents[2] / "theme/quantum.royal.json").read_text())
        return {m: {t: raw[m][t] for t in REQUIRED} for m in ("light", "dark")}
    def test_real_royal_theme_light_dark_contrast(self):
        ratios = validate_theme(self.base())
        self.assertGreaterEqual(ratios["light"], 4.5); self.assertGreaterEqual(ratios["dark"], 4.5)
    def test_customize_no_mutation(self):
        b = self.base(); out = customize(b, {"light": {"accent.solid": "#0369A1"}})
        self.assertEqual(out["light"]["accent.solid"], "#0369a1")
        self.assertEqual(b["light"]["accent.solid"], "#1d4ed8")
    def test_refusals(self):
        with self.assertRaises(ThemeError): customize(self.base(), {"light": {"accent.solid": "red"}})
        with self.assertRaises(ThemeError):  # texte illisible sur fond
            customize(self.base(), {"dark": {"text.normal": "#0b1222"}})
        with self.assertRaises(ThemeError): validate_theme({"light": self.base()["light"]})
        self.assertAlmostEqual(contrast_ratio("#000000", "#ffffff"), 21.0, places=1)

if __name__ == "__main__":
    unittest.main()
