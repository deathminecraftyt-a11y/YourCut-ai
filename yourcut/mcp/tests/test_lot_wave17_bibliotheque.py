"""Lot17 bibliothèque (721,725,729-735) : preuve par appel MCP réel.

- 721 voix / 725 scènes animées : yourcut.library_list (130e outil,
  plafond dur) sections voices/animated_scenes, catalogue réel.
- 729/730 packs graphiques : import/export via l'écriture approuvée
  yourcut.media_organize (graphic_pack), manifeste + zip persistés
  au bundle, sha256 vérifié, réimport du manifeste exporté.
- 731 licences / 732 crédits : sections licences/credits depuis les
  preuves rights persistées (complète asset_proof_get/credit_get).
- 733 recherche ressources (auteur/étiquette/collection), 734 aperçu
  par asset (image directe + aperçu stocké + refus honnête vidéo),
  735 favoris/collections (écriture media_organize, relecture
  library_list). Serveur local réel, aucun réseau.
"""
import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

RIGHTS = {
    "source": "Wikimedia Commons",
    "source_url": "https://commons.wikimedia.org/wiki/File:Studio.jpg",
    "author": "Ada Photographe", "licence": "CC BY 4.0",
    "credit": "Photo : Ada Photographe (CC BY 4.0)",
    "attribution_required": True,
    "retrieved_at": "2026-12-20T10:00:00Z",
    "imported_at": "2026-12-20T10:00:00Z",
}


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    (bundle / "previews").mkdir()
    (bundle / "media" / "photo.jpg").write_bytes(b"\xff\xd8fake-jpeg")
    (bundle / "media" / "rush.mp4").write_bytes(b"fake-video")
    (bundle / "previews" / "asset_rush.png").write_bytes(b"\x89PNGfake")
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": 3,
        "settings": {"fps": {"num": 30, "den": 1}},
        "assets": [
            {"id": "asset_photo", "kind": "image",
             "display_name": "Portrait studio.jpg",
             "sha256": hashlib.sha256(
                 b"\xff\xd8fake-jpeg").hexdigest(),
             "paths": ["media/photo.jpg"], "rights": RIGHTS,
             "probe": {"width": 1080, "height": 1920}},
            {"id": "asset_rush", "kind": "video",
             "display_name": "Rush forêt.mp4",
             "sha256": hashlib.sha256(b"fake-video").hexdigest(),
             "paths": ["media/rush.mp4"],
             "probe": {"width": 1920, "height": 1080}},
        ],
        "timelines": [{"id": "tl_main", "name": "Principal",
                       "clips": []}],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc), encoding="utf-8")
    return bundle


