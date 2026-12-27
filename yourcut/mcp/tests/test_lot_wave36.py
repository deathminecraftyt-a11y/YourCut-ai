"""Lot36 export/publication locale (2026-12-27) — MCP réel local.

IDs 825 VFR, 846 médias consolidés, 848 profils personnalisés,
865 HDR export, 874 reprise rendu, 894 Instagram, 896 Facebook,
897 Facebook Reels, 898 X, 899 LinkedIn, 900 autres plateformes,
920 limites plateformes. Aucun nouvel outil : extensions de
asset_probe, export_interchange, preset_create/list,
render_create, job_status/cancel, publish_create.
AUCUNE publication externe : paquets locaux seulement
(published=false), pré-vol limites prudent (acceptation
plateforme non promise, doc officielle à revérifier avant envoi).
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000


def _ffmpeg(args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args],
                   check=True, capture_output=True)


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip1.mp4"
    # Source HDR10 réelle (HEVC Main10 BT.2020 PQ) 180x320, 4 s.
    _ffmpeg([
        "-f", "lavfi", "-i",
        "testsrc2=size=180x320:rate=30:duration=4",
        "-f", "lavfi", "-i",
        "sine=frequency=440:sample_rate=48000:duration=4",
        "-vf", "format=yuv420p10le",
        "-c:v", "libx265", "-preset", "veryfast",
        "-profile:v", "main10", "-pix_fmt", "yuv420p10le",
        "-x265-params",
        "hdr10=1:repeat-headers=1:colorprim=bt2020:"
        "transfer=smpte2084:colormatrix=bt2020nc:"
        "master-display=G(13250,34500)B(7500,3000)"
        "R(34000,16000)WP(15635,16450)L(10000000,50):"
        "max-cll=1000,400",
        "-color_primaries", "bt2020", "-color_trc", "smpte2084",
        "-colorspace", "bt2020nc", "-tag:v", "hvc1",
        "-c:a", "aac", "-shortest", str(src)])
    # Source VFR réelle : 1 s à 10 fps + 1 s à 30 fps, copie flux.
    parts = []
    for i, rate in enumerate((10, 30)):
        part = bundle / "media" / f"vfr{i}.mp4"
        _ffmpeg(["-f", "lavfi", "-i",
                 f"testsrc2=size=160x90:rate={rate}:duration=1",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", str(part)])
        parts.append(part)
    listing = bundle / "media" / "vfr-list.txt"
    listing.write_text("".join(f"file '{p}'\n" for p in parts),
                       encoding="utf-8")
    vfr = bundle / "media" / "vfr.mp4"
    _ffmpeg(["-f", "concat", "-safe", "0", "-i", str(listing),
             "-c", "copy", str(vfr)])
    for part in parts + [listing]:
        part.unlink()

    def asset(aid, rel):
        return {"id": aid, "kind": "video",
                "created_month": "2026-12",
                "sha256": hashlib.sha256(
                    (bundle / rel).read_bytes()).hexdigest(),
                "paths": [rel]}

    clips = []
    for i, src_in in enumerate((0.0, 0.5, 2.0, 2.5)):
        clips.append({
            "id": f"clip_{i + 1}", "track": "V1", "asset": "asset_1",
            "start_ticks": int(i * 0.5 * TICKS),
            "source_in_ticks": int(src_in * TICKS),
            "duration_ticks": int(0.5 * TICKS), "speed": 1,
            "effects": [], "gain_db": 0})
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo lot36", "revision": 3,
        "parent_revision_hash": "sha256:" + "0" * 64,
        "generator": "test",
        "settings": {"width": 180, "height": 320,
                     "fps": {"num": 30, "den": 1},
                     "color": {"working": "rec709",
                               "output": "rec709"},
                     "language": "fr",
                     "export_preset": "yourcut-reels"},
        "documents": [],
        "assets": [asset("asset_1", "media/clip1.mp4"),
                   asset("asset_vfr", "media/vfr.mp4")],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": clips}],
        "effects": [], "captions": [], "ai_generations": [],
        "history": {"head": None,
                    "journal_path": "history/journal.jsonl"},
        "extensions": {},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return bundle


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe requis")
class LotWave36Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.bundle = make_bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        r = self.srv.handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        return r["result"]["structuredContent"], r["result"]["isError"]

    def write(self, name, args, key):
        args = {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": key, **args}
        first, is_err = self.call(name, args)
        self.assertTrue(is_err, f"{name}: {first}")
        self.assertEqual(first["error"]["code"], "approval_required",
                         first)
        req = first["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req,
                      expected_hash=inbox.pending(req)["action_hash"])
        done, is_err = self.call(name, {**args,
                                        "approval_request_id": req})
        self.assertFalse(is_err, f"{name}: {done}")
        return done

    def wait_job(self, job_id, timeout=180):
        deadline = time.time() + timeout
        while time.time() < deadline:
            status, err = self.call("yourcut.job_status",
                                    {"job_id": job_id})
            self.assertFalse(err, status)
            if status["status"] in ("succeeded", "failed",
                                    "cancelled"):
                return status
            time.sleep(0.2)
        self.fail(f"job {job_id} non terminé")

    def render(self, args, key):
        started = self.write("yourcut.render_create", args, key)
        status = self.wait_job(started["job_id"])
        self.assertEqual(status["status"], "succeeded", status)
        return status["result"]

    def test_export_publication_locale(self):
        listed = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                                  "method": "tools/list",
                                  "params": {}})
        names = {t["name"] for t in listed["result"]["tools"]}
        # Aucun nouvel outil lot36 (plafond lot21 = 136).
        self.assertEqual(len(names), 169, sorted(names))
        for tool in ("yourcut.asset_probe",
                     "yourcut.export_interchange",
                     "yourcut.preset_create", "yourcut.preset_list",
                     "yourcut.render_create", "yourcut.job_status",
                     "yourcut.publish_create"):
            self.assertIn(tool, names)

        # 825 VFR mesuré sur deltas PTS ; CFR pour la source HDR.
        vfr, err = self.call("yourcut.asset_probe", {
            "project_id": "yc_demo", "asset_id": "asset_vfr"})
        self.assertFalse(err, vfr)
        self.assertEqual(vfr["frame_rate"]["verdict"], "vfr", vfr)
        self.assertGreater(
            len(vfr["frame_rate"]["pts_delta_s"]
                ["distinct_rounded_ms"]), 1, vfr)
        self.assertTrue(vfr["frame_rate"]["normalization_plan"]
                        ["needed"], vfr)
        cfr, err = self.call("yourcut.asset_probe", {
            "project_id": "yc_demo", "asset_id": "asset_1"})
        self.assertFalse(err, cfr)
        self.assertEqual(cfr["frame_rate"]["verdict"], "cfr", cfr)

        # 848 profil perso + 865 profil HDR ; combo HDR/h264 refusé
        # avant approbation.
        bad, err = self.call("yourcut.preset_create", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "w36-bad-hdr",
            "preset_id": "user-bad-hdr", "name": "Bad HDR",
            "base_preset_id": "yourcut-youtube-1080p",
            "video_codec": "h264", "hdr_mode": "hdr10"})
        self.assertTrue(err, bad)
        self.assertNotEqual(bad["error"]["code"],
                            "approval_required", bad)
        self.assertIn("hevc", bad["error"]["message"], bad)
        perso = self.write("yourcut.preset_create", {
            "preset_id": "user-perso", "name": "Perso carré",
            "base_preset_id": "yourcut-youtube-1080p",
            "width": 256, "height": 256,
            "video_bitrate_mbps": 2.0}, "w36-perso")
        self.assertEqual(perso["preset"]["id"], "user-perso", perso)
        hdr_preset = self.write("yourcut.preset_create", {
            "preset_id": "user-hdr10", "name": "HDR10 perso",
            "base_preset_id": "yourcut-youtube-1080p",
            "container": "mp4", "video_codec": "hevc",
            "audio_codec": "aac", "width": 320, "height": 180,
            "video_bitrate_mbps": 4.0, "hdr_mode": "hdr10",
            "max_cll_nits": 1000, "max_fall_nits": 400},
            "w36-hdr-preset")
        self.assertEqual(hdr_preset["preset"]["hdr_mode"], "hdr10",
                         hdr_preset)
        presets, err = self.call("yourcut.preset_list", {})
        self.assertFalse(err, presets)
        ids = {p["id"] for p in presets["presets"]}
        self.assertTrue({"user-perso", "user-hdr10"} <= ids, ids)

        # 865 rendu HDR réel depuis source HDR, QA tags relus.
        hdr = self.render({
            "preset_id": "user-hdr10",
            "include_before_after": False}, "w36-hdr-render")
        self.assertEqual(hdr["hdr"]["mode"], "hdr10", hdr["hdr"])
        self.assertEqual(hdr["qa"]["probe"]["pix_fmt"],
                         "yuv420p10le", hdr["qa"]["probe"])
        self.assertEqual(hdr["qa"]["probe"]["color_primaries"],
                         "bt2020", hdr["qa"]["probe"])
        self.assertEqual(hdr["qa"]["probe"]["color_transfer"],
                         "smpte2084", hdr["qa"]["probe"])
        self.assertIn("hdr", [c["code"] for c in hdr["qa"]["checks"]
                              if c["severity"] == "ok"], hdr["qa"])
        hdr_file = (self.bundle / "exports"
                    / f"{hdr['artifact']['artifact_id']}.mp4")
        self.assertTrue(hdr_file.is_file() and hdr_file.stat().st_size)

        # 848 rendu avec le profil perso.
        square = self.render({
            "preset_id": "user-perso",
            "include_before_after": False}, "w36-square-render")
        self.assertEqual(
            (square["artifact"]["width"],
             square["artifact"]["height"]), (256, 256), square)
        square_id = square["artifact"]["artifact_id"]

        # 874 reprise : checkpoint forcé, annulation après au moins
        # un segment checkpointé, relance mêmes params réutilise.
        params = {"preset_id": "yourcut-reels", "width": 180,
                  "height": 320, "include_before_after": False,
                  "checkpoint_segments": True}
        started = self.write("yourcut.render_create", params,
                             "w36-resume-1")
        checkpoint_root = self.bundle / "exports" / ".checkpoints"
        deadline = time.time() + 120
        segment_seen = False
        while time.time() < deadline:
            if checkpoint_root.is_dir() and any(
                    checkpoint_root.rglob("seg-*.mp4")):
                segment_seen = True
                break
            status, _ = self.call("yourcut.job_status",
                                  {"job_id": started["job_id"]})
            if status["status"] in ("succeeded", "failed",
                                    "cancelled"):
                break
            time.sleep(0.1)
        self.assertTrue(segment_seen,
                        "aucun segment checkpointé avant annulation")
        cancelled, err = self.call("yourcut.job_cancel",
                                   {"job_id": started["job_id"]})
        self.assertFalse(err, cancelled)
        status = self.wait_job(started["job_id"])
        self.assertIn(status["status"], ("cancelled", "failed"),
                      status)
        self.assertTrue(status["resume"]["available"], status)
        resumed = self.render(params, "w36-resume-2")
        self.assertGreaterEqual(
            resumed["resume"]["segments_reused_from_checkpoint"], 1,
            resumed["resume"])
        self.assertEqual(resumed["resume"]["segments_total"], 4,
                         resumed["resume"])
        vertical_id = resumed["artifact"]["artifact_id"]

        # 846 consolidation : ranges+handles fusionnés, relink.
        exported = self.write("yourcut.export_interchange", {
            "format": "otio", "consolidate_media": True,
            "handle_ms": 250}, "w36-consolidate")
        cons = exported["consolidated"]
        self.assertTrue(cons["reimportable"], cons)
        self.assertEqual(cons["asset_count"], 2, cons)
        self.assertIn("asset_vfr",
                      cons["excluded_unused_asset_ids"], cons)
        package = (self.bundle / "exports"
                   / f"{cons['package_id']}.zip")
        self.assertTrue(package.is_file(), package)
        with zipfile.ZipFile(package) as archive:
            names_in_zip = set(archive.namelist())
            self.assertIn("yourcut.json", names_in_zip)
            self.assertIn("consolidation-manifest.json",
                          names_in_zip)
            manifest = json.loads(archive.read(
                "consolidation-manifest.json"))
            relinked = json.loads(archive.read("yourcut.json"))
            for entry in manifest["assets"]:
                data = archive.read(entry["file"])
                self.assertEqual(
                    "sha256:" + hashlib.sha256(data).hexdigest(),
                    entry["sha256"], entry)
                self.assertGreater(entry["duration_s"], 1.0, entry)
        clips = relinked["timelines"][0]["clips"]
        self.assertTrue(all("__c" in c["asset"] for c in clips),
                        clips)
        self.assertEqual(
            {a["id"] for a in relinked["assets"]},
            {"asset_1__c0", "asset_1__c1"}, relinked["assets"])

        # 920 refus limites avant approbation (aucune troncature).
        for args, label in (
                ({"platform": "x", "artifact_id": square_id,
                  "title": "x" * 281}, "titre X"),
                ({"platform": "facebook_reels",
                  "artifact_id": square_id,
                  "title": "Reel carré"}, "ratio reels"),
                ({"platform": "instagram",
                  "artifact_id": square_id, "title": "Privé",
                  "visibility": "private"}, "visibilité insta")):
            refused, err = self.call("yourcut.publish_create", {
                "project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": f"w36-limit-{label}",
                "account_id": "compte-test", **args})
            self.assertTrue(err, refused)
            self.assertEqual(refused["error"]["code"],
                             "platform_limit_exceeded",
                             (label, refused))

        # 894/896/897/898/899/900 paquets locaux seulement.
        packages = [
            ("instagram", square_id, {}),
            ("instagram_reels", vertical_id, {}),
            ("facebook", square_id, {}),
            ("facebook_reels", vertical_id, {}),
            ("x", square_id, {}),
            ("linkedin", square_id, {"preset_id": "user-perso"}),
            ("vimeo", square_id, {}),
            ("twitch", square_id, {}),
            ("other", square_id, {}),
        ]
        for platform, artifact_id, extra in packages:
            pkg = self.write("yourcut.publish_create", {
                "platform": platform, "account_id": "compte-test",
                "artifact_id": artifact_id,
                "title": f"Vidéo {platform}",
                "description": "Paquet local lot36",
                "hashtags": ["yourcut"], **extra},
                f"w36-pkg-{platform}")
            self.assertEqual(pkg["status"], "package_prepared", pkg)
            self.assertFalse(pkg["published"], pkg)
            self.assertTrue(pkg["preflight"]["ok"], pkg["preflight"])
            self.assertEqual(pkg["metadata"]["platform"], platform,
                             pkg["metadata"])
            self.assertFalse(pkg["metadata"]["published"], pkg)
            pkg_file = (self.bundle / "exports"
                        / f"{pkg['artifact']['artifact_id']}.zip")
            self.assertTrue(pkg_file.is_file(), pkg_file)
            with zipfile.ZipFile(pkg_file) as archive:
                metadata = json.loads(
                    archive.read("metadata.json"))
                self.assertEqual(metadata["platform"], platform)
                self.assertTrue(metadata["preflight"]["ok"],
                                metadata["preflight"])
                self.assertTrue(any(
                    n.startswith("video.")
                    for n in archive.namelist()))


if __name__ == "__main__":
    unittest.main()
