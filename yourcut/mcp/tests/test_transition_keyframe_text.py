"""Transition/keyframe/text branchés MCP local (2026-12-22), bout en bout.

Opérations core ``transition.set``/``keyframe.set``/``text.set``
(+ remove) exposées en plan approuvé : ``yourcut.transition_set`` et
``yourcut.keyframe_set`` (base) et ``yourcut.text_update``
(canonique 29/34). Plan_preview → approbation CLI réelle → apply →
bundle réécrit (sections transitions/texts, params keyframes en
value_milli) → rejeu idempotent. Rendu local branché depuis
``601e5ba`` (transitions xfade, titres incrustés) ; relecture du
montage posé via ``timeline_get`` prouvée ci-dessous (vague 2).

Lancer : python3 -m unittest yourcut.mcp.tests.test_transition_keyframe_text -v
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from yourcut.core.operations import AtomicHistory, Operation
from yourcut.mcp.agent_loop import _merge_state_into_doc, derive_state
from yourcut.mcp.registry_tools import CanonicalToolError, CanonicalTools
from yourcut.mcp.server import WRITE_TOOL_SPECS, McpServer
from yourcut.mcp.write_path import encode_operations, parse_operations

REPO = Path(__file__).resolve().parents[3]
TPM = 254_016_000  # ticks par milliseconde


def make_bundle(root, revision=3):
    bundle = Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    clips = [
        {"id": "clip_1", "track": "V1", "asset": "asset_1",
         "start_ticks": 0, "duration_ticks": 4000 * TPM,
         "source_in_ticks": 0, "speed": 1, "effects": ["fx_1"]},
        {"id": "clip_2", "track": "V1", "asset": "asset_2",
         "start_ticks": 4000 * TPM, "duration_ticks": 4000 * TPM,
         "source_in_ticks": 0, "speed": 1, "effects": []},
    ]
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": revision,
        "settings": {"width": 1080, "height": 1920},
        "documents": [], "assets": [],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": clips}],
        "effects": [{"id": "fx_1", "engine": "yourcut",
                     "effect": "zoom", "effect_kind": "zoom",
                     "clip": "clip_1", "intensity": 0.5,
                     "params": {"intensity": 0.5}}],
        "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


class BundleBridge(unittest.TestCase):
    def test_derive_merge_aller_retour_complet(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_bundle(tmp)
            doc = json.loads((bundle / "yourcut.json").read_text(
                encoding="utf-8"))
            hist = AtomicHistory(derive_state(doc))
            hist.apply_batch("lot", [
                Operation("transition.set", {
                    "transition_id": "tr_1", "from_clip_id": "clip_1",
                    "to_clip_id": "clip_2",
                    "transition_kind": "wipe", "duration_ms": 500,
                    "direction": "left"}),
                Operation("keyframe.set", {
                    "effect_id": "fx_1", "clip_id": "clip_1",
                    "property": "scale", "at_ms": 0, "value": 1.0}),
                Operation("keyframe.set", {
                    "effect_id": "fx_1", "clip_id": "clip_1",
                    "property": "scale", "at_ms": 2000, "value": 1.5,
                    "interpolation": "bezier"}),
                Operation("text.set", {
                    "text_id": "txt_1", "track_id": "T1",
                    "start_ms": 0, "end_ms": 3000, "text": "Titre",
                    "template_id": "title-royal-center",
                    "position": "center"}),
            ])
            merged = _merge_state_into_doc(doc, hist.state, 4, "lot")
            self.assertEqual(merged["transitions"], [{
                "id": "tr_1", "from_clip": "clip_1", "to_clip": "clip_2",
                "kind": "wipe", "duration_ticks": 500 * TPM,
                "direction": "left"}])
            self.assertEqual(merged["texts"], [{
                "id": "txt_1", "track": "T1", "start_ticks": 0,
                "end_ticks": 3000 * TPM, "text": "Titre",
                "position": "center",
                "template": "title-royal-center"}])
            frames = merged["effects"][0]["params"]["scale"]["keyframes"]
            self.assertEqual(frames, [
                {"ticks": 0, "value_milli": 1000,
                 "interpolation": "linear"},
                {"ticks": 2000 * TPM, "value_milli": 1500,
                 "interpolation": "bezier"}])
            self.assertEqual(derive_state(merged), hist.state)
            # Retrait de tout : sections vides explicites, pas de
            # résidu, aller-retour toujours exact (hash normalisé).
            hist.apply_batch("retrait", [
                Operation("transition.remove",
                          {"transition_id": "tr_1"}),
                Operation("keyframe.remove", {
                    "effect_id": "fx_1", "clip_id": "clip_1",
                    "property": "scale", "at_ms": 0}),
                Operation("keyframe.remove", {
                    "effect_id": "fx_1", "clip_id": "clip_1",
                    "property": "scale", "at_ms": 2000}),
                Operation("text.remove", {"text_id": "txt_1"}),
            ])
            merged = _merge_state_into_doc(merged, hist.state, 5,
                                           "retrait")
            self.assertEqual(merged["transitions"], [])
            self.assertEqual(merged["texts"], [])
            self.assertNotIn(
                "scale", merged["effects"][0]["params"])
            derived = derive_state(merged)
            self.assertNotIn("transitions", derived)
            self.assertNotIn("texts", derived)

    def test_encode_operations_value_milli(self):
        ops = parse_operations([{"op": "keyframe.set", "params": {
            "effect_id": "fx_1", "clip_id": "clip_1",
            "property": "opacity", "at_ms": 10, "value": 0.25}}])
        encoded = encode_operations(ops)
        self.assertEqual(encoded[0]["params"]["value_milli"], 250)
        self.assertNotIn("value", encoded[0]["params"])


class McpTransitionKeyframeText(unittest.TestCase):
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

    def approve_and_apply(self, revision, ops, tool, business, key):
        preview, is_error = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo", "expected_revision": revision,
            "operations": ops})
        self.assertFalse(is_error, preview)
        args = {"project_id": "yc_demo", **business,
                "plan_id": preview["plan_id"],
                "plan_hash": preview["plan_hash"],
                "expected_revision": revision,
                "idempotency_key": key}
        # Avant approbation : refus, bundle intact.
        payload, is_error = self.call(tool, args)
        self.assertTrue(is_error, tool)
        self.assertEqual(payload["error"]["code"],
                         "plan_not_approved", tool)
        self.assertEqual(self.bundle_doc()["revision"], revision)
        pending = json.loads(
            (Path(self.tmp.name) / ".yourcut-mcp" / "pending"
             / f"{preview['plan_id']}.json").read_text(
                 encoding="utf-8"))
        proc = subprocess.run(
            [sys.executable, "-m", "yourcut.mcp.approve",
             "--root", self.tmp.name, "approve", preview["plan_id"],
             "--hash", pending["plan_hash"]],
            capture_output=True, text=True, encoding="utf-8",
            cwd=REPO, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload, is_error = self.call(tool, args)
        self.assertFalse(is_error, payload)
        self.assertEqual(payload["result_revision"], revision + 1)
        # Rejeu idempotent.
        payload, is_error = self.call(tool, args)
        self.assertFalse(is_error)
        self.assertTrue(payload["replayed"])
        self.assertEqual(self.bundle_doc()["revision"], revision + 1)

    def test_boucle_complete_trois_outils(self):
        self.approve_and_apply(
            3,
            [{"op": "transition.set", "params": {
                "transition_id": "tr_1", "from_clip_id": "clip_1",
                "to_clip_id": "clip_2",
                "transition_kind": "crossfade", "duration_ms": 500}}],
            "yourcut.transition_set",
            {"transition_id": "tr_1", "clip_id": "clip_1",
             "next_clip_id": "clip_2",
             "transition_kind": "crossfade", "duration_ms": 500},
            "tr-1")
        doc = self.bundle_doc()
        self.assertEqual(doc["transitions"][0]["kind"], "crossfade")
        self.assertEqual(doc["transitions"][0]["duration_ticks"],
                         500 * TPM)

        self.approve_and_apply(
            4,
            [{"op": "keyframe.set", "params": {
                "effect_id": "fx_1", "clip_id": "clip_1",
                "property": "scale", "at_ms": 2000, "value": 1.5,
                "interpolation": "bezier"}}],
            "yourcut.keyframe_set",
            {"effect_id": "fx_1", "clip_id": "clip_1",
             "property": "scale", "at_ms": 2000, "value": 1.5,
             "interpolation": "bezier"},
            "kf-1")
        doc = self.bundle_doc()
        frames = doc["effects"][0]["params"]["scale"]["keyframes"]
        self.assertEqual(frames, [{"ticks": 2000 * TPM,
                                   "value_milli": 1500,
                                   "interpolation": "bezier"}])

        self.approve_and_apply(
            5,
            [{"op": "text.set", "params": {
                "text_id": "txt_1", "track_id": "T1", "start_ms": 0,
                "end_ms": 3000, "text": "Titre",
                "template_id": "title-royal-center",
                "position": "center"}}],
            "yourcut.text_update",
            {"action": "set", "text_id": "txt_1", "track_id": "T1",
             "start_ms": 0, "end_ms": 3000, "text": "Titre",
             "template_id": "title-royal-center",
             "position": "center"},
            "txt-1")
        doc = self.bundle_doc()
        self.assertEqual(doc["revision"], 6)
        self.assertEqual(doc["texts"][0]["text"], "Titre")
        # effect_update (remove+add) préserve les keyframes.
        self.approve_and_apply(
            6,
            [{"op": "effect.remove", "params": {"effect_id": "fx_1"}},
             {"op": "effect.add", "params": {
                 "effect_id": "fx_1", "clip_id": "clip_1",
                 "effect_kind": "zoom", "intensity": 0.8}},
             {"op": "keyframe.set", "params": {
                 "effect_id": "fx_1", "clip_id": "clip_1",
                 "property": "scale", "at_ms": 2000, "value": 1.5,
                 "interpolation": "bezier"}}],
            "yourcut.effect_update",
            {"effect_id": "fx_1", "clip_id": "clip_1",
             "effect_kind": "zoom", "intensity": 0.8},
            "fx-upd-1")
        doc = self.bundle_doc()
        self.assertEqual(doc["effects"][0]["intensity"], 0.8)
        self.assertEqual(
            doc["effects"][0]["params"]["scale"]["keyframes"],
            [{"ticks": 2000 * TPM, "value_milli": 1500,
              "interpolation": "bezier"}])
        self.assertEqual(doc["texts"][0]["template"],
                         "title-royal-center")

    def test_refus_sans_plan_scope_et_direct(self):
        for name, business in (
                ("yourcut.transition_set",
                 {"transition_id": "tr_1", "clip_id": "clip_1",
                  "next_clip_id": "clip_2",
                  "transition_kind": "crossfade",
                  "duration_ms": 500}),
                ("yourcut.keyframe_set",
                 {"effect_id": "fx_1", "clip_id": "clip_1",
                  "property": "opacity", "at_ms": 0, "value": 0.5}),
                ("yourcut.text_update",
                 {"action": "set", "text_id": "txt_1",
                  "track_id": "T1", "start_ms": 0, "end_ms": 1000,
                  "text": "Titre"})):
            payload, is_error = self.call(
                name, {"project_id": "yc_demo", **business})
            self.assertTrue(is_error, name)
            self.assertEqual(payload["error"]["code"],
                             "plan_approval_required", name)
        read_only = self.make_server(("quantum:yourcut:read",))
        self.addCleanup(read_only.close)
        payload, is_error = self.call(
            "yourcut.text_update",
            {"project_id": "yc_demo", "action": "remove",
             "text_id": "txt_1", "plan_id": "plan_x",
             "plan_hash": "sha256:" + "a" * 64,
             "expected_revision": 3, "idempotency_key": "k"},
            server=read_only)
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"],
                         "insufficient_scope")
        # Exécution directe via les adaptateurs canoniques : refusée.
        with self.assertRaises(CanonicalToolError) as ctx:
            CanonicalTools(self.tmp.name).call(
                "yourcut.text_update",
                {"project_id": "yc_demo", "action": "remove",
                 "text_id": "txt_1", "plan_id": "plan_x",
                 "plan_hash": "sha256:" + "a" * 64,
                 "expected_revision": 3, "idempotency_key": "k"})
        self.assertEqual(ctx.exception.code, "approval_required")
        self.assertEqual(self.bundle_doc()["revision"], 3)

    def test_plan_invalide_refuse_a_lapercu(self):
        # wipe sans direction, value hors bornes, texte qui
        # chevauche : refusés dès plan_preview, rien déposé appliqué.
        for ops in (
                [{"op": "transition.set", "params": {
                    "transition_id": "tr_1", "from_clip_id": "clip_1",
                    "to_clip_id": "clip_2",
                    "transition_kind": "wipe", "duration_ms": 500}}],
                [{"op": "keyframe.set", "params": {
                    "effect_id": "fx_1", "clip_id": "clip_1",
                    "property": "opacity", "at_ms": 0, "value": 2}}],
                [{"op": "text.set", "params": {
                    "text_id": "txt_1", "track_id": "T1",
                    "start_ms": 1000, "end_ms": 1000,
                    "text": "Titre"}}]):
            payload, is_error = self.call("yourcut.plan_preview", {
                "project_id": "yc_demo", "expected_revision": 3,
                "operations": ops})
            self.assertTrue(is_error, ops)
        self.assertEqual(self.bundle_doc()["revision"], 3)

    def test_poser_transition_et_effet_puis_timeline_get_relit(self):
        # Vague 2 agent 02 : l'IA pose une transition + un effet en
        # plan approuvé, puis relit son montage via timeline_get
        # (avant : ni transitions ni effets renvoyés, relecture
        # impossible sans rendre).
        self.approve_and_apply(
            3,
            [{"op": "transition.set", "params": {
                "transition_id": "tr_relu", "from_clip_id": "clip_1",
                "to_clip_id": "clip_2",
                "transition_kind": "wipe", "duration_ms": 600,
                "direction": "right"}}],
            "yourcut.transition_set",
            {"transition_id": "tr_relu", "clip_id": "clip_1",
             "next_clip_id": "clip_2", "transition_kind": "wipe",
             "duration_ms": 600, "direction": "right"},
            "tr-relu-1")
        self.approve_and_apply(
            4,
            [{"op": "effect.add", "params": {
                "effect_id": "fx_relu", "clip_id": "clip_2",
                "effect_kind": "shake", "intensity": 0.7}}],
            "yourcut.effect_add",
            {"effect_id": "fx_relu", "clip_id": "clip_2",
             "effect_kind": "shake", "intensity": 0.7},
            "fx-relu-1")
        reader = self.make_server(("quantum:yourcut:read",))
        self.addCleanup(reader.close)
        payload, is_error = self.call(
            "yourcut.timeline_get", {"project_id": "yc_demo"},
            server=reader)
        self.assertFalse(is_error, payload)
        self.assertEqual(payload["revision"], 5)
        transitions = {t["id"]: t for t in payload["transitions"]}
        self.assertEqual(set(transitions), {"tr_relu"})
        tr = transitions["tr_relu"]
        self.assertEqual(
            (tr["from_clip"], tr["to_clip"], tr["kind"],
             tr["direction"], tr["duration_ticks"]),
            ("clip_1", "clip_2", "wipe", "right", 600 * TPM))
        effects = {e["id"]: e for e in payload["effects"]}
        # fx_1 préexistant (clip_1) + fx_relu posé (clip_2) : les
        # deux sont relisibles, avec clip/kind/intensité exacts.
        self.assertEqual(set(effects), {"fx_1", "fx_relu"})
        fx = effects["fx_relu"]
        self.assertEqual(
            (fx["clip"], fx["effect_kind"], fx["intensity"]),
            ("clip_2", "shake", 0.7))
        self.assertEqual(
            (payload["transitions_total"], payload["effects_total"]),
            (1, 2))
        self.assertEqual(payload["texts"], [])

    def test_description_transition_set_dit_le_rendu_xfade(self):
        # Garde anti-régression : la description MCP disait « le
        # rendu local n'applique pas encore les transitions » alors
        # que le xfade est branché depuis 601e5ba. Une IA lisant
        # tools/list doit voir le réel : dip_to_color rendu avec
        # color #RRGGBB, refus legacy sans couleur inclus.
        spec = next(s for s in WRITE_TOOL_SPECS
                    if s["name"] == "yourcut.transition_set")
        description = spec["description"]
        self.assertNotIn("n'applique pas encore", description)
        self.assertIn("xfade", description)
        self.assertIn("dip_to_color", description)
        self.assertIn("#RRGGBB", description)
        self.assertIn("color", spec["inputSchema"]["properties"])
        self.assertIn("transitions.refused", description)
        self.assertIn("timeline_get", description)


if __name__ == "__main__":
    unittest.main()
