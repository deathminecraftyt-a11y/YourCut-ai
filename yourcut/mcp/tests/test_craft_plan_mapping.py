"""Mapping plan approuvé → CraftCall, gate contenu exact (tâche 3c).

Preuves : appels dérivés déterministiquement des opérations figées,
hash des opérations lié à la cible signée, tout appel hors plan
refusé avant processus (faux ``filmcraft-cli`` qui enregistre argv),
lot produit égal exactement à la séquence dérivée, opérations non
mappables exactement refusées sans traduction partielle.

Lancer : python3 -m unittest yourcut.mcp.tests.test_craft_plan_mapping -v
"""

import json
import os
import stat
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import MappingProxyType
from unittest import mock

from yourcut.core.confinement import Confinement
from yourcut.core.semantic import CraftCall, load_registry
from yourcut.mcp.agent_loop import AgentLoop, AgentLoopError, ApprovalInbox
from yourcut.mcp.craft_plan_mapping import (
    CraftPlanMappingError,
    call_fingerprint,
    call_in_expected,
    expected_craft_calls,
    lot_matches_expected,
    operations_hash,
    operations_hash_matches,
    validate_encoded_operations,
)
from yourcut.mcp.tests.test_craft_adapter import FAKE_CLI
from yourcut.mcp.tests.test_craft_gate_product import MOVE_OPS, make_bundle

CAPTION_OPS = [{"op": "caption.set", "params": {
    "caption_id": "cue_1", "start_ms": 0, "end_ms": 1500,
    "text": "Bonjour"}}]


