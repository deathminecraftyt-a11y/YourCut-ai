"""Lot26 QC/droits/intégrations (2026-12-27) — appel MCP réel local.

IDs 1241 sous-titres hors écran, 1255 comparaison référence,
1256 QC avant export, 1258 validation humaine, 1285 licences,
1286 droits, 1287 autorisations publication, 1294 Audition,
1296 Fusion, 1297 Fairlight, 1304 voix, 1305 transcription,
1310 publication, 1312 collaboration, 1321/1322 Lottie.
Aucun nouvel outil : extensions de qa_check, lut_diff_get,
collab_review_*, asset_proof_get, export_interchange,
integration_account_list, asset_deposit_list, lottie_*.
Aucun envoi externe/compte. Limites : bbox sous-titres estimée
(pas d'OCR), handoffs = manifeste local (stems non générés,
ouverture cible non prouvée), fournisseurs externes non branchés
dits tels quels, Lottie import/export moteur seulement si
effectcraft-cli présent (sinon refus typé prouvé).
"""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.asset_import import deposit
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
LOTTIE = {
    "v": "5.7.4", "fr": 30, "ip": 0, "op": 30, "w": 200, "h": 200,
    "nm": "lot26", "ddd": 0, "assets": [],
    "layers": [{"ddd": 0, "ind": 1, "ty": 4, "nm": "ball", "sr": 1,
                "ks": {"o": {"a": 0, "k": 100}, "r": {"a": 0, "k": 0},
                       "p": {"a": 0, "k": [100, 100, 0]},
                       "a": {"a": 0, "k": [0, 0, 0]},
                       "s": {"a": 0, "k": [100, 100, 100]}},
                "ao": 0, "shapes": [], "ip": 0, "op": 30, "st": 0,
                "bm": 0}]}