class LotWave17BibliothequeTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-lot17-")
        self.bundle = make_bundle(self.root)
        self.srv = McpServer(
            self.root,
            scopes=["quantum:yourcut:read",
                    "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return (r.get("result") or {}).get("structuredContent") or r

    def write(self, args, key):
        args = {**args, "idempotency_key": key}
        first = self.call("yourcut.media_organize", args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required", first)
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call("yourcut.media_organize",
                         {**args, "approval_request_id": req})
        self.assertNotIn("error", done, done)
        return done

    def library(self, **args):
        got = self.call("yourcut.library_list", args)
        self.assertNotIn("error", got, got)
        return got

    def test_721_voix_725_scenes_et_plafond_130(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        tools = lst["result"]["tools"]
        self.assertEqual(len(tools), 169)  # plafond dur atteint
        self.assertIn("yourcut.library_list",
                      {t["name"] for t in tools})

        voices = self.library(section="voices", query="fr")
        self.assertEqual([v["voice_id"] for v in voices["voices"]],
                         ["ff_siwis"])
        self.assertFalse(voices["voices"][0]["weights_bundled"])
        self.assertTrue(all(not m["weights_bundled"]
                            for m in voices["models"]))
        self.assertTrue(any("licence" in m["licence_note"]
                            for m in voices["models"]))

        scenes = self.library(section="animated_scenes")
        self.assertEqual(scenes["total"], 6)
        self.assertTrue(all(s["kind"] == "animated_scene"
                            for s in scenes["animated_scenes"]))
        self.assertTrue(all(s["formats"] and s["props"]
                            for s in scenes["animated_scenes"]))

    def test_735_favoris_733_recherche_734_apercu(self):
        done = self.write(
            {"project_id": "yc_demo", "asset_id": "asset_photo",
             "favorite": True, "collections": ["Pack studio"],
             "tags": ["portrait"], "expected_revision": 3},
            "k17-org")
        self.assertEqual(done["revision"], 4)

        fav = self.library(section="favorites",
                           project_id="yc_demo")
        self.assertEqual([r["asset_id"] for r in fav["resources"]],
                         ["asset_photo"])
        self.assertEqual(fav["collections"],
                         [{"name": "Pack studio",
                           "asset_ids": ["asset_photo"]}])
        # 733 : recherche par auteur, étiquette, collection, licence
        for query in ("ada photographe", "portrait", "pack studio",
                      "cc by"):
            got = self.library(section="resources",
                               project_id="yc_demo", query=query)
            self.assertEqual(
                [r["asset_id"] for r in got["resources"]],
                ["asset_photo"], query)

        # 734 : image directe, aperçu stocké vidéo, refus honnête
        prev = self.library(section="preview", project_id="yc_demo",
                            asset_id="asset_photo")
        self.assertTrue(prev["preview_available"])
        self.assertEqual(prev["preview"]["source"], "asset_image")
        self.assertEqual(
            prev["preview"]["sha256"],
            hashlib.sha256(b"\xff\xd8fake-jpeg").hexdigest())
        prev = self.library(section="preview", project_id="yc_demo",
                            asset_id="asset_rush")
        self.assertEqual(prev["preview"]["source"], "stored_preview")
        bad = self.call("yourcut.library_list",
                        {"section": "preview",
                         "project_id": "yc_demo"})
        self.assertEqual(bad["error"]["code"], "invalid_argument")

    def test_729_730_pack_import_export_reimport(self):
        pack = {"action": "import", "pack_id": "pack-studio",
                "name": "Pack studio royal", "version": "1.0.0",
                "author": "Ada Photographe", "licence": "CC BY 4.0",
                "credit": "Pack : Ada Photographe (CC BY 4.0)",
                "asset_ids": ["asset_photo", "asset_rush"]}
        done = self.write({"project_id": "yc_demo",
                           "graphic_pack": pack,
                           "expected_revision": 3}, "k17-import")
        self.assertEqual(done["revision"], 4)
        self.assertEqual(len(done["graphic_pack"]["items"]), 2)
        manifest_path = (self.bundle / "library" / "graphic-packs"
                         / "pack-studio.json")
        manifest = json.loads(manifest_path.read_text(
            encoding="utf-8"))
        self.assertEqual(manifest["schema"], "yourcut.graphic-pack/1")
        self.assertEqual(manifest["licence"], "CC BY 4.0")
        doc = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        self.assertEqual(doc["graphic_packs"][0]["pack_id"],
                         "pack-studio")

        listed = self.library(section="graphic_packs",
                              project_id="yc_demo", query="studio")
        self.assertEqual(listed["total"], 1)

        done = self.write(
            {"project_id": "yc_demo",
             "graphic_pack": {"action": "export",
                              "pack_id": "pack-studio"},
             "expected_revision": 4}, "k17-export")
        export = done["export"]
        zip_path = (self.bundle / "exports" / "graphic-packs"
                    / export["file_name"])
        self.assertTrue(zip_path.is_file())
        self.assertEqual(
            export["sha256"],
            hashlib.sha256(zip_path.read_bytes()).hexdigest())
        with zipfile.ZipFile(zip_path) as archive:
            names = archive.namelist()
            self.assertIn("manifest.json", names)
            self.assertIn("files/asset_photo.jpg", names)
            exported = json.loads(archive.read("manifest.json"))
        self.assertEqual(exported["author"], "Ada Photographe")

        # Réimport du manifeste exporté sous un nouvel id.
        reimport = {k: exported[k] for k in
                    ("name", "version", "author", "licence",
                     "credit", "asset_ids")}
        done = self.write(
            {"project_id": "yc_demo",
             "graphic_pack": {"action": "import",
                              "pack_id": "pack-studio-v2",
                              **reimport},
             "expected_revision": 5}, "k17-reimport")
        self.assertEqual(done["graphic_pack"]["pack_id"],
                         "pack-studio-v2")

        # Refus typés avant approbation : licence absente, pack
        # inconnu à l'export, mélange organisation+pack.
        for args, code in (
                ({"graphic_pack": {**pack, "pack_id": "p2",
                                   "licence": ""},
                  "expected_revision": 6}, "invalid_argument"),
                ({"graphic_pack": {"action": "export",
                                   "pack_id": "absent"},
                  "expected_revision": 6}, "pack_not_found"),
                ({"graphic_pack": pack, "favorite": True,
                  "expected_revision": 6}, "invalid_argument")):
            refused = self.call(
                "yourcut.media_organize",
                {"project_id": "yc_demo",
                 "idempotency_key": "k17-refus", **args})
            self.assertEqual(refused["error"]["code"], code, refused)

    def test_731_licences_732_credits(self):
        licences = self.library(section="licences",
                                project_id="yc_demo")
        self.assertEqual(licences["total"], 2)
        self.assertEqual(licences["proof_complete"], 1)
        self.assertEqual(licences["proof_incomplete"], 1)
        by_id = {a["asset_id"]: a for a in licences["licences"]}
        self.assertEqual(by_id["asset_photo"]["licence"], "CC BY 4.0")
        self.assertIn("source", by_id["asset_rush"]["missing"])

        credits = self.library(section="credits",
                               project_id="yc_demo")
        self.assertIn("Photo : Ada Photographe (CC BY 4.0)",
                      credits["credits_block"])
        self.assertEqual(credits["attributions"][0]["author"],
                         "Ada Photographe")
        # Cohérence avec les outils existants 731/732.
        proof = self.call("yourcut.asset_proof_get",
                          {"project_id": "yc_demo"})
        self.assertNotIn("error", proof, proof)
        credit = self.call("yourcut.asset_credit_get",
                           {"project_id": "yc_demo"})
        self.assertNotIn("error", credit, credit)


if __name__ == "__main__":
    unittest.main()
