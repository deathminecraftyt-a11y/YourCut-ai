"""Lot wave2-z01 (2026-12-27) — miniatures/métadonnées/aperçus.

IDs MATRICE 77/79/104/105 branchés sur des outils MCP existants
(aucun nouvel outil, 167 outils) :

- 77 miniatures : ``yourcut.asset_list`` paramètre ``media_preview``
  -> miniature PNG mesurée localement (Pillow, pixels décodés,
  bornée, hash + base64) par média image en ligne ;
- 79 métadonnées : même paramètre -> métadonnées mesurées sur le
  fichier (format, mode, dimensions, EXIF en liste blanche, GPS
  jamais renvoyé) en plus des métadonnées de production/éditoriales
  déjà relues ;
- 104 prévisualisation avant import :
  ``yourcut.asset_deposit_list`` paramètre ``preview`` -> miniature
  + métadonnées mesurées du fichier déposé confiné, sans importer ;
- 105 image par image : ``yourcut.preview_frame`` paramètres
  ``step``/``from_artifact_id`` -> navigation pas à pas bornée
  entre aperçus stockés, avec index/total/précédent/suivant.

Limites honnêtes : miniature mesurée pour les images décodables
localement seulement (vidéo/audio = indisponible typé, aucun
décodage vidéo), image par image = cadence des aperçus stockés.
Non testé sur tablette/appareil réel ; MATRICE/manifestes intacts.
"""
import base64
import hashlib
import io
import json
import tempfile
import time
import unittest
from pathlib import Path

from PIL import Image

from yourcut.mcp.asset_import import deposit
from yourcut.mcp.server import McpServer


def _jpeg_with_exif(path):
    img = Image.new("RGB", (64, 32), (200, 40, 40))
    exif = Image.Exif()
    exif[271] = "QuantumCam"       # Make
    exif[272] = "QC-1"             # Model
    exif[306] = "2026:12:27 10:00:00"  # DateTime
    exif[274] = 1                  # Orientation
    img.save(path, format="JPEG", exif=exif)
    return path.read_bytes()


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    (bundle / "previews").mkdir()
    photo = _jpeg_with_exif(bundle / "media/photo.jpg")
    # Aperçus stockés horodatés pour l'image par image (105).
    for ticks, color in ((0, (0, 0, 0)), (1000, (90, 90, 90)),
                         (2000, (255, 255, 255))):
        Image.new("RGB", (16, 16), color).save(
            bundle / f"previews/frame_at_{ticks}.png", format="PNG")
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": 3,
        "settings": {"width": 1920, "height": 1080,
                     "fps": {"num": 25, "den": 1}},
        "assets": [{
            "id": "asset_photo", "kind": "image",
            "display_name": "photo.jpg",
            "sha256": hashlib.sha256(photo).hexdigest(),
            "paths": ["media/photo.jpg"],
            "probe": {"width": 64, "height": 32},
            "metadata": {"production": {"client": "Royalis"}},
        }, {
            "id": "asset_video", "kind": "video",
            "display_name": "clip.mp4", "sha256": "0" * 64,
            "paths": ["media/clip.mp4"],
            "probe": {"width": 1920, "height": 1080},
        }],
        "timelines": [{"id": "tl_main", "name": "Principal",
                       "clips": []}],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc), encoding="utf-8")
    return bundle


