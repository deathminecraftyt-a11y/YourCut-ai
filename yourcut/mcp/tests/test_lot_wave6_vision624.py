"""Lot wave6 VISION — IDs 624,625,626,627,629,640,641,642,644.

Aucun nouvel outil : production.vision_execute sur
yourcut.media_organize existant (approbation signée). Algorithmes
locaux classiques réels (aucun OpenCV présent, aucun modèle IA) :
segmentation peau+yeux (624), composantes connexes vs fond (627),
trajectoire du sujet mobile, vocabulaire fermé (629), flood-fill
fond depuis les bords -> alpha (640), masque alpha par frame (641),
inpainting classique par interpolation des bords (642), détourage +
composite (644). Mesures décodées sur images/vidéos synthétiques.
625 reconnaissance des personnes et 626 émotions : aucun modèle
réel provisionné, refus typé engine_unavailable avant approbation,
jamais simulés, matrix_promotable=false, statuts inchangés.
Non testé tablette/appareil réel, pas de sujet réel.
"""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from yourcut.core.bundle import create_bundle
from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

FFMPEG = shutil.which("ffmpeg")
TICKS_MS = 254_016_000_000 // 1000


def _run(args):
    subprocess.run([FFMPEG, "-y", "-v", "error", *args],
                   check=True, capture_output=True)


