"""Lot wave24 livraison/QC (1147-1152, 1158, 1160, 1166).

Preuve par appel MCP réel sur les outils EXISTANTS (plafond 130,
aucun nouvel outil) : render_create delivery broadcast MXF OP1a
DNxHR HQX / HDR HEVC Main10 PQ + HDR10 mesuré / SDR ProRes
tone-map / international locales, preset_list + qa_catalog_list
(registre normes 1151), qa_file_check (niveaux 1152, coupures
1158, plage légale 1160, HDR10 1166), color_scope_list
(include_legal_range). Fichiers rendus vérifiés ffprobe + mesures.
Serveur local réel, aucun réseau.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def run(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args],
                   check=True, capture_output=True)


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)], check=True, capture_output=True)
    return json.loads(out.stdout)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def make_bundle(root: Path) -> Path:
    bundle = root / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip.mp4"
    # Gris limité légal + sinus avec coupure intérieure 0,8-1,1 s.
    run("-f", "lavfi", "-i",
        "color=c=0x808080:size=640x360:rate=25:duration=2",
        "-f", "lavfi", "-i",
        "sine=frequency=440:sample_rate=48000:duration=2",
        "-af", "volume=0:enable='between(t,0.8,1.1)'",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-color_range", "tv", "-colorspace", "bt709",
        "-color_primaries", "bt709", "-color_trc", "bt709",
        "-c:a", "aac", "-shortest", str(src))
    srt = bundle / "media" / "en.srt"
    srt.write_text(
        "1\n00:00:00,200 --> 00:00:01,000\nHello YourCut\n\n"
        "2\n00:00:01,100 --> 00:00:01,900\nDelivery QC\n",
        encoding="utf-8")
    dub = bundle / "media" / "dub_en.wav"
    run("-f", "lavfi", "-i",
        "sine=frequency=660:sample_rate=48000:duration=2",
        "-c:a", "pcm_s16le", str(dub))
    me = bundle / "media" / "me.wav"
    run("-f", "lavfi", "-i",
        "sine=frequency=220:sample_rate=48000:duration=2",
        "-af", "volume=0.2", "-c:a", "pcm_s16le", str(me))
    assets = [
        {"id": "asset_1", "kind": "video", "sha256": sha(src),
         "paths": ["media/clip.mp4"]},
        {"id": "asset_en_srt", "kind": "captions",
         "sha256": sha(srt), "paths": ["media/en.srt"]},
        {"id": "asset_dub_en", "kind": "audio", "sha256": sha(dub),
         "paths": ["media/dub_en.wav"]},
        {"id": "asset_me", "kind": "audio", "sha256": sha(me),
         "paths": ["media/me.wav"]},
    ]
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo livraison",
        "revision": 3,
        "settings": {"width": 640, "height": 360,
                     "fps": {"num": 25, "den": 1}},
        "assets": assets,
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "clips": [{
                           "id": "clip_1", "track": "V1",
                           "asset": "asset_1", "start_ticks": 0,
                           "source_in_ticks": 0,
                           "duration_ticks": 2 * TICKS, "speed": 1,
                           "effects": [], "gain_db": 0}]}],
        "effects": [], "captions": [], "history": {"head": None},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return bundle


def make_hdr_bundle(root: Path) -> Path:
    bundle = root / "hdr.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "hdr.mp4"
    run("-f", "lavfi", "-i",
        "color=c=0x808080:size=320x180:rate=25:duration=1",
        "-f", "lavfi", "-i",
        "sine=frequency=440:sample_rate=48000:duration=1",
        "-vf", "setparams=range=limited:color_primaries=bt709"
               ":color_trc=bt709:colorspace=bt709,"
               "format=yuv420p10le,"
               "zscale=primariesin=bt709:transferin=bt709"
               ":matrixin=bt709:rangein=limited"
               ":primaries=bt2020:transfer=smpte2084"
               ":matrix=bt2020nc:range=limited,format=yuv420p10le",
        "-c:v", "libx265", "-profile:v", "main10",
        "-preset", "veryfast",
        "-x265-params", "hdr-opt=1:colorprim=bt2020"
                        ":transfer=smpte2084:colormatrix=bt2020nc"
                        ":master-display=G(8500,39850)B(6550,2300)"
                        "R(35400,14600)WP(15635,16450)"
                        "L(10000000,1):max-cll=400,100",
        "-color_primaries", "bt2020", "-color_trc", "smpte2084",
        "-colorspace", "bt2020nc", "-color_range", "tv",
        "-c:a", "aac", "-shortest", str(src))
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_hdr", "name": "Démo HDR", "revision": 1,
        "settings": {"width": 320, "height": 180,
                     "fps": {"num": 25, "den": 1}},
        "assets": [{"id": "asset_hdr", "kind": "video",
                    "sha256": sha(src), "paths": ["media/hdr.mp4"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "clips": [{
                           "id": "clip_1", "track": "V1",
                           "asset": "asset_hdr", "start_ticks": 0,
                           "source_in_ticks": 0,
                           "duration_ticks": TICKS, "speed": 1,
                           "effects": [], "gain_db": 0}]}],
        "effects": [], "captions": [], "history": {"head": None},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return bundle


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe requis")
class LotWave24LivraisonQcTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bundle = make_bundle(self.root)
        self.hdr_bundle = make_hdr_bundle(self.root)
        self.srv = McpServer(
            self.root, scopes=["quantum:yourcut:read",
                               "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self._mid = 0
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        self._mid += 1
        r = self.srv.handle({"jsonrpc": "2.0", "id": self._mid,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        result = r["result"]
        return result["structuredContent"], result["isError"]

    def render(self, args, key):
        args = {**args, "idempotency_key": key,
                "include_before_after": False}
        payload, is_error = self.call("yourcut.render_create", args)
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(req)[
            "action_hash"])
        payload, is_error = self.call(
            "yourcut.render_create",
            {**args, "approval_request_id": req})
        self.assertFalse(is_error, payload)
        job_id = payload["job_id"]
        deadline = time.time() + 300
        while time.time() < deadline:
            payload, is_error = self.call(
                "yourcut.job_status", {"job_id": job_id})
            self.assertFalse(is_error, payload)
            if payload["status"] in ("succeeded", "failed",
                                     "cancelled"):
                break
            time.sleep(0.1)
        self.assertEqual(payload["status"], "succeeded", payload)
        return payload["result"]

    def test_plafond_et_registre_normes_1151(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 99,
                               "method": "tools/list", "params": {}})
        self.assertEqual(len(lst["result"]["tools"]), 169)
        presets, err = self.call("yourcut.preset_list", {})
        self.assertFalse(err, presets)
        kinds = {p["kind"]: p["feature_id"]
                 for p in presets["delivery_profiles"]}
        self.assertEqual(kinds, {"broadcast": 1147, "hdr": 1148,
                                 "sdr": 1149,
                                 "international": 1150})
        std = presets["delivery_standards"]["standards"]
        self.assertEqual(std["ebu_r128"]["loudness_lufs"], -23.0)
        catalog, err = self.call("yourcut.qa_catalog_list", {})
        self.assertFalse(err, catalog)
        self.assertEqual(
            {c["feature_id"] for c in catalog["delivery_checks"]},
            {1151, 1152, 1158, 1160, 1166})

    def test_validation_delivery_fermee_hlg_et_hdr10_fixe(self):
        from yourcut.mcp.delivery_qc import (
            delivery_encoder_args, delivery_video_filter,
            validate_delivery)
        hlg = validate_delivery({"kind": "hdr", "transfer": "hlg"})
        self.assertIn("arib-std-b67",
                      delivery_video_filter(hlg, source_is_hdr=False))
        self.assertIn("main10", delivery_encoder_args(hlg))
        fixed = validate_delivery({
            "kind": "hdr", "transfer": "pq",
            "hdr10": {"max_cll": 800, "max_fall": 300,
                      "mastering_max_nits": 4000}})
        args = " ".join(delivery_encoder_args(fixed))
        self.assertIn("max-cll=800,300", args)
        self.assertIn("L(40000000,1)", args)
        for bad in ({"kind": "broadcast",
                     "standard_id": "streaming_-14"},
                    {"kind": "hdr", "transfer": "pq", "hdr10": {}},
                    {"kind": "hdr", "transfer": "hlg",
                     "hdr10": {"max_cll": 1, "max_fall": 1}},
                    {"kind": "international", "locales": [
                        {"locale": "en",
                         "dub_asset_id": "asset_dub_en"}]}):
            with self.assertRaises(ValueError):
                validate_delivery(bad)

    def test_1147_broadcast_mxf_dnxhr_qc(self):
        result = self.render({
            "project_id": "yc_demo",
            "preset_id": "yourcut-master-prores",
            "width": 1280, "height": 720,
            "expected_revision": 3,
            "delivery": {"kind": "broadcast",
                         "standard_id": "ebu_r128",
                         "timecode_start": "01:00:00:00"}},
            "wave24-broadcast")
        delivery = result["delivery"]
        self.assertEqual(delivery["container"], "mxf")
        self.assertIn(1147, delivery["feature_ids"])
        path = (self.bundle / "exports"
                / f"{result['artifact']['render_id']}.mxf")
        self.assertTrue(path.is_file())
        self.assertEqual("sha256:" + sha(path),
                         result["artifact"]["sha256"])
        data = probe(path)
        video = next(s for s in data["streams"]
                     if s["codec_type"] == "video")
        audio = next(s for s in data["streams"]
                     if s["codec_type"] == "audio")
        self.assertEqual(video["codec_name"], "dnxhd")
        self.assertEqual(video["profile"], "DNXHR HQX")
        self.assertEqual(video["pix_fmt"], "yuv422p10le")
        self.assertEqual(video["color_range"], "tv")
        self.assertEqual(audio["codec_name"], "pcm_s24le")
        self.assertEqual(audio["sample_rate"], "48000")
        tags = data["format"].get("tags") or {}
        self.assertEqual(tags.get("timecode"), "01:00:00:00")
        self.assertIn("operational_pattern_ul", tags)
        qc = delivery["qc"]
        self.assertTrue(qc["standard"]["pass"], qc["standard"])
        self.assertTrue(qc["video_levels"]["legal"],
                        qc["video_levels"])
        self.assertTrue(qc["legal_color"]["legal"],
                        qc["legal_color"])
        # Coupure source 0,8-1,1 s retrouvée (1158).
        self.assertGreaterEqual(qc["audio_dropouts"]["dropout_count"],
                                1, qc["audio_dropouts"])

    def test_1148_1166_hdr_pq_hdr10_mesure(self):
        result = self.render({
            "project_id": "yc_demo",
            "preset_id": "yourcut-master-prores",
            "expected_revision": 3,
            "delivery": {"kind": "hdr", "transfer": "pq",
                         "standard_id": "streaming_-14",
                         "hdr10": {"measure": True,
                                   "mastering_max_nits": 1000,
                                   "mastering_min_nits": 0.0001}}},
            "wave24-hdr")
        delivery = result["delivery"]
        self.assertFalse(delivery["source_is_hdr"])
        measured = delivery["hdr10_measured_first_pass"]
        self.assertGreater(measured["max_cll"], 0)
        self.assertLessEqual(measured["max_fall"],
                             measured["max_cll"])
        path = (self.bundle / "exports"
                / f"{result['artifact']['render_id']}.mp4")
        data = probe(path)
        video = next(s for s in data["streams"]
                     if s["codec_type"] == "video")
        self.assertEqual(video["codec_name"], "hevc")
        self.assertEqual(video["profile"], "Main 10")
        self.assertEqual(video["pix_fmt"], "yuv420p10le")
        self.assertEqual(video["color_primaries"], "bt2020")
        self.assertEqual(video["color_transfer"], "smpte2084")
        hdr10 = delivery["qc"]["hdr10"]
        self.assertTrue(hdr10["present"], hdr10)
        # Valeurs embarquées = valeurs mesurées 1re passe (1166).
        self.assertEqual(hdr10["content_light_level"]["max_cll"],
                         measured["max_cll"])
        self.assertEqual(hdr10["content_light_level"]["max_fall"],
                         measured["max_fall"])
        self.assertEqual(
            hdr10["mastering_display"]["max_luminance_nits"], 1000.0)
        # Remesure du fichier livré proche de l'embarqué.
        self.assertAlmostEqual(hdr10["measured"]["max_cll"],
                               measured["max_cll"],
                               delta=max(10, measured["max_cll"] // 5))

    def test_1149_sdr_tonemap_et_refus_sans(self):
        # Sans tone_map : refus avant approbation? Le refus source
        # HDR est dans le job (état bundle) : job failed, pas
        # d'artefact.
        payload, is_error = self.call("yourcut.render_create", {
            "project_id": "yc_hdr",
            "preset_id": "yourcut-master-prores",
            "expected_revision": 1, "include_before_after": False,
            "idempotency_key": "wave24-sdr-refus",
            "delivery": {"kind": "sdr"}})
        self.assertTrue(is_error, payload)
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(req)[
            "action_hash"])
        payload, is_error = self.call("yourcut.render_create", {
            "project_id": "yc_hdr",
            "preset_id": "yourcut-master-prores",
            "expected_revision": 1, "include_before_after": False,
            "idempotency_key": "wave24-sdr-refus",
            "delivery": {"kind": "sdr"},
            "approval_request_id": req})
        self.assertFalse(is_error, payload)
        deadline = time.time() + 120
        while time.time() < deadline:
            status, _ = self.call("yourcut.job_status",
                                  {"job_id": payload["job_id"]})
            if status["status"] in ("succeeded", "failed"):
                break
            time.sleep(0.1)
        self.assertEqual(status["status"], "failed", status)
        self.assertIn("tone_map", status["error"]["message"])

        result = self.render({
            "project_id": "yc_hdr",
            "preset_id": "yourcut-master-prores",
            "expected_revision": 1,
            "delivery": {"kind": "sdr", "tone_map": True,
                         "standard_id": "ebu_r128"}},
            "wave24-sdr")
        self.assertTrue(result["delivery"]["source_is_hdr"])
        path = (self.hdr_bundle / "exports"
                / f"{result['artifact']['render_id']}.mov")
        data = probe(path)
        video = next(s for s in data["streams"]
                     if s["codec_type"] == "video")
        self.assertEqual(video["codec_name"], "prores")
        self.assertEqual(video["pix_fmt"], "yuv422p10le")
        self.assertEqual(video["color_primaries"], "bt709")
        self.assertEqual(video["color_transfer"], "bt709")
        self.assertEqual(video["color_range"], "tv")

    def test_1150_international_locales(self):
        result = self.render({
            "project_id": "yc_demo", "preset_id": "yourcut-shorts",
            "width": 360, "height": 640, "expected_revision": 3,
            "delivery": {"kind": "international", "locales": [
                {"locale": "en",
                 "captions_asset_id": "asset_en_srt",
                 "dub_asset_id": "asset_dub_en",
                 "me_stem_asset_id": "asset_me"},
                {"locale": "fr",
                 "captions_asset_id": "asset_en_srt"}]}},
            "wave24-intl")
        versions = {v["locale"]: v
                    for v in result["delivery"]["versions"]}
        self.assertEqual(set(versions), {"en", "fr"})
        render_id = result["artifact"]["render_id"]
        exports = self.bundle / "exports"
        srt = exports / f"{render_id}_en.srt"
        self.assertTrue(srt.is_file())
        self.assertEqual(versions["en"]["captions"]["cue_count"], 2)
        self.assertEqual("sha256:" + sha(srt),
                         versions["en"]["captions"]["sha256"])
        dub = exports / f"{render_id}_en.mp4"
        self.assertTrue(dub.is_file())
        data = probe(dub)
        self.assertTrue(any(s["codec_type"] == "audio"
                            for s in data["streams"]))
        me = exports / f"{render_id}_en_me.wav"
        self.assertTrue(me.is_file())
        manifest = json.loads(
            (exports / f"{render_id}_international.json")
            .read_text(encoding="utf-8"))
        self.assertEqual(manifest["feature_id"], 1150)
        self.assertEqual(len(manifest["versions"]), 2)
        # Doublage sans M&E refusé avant approbation.
        payload, is_error = self.call("yourcut.render_create", {
            "project_id": "yc_demo", "preset_id": "yourcut-shorts",
            "expected_revision": 3, "idempotency_key": "wave24-bad",
            "delivery": {"kind": "international", "locales": [
                {"locale": "de",
                 "dub_asset_id": "asset_dub_en"}]}})
        self.assertTrue(is_error, payload)
        self.assertIn("M&E", json.dumps(payload, ensure_ascii=False))

    def test_1152_1158_1160_qa_file_et_color_scope(self):
        # Fichier pleine plage blanc : niveaux illégaux broadcast.
        illegal = self.root / "illegal.mp4"
        run("-f", "lavfi", "-i",
            "color=c=white:size=320x180:rate=25:duration=1",
            "-f", "lavfi", "-i",
            "sine=frequency=440:sample_rate=48000:duration=1",
            "-af", "volume=0:enable='between(t,0.4,0.7)'",
            "-c:v", "libx264", "-pix_fmt", "yuvj420p",
            "-color_range", "pc", "-c:a", "aac",
            "-shortest", str(illegal))
        report, err = self.call("yourcut.qa_file_check", {
            "file": "illegal.mp4", "preset_id": "podcast-audio",
            "standard_id": "ebu_r128",
            "check_video_levels": True, "check_legal_color": True,
            "check_audio_dropouts": True, "check_hdr10": True})
        self.assertFalse(err, report)
        qc = report["delivery_qc"]
        self.assertFalse(qc["video_levels"]["legal"],
                         qc["video_levels"])
        self.assertFalse(qc["legal_color"]["legal"],
                         qc["legal_color"])
        self.assertGreaterEqual(qc["audio_dropouts"]["dropout_count"],
                                1, qc["audio_dropouts"])
        self.assertFalse(qc["hdr10"]["present"], qc["hdr10"])
        self.assertIn("pass", qc["standard"])
        # Scope couleur + plage légale sur l'asset gris limité.
        scope, err = self.call("yourcut.color_scope_list", {
            "project_id": "yc_demo", "asset_id": "asset_1",
            "at_ms": 0, "include_legal_range": True})
        self.assertFalse(err, scope)
        self.assertEqual(scope["legal_range"]["feature_id"], 1160)
        self.assertTrue(scope["legal_range"]["legal"],
                        scope["legal_range"])


if __name__ == "__main__":
    unittest.main()
