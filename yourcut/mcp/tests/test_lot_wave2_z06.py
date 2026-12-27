"""Lot wave2-z06 (2026-12-27) : IDs moteur_separe 65,76,327,335,
341,421 — fallback local réel pur stdlib, sans moteur externe/GPL.

Appels MCP réels (McpServer.handle + approbation locale), fichiers
produits relus et mesurés : 65 import OBJ (kind modele3d) + aperçu
wireframe PNG, 76 conversion WAV 8k mono -> 16k stéréo et BMP->PNG,
327 compositing nodal DAG évalué en pixels, 335 carte de profondeur
heuristique mesurée (pas un modèle ML), 341 personnage 2D squelette
FK keyframé (planche de frames), 421 synchronisation texte/voix par
enveloppe d'énergie WAV (pas faster-whisper). Sans fallback=local,
le refus engine_unavailable wave41 reste la règle.
"""
import hashlib
import io
import json
import math
import pathlib
import struct
import tempfile
import unittest
import wave
import zlib

from yourcut.core.bundle import create_bundle
from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.asset_import import deposit
from yourcut.mcp.server import McpServer

OBJ = """# cube
v 0 0 0
v 1 0 0
v 1 1 0
v 0 1 0
v 0 0 1
v 1 0 1
v 1 1 1
v 0 1 1
f 1 2 3 4
f 5 6 7 8
f 1 2 6 5
f 2 3 7 6
f 3 4 8 7
f 4 1 5 8
"""


def png_bytes(width, height, pixel):
    raw = b"".join(
        b"\x00" + b"".join(bytes(pixel(x, y)) for x in range(width))
        for y in range(height))

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)
                              & 0xFFFFFFFF))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height,
                                         8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


def bmp_bytes(width, height):
    row = width * 3 + (-width * 3) % 4
    data = b"".join(
        b"".join(bytes((x * 4 % 256, y * 4 % 256, 128))
                 for x in range(width)) + b"\x00" * (row - width * 3)
        for y in range(height))
    header = (b"BM" + struct.pack("<IHHI", 54 + len(data), 0, 0, 54)
              + struct.pack("<IiiHHIIiiII", 40, width, height, 1, 24,
                            0, len(data), 2835, 2835, 0, 0))
    return header + data


def wav_bytes(rate=8000, channels=1, bursts=((0.1, 0.4), (0.7, 1.0),
                                             (1.3, 1.6)), dur=1.8):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        frames = []
        for i in range(int(rate * dur)):
            t = i / rate
            amp = 12000 if any(a <= t < b for a, b in bursts) else 0
            val = int(amp * math.sin(2 * math.pi * 440 * t))
            frames.append(struct.pack("<h", val) * channels)
        wf.writeframes(b"".join(frames))
    return buf.getvalue()


