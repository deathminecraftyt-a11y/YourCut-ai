"""Lot wave2-z08 (2026-12-27) — fallback local honnête IDs
1145 DCP, 1146 IMF, 1291 Photoshop/PSD, 1300 Blender.

Aucun nouvel outil MCP (167 inchangés) : export_interchange
format=dcp_local/imf_local/blender_local et asset_import
bridge=photoshop, prouvés par appel MCP réel (approbation
renforcée + réappel) et mesures (XML parsé, hash SHA-1/SHA-256
recalculés, ffprobe, pixels PNG, sommets OBJ).

Limites honnêtes : structure DCP/IMF locale seulement, essence
au codec d'origine (pas JPEG2000-XYZ, pas MXF cinéma, pas de
KDM, pas de signature, aucun validateur DCI/IMF, NON conforme
cinéma) ; PSD = composite + métadonnées de calques parsées
localement (smart objects/texte/effets non décodés, pas
Photoshop) ; scène 3D locale OBJ/MTL/JSON + PNG rasterizer
logiciel (pas de .blend, Blender ni lancé ni prétendu).
"""
import base64
import hashlib
import json
import shutil
import struct
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.asset_import import deposit
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _psd_layered(width=64, height=48):
    """PSD minimal réel : 2 calques (1 visible, 1 masqué)."""
    layers = [
        # nom, blend, opacité, flags (2 = masqué), valeurs RGB
        (b"Fond rouge", b"norm", 255, 0, (200, 30, 30)),
        (b"Voile", b"mul ", 128, 2, (30, 30, 200)),
    ]
    records, channel_data = b"", b""
    for name, blend, opacity, flags, rgb in layers:
        records += struct.pack(">iiii", 0, 0, height, width)
        records += struct.pack(">H", 3)
        for cid in (0, 1, 2):
            records += struct.pack(">hI", cid,
                                   2 + width * height)
        pascal = bytes([len(name)]) + name
        pascal += b"\x00" * (-len(pascal) % 4)
        extra = struct.pack(">II", 0, 0) + pascal
        records += (b"8BIM" + blend
                    + bytes([opacity, 0, flags, 0])
                    + struct.pack(">I", len(extra)) + extra)
        for value in rgb:
            channel_data += (struct.pack(">H", 0)
                             + bytes([value]) * (width * height))
    layer_info = struct.pack(">h", len(layers)) + records \
        + channel_data
    if len(layer_info) % 2:
        layer_info += b"\x00"
    layer_mask = struct.pack(">I", len(layer_info)) + layer_info \
        + struct.pack(">I", 0)
    hdr = (b"8BPS" + struct.pack(">H", 1) + b"\x00" * 6
           + struct.pack(">HIIHH", 3, height, width, 8, 3))
    data = hdr + struct.pack(">II", 0, 0) \
        + struct.pack(">I", len(layer_mask)) + layer_mask \
        + struct.pack(">H", 0)
    for value in (200, 30, 30):
        data += bytes([value]) * (width * height)
    return data


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe requis")
class Wave2Z08Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.root.mkdir()
        bundle = self.root / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        self.bundle = bundle
        src = bundle / "media" / "clip.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
             "-i", "testsrc2=size=320x180:rate=10:duration=2",
             "-f", "lavfi", "-i",
             "sine=frequency=440:sample_rate=48000:duration=2",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
             "-c:a", "aac", "-shortest", str(src)],
            check=True, capture_output=True, timeout=120)
        self.src = src
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Démo z08",
            "revision": 3,
            "settings": {"width": 320, "height": 180,
                         "fps": {"num": 10, "den": 1}},
            "assets": [{"id": "asset_1", "kind": "video",
                        "sha256": _sha(src),
                        "paths": ["media/clip.mp4"]}],
            "timelines": [{"id": "tl_1", "name": "Principale",
                           "clips": [{
                               "id": "clip_1", "track": "V1",
                               "asset": "asset_1", "start_ticks": 0,
                               "source_in_ticks": 0,
                               "duration_ticks": 2 * TICKS,
                               "speed": 1, "effects": [],
                               "gain_db": 0}]}],
            "effects": [],
            "captions": [{"id": "cap_1", "language": "fr",
                          "cues": [{
                              "id": "cue_1",
                              "start_ticks": int(0.2 * TICKS),
                              "end_ticks": int(1.8 * TICKS),
                              "text": "Sous-titre z08"}]}],
            "history": {"head": None, "operations": []},
        }
        (bundle / "yourcut.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self._n = 0

    def call(self, name, args):
        self._n += 1
        r = self.srv.handle({"jsonrpc": "2.0", "id": self._n,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def revision(self):
        return self.call("yourcut.project_get",
                         {"project_id": "yc_demo"})["revision"]

    def write(self, name, args):
        self._n += 1
        args = {"project_id": "yc_demo",
                "expected_revision": self.revision(),
                "idempotency_key": f"z08-{self._n}", **args}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(req)[
            "action_hash"])
        done = self.call(name, {**args,
                                "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        return done

    def test_outils_inchanges(self):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 99,
                             "method": "tools/list", "params": {}})
        names = [t["name"] for t in r["result"]["tools"]]
        self.assertEqual(len(names), 169, names)
        for tool in ("yourcut.export_interchange",
                     "yourcut.asset_import"):
            self.assertIn(tool, names)

    def _check_package(self, fmt, matrice_id, limites):
        out = self.write("yourcut.export_interchange",
                         {"format": fmt})
        self.assertEqual(out["format"], fmt)
        self.assertEqual(out["matrice_id"], matrice_id)
        self.assertFalse(out["conforme_cinema"], out)
        self.assertTrue(out["validation"]["xml_ok"], out)
        self.assertTrue(out["validation"]["hashes_ok"], out)
        for mot in limites:
            self.assertIn(mot, " ".join(out["limites_fr"]), out)
        package = self.bundle / "exports" / out["package_id"]
        self.assertTrue(package.is_dir(), out)
        # XML réellement parsables, aucun faux .mxf cinéma.
        xmls = sorted(package.glob("*.xml"))
        self.assertGreaterEqual(len(xmls), 4, xmls)
        roots = {}
        for xml in xmls:
            roots[xml.name] = ET.parse(xml).getroot()
        self.assertEqual(list(package.rglob("*.mxf")), [])
        # PKL : chaque hash SHA-1 base64 recalculé sur le fichier.
        pkl = next(r for n, r in roots.items()
                   if n.startswith("PKL"))
        checked = 0
        for asset in pkl.iter():
            if not asset.tag.endswith("Asset"):
                continue
            fields = {c.tag.split("}")[-1]: c.text
                      for c in asset}
            if "Hash" not in fields:
                continue
            target = package / fields["OriginalFileName"]
            data = target.read_bytes()
            self.assertEqual(
                fields["Hash"],
                base64.b64encode(
                    hashlib.sha1(data).digest()).decode())
            self.assertEqual(int(fields["Size"]), len(data))
            checked += 1
        self.assertGreaterEqual(checked, 2)
        # Essence = copie exacte du média d'origine, codec inchangé.
        essence = [p for p in package.rglob("*.mp4")]
        self.assertEqual(len(essence), 1, essence)
        self.assertEqual(_sha(essence[0]), _sha(self.src))
        probe = json.loads(subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams",
             "-of", "json", str(essence[0])], check=True,
            capture_output=True, text=True).stdout)
        codecs = {s["codec_name"] for s in probe["streams"]}
        self.assertIn("h264", codecs)
        print(f"{fmt} package={out['package_id']} "
              f"fichiers={out['validation']['files']} "
              f"octets={out['validation']['total_bytes']} "
              f"pkl_hashes={checked} codecs={sorted(codecs)} "
              f"conforme_cinema=False")
        return out

    def test_1145_dcp_local(self):
        self._check_package("dcp_local", 1145,
                            ["JPEG2000", "KDM", "validateur"])

    def test_1146_imf_local(self):
        self._check_package("imf_local", 1146,
                            ["App#2e", "JPEG2000", "validateur"])

    def test_1291_photoshop_psd_local(self):
        psd = Path(self.tmp.name) / "affiche.psd"
        psd.write_bytes(_psd_layered())
        deposited = deposit(self.root, "yc_demo", psd,
                            kind="image")
        out = self.write("yourcut.asset_import", {
            "asset_id": deposited["asset_id"], "kind": "image",
            "sha256": deposited["sha256"],
            "bridge": "photoshop"})
        bridge = out["photoshop_bridge"]
        self.assertFalse(bridge["photoshop_lance"], bridge)
        self.assertEqual((bridge["width"], bridge["height"]),
                         (64, 48))
        layers = bridge["layers"]
        self.assertEqual([l["name"] for l in layers],
                         ["Fond rouge", "Voile"])
        self.assertEqual(layers[0]["opacity"], 255)
        self.assertTrue(layers[0]["visible"])
        self.assertEqual(layers[0]["blend_mode"], "norm")
        self.assertEqual(layers[1]["opacity"], 128)
        self.assertFalse(layers[1]["visible"])
        self.assertEqual(layers[1]["blend_mode"].strip(), "mul")
        self.assertEqual(layers[0]["bounds"],
                         {"top": 0, "left": 0, "bottom": 48,
                          "right": 64})
        self.assertIn("smart", " ".join(
            bridge["pertes_fr"]).lower())
        layers_file = self.bundle / bridge["layers_file"]
        self.assertEqual(_sha(layers_file),
                         bridge["layers_sha256"])
        self.assertEqual(
            json.loads(layers_file.read_text())["layers"],
            layers)
        png = self.bundle / bridge["composite_file"]
        self.assertEqual(_sha(png), bridge["composite_sha256"])
        probe = json.loads(subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams",
             "-of", "json", str(png)], check=True,
            capture_output=True, text=True).stdout)
        stream = probe["streams"][0]
        self.assertEqual((stream["width"], stream["height"]),
                         (64, 48))
        print(f"1291 PSD calques={len(layers)} "
              f"composite={png.stat().st_size} o "
              f"{stream['width']}x{stream['height']} "
              f"photoshop_lance=False")

    def test_1300_blender_local_sans_blender(self):
        self.write("yourcut.scene3d_position_set", {
            "object_id": "cube1",
            "position": {"x": 0.5, "y": 0, "z": 0}})
        self.write("yourcut.scene3d_material_set", {
            "object_id": "cube1", "color": "#2255cc",
            "metallic": 0.2, "roughness": 0.4})
        out = self.write("yourcut.export_interchange",
                         {"format": "blender_local"})
        self.assertEqual(out["matrice_id"], 1300)
        self.assertFalse(out["blender_lance"], out)
        self.assertFalse(out["fichier_blend"], out)
        package = self.bundle / "exports" / out["package_id"]
        obj = (package / "scene.obj").read_text()
        vertices = [l for l in obj.splitlines()
                    if l.startswith("v ")]
        faces = [l for l in obj.splitlines()
                 if l.startswith("f ")]
        self.assertEqual(len(vertices), 8, obj)
        self.assertEqual(len(faces), 6, obj)
        self.assertIn("cube1", obj)
        self.assertIn("2255cc",
                      (package / "scene.mtl").read_text().lower()
                      .replace(" ", ""))
        scene = json.loads(
            (package / "scene.json").read_text())
        self.assertIn("cube1", scene["scene"]["objects"])
        png = package / "preview.png"
        self.assertEqual(_sha(png), out["preview_sha256"])
        self.assertGreater(out["preview_non_background_ratio"],
                           0.01, out)
        self.assertEqual(list(package.rglob("*.blend")), [])
        print(f"1300 scène locale sommets={len(vertices)} "
              f"faces={len(faces)} preview={png.stat().st_size} o "
              f"non_fond={out['preview_non_background_ratio']} "
              f"blender_lance=False")


    def test_refus_avant_approbation(self):
        # Timeline inconnue : essence vide, refus typé, aucune
        # demande d'approbation déposée.
        bad = self.call("yourcut.export_interchange", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "z08-bad-timeline",
            "format": "dcp_local", "timeline_id": "tl_absente"})
        self.assertEqual(bad["error"]["code"], "asset_not_found",
                         bad)
        self.assertNotIn("approval_request_id",
                         json.dumps(bad, ensure_ascii=False))
        # bridge=photoshop sur un asset non-PSD déposé : refus.
        png = Path(self.tmp.name) / "photo.png"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
             "-i", "color=c=blue:size=64x48", "-frames:v", "1",
             str(png)], check=True, capture_output=True,
            timeout=60)
        deposited = deposit(self.root, "yc_demo", png,
                            kind="image")
        bad = self.call("yourcut.asset_import", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "z08-bad-psd",
            "asset_id": deposited["asset_id"], "kind": "image",
            "sha256": deposited["sha256"],
            "bridge": "photoshop"})
        self.assertEqual(bad["error"]["code"],
                         "asset_kind_mismatch", bad)
        self.assertNotIn("approval_request_id",
                         json.dumps(bad, ensure_ascii=False))
        print("refus avant approbation : asset_not_found + "
              "asset_kind_mismatch, aucune demande déposée")


if __name__ == "__main__":
    unittest.main()