def cube(delta):
    lines = ['TITLE "lot26"', "LUT_3D_SIZE 2",
             "DOMAIN_MIN 0 0 0", "DOMAIN_MAX 1 1 1"]
    for r in (0.0, 1.0):
        for g in (0.0, 1.0):
            for b in (0.0, 1.0):
                lines.append(f"{min(1, r + delta)} {g} {b}")
    return ("\n".join(lines) + "\n").encode()


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip1.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         "testsrc2=size=180x320:rate=30:duration=1",
         "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=1",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(src)], check=True, capture_output=True)
    files = {"media/clip1.mp4": None,
             "media/lut_a.cube": cube(0.0),
             "media/lut_b.cube": cube(0.01),
             "media/music.mp3": b"fake-music-bytes",
             "media/clean.mp3": b"clean-music-bytes"}
    for rel, data in files.items():
        if data is not None:
            (bundle / rel).write_bytes(data)

    def asset(aid, kind, rel, **extra):
        return {"id": aid, "kind": kind, "created_month": "2026-12",
                "sha256": hashlib.sha256(
                    (bundle / rel).read_bytes()).hexdigest(),
                "paths": [rel], **extra}

    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo lot26", "revision": 3,
        "parent_revision_hash": "sha256:" + "0" * 64,
        "generator": "test",
        "settings": {"width": 1080, "height": 1920,
                     "fps": {"num": 30, "den": 1},
                     "color": {"working": "rec709", "output": "rec709"},
                     "language": "fr",
                     "export_preset": "yourcut-shorts"},
        "documents": [],
        "assets": [
            asset("asset_1", "video", "media/clip1.mp4",
                  rights={"source": "Moi", "licence": "CC0"}),
            asset("lut_a", "lut", "media/lut_a.cube"),
            asset("lut_b", "lut", "media/lut_b.cube"),
            asset("music_nc", "audio", "media/music.mp3",
                  rights={"source": "StockX",
                          "source_url": "https://example.com/m",
                          "author": "Auteur",
                          "licence": "CC BY-NC 4.0",
                          "credit": "Auteur — CC BY-NC",
                          "attribution_required": True,
                          "retrieved_at": "2026-01-01"},
                  licence_policy={
                      "expires_at": "2026-06-01",
                      "territories": ["FR"],
                      "commercial_allowed": False,
                      "purposes": ["internal"],
                      "languages": ["en"]}),
            asset("music_clean", "audio", "media/clean.mp3",
                  rights={"source": "StockY",
                          "source_url": "https://example.com/c",
                          "author": "Autrice", "licence": "CC0",
                          "retrieved_at": "2026-01-01"},
                  licence_policy={
                      "expires_at": "2030-01-01",
                      "territories": ["worldwide"],
                      "commercial_allowed": True,
                      "purposes": ["publication", "export"],
                      "languages": ["fr", "en"]}),
        ],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [
                           {"id": "clip_1", "track": "V1",
                            "asset": "asset_1", "start_ticks": 0,
                            "source_in_ticks": 0,
                            "duration_ticks": TICKS, "speed": 1,
                            "effects": [], "gain_db": 0},
                           {"id": "clip_2", "track": "A1",
                            "asset": "music_clean", "start_ticks": 0,
                            "source_in_ticks": 0,
                            "duration_ticks": TICKS, "speed": 1,
                            "effects": [], "gain_db": -3}]}],
        "effects": [],
        "captions": [{"id": "cap_1", "language": "fr", "cues": [
            {"id": "cue_ok", "start_ticks": int(0.1 * TICKS),
             "end_ticks": int(0.4 * TICKS), "text": "Bonjour",
             "style": {"style_preset": "shorts-quantum"}},
            {"id": "cue_long", "start_ticks": int(0.5 * TICKS),
             "end_ticks": int(0.9 * TICKS),
             "text": "x" * 120,
             "style": {"font_size_px": 100}}]}],
        "ai_generations": [],
        "history": {"head": None,
                    "journal_path": "history/journal.jsonl"},
        "extensions": {},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return bundle


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe requis")
class LotWave26Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.bundle = make_bundle(self.root)
        env = {k: v for k, v in os.environ.items()
               if k not in ("YOURCUT_KOKORO_MODEL_DIR",
                            "YOURCUT_CAPTIONS_MODEL_DIR",
                            "YOURCUT_EFFECTCRAFT_CLI")}
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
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
        inbox.approve(req, expected_hash=inbox.pending(req)["action_hash"])
        done, is_err = self.call(name, {**args,
                                        "approval_request_id": req})
        self.assertFalse(is_err, f"{name}: {done}")
        return done

    def test_qc_droits_integrations_lottie(self):
        listed = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                                  "method": "tools/list", "params": {}})
        names = {t["name"] for t in listed["result"]["tools"]}
        for tool in ("yourcut.qa_check", "yourcut.lut_diff_get",
                     "yourcut.asset_proof_get",
                     "yourcut.export_interchange",
                     "yourcut.integration_account_list",
                     "yourcut.collab_review_create",
                     "yourcut.lottie_import", "yourcut.lottie_export"):
            self.assertIn(tool, names)

        # 1241 + 1256 + 1258 (porte) : cue longue hors écran.
        qa, err = self.call("yourcut.qa_check", {
            "project_id": "yc_demo", "subtitle_offscreen": True,
            "safe_zone_profile": "shorts", "export_gate": True})
        self.assertFalse(err, qa)
        off = qa["subtitle_offscreen"]
        self.assertEqual(off["total"], 2, off)
        self.assertEqual(off["offscreen_count"], 1, off)
        by_id = {c["cue_id"]: c for c in off["cues"]}
        self.assertTrue(by_id["cue_ok"]["safe_zone"], by_id)
        self.assertTrue(by_id["cue_long"]["offscreen"], by_id)
        gate = qa["export_gate"]
        self.assertFalse(gate["allowed"], gate)
        self.assertTrue(gate["human_validation_required"], gate)
        self.assertIn("subtitle_offscreen",
                      [b["code"] for b in gate["blockers"]])

        # 1255 : comparaison référence (hash + tolérance).
        ref_sha = hashlib.sha256(cube(0.01)).hexdigest()
        diff, err = self.call("yourcut.lut_diff_get", {
            "project_id": "yc_demo", "asset_id_a": "lut_a",
            "asset_id_b": "lut_b", "reference_sha256": ref_sha,
            "max_mean_delta": 0.05})
        self.assertFalse(err, diff)
        self.assertEqual(diff["reference"]["verdict"], "pass", diff)
        self.assertTrue(diff["reference"]["hash_match"], diff)
        bad, err = self.call("yourcut.lut_diff_get", {
            "project_id": "yc_demo", "asset_id_a": "lut_a",
            "asset_id_b": "lut_b", "reference_sha256": "0" * 64})
        self.assertFalse(err, bad)
        self.assertEqual(bad["reference"]["verdict"], "fail", bad)

        # 1258 : correction importante, rien appliqué avant décision.
        review = self.write("yourcut.collab_review_create", {
            "author_id": "omni", "title": "Corriger cue_long",
            "kind": "qa_correction", "severity": "major",
            "correction": "Raccourcir le sous-titre cue_long"},
            "w26-review")
        self.assertEqual(review["status"], "pending", review)
        self.assertTrue(review["human_validation_required"], review)
        self.assertFalse(review["applied"], review)
        decided = self.write("yourcut.collab_review_decide", {
            "review_id": review["review_id"], "decider_id": "mahmoudi",
            "decision": "approve"}, "w26-decide")
        self.assertEqual(decided["status"], "decided", decided)

        # 1285/1286/1287 : droits bloquants puis asset propre autorisé.
        proof, err = self.call("yourcut.asset_proof_get", {
            "project_id": "yc_demo",
            "rights_check": {"purpose": "publication",
                             "commercial": True, "territory": "BE",
                             "language": "fr",
                             "at_date": "2026-12-27"}})
        self.assertFalse(err, proof)
        codes = {b["code"] for b in proof["usage_rights"]["blockers"]}
        self.assertTrue({"licence_expired", "territory_not_allowed",
                         "commercial_not_allowed",
                         "purpose_not_allowed",
                         "language_not_allowed"} <= codes, proof)
        self.assertFalse(
            proof["publication_authorization"]["authorized"], proof)
        self.assertTrue(proof["licence_registry"], proof)
        clean, err = self.call("yourcut.asset_proof_get", {
            "project_id": "yc_demo", "asset_id": "music_clean",
            "rights_check": {"purpose": "publication",
                             "commercial": True, "territory": "BE",
                             "language": "fr",
                             "at_date": "2026-12-27"}})
        self.assertFalse(err, clean)
        self.assertTrue(
            clean["publication_authorization"]["authorized"], clean)

        # 1294/1296/1297 : handoffs locaux + incompatibilité refusée.
        for target, fmt in (("audition", "edl"), ("fusion", "otio"),
                            ("fairlight", "edl")):
            out = self.write("yourcut.export_interchange", {
                "format": fmt, "handoff_target": target},
                f"w26-{target}")
            hand = out["handoff"]
            self.assertEqual(hand["target"], target, out)
            self.assertFalse(hand["stems_generated"], hand)
            self.assertTrue(hand["tracks"], hand)
            manifest = (self.bundle / "exports"
                        / f"{hand['handoff_id']}.json")
            self.assertTrue(manifest.is_file(), hand)
            self.assertEqual(
                hashlib.sha256(manifest.read_bytes()).hexdigest(),
                hand["sha256"].removeprefix("sha256:"))
        refused, err = self.call("yourcut.export_interchange", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "w26-bad", "format": "edl",
            "handoff_target": "fusion"})
        self.assertTrue(err, refused)
        self.assertIn("incompatible", json.dumps(refused))

        # 1304/1305/1310/1312 : fournisseurs, état local honnête.
        for family in ("voice", "transcription", "publication",
                       "collaboration"):
            out, err = self.call("yourcut.integration_account_list",
                                 {"provider_check": family})
            self.assertFalse(err, out)
            check = out["provider_check"]
            self.assertEqual(check["family"], family, check)
            self.assertFalse(check["external_provider_connected"],
                             check)
            self.assertFalse(check["external_call_made"], check)

        # 1321/1322 : dépôt + préflight métadonnées ; moteur absent
        # = refus typé sans approbation, présent = roundtrip réel.
        source = Path(self.tmp.name) / "anim.json"
        source.write_text(json.dumps(LOTTIE), encoding="utf-8")
        dep = deposit(self.root, "yc_demo", source, kind="lottie")
        deposits, err = self.call("yourcut.asset_deposit_list",
                                  {"project_id": "yc_demo"})
        self.assertFalse(err, deposits)
        entry = next(a for a in deposits["assets"]
                     if a["asset_id"] == dep["asset_id"])
        self.assertEqual(entry["lottie_metadata"]["layers"], 1, entry)
        self.assertEqual(entry["lottie_metadata"]["duration_s"], 1.0,
                         entry)
        engine = shutil.which("effectcraft-cli")
        if engine is None:
            for name, args in (
                    ("yourcut.lottie_import",
                     {"asset_id": dep["asset_id"],
                      "sha256": dep["sha256"]}),
                    ("yourcut.lottie_export", {"format": "json"})):
                out, err = self.call(name, {
                    "project_id": "yc_demo", "expected_revision": 3,
                    "idempotency_key": f"w26-{name}", **args})
                self.assertTrue(err, out)
                self.assertEqual(out["error"]["code"],
                                 "write_not_available", out)
        else:
            imported = self.write("yourcut.lottie_import", {
                "asset_id": dep["asset_id"], "sha256": dep["sha256"]},
                "w26-lottie-import")
            self.assertEqual(imported["metadata"]["layers"], 1,
                             imported)
            for fmt in ("json", "lottie"):
                exported = self.write("yourcut.lottie_export", {
                    "comp_id": imported["comp_id"], "format": fmt},
                    f"w26-lottie-export-{fmt}")
                self.assertEqual(exported["format"], fmt, exported)
                if fmt == "json":
                    self.assertEqual(
                        exported["metadata"]["layers"], 1, exported)


if __name__ == "__main__":
    unittest.main()
