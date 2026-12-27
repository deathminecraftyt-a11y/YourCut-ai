"""Lot wave2-z07 (2026-12-27) — fallback local procédural réel.

IDs MATRICE 330 (remplacement d'éléments), 331 (suppression
d'objets), 332 (ajout d'objets), 343 (animation 3D) via l'outil
MCP EXISTANT yourcut.template_render_create, paramètre
external_engine_action.procedural_fallback=true (0 nouvel outil).

Honnêteté : ce n'est PAS de l'IA générative, aucun GPU ni modèle
externe. 331 = remplissage harmonique par diffusion depuis le bord
du masque (image fixe) ; 330 = élément fourni par l'utilisateur
clippé au masque ; 332 = composite d'un asset fourni ou d'une
forme procédurale du catalogue fermé + ombre portée procédurale ;
343 = rasterizer 3D logiciel existant (scene3d_tools) en séquence
PNG. Sans procedural_fallback, le refus typé engine_unavailable
wave41 reste inchangé (moteur génératif/Blender absent = non
promouvable). Prompt seul refusé : rien n'est généré depuis du
texte. Preuve par appels MCP réels + mesures pixel relues sur les
artefacts publiés. MATRICE/manifestes intacts, aucun appareil réel.
"""
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.external_engines import detect
from yourcut.mcp.server import McpServer

W, H = 160, 90
MASK_BOX = (60, 30, 100, 65)  # x0, y0, x1, y1 inclusifs


