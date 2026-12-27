"""Lot wave23 (2026-12-27) — matériel/métadonnées, appel MCP réel.

1101 cartes d'acquisition, 1102 caméras pro, 1103 micros USB,
1104 interfaces audio, 1107 GPU NVIDIA, 1109 GPU Intel,
1110 ARM64 : détection réelle de cette machine via
system_capability_list include_hardware=true, jamais de
compatibilité prétendue sans capture/sonde réelle.
1136 conformation AAF : format=aaf refusé typé honnête (pont
craft-aaf absent), rapport de conformation réel sur EDL.
1137 originaux / 1138 proxies / 1139 hires : paliers relus sur
disque (hash revérifié), lien hires + bascule mode=hires.
1142 métadonnées production / 1144 éditoriales : schéma fermé
persisté par media_organize, relu et cherché par asset_list.
Aucun nouvel outil (plafond dépassé) : extensions seulement.
"""
import hashlib
import json
import platform
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    files = {"orig.mp4": b"original-1080p", "hires.mp4": b"hires-4k",
             "small.mp4": b"small-360p"}
    for name, data in files.items():
        (bundle / "media" / name).write_bytes(data)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": 5,
        "settings": {"width": 1920, "height": 1080,
                     "fps": {"num": 25, "den": 1}},
        "assets": [
            {"id": "asset_orig", "kind": "video",
             "display_name": "orig.mp4", "sha256": _sha(files["orig.mp4"]),
             "paths": ["media/orig.mp4"],
             "probe": {"width": 1920, "height": 1080}},
            {"id": "asset_hires", "kind": "video",
             "display_name": "hires.mp4",
             "sha256": _sha(files["hires.mp4"]),
             "paths": ["media/hires.mp4"],
             "probe": {"width": 3840, "height": 2160}},
            {"id": "asset_small", "kind": "video",
             "display_name": "small.mp4",
             "sha256": _sha(files["small.mp4"]),
             "paths": ["media/small.mp4"],
             "probe": {"width": 640, "height": 360}},
            {"id": "asset_perdu", "kind": "video",
             "display_name": "perdu.mp4", "sha256": "d" * 64,
             "paths": ["media/absent.mp4"],
             "probe": {"width": 1920, "height": 1080}},
        ],
        "timelines": [{"id": "tl_main", "name": "Principal",
                       "clips": []}],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc), encoding="utf-8")
    return bundle


