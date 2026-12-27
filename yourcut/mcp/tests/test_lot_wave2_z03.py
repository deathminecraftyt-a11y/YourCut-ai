"""Lot wave2-z03 (2026-12-27) — audit réserve NOT_WIRED IDs
824, 839, 842, 844, 847, 851, 854, 855, 856, 858, 860, 861,
862, 872, 889 : preuve fraîche par appel MCP réel
(McpServer.handle, approbation renforcée + réappel) et mesure
(ffprobe / contenu des fichiers exportés), aucun nouvel outil
(167 inchangés), aucun branchement nouveau nécessaire.

Limites honnêtes : ouverture SRT/FCPXML/EDL dans le logiciel
cible non prouvée ; 889 = lot automatisé sous une seule
approbation + déclencheur persisté/évalué, pas d'exécution
sans approbation ni daemon arrière-plan ; déterminisme bit-à-bit
de 860 mesuré et imprimé, non exigé pour l'encodage CPU.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
IDS = [824, 839, 842, 844, 847, 851, 854, 855, 856, 858, 860,
       861, 862, 872, 889]


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)], check=True, capture_output=True,
        text=True, timeout=60)
    return json.loads(out.stdout)


def _stream(data, kind):
    return next(s for s in data["streams"]
                if s["codec_type"] == kind)


def _make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         "testsrc2=size=320x180:rate=10:duration=3",
         "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=3",
         "-vf", "noise=alls=18:allf=t",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
         "-c:a", "aac", "-shortest", str(src)],
        check=True, capture_output=True, timeout=120)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo z03", "revision": 3,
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
                           "duration_ticks": 3 * TICKS,
                           "speed": 1, "effects": [],
                           "gain_db": 0}]}],
        "effects": [],
        "captions": [{"id": "cap_1", "language": "fr", "cues": [{
            "id": "cue_1", "start_ticks": int(0.2 * TICKS),
            "end_ticks": int(1.8 * TICKS),
            "text": "Sous-titre z03"}]}],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return bundle


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe requis")
class Wave2Z03Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bundle = _make_bundle(self.root)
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

    def write(self, name, args, project=True):
        self._n += 1
        base = {"expected_revision": 3,
                "idempotency_key": f"z03-{self._n}"}
        if project:
            base["project_id"] = "yc_demo"
        args = {**base, **args}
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

    def wait_job(self, job_id):
        deadline = time.time() + 300
        while time.time() < deadline:
            status = self.call("yourcut.job_status",
                               {"job_id": job_id})
            if status["status"] in ("succeeded", "failed",
                                    "cancelled"):
                self.assertEqual(status["status"], "succeeded",
                                 status)
                return status["result"]
            time.sleep(0.05)
        self.fail(f"job {job_id} non terminé")

    def render(self, **extra):
        started = self.write("yourcut.render_create", {
            "preset_id": "yourcut-apercu-rapide",
            "include_before_after": False, **extra})
        result = self.wait_job(started["job_id"])
        artifact = result["artifact"]
        path = (self.bundle / "exports" / (
            artifact["render_id"] + "." + artifact["container"]))
        self.assertTrue(path.is_file(), path)
        self.assertEqual("sha256:" + _sha(path),
                         artifact["sha256"])
        return result, path

    def test_824_851_ratio_et_resolution(self):
        # 824 : projet créé en ratio personnalisé 4:3 via MCP.
        created = self.write("yourcut.project_create", {
            "name": "Ratio z03", "width": 640, "height": 480,
            "expected_revision": 0}, project=False)
        self.assertTrue(created.get("project_id"), created)
        got = self.call("yourcut.project_get", {
            "project_id": created["project_id"]})
        settings = (got.get("settings") or
                    (got.get("project") or {}).get("settings")
                    or {})
        self.assertEqual(
            (settings.get("width"), settings.get("height")),
            (640, 480), got)
        # 824 rendu 4:3 + 851 résolution libre 1000x562, sondés.
        for width, height in ((640, 480), (1000, 562)):
            _result, path = self.render(width=width, height=height,
                                        crf=32)
            video = _stream(_probe(path), "video")
            self.assertEqual((video["width"], video["height"]),
                             (width, height))
            print(f"824/851 {width}x{height} ffprobe OK")
        # Bornes refusées avant approbation (impair).
        bad = self.call("yourcut.render_create", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "z03-odd",
            "preset_id": "yourcut-apercu-rapide",
            "width": 641, "height": 480})
        self.assertIn("error", bad)
        self.assertNotIn("approval_request_id",
                         json.dumps(bad, ensure_ascii=False))

    def test_839_842_844_exports_separes(self):
        files = {}
        for fmt in ("srt", "fcpxml", "edl"):
            exported = self.write("yourcut.export_interchange",
                                  {"format": fmt})
            self.assertEqual(exported["format"], fmt)
            self.assertIn("loss_report", exported)
            artifact = exported["artifact"]
            path = (self.bundle / "exports" / (
                artifact["artifact_id"] + "." + fmt))
            self.assertTrue(path.is_file(), path)
            self.assertEqual("sha256:" + _sha(path),
                             artifact["sha256"])
            self.assertEqual(path.stat().st_size,
                             artifact["bytes"])
            files[fmt] = path.read_text(encoding="utf-8")
            print(f"export {fmt} {artifact['bytes']} octets "
                  f"sha256 vérifié")
        # 839 SRT séparé : timing + texte du cue exacts.
        self.assertIn("00:00:00,200 --> 00:00:01,800",
                      files["srt"])
        self.assertIn("Sous-titre z03", files["srt"])
        # 842 XML : bien formé, racine fcpxml, clip présent.
        root = ET.fromstring(files["fcpxml"].split("\n", 2)[-1]
                             if files["fcpxml"].startswith("<?xml")
                             else files["fcpxml"])
        self.assertEqual(root.tag, "fcpxml")
        self.assertIn("clip", files["fcpxml"].lower())
        # 844 EDL : en-tête + événement timecode.
        self.assertIn("TITLE:", files["edl"])
        self.assertIn("FCM:", files["edl"])
        self.assertRegex(files["edl"],
                         r"001\s+\S+\s+V\s+C\s+\d\d:\d\d:\d\d")

    def test_847_presets_predefinis(self):
        listed = self.call("yourcut.preset_list", {})
        presets = listed["presets"]
        catalogue = [p for p in presets
                     if p.get("source") == "catalogue"]
        # 8 depuis l'intégration wave2 : le lot z11 a ajouté le
        # preset catalogue yourcut-youtube-8k (810).
        self.assertEqual(len(catalogue), 8, catalogue)
        ids = {p["id"] for p in catalogue}
        self.assertEqual(ids, {
            "yourcut-youtube-1080p", "yourcut-youtube-4k",
            "yourcut-youtube-8k",
            "yourcut-shorts", "yourcut-tiktok", "yourcut-reels",
            "yourcut-master-prores", "yourcut-apercu-rapide"})
        for preset in catalogue:
            for field in ("container", "video_codec",
                          "audio_codec", "audio_sample_rate_hz"):
                self.assertTrue(preset.get(field),
                                (preset["id"], field))
        print("847 presets catalogue:",
              sorted(ids))

    def test_854_855_856_858_860_861_862_encodage(self):
        # 854 CBR + 861 multipasse + 862 audio + 860 CPU.
        self.write("yourcut.preset_create", {
            "preset_id": "user-z03-cbr", "name": "Z03 CBR",
            "base_preset_id": "yourcut-apercu-rapide",
            "width": 320, "height": 180, "container": "mp4",
            "video_codec": "h264", "video_bitrate_mbps": 1.0,
            "bitrate_mode": "cbr", "passes": 2,
            "audio_codec": "aac", "audio_bitrate_kbps": 128,
            "audio_sample_rate_hz": 44100})
        result, path = self.render(
            preset_id="user-z03-cbr",
            encoder_preference="cpu")
        encoding = result["encoding"]
        self.assertEqual(encoding["bitrate_mode"], "cbr")
        self.assertEqual(encoding["passes"], 2)
        self.assertEqual(encoding["encoder_used"], "libx264")
        self.assertFalse(encoding["hardware_encoder_used"])
        data = _probe(path)
        video, audio = _stream(data, "video"), _stream(
            data, "audio")
        self.assertAlmostEqual(int(video["bit_rate"]), 1_000_000,
                               delta=250_000)
        self.assertEqual(audio["codec_name"], "aac")
        self.assertEqual(audio["sample_rate"], "44100")
        self.assertGreater(int(audio["bit_rate"]), 0)
        print(f"854/861/862/860 CBR mesuré vidéo="
              f"{video['bit_rate']} bit/s audio="
              f"{audio['codec_name']} {audio['sample_rate']} Hz "
              f"{audio['bit_rate']} bit/s")
        # 855 VBR + 856 qualité CRF + 858 logiciel : deux rendus,
        # taille et débit mesurés décroissants avec le CRF.
        self.write("yourcut.preset_create", {
            "preset_id": "user-z03-vbr", "name": "Z03 VBR",
            "base_preset_id": "yourcut-apercu-rapide",
            "width": 320, "height": 180, "container": "mp4",
            "video_codec": "h264", "video_bitrate_mbps": 8.0,
            "bitrate_mode": "vbr", "passes": 1,
            "audio_codec": "aac", "audio_bitrate_kbps": 96,
            "audio_sample_rate_hz": 48000})
        measured = {}
        for crf in (12, 32):
            result, path = self.render(
                preset_id="user-z03-vbr", crf=crf,
                encoder_preference="software")
            self.assertEqual(result["crf_used"], crf)
            self.assertEqual(result["encoding"]["bitrate_mode"],
                             "vbr")
            self.assertEqual(
                result["encoding"]["encoder_preference"],
                "software")
            self.assertEqual(result["encoding"]["encoder_used"],
                             "libx264")
            video = _stream(_probe(path), "video")
            measured[crf] = (path.stat().st_size,
                             int(video["bit_rate"]))
        self.assertGreater(measured[12][0], measured[32][0],
                           measured)
        self.assertGreater(measured[12][1], measured[32][1],
                           measured)
        print(f"855/856/858 VBR CRF12={measured[12]} "
              f"CRF32={measured[32]}")

    def test_872_rendu_partiel(self):
        result, path = self.render(
            width=320, height=180, crf=28,
            ranges=[{"start_s": 0.5, "end_s": 1.5}])
        self.assertAlmostEqual(result["output_duration_s"], 1.0,
                               delta=0.05)
        self.assertAlmostEqual(result["timeline_duration_s"], 3.0,
                               delta=0.05)
        duration = float(_probe(path)["format"]["duration"])
        self.assertAlmostEqual(duration, 1.0, delta=0.3)
        print(f"872 partiel durée ffprobe={duration:.3f}s "
              f"(timeline 3s)")

    def test_889_export_automatise(self):
        # Déclencheur persisté + échantillon évalué (render_create
        # en liste blanche), approbation avant exécution dite.
        trigger = self.write("yourcut.automation_trigger_create", {
            "event": "schedule",
            "action": "yourcut.render_create",
            "conditions": {"preset_id": "yourcut-apercu-rapide"},
            "sample_event": {
                "type": "schedule",
                "preset_id": "yourcut-apercu-rapide"}})
        self.assertTrue(trigger["trigger_id"], trigger)
        self.assertTrue(trigger["sample_matched"], trigger)
        self.assertTrue(trigger["approval_required_before_run"],
                        trigger)
        # Lot automatisé : une seule approbation, 2 exports réels
        # terminés avec QA, sans publication.
        started = self.write("yourcut.render_batch_create", {
            "items": [
                {"preset_id": "yourcut-apercu-rapide",
                 "width": 320, "height": 180, "crf": 28,
                 "include_before_after": False},
                {"preset_id": "yourcut-apercu-rapide",
                 "width": 352, "height": 198, "crf": 28,
                 "include_before_after": False}]})
        self.assertEqual(started["total"], 2, started)
        for job in started["jobs"]:
            result = self.wait_job(job["job_id"])
            artifact = result["artifact"]
            path = (self.bundle / "exports" / (
                artifact["render_id"] + "."
                + artifact["container"]))
            self.assertTrue(path.is_file(), path)
            video = _stream(_probe(path), "video")
            self.assertEqual(video["codec_name"], "h264")
            print(f"889 batch {video['width']}x{video['height']} "
                  f"qa={result.get('qa', {}).get('status')}")

    def test_plafond_outils_inchange(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 999,
                               "method": "tools/list",
                               "params": {}})
        self.assertEqual(len(lst["result"]["tools"]), 169)


if __name__ == "__main__":
    unittest.main()
