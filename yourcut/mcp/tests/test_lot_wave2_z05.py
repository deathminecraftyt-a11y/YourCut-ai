"""Lot wave2-z05 (2026-12-27) — IDs materiel_cloud_licence < 500.

Fallbacks locaux réels, sans cloud/compte/licence/matériel,
via les outils MCP existants (0 nouvel outil, registre 167) :
33 sauvegarde externe locale vérifiée (pas de cloud),
66/67/69 import téléphone/caméra/cloud depuis un fichier déjà
transféré/téléchargé localement et déposé en confiné
(origin=phone/camera/cloud_download, zéro réseau/appareil),
293 rendu CPU mesuré + refus GPU typé, 309 détourage animé
fond uniforme (pas d'IA), 310 suppression d'arrière-plan par
clé chroma, 472 monitoring HDR numérique (scopes + PQ/HDR10
mesurés, pas d'écran HDR), 473 calibration logicielle
(mire mesurée aux scopes + correction rendue, pas de sonde),
483 micro absent = refus typé + prise synthétique étiquetée.
"""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.asset_import import deposit
from yourcut.mcp.server import McpServer

TICKS_MS = 254_016_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
W, H = 160, 90


class _Ctx:
    job_id = "job_wave2_z05"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


def _make_asset(bundle, asset_id, vf_args):
    rel = f"media/{asset_id}.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", *vf_args,
         "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(bundle / rel)],
        check=True, capture_output=True)
    return {"id": asset_id, "kind": "video", "name": asset_id,
            "sha256": hashlib.sha256(
                (bundle / rel).read_bytes()).hexdigest(),
            "paths": [rel]}


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    assets = [
        _make_asset(bundle, "asset_bg", [
            "-f", "lavfi", "-i",
            f"color=c=blue:s={W}x{H}:r=10:d=2"]),
        # Sujet rouge mobile sur fond vert (309/310).
        _make_asset(bundle, "asset_subj", [
            "-f", "lavfi", "-i",
            f"color=c=0x00FF00:s={W}x{H}:r=10:d=2",
            "-f", "lavfi", "-i", "color=c=red:s=40x40:r=10:d=2",
            "-filter_complex",
            "[0][1]overlay=x='10+60*t':y=25"]),
        # Mire grise 0xA0 (472/473).
        _make_asset(bundle, "asset_gray", [
            "-f", "lavfi", "-i",
            f"color=c=0xA0A0A0:s={W}x{H}:r=10:d=2"]),
    ]
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave2Z05", "revision": 1,
        "settings": {"width": W, "height": H,
                     "fps": {"num": 10, "den": 1}},
        "documents": [], "assets": assets,
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq_main", "clips": [{
                           "id": "c1", "track": "V1",
                           "asset": "asset_bg", "start_ticks": 0,
                           "source_in_ticks": 0,
                           "duration_ticks": 2000 * TICKS_MS,
                           "speed": 1, "effects": [],
                           "gain_db": 0}]}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave2Z05Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-z05-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.bundle = _bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)
        self._n = 0

    def doc(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def write(self, name, args):
        """Écriture à approbation renforcée (premier appel =
        demande, approbation hors MCP, réappel)."""
        self._n += 1
        args = {"project_id": "yc_demo",
                "expected_revision": self.doc()["revision"],
                "idempotency_key": f"z05-{self._n}", **args}
        payload, err = self.call(name, args)
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done, err = self.call(
            name, {**args, "approval_request_id": req})
        self.assertFalse(err, done)
        return done

    def apply_ops(self, ops):
        preview, err = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo",
            "expected_revision": self.doc()["revision"],
            "operations": ops, "summary_fr": "wave2-z05"})
        self.assertFalse(err, preview)
        self.srv.approve_plan(preview["plan_id"],
                              expected_hash=preview["plan_hash"])
        self._n += 1
        done, err = self.call("yourcut.timeline_apply_operations", {
            "project_id": "yc_demo", "operations": ops,
            "plan_id": preview["plan_id"],
            "plan_hash": preview["plan_hash"],
            "expected_revision": self.doc()["revision"],
            "idempotency_key": f"z05-ops-{self._n}"})
        self.assertFalse(err, done)
        return done

    def render_job(self, args):
        payload = self.write("yourcut.render_create", {
            "preset_id": "yourcut-apercu-rapide",
            "include_before_after": False, **args})
        deadline = time.time() + 300
        while time.time() < deadline:
            status, err = self.call(
                "yourcut.job_status",
                {"job_id": payload["job_id"]})
            self.assertFalse(err, status)
            if status["status"] in ("succeeded", "failed",
                                    "cancelled"):
                break
            time.sleep(0.1)
        self.assertEqual(status["status"], "succeeded", status)
        return status["result"]

    def rendered_path(self, result):
        return self.bundle / "exports" / (
            result["artifact"]["render_id"] + "."
            + result["artifact"]["container"])

    @staticmethod
    def pixel(path, at_s, x, y):
        frame = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", str(at_s), "-i",
             str(path), "-frames:v", "1", "-f", "rawvideo",
             "-pix_fmt", "rgb24", "-"],
            check=True, capture_output=True).stdout
        i = (y * W + x) * 3
        return frame[i], frame[i + 1], frame[i + 2]

    @staticmethod
    def probe(path):
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams",
             "-of", "json", str(path)],
            check=True, capture_output=True, text=True)
        return json.loads(out.stdout)["streams"]

    def test_66_67_69_imports_locaux_provenance(self):
        cases = [("phone", "90x160", "0xFF8000"),
                 ("camera", "160x90", "0x008080"),
                 ("cloud_download", "160x90", "0x800080")]
        for origin, size, color in cases:
            src = Path(self.tmp.name) / f"{origin}.mp4"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                 "-i", f"color=c={color}:s={size}:r=10:d=1",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 str(src)], check=True, capture_output=True)
            deposited = deposit(self.root, "yc_demo", src,
                                kind="video")
            done = self.write("yourcut.asset_import", {
                "asset_id": deposited["asset_id"],
                "kind": deposited["kind"],
                "sha256": deposited["sha256"],
                "origin": origin})
            self.assertEqual(done["origin"], origin, done)
            self.assertTrue(done["local_fallback"], done)
            self.assertFalse(done["network_fetched"], done)
            self.assertFalse(done["device_accessed"], done)
            entry = next(a for a in self.doc()["assets"]
                         if a["id"] == deposited["asset_id"])
            self.assertEqual(entry["origin"], origin, entry)
            probe, err = self.call("yourcut.asset_probe", {
                "project_id": "yc_demo",
                "asset_id": deposited["asset_id"]})
            self.assertFalse(err, probe)
            self.assertTrue(probe["online"], probe)
            self.assertTrue(probe["hash_verified"], probe)
            print(origin, "importé", deposited["asset_id"])
        # source_url reste réservé à origin=url (zéro réseau).
        src = Path(self.tmp.name) / "phone2.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             "color=c=black:s=160x90:r=10:d=1", "-c:v", "libx264",
             "-pix_fmt", "yuv420p", str(src)],
            check=True, capture_output=True)
        deposited = deposit(self.root, "yc_demo", src, kind="video")
        refused, err = self.call("yourcut.asset_import", {
            "project_id": "yc_demo",
            "expected_revision": self.doc()["revision"],
            "idempotency_key": "z05-bad-origin",
            "asset_id": deposited["asset_id"], "kind": "video",
            "sha256": deposited["sha256"], "origin": "phone",
            "source_url": "https://example.invalid/x.mp4"})
        self.assertTrue(err, refused)
        self.assertNotIn("approval_request_id",
                         json.dumps(refused))

    def test_33_sauvegarde_externe_locale(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("YOURCUT_EXTERNAL_BACKUP_ROOT", None)
            refused, err = self.call("yourcut.project_snapshot", {
                "project_id": "yc_demo",
                "expected_revision": self.doc()["revision"],
                "idempotency_key": "z05-ext0", "label": "avant",
                "destination": "external",
                "destination_id": "disque-local"})
        self.assertTrue(err, refused)
        self.assertEqual(refused["error"]["code"],
                         "destination_not_configured", refused)
        external = Path(self.tmp.name) / "external"
        external.mkdir()
        with mock.patch.dict(
                os.environ,
                {"YOURCUT_EXTERNAL_BACKUP_ROOT": str(external)}):
            done = self.write("yourcut.project_snapshot", {
                "label": "avant", "destination": "external",
                "destination_id": "disque-local"})
        self.assertTrue(done["verified"], done)
        backup = external / "disque-local" / done["backup_id"]
        manifest = json.loads(
            (backup / "backup-manifest.json").read_text())
        self.assertEqual(manifest["manifest_sha256"],
                         done["manifest_sha256"])
        for rel, meta in manifest["files"].items():
            data = (backup / rel).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(),
                             meta["sha256"], rel)
        print("33 sauvegarde locale vérifiée",
              len(manifest["files"]), "fichiers",
              manifest["total_bytes"], "octets")

    def test_293_cpu_fallback_gpu_refus(self):
        refused, err = self.call("yourcut.render_create", {
            "project_id": "yc_demo",
            "preset_id": "yourcut-apercu-rapide",
            "expected_revision": self.doc()["revision"],
            "idempotency_key": "z05-gpu",
            "encoder_preference": "gpu"})
        self.assertTrue(err, refused)
        self.assertEqual(refused["error"]["code"],
                         "engine_unavailable", refused)
        self.assertNotIn("approval_request_id",
                         json.dumps(refused))
        result = self.render_job({"encoder_preference": "cpu",
                                  "width": W, "height": H,
                                  "fps_num": 10, "fps_den": 1})
        encoding = result["encoding"]
        self.assertEqual(encoding["encoder_preference"], "cpu")
        self.assertEqual(encoding["encoder_used"], "libx264")
        self.assertFalse(encoding["hardware_encoder_used"])
        video = next(s for s in self.probe(
            self.rendered_path(result))
            if s["codec_type"] == "video")
        self.assertEqual(video["codec_name"], "h264")
        print("293 CPU", encoding["encoder_used"],
              video["width"], "x", video["height"])

    def test_309_310_detourage_anime_fond_uniforme(self):
        self.apply_ops([
            {"op": "clip.add", "params": {
                "clip_id": "c_subj", "track_id": "V2",
                "asset_id": "asset_subj", "start_ms": 0,
                "duration_ms": 2000}},
            {"op": "effect.add", "params": {
                "effect_id": "fx_matte", "clip_id": "c_subj",
                "effect_kind": "matte_person", "intensity": 0.5,
                "matte_color": "green", "matte_similarity": 0.3,
                "matte_blend": 0.1, "matte_feather": 0.0}}])
        result = self.render_job({"width": W, "height": H,
                                  "fps_num": 10, "fps_den": 1})
        path = self.rendered_path(result)
        # 310 : fond vert supprimé (bleu dessous), sujet gardé.
        early_subj = self.pixel(path, 0.2, 30, 45)
        early_bg = self.pixel(path, 0.2, 130, 45)
        # 309 : le détourage suit le sujet mobile.
        late_subj = self.pixel(path, 1.7, 130, 45)
        late_bg = self.pixel(path, 1.7, 30, 45)
        print("310 tôt sujet/fond", early_subj, early_bg,
              "309 tard sujet/fond", late_subj, late_bg)
        self.assertGreater(early_subj[0], 150, early_subj)
        self.assertGreater(early_bg[2], 150, early_bg)
        self.assertLess(early_bg[1], 90, early_bg)
        self.assertGreater(late_subj[0], 150, late_subj)
        self.assertGreater(late_bg[2], 150, late_bg)
        self.assertLess(late_bg[1], 90, late_bg)

    def test_472_473_hdr_numerique_et_calibration(self):
        # 473 : mire grise mesurée aux scopes (~0xA0 = 160).
        scopes, err = self.call("yourcut.color_scope_list", {
            "project_id": "yc_demo", "asset_id": "asset_gray",
            "at_ms": 0})
        self.assertFalse(err, scopes)
        mean_y = scopes["levels"]["y"]["mean"]
        self.assertAlmostEqual(mean_y, 160, delta=12, msg=scopes)
        # Correction logicielle vers la cible 128, rendue.
        brightness = round((128 - mean_y) / 255, 3)
        self.apply_ops([
            {"op": "clip.add", "params": {
                "clip_id": "c_gray", "track_id": "V2",
                "asset_id": "asset_gray", "start_ms": 0,
                "duration_ms": 2000}},
            {"op": "effect.add", "params": {
                "effect_id": "fx_cal", "clip_id": "c_gray",
                "effect_kind": "color", "intensity": 0.5,
                "brightness": brightness}}])
        result = self.render_job({"width": W, "height": H,
                                  "fps_num": 10, "fps_den": 1})
        px = self.pixel(self.rendered_path(result), 0.5, 80, 45)
        print("473 mire", mean_y, "brightness", brightness,
              "pixel corrigé", px)
        self.assertLess(abs(px[0] - 128), 25, px)
        self.assertLess(px[0], mean_y - 15, px)
        # 472 : monitoring numérique PQ/HDR10 mesuré au rendu.
        hdr = self.render_job({
            "preset_id": "yourcut-master-prores",
            "delivery": {"kind": "hdr", "transfer": "pq",
                         "hdr10": {"measure": True,
                                   "mastering_max_nits": 1000,
                                   "mastering_min_nits": 0.0001}}})
        delivery = hdr["delivery"]
        measured = delivery["hdr10_measured_first_pass"]
        self.assertGreater(measured["max_cll"], 0, delivery)
        self.assertLessEqual(measured["max_fall"],
                             measured["max_cll"])
        video = next(s for s in self.probe(
            self.rendered_path(hdr)) if s["codec_type"] == "video")
        self.assertEqual(video["codec_name"], "hevc")
        self.assertEqual(video["color_primaries"], "bt2020")
        self.assertEqual(video["color_transfer"], "smpte2084")
        hdr10 = delivery["qc"]["hdr10"]
        self.assertTrue(hdr10["present"], hdr10)
        print("472 PQ max_cll", measured["max_cll"],
              "max_fall", measured["max_fall"],
              video["pix_fmt"])

    def test_483_micro_refus_prise_synthetique(self):
        if not Path("/dev/snd").is_dir():
            refused, err = self.call(
                "yourcut.audio_voice_record", {
                    "project_id": "yc_demo",
                    "expected_revision": self.doc()["revision"],
                    "idempotency_key": "z05-mic",
                    "source": "microphone", "duration_ms": 1000})
            self.assertTrue(err, refused)
            self.assertEqual(refused["error"]["code"],
                             "microphone_unavailable", refused)
        voice = self.write("yourcut.audio_voice_record", {
            "source": "synthetic", "duration_ms": 1000,
            "at_ms": 0, "track_id": "A2", "frequency_hz": 140})
        rec = voice["recording"]
        self.assertTrue(rec["synthetic"], rec)
        self.assertIsNotNone(rec["peak_dbfs"], rec)
        asset = next(a for a in self.doc()["assets"]
                     if a["id"] == rec["asset_id"])
        self.assertTrue((self.bundle / asset["paths"][0]).is_file())
        print("483 prise synthétique peak_dbfs", rec["peak_dbfs"])


if __name__ == "__main__":
    unittest.main()