def _scene(path):
    img = Image.new("RGB", (W, H))
    px = img.load()
    for y in range(H):
        for x in range(W):
            px[x, y] = (30 + x // 4, 90 + y, 160 - y)
    d = ImageDraw.Draw(img)
    d.rectangle(MASK_BOX, fill=(255, 0, 0))  # objet à retirer
    img.save(path, format="PNG")
    return img


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    scene = _scene(bundle / "media/scene.png")
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rectangle(MASK_BOX, fill=255)
    mask.save(bundle / "media/mask.png", format="PNG")
    repl = Image.new("RGB", (80, 60), (20, 200, 60))
    repl.save(bundle / "media/replacement.png", format="PNG")
    sticker = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
    ImageDraw.Draw(sticker).ellipse([2, 2, 38, 38],
                                    fill=(250, 220, 40, 255))
    sticker.save(bundle / "media/sticker.png", format="PNG")
    (bundle / "media/clip.mp4").write_bytes(b"fake-video")
    assets = []
    for asset_id, kind, rel in (
            ("asset_scene", "image", "media/scene.png"),
            ("asset_mask", "image", "media/mask.png"),
            ("asset_repl", "image", "media/replacement.png"),
            ("asset_sticker", "image", "media/sticker.png"),
            ("asset_clip", "video", "media/clip.mp4")):
        assets.append({
            "id": asset_id, "kind": kind, "paths": [rel],
            "sha256": hashlib.sha256(
                (bundle / rel).read_bytes()).hexdigest()})
    from yourcut.core.bundle import new_project
    doc = new_project("Démo z07", project_id="yc_demo",
                      settings={"width": W, "height": H,
                                "fps": {"num": 25, "den": 1}})
    doc["revision"] = 3
    doc["assets"] = assets
    doc["timelines"] = [{"id": "tl_11", "name": "Principal",
                         "sequence_id": "tl_11", "clips": []}]
    (bundle / "yourcut.json").write_text(
        json.dumps(doc), encoding="utf-8")
    return bundle, scene


class LotWave2Z07FallbackTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave2-z07-")
        self.bundle, self.scene = make_bundle(self.root)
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

    def write(self, action, key):
        args = {"project_id": "yc_demo",
                "expected_revision": self.revision,
                "idempotency_key": key,
                "external_engine_action": action}
        first = self.call("yourcut.template_render_create", args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         first)
        req = err["approval_request_id"]
        inbox = ApprovalInbox(Path(self.root))
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done = self.call("yourcut.template_render_create",
                         {**args, "approval_request_id": req})
        self.assertNotIn("error", done, done)
        return done

    def artifact_image(self, artifact):
        path = self.bundle / "exports" / (
            f"{artifact['artifact_id']}.{artifact['format']}")
        self.assertTrue(path.is_file(), path)
        self.assertEqual(
            hashlib.sha256(path.read_bytes()).hexdigest(),
            artifact["sha256"].removeprefix("sha256:"))
        return path, Image.open(path).convert("RGB")

    def assert_outside_mask_unchanged(self, img):
        src, out = self.scene.load(), img.load()
        changed = 0
        for y in range(H):
            for x in range(W):
                if MASK_BOX[0] <= x <= MASK_BOX[2] and \
                        MASK_BOX[1] <= y <= MASK_BOX[3]:
                    continue
                if src[x, y] != out[x, y]:
                    changed += 1
        self.assertEqual(changed, 0)

    def test_331_suppression_diffusion_harmonique(self):
        done = self.write({
            "action": "object_remove", "asset_id": "asset_scene",
            "mask_asset_id": "asset_mask",
            "procedural_fallback": True}, "z07-331")
        m = done["measurements"]
        self.assertEqual(m["matrix_id"], 331)
        self.assertFalse(m["generative_ai"], m)
        self.assertIn("procédural", m["method_fr"])
        self.assertEqual(m["masked_pixels"], 41 * 36)
        self.assertEqual(m["outside_changed_pixels"], 0)
        _, img = self.artifact_image(done["artifact"])
        self.assert_outside_mask_unchanged(img)
        cx, cy = 80, 47
        r, g, b = img.getpixel((cx, cy))
        # L'objet rouge a disparu : couleur proche du fond diffusé.
        self.assertLess(r, 110, (r, g, b))
        self.assertGreater(g, 100, (r, g, b))
        print(f"331 centre avant=(255,0,0) après={(r, g, b)} "
              f"masque={m['masked_pixels']}px hors_masque_modifiés=0")

    def test_330_remplacement_par_asset_clippe_au_masque(self):
        done = self.write({
            "action": "scene_element_replace",
            "asset_id": "asset_scene", "mask_asset_id": "asset_mask",
            "replacement_asset_id": "asset_repl",
            "procedural_fallback": True}, "z07-330")
        m = done["measurements"]
        self.assertEqual(m["matrix_id"], 330)
        self.assertFalse(m["generative_ai"], m)
        self.assertEqual(m["outside_changed_pixels"], 0)
        _, img = self.artifact_image(done["artifact"])
        self.assert_outside_mask_unchanged(img)
        self.assertEqual(img.getpixel((80, 47)), (20, 200, 60))
        print(f"330 centre après={img.getpixel((80, 47))} "
              f"(remplacement fourni, clippé au masque)")

    def test_332_ajout_asset_et_forme_avec_ombre(self):
        done = self.write({
            "action": "object_insert", "asset_id": "asset_scene",
            "insert_asset_id": "asset_sticker",
            "x": 0.25, "y": 0.5, "scale": 0.25,
            "procedural_fallback": True}, "z07-332-asset")
        m = done["measurements"]
        self.assertEqual(m["matrix_id"], 332)
        self.assertFalse(m["generative_ai"], m)
        self.assertGreater(m["inserted_pixels"], 100)
        self.assertGreater(m["shadow_pixels"], 0)
        _, img = self.artifact_image(done["artifact"])
        self.assertEqual(img.getpixel((40, 45)), (250, 220, 40))
        # Coin loin de l'insert : inchangé.
        self.assertEqual(img.getpixel((155, 5)),
                         self.scene.getpixel((155, 5)))
        print(f"332 asset insérés={m['inserted_pixels']}px "
              f"ombre={m['shadow_pixels']}px")
        done2 = self.write({
            "action": "object_insert", "asset_id": "asset_scene",
            "shape": "star", "color": "#7C3AED",
            "x": 0.75, "y": 0.5, "scale": 0.3,
            "procedural_fallback": True}, "z07-332-shape")
        m2 = done2["measurements"]
        self.assertGreater(m2["inserted_pixels"], 100)
        self.assertGreater(m2["shadow_pixels"], 0)
        _, img2 = self.artifact_image(done2["artifact"])
        r, g, b = img2.getpixel((120, 45))
        self.assertGreater(b, 150, (r, g, b))  # violet procédural
        print(f"332 forme star centre={(r, g, b)} "
              f"insérés={m2['inserted_pixels']}px")

    def test_343_animation_3d_logicielle_sequence_png(self):
        done = self.write({
            "action": "animation_3d", "procedural_fallback": True,
            "frames": 6, "color": "#38BDF8"}, "z07-343")
        m = done["measurements"]
        self.assertEqual(m["matrix_id"], 343)
        self.assertFalse(m["generative_ai"], m)
        self.assertEqual(m["frames"], 6)
        path = self.bundle / "exports" / (
            f"{done['artifact']['artifact_id']}.zip")
        self.assertTrue(path.is_file(), path)
        with zipfile.ZipFile(path) as archive:
            names = sorted(archive.namelist())
            self.assertEqual(len(names), 6, names)
            frames = [archive.read(n) for n in names]
        self.assertNotEqual(frames[0], frames[3])
        for data in frames:
            img = Image.open(io.BytesIO(data)).convert("RGB")
            self.assertEqual(img.size, (m["width"], m["height"]))
            colors = img.getcolors(maxcolors=1000000)
            self.assertGreater(len(colors), 4)  # cube ombré, pas plat
        self.assertGreater(m["non_background_pixels_min"], 100)
        print(f"343 frames=6 {m['width']}x{m['height']} "
              f"non_fond_min={m['non_background_pixels_min']}px "
              f"frame0!=frame3")

    def test_refus_honnetes_inchanges(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        self.assertEqual(len(lst["result"]["tools"]), 169)
        base = {"project_id": "yc_demo", "expected_revision": 3}
        # Sans fallback : refus typé wave41 inchangé.
        got = self.call("yourcut.template_render_create", {
            **base, "idempotency_key": "z07-nofb",
            "external_engine_action": {
                "action": "object_remove",
                "asset_id": "asset_scene",
                "mask_asset_id": "asset_mask"}})
        self.assertEqual((got.get("error") or {}).get("code"),
                         "engine_unavailable", got)
        # Prompt seul en fallback : rien n'est généré depuis du texte.
        for key, action in (
                ("z07-prompt", {
                    "action": "object_insert",
                    "asset_id": "asset_scene",
                    "prompt": "ajouter une lampe",
                    "procedural_fallback": True}),
                ("z07-330-norepl", {
                    "action": "scene_element_replace",
                    "asset_id": "asset_scene",
                    "mask_asset_id": "asset_mask",
                    "prompt": "un arbre",
                    "procedural_fallback": True}),
                ("z07-335", {
                    "action": "depth_reconstruct",
                    "asset_id": "asset_scene",
                    "procedural_fallback": True}),
                ("z07-video", {
                    "action": "object_remove",
                    "asset_id": "asset_clip",
                    "mask_asset_id": "asset_mask",
                    "procedural_fallback": True}),
                ("z07-bounds", {
                    "action": "object_insert",
                    "asset_id": "asset_scene", "shape": "star",
                    "x": 2.0, "procedural_fallback": True})):
            with self.subTest(key=key):
                got = self.call("yourcut.template_render_create", {
                    **base, "idempotency_key": key,
                    "external_engine_action": action})
                self.assertEqual(
                    (got.get("error") or {}).get("code"),
                    "invalid_argument", got)
        # 343 rasterizer logiciel borné : >960 px refusé avant
        # approbation (trop lent en Python pur, dit honnêtement).
        got = self.call("yourcut.template_render_create", {
            **base, "idempotency_key": "z07-343-big", "width": 1920,
            "external_engine_action": {
                "action": "animation_3d",
                "procedural_fallback": True, "frames": 6}})
        self.assertEqual((got.get("error") or {}).get("code"),
                         "invalid_argument", got)
        for matrix_id in (330, 331, 332, 343):
            state = detect(matrix_id)
            self.assertTrue(state["procedural_fallback_wired"], state)
            self.assertIn("procédural",
                          state["procedural_fallback_limits_fr"])


if __name__ == "__main__":
    unittest.main()
