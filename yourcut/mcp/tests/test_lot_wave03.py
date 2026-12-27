"""Lot wave03 import (2026-12-27) — ids 43/48/53/63/64/91.

Preuve par appel MCP réel (McpServer.handle, approbations humaines
embarquées) sur fixtures générées dans le test :
- 43 image : PNG généré déposé puis asset_import, hash/probe vérifiés.
- 48 séquence : 3 PNG numérotés (trou au 3) assemblés en vidéo,
  fps/durée/couleurs de frames mesurés, trou rapporté.
- 53 AAF : fixture AAF réel du repo (SoundCraft, écrit par pyaaf2)
  copié en racine, interchange_import apply=true relinké sur les
  WAV générés importés, timeline relue (clips/start/source_in).
- 63 transition : preset JSON déposé/importé, catalogue fusionné,
  transition_set posé avec ses paramètres, relu dans le bundle.
- 64 modèle : modèle graphique JSON importé, aperçu PNG rendu et
  pixel vérifié ; .mogrt refusé au dépôt.
- 91 couleur : asset_list dominant_color retrouve l'image rouge
  avant la bleue, distance mesurée.
"""
import hashlib
import json
import shutil
import struct
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.asset_import import AssetImportError, deposit
from yourcut.mcp.server import McpServer

TPM = 254_016_000
REPO = Path(__file__).resolve().parents[3]
AAF_FIXTURE = (REPO / "craft/soundcraft/crates/engine/tests/fixtures"
               / "synthetic-two-tracks.aaf")
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    (bundle / "media" / "clip1.mp4").write_bytes(b"fake")
    clips = [
        {"id": "clip_01", "track": "V1", "asset": "asset_01",
         "start_ticks": 0, "duration_ticks": 4000 * TPM,
         "source_in_ticks": 0, "speed": 1, "effects": []},
        {"id": "clip_02", "track": "V1", "asset": "asset_01",
         "start_ticks": 4000 * TPM, "duration_ticks": 4000 * TPM,
         "source_in_ticks": 0, "speed": 1, "effects": []},
    ]
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave03", "revision": 3,
        "parent_revision_hash": "sha256:" + "0" * 64,
        "generator": "test",
        "settings": {"width": 320, "height": 240,
                     "fps": {"num": 30, "den": 1},
                     "color": {"working": "rec709",
                               "output": "rec709"},
                     "language": "fr", "export_preset": "default"},
        "documents": [],
        "assets": [{"id": "asset_01", "kind": "video",
                    "sha256": "a" * 64,
                    "paths": ["media/clip1.mp4"]}],
        "timelines": [{"id": "tl_01", "name": "Principale",
                       "sequence_id": "seq1", "clips": clips}],
        "effects": [], "captions": [], "ai_generations": [],
        "history": {"head": None,
                    "journal_path": "history/journal.jsonl"},
        "extensions": {},
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle

def png(path, color, size=(64, 48)):
    from PIL import Image
    Image.new("RGB", size, color).save(path, format="PNG")
    return path


