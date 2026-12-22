"""Déplacer/rogner/raccourcir/allonger un clip, borne média (ids 135/138/139/140).

Lot catalogue section 3 (timeline, priorité MANQUANTS-PRIORISES) :
``yourcut.clip_move`` et ``yourcut.clip_trim`` branchés en plan
approuvé, et le trou de l'id 140 fermé — ``clip.trim`` pouvait
allonger au-delà du média source sans refus. La borne
``source_duration_ms`` (posée depuis le probe de l'asset, via
``clip.add``/``clip.trim``) est portée par l'état, persistée dans le
bundle en ``source_duration_ticks``, et l'invariant d'état final
refuse ``source_in + durée × vitesse > source_duration`` (exact,
rationnel) : allongement, trim de tête et accélération compris.
Sans borne posée, aucun plafond n'est inventé (états legacy).

Bout en bout MCP local : plan_preview → refus sans approbation →
approbation CLI réelle → apply → bundle relu → rejeu idempotent ;
refus au-delà de la borne dès l'aperçu, révision intacte ; undo/redo
approuvés du déplacement. MCP Quantum non déployé, rien publié.

Lancer : python3 -m unittest \
    yourcut.mcp.tests.test_clip_trim_move_source_bound -v
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from yourcut.core.operations import AtomicHistory, BatchFailed, Operation
from yourcut.mcp.agent_loop import _merge_state_into_doc, derive_state
from yourcut.mcp.server import McpServer

REPO = Path(__file__).resolve().parents[3]
TPM = 254_016_000  # ticks par milliseconde


def make_bundle(root, revision=3):
    bundle = Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    clips = [
        {"id": "clip_1", "track": "V1", "asset": "asset_1",
         "start_ticks": 0, "duration_ticks": 4000 * TPM,
         "source_in_ticks": 0, "speed": 1, "effects": []},
        {"id": "clip_2", "track": "V2", "asset": "asset_2",
         "start_ticks": 0, "duration_ticks": 4000 * TPM,
         "source_in_ticks": 0, "speed": 1, "effects": []},
    ]
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": revision,
        "settings": {"width": 1080, "height": 1920},
        "documents": [], "assets": [],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": clips}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


class SourceBoundCore(unittest.TestCase):
    """Sémantique noyau de la borne, sans MCP."""

    def hist_with_bound(self):
        hist = AtomicHistory()
        hist.apply_batch("ajout", [Operation("clip.add", {
            "clip_id": "c1", "track_id": "V1", "asset_id": "a1",
            "start_ms": 0, "duration_ms": 4000,
            "source_duration_ms": 5000})])
        return hist

    def test_allonger_jusqua_la_borne_puis_refus_au_dela(self):
        hist = self.hist_with_bound()
        hist.apply_batch("allonge", [Operation("clip.trim", {
            "clip_id": "c1", "duration_ms": 5000})])  # borne exacte
        self.assertEqual(hist.state["clips"]["c1"]["duration_ms"], 5000)
        before = (hist.state, hist.revision)
        with self.assertRaises(BatchFailed) as ctx:
            hist.apply_batch("trop", [Operation("clip.trim", {
                "clip_id": "c1", "duration_ms": 5001})])
        self.assertIn("au-delà du média source", ctx.exception.message)
        self.assertEqual((hist.state, hist.revision), before)

    def test_source_in_et_vitesse_comptes_dans_le_span(self):
        hist = self.hist_with_bound()
        # Trim de tête : source_in 1000 + durée 4000 = borne exacte.
        hist.apply_batch("tete", [Operation("clip.trim", {
            "clip_id": "c1", "source_in_ms": 1000})])
        with self.assertRaises(BatchFailed):
            hist.apply_batch("tete2", [Operation("clip.trim", {
                "clip_id": "c1", "source_in_ms": 1001})])
        # Accélérer ×2 consommerait 8000 ms de source : refusé.
        with self.assertRaises(BatchFailed):
            hist.apply_batch("vite", [Operation("clip.set_speed", {
                "clip_id": "c1", "speed_num": 2, "speed_den": 1})])
        # Ralentir ×1/2 : span 1000 + 2000, accepté.
        hist.apply_batch("lent", [Operation("clip.set_speed", {
            "clip_id": "c1", "speed_num": 1, "speed_den": 2})])
        self.assertEqual(hist.state["clips"]["c1"]["speed"],
                         {"num": 1, "den": 2})

    def test_sans_borne_aucun_plafond_invente(self):
        hist = AtomicHistory()
        hist.apply_batch("ajout", [Operation("clip.add", {
            "clip_id": "c1", "track_id": "V1", "asset_id": "a1",
            "start_ms": 0, "duration_ms": 4000})])
        self.assertNotIn("source_duration_ms", hist.state["clips"]["c1"])
        hist.apply_batch("allonge", [Operation("clip.trim", {
            "clip_id": "c1", "duration_ms": 60000})])
        self.assertEqual(hist.state["clips"]["c1"]["duration_ms"], 60000)

    def test_split_herite_de_la_borne(self):
        hist = self.hist_with_bound()
        hist.apply_batch("coupe", [Operation("clip.split", {
            "clip_id": "c1", "new_clip_id": "c2", "at_ms": 2000})])
        self.assertEqual(
            hist.state["clips"]["c2"]["source_duration_ms"], 5000)
        self.assertEqual(hist.state["clips"]["c2"]["source_in_ms"], 2000)
        # Le segment droit ne peut pas dépasser 3000 ms (2000+3000).
        with self.assertRaises(BatchFailed):
            hist.apply_batch("trop", [Operation("clip.trim", {
                "clip_id": "c2", "duration_ms": 3001})])

    def test_borne_invalide_refusee(self):
        for bad in (0, -1, True, "5000"):
            with self.subTest(bad=bad):
                with self.assertRaises(Exception):
                    Operation("clip.trim", {
                        "clip_id": "c1", "source_duration_ms": bad})


class McpClipTrimMove(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bundle = make_bundle(self.tmp.name)
        self.server = McpServer(self.tmp.name, ["quantum:yourcut:write"])
        self.addCleanup(self.server.close)
        self.server.handle({"jsonrpc": "2.0", "id": 0,
                            "method": "initialize",
                            "params": {"protocolVersion": "2025-06-18",
                                       "clientInfo": {"name": "test"}}})
        self._id = 0

    def call(self, name, arguments):
        self._id += 1
        response = self.server.handle({
            "jsonrpc": "2.0", "id": self._id, "method": "tools/call",
            "params": {"name": name, "arguments": arguments}})
        result = response["result"]
        return result["structuredContent"], result["isError"]

    def bundle_doc(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))

    def bundle_clip(self, clip_id):
        doc = self.bundle_doc()
        return next(c for c in doc["timelines"][0]["clips"]
                    if c["id"] == clip_id)

    def cli_approve(self, ident):
        pending = json.loads(
            (Path(self.tmp.name) / ".yourcut-mcp" / "pending"
             / f"{ident}.json").read_text(encoding="utf-8"))
        exact = pending.get("plan_hash") or pending["action_hash"]
        proc = subprocess.run(
            [sys.executable, "-m", "yourcut.mcp.approve",
             "--root", self.tmp.name, "approve", ident,
             "--hash", exact],
            capture_output=True, text=True, encoding="utf-8",
            cwd=REPO, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)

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
        payload, is_error = self.call(tool, args)
        self.assertTrue(is_error, tool)
        self.assertEqual(payload["error"]["code"],
                         "plan_not_approved", tool)
        self.assertEqual(self.bundle_doc()["revision"], revision)
        self.cli_approve(preview["plan_id"])
        payload, is_error = self.call(tool, args)
        self.assertFalse(is_error, payload)
        self.assertEqual(payload["result_revision"], revision + 1)
        payload, is_error = self.call(tool, args)
        self.assertFalse(is_error)
        self.assertTrue(payload["replayed"])
        self.assertEqual(self.bundle_doc()["revision"], revision + 1)

    def test_boucle_trim_move_borne_undo_redo(self):
        # 139 raccourcir + pose de la borne média (5000 ms).
        self.approve_and_apply(
            3,
            [{"op": "clip.trim", "params": {
                "clip_id": "clip_1", "duration_ms": 3000,
                "source_duration_ms": 5000}}],
            "yourcut.clip_trim",
            {"clip_id": "clip_1", "duration_ms": 3000,
             "source_duration_ms": 5000},
            "trim-1")
        clip = self.bundle_clip("clip_1")
        self.assertEqual(clip["duration_ticks"], 3000 * TPM)
        self.assertEqual(clip["source_duration_ticks"], 5000 * TPM)

        # 140 allonger jusqu'à la borne exacte.
        self.approve_and_apply(
            4,
            [{"op": "clip.trim", "params": {
                "clip_id": "clip_1", "duration_ms": 5000}}],
            "yourcut.clip_trim",
            {"clip_id": "clip_1", "duration_ms": 5000},
            "trim-2")
        self.assertEqual(self.bundle_clip("clip_1")["duration_ticks"],
                         5000 * TPM)

        # Au-delà de la borne : refus dès l'aperçu, rien appliqué.
        payload, is_error = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo", "expected_revision": 5,
            "operations": [{"op": "clip.trim", "params": {
                "clip_id": "clip_1", "duration_ms": 5001}}]})
        self.assertTrue(is_error, payload)
        self.assertEqual(self.bundle_doc()["revision"], 5)
        self.assertEqual(self.bundle_clip("clip_1")["duration_ticks"],
                         5000 * TPM)

        # 138 rogner la tête (source_in) + raccourcir en un lot :
        # source_in 1000 + durée 4000 = borne exacte, accepté.
        self.approve_and_apply(
            5,
            [{"op": "clip.trim", "params": {
                "clip_id": "clip_1", "source_in_ms": 1000,
                "duration_ms": 4000}}],
            "yourcut.clip_trim",
            {"clip_id": "clip_1", "source_in_ms": 1000,
             "duration_ms": 4000},
            "trim-3")
        clip = self.bundle_clip("clip_1")
        self.assertEqual(clip["source_in_ticks"], 1000 * TPM)
        self.assertEqual(clip["duration_ticks"], 4000 * TPM)
        self.assertEqual(clip["source_duration_ticks"], 5000 * TPM)

        # 135 déplacer sur V2 après clip_2.
        self.approve_and_apply(
            6,
            [{"op": "clip.move", "params": {
                "clip_id": "clip_1", "track_id": "V2",
                "start_ms": 4000}}],
            "yourcut.clip_move",
            {"clip_id": "clip_1", "track_id": "V2", "start_ms": 4000},
            "move-1")
        clip = self.bundle_clip("clip_1")
        self.assertEqual((clip["track"], clip["start_ticks"]),
                         ("V2", 4000 * TPM))

        # Aller-retour bundle <-> état : borne préservée exactement.
        doc = self.bundle_doc()
        state = derive_state(doc)
        self.assertEqual(state["clips"]["clip_1"]["source_duration_ms"],
                         5000)
        merged = _merge_state_into_doc(doc, state, 7, "aller-retour")
        self.assertEqual(derive_state(merged), state)

        # Undo approuvé du déplacement, puis redo approuvé.
        for tool, revision, expected in (
                ("yourcut.history_undo", 7, ("V1", 0)),
                ("yourcut.history_redo", 8, ("V2", 4000 * TPM))):
            args = {"project_id": "yc_demo",
                    "expected_revision": revision,
                    "idempotency_key": f"{tool}-{revision}"}
            payload, is_error = self.call(tool, args)
            self.assertTrue(is_error, payload)
            self.assertEqual(payload["error"]["code"],
                             "approval_required")
            request_id = payload["error"]["approval_request_id"]
            self.cli_approve(request_id)
            payload, is_error = self.call(
                tool, {**args, "approval_request_id": request_id})
            self.assertFalse(is_error, payload)
            self.assertEqual(payload["result_revision"], revision + 1)
            clip = self.bundle_clip("clip_1")
            self.assertEqual((clip["track"], clip["start_ticks"]),
                             expected)
            # La borne survit à undo/redo.
            self.assertEqual(clip["source_duration_ticks"], 5000 * TPM)


if __name__ == "__main__":
    unittest.main()
