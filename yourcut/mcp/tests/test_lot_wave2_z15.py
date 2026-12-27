"""Lot wave2-z15 (2026-12-27) : IDs 1057, 1162, 1163, 1164,
1167, 1293 — fallback local réel, sans secret/compte/matériel/
licence, 0 nouvel outil.

Appels MCP réels (McpServer.handle + approbation locale),
fichiers produits relus et mesurés (hash/taille/pixels/JSON) :
1057 auto-test TOTP RFC 6238 sur vecteurs publics de test
(aucun secret utilisateur généré/accepté/stocké, compte 2FA
inconnu sans compte), 1162/1163/1164 image clean-feed locale
PNG mesurée par cible (rien envoyé à un moniteur/SDI/HDMI),
1167 sidecar métadonnées HDR générique mesuré sur pixels
(pas un RPU Dolby Vision, encodage refusé sans licence),
1293 package pont After Effects local (manifeste + JSX
ExtendScript + SRT, pas un .aep, app Adobe jamais lancée).
"""
import hashlib
import json
import pathlib
import struct
import tempfile
import unittest
import zlib

from yourcut.core.bundle import create_bundle
from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.local_fallback_z06 import png_decode
from yourcut.mcp.server import McpServer

TICKS_MS = 254_016_000


def png_bytes(width, height, pixel):
    raw = b"".join(
        b"\x00" + b"".join(bytes(pixel(x, y)) for x in range(width))
        for y in range(height))

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)
                              & 0xFFFFFFFF))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height,
                                         8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


