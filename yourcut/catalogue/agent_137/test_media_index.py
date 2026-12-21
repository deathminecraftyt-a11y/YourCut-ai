import unittest
from yourcut.catalogue.agent_137.media_index import (
    ResourceDB, Volume, fingerprint_bytes)

FP_A, FP_B = fingerprint_bytes(b"rush-a"), fingerprint_bytes(b"rush-b")


def db():
    d = ResourceDB()
    d.add_volume(Volume("ssd", 1000, used=950))
    d.add_volume(Volume("nas", 10000, used=1000))
    d.add_library("centralisee")
    return d


class TestMediaIndex(unittest.TestCase):
    def test_db_id_unique_et_recherche_empreinte(self):  # 1197-1199
        d = db()
        r = d.register(fingerprint=FP_A, size=10, volume="nas",
                       library="centralisee", location="a.mp4")
        self.assertTrue(r.id.startswith("asset_"))
        self.assertEqual(d.get(r.id), r)
        self.assertEqual(d.search_by_fingerprint(FP_A), (r,))
        self.assertEqual(d.search_by_fingerprint("sha256:" + FP_A[:12]), (r,))
        with self.assertRaises(ValueError):
            d.register(fingerprint=FP_B, size=1, volume="nas", resource_id=r.id)
        with self.assertRaises(ValueError):
            d.search_by_fingerprint(FP_A[:4])

    def test_doublons_et_partage(self):  # 1200, 1201
        d = db()
        a = d.register(fingerprint=FP_A, size=10, volume="nas", owner="nlox")
        b = d.register(fingerprint=FP_A, size=10, volume="ssd", owner="nlox")
        d.register(fingerprint=FP_B, size=5, volume="nas", owner="nlox")
        self.assertEqual({r.id for r in d.duplicates()[0]}, {a.id, b.id})
        self.assertEqual(d.visible_to("invite"), ())
        d.share(a.id, by="nlox", with_user="invite")
        self.assertEqual([r.id for r in d.visible_to("invite")], [a.id])
        with self.assertRaises(ValueError):
            d.share(b.id, by="invite", with_user="x")

    def test_bibliotheques_volumes_deplacement(self):  # 1202-1204
        d = db()
        self.assertIn("centralisee", d.libraries)
        self.assertEqual(d.choose_volume(500).name, "nas")  # ssd presque plein
        free = d.register(fingerprint=FP_A, size=10, volume="ssd")
        d.register(fingerprint=FP_B, size=10, volume="ssd", pinned=True)
        moves = d.plan_auto_move(threshold=0.9)
        self.assertEqual([(m["resource_id"], m["to"], m["dry_run"]) for m in moves],
                         [(free.id, "nas", True)])  # épinglé exclu, rien exécuté
        self.assertEqual(d.get(free.id).volume, "ssd")

    def test_relocalisation(self):  # 1205
        d = db()
        a = d.register(fingerprint=FP_A, size=10, volume="nas", location="old/a.mp4")
        b = d.register(fingerprint=FP_B, size=10, volume="nas", location="old/b.mp4")
        d.mark_offline(a.id); d.mark_offline(b.id)
        out = d.relocalise([{"location": "new/a.mp4", "fingerprint": FP_A},
                            {"location": "x/b.mp4", "fingerprint": FP_B},
                            {"location": "y/b.mp4", "fingerprint": FP_B}])
        self.assertEqual(out, {"relocalised": [a.id], "ambiguous": [b.id],
                               "missing": []})
        self.assertTrue(d.get(a.id).online)
        self.assertEqual(d.get(a.id).location, "new/a.mp4")
        self.assertFalse(d.get(b.id).online)


if __name__ == "__main__":
    unittest.main()
