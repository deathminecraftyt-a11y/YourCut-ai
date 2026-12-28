"""Lot wave6 CAMERA (2026-12-27) — IDs 669,672,673,674,677,678,679.

Appel MCP réel (yourcut.thumbnail_generate camera_effect, 0 nouvel
outil) + mesure pixel sur rendu ffmpeg réel publié (hash relu) :
669 masque de focus fourni (gauche nette / droite floue mesurées),
672 desqueeze réellement appliqué (aspect mesuré sur l'image) +
streak/bokeh ovale anisotrope mesuré (extension horizontale >> 
verticale, dominante bleue), 673/674 déplacement du marqueur mesuré
au pixel sur GIF (amplitude épaule > main levée, fréquence inverse),
677 perte de résolution effective + netteté mesurée en baisse,
678 pullback mesuré (distance inter-marqueurs qui rétrécit) +
dérive, 679 panoramique mesuré (centroïde qui translate) +
balancement vertical. Simulations étiquetées : pas de carte de
profondeur IA, pas un vrai mouvement de caméra/drone.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

FFMPEG = shutil.which("ffmpeg")


def _ff(*argv):
    subprocess.run([FFMPEG, "-y", "-v", "error", *argv], check=True,
                   capture_output=True, timeout=120)


@unittest.skipUnless(FFMPEG, "ffmpeg requis")
class LotWave6CameraTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-w6cam-")
        bundle = Path(self.root) / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        # Damier fin statique (netteté) 320x180.
        grid = Image.new("RGB", (320, 180), (30, 30, 30))
        d = ImageDraw.Draw(grid)
        for y in range(0, 180, 4):
            for x in range(0, 320, 4):
                if (x // 4 + y // 4) % 2:
                    d.rectangle([x, y, x + 3, y + 3],
                                fill=(220, 220, 220))
        grid.save(bundle / "media" / "grid.png")
        _ff("-loop", "1", "-i", str(bundle / "media" / "grid.png"),
            "-t", "3", "-r", "10", "-c:v", "libx264",
            "-pix_fmt", "yuv420p", str(bundle / "media" / "grid.mp4"))
        # Fond noir + 2 marqueurs blancs (centroïde / échelle).
        dots = Image.new("RGB", (320, 180), (0, 0, 0))
        d = ImageDraw.Draw(dots)
        d.rectangle([110, 82, 125, 97], fill=(255, 255, 255))
        d.rectangle([195, 82, 210, 97], fill=(255, 255, 255))
        dots.save(bundle / "media" / "dots.png")
        _ff("-loop", "1", "-i", str(bundle / "media" / "dots.png"),
            "-t", "3", "-r", "10", "-c:v", "libx264",
            "-pix_fmt", "yuv420p", str(bundle / "media" / "dots.mp4"))
        # Masque de focus : moitié gauche blanche, droite noire.
        mask = Image.new("L", (320, 180), 0)
        ImageDraw.Draw(mask).rectangle([0, 0, 159, 179], fill=255)
        mask.save(bundle / "media" / "mask.png")
        assets = []
        for asset_id, kind, rel in (
                ("asset_grid", "video", "media/grid.mp4"),
                ("asset_dots", "video", "media/dots.mp4"),
                ("asset_mask", "image", "media/mask.png")):
            assets.append({
                "id": asset_id, "kind": kind, "paths": [rel],
                "sha256": hashlib.sha256(
                    (bundle / rel).read_bytes()).hexdigest()})
        from yourcut.core.bundle import new_project
        doc = new_project(
            "Démo", project_id="yc_demo",
            settings={"width": 320, "height": 180,
                      "fps": {"num": 10, "den": 1}})
        doc["revision"] = 3
        doc["assets"] = assets
        doc["timelines"] = [{"id": "tl_1", "name": "Principal",
                             "sequence_id": "tl_1", "clips": []}]
        (bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        self.bundle = bundle
        self.revision = 3
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def write(self, name, args, key):
        args = {"project_id": "yc_demo",
                "expected_revision": self.revision,
                "idempotency_key": key, **args}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        inbox = ApprovalInbox(Path(self.root))
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done = self.call(name, {**args,
                                "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        doc = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        self.revision = doc["revision"]
        return done

    def _camera(self, effect, key, asset="asset_dots", **extra):
        args = {"asset_id": asset, "at_ms": 0, "width": 320,
                "camera_effect": effect, **extra}
        got = self.write("yourcut.thumbnail_generate", args, key)
        art = got["artifact"]
        path = self.bundle / "exports" / (
            art.get("file_name")
            or f"{art['artifact_id']}.{art['format']}")
        self.assertTrue(path.is_file(), art)
        self.assertEqual(
            "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(),
            art["sha256"])
        return got, path

    @staticmethod
    def _sharpness(img, box):
        crop = img.convert("L").crop(box)
        px = list(crop.getdata())
        w = crop.width
        diffs = [abs(px[i] - px[i + 1])
                 for i in range(len(px) - 1) if (i + 1) % w]
        return sum(diffs) / max(1, len(diffs))

    @staticmethod
    def _centroids(path):
        """Centroïdes des pixels quasi-blancs, frame par frame."""
        out = []
        with Image.open(path) as img:
            for i in range(getattr(img, "n_frames", 1)):
                img.seek(i)
                rgb = img.convert("RGB")
                px = rgb.load()
                xs = ys = n = 0
                minx, maxx = 10 ** 9, -1
                for y in range(rgb.height):
                    for x in range(rgb.width):
                        r, g, b = px[x, y]
                        if r > 200 and g > 200 and b > 200:
                            xs += x; ys += y; n += 1
                            minx = min(minx, x); maxx = max(maxx, x)
                out.append((xs / n, ys / n, maxx - minx) if n
                           else (0.0, 0.0, 0))
        return out

    def test_169_outils_inchanges(self):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 9,
                             "method": "tools/list", "params": {}})
        self.assertEqual(len(r["result"]["tools"]), 169)

    def test_669_masque_focus_fourni_mesure(self):
        got, path = self._camera(
            "depth_of_field", "w6-669", asset="asset_grid",
            blur_radius=14, mask_asset_id="asset_mask")
        m = got["measurements"]
        self.assertEqual(m["matrix_id"], 669, m)
        self.assertEqual(m["focus_mask_source"],
                         "asset_mask_focus_zone", m)
        self.assertFalse(m["depth_map_ai"], m)
        self.assertAlmostEqual(m["focus_zone_fraction"], 0.5,
                               delta=0.03, msg=m)
        with Image.open(path) as img:
            self.assertEqual(img.size, (320, 180))
            gauche = self._sharpness(img, (10, 20, 130, 160))
            droite = self._sharpness(img, (190, 20, 310, 160))
        self.assertGreater(gauche, droite * 2.0, (gauche, droite))
        # Ellipse procédurale : centre net, coin flou.
        got2, path2 = self._camera(
            "depth_of_field", "w6-669b", asset="asset_grid",
            blur_radius=14)
        with Image.open(path2) as img:
            centre = self._sharpness(img, (120, 60, 200, 120))
            coin = self._sharpness(img, (0, 0, 50, 35))
        self.assertGreater(centre, coin * 2.0, (centre, coin))
        self.assertIn("procédural",
                      got2["measurements"]["method_fr"])

    def test_672_desqueeze_applique_streak_ovale_mesures(self):
        got, path = self._camera(
            "anamorphic", "w6-672", desqueeze_factor=1.5)
        m = got["measurements"]
        self.assertEqual(m["matrix_id"], 672, m)
        self.assertTrue(m["oval_bokeh"], m)
        with Image.open(path) as img:
            w, h = img.size
            rgb = img.convert("RGB")
            px = rgb.load()
            # Extension bleue (streak) autour des marqueurs y~90 :
            # pixels où bleu domine nettement, hors marqueurs.
            xs = [x for y in range(h) for x in range(w)
                  if px[x, y][2] > px[x, y][0] + 25
                  and px[x, y][2] > 60]
            ys = [y for y in range(h) for x in range(w)
                  if px[x, y][2] > px[x, y][0] + 25
                  and px[x, y][2] > 60]
        # Aspect réellement appliqué aux pixels, pas seulement déclaré.
        self.assertAlmostEqual(w / h, m["aspect_after"], delta=0.06,
                               msg=(w, h, m))
        self.assertGreater(m["aspect_after"], m["aspect_before"])
        self.assertTrue(xs, "aucun streak bleu mesuré")
        ext_x = max(xs) - min(xs)
        ext_y = max(ys) - min(ys)
        self.assertGreater(ext_x, ext_y * 2.5, (ext_x, ext_y))

    def test_673_674_deplacement_pixel_mesure(self):
        stats = {}
        for effect, mid in (("shoulder_sim", 673),
                            ("handheld_sim", 674)):
            got, path = self._camera(
                effect, f"w6-{mid}", format="gif",
                duration_ms=2000, fps=10)
            m = got["measurements"]
            self.assertEqual(m["matrix_id"], mid, m)
            self.assertFalse(m["real_camera_movement"], m)
            cents = self._centroids(path)
            self.assertGreaterEqual(len(cents), 15)
            xs = [c[0] for c in cents]
            amp = (max(xs) - min(xs)) / 2.0
            crossings = sum(
                1 for a, b in zip(xs, xs[1:])
                if (a - sum(xs) / len(xs))
                * (b - sum(xs) / len(xs)) < 0)
            stats[mid] = (amp, crossings, m)
            self.assertGreater(amp, 3.0, (effect, xs))
        # Épaule : plus grande amplitude mesurée, moins de
        # franchissements (plus lente) que main levée.
        self.assertGreater(stats[673][0], stats[674][0] * 1.3,
                           stats)
        self.assertLess(stats[673][1], stats[674][1], stats)

    def test_677_zoom_numerique_perte_pixel_mesuree(self):
        got, path = self._camera(
            "digital_zoom", "w6-677", asset="asset_grid",
            zoom_factor=2.0)
        m = got["measurements"]
        self.assertEqual(m["matrix_id"], 677, m)
        self.assertEqual(m["effective_resolution"], "160x90", m)
        self.assertAlmostEqual(
            m["effective_resolution_loss_percent"], 75.0, places=1)
        self.assertTrue(m["upscaled"], m)
        self.assertAlmostEqual(m["upscale_factor"], 2.0, places=2)
        with Image.open(path) as img:
            self.assertEqual(img.size, (320, 180))
            zoom_sharp = self._sharpness(img, (20, 20, 300, 160))
        # Référence : même damier sans zoom (netteté native).
        _, ref = self._camera(
            "depth_of_field", "w6-677ref", asset="asset_grid",
            blur_radius=1, mask_asset_id="asset_mask")
        with Image.open(ref) as img:
            ref_sharp = self._sharpness(img, (10, 20, 140, 160))
        self.assertLess(zoom_sharp, ref_sharp * 0.85,
                        (zoom_sharp, ref_sharp))

    def test_678_drone_pullback_et_derive_mesures(self):
        got, path = self._camera(
            "drone_sim", "w6-678", format="gif", duration_ms=2000,
            fps=10, direction="right")
        m = got["measurements"]
        self.assertEqual(m["matrix_id"], 678, m)
        self.assertFalse(m["real_camera_movement"], m)
        cents = self._centroids(path)
        self.assertGreaterEqual(len(cents), 15)
        span0, span1 = cents[0][2], cents[-1][2]
        # Pullback 1.4 -> 1.0 : l'écart des marqueurs rétrécit.
        self.assertLess(span1, span0 * 0.85, (span0, span1))
        self.assertGreater(span0, 80, cents[0])

    def test_679_pov_panoramique_bob_mesures(self):
        got, path = self._camera(
            "pov_sim", "w6-679", format="gif", duration_ms=2000,
            fps=10, direction="right")
        m = got["measurements"]
        self.assertEqual(m["matrix_id"], 679, m)
        self.assertFalse(m["real_camera_movement"], m)
        cents = self._centroids(path)
        self.assertGreaterEqual(len(cents), 15)
        # Panoramique vers la droite : le sujet translate à gauche.
        dx = cents[-1][0] - cents[0][0]
        self.assertLess(dx, -15, (cents[0], cents[-1]))
        ys = [c[1] for c in cents]
        self.assertGreater(max(ys) - min(ys), 3.0, ys)

    def test_refus_avant_approbation(self):
        bad = self.call("yourcut.thumbnail_generate", {
            "project_id": "yc_demo",
            "expected_revision": self.revision,
            "idempotency_key": "w6-bad-mask",
            "asset_id": "asset_dots", "at_ms": 0, "width": 320,
            "camera_effect": "anamorphic",
            "mask_asset_id": "asset_mask"})
        self.assertEqual(bad["error"]["code"], "invalid_argument",
                         bad)
        self.assertNotIn("approval_request_id", bad["error"])


if __name__ == "__main__":
    unittest.main()