def wav(path, seconds=8, channels=1):
    with wave.open(str(path), "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(2)
        out.setframerate(48000)
        frame = struct.pack("<h", 4000) * channels
        out.writeframes(frame * 48000 * seconds)
    return path


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave03Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.bundle = make_bundle(self.root)
        self.fixtures = Path(self.tmp.name) / "fixtures"
        self.fixtures.mkdir()
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self._id = 0
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        self._id += 1
        r = self.srv.handle({"jsonrpc": "2.0", "id": self._id,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        result = r["result"]
        return result["structuredContent"], result["isError"]

    def approved(self, name, args, key):
        args = {**args, "idempotency_key": key}
        payload, err = self.call(name, args)
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        payload, err = self.call(
            name, {**args, "approval_request_id": req})
        self.assertFalse(err, payload)
        return payload

    def import_asset(self, deposited, key, revision=3, **extra):
        return self.approved("yourcut.asset_import", {
            "project_id": "yc_demo", "expected_revision": revision,
            "asset_id": deposited["asset_id"],
            "kind": deposited["kind"],
            "sha256": deposited["sha256"], **extra}, key)

    def doc(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))

    def test_imports_43_48_53_63_64_91(self):
        # -- 43 + 91 : images rouge/bleue générées -------------------
        rouge = deposit(self.root, "yc_demo",
                        png(self.fixtures / "rouge.png", (220, 20, 20)),
                        kind="image")
        bleu = deposit(self.root, "yc_demo",
                       png(self.fixtures / "bleu.png", (20, 20, 220)),
                       kind="image")
        self.assertEqual(
            rouge["probe"]["dominant_color"]["hex"][:3], "#DC")
        done = self.import_asset(rouge, "w03-rouge")
        self.assertEqual(done["kind"], "image")
        self.assertFalse(done["already_imported"])
        self.import_asset(bleu, "w03-bleu")
        entry = next(a for a in self.doc()["assets"]
                     if a["id"] == rouge["asset_id"])
        stored = self.bundle / entry["paths"][0]
        self.assertEqual(
            hashlib.sha256(stored.read_bytes()).hexdigest(),
            rouge["sha256"])
        self.assertEqual(entry["probe"]["width"], 64)

        payload, err = self.call("yourcut.asset_list", {
            "project_id": "yc_demo", "kind": "image",
            "dominant_color": "#FF0000", "color_tolerance": 120})
        self.assertFalse(err, payload)
        ids = [a["id"] for a in payload["assets"]]
        self.assertEqual(ids[0], rouge["asset_id"], payload)
        self.assertLess(payload["assets"][0]["color_distance"], 60)
        payload, err = self.call("yourcut.asset_list", {
            "project_id": "yc_demo", "dominant_color": "rouge"})
        self.assertTrue(err)
        self.assertEqual(payload["error"]["code"], "invalid_argument")

        # -- 48 : séquence 1,2,4 (trou rapporté) à 10 ips -----------
        frames = []
        for number, color in ((1, (255, 0, 0)), (2, (0, 255, 0)),
                              (4, (0, 0, 255))):
            frames.append(deposit(
                self.root, "yc_demo",
                png(self.fixtures / f"frame_{number:04d}.png", color),
                kind="image"))
        done = self.import_asset(
            frames[0], "w03-seq",
            sequence_asset_ids=[f["asset_id"] for f in frames],
            sequence_fps=10)
        self.assertEqual(done["kind"], "video")
        self.assertEqual(done["sequence"]["frame_count"], 3)
        self.assertEqual(done["sequence"]["gaps"], [3])
        self.assertAlmostEqual(done["sequence"]["duration_s"], 0.3)
        seq_entry = next(a for a in self.doc()["assets"]
                         if a["id"] == done["asset_id"])
        seq_file = self.bundle / seq_entry["paths"][0]
        probe = json.loads(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "stream=width,height,avg_frame_rate,nb_frames",
             "-show_entries", "format=duration", "-of", "json",
             str(seq_file)], check=True, capture_output=True,
            text=True).stdout)
        stream = probe["streams"][0]
        self.assertEqual((stream["width"], stream["height"]), (64, 48))
        self.assertAlmostEqual(float(probe["format"]["duration"]),
                               0.3, delta=0.05)
        # Couleurs des frames dans l'ordre rouge, vert, bleu.
        raw = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(seq_file),
             "-vf", "scale=1:1", "-f", "rawvideo",
             "-pix_fmt", "rgb24", "-"],
            check=True, capture_output=True).stdout
        pixels = [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)]
        self.assertGreaterEqual(len(pixels), 3, pixels)
        self.assertGreater(pixels[0][0], 150)   # rouge
        self.assertGreater(pixels[1][1], 120)   # vert
        self.assertGreater(pixels[2][2], 150)   # bleu
        # Réimport même séquence : no-op, pas de doublon.
        again = self.import_asset(
            frames[0], "w03-seq-2",
            sequence_asset_ids=[f["asset_id"] for f in frames],
            sequence_fps=10)
        self.assertTrue(again["already_imported"])
        self.assertEqual(again["asset_id"], done["asset_id"])

        # -- 63 : transition importée puis posée ---------------------
        transition_file = self.fixtures / "fondu-violet.json"
        transition_file.write_text(json.dumps({
            "schema": "yourcut.transition/1", "id": "fondu-violet",
            "name_fr": "Fondu violet", "transition_kind": "dip_to_color",
            "duration_ms": 600, "color": "#7c3aed"}),
            encoding="utf-8")
        deposited = deposit(self.root, "yc_demo", transition_file,
                            kind="transition")
        self.assertEqual(deposited["transition"]["color"], "#7C3AED")
        done = self.import_asset(deposited, "w03-transition")
        self.assertEqual(done["transition"]["duration_ms"], 600)
        payload, err = self.call("yourcut.transition_catalog",
                                 {"project_id": "yc_demo"})
        self.assertFalse(err, payload)
        self.assertEqual(payload["source"], "bundle")
        imported = next(e for e in payload["entries"]
                        if e["id"] == "fondu-violet")
        self.assertEqual(imported["transition_kind"], "dip_to_color")
        self.assertIn("crossfade",
                      {e["id"] for e in payload["entries"]})
        ops = [{"op": "transition.set", "params": {
            "transition_id": "tr_violet", "from_clip_id": "clip_01",
            "to_clip_id": "clip_02",
            "transition_kind": imported["transition_kind"],
            "duration_ms": imported["duration_ms"],
            "color": imported["color"]}}]
        preview, err = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo", "expected_revision": 3,
            "operations": ops, "summary_fr": "Transition importée"})
        self.assertFalse(err, preview)
        self.srv.approve_plan(preview["plan_id"],
                              expected_hash=preview["plan_hash"])
        done, err = self.call("yourcut.transition_set", {
            "project_id": "yc_demo", "transition_id": "tr_violet",
            "clip_id": "clip_01", "next_clip_id": "clip_02",
            "transition_kind": "dip_to_color", "duration_ms": 600,
            "color": "#7C3AED", "plan_id": preview["plan_id"],
            "plan_hash": preview["plan_hash"], "expected_revision": 3,
            "idempotency_key": "w03-tr-set"})
        self.assertFalse(err, done)
        self.assertEqual(self.doc()["transitions"][0]["kind"],
                         "dip_to_color")
        self.assertEqual(self.doc()["transitions"][0]["color"],
                         "#7C3AED")
        self.assertEqual(self.doc()["revision"], 4)

        # -- 64 : modèle graphique + aperçu pixel, .mogrt refusé -----
        modele_file = self.fixtures / "carton.json"
        modele_file.write_text(json.dumps({
            "schema": "yourcut.graphic-template/1", "id": "carton-test",
            "name_fr": "Carton test", "category": "titre",
            "width": 320, "height": 240, "background": "#101828",
            "elements": [
                {"kind": "shape", "shape": "rect", "x": 0.25,
                 "y": 0.25, "w": 0.5, "h": 0.5, "fill": "#1D4ED8"},
                {"kind": "text", "x": 0.3, "y": 0.4, "w": 0.4,
                 "h": 0.2, "fill": "#FFFFFF", "text": "Royalis",
                 "font_size": 32}]}), encoding="utf-8")
        deposited = deposit(self.root, "yc_demo", modele_file,
                            kind="modele")
        done = self.import_asset(deposited, "w03-modele", revision=4)
        self.assertEqual(done["modele"]["elements_count"], 2)
        entry = next(a for a in self.doc()["assets"]
                     if a["id"] == deposited["asset_id"])
        self.assertEqual(entry["kind"], "modele")
        preview_file = self.bundle / entry["paths"][1]
        from PIL import Image
        with Image.open(preview_file) as image:
            self.assertEqual(image.size, (320, 240))
            # Centre du rectangle bleu royal (hors texte).
            self.assertEqual(image.getpixel((160, 170)),
                             (0x1D, 0x4E, 0xD8))
            self.assertEqual(image.getpixel((5, 5)), (0x10, 0x18, 0x28))
        mogrt = self.fixtures / "modele.mogrt"
        mogrt.write_bytes(b"PK\x03\x04" + b"\x00" * 200)
        with self.assertRaises(AssetImportError):
            deposit(self.root, "yc_demo", mogrt, kind="modele")
        bad_transition = self.fixtures / "bad.json"
        bad_transition.write_text(json.dumps({
            "schema": "yourcut.transition/1", "id": "bad",
            "name_fr": "Bad", "transition_kind": "explosion",
            "duration_ms": 100}), encoding="utf-8")
        with self.assertRaises(AssetImportError):
            deposit(self.root, "yc_demo", bad_transition,
                    kind="transition")

        # -- 53 : AAF réel relinké sur WAV générés -------------------
        for name, channels in (("Diálogo á #1.wav", 1),
                               ("Ambiente estéreo.wav", 2)):
            deposited = deposit(
                self.root, "yc_demo",
                wav(self.fixtures / name, channels=channels),
                kind="audio")
            self.import_asset(deposited, f"w03-{name}", revision=4)
        shutil.copyfile(AAF_FIXTURE, self.root / "montage.aaf")
        done = self.approved("yourcut.interchange_import", {
            "project_id": "yc_demo", "expected_revision": 4,
            "file": "montage.aaf", "format": "aaf", "apply": True},
            "w03-aaf")
        self.assertEqual(done["source_format"], "aaf")
        self.assertEqual(done["clip_count"], 3)
        self.assertEqual(done["timeline"]["name"],
                         "Clase AAF — cortes y handles")
        tracks = done["timeline"]["tracks"]
        self.assertEqual([t["name"] for t in tracks],
                         ["01 Diálogo", "02 Ambiente estéreo"])
        clips = tracks[0]["clips"]
        self.assertEqual(
            [(c["start_ms"], c["duration_ms"], c["source_in_ms"])
             for c in clips],
            [(1000, 2000, 1000), (4000, 1000, 3500)])
        self.assertEqual(
            [(c["start_ms"], c["duration_ms"], c["source_in_ms"])
             for c in tracks[1]["clips"]], [(0, 5000, 1500)])
        # Timeline appliquée relue dans le bundle (révision +1).
        doc = self.doc()
        self.assertEqual(doc["revision"], 5)
        applied = [t for t in doc["timelines"] if t["id"] != "tl_01"]
        self.assertEqual(len(applied), 1, doc["timelines"])
        self.assertEqual(len(applied[0]["clips"]), 3)
        starts = sorted(c["start_ticks"] // TPM
                        for c in applied[0]["clips"])
        self.assertEqual(starts, [0, 1000, 4000])


if __name__ == "__main__":
    unittest.main()