class LotWave2Z01MediaPreviewTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave2-z01-")
        make_bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)

    def call(self, name, arguments):
        started = time.perf_counter()
        r = self.srv.handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": name, "arguments": arguments}})
        self.elapsed = time.perf_counter() - started
        return r["result"]["structuredContent"]

    def test_77_79_miniature_et_metadonnees_mesurees(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        self.assertEqual(len(lst["result"]["tools"]), 169)
        out = self.call("yourcut.asset_list", {
            "project_id": "yc_demo",
            "media_preview": {"thumbnail_max_px": 32,
                              "metadata": True}})
        self.assertNotIn("error", out, out)
        by_id = {a["id"]: a for a in out["assets"]}
        thumb = by_id["asset_photo"]["thumbnail"]
        self.assertEqual(thumb["id_matrice"], 77)
        self.assertEqual(thumb["status"], "measured")
        self.assertEqual((thumb["width"], thumb["height"]), (32, 16))
        raw = base64.b64decode(thumb["data_base64"])
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         thumb["sha256"])
        self.assertEqual(thumb["size_bytes"], len(raw))
        with Image.open(io.BytesIO(raw)) as decoded:
            self.assertEqual(decoded.size, (32, 16))
        self.assertGreater(thumb["mean_color"]["r"], 150)
        meta = by_id["asset_photo"]["metadata_measured"]
        self.assertEqual(meta["id_matrice"], 79)
        self.assertEqual(meta["format"], "JPEG")
        self.assertEqual((meta["width"], meta["height"]), (64, 32))
        self.assertEqual(meta["exif"]["make"], "QuantumCam")
        self.assertEqual(meta["exif"]["model"], "QC-1")
        self.assertTrue(meta["gps_stripped"])
        self.assertNotIn("gps", json.dumps(meta).lower()
                         .replace("gps_stripped", ""))
        # Métadonnées de production existantes toujours relues.
        self.assertEqual(
            by_id["asset_photo"]["metadata"]["production"]["client"],
            "Royalis")
        # Vidéo hors ligne : indisponible typé, rien d'inventé.
        self.assertEqual(by_id["asset_video"]["thumbnail"]["status"],
                         "unavailable")
        self.assertEqual(out["media_preview"]["ids"], [77, 79])
        self.assertLess(self.elapsed, 5)

    def test_104_previsualisation_avant_import(self):
        source = Path(self.root) / "a_importer.jpg"
        _jpeg_with_exif(source)
        deposited = deposit(self.root, "yc_demo", source)
        out = self.call("yourcut.asset_deposit_list", {
            "project_id": "yc_demo",
            "preview": {"thumbnail_max_px": 32}})
        self.assertNotIn("error", out, out)
        self.assertEqual(out["total"], 1)
        asset = out["assets"][0]
        self.assertEqual(asset["asset_id"], deposited["asset_id"])
        preview = asset["preview"]
        self.assertEqual(preview["id_matrice"], 104)
        self.assertFalse(preview["imported"])
        self.assertTrue(preview["ready_for_import"])
        self.assertEqual(preview["thumbnail"]["status"], "measured")
        self.assertEqual(preview["thumbnail"]["width"], 32)
        self.assertEqual(
            preview["metadata_measured"]["exif"]["make"],
            "QuantumCam")
        # Rien n'a été importé dans le projet par la prévisualisation.
        listed = self.call("yourcut.asset_list",
                           {"project_id": "yc_demo"})
        self.assertNotIn(deposited["asset_id"],
                         [a["id"] for a in listed["assets"]])
        self.assertLess(self.elapsed, 5)

    def test_105_image_par_image_pas_a_pas(self):
        first = self.call("yourcut.preview_frame",
                          {"project_id": "yc_demo", "at_ticks": 0})
        self.assertNotIn("error", first, first)
        nav = first["frame_navigation"]
        self.assertEqual(nav["id_matrice"], 105)
        self.assertEqual((nav["index"], nav["total"]), (0, 3))
        self.assertTrue(nav["has_next"])
        self.assertFalse(nav["has_previous"])
        nxt = self.call("yourcut.preview_frame", {
            "project_id": "yc_demo", "step": 1,
            "from_artifact_id": first["preview"]["artifact_id"]})
        self.assertNotIn("error", nxt, nxt)
        self.assertEqual(nxt["preview"]["at_ticks"], 1000)
        self.assertEqual(nxt["frame_navigation"]["index"], 1)
        # Pas au-delà de la fin : borné, dit honnêtement.
        end = self.call("yourcut.preview_frame", {
            "project_id": "yc_demo", "step": 10,
            "from_artifact_id": nxt["preview"]["artifact_id"]})
        self.assertEqual(end["preview"]["at_ticks"], 2000)
        self.assertTrue(end["frame_navigation"]["at_end"])
        self.assertEqual(end["frame_navigation"]["applied_step"], 1)
        back = self.call("yourcut.preview_frame", {
            "project_id": "yc_demo", "step": -2,
            "from_artifact_id": end["preview"]["artifact_id"]})
        self.assertEqual(back["preview"]["at_ticks"], 0)
        self.assertTrue(back["frame_navigation"]["at_start"])
        self.assertLess(self.elapsed, 5)

    def test_bornes_refusees(self):
        bad_calls = [
            ("yourcut.asset_list", {"project_id": "yc_demo",
             "media_preview": {"thumbnail_max_px": 8}}),
            ("yourcut.asset_list", {"project_id": "yc_demo",
             "media_preview": {"thumbnail_max_px": 999}}),
            ("yourcut.asset_list", {"project_id": "yc_demo",
             "media_preview": {"inconnu": True}}),
            ("yourcut.asset_list", {"project_id": "yc_demo",
             "media_preview": {"thumbnail": False,
                               "metadata": False}}),
            ("yourcut.asset_deposit_list", {"project_id": "yc_demo",
             "preview": {"thumbnail_max_px": "grand"}}),
            ("yourcut.preview_frame", {"project_id": "yc_demo",
             "step": 101}),
            ("yourcut.preview_frame", {"project_id": "yc_demo",
             "step": 1, "from_artifact_id": "preview_absent"}),
        ]
        for name, args in bad_calls:
            out = self.call(name, args)
            self.assertEqual(out["error"]["code"],
                             "invalid_argument", (name, args, out))


if __name__ == "__main__":
    unittest.main()