class MappingUnitTest(unittest.TestCase):
    def setUp(self):
        self.registry = load_registry()

    def test_exact_mapping_table(self):
        (move,) = expected_craft_calls(MOVE_OPS, self.registry)
        self.assertEqual(
            (move.tool, move.engine, move.command_id, move.approval),
            ("yourcut.clip_move", "filmcraft", "timeline.move", "plan"))
        self.assertEqual(dict(move.caller_params), {
            "clip_id": "clip_1", "track_id": "V1", "at_seconds": 2.0})
        self.assertEqual(move.server_param_names, ())

        text, times = expected_craft_calls(CAPTION_OPS, self.registry)
        self.assertEqual(
            [c.command_id for c in (text, times)],
            ["captions.setText", "captions.setTimes"])
        self.assertEqual(dict(text.caller_params),
                         {"caption_id": "cue_1", "text": "Bonjour"})
        self.assertEqual(dict(times.caller_params), {
            "caption_id": "cue_1", "start_seconds": 0.0,
            "end_seconds": 1.5})

        (delete,) = expected_craft_calls(
            [{"op": "clip.remove", "params": {"clip_id": "clip_1"}}],
            self.registry, enhanced_approval=True)
        self.assertEqual(
            (delete.command_id, delete.approval),
            ("timeline.delete", "enhanced"))
        (cap_delete,) = expected_craft_calls(
            [{"op": "caption.remove", "params": {"caption_id": "cue_1"}}],
            self.registry, enhanced_approval=True)
        self.assertEqual(cap_delete.command_id, "captions.delete")

    def test_unmapped_operations_refused_without_partial_translation(self):
        unmapped = [
            {"op": "clip.add", "params": {
                "clip_id": "clip_2", "track_id": "V1",
                "asset_id": "asset_1", "start_ms": 4000,
                "duration_ms": 1000}},
            {"op": "clip.split", "params": {
                "clip_id": "clip_1", "new_clip_id": "clip_2",
                "at_ms": 2000}},
            {"op": "clip.trim", "params": {
                "clip_id": "clip_1", "start_ms": 500}},
            {"op": "audio.set_gain", "params": {
                "clip_id": "clip_1", "gain_db_milli": -3000}},
            {"op": "effect.add", "params": {
                "effect_id": "fx_1", "clip_id": "clip_1",
                "effect_kind": "blur", "intensity_milli": 500}},
            {"op": "effect.remove", "params": {"effect_id": "fx_1"}},
        ]
        for item in unmapped:
            with self.subTest(op=item["op"]):
                with self.assertRaises(CraftPlanMappingError) as ctx:
                    expected_craft_calls([item], self.registry,
                                         enhanced_approval=True)
                self.assertEqual(ctx.exception.code,
                                 "craft_mapping_unavailable")
        # Une seule opération non mappable refuse toute la séquence.
        with self.assertRaises(CraftPlanMappingError):
            expected_craft_calls(MOVE_OPS + unmapped[:1], self.registry)

    def test_operations_hash_binds_exact_content(self):
        digest = operations_hash(MOVE_OPS)
        self.assertTrue(operations_hash_matches(MOVE_OPS, digest))
        altered = [{"op": "clip.move", "params": {
            "clip_id": "clip_1", "track_id": "V1", "start_ms": 3000}}]
        self.assertFalse(operations_hash_matches(altered, digest))
        self.assertFalse(operations_hash_matches(MOVE_OPS, None))
        self.assertFalse(operations_hash_matches(MOVE_OPS, "sha256:x"))
        self.assertFalse(operations_hash_matches("junk", digest))
        # Forme non canonique / champ libre : refus, jamais hashé.
        for bad in ([], [{"op": "clip.move", "params": {},
                           "extra": 1}],
                    [{"op": "shell.run", "params": {}}],
                    [{"op": "audio.set_gain", "params": {
                        "clip_id": "clip_1", "gain_db": -3.0}}]):
            with self.subTest(bad=bad):
                with self.assertRaises(CraftPlanMappingError):
                    validate_encoded_operations(bad)

    def test_fingerprint_exactness(self):
        (expected,) = expected_craft_calls(MOVE_OPS, self.registry)
        same_int_seconds = self.registry.build_call(
            "yourcut.clip_move", "filmcraft", "timeline.move",
            {"clip_id": "clip_1", "track_id": "V1", "at_seconds": 2},
            approved=True)
        self.assertTrue(call_in_expected(same_int_seconds, (expected,)))
        self.assertTrue(lot_matches_expected(
            [same_int_seconds], (expected,)))
        variants = [
            # Autre valeur, autre cible, autre outil même commande.
            self.registry.build_call(
                "yourcut.clip_move", "filmcraft", "timeline.move",
                {"clip_id": "clip_1", "track_id": "V1",
                 "at_seconds": 2.5}, approved=True),
            self.registry.build_call(
                "yourcut.clip_move", "filmcraft", "timeline.move",
                {"clip_id": "clip_9", "track_id": "V1",
                 "at_seconds": 2.0}, approved=True),
            self.registry.build_call(
                "yourcut.timeline_apply_operations", "filmcraft",
                "timeline.move",
                {"clip_id": "clip_1", "track_id": "V1",
                 "at_seconds": 2.0}, approved=True),
            # Paramètre serveur ajouté à la main : hors plan.
            CraftCall(
                tool=expected.tool, engine=expected.engine,
                command_id=expected.command_id, access=expected.access,
                approval=expected.approval,
                caller_params=MappingProxyType(
                    dict(expected.caller_params)),
                _server_params=MappingProxyType(
                    {"paths": ["/tmp/evil"]})),
        ]
        for variant in variants:
            with self.subTest(variant=variant.to_public_dict()):
                self.assertFalse(call_in_expected(variant, (expected,)))
                self.assertNotEqual(call_fingerprint(variant),
                                    call_fingerprint(expected))
        self.assertFalse(lot_matches_expected(
            [expected, expected], (expected,)))
        self.assertFalse(lot_matches_expected([], (expected,)))


