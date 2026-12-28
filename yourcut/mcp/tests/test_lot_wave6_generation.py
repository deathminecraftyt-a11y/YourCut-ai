"""Lot wave6 GENERATION (2026-12-27, feu vert 0d835e0, base
9076156 parité 1189/1323) — IDs 594, 595, 596, 597, 598, 600,
601, 609.

Génération locale procédurale réelle mesurée par appel MCP
(yourcut.publish_metadata_generate existant, 0 nouvel outil,
169 outils) : scène interprétée par mots-clés FR/EN dessinée et
animée (594 texte->vidéo, 600 image, 601 animation GIF),
595 image->vidéo Ken Burns zoom+pan, 596 vidéo->vidéo variante
stylisée, 597 séquence complémentaire B-roll à la palette
dominante mesurée, 598 extension par boucle ping-pong.
Promotion bornée des 7 IDs avec libellé-limite exact
« génération locale procédurale, pas une IA cloud ».
609 synchronisation labiale : aucune réelle sans modèle visage
local = refus typé avant approbation, non promu.
"""
import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.tests.test_lot_wave2_y02 import _Mcp, _bundle, _probe

HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
PROMOTED = (594, 595, 596, 597, 598, 600, 601)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave6GenerationTest(unittest.TestCase):
    def test_generation_locale_procedurale(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            mcp = _Mcp(root, bundle)
            try:
                r = mcp.srv.handle({"jsonrpc": "2.0", "id": 999,
                                    "method": "tools/list",
                                    "params": {}})
                self.assertEqual(
                    len(r["result"]["tools"]), 169,
                    "0 nouvel outil wave6")

                def check(payload, matrix_id):
                    self.assertEqual(payload["matrix_id"], matrix_id)
                    self.assertIs(payload["matrix_promotable"],
                                  matrix_id in PROMOTED)
                    self.assertIs(payload["ai_cloud"], False)
                    self.assertIs(
                        payload["generation_locale_procedurale"],
                        True)
                    self.assertIs(payload["published"], False)
                    self.assertIn("pas une IA cloud",
                                  payload["promotion_note_fr"])
                    for artifact in payload["artifacts"]:
                        mcp.artifact_path(artifact)

                # 609 : refus typé, rien produit, non promu.
                rev, exp = mcp.revision(), mcp.exports_count()
                payload, err = mcp.call(
                    "yourcut.publish_metadata_generate",
                    mcp.args("ai_lipsync_create", "w6-609",
                             asset_id="asset_v"))
                self.assertTrue(err, payload)
                self.assertEqual(payload["error"]["code"],
                                 "separate_engine_unavailable")
                self.assertNotIn("approval_request_id",
                                 payload["error"])
                self.assertEqual(mcp.revision(), rev)
                self.assertEqual(mcp.exports_count(), exp)

                # 594 texte->vidéo animée : éléments reconnus,
                # mouvement mesuré entre frames, MP4 mesuré.
                res = mcp.approved(
                    "video_generate_text", "w6-594",
                    text="un soleil sur la mer et les montagnes",
                    duration_s=2.0)
                check(res, 594)
                self.assertEqual(
                    res["result"]["scene_elements"],
                    ["soleil", "mer", "montagne"])
                self.assertGreater(
                    res["result"]["frame_motion_mean_abs_diff"], 0.5)
                stream, fmt = _probe(mcp.artifact_path(res["artifact"]))
                self.assertEqual(
                    (stream["width"], stream["height"]), (320, 180))
                self.assertGreater(float(fmt["duration"]), 1.8)

                # Même moteur, autre texte = autre scène mesurée.
                res_nuit = mcp.approved(
                    "video_generate_text", "w6-594b",
                    text="neige la nuit sous les étoiles et la lune",
                    duration_s=1.0)
                check(res_nuit, 594)
                self.assertEqual(
                    res_nuit["result"]["scene_elements"],
                    ["lune", "etoiles", "neige"])
                self.assertNotEqual(
                    res["result"]["frame"]["mean_rgb"],
                    res_nuit["result"]["frame"]["mean_rgb"])

                # 600 image depuis texte : PNG scène mesuré.
                res = mcp.approved(
                    "image_generate", "w6-600",
                    text="une ville sous la pluie")
                check(res, 600)
                self.assertEqual(res["result"]["scene_elements"],
                                 ["ville", "pluie"])
                with Image.open(mcp.artifact_path(
                        res["artifact"])) as img:
                    self.assertEqual(img.size, (320, 180))
                    self.assertGreater(
                        len(set(img.convert("RGB").getdata())), 50)

                # 601 animation : GIF multi-images, mouvement > 0.
                res = mcp.approved(
                    "animation_generate", "w6-601",
                    text="un coeur en feu dans la foret",
                    duration_s=1.0)
                check(res, 601)
                self.assertEqual(res["result"]["scene_elements"],
                                 ["foret", "feu", "coeur"])
                self.assertGreater(
                    res["result"]["frame_motion_mean_abs_diff"], 0.5)
                with Image.open(mcp.artifact_path(
                        res["artifact"])) as img:
                    self.assertGreater(getattr(img, "n_frames", 1), 5)

                # 595 image->vidéo : zoom+pan, mouvement mesuré.
                res = mcp.approved(
                    "video_generate_image", "w6-595",
                    asset_id="asset_i", duration_s=2.0)
                check(res, 595)
                self.assertGreater(
                    res["result"]["frame_motion_mean_abs_diff"], 0.5)
                stream, fmt = _probe(mcp.artifact_path(res["artifact"]))
                self.assertGreater(float(fmt["duration"]), 1.8)

                # 596 vidéo->vidéo : variante, écart pixel mesuré.
                res = mcp.approved(
                    "video_generate_video", "w6-596",
                    asset_id="asset_v")
                check(res, 596)
                self.assertGreater(
                    res["result"]["frame_mean_abs_diff_rgb_max"], 3)

                # 597 complémentaire : palette dominante mesurée.
                res = mcp.approved(
                    "video_generate_complementary", "w6-597",
                    asset_id="asset_v", duration_s=2.0)
                check(res, 597)
                self.assertEqual(
                    len(res["result"]["source_dominant_rgb"]), 5)
                self.assertIn(
                    "mean_rgb_distance_source_output", res["result"])
                stream, fmt = _probe(mcp.artifact_path(res["artifact"]))
                self.assertGreater(float(fmt["duration"]), 1.8)

                # 598 extension boucle : durée mesurée > source,
                # cycle ping-pong compté.
                res = mcp.approved(
                    "video_extend", "w6-598", asset_id="asset_v",
                    duration_s=5.0)
                check(res, 598)
                self.assertEqual(res["result"]["loop"]["mode"],
                                 "ping_pong")
                self.assertGreaterEqual(
                    res["result"]["loop"]["repetitions"], 2)
                stream, fmt = _probe(mcp.artifact_path(res["artifact"]))
                self.assertGreater(float(fmt["duration"]), 4.5)
                self.assertGreater(
                    res["result"]["output"]["duration_s"],
                    res["result"]["source"]["duration_s"])
            finally:
                mcp.close()


class VocabulaireSceneTest(unittest.TestCase):
    """Correction vocabulaire vague 6 : ligatures, négations,
    dérivés courants, déterminisme, libellés bornés à jour."""

    def detect(self, text):
        from yourcut.mcp.local_fallback_wave2_y02 import (
            detect_scene_elements)
        return detect_scene_elements(text)

    def test_ligatures_oe_ae(self):
        from yourcut.mcp.local_fallback_wave2_y02 import _normalize
        self.assertEqual(self.detect("un cœur en feu"),
                         ["feu", "coeur"])
        self.assertEqual(_normalize("Æsop cœur"), " aesop coeur ")

    def test_negations_sans_no_pas_de(self):
        self.assertEqual(self.detect("sans soleil, la lune"),
                         ["lune"])
        self.assertEqual(self.detect("no sun, only the moon"),
                         ["lune"])
        self.assertEqual(self.detect("pas de neige, du soleil"),
                         ["soleil"])
        self.assertEqual(self.detect("no snow and no rain"), [])
        # Négation devant une expression multi-mots : le mot seul
        # à l'intérieur ne doit pas réactiver l'élément.
        self.assertEqual(
            self.detect("sans lever du soleil, la lune"), ["lune"])
        self.assertEqual(
            self.detect("pas de coucher de soleil, la neige"),
            ["neige"])
        # Une occurrence positive du même élément l'emporte.
        self.assertEqual(
            self.detect("sans soleil, puis le soleil revient"),
            ["soleil"])

    def test_derives_courants(self):
        for text, expected in [
                ("neigeux", ["neige"]),
                ("montagneux", ["montagne"]),
                ("forestier", ["foret"]),
                ("enneigée", ["neige"]),
                ("cities", ["ville"]),
                ("beaches", ["mer"]),
                ("crépuscule", ["soleil"])]:
            with self.subTest(text=text):
                self.assertEqual(self.detect(text), expected)
        self.assertEqual(
            self.detect("crépuscule sur les beaches des cities, "
                        "paysage montagneux, forestier et neigeux, "
                        "cime enneigée"),
            ["soleil", "mer", "montagne", "foret", "ville",
             "neige"])

    def test_determinisme_meme_texte(self):
        from yourcut.mcp.local_fallback_wave2_y02 import (
            _scene_frame)
        text = "un cœur au crépuscule, sans pluie"
        self.assertEqual(self.detect(text), self.detect(text))
        seed = hashlib.sha256(text.encode("utf-8")).hexdigest()
        frame_a = _scene_frame(seed, text, 3, 12)
        frame_b = _scene_frame(seed, text, 3, 12)
        self.assertEqual(frame_a.tobytes(), frame_b.tobytes())

    def test_libelles_bornes_a_jour(self):
        root = Path(__file__).resolve().parents[3]
        source = (root / "yourcut/mcp/"
                  "local_fallback_wave2_y02.py").read_text(
                      encoding="utf-8")
        registry = (root / "yourcut/registry/"
                    "features.json").read_text(encoding="utf-8")
        manifest = (root / "yourcut/registry/"
                    "cli_manifest.json").read_text(
                        encoding="utf-8")
        for stale in ("texte non interprété",
                      "n'est pas interprété"):
            self.assertFalse(stale in source, stale)
            self.assertFalse(stale in registry, stale)
            self.assertFalse(stale in manifest, stale)
        self.assertTrue("mots-clés FR/EN bornés" in source)
        self.assertTrue("mots-clés FR/EN bornés" in registry)


if __name__ == "__main__":
    unittest.main()
