"""Lot wave50-34 (2026-12-27) — IA/bibliothèques, appel MCP réel.

654 correction couleurs auto + 655 correspondance des plans
(color_match_apply mode=auto|shot_match multi-références),
658 suggestions + 665 orchestration + 699 métadonnées caméra
(qa_check modes lecture), 670/671 flous arrière/avant-plan,
675 travelling, 676 zoom optique, 689 capteurs, 696 bordures,
697 ratios, 698 désanamorphose, 700 profils caméra
(thumbnail_generate camera_effect), bibliothèques 706/708/709/
710/711/713/714/715/716/717/718/722/723/724 (template_list +
template_render_create, procédural étiqueté, persistance bundle)
et 719 bruitages (audio_bounce_create). Aucun nouvel outil.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

FFMPEG = shutil.which("ffmpeg")


def _ff(*argv):
    subprocess.run([FFMPEG, "-y", "-v", "error", *argv], check=True,
                   capture_output=True, timeout=120)


@unittest.skipUnless(FFMPEG, "ffmpeg requis")
class LotWave34Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave34-")
        bundle = Path(self.root) / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        # Source avec dominante chaude + métadonnées caméra.
        _ff("-f", "lavfi", "-i",
            "testsrc2=size=320x180:rate=10:duration=3",
            "-vf", "colorbalance=rs=0.35:bs=-0.35,eq=saturation=1.2",
            "-metadata", "make=YourCutTest",
            "-metadata", "model=CamX1",
            "-movflags", "use_metadata_tags",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            str(bundle / "media" / "rush.mp4"))
        _ff("-f", "lavfi", "-i",
            "testsrc2=size=320x180:rate=10:duration=3",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            str(bundle / "media" / "ref.mp4"))
        _ff("-f", "lavfi", "-i",
            "smptebars=size=320x180:rate=10:duration=2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            str(bundle / "media" / "ref2.mp4"))
        # Masque sujet (blanc au centre) + logo utilisateur.
        mask = Image.new("L", (320, 180), 0)
        from PIL import ImageDraw
        ImageDraw.Draw(mask).ellipse([110, 25, 210, 160], fill=255)
        mask.save(bundle / "media" / "mask.png")
        logo = Image.new("RGBA", (120, 80), (0, 0, 0, 0))
        d = ImageDraw.Draw(logo)
        d.ellipse([10, 5, 70, 65], fill=(124, 58, 237, 255))
        d.text((75, 30), "YC", fill=(255, 255, 255, 255))
        logo.save(bundle / "media" / "logo.png")
        assets = []
        for asset_id, kind, rel in (
                ("asset_rush", "video", "media/rush.mp4"),
                ("asset_ref", "video", "media/ref.mp4"),
                ("asset_ref2", "video", "media/ref2.mp4"),
                ("asset_mask", "image", "media/mask.png"),
                ("asset_logo", "image", "media/logo.png")):
            assets.append({
                "id": asset_id, "kind": kind, "paths": [rel],
                "sha256": hashlib.sha256(
                    (bundle / rel).read_bytes()).hexdigest()})
        # Document bundle complet valide (save_bundle strict).
        from yourcut.core.bundle import new_project
        doc = new_project(
            "Démo", project_id="yc_demo",
            settings={"width": 320, "height": 180,
                      "fps": {"num": 10, "den": 1}})
        doc["revision"] = 3
        doc["assets"] = assets
        doc["timelines"] = [{"id": "tl_11", "name": "Principal",
                             "sequence_id": "tl_11", "clips": []}]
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
        if isinstance(done.get("revision"), int):
            self.revision = done["revision"]
        return done

    def artifact_file(self, artifact):
        path = self.bundle / "exports" / (
            f"{artifact['artifact_id']}.{artifact['format']}")
        self.assertTrue(path.is_file(), path)
        self.assertEqual(
            hashlib.sha256(path.read_bytes()).hexdigest(),
            artifact["sha256"].removeprefix("sha256:"))
        return path

    # -- 654 / 655 -----------------------------------------------------
    def test_654_correction_couleurs_auto(self):
        got = self.write("yourcut.color_match_apply", {
            "mode": "auto", "asset_id": "asset_rush"}, "w34-auto")
        self.artifact_file(got["artifact"])
        m = got["measurements"]
        self.assertEqual(m["mode"], "auto")
        self.assertLess(m["neutral_spread_after"],
                        m["neutral_spread_before"])
        # mode=auto avec référence = refus avant approbation.
        bad = self.call("yourcut.color_match_apply", {
            "project_id": "yc_demo",
            "expected_revision": self.revision,
            "idempotency_key": "w34-auto-bad", "mode": "auto",
            "asset_id": "asset_rush",
            "reference_asset_id": "asset_ref"})
        self.assertEqual(bad["error"]["code"], "invalid_argument")

    def test_655_correspondance_plans_multi(self):
        got = self.write("yourcut.color_match_apply", {
            "mode": "shot_match", "asset_id": "asset_rush",
            "reference_asset_id": "asset_ref",
            "reference_asset_ids": ["asset_ref2"]}, "w34-match")
        self.artifact_file(got["artifact"])
        m = got["measurements"]
        self.assertEqual(m["reference"]["shots"], 2)
        self.assertEqual(len(m["reference_shots"]), 2)
        before = m["before"]["mean_rgb"]
        after = m["after"]["mean_rgb"]
        ref = m["reference"]["mean_rgb"]
        dist = lambda a: sum(abs(a[i] - ref[i]) for i in range(3))
        self.assertLess(dist(after), dist(before))

    # -- 658 / 665 / 699 ----------------------------------------------
    def test_658_suggestions(self):
        got = self.call("yourcut.qa_check", {
            "project_id": "yc_demo", "mode": "suggestions"})
        self.assertNotIn("error", got, got)
        codes = {s["code"] for s in got["suggestions"]}
        self.assertIn("timeline_empty", codes)
        self.assertIn("no_captions", codes)
        self.assertFalse(got["applied"])

    def test_665_orchestration_agents(self):
        got = self.call("yourcut.qa_check", {
            "project_id": "yc_demo", "mode": "agents_orchestrate",
            "agent_tasks": [
                {"task_id": "verify", "role": "verification",
                 "depends_on": ["edit", "color"]},
                {"task_id": "edit", "role": "editor",
                 "depends_on": ["direct"]},
                {"task_id": "direct", "role": "director"},
                {"task_id": "color", "role": "colorist",
                 "depends_on": ["edit"]},
                {"task_id": "sound", "role": "sound",
                 "depends_on": ["edit"]},
                {"task_id": "caps", "role": "captions",
                 "depends_on": ["edit"]}]})
        self.assertNotIn("error", got, got)
        self.assertEqual(got["waves"][0], ["direct"])
        self.assertEqual(got["waves"][-1], ["verify"])
        self.assertFalse(got["applied"])
        cycle = self.call("yourcut.qa_check", {
            "project_id": "yc_demo", "mode": "agents_orchestrate",
            "agent_tasks": [
                {"task_id": "a", "role": "editor",
                 "depends_on": ["b"]},
                {"task_id": "b", "role": "colorist",
                 "depends_on": ["a"]}]})
        self.assertEqual(cycle["error"]["code"], "invalid_argument")

    def test_699_metadonnees_camera(self):
        got = self.call("yourcut.qa_check", {
            "project_id": "yc_demo", "mode": "camera_metadata",
            "asset_id": "asset_rush"})
        self.assertNotIn("error", got, got)
        self.assertEqual(got["camera"]["make"], "YourCutTest")
        self.assertEqual(got["camera"]["model"], "CamX1")
        self.assertEqual(got["video"]["width"], 320)
        self.assertIn("iso", got["unknown_fields_fr"])

    # -- effets caméra --------------------------------------------------
    def _camera(self, effect, key, **extra):
        args = {"asset_id": "asset_rush", "at_ms": 500,
                "width": 320, "camera_effect": effect, **extra}
        got = self.write("yourcut.thumbnail_generate", args, key)
        path = self.artifact_file(got["artifact"])
        return got, path

    def test_670_671_flous_masque_et_procedural(self):
        got, path = self._camera(
            "background_blur", "w34-bgblur",
            mask_asset_id="asset_mask", blur_radius=14)
        self.assertEqual(got["measurements"]["mask_source"],
                         "asset_mask")
        with Image.open(path) as img:
            self.assertEqual(img.size, (320, 180))
        got2, _ = self._camera("foreground_blur", "w34-fgblur",
                               blur_radius=14)
        self.assertEqual(
            got2["measurements"]["mask_source"],
            "procedural_radial_not_segmentation")
        self.assertIn("PAS une segmentation",
                      got2["measurements"]["method_fr"])

    def test_675_travelling_gif_anime(self):
        got, path = self._camera(
            "travelling", "w34-travel", format="gif",
            duration_ms=1500, fps=8, direction="right")
        with Image.open(path) as img:
            self.assertGreater(getattr(img, "n_frames", 1), 3)
            img.seek(0)
            first = img.convert("RGB").tobytes()
            img.seek(img.n_frames - 1)
            last = img.convert("RGB").tobytes()
        self.assertNotEqual(first, last)

    def test_676_zoom_optique_marge(self):
        got, _ = self._camera("optical_zoom", "w34-zoom",
                              zoom_factor=2.0)
        m = got["measurements"]
        self.assertEqual(m["effective_resolution"], "160x90")
        self.assertFalse(m["resolution_margin_ok"])
        self.assertIn("insuffisante", m["warning_fr"])

    def test_689_700_capteur_et_profil(self):
        got, _ = self._camera("sensor_simulation", "w34-sensor",
                              sensor_profile="micro43")
        self.assertEqual(got["measurements"]["crop"], 2.0)
        got2, path = self._camera(
            "camera_profile", "w34-profile",
            camera_profile="high_contrast_bw")
        with Image.open(path) as img:
            px = list(img.convert("RGB").getdata())
        spread = sum(max(p) - min(p) for p in px) / len(px)
        self.assertLess(spread, 4)  # noir et blanc réel

    def test_696_697_698_bordures_ratio_desqueeze(self):
        got, path = self._camera("film_borders", "w34-borders",
                                 border_style="filmstrip")
        with Image.open(path) as img:
            self.assertGreater(img.height, 180)
            self.assertEqual(img.width, 320)
        got2, path2 = self._camera(
            "cinematic_ratio", "w34-ratio",
            cinematic_ratio="2.39", ratio_mode="crop")
        with Image.open(path2) as img:
            self.assertAlmostEqual(img.width / img.height, 2.39,
                                   delta=0.06)
        got3, _ = self._camera(
            "anamorphic_desqueeze", "w34-desqueeze",
            desqueeze_factor=2.0)
        m = got3["measurements"]
        self.assertAlmostEqual(m["aspect_after"],
                               m["aspect_before"] * 2, delta=0.01)

    # -- bibliothèques --------------------------------------------------
    def test_bibliotheques_catalogue_et_rendu(self):
        cases = [
            ("shapes", "star"), ("icons", "play"),
            ("stickers", "crown"), ("illustrations", "space"),
            ("textures", "marble"), ("backgrounds", "violet-galaxy"),
            ("frames", "royal-gold"), ("masks", "arch"),
            ("particles", "confetti"), ("logos", "wordmark"),
            ("compositions", "title-lower-third"),
        ]
        for kind, item in cases:
            listing = self.call("yourcut.template_list", {
                "library_kind": kind, "project_id": "yc_demo"})
            self.assertNotIn("error", listing, listing)
            ids = {i["id"] for i in listing["library"]["items"]}
            self.assertIn(item, ids, kind)
            got = self.write("yourcut.template_render_create", {
                "library_kind": kind, "library_item_id": item,
                "width": 640, "height": 360, "text": "Quantum",
                "seed": 5}, f"w34-lib-{kind}")
            path = self.artifact_file(got["artifact"])
            with Image.open(path) as img:
                self.assertEqual(img.size, (640, 360), kind)
            self.assertEqual(
                got["measurements"]["source"], "procedural", kind)

    def test_722_polices_systeme(self):
        listing = self.call("yourcut.template_list", {
            "library_kind": "fonts", "query": "dejavu",
            "limit": 10})
        self.assertNotIn("error", listing, listing)
        items = listing["library"]["items"]
        self.assertTrue(items, listing)
        got = self.write("yourcut.template_render_create", {
            "library_kind": "fonts",
            "library_item_id": items[0]["id"],
            "width": 640, "height": 360,
            "text": "Quantum Aa 0123"}, "w34-font")
        self.artifact_file(got["artifact"])
        self.assertEqual(got["measurements"]["source"],
                         "system_font")
        self.assertIn("family", got["measurements"])

    def test_723_724_modeles3d_personnages(self):
        got = self.write("yourcut.template_render_create", {
            "library_kind": "models3d", "library_item_id": "sphere",
            "width": 480, "height": 480}, "w34-3d")
        self.assertEqual(len(got["artifacts"]), 2)
        obj = [a for a in got["artifacts"]
               if a["format"] == "obj"][0]
        text = self.artifact_file(obj).read_text(encoding="utf-8")
        self.assertIn("\nv ", text)
        self.assertIn("\nf ", text)
        self.assertGreater(got["measurements"]["vertices"], 100)
        got2 = self.write("yourcut.template_render_create", {
            "library_kind": "characters",
            "library_item_id": "robot",
            "width": 480, "height": 480}, "w34-char")
        rig = [a for a in got2["artifacts"]
               if a["format"] == "rig.json"][0]
        data = json.loads(self.artifact_file(rig).read_text(
            encoding="utf-8"))
        self.assertEqual(data["character"], "robot")
        self.assertTrue(data["joints"])

    def test_719_bruitages_bibliotheque(self):
        listing = self.call("yourcut.template_list", {
            "library_kind": "sfx"})
        ids = {i["id"] for i in listing["library"]["items"]}
        self.assertTrue({"rain", "wind", "thunder", "beep",
                         "applause", "heartbeat"} <= ids)
        for sfx in ("rain", "thunder", "heartbeat"):
            got = self.write("yourcut.audio_bounce_create", {
                "source_kind": "sfx", "sfx_type": sfx,
                "duration_s": 1.5, "seed": 4}, f"w34-sfx-{sfx}")
            self.artifact_file(got["artifact"])
            self.assertGreater(
                got["measurements"]["peak_dbfs"], -30)

    def test_706_composition_save_insert_persistance(self):
        elements = [
            {"kind": "shape", "x": 0.08, "y": 0.68, "w": 0.6,
             "h": 0.18, "color": "#7C3AED"},
            {"kind": "text", "text": "Mon titre", "x": 0.1,
             "y": 0.7, "w": 0.56, "h": 0.14, "color": "#FFFFFF"}]
        got = self.write("yourcut.template_render_create", {
            "library_kind": "compositions",
            "library_item_id": "custom", "width": 640,
            "height": 360, "composition_elements": elements,
            "save_to_library": True,
            "library_name": "Ma composition"}, "w34-comp-save")
        self.artifact_file(got["artifact"])
        entry = got["saved_library_entry"]
        self.assertEqual(self.revision, 4)  # persistance révision +1
        listing = self.call("yourcut.template_list", {
            "library_kind": "compositions",
            "project_id": "yc_demo"})
        saved = [i for i in listing["library"]["items"]
                 if i["id"] == entry["id"]]
        self.assertTrue(saved)
        self.assertEqual(saved[0]["source"], "user_saved")
        # Insert : re-rendu de l'entrée sauvée + plan consommé.
        again = self.write("yourcut.template_render_create", {
            "library_kind": "compositions",
            "library_item_id": entry["id"], "width": 640,
            "height": 360}, "w34-comp-insert")
        self.artifact_file(again["artifact"])
        self.assertTrue(again["plan_operations"])
        preview = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo",
            "expected_revision": self.revision,
            "operations": again["plan_operations"],
            "summary_fr": "Insertion composition wave34"})
        self.assertNotIn("error", preview, preview)
        self.assertIn("plan_id", preview)

    def test_708_711_logo_sticker_utilisateur(self):
        got = self.write("yourcut.template_render_create", {
            "library_kind": "logos",
            "library_item_id": "user-asset",
            "asset_id": "asset_logo", "width": 640, "height": 360,
            "placement": "bottom_right", "opacity": 0.9,
            "save_to_library": True,
            "library_name": "Mon logo"}, "w34-logo-save")
        path = self.artifact_file(got["artifact"])
        with Image.open(path) as img:
            alpha = img.convert("RGBA").getchannel("A")
            self.assertGreater(alpha.getextrema()[1], 0)
        listing = self.call("yourcut.template_list", {
            "library_kind": "logos", "project_id": "yc_demo"})
        self.assertTrue(any(
            i["source"] == "user_saved"
            for i in listing["library"]["items"]))
        sticker = self.write("yourcut.template_render_create", {
            "library_kind": "stickers",
            "library_item_id": "user-asset",
            "asset_id": "asset_logo", "width": 480, "height": 480,
            "placement": "center"}, "w34-sticker")
        self.artifact_file(sticker["artifact"])
        # user-asset sans asset = refus honnête.
        bad = self.call("yourcut.template_render_create", {
            "project_id": "yc_demo",
            "expected_revision": self.revision,
            "idempotency_key": "w34-logo-bad",
            "library_kind": "logos",
            "library_item_id": "user-asset"})
        self.assertEqual(bad["error"]["code"], "invalid_argument")


if __name__ == "__main__":
    unittest.main()