def _sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def _pixels(path, fmt="rgba"):
    """Décode la 1re frame (ffprobe dims + rawvideo) pour mesurer."""
    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json",
         str(path)], capture_output=True, text=True,
        check=True).stdout)
    stream = next(s for s in probe["streams"]
                  if s["codec_type"] == "video")
    w, h = stream["width"], stream["height"]
    # Alpha WebM VP9 = side data : seul le décodeur libvpx-vp9 le
    # restitue (le décodeur natif l'ignore, alpha_mode=1 au probe).
    decoder = ["-c:v", "libvpx-vp9"] \
        if str(path).endswith(".webm") else []
    raw = subprocess.run(
        [FFMPEG, "-v", "error", *decoder, "-i", str(path),
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", fmt, "-"],
        capture_output=True, check=True).stdout
    return w, h, raw


@unittest.skipUnless(FFMPEG, "ffmpeg requis")
class LotWave6VisionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "root"
        self.bundle = self.root / "demo.yourcut"
        media = self.bundle / "media"
        media.mkdir(parents=True)
        # Visage synthétique : peau 110,50 100x130, yeux noirs.
        _run(["-f", "lavfi", "-i", "color=0x203040:s=320x240:d=0.1",
              "-vf", "drawbox=x=110:y=50:w=100:h=130:"
                     "color=0xE0AC84:t=fill,"
                     "drawbox=x=132:y=95:w=14:h=9:color=black:t=fill,"
                     "drawbox=x=174:y=95:w=14:h=9:color=black:t=fill,"
                     "drawbox=x=145:y=150:w=30:h=6:color=0x804040:t=fill",
              "-frames:v", "1", str(media / "face.png")])
        # Objets : rouge 30,30 40x40 ; vert 200,150 60x30 ; bruit 4x4.
        _run(["-f", "lavfi", "-i", "color=black:s=320x240:d=0.1",
              "-vf", "drawbox=x=30:y=30:w=40:h=40:color=red:t=fill,"
                     "drawbox=x=200:y=150:w=60:h=30:color=lime:t=fill,"
                     "drawbox=x=290:y=20:w=4:h=4:color=white:t=fill",
              "-frames:v", "1", str(media / "objects.png")])
        # Sujet rouge sur fond vert uni (détourage/remplacement).
        _run(["-f", "lavfi", "-i", "color=0x00C800:s=320x240:d=0.1",
              "-vf", "drawbox=x=110:y=60:w=100:h=120:color=red:t=fill",
              "-frames:v", "1", str(media / "subject.png")])
        _run(["-f", "lavfi", "-i", "color=magenta:s=320x240:d=0.1",
              "-frames:v", "1", str(media / "bg_new.png")])
        # Objet rouge à supprimer sur fond bleu uni.
        _run(["-f", "lavfi", "-i", "color=blue:s=320x240:d=0.1",
              "-vf", "drawbox=x=130:y=90:w=60:h=60:color=red:t=fill",
              "-frames:v", "1", str(media / "remove.png")])
        # Action : boîte blanche translation vers la droite, 1 s.
        _run(["-f", "lavfi", "-i", "color=black:s=320x180:r=10:d=1",
              "-f", "lavfi", "-i", "color=white:s=40x40:r=10:d=1",
              "-filter_complex",
              "[0][1]overlay=x='20+220*t':y=70",
              "-c:v", "libx264", "-pix_fmt", "yuv420p",
              str(media / "action.mp4")])
        # Fond NON uni : 4 quadrants noir/blanc/bleu/jaune.
        _run(["-f", "lavfi", "-i", "color=black:s=320x240:d=0.1",
              "-vf", "drawbox=x=160:y=0:w=160:h=120:color=white:t=fill,"
                     "drawbox=x=0:y=120:w=160:h=120:color=blue:t=fill,"
                     "drawbox=x=160:y=120:w=160:h=120:"
                     "color=yellow:t=fill",
              "-frames:v", "1", str(media / "quad.png")])
        # Fond partiellement non uni : bande bleue en haut (60 px)
        # sur fond vert, sujet rouge au centre.
        _run(["-f", "lavfi", "-i", "color=0x00C800:s=320x240:d=0.1",
              "-vf", "drawbox=x=0:y=0:w=320:h=60:color=blue:t=fill,"
                     "drawbox=x=110:y=90:w=100:h=100:color=red:t=fill",
              "-frames:v", "1", str(media / "partial.png")])
        # Vidéo fond non uni : quadrants + sujet magenta, 1 s.
        _run(["-f", "lavfi", "-i", "color=black:s=320x180:r=10:d=1",
              "-vf", "drawbox=x=160:y=0:w=160:h=90:color=white:t=fill,"
                     "drawbox=x=0:y=90:w=160:h=90:color=blue:t=fill,"
                     "drawbox=x=160:y=90:w=160:h=90:color=yellow:t=fill,"
                     "drawbox=x=140:y=70:w=40:h=40:color=magenta:t=fill",
              "-c:v", "libx264", "-pix_fmt", "yuv420p",
              str(media / "quad.mp4")])
        # Rotoscopie : sujet rouge mobile sur fond vert, 1 s.
        _run(["-f", "lavfi", "-i", "color=0x00C800:s=320x180:r=10:d=1",
              "-f", "lavfi", "-i", "color=red:s=60x80:r=10:d=1",
              "-filter_complex",
              "[0][1]overlay=x='30+180*t':y=50",
              "-c:v", "libx264", "-pix_fmt", "yuv420p",
              str(media / "roto.mp4")])

        def asset(aid, kind, rel):
            return {"id": aid, "kind": kind,
                    "sha256": _sha(media / rel),
                    "paths": [f"media/{rel}"], "probe": {}}

        self.revision = 3
        doc = create_bundle(self.bundle, "Démo vision", settings={
            "width": 320, "height": 240,
            "fps": {"num": 10, "den": 1}})
        doc["project_id"] = "yc_demo"
        doc["revision"] = self.revision
        doc["assets"] = [
            asset("asset_face", "image", "face.png"),
            asset("asset_objects", "image", "objects.png"),
            asset("asset_subject", "image", "subject.png"),
            asset("asset_bg", "image", "bg_new.png"),
            asset("asset_remove", "image", "remove.png"),
            asset("asset_action", "video", "action.mp4"),
            asset("asset_roto", "video", "roto.mp4"),
            asset("asset_quad", "image", "quad.png"),
            asset("asset_partial", "image", "partial.png"),
            asset("asset_quad_video", "video", "quad.mp4"),
        ]
        doc["timelines"] = [{"id": "tl_main", "name": "Principale",
                             "sequence_id": "tl_main", "clips": [{
                                 "id": "clip1", "track": "V1",
                                 "asset": "asset_action",
                                 "start_ticks": 0,
                                 "source_in_ticks": 0,
                                 "duration_ticks": 1000 * TICKS_MS}]}]
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        key_file = pathlib.Path(self.tmp.name) / "device.key"
        env = mock.patch.dict(os.environ, {
            "YOURCUT_APPROVAL_KEY_FILE": str(key_file)})
        env.start()
        self.addCleanup(env.stop)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize", "params": {
                             "protocolVersion": "2025-06-18"}})
        self._n = 0

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call", "params": {
                                 "name": name, "arguments": args}})
        return r["result"]["structuredContent"]

    def execute_vision(self, spec):
        self._n += 1
        args = {"project_id": "yc_demo",
                "asset_id": spec["asset_id"],
                "expected_revision": self.revision,
                "idempotency_key": f"vision-{self._n}",
                "production": {"vision_execute": spec}}
        first = self.call("yourcut.media_organize", args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{spec}: {first}")
        req = err["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done = self.call("yourcut.media_organize",
                         {**args, "approval_request_id": req})
        self.assertNotIn("error", done, f"{spec}: {done}")
        self.revision = done["revision"]
        result = done["production"]["vision_result"]
        out = self.bundle / result["output_file"]
        self.assertTrue(out.is_file(), result)
        self.assertEqual(_sha(out), result["sha256"])
        self.assertFalse(result["model_used"], result)
        return result

    def refuse_vision(self, spec, code):
        self._n += 1
        args = {"project_id": "yc_demo",
                "asset_id": spec["asset_id"],
                "expected_revision": self.revision,
                "idempotency_key": f"vision-refus-{self._n}",
                "production": {"vision_execute": spec}}
        done = self.call("yourcut.media_organize", args)
        err = done.get("error") or {}
        self.assertEqual(err.get("code"), code, f"{spec}: {done}")
        return err

    def refuse_after_approval(self, spec, code):
        """Gate à l'exécution : approbation signée, puis refus typé,
        révision inchangée (aucune écriture persistée)."""
        self._n += 1
        args = {"project_id": "yc_demo",
                "asset_id": spec["asset_id"],
                "expected_revision": self.revision,
                "idempotency_key": f"vision-gate-{self._n}",
                "production": {"vision_execute": spec}}
        first = self.call("yourcut.media_organize", args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{spec}: {first}")
        req = err["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done = self.call("yourcut.media_organize",
                         {**args, "approval_request_id": req})
        err = done.get("error") or {}
        self.assertEqual(err.get("code"), code, f"{spec}: {done}")
        return err

    def test_gate_uniformite_fond_mesuree(self):
        # Témoin fond uni : aucun avertissement, mesure ~100 %.
        uni = self.execute_vision({"kind": "background_remove",
                                   "asset_id": "asset_subject"})
        self.assertEqual(uni["warnings"], [], uni)
        self.assertTrue(uni["matrix_promotable"], uni)
        mesure = uni["measurements"]["background_uniformity"]
        self.assertTrue(mesure["uniform"], mesure)
        self.assertGreaterEqual(
            mesure["border_uniform_ratio"], 0.99, mesure)

        # Fond partiellement non uni (bande bleue) : résultat
        # produit MAIS avertissement mesuré, non promouvable.
        part = self.execute_vision({
            "kind": "background_replace",
            "asset_id": "asset_partial",
            "background_color": "#FF00FF"})
        self.assertFalse(part["matrix_promotable"], part)
        self.assertEqual(len(part["warnings"]), 1, part)
        warn = part["warnings"][0]
        self.assertEqual(warn["code"], "background_non_uniform")
        ratio = warn["measured"]["border_uniform_ratio"]
        self.assertGreaterEqual(ratio, 0.55, warn)
        self.assertLess(ratio, 0.85, warn)
        self.assertGreater(
            warn["measured"]["border_p90_deviation"], 40, warn)
        self.assertIn("%", warn["message_fr"])
        self.assertEqual(
            part["measurements"]["background_uniformity"]
            ["border_uniform_ratio"], ratio)

        # Fond franchement non uni (quadrants) : gate, refus typé
        # mesuré, aucune sortie écrite, révision inchangée.
        out_dir = self.bundle / "media" / "vision"
        avant = sorted(p.name for p in out_dir.iterdir())
        for spec in ({"kind": "detect_objects",
                      "asset_id": "asset_quad"},
                     {"kind": "background_remove",
                      "asset_id": "asset_quad"},
                     {"kind": "detect_actions",
                      "asset_id": "asset_quad_video"},
                     {"kind": "rotoscope",
                      "asset_id": "asset_quad_video"}):
            err = self.refuse_after_approval(
                spec, "background_non_uniform")
            message = err.get("message_fr") or err.get("message") \
                or ""
            self.assertIn("%", message, err)
            self.assertIn("55", message, err)
        self.assertEqual(
            sorted(p.name for p in out_dir.iterdir()), avant)
        # Révision prouvée inchangée : un appel uni passe encore.
        ok = self.execute_vision({"kind": "detect_objects",
                                  "asset_id": "asset_objects"})
        self.assertEqual(ok["warnings"], [], ok)

    def test_624_visages_et_627_objets(self):
        r = self.execute_vision({"kind": "detect_faces",
                                 "asset_id": "asset_face"})
        self.assertEqual(r["id_matrice"], 624)
        self.assertTrue(r["matrix_promotable"])
        self.assertEqual(len(r["detections"]), 1, r)
        box = r["detections"][0]["box"]
        self.assertAlmostEqual(box["x"], 110, delta=8)
        self.assertAlmostEqual(box["y"], 50, delta=8)
        self.assertAlmostEqual(box["w"], 100, delta=12)
        self.assertAlmostEqual(box["h"], 130, delta=12)
        self.assertGreaterEqual(r["detections"][0]["eyes"], 2)
        # Négatif : aucun visage sur les objets colorés.
        neg = self.execute_vision({"kind": "detect_faces",
                                   "asset_id": "asset_objects"})
        self.assertEqual(neg["detections"], [], neg)

        o = self.execute_vision({"kind": "detect_objects",
                                 "asset_id": "asset_objects"})
        self.assertEqual(o["id_matrice"], 627)
        self.assertEqual(len(o["detections"]), 2, o)
        boxes = sorted((d["box"]["x"], d["box"]["y"])
                       for d in o["detections"])
        self.assertAlmostEqual(boxes[0][0], 30, delta=6)
        self.assertAlmostEqual(boxes[1][0], 200, delta=6)
        for d in o["detections"]:
            self.assertEqual(d["label"], "objet_non_classe")
            self.assertGreater(d["area_ratio"], 0.005)

    def test_625_626_refuses_sans_modele(self):
        for kind, mid in (("people_recognize", 625),
                          ("emotion_detect", 626)):
            err = self.refuse_vision(
                {"kind": kind, "asset_id": "asset_face"},
                "engine_unavailable")
            message = err.get("message_fr") or err.get("message") or ""
            self.assertIn(str(mid), message)
            self.assertIn("matrix_promotable=false", message)

    def test_629_action_translation(self):
        r = self.execute_vision({"kind": "detect_actions",
                                 "asset_id": "asset_action"})
        self.assertEqual(r["id_matrice"], 629)
        m = r["measurements"]
        self.assertEqual(m["action"], "translation_droite", m)
        self.assertGreater(m["displacement_px"], 150)
        self.assertGreaterEqual(m["frames_analyzed"], 8)
        self.assertGreater(m["centroid_last"]["x"],
                           m["centroid_first"]["x"] + 150)

    def test_640_detourage_et_644_remplacement_fond(self):
        r = self.execute_vision({"kind": "background_remove",
                                 "asset_id": "asset_subject"})
        self.assertEqual(r["id_matrice"], 640)
        m = r["measurements"]
        # Sujet 100x120 / 320x240 = 15,6 % opaque attendu.
        self.assertAlmostEqual(m["opaque_ratio"], 0.156, delta=0.03)
        self.assertAlmostEqual(m["subject_box"]["x"], 110, delta=8)
        w, h, px = _pixels(self.bundle / r["output_file"])
        self.assertEqual(px[3], 0)  # coin transparent
        center = ((120 * w) + 160) * 4
        self.assertEqual(px[center + 3], 255)
        self.assertGreater(px[center], 200)  # sujet rouge conservé

        b = self.execute_vision({
            "kind": "background_replace",
            "asset_id": "asset_subject",
            "background_asset_id": "asset_bg"})
        self.assertEqual(b["id_matrice"], 644)
        w, h, px = _pixels(self.bundle / b["output_file"])
        # Coin = nouveau fond magenta, centre = sujet rouge.
        self.assertGreater(px[0], 200)
        self.assertGreater(px[2], 200)
        self.assertLess(px[1], 80)
        center = ((120 * w) + 160) * 4
        self.assertGreater(px[center], 200)
        self.assertLess(px[center + 2], 80)
        self.assertAlmostEqual(
            b["measurements"]["subject_ratio"], 0.156, delta=0.03)

    def test_641_rotoscopie_masques_par_frame(self):
        r = self.execute_vision({"kind": "rotoscope",
                                 "asset_id": "asset_roto"})
        self.assertEqual(r["id_matrice"], 641)
        m = r["measurements"]
        self.assertGreaterEqual(m["frames"], 8)
        self.assertEqual(len(r["masks"]), m["frames"])
        first, last = r["masks"][0], r["masks"][-1]
        self.assertGreater(last["centroid"]["x"],
                           first["centroid"]["x"] + 120)
        self.assertGreater(first["area_ratio"], 0.05)
        self.assertTrue(first["polygon"])
        w, h, px = _pixels(self.bundle / r["output_file"])
        self.assertEqual(px[3], 0)  # fond transparent frame 1

    def test_642_suppression_objet_inpainting(self):
        r = self.execute_vision({
            "kind": "object_remove", "asset_id": "asset_remove",
            "box": {"x": 0.39, "y": 0.36, "w": 0.22, "h": 0.28}})
        self.assertEqual(r["id_matrice"], 642)
        m = r["measurements"]
        self.assertLess(m["red_mean_after"], m["red_mean_before"] - 80)
        self.assertGreater(m["blue_mean_after"], 150)
        w, h, px = _pixels(self.bundle / r["output_file"])
        center = ((120 * w) + 160) * 4
        self.assertLess(px[center], 80)       # rouge supprimé
        self.assertGreater(px[center + 2], 150)  # fond bleu reconstruit

    def test_refus_bornes_et_schema_ferme(self):
        self.refuse_vision({"kind": "detect_objects",
                            "asset_id": "asset_objects",
                            "tolerance": 999}, "invalid_argument")
        self.refuse_vision({"kind": "detect_objects",
                            "asset_id": "asset_objects",
                            "chemin_libre": "/etc/passwd"},
                           "invalid_argument")
        self.refuse_vision({"kind": "object_remove",
                            "asset_id": "asset_remove"},
                           "invalid_argument")  # box requis
        self.refuse_vision({"kind": "background_replace",
                            "asset_id": "asset_subject"},
                           "invalid_argument")  # fond requis


if __name__ == "__main__":
    unittest.main()