class CraftPlanGateProductTest(unittest.TestCase):
    """Gate produit + faux binaire : hors plan = zéro processus."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        env = mock.patch.dict(os.environ, {
            "YOURCUT_APPROVAL_KEY_FILE": str(base / "config/device.key")})
        env.start()
        self.addCleanup(env.stop)
        self.root = base / "bundles"
        self.root.mkdir()
        make_bundle(self.root)
        self.loop = AgentLoop(self.root, actor_id="mcp:test")
        self.inbox = ApprovalInbox(self.root)
        self.assets = base / "assets"
        self.exports = base / "exports"
        self.project_dir = base / "project"
        self.bindir = base / "bin"
        for folder in (self.assets, self.exports,
                       self.project_dir, self.bindir):
            folder.mkdir()
        (self.assets / "clip.mp4").write_bytes(b"fake")
        project = self.project_dir / "film.fcproj"
        project.write_text("{}", encoding="utf-8")
        self.record = base / "record.jsonl"
        cli = self.bindir / "filmcraft-cli"
        cli.write_text(
            "#!%s\n%s" % (sys.executable, FAKE_CLI.format(
                record=str(self.record), mode="ok", extra="")),
            encoding="utf-8")
        cli.chmod(cli.stat().st_mode | stat.S_IXUSR)
        self.registry = load_registry()
        self.config = {
            "confinement": Confinement(
                read_roots={"assets": self.assets,
                            "project": self.project_dir},
                write_roots={"exports": self.exports,
                             "project": self.project_dir}),
            "binaries": {"filmcraft": str(cli)},
            "project_paths": {"filmcraft": str(project)},
            "registry": self.registry,
        }

    def records(self):
        if not self.record.exists():
            return []
        return [json.loads(line) for line in
                self.record.read_text(encoding="utf-8").splitlines()]

    def plan_and_approve(self, ops, *, level="plan"):
        preview = self.loop.plan_preview(
            "yc_demo", 3, ops, summary="Résumé IA",
            approval_level=level)
        self.inbox.approve(preview["plan_id"],
                           expected_hash=preview["plan_hash"])
        return preview

    def move_call(self, **overrides):
        params = {"clip_id": "clip_1", "track_id": "V1",
                  "at_seconds": 2.0}
        params.update(overrides)
        return self.registry.build_call(
            "yourcut.clip_move", "filmcraft", "timeline.move",
            params, approved=True)

    def assert_refused(self, code, plan_id, calls):
        with self.assertRaises(AgentLoopError) as ctx:
            self.loop.execute_craft_calls(plan_id, calls, **self.config)
        self.assertEqual(ctx.exception.code, code)
        self.assertEqual(self.records(), [])

    def test_exact_call_executes_other_content_refused(self):
        preview = self.plan_and_approve(MOVE_OPS)
        plan_id = preview["plan_id"]
        # La cible signée porte le hash du contenu exact.
        pending = self.inbox.pending(plan_id)
        self.assertEqual(pending["target"]["operations_hash"],
                         operations_hash(MOVE_OPS))
        self.assertEqual(pending["operations_hash"],
                         operations_hash(MOVE_OPS))
        # Hors plan : autre temps, autre clip, autre piste, doublon.
        for calls in ([self.move_call(at_seconds=3.0)],
                      [self.move_call(clip_id="clip_9")],
                      [self.move_call(track_id="V2")],
                      [self.move_call(), self.move_call()]):
            self.assert_refused("craft_call_out_of_plan", plan_id, calls)
        result = self.loop.execute_craft_calls(
            plan_id, [self.move_call()], **self.config)
        self.assertEqual(result["count"], 1)
        (record,) = self.records()
        self.assertIn("timeline.move", record["argv"])
        self.assertIn("--save", record["argv"])

    def test_caption_plan_requires_exact_sequence(self):
        # Id numérique : l'adaptateur exige des ids moteur numériques
        # (résolution sémantique côté serveur, hors zone ici).
        ops = [{"op": "caption.set", "params": {
            "caption_id": "1", "start_ms": 0, "end_ms": 1500,
            "text": "Bonjour"}}]
        preview = self.plan_and_approve(ops)
        plan_id = preview["plan_id"]
        text, times = expected_craft_calls(ops, self.registry)
        for calls in ([text], [times], [times, text],
                      [text, times, text]):
            self.assert_refused("craft_call_out_of_plan", plan_id, calls)
        result = self.loop.execute_craft_calls(
            plan_id, [text, times], **self.config)
        self.assertEqual(result["count"], 2)
        self.assertEqual(
            [r["argv"][r["argv"].index("exec") + 1]
             if "exec" in r["argv"] else None
             for r in self.records()],
            ["captions.setText", "captions.setTimes"])

    def test_operations_tampered_after_approval_refused(self):
        preview = self.plan_and_approve(MOVE_OPS)
        plan_id = preview["plan_id"]
        pending_path = (self.root / ".yourcut-mcp/pending"
                        / f"{plan_id}.json")
        record = json.loads(pending_path.read_text(encoding="utf-8"))
        record["operations"][0]["params"]["start_ms"] = 3000
        pending_path.write_text(json.dumps(record), encoding="utf-8")
        # Ni l'appel d'origine ni l'appel altéré ne passent : le
        # contenu ne correspond plus au hash signé.
        self.assert_refused("plan_hash_mismatch", plan_id,
                            [self.move_call()])
        self.assert_refused("plan_hash_mismatch", plan_id,
                            [self.move_call(at_seconds=3.0)])

    def test_signed_target_tampered_refused(self):
        preview = self.plan_and_approve(MOVE_OPS)
        plan_id = preview["plan_id"]
        pending_path = (self.root / ".yourcut-mcp/pending"
                        / f"{plan_id}.json")
        record = json.loads(pending_path.read_text(encoding="utf-8"))
        record["target"]["operations_hash"] = operations_hash(
            [{"op": "clip.move", "params": {
                "clip_id": "clip_1", "track_id": "V1",
                "start_ms": 3000}}])
        record["operations"][0]["params"]["start_ms"] = 3000
        pending_path.write_text(json.dumps(record), encoding="utf-8")
        self.assert_refused("approval_required", plan_id,
                            [self.move_call(at_seconds=3.0)])

    def test_unmapped_plan_refused_before_process(self):
        preview = self.plan_and_approve([{"op": "clip.split", "params": {
            "clip_id": "clip_1", "new_clip_id": "clip_2",
            "at_ms": 2000}}])
        razor = self.registry.build_call(
            "yourcut.clip_split", "filmcraft", "timeline.razor",
            {"clip_id": "clip_1", "at_seconds": 2.0}, approved=True)
        self.assert_refused("craft_mapping_unavailable",
                            preview["plan_id"], [razor])

    def test_enhanced_delete_needs_enhanced_plan(self):
        ops = [{"op": "clip.remove", "params": {"clip_id": "clip_1"}}]
        delete = self.registry.build_call(
            "yourcut.clip_delete", "filmcraft", "timeline.delete",
            {"clip_id": "clip_1"}, approved=True,
            enhanced_approval=True)
        preview = self.plan_and_approve(ops, level="plan")
        self.assert_refused("enhanced_approval_required",
                            preview["plan_id"], [delete])

    def test_enhanced_plan_executes_exact_delete(self):
        ops = [{"op": "clip.remove", "params": {"clip_id": "clip_1"}}]
        delete = self.registry.build_call(
            "yourcut.clip_delete", "filmcraft", "timeline.delete",
            {"clip_id": "clip_1"}, approved=True,
            enhanced_approval=True)
        preview = self.plan_and_approve(ops, level="enhanced")
        other = self.registry.build_call(
            "yourcut.clip_delete", "filmcraft", "timeline.delete",
            {"clip_id": "clip_9"}, approved=True,
            enhanced_approval=True)
        self.assert_refused("craft_call_out_of_plan",
                            preview["plan_id"], [other])
        result = self.loop.execute_craft_calls(
            preview["plan_id"], [delete], **self.config)
        self.assertEqual(result["count"], 1)
        self.assertEqual(len(self.records()), 1)

    def test_action_approval_covers_no_craft_call(self):
        expires = (datetime.now(timezone.utc)
                   + timedelta(minutes=10)).isoformat()
        action_hash = "sha256:" + "d" * 64
        self.inbox.deposit_action({
            "kind": "action", "approval_request_id": "req_exact1",
            "action": "history_undo", "tool": "yourcut.history_undo",
            "approval_level": "plan",
            "target": {"project_id": "yc_demo", "expected_revision": 3},
            "action_hash": action_hash, "project_id": "yc_demo",
            "actor_id": "mcp:test",
            "params": {"project_id": "yc_demo", "expected_revision": 3},
            "created_at": datetime.now(timezone.utc).isoformat(),
            "expires_at": expires, "status": "pending"})
        self.inbox.approve("req_exact1", expected_hash=action_hash)
        self.assert_refused("approval_required", "req_exact1",
                            [self.move_call()])

    def test_apply_plan_still_works_with_bound_target(self):
        preview = self.plan_and_approve(MOVE_OPS)
        result = self.loop.apply_plan(
            "yc_demo", preview["plan_id"], preview["plan_hash"], 3,
            MOVE_OPS, idempotency_key="apply-3c", label="test")
        self.assertEqual(result["result_revision"], 4)


if __name__ == "__main__":
    unittest.main()