class LotWave2Z06Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.bundle = self.root / "demo.yourcut"
        doc = create_bundle(
            self.bundle, "Wave2Z06",
            settings={"width": 320, "height": 180,
                      "fps": {"num": 25, "den": 1}})
        self.pid, self.rev = doc["project_id"], doc["revision"]
        files = {
            "asset_voice": ("audio", "media/voice.wav", wav_bytes()),
            "asset_img": ("image", "media/img.png", png_bytes(
                64, 48, lambda x, y: (200, 200, 200)
                if 20 <= x < 44 and 12 <= y < 36
                else (30, 30, 90))),
            "asset_bmp": ("image", "media/img.bmp", bmp_bytes(16, 12)),
        }
        assets = []
        for asset_id, (kind, rel, data) in files.items():
            (self.bundle / rel).parent.mkdir(parents=True,
                                             exist_ok=True)
            (self.bundle / rel).write_bytes(data)
            assets.append({
                "id": asset_id, "kind": kind,
                "sha256": hashlib.sha256(data).hexdigest(),
                "paths": [rel]})
        doc["assets"] = assets
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        self.srv = McpServer(
            self.root, scopes=["quantum:yourcut:read",
                               "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self._n = 0

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return (r.get("result") or {}).get("structuredContent") or r

    def write(self, name, args):
        self._n += 1
        args = {**args, "project_id": self.pid,
                "expected_revision": self.rev,
                "idempotency_key": f"z06-{self._n}"}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(self.root)
        loop.approve(req, expected_hash=loop.pending(req)["action_hash"])
        done = self.call(name, {**args, "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        self.rev = done.get("revision") or done.get(
            "result_revision") or self.rev
        return done

    def external(self, action, **extra):
        return self.write("yourcut.template_render_create", {
            "external_engine_action": {"fallback": "local", **action},
            **extra})

    def artifact_bytes(self, done):
        art = done["artifact"]
        name = art.get("file_name") or (
            f"{art['artifact_id']}.{art['format']}")
        data = (self.bundle / "exports" / name).read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         art["sha256"].removeprefix("sha256:"))
        self.assertEqual(len(data), art["size_bytes"])
        return data

    def test_65_import_obj_et_apercu_wireframe(self):
        src = self.root / "cube.obj"
        src.write_text(OBJ, encoding="utf-8")
        dep = deposit(self.root, self.pid, src, kind="modele3d")
        self.assertEqual(dep["kind"], "modele3d", dep)
        self.assertEqual(dep["format"], "obj")
        self.assertEqual(dep["model3d"]["vertices"], 8)
        self.assertEqual(dep["model3d"]["faces"], 12)  # 6 quads triangulés
        done = self.write("yourcut.asset_import", {
            "asset_id": dep["asset_id"], "kind": "modele3d",
            "sha256": dep["sha256"]})
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        entry = next(a for a in doc["assets"]
                     if a["id"] == dep["asset_id"])
        self.assertEqual(entry["kind"], "modele3d")
        self.assertTrue((self.bundle / entry["paths"][0]).is_file())
        got = self.external(
            {"action": "model3d_import",
             "asset_id": dep["asset_id"]}, width=320, height=240)
        m = got["measurements"]
        self.assertEqual((m["matrix_id"], m["vertices"], m["faces"]),
                         (65, 8, 12))
        self.assertEqual(m["bbox_max"], [1.0, 1.0, 1.0])
        self.assertGreater(m["drawn_pixels"], 100)
        self.assertTrue(self.artifact_bytes(got).startswith(
            b"\x89PNG"))

    def test_65_obj_invalide_refuse_au_depot(self):
        src = self.root / "faux.obj"
        src.write_text("v 0 0\nf 1 2 9\n", encoding="utf-8")
        with self.assertRaises(Exception):
            deposit(self.root, self.pid, src, kind="modele3d")

    def test_76_conversion_wav_et_bmp_png(self):
        got = self.external(
            {"action": "media_convert", "asset_id": "asset_voice",
             "target": {"format": "wav", "sample_rate_hz": 16000,
                        "channels": 2}})
        m = got["measurements"]
        self.assertEqual(m["matrix_id"], 76)
        self.assertEqual((m["before"]["sample_rate_hz"],
                          m["before"]["channels"]), (8000, 1))
        self.assertEqual((m["after"]["sample_rate_hz"],
                          m["after"]["channels"]), (16000, 2))
        data = self.artifact_bytes(got)
        with wave.open(io.BytesIO(data)) as wf:
            self.assertEqual((wf.getframerate(), wf.getnchannels()),
                             (16000, 2))
            self.assertAlmostEqual(wf.getnframes() / 16000, 1.8,
                                   delta=0.02)
        got2 = self.external(
            {"action": "media_convert", "asset_id": "asset_bmp",
             "target": {"format": "png"}})
        self.assertEqual(got2["measurements"]["after"]["format"],
                         "png")
        self.assertTrue(self.artifact_bytes(got2).startswith(
            b"\x89PNG"))

    def test_327_compositing_nodal_dag(self):
        got = self.external({
            "action": "composite_node_graph_apply",
            "nodes": [
                {"node_id": "rouge", "kind": "solid",
                 "color": [255, 0, 0]},
                {"node_id": "degrade", "kind": "gradient",
                 "color": [0, 0, 0], "color2": [255, 255, 255]},
                {"node_id": "melange", "kind": "blend",
                 "mode": "multiply"},
                {"node_id": "sortie", "kind": "invert"}],
            "edges": [
                {"from_node": "rouge", "to_node": "melange"},
                {"from_node": "degrade", "to_node": "melange"},
                {"from_node": "melange", "to_node": "sortie"}]},
            width=320, height=180)
        m = got["measurements"]
        self.assertEqual(m["matrix_id"], 327)
        self.assertEqual(m["node_order"][-1], "sortie")
        # multiply rouge x dégradé gris -> canal vert/bleu nuls,
        # invert -> vert/bleu pleins, rouge moyen ~127 inversé.
        self.assertGreater(m["mean_rgb"][1], 250)
        self.assertGreater(m["mean_rgb"][2], 250)
        self.assertTrue(100 < m["mean_rgb"][0] < 155)
        self.assertTrue(self.artifact_bytes(got).startswith(
            b"\x89PNG"))

    def test_335_profondeur_heuristique_mesuree(self):
        got = self.external(
            {"action": "depth_reconstruct",
             "asset_id": "asset_img"})
        m = got["measurements"]
        self.assertEqual(m["matrix_id"], 335)
        self.assertIn("heuristique", m["method"])
        self.assertLess(m["depth_min"], m["depth_max"])
        # Rectangle clair central = plus proche (profondeur haute)
        # que le fond sombre : écart mesuré réel.
        self.assertGreater(m["center_mean"] - m["corner_mean"], 0.2)
        self.assertTrue(self.artifact_bytes(got).startswith(
            b"\x89PNG"))

    def test_341_personnage_2d_keyframes(self):
        got = self.external({
            "action": "animation_character",
            "character": {"frames": 6, "fps": 12, "keyframes": [
                {"frame": 0, "angles": {"shoulder_r": -20,
                                        "elbow_r": -10,
                                        "hip_r": 10, "knee_r": 5}},
                {"frame": 5, "angles": {"shoulder_r": -140,
                                        "elbow_r": -40,
                                        "hip_r": -25,
                                        "knee_r": 30}}]}},
            width=320, height=240)
        m = got["measurements"]
        self.assertEqual(m["matrix_id"], 341)
        self.assertEqual(m["frames"], 6)
        self.assertEqual(len(m["poses"]), 6)
        first = m["poses"][0]["wrist_r"]
        last = m["poses"][-1]["wrist_r"]
        self.assertGreater(abs(last[1] - first[1]), 0.2)
        self.assertGreater(m["drawn_pixels"], 200)
        self.assertTrue(self.artifact_bytes(got).startswith(
            b"\x89PNG"))

    def test_421_sync_texte_voix_enveloppe(self):
        got = self.write("yourcut.captions_generate", {
            "asset_id": "asset_voice", "mode": "text_sync_voice",
            "script_text": "Bonjour le monde"})
        m = got["measurements"]
        self.assertEqual(m["matrix_id"], 421)
        words = got["words"]
        self.assertEqual([w["word"] for w in words],
                         ["Bonjour", "le", "monde"])
        # 3 rafales à 0.1-0.4 / 0.7-1.0 / 1.3-1.6 s mesurées.
        for word, start in zip(words, (100, 700, 1300)):
            self.assertAlmostEqual(word["start_ms"], start, delta=120)
            self.assertGreater(word["end_ms"], word["start_ms"])
        self.assertIn("-->", got["srt"])
        self.artifact_bytes(got)

    def test_sans_fallback_refus_moteur_inchange(self):
        got = self.call("yourcut.template_render_create", {
            "project_id": self.pid, "expected_revision": self.rev,
            "idempotency_key": "z06-refus",
            "external_engine_action": {
                "action": "depth_reconstruct",
                "asset_id": "asset_img"}})
        self.assertEqual((got.get("error") or {}).get("code"),
                         "engine_unavailable", got)

    def test_capabilities_fallback_promouvable(self):
        got = self.call("yourcut.system_capability_list", {})
        states = {s["matrix_id"]: s
                  for s in got["external_engines"]}
        for matrix_id in (65, 76, 327, 335, 341, 421):
            state = states[matrix_id]
            self.assertTrue(state["fallback_local_wired"], state)
            self.assertTrue(state["promotable"], state)
            self.assertFalse(state["engine_present"], state)


if __name__ == "__main__":
    unittest.main()