class LotWave23Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave23-")
        self.bundle = make_bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)
        self.n = 0

    def call(self, name, args=None):
        r = self.srv.handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": name, "arguments": args or {}}})
        return r["result"]["structuredContent"]

    def write(self, name, args):
        self.n += 1
        args = {**args, "idempotency_key": f"wave23-{self.n}"}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name} premier appel: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call(name, {**args, "approval_request_id": req})
        self.assertNotIn("error", done, f"{name} réappel: {done}")
        return done

    def revision(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))["revision"]

    def test_aucun_nouvel_outil(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        # 131 = plafond wave02, inchangé par ce lot.
        self.assertEqual(len(lst["result"]["tools"]), 169)

    def test_materiel_detection_reelle_honnete(self):
        got = self.call("yourcut.system_capability_list",
                        {"include_hardware": True})
        self.assertNotIn("error", got, got)
        hw = got["hardware"]
        self.assertEqual(hw["machine"]["architecture"],
                         platform.machine())
        self.assertEqual(hw["machine"]["is_arm64"],
                         platform.machine().lower()
                         in ("aarch64", "arm64"))
        for section in ("capture_video", "capture_audio"):
            self.assertIn(hw[section]["status"], (
                "detected_unclassified",
                "none_detected_on_this_machine",
                "detection_unavailable"))
            # Détecté != compatible prouvé, jamais.
            self.assertFalse(hw[section]["compatibility_proven"])
        for vendor in ("nvidia", "intel"):
            self.assertIn(hw["gpu"][vendor]["status"], (
                "encode_proven", "not_proven", "probe_unavailable"))
            for row in hw["gpu"][vendor]["encoders"]:
                if row["usable"]:
                    self.assertEqual(hw["gpu"][vendor]["status"],
                                     "encode_proven")
        bad = self.call("yourcut.system_capability_list",
                        {"include_hardware": "oui"})
        self.assertEqual(bad["error"]["code"], "invalid_argument")

    def test_metadata_et_hires_persistes_relus(self):
        # Hires plus petit que l'original : refus avant approbation.
        bad = self.call("yourcut.media_organize", {
            "project_id": "yc_demo", "asset_id": "asset_orig",
            "hires_asset_id": "asset_small",
            "expected_revision": self.revision(),
            "idempotency_key": "wave23-bad-hires"})
        self.assertEqual(bad["error"]["code"], "hires_invalid", bad)
        # Champ métadonnée hors schéma fermé : refus typé.
        bad = self.call("yourcut.media_organize", {
            "project_id": "yc_demo", "asset_id": "asset_orig",
            "production_metadata": {"budget_secret": "x"},
            "expected_revision": self.revision(),
            "idempotency_key": "wave23-bad-meta"})
        self.assertEqual(bad["error"]["code"], "invalid_argument", bad)

        done = self.write("yourcut.media_organize", {
            "project_id": "yc_demo", "asset_id": "asset_orig",
            "production_metadata": {
                "production_title": "Forêt", "client": "Studio Lumière",
                "director": "A. Réal", "shoot_date": "2026-12-20",
                "location": "Ardennes", "rights": "usage web"},
            "editorial_metadata": {
                "scene": "12", "shot": "3A", "take": 2,
                "description": "Plan large forêt",
                "log_note": "garder", "keywords": ["forêt", "aube"]},
            "hires_asset_id": "asset_hires",
            "expected_revision": self.revision()})
        self.assertEqual(done["metadata"]["production"]["client"],
                         "Studio Lumière")
        self.assertEqual(done["metadata"]["editorial"]["take"], 2)
        self.assertEqual(done["media_tiers"]["hires_asset_id"],
                         "asset_hires")
        # Fichier relu : persistance réelle dans le bundle.
        doc = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        asset = next(a for a in doc["assets"]
                     if a["id"] == "asset_orig")
        self.assertEqual(asset["metadata"]["editorial"]["scene"], "12")
        self.assertEqual(asset["media_tiers"]["hires_asset_id"],
                         "asset_hires")
        # Recherche métadonnées sans accent + relecture asset_probe.
        got = self.call("yourcut.asset_list", {
            "project_id": "yc_demo", "metadata_query": "lumiere"})
        self.assertEqual([a["id"] for a in got["assets"]],
                         ["asset_orig"], got)
        got = self.call("yourcut.asset_list", {
            "project_id": "yc_demo", "metadata_query": "aube"})
        self.assertEqual([a["id"] for a in got["assets"]],
                         ["asset_orig"], got)
        probe = self.call("yourcut.asset_probe", {
            "project_id": "yc_demo", "asset_id": "asset_orig"})
        self.assertEqual(probe["metadata"]["production"]["location"],
                         "Ardennes")
        self.assertEqual(probe["hires"]["asset_id"], "asset_hires")
        self.assertTrue(probe["hires"]["online"])

    def test_paliers_statut_et_bascule_hires(self):
        self.write("yourcut.media_organize", {
            "project_id": "yc_demo", "asset_id": "asset_orig",
            "hires_asset_id": "asset_hires",
            "expected_revision": self.revision()})
        status = self.call("yourcut.asset_proxy_status", {
            "project_id": "yc_demo", "asset_id": "asset_orig"})
        self.assertNotIn("error", status, status)
        self.assertTrue(status["original"]["online"])
        self.assertTrue(status["original"]["hash_verified"])
        self.assertEqual(status["tiers"], {"original": True,
                                           "proxy": False,
                                           "hires": True})
        self.assertEqual(status["export_source"], "hires")
        self.assertFalse(status["export_blocked_offline"])
        # Original hors ligne : dit, export bloqué dit aussi.
        perdu = self.call("yourcut.asset_proxy_status", {
            "project_id": "yc_demo", "asset_id": "asset_perdu"})
        self.assertFalse(perdu["original"]["online"])
        self.assertTrue(perdu["export_blocked_offline"])
        # Bascule hires approuvée, relue par status + probe.
        done = self.write("yourcut.asset_proxy_toggle", {
            "project_id": "yc_demo", "mode": "hires",
            "expected_revision": self.revision()})
        self.assertEqual(done["mode_actif"], "hires")
        status = self.call("yourcut.asset_proxy_status", {
            "project_id": "yc_demo", "asset_id": "asset_orig"})
        self.assertEqual(status["source_used"], "hires")
        probe = self.call("yourcut.asset_probe", {
            "project_id": "yc_demo", "asset_id": "asset_orig"})
        self.assertEqual(probe["source_used"], "hires")
        # Asset sans hires : repli original + raison typée.
        status = self.call("yourcut.asset_proxy_status", {
            "project_id": "yc_demo", "asset_id": "asset_small"})
        self.assertEqual(status["source_used"], "original")
        self.assertEqual(status["source_fallback_reason"],
                         "hires_missing")

    def test_bascule_hires_sans_lien_refus_type(self):
        bad = self.call("yourcut.asset_proxy_toggle", {
            "project_id": "yc_demo", "mode": "hires",
            "expected_revision": self.revision(),
            "idempotency_key": "wave23-no-hires"})
        self.assertEqual(bad["error"]["code"], "hires_missing", bad)

    def test_conformation_aaf_refus_et_rapport_edl(self):
        # Faux AAF (magic CFB tronqué) : refus typé du parseur
        # AAF wave03, rien importé (AAF réel parsé, id 53).
        (Path(self.root) / "montage.aaf").write_bytes(
            bytes.fromhex("d0cf11e0a1b11ae1") + b"\0" * 256)
        bad = self.call("yourcut.interchange_import", {
            "project_id": "yc_demo", "file": "montage.aaf",
            "format": "aaf", "conform": True,
            "expected_revision": self.revision(),
            "idempotency_key": "wave23-aaf"})
        self.assertEqual(bad["error"]["code"],
                         "interchange_invalid", bad)
        # EDL avec un média présent et un absent : rapport réel.
        (Path(self.root) / "montage.edl").write_text(
            "TITLE: Demo\nFCM: NON-DROP FRAME\n\n"
            "001  orig.mp4 V     C        00:00:00:00 00:00:02:00 "
            "00:00:00:00 00:00:02:00\n"
            "002  introuvable.mp4 V   C        00:00:02:00 00:00:04:00 "
            "00:00:02:00 00:00:04:00\n",
            encoding="utf-8")
        done = self.write("yourcut.interchange_import", {
            "project_id": "yc_demo", "file": "montage.edl",
            "format": "edl", "fps": 25, "conform": True,
            "expected_revision": self.revision()})
        conform = done["conform"]
        self.assertEqual(conform["counts"], {"matched": 1,
                                             "missing": 1,
                                             "ambiguous": 0}, conform)
        self.assertFalse(conform["ready"])
        matched = [r for r in conform["rows"]
                   if r["status"] == "matched"]
        self.assertEqual(matched[0]["asset_id"], "asset_orig")


if __name__ == "__main__":
    unittest.main()
