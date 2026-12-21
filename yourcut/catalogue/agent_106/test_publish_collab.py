import unittest
from yourcut.catalogue.agent_106.publish_collab import (
    plan_content_credentials, export_social_metadata, plan_thumbnails,
    title_variants, track_publications, analyse_performance,
    plan_project_share, plan_invite)

SHA = "sha256:" + "a" * 64

class T(unittest.TestCase):
    def test_credentials_unsigned_plan(self):
        r = plan_content_credentials("asset1", SHA, ["c2pa.created"], ai_generated=True)
        self.assertFalse(r["signed"]); self.assertTrue(r["approval_required"])
        self.assertIn("c2pa.ai_generated", [a["label"] for a in r["assertions"]])
        for bad in [("/etc/passwd", SHA, ["c2pa.created"]),
                    ("asset1", "sha256:xyz", ["c2pa.created"]),
                    ("asset1", SHA, ["created"])]:
            with self.assertRaises(ValueError):
                plan_content_credentials(*bad)

    def test_social_metadata(self):
        r = export_social_metadata("youtube", " Mon  titre ", "desc",
                                   ["#Quantum", "quantum", "IA!"])
        self.assertEqual(r["title"], "Mon titre")
        self.assertEqual(r["hashtags"], ["Quantum", "IA"])
        with self.assertRaises(ValueError):
            export_social_metadata("youtube", "x" * 101)
        with self.assertRaises(ValueError):
            export_social_metadata("myspace", "titre")

    def test_thumbnails_readable(self):
        r = plan_thumbnails("asset1", ["Goku danse", "Incroyable"], count=3)
        self.assertEqual(len(r["variants"]), 3)
        self.assertTrue(all(v["min_font_px"] >= 72 for v in r["variants"]))
        with self.assertRaises(ValueError):
            plan_thumbnails("asset1", ["un texte beaucoup trop long pour une miniature mobile"])

    def test_title_variants(self):
        r = title_variants("Quantum arrive", ["Nouveau", "Nouveau"])
        self.assertEqual(len(r["variants"]), len(set(v.lower() for v in r["variants"])))
        self.assertTrue(all(len(v) <= 100 for v in r["variants"]))
        with self.assertRaises(ValueError):
            title_variants("x" * 101)

    def test_tracking(self):
        ev = [{"type": "publish.preview", "plan_hash": "h1"},
              {"type": "publish.approved", "plan_hash": "h1"},
              {"type": "publish.done", "plan_hash": "h1", "url": "https://example.invalid/v"},
              {"type": "publish.failed", "plan_hash": "h2"},
              {"type": "other.event", "plan_hash": "h3"}]
        r = track_publications(ev)
        self.assertEqual(r["counts"]["done"], 1)
        self.assertEqual(r["counts"]["failed"], 1)
        self.assertEqual(r["publications"][0]["history"],
                         ["preview", "approved", "done"])

    def test_performance(self):
        r = analyse_performance([
            {"platform": "youtube", "views": 100, "clicks": 5, "watch_minutes": 250},
            {"platform": "youtube", "views": 100, "clicks": 5, "watch_minutes": 150}])
        y = r["by_platform"]["youtube"]
        self.assertEqual((y["views"], y["ctr"], y["avg_watch_minutes"]), (200.0, 0.05, 2.0))
        with self.assertRaises(ValueError):
            analyse_performance([{"platform": "youtube", "views": -1}])

    def test_share_and_invite(self):
        s = plan_project_share("proj1", SHA, "editor", 14)
        self.assertTrue(s["quarantine_on_import"] and s["approval_required"])
        with self.assertRaises(ValueError):
            plan_project_share("proj1", SHA, "owner")
        i = plan_invite("proj1", " Ami@Exemple.fr ", "editor")
        self.assertEqual(i["email"], "ami@exemple.fr")
        self.assertEqual(i["token_storage"], "hash-seulement")
        self.assertNotIn("token", {k for k in i if k != "token_storage"})
        for bad in [("proj1", "pas-un-email", "editor"),
                    ("proj1", "a@b.fr", "admin")]:
            with self.assertRaises(ValueError):
                plan_invite(*bad)

if __name__ == "__main__":
    unittest.main()
