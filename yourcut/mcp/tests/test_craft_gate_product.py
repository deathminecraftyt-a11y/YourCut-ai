"""Branchement produit CraftAdapter + gate signé (tâche 3b plan concret).

L'appelant produit est ``AgentLoop.execute_craft_calls`` /
``AgentLoop.craft_adapter`` : le gate ``craft_approval_gate(ident)``
(assertion Ed25519 revérifiée à chaque appel) est toujours injecté,
aucun paramètre ne le retire ni le remplace. Sans approbation signée
valide : refus typé, zéro processus Craft lancé (fail-closed).

Lancer : python3 -m unittest yourcut.mcp.tests.test_craft_gate_product -v
Aucun binaire Craft réel : faux ``filmcraft-cli`` qui enregistre argv.
"""

import inspect
import json
import stat
import sys
import tempfile
import unittest
from pathlib import Path

from yourcut.core.confinement import Confinement
from yourcut.core.semantic import load_registry
from yourcut.mcp.agent_loop import AgentLoop, AgentLoopError, ApprovalInbox
from yourcut.mcp.tests.test_craft_adapter import FAKE_CLI

TICKS_PER_MS = 254_016_000
# Plan mappable exactement (3c) : clip.move -> timeline.move.
MOVE_OPS = [{"op": "clip.move", "params": {
    "clip_id": "clip_1", "track_id": "V1", "start_ms": 2000}}]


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
                           "duration_ticks": 4000 * TICKS_PER_MS,
                           "source_in_ticks": 0, "speed": 1,
                           "effects": []}]}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc), encoding="utf-8")
    return bundle


class CraftGateProductTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.root = base / "bundles"
        self.root.mkdir()
        make_bundle(self.root)
        self.loop = AgentLoop(self.root, actor_id="mcp:test")
        self.inbox = ApprovalInbox(self.root)
        # Configuration produit locale : racines confinées, faux CLI
        # hors racines d'écriture, fichier projet moteur confiné.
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
        self.confinement = Confinement(
            read_roots={"assets": self.assets,
                        "project": self.project_dir},
            write_roots={"exports": self.exports,
                         "project": self.project_dir})
        self.config = {
            "confinement": self.confinement,
            "binaries": {"filmcraft": str(cli)},
            "project_paths": {"filmcraft": str(project)},
            "registry": self.registry,
        }
        self.preview = self.loop.plan_preview(
            "yc_demo", 3, MOVE_OPS, summary="Résumé IA")
        self.plan_id = self.preview["plan_id"]

    # -- helpers -------------------------------------------------------------

    def records(self):
        if not self.record.exists():
            return []
        return [json.loads(line) for line in
                self.record.read_text(encoding="utf-8").splitlines()]

    def write_call(self):
        # Exactement l'appel dérivé du plan approuvé (3c).
        return self.registry.build_call(
            "yourcut.clip_move", "filmcraft", "timeline.move",
            {"clip_id": "clip_1", "track_id": "V1", "at_seconds": 2.0},
            approved=True)

    def enhanced_call(self):
        return self.registry.build_call(
            "yourcut.asset_import", "filmcraft", "file.import",
            {"asset_id": "asset1"},
            {"paths": [str(self.assets / "clip.mp4")]},
            approved=True, enhanced_approval=True)

    def read_call(self):
        return self.registry.build_call(
            "yourcut.timeline_get", "filmcraft", "sequence.inspect",
            {"sequence_id": "seq1"})

    def approve(self):
        self.inbox.approve(self.plan_id,
                           expected_hash=self.preview["plan_hash"])

    # -- le gate n'est ni retirable ni remplaçable ----------------------------

    def test_gate_not_a_parameter_of_product_caller(self):
        for fn in (AgentLoop.craft_adapter, AgentLoop.execute_craft_calls):
            params = inspect.signature(fn).parameters
            self.assertNotIn("approval_gate", params, fn)
            self.assertNotIn("gate", params, fn)
            self.assertNotIn("approved", params, fn)
        with self.assertRaises(TypeError):
            self.loop.execute_craft_calls(
                self.plan_id, [self.write_call()],
                approval_gate=lambda call: True, **self.config)
        self.assertEqual(self.records(), [])

    def test_missing_product_config_fail_closed(self):
        for kwargs in (
                {"confinement": None, "binaries": self.config["binaries"]},
                {"confinement": self.confinement, "binaries": {}},
                {"confinement": self.confinement, "binaries": None}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(AgentLoopError) as ctx:
                    self.loop.execute_craft_calls(
                        self.plan_id, [self.write_call()],
                        registry=self.registry, **kwargs)
                self.assertEqual(ctx.exception.code, "invalid_argument")
        with self.assertRaises(AgentLoopError) as ctx:
            self.loop.execute_craft_calls(
                "../evil", [self.write_call()], **self.config)
        self.assertEqual(ctx.exception.code, "invalid_argument")
        with self.assertRaises(AgentLoopError) as ctx:
            self.loop.execute_craft_calls(self.plan_id, [], **self.config)
        self.assertEqual(ctx.exception.code, "invalid_argument")
        self.assertEqual(self.records(), [])

    # -- fail-closed sans assertion signée ------------------------------------

    def test_write_before_signed_approval_launches_nothing(self):
        with self.assertRaises(AgentLoopError) as ctx:
            self.loop.execute_craft_calls(
                self.plan_id, [self.write_call()], **self.config)
        self.assertEqual(ctx.exception.code, "approval_required")
        self.assertEqual(ctx.exception.extra["completed"], [])
        self.assertEqual(self.records(), [])

    def test_unknown_ident_launches_nothing(self):
        with self.assertRaises(AgentLoopError) as ctx:
            self.loop.execute_craft_calls(
                "req_inconnu0000", [self.write_call()], **self.config)
        self.assertEqual(ctx.exception.code, "approval_required")
        self.assertEqual(self.records(), [])

    def test_mixed_batch_unapproved_launches_nothing(self):
        # Pré-validation du lot entier : la lecture ne part pas non plus.
        with self.assertRaises(AgentLoopError) as ctx:
            self.loop.execute_craft_calls(
                self.plan_id, [self.read_call(), self.write_call()],
                **self.config)
        self.assertEqual(ctx.exception.code, "approval_required")
        self.assertEqual(self.records(), [])

    def test_rejected_plan_launches_nothing(self):
        self.approve()
        self.inbox.reject(self.plan_id)
        with self.assertRaises(AgentLoopError) as ctx:
            self.loop.execute_craft_calls(
                self.plan_id, [self.write_call()], **self.config)
        self.assertEqual(ctx.exception.code, "approval_required")
        self.assertEqual(self.records(), [])

    def test_enhanced_call_not_covered_by_plan_approval(self):
        self.approve()
        with self.assertRaises(AgentLoopError) as ctx:
            self.loop.execute_craft_calls(
                self.plan_id, [self.enhanced_call()], **self.config)
        self.assertEqual(ctx.exception.code,
                         "enhanced_approval_required")
        self.assertEqual(self.records(), [])

    # -- exécution après assertion signée --------------------------------------

    def test_write_after_signed_approval_executes(self):
        self.approve()
        result = self.loop.execute_craft_calls(
            self.plan_id, [self.write_call()], **self.config)
        self.assertEqual(result["approval_request_id"], self.plan_id)
        self.assertEqual(result["count"], 1)
        (executed,) = result["executed"]
        self.assertEqual(executed["command_id"], "timeline.move")
        self.assertEqual(executed["exit_code"], 0)
        (record,) = self.records()
        self.assertIn("--save", record["argv"])
        self.assertIn("timeline.move", record["argv"])
        # Aucun chemin serveur dans le résultat public.
        self.assertNotIn(str(self.project_dir), json.dumps(result))

    def test_read_none_passes_without_approval(self):
        result = self.loop.execute_craft_calls(
            self.plan_id, [self.read_call()], **self.config)
        self.assertEqual(result["count"], 1)
        self.assertEqual(len(self.records()), 1)

    def test_craft_adapter_factory_injects_signed_gate(self):
        adapter = self.loop.craft_adapter(self.plan_id, **self.config)
        from yourcut.mcp.craft_adapter import CraftAdapterError
        with self.assertRaises(CraftAdapterError) as ctx:
            adapter.execute(self.write_call())
        self.assertEqual(ctx.exception.code, "approval_required")
        self.assertEqual(self.records(), [])
        self.approve()
        adapter = self.loop.craft_adapter(self.plan_id, **self.config)
        self.assertEqual(adapter.execute(self.write_call()).exit_code, 0)
        self.assertEqual(len(self.records()), 1)


if __name__ == "__main__":
    unittest.main()
