"""Lot wave3-lot12 (2026-12-27) — IDs 929,930,931,932,937,938,
939,944,975,992 via outils existants du MCP Quantum unique
(0 nouvel outil, 167 inchangé), appels MCP réels + mesures.

- 929 suivi publications : publish_list analysis=tracking
  (état, prochaine action, âge, compteurs) sur le journal réel
  après publish_create approuvé (published=false honnête).
- 930 performances : publish_list analysis=performance +
  metrics_rows fournies (export autorisé de l'utilisateur) ;
  agrégats CTR/temps moyen mesurés, aucune API contactée,
  api_connected=false, lignes incohérentes refusées.
- 931 partage projet : share_link_create
  include_bundle_manifest=true : manifeste du bundle mesuré
  (fichiers, bytes, sha256), jeton hash seul, public_url=null,
  sent=false, quarantaine à l'import dite.
- 932 invitations : collab_member_update action=invite /
  invite_accept / invite_decline, jeton hash seul usage unique,
  expiration, rôle admin non invitable, aucun envoi (sent=false).
- 937/938/939 métiers : metier=monteur/coloriste/
  ingenieur_son + collab_permission_check metier_permission
  (timeline.edit/color.edit/audio.edit…), fail-closed croisé.
- 944 annotation image : comment_create annotation {x,y,w,h}
  normalisée sur clip, comment_list view=annotations, rectangle
  hors image refusé avant approbation.
- 975 encodage matériel : system_capability_list
  encode_encoder + encode_fallback=software : micro-encodage
  réel mesuré (fps, durée), hardware_used dit tel quel.
- 992 surveillance GPU : include_perf + perf_samples :
  série d'échantillons mesurée, null honnête sans GPU.

Limites : local à l'appareil, aucun compte plateforme, aucun
envoi, GPU/matériel non prouvés sur machine sans GPU,
non testé tablette/appareil réel.
"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

ART = "art_" + "a" * 24
THUMB = "art_" + "b" * 24


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "exports").mkdir(parents=True)
    (bundle / "media").mkdir()
    img = b"\x89PNG\r\n\x1a\n" + b"z" * 256
    (bundle / "media" / "asset_img.png").write_bytes(img)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave3 Lot12",
        "revision": 3,
        "settings": {"width": 160, "height": 160,
                     "fps": {"num": 10, "den": 1}},
        "assets": [{"id": "asset_img", "kind": "image",
                    "name": "photo",
                    "sha256": hashlib.sha256(img).hexdigest(),
                    "paths": ["media/asset_img.png"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "clips": [{"id": "clip_1", "track": "V1",
                                  "start_ticks": 0,
                                  "duration_ticks": 1000}]}],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    for aid, fmt, data in ((ART, "mp4", b"\x00" * 512),
                           (THUMB, "png", img)):
        (bundle / "exports" / f"{aid}.{fmt}").write_bytes(data)
        side = {"tool": "yourcut.render_create", "params": {},
                "artifact": {"artifact_id": aid, "kind": "render",
                             "format": fmt,
                             "sha256": "sha256:" + hashlib.sha256(
                                 data).hexdigest(),
                             "size_bytes": len(data)},
                "measurements": {}}
        (bundle / "exports" / f"{aid}.json").write_text(
            json.dumps(side), encoding="utf-8")
    return bundle


class Lot12Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        self.bundle = _bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize", "params": {
                             "protocolVersion": "2025-06-18"}})
        self.mid = 0
        self.n = 0

    def call(self, name, args):
        self.mid += 1
        r = self.srv.handle({"jsonrpc": "2.0", "id": self.mid,
                             "method": "tools/call", "params": {
                                 "name": name, "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def ok(self, name, args):
        payload, err = self.call(name, args)
        self.assertFalse(err, payload)
        return payload

    def write(self, name, args):
        self.n += 1
        args = {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": f"lot12-{self.n}", **args}
        payload, err = self.call(name, args)
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(Path(self.root))
        inbox.approve(req, expected_hash=inbox.pending(req)[
            "action_hash"])
        return self.ok(name, {**args, "approval_request_id": req})

    def test_929_930_suivi_et_performances(self):
        created = self.write("yourcut.publish_create", {
            "artifact_id": ART, "thumbnail_artifact_id": THUMB,
            "platform": "youtube", "account_id": "nlox",
            "title": "Suivi lot12", "description": "d",
            "hashtags": ["#yourcut"], "visibility": "private"})
        self.assertEqual(created["status"], "package_prepared")
        self.assertIs(created["published"], False)
        tracked = self.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "analysis": "tracking"})
        tr = tracked["tracking"]
        self.assertFalse(tr["network_used"], tr)
        self.assertEqual(tr["total"], 1, tr)
        self.assertEqual(tr["by_status"],
                         {"package_prepared": 1}, tr)
        item = tr["items"][0]
        self.assertEqual(item["status"], "package_prepared")
        self.assertIs(item["published"], False)
        self.assertIn("manuel", item["next_action_fr"])
        self.assertGreaterEqual(item["age_s"], 0)
        perf = self.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "analysis": "performance",
            "metrics_rows": [
                {"platform": "youtube", "views": 1000,
                 "clicks": 50, "watch_minutes": 2000},
                {"platform": "youtube", "views": 500,
                 "clicks": 10, "watch_minutes": 500},
                {"platform": "tiktok", "views": 0,
                 "clicks": 0, "watch_minutes": 0}]})
        p = perf["performance"]
        self.assertFalse(p["network_used"], p)
        self.assertFalse(p["api_connected"], p)
        self.assertEqual(p["source"],
                         "user_supplied_authorized_export", p)
        yt = p["by_platform"]["youtube"]
        self.assertEqual(yt["views"], 1500)
        self.assertAlmostEqual(yt["ctr"], 60 / 1500, places=5)
        self.assertAlmostEqual(yt["avg_watch_minutes"],
                               2500 / 1500, places=5)
        self.assertIsNone(p["by_platform"]["tiktok"]["ctr"])
        bad, err = self.call("yourcut.publish_list", {
            "project_id": "yc_demo", "analysis": "performance",
            "metrics_rows": [{"platform": "youtube",
                              "views": 10, "clicks": 99,
                              "watch_minutes": 1}]})
        self.assertTrue(err, bad)

    def test_931_partage_projet_manifeste_mesure(self):
        share = self.write("yourcut.share_link_create", {
            "role": "editor", "label": "partage lot12",
            "expires_in_days": 7,
            "include_bundle_manifest": True})
        self.assertIsNone(share["public_url"], share)
        self.assertIs(share["sent"], False, share)
        man = share["bundle_manifest"]
        self.assertTrue(man["quarantine_on_import"], man)
        self.assertGreaterEqual(man["file_count"], 3, man)
        self.assertGreater(man["total_bytes"], 0, man)
        self.assertRegex(man["manifest_sha256"],
                         r"^[0-9a-f]{64}$")
        self.assertRegex(man["project_sha256"],
                         r"^[0-9a-f]{64}$")
        # Mesure : le hash du projet correspond au disque.
        data = (self.bundle / "yourcut.json").read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         man["project_sha256"])
        listed = self.ok("yourcut.share_link_list",
                         {"project_id": "yc_demo"})
        self.assertEqual(listed["total"], 1)
        self.assertNotIn("token", listed["share_links"][0])
        self.assertNotIn("token_sha256",
                         listed["share_links"][0])
        check = self.ok("yourcut.collab_permission_check", {
            "project_id": "yc_demo", "member_id": "invite1",
            "permission": "edit",
            "share_token": share["token"]})
        self.assertTrue(check["share_link_allowed"], check)
        self.assertTrue(check["allowed"], check)

    def test_932_invitations_cycle_complet(self):
        inv = self.write("yourcut.collab_member_update", {
            "member_id": "ami1", "action": "invite",
            "role": "editor", "email": " Ami@Exemple.fr ",
            "expires_in_days": 7})
        self.assertEqual(inv["status"], "pending", inv)
        self.assertIs(inv["sent"], False, inv)
        self.assertEqual(inv["email"], "ami@exemple.fr", inv)
        token = inv["invite_token"]
        self.assertTrue(token)
        listed = self.ok("yourcut.collab_member_list", {
            "project_id": "yc_demo",
            "include_invitations": True})
        self.assertEqual(len(listed["invitations"]), 1)
        self.assertNotIn("token_sha256",
                         listed["invitations"][0])
        self.assertNotIn("ami1",
                         [m["member_id"]
                          for m in listed["members"]])
        # Mauvais jeton refusé, bon jeton accepté une seule fois.
        bad, err = self.call("yourcut.collab_member_update", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "lot12-bad-token",
            "member_id": "ami1", "action": "invite_accept",
            "invite_token": "faux"})
        self.assertTrue(err, bad)
        accepted = self.write("yourcut.collab_member_update", {
            "member_id": "ami1", "action": "invite_accept",
            "invite_token": token})
        self.assertEqual(accepted["status"], "accepted",
                         accepted)
        self.assertEqual(accepted["role"], "editor", accepted)
        replay, err = self.call("yourcut.collab_member_update", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "lot12-replay",
            "member_id": "ami1", "action": "invite_accept",
            "invite_token": token})
        self.assertTrue(err, replay)
        # Refus + admin non invitable.
        inv2 = self.write("yourcut.collab_member_update", {
            "member_id": "ami2", "action": "invite",
            "role": "viewer", "email": "ami2@exemple.fr"})
        declined = self.write("yourcut.collab_member_update", {
            "member_id": "ami2", "action": "invite_decline",
            "invite_token": inv2["invite_token"]})
        self.assertEqual(declined["status"], "declined",
                         declined)
        bad2, err = self.call("yourcut.collab_member_update", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "lot12-admin-invite",
            "member_id": "ami3", "action": "invite",
            "role": "admin", "email": "ami3@exemple.fr"})
        self.assertTrue(err, bad2)

    def test_937_938_939_metiers_fail_closed(self):
        for member, metier in (("mont1", "monteur"),
                               ("colo1", "coloriste"),
                               ("son1", "ingenieur_son")):
            self.write("yourcut.collab_member_update", {
                "member_id": member, "action": "upsert",
                "role": "editor", "metier": metier})
        cases = (("mont1", "timeline.edit", True),
                 ("mont1", "color.edit", False),
                 ("mont1", "audio.edit", False),
                 ("colo1", "color.edit", True),
                 ("colo1", "timeline.edit", False),
                 ("son1", "audio.edit", True),
                 ("son1", "color.edit", False),
                 ("mont1", "comment.create", True),
                 ("inconnu", "timeline.edit", False))
        for member, perm, attendu in cases:
            got = self.ok("yourcut.collab_permission_check", {
                "project_id": "yc_demo", "member_id": member,
                "permission": "read",
                "metier_permission": perm})
            self.assertEqual(got["metier_allowed"], attendu, got)
        listed = self.ok("yourcut.collab_member_list", {
            "project_id": "yc_demo",
            "include_permissions": True})
        by_id = {m["member_id"]: m for m in listed["members"]}
        self.assertEqual(by_id["mont1"]["metier"], "monteur")
        self.assertIn("timeline.edit",
                      by_id["mont1"]["metier_permissions"])
        self.assertNotIn("audio.edit",
                         by_id["mont1"]["metier_permissions"])

    def test_944_annotation_image(self):
        created = self.write("yourcut.comment_create", {
            "author_id": "colo1", "text": "Zone trop sombre",
            "target_type": "clip", "target_id": "clip_1",
            "at_ms": 500,
            "annotation": {"x": 0.1, "y": 0.2, "w": 0.3,
                           "h": 0.25}})
        ann = created["annotation"]
        self.assertAlmostEqual(ann["area_ratio"], 0.075)
        listed = self.ok("yourcut.comment_list", {
            "project_id": "yc_demo", "view": "annotations"})
        self.assertEqual(listed["total"], 1, listed)
        self.assertEqual(listed["items"][0]["text"],
                         "Zone trop sombre")
        self.assertEqual(
            listed["items"][0]["annotation"]["x"], 0.1)
        bad, err = self.call("yourcut.comment_create", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "lot12-bad-ann",
            "author_id": "colo1", "text": "Hors image",
            "target_type": "clip", "target_id": "clip_1",
            "annotation": {"x": 0.9, "y": 0.9, "w": 0.3,
                           "h": 0.3}})
        self.assertTrue(err, bad)
        self.assertNotEqual(
            bad["error"]["code"], "approval_required", bad)

    def test_975_992_encode_fallback_et_gpu(self):
        caps = self.ok("yourcut.system_capability_list", {
            "probe_hardware_encoders": True,
            "encode_encoder": "h264_nvenc",
            "encode_fallback": "software",
            "include_perf": True, "perf_samples": 3,
            "sample_ms": 50})
        enc = caps["encode_test"]
        self.assertEqual(enc["requested_encoder"],
                         "h264_nvenc", enc)
        self.assertIn(enc["encoder_used"],
                      ("h264_nvenc", "libx264"), enc)
        self.assertEqual(enc["hardware_used"],
                         enc["encoder_used"] == "h264_nvenc",
                         enc)
        self.assertTrue(enc["works"], enc)
        self.assertGreater(enc["frames"], 0, enc)
        self.assertGreater(enc["measured_fps"], 0, enc)
        self.assertGreaterEqual(enc["elapsed_s"], 0, enc)
        if not enc["hardware_used"]:
            self.assertEqual(enc["fallback_used"],
                             "software", enc)
        gpu = caps["perf"]["gpu"]
        series = caps["perf"]["gpu_series"]
        self.assertEqual(series["samples"], 3, series)
        self.assertEqual(len(series["utilization_percent"]), 3)
        if gpu["available"]:
            self.assertTrue(all(
                isinstance(v, (int, float))
                for v in series["utilization_percent"]), series)
            self.assertIsNotNone(series["avg_percent"])
        else:
            self.assertTrue(all(
                v is None
                for v in series["utilization_percent"]), series)
            self.assertIsNone(series["avg_percent"])
            self.assertIn("null", gpu["reason_fr"])


if __name__ == "__main__":
    unittest.main()
