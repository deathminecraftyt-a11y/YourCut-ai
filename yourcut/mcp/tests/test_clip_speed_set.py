"""clip_speed_set branché (2026-12-22) : core + MCP local, bout en bout.

Opération core ``clip.set_speed`` (vitesse rationnelle exacte,
durée timeline inchangée, span source = durée × vitesse, sémantique
du rendu local) exposée comme outil canonique de plan
``yourcut.clip_speed_set`` : plan_preview → approbation CLI réelle →
apply → bundle réécrit → rejeu idempotent → undo. Refus : ratio hors
[1/8, 8], split à offset source non entier, appel sans plan, scope
lecture seule, exécution directe via les adaptateurs canoniques.

Lancer : python3 -m unittest yourcut.mcp.tests.test_clip_speed_set -v
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from yourcut.core.operations import (
    AtomicHistory, BatchFailed, Operation, OperationValidationError)
from yourcut.mcp.agent_loop import _merge_state_into_doc, derive_state
from yourcut.mcp.registry_tools import CanonicalToolError, CanonicalTools
from yourcut.mcp.server import McpServer
from yourcut.mcp.write_path import (
    _projection_hash, _projection_hash_matches, project_state_for_plan)

REPO = Path(__file__).resolve().parents[3]
TPM = 254_016_000  # ticks par milliseconde


def make_bundle(root, revision=3):
    bundle = Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": revision,
        "settings": {"width": 1080, "height": 1920},
        "documents": [], "assets": [],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [{
                           "id": "clip_1", "track": "V1",
                           "asset": "asset_1", "start_ticks": 0,
                           "duration_ticks": 4000 * TPM,
                           "source_in_ticks": 500 * TPM,
                           "speed": 1, "effects": []}]}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


class CoreSetSpeed(unittest.TestCase):
    def history(self):
        hist = AtomicHistory()
        hist.apply_batch("base", [Operation("clip.add", {
            "clip_id": "c1", "track_id": "V1", "asset_id": "a1",
            "start_ms": 0, "duration_ms": 4000, "source_in_ms": 500})])
        return hist

    def test_set_speed_reduit_et_duree_inchangee(self):
        hist = self.history()
        self.assertEqual(hist.state["clips"]["c1"]["speed"],
                         {"num": 1, "den": 1})
        # 6/4 approuvé = 3/2 appliqué (réduction avant hash de plan).
        op = Operation("clip.set_speed", {"clip_id": "c1",
                                          "speed_num": 6,
                                          "speed_den": 4})
        self.assertEqual(dict(op.params), {"clip_id": "c1",
                                           "speed_num": 3,
                                           "speed_den": 2})
        hist.apply_batch("vitesse", [op])
        clip = hist.state["clips"]["c1"]
        self.assertEqual(clip["speed"], {"num": 3, "den": 2})
        # Durée timeline inchangée ; span source = 4000 × 3/2 = 6000.
        self.assertEqual((clip["start_ms"], clip["duration_ms"],
                          clip["source_in_ms"]), (0, 4000, 500))
        hist.undo()
        self.assertEqual(hist.state["clips"]["c1"]["speed"],
                         {"num": 1, "den": 1})

    def test_ratio_hors_bornes_et_types_refuses(self):
        for params in ({"clip_id": "c1", "speed_num": 9,
                        "speed_den": 1},
                       {"clip_id": "c1", "speed_num": 1,
                        "speed_den": 9},
                       {"clip_id": "c1", "speed_num": 0,
                        "speed_den": 1},
                       {"clip_id": "c1", "speed_num": 1.5,
                        "speed_den": 1},
                       {"clip_id": "c1", "speed_num": True,
                        "speed_den": 1}):
            with self.subTest(params=params):
                with self.assertRaises(OperationValidationError):
                    Operation("clip.set_speed", params)
        # Bornes incluses, comme le rendu [0,125 ; 8].
        Operation("clip.set_speed", {"clip_id": "c1", "speed_num": 8,
                                     "speed_den": 1})
        Operation("clip.set_speed", {"clip_id": "c1", "speed_num": 1,
                                     "speed_den": 8})
        # clip.add : speed_num sans speed_den refusé.
        with self.assertRaises(OperationValidationError):
            Operation("clip.add", {
                "clip_id": "c2", "track_id": "V1", "asset_id": "a1",
                "start_ms": 0, "duration_ms": 1000, "speed_num": 2})

    def test_split_a_vitesse_offset_source_exact(self):
        hist = self.history()
        hist.apply_batch("vitesse", [Operation("clip.set_speed", {
            "clip_id": "c1", "speed_num": 3, "speed_den": 2})])
        hist.apply_batch("coupe", [Operation("clip.split", {
            "clip_id": "c1", "new_clip_id": "c2", "at_ms": 2000})])
        clips = hist.state["clips"]
        # 500 + 2000 × 3/2 = 3500 ; vitesse héritée des deux côtés.
        self.assertEqual(clips["c2"]["source_in_ms"], 3500)
        self.assertEqual(clips["c1"]["speed"], {"num": 3, "den": 2})
        self.assertEqual(clips["c2"]["speed"], {"num": 3, "den": 2})

    def test_split_offset_non_entier_refuse_sans_mutation(self):
        hist = self.history()
        hist.apply_batch("vitesse", [Operation("clip.set_speed", {
            "clip_id": "c1", "speed_num": 1, "speed_den": 2})])
        before = hist.state
        with self.assertRaises(BatchFailed):
            # 1 ms × 1/2 = 0,5 ms source : refus, jamais arrondi.
            hist.apply_batch("coupe", [Operation("clip.split", {
                "clip_id": "c1", "new_clip_id": "c2", "at_ms": 1})])
        self.assertEqual(hist.state, before)


class BundleBridgeSpeed(unittest.TestCase):
    def test_derive_merge_aller_retour(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_bundle(tmp)
            doc = json.loads((bundle / "yourcut.json").read_text(
                encoding="utf-8"))
            hist = AtomicHistory(derive_state(doc))
            hist.apply_batch("vitesse", [Operation("clip.set_speed", {
                "clip_id": "clip_1", "speed_num": 1, "speed_den": 2})])
            merged = _merge_state_into_doc(doc, hist.state, 4,
                                           "vitesse")
            clip = merged["timelines"][0]["clips"][0]
            self.assertEqual(clip["speed"], {"num": 1, "den": 2})
            self.assertEqual(clip["duration_ticks"], 4000 * TPM)
            self.assertEqual(derive_state(merged), hist.state)


class LegacyJournalHash(unittest.TestCase):
    def test_hash_sans_speed_accepte_speed_non_un_lie(self):
        state = {"clips": {"c1": {
            "track_id": "V1", "asset_id": "a1", "start_ms": 0,
            "duration_ms": 4000, "source_in_ms": 500,
            "speed": {"num": 1, "den": 1}, "gain_db": 0.0}},
            "captions": {}, "effects": {}}
        legacy = project_state_for_plan(state)
        for clip in legacy["clips"].values():
            clip.pop("speed")
        # Journal d'avant clip.set_speed : hash sans le champ.
        self.assertTrue(_projection_hash_matches(
            state, _projection_hash(legacy)))
        # Un speed != 1 ne peut pas venir d'un journal legacy :
        # il reste lié par le hash, pas masqué par la migration.
        state["clips"]["c1"]["speed"] = {"num": 2, "den": 1}
        self.assertFalse(_projection_hash_matches(
            state, _projection_hash(legacy)))


class McpClipSpeedSet(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bundle = make_bundle(self.tmp.name)
        self.server = self.make_server()
        self.addCleanup(self.server.close)
        self._id = 0

    def make_server(self, scopes=("quantum:yourcut:write",)):
        server = McpServer(self.tmp.name, list(scopes))
        server.handle({"jsonrpc": "2.0", "id": 0,
                       "method": "initialize",
                       "params": {"protocolVersion": "2025-06-18",
                                  "clientInfo": {"name": "test"}}})
        return server

    def call(self, name, arguments, server=None):
        self._id += 1
        response = (server or self.server).handle({
            "jsonrpc": "2.0", "id": self._id, "method": "tools/call",
            "params": {"name": name, "arguments": arguments}})
        result = response["result"]
        return result["structuredContent"], result["isError"]

    def bundle_doc(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))

    def cli_approve(self, ident):
        pending = json.loads(
            (Path(self.tmp.name) / ".yourcut-mcp" / "pending"
             / f"{ident}.json").read_text(encoding="utf-8"))
        exact = pending.get("plan_hash") or pending["action_hash"]
        return subprocess.run(
            [sys.executable, "-m", "yourcut.mcp.approve",
             "--root", self.tmp.name, "approve", ident,
             "--hash", exact],
            capture_output=True, text=True, encoding="utf-8",
            cwd=REPO, timeout=30)

    def test_boucle_complete_plan_approuve_apply_rejeu(self):
        ops = [{"op": "clip.set_speed", "params": {
            "clip_id": "clip_1", "speed_num": 3, "speed_den": 2}}]
        preview, is_error = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo", "expected_revision": 3,
            "operations": ops, "summary_fr": "Vitesse 1,5x"})
        self.assertFalse(is_error, preview)
        args = {"project_id": "yc_demo", "clip_id": "clip_1",
                "speed_num": 6, "speed_den": 4,  # = 3/2 après réduction
                "plan_id": preview["plan_id"],
                "plan_hash": preview["plan_hash"],
                "expected_revision": 3, "idempotency_key": "speed-1"}
        # Avant approbation : refus, bundle intact.
        payload, is_error = self.call("yourcut.clip_speed_set", args)
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"], "plan_not_approved")
        self.assertEqual(self.bundle_doc()["revision"], 3)
        # Approbation humaine réelle via CLI, puis apply.
        proc = self.cli_approve(preview["plan_id"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload, is_error = self.call("yourcut.clip_speed_set", args)
        self.assertFalse(is_error, payload)
        self.assertEqual(payload["result_revision"], 4)
        doc = self.bundle_doc()
        self.assertEqual(doc["revision"], 4)
        clip = doc["timelines"][0]["clips"][0]
        self.assertEqual(clip["speed"], {"num": 3, "den": 2})
        self.assertEqual(clip["duration_ticks"], 4000 * TPM)
        self.assertEqual(clip["source_in_ticks"], 500 * TPM)
        # Rejeu idempotent : même résultat, révision inchangée.
        payload, is_error = self.call("yourcut.clip_speed_set", args)
        self.assertFalse(is_error)
        self.assertTrue(payload["replayed"])
        self.assertEqual(self.bundle_doc()["revision"], 4)

    def test_sans_plan_et_scope_lecture_refuses(self):
        payload, is_error = self.call("yourcut.clip_speed_set", {
            "project_id": "yc_demo", "clip_id": "clip_1",
            "speed_num": 2, "speed_den": 1})
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"],
                         "plan_approval_required")
        read_only = self.make_server(("quantum:yourcut:read",))
        self.addCleanup(read_only.close)
        payload, is_error = self.call(
            "yourcut.clip_speed_set",
            {"project_id": "yc_demo", "clip_id": "clip_1",
             "speed_num": 2, "speed_den": 1,
             "plan_id": "plan_x", "plan_hash": "sha256:" + "a" * 64,
             "expected_revision": 3, "idempotency_key": "k"},
            server=read_only)
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"], "insufficient_scope")
        self.assertEqual(self.bundle_doc()["revision"], 3)

    def test_execution_directe_adaptateurs_refusee(self):
        with self.assertRaises(CanonicalToolError) as ctx:
            CanonicalTools(self.tmp.name).call(
                "yourcut.clip_speed_set",
                {"project_id": "yc_demo", "clip_id": "clip_1",
                 "speed_num": 2, "speed_den": 1,
                 "plan_id": "plan_x",
                 "plan_hash": "sha256:" + "a" * 64,
                 "expected_revision": 3, "idempotency_key": "k"})
        self.assertEqual(ctx.exception.code, "approval_required")


if __name__ == "__main__":
    unittest.main()