class LotWave2Z15Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.bundle = self.root / "demo.yourcut"
        doc = create_bundle(
            self.bundle, "Wave2Z15",
            settings={"width": 320, "height": 180,
                      "fps": {"num": 25, "den": 1}})
        self.pid, self.rev = doc["project_id"], doc["revision"]
        # Moitié gauche blanche, moitié droite noire : luminance
        # mesurable exactement (max=1, moyenne=0,5 en linéaire).
        img = png_bytes(64, 48, lambda x, y: (255, 255, 255)
                        if x < 32 else (0, 0, 0))
        (self.bundle / "media").mkdir(parents=True, exist_ok=True)
        (self.bundle / "media" / "img.png").write_bytes(img)
        doc["assets"] = [{
            "id": "asset_img", "kind": "image",
            "sha256": hashlib.sha256(img).hexdigest(),
            "paths": ["media/img.png"]}]
        doc["timelines"] = [{
            "id": "tl_main", "name": "Principale",
            "clips": [{
                "id": "clip_1", "track": "V1", "asset": "asset_img",
                "start_ticks": 0, "source_in_ticks": 0,
                "duration_ticks": 3000 * TICKS_MS}]}]
        doc["captions"] = [{
            "id": "cap_1", "start_ms": 0, "end_ms": 1500,
            "text": "Bonjour YourCut"}]
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        self.srv = McpServer(
            self.root, scopes=["quantum:yourcut:read",
                               "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self._n = 0

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return (r.get("result") or {}).get("structuredContent") or r

    def write(self, name, args):
        self._n += 1
        args = {**args, "project_id": self.pid,
                "expected_revision": self.rev,
                "idempotency_key": f"z15-{self._n}"}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done = self.call(name, {**args, "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        self.rev = done.get("revision") or done.get(
            "result_revision") or self.rev
        return done

    def organize(self, production):
        return self.write("yourcut.media_organize", {
            "asset_id": "asset_img", "production": production})

    # 1057 : 2FA locale, auto-test RFC, aucun secret utilisateur
    def test_1057_totp_autotest_sans_secret(self):
        out = self.call("yourcut.integration_account_list",
                        {"provider_check": "two_factor"})
        self.assertNotIn("error", out, out)
        check = out["provider_check"]
        self.assertEqual(check["matrix_id"], 1057)
        self.assertEqual(check["fallback"], "local")
        self.assertFalse(check["external_call_made"])
        self_test = check["totp_self_test"]
        self.assertTrue(self_test["test_vector_only"])
        self.assertEqual(self_test["vectors_checked"], 3)
        self.assertEqual(self_test["vectors_passed"], 3)
        self.assertFalse(self_test["secret_generated"])
        self.assertFalse(self_test["secret_accepted"])
        self.assertFalse(self_test["secret_stored"])
        account = check["account_two_factor"]
        self.assertFalse(account["connected"])
        self.assertEqual(account["status"], "inconnu_sans_compte")
        # Aucun secret ne peut être fourni à l'outil.
        refused = self.call("yourcut.integration_account_list", {
            "provider_check": "two_factor", "secret": "x"})
        self.assertIn("error", refused, refused)

    # 1162/1163/1164 : clean-feed fichier local mesuré par cible
    def test_1162_1163_1164_sortie_fichier_locale(self):
        targets = {"reference": 1162, "sdi": 1163, "hdmi": 1164}
        for target, matrix_id in targets.items():
            done = self.organize({"video_output": {
                "target": target, "fallback": "local",
                "width": 320, "height": 180, "fps": 25,
                "pattern": "color_bars"}})
            entry = done["production"]["video_outputs"][target]
            self.assertEqual(entry["matrix_id"], matrix_id)
            self.assertEqual(entry["fallback"], "local")
            self.assertFalse(entry["hardware_ready"])
            self.assertFalse(entry["sent_to_hardware"])
            self.assertTrue(entry["missing"])
            path = self.bundle / entry["file"]
            data = path.read_bytes()
            self.assertEqual(len(data), entry["size_bytes"])
            self.assertEqual(hashlib.sha256(data).hexdigest(),
                             entry["sha256"])
            width, height, pixels = png_decode(data)
            self.assertEqual((width, height), (320, 180))
            # Barre 1 (gris 75 %) puis barre rouge mesurées.
            self.assertEqual(tuple(pixels[0:3]), (191, 191, 191))
            red_x = int(320 * 5.5 / 7)
            dst = red_x * 3
            self.assertEqual(tuple(pixels[dst:dst + 3]),
                             (191, 0, 0))
        # Relecture mesurée sur disque via timeline_analyze.
        out = self.call("yourcut.timeline_analyze", {
            "project_id": self.pid,
            "production": {"view": "video_output"}})
        self.assertNotIn("error", out, out)
        outputs = out["production"]["video_outputs"]
        self.assertEqual(sorted(outputs),
                         ["hdmi", "reference", "sdi"])
        for entry in outputs.values():
            self.assertTrue(entry["verified_on_disk"], entry)
            self.assertEqual(entry["sha256_on_disk"],
                             entry["sha256"])

    def test_1162_sans_fallback_refuse_avant_approbation(self):
        self._n += 1
        out = self.call("yourcut.media_organize", {
            "project_id": self.pid, "asset_id": "asset_img",
            "expected_revision": self.rev,
            "idempotency_key": f"z15-{self._n}",
            "production": {"video_output": {
                "target": "sdi", "width": 320, "height": 180}}})
        err = out.get("error") or {}
        self.assertNotEqual(err.get("code"), "approval_required",
                            out)
        self.assertIn("fallback", json.dumps(out, ensure_ascii=False))

    # 1167 : sidecar HDR générique mesuré, pas de Dolby Vision
    def test_1167_sidecar_hdr_mesure_sans_licence(self):
        done = self.organize({"dolby_vision": {
            "fallback": "local", "asset_id": "asset_img",
            "mode": "metadata_sidecar", "profile": 8}})
        entry = done["production"]["dolby_vision"]
        self.assertEqual(entry["matrix_id"], 1167)
        self.assertFalse(entry["licensed"])
        self.assertFalse(entry["dolby_vision_rpu"])
        self.assertFalse(entry["encode_allowed"])
        measured = entry["measured"]
        self.assertEqual((measured["width"], measured["height"]),
                         (64, 48))
        self.assertAlmostEqual(measured["max_cll_nits_approx"],
                               1000.0, delta=1.0)
        self.assertAlmostEqual(measured["max_fall_nits_approx"],
                               500.0, delta=1.0)
        path = self.bundle / entry["sidecar_file"]
        data = path.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         entry["sha256"])
        sidecar = json.loads(data)
        self.assertEqual(sidecar["format"],
                         "yourcut.hdr-metadata-sidecar/1")
        self.assertFalse(sidecar["dolby_vision"])
        # Encodage Dolby Vision : refus licence avant approbation.
        self._n += 1
        out = self.call("yourcut.media_organize", {
            "project_id": self.pid, "asset_id": "asset_img",
            "expected_revision": self.rev,
            "idempotency_key": f"z15-{self._n}",
            "production": {"dolby_vision": {
                "fallback": "local", "asset_id": "asset_img",
                "mode": "encode", "profile": 8}}})
        err = out.get("error") or {}
        self.assertNotEqual(err.get("code"), "approval_required",
                            out)
        self.assertIn("licence",
                      json.dumps(out, ensure_ascii=False).lower())

    # 1293 : pont After Effects local, pas un .aep
    def test_1293_pont_after_effects_local(self):
        done = self.write("yourcut.export_interchange",
                          {"format": "after_effects"})
        bridge = done["after_effects"]
        self.assertEqual(bridge["matrix_id"], 1293)
        self.assertEqual(bridge["fallback"], "local")
        self.assertFalse(bridge["aep_file"])
        self.assertFalse(bridge["adobe_app_launched"])
        self.assertFalse(bridge["dynamic_link"])
        self.assertEqual(bridge["layers"], 1)
        package = self.bundle / "exports" / done["package_id"]
        files = {f["file"]: f for f in done["files"]}
        for name in ("manifest.json", "after-effects-bridge.jsx",
                     "captions.srt", "README.txt"):
            self.assertIn(name, files)
            data = (package / name).read_bytes()
            self.assertEqual(len(data), files[name]["size_bytes"])
            self.assertEqual(hashlib.sha256(data).hexdigest(),
                             files[name]["sha256"])
        jsx = (package / "after-effects-bridge.jsx").read_text(
            encoding="utf-8")
        start = jsx.index("/*YOURCUT_BRIDGE_JSON*/")
        end = jsx.index("/*END_YOURCUT_BRIDGE_JSON*/")
        payload = json.loads(jsx[start:end].split("=", 1)[1]
                             .strip().rstrip(";"))
        self.assertEqual(payload["compositions"][0]["layers"][0]
                         ["duration_s"], 3.0)
        self.assertIn("Bonjour YourCut", (package / "captions.srt")
                      .read_text(encoding="utf-8"))
        readme = (package / "README.txt").read_text(
            encoding="utf-8")
        self.assertIn("pas un fichier .aep", readme)

    def test_aucun_nouvel_outil(self):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                             "method": "tools/list", "params": {}})
        self.assertEqual(len(r["result"]["tools"]), 167)


if __name__ == "__main__":
    unittest.main()
