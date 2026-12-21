"""Non-régression tâche 8b : ``source_in`` porté de bout en bout.

Bug tâche 8 : ``clip.split`` créait le segment droit avec
``source_in_ticks = 0`` (état noyau sans offset source, merge MCP
initialisant 0), donc le rendu MCP rejouait le début du plan coupé.

Couvre : split noyau (offset parent + coupe, double split, état
legacy sans champ), clip.add/clip.trim ``source_in_ms``, pont bundle
derive/merge aller-retour, vitesse rationnelle portée et source non alignée
ms, schéma MCP clip_trim, rejeu d'un journal d'avant le champ
(hash proposé legacy), moteurs silences/scènes (segments source
exacts après application du lot).

Lancer : python3 -m unittest yourcut.mcp.tests.test_split_source_in -v
"""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from yourcut.core.journal import ZERO_HASH, _event_hash
from yourcut.core.operations import (
    AtomicHistory, Operation, OperationValidationError)
from yourcut.engines._timeline_ops import (
    TimelineApplyError, ripple_remove_ranges, split_at_boundaries)
from yourcut.mcp.agent_loop import (
    AgentLoopError, _merge_state_into_doc, derive_state)
from yourcut.mcp.server import WRITE_TOOL_SPECS
from yourcut.mcp.write_path import (
    WritePath, mint_approval_proof, project_state_for_plan,
    _projection_hash)

TPM = 254_016_000  # ticks par milliseconde


def doc_with_clip(source_in_ms=500, speed=1, start_ms=2000, dur_ms=4000):
    return {
        "revision": 1,
        "timelines": [{"id": "tl_1", "clips": [{
            "id": "clip_a", "track": "V1", "asset": "asset_a",
            "start_ticks": start_ms * TPM,
            "duration_ticks": dur_ms * TPM,
            "source_in_ticks": source_in_ms * TPM,
            "speed": speed, "effects": [], "gain_db": 0}]}],
        "captions": [], "effects": [],
    }


class CoreSplitSourceIn(unittest.TestCase):
    def test_split_carries_parent_offset_plus_cut(self):
        hist = AtomicHistory(derive_state(doc_with_clip()))
        hist.apply_batch("split", [Operation("clip.split", {
            "clip_id": "clip_a", "new_clip_id": "clip_a2", "at_ms": 4000})])
        clips = hist.state["clips"]
        self.assertEqual(clips["clip_a"]["source_in_ms"], 500)
        # 500 (parent) + 2000 (décalage timeline de la coupe).
        self.assertEqual(clips["clip_a2"]["source_in_ms"], 2500)
        self.assertEqual(
            (clips["clip_a2"]["start_ms"], clips["clip_a2"]["duration_ms"]),
            (4000, 2000))

    def test_double_split_and_undo(self):
        hist = AtomicHistory()
        hist.apply_batch("base", [Operation("clip.add", {
            "clip_id": "c1", "track_id": "V1", "asset_id": "a1",
            "start_ms": 0, "duration_ms": 6000, "source_in_ms": 1000})])
        hist.apply_batch("coupes", [
            Operation("clip.split", {"clip_id": "c1",
                                     "new_clip_id": "c2", "at_ms": 2000}),
            Operation("clip.split", {"clip_id": "c2",
                                     "new_clip_id": "c3", "at_ms": 4500}),
        ])
        clips = hist.state["clips"]
        self.assertEqual(
            [clips[c]["source_in_ms"] for c in ("c1", "c2", "c3")],
            [1000, 3000, 5500])
        hist.undo()
        self.assertEqual(set(hist.state["clips"]), {"c1"})
        hist.redo()
        self.assertEqual(hist.state["clips"]["c3"]["source_in_ms"], 5500)

    def test_legacy_state_without_field_splits_from_zero(self):
        legacy = {"clips": {"c1": {
            "track_id": "V1", "asset_id": "a1", "start_ms": 1000,
            "duration_ms": 4000, "gain_db": 0.0}},
            "captions": {}, "effects": {}}
        hist = AtomicHistory(legacy)
        hist.apply_batch("split", [Operation("clip.split", {
            "clip_id": "c1", "new_clip_id": "c2", "at_ms": 3000})])
        self.assertEqual(hist.state["clips"]["c1"]["source_in_ms"], 0)
        self.assertEqual(hist.state["clips"]["c2"]["source_in_ms"], 2000)

    def test_add_default_zero_and_trim_source(self):
        hist = AtomicHistory()
        hist.apply_batch("base", [Operation("clip.add", {
            "clip_id": "c1", "track_id": "V1", "asset_id": "a1",
            "start_ms": 0, "duration_ms": 4000})])
        self.assertEqual(hist.state["clips"]["c1"]["source_in_ms"], 0)
        # Trim de tête explicite : bord + durée + source avancent.
        hist.apply_batch("tête", [Operation("clip.trim", {
            "clip_id": "c1", "start_ms": 500, "duration_ms": 3500,
            "source_in_ms": 500})])
        clip = hist.state["clips"]["c1"]
        self.assertEqual(
            (clip["start_ms"], clip["duration_ms"], clip["source_in_ms"]),
            (500, 3500, 500))

    def test_invalid_source_in_refused(self):
        for kind, params in (
                ("clip.add", {"clip_id": "c1", "track_id": "V1",
                              "asset_id": "a1", "start_ms": 0,
                              "duration_ms": 10, "source_in_ms": -1}),
                ("clip.add", {"clip_id": "c1", "track_id": "V1",
                              "asset_id": "a1", "start_ms": 0,
                              "duration_ms": 10, "source_in_ms": True}),
                ("clip.trim", {"clip_id": "c1", "source_in_ms": 1.5})):
            with self.subTest(kind=kind, params=params):
                with self.assertRaises(OperationValidationError):
                    Operation(kind, params)


class BundleBridgeSourceIn(unittest.TestCase):
    def test_derive_merge_roundtrip_after_split(self):
        doc = doc_with_clip()
        hist = AtomicHistory(derive_state(doc))
        hist.apply_batch("split", [Operation("clip.split", {
            "clip_id": "clip_a", "new_clip_id": "clip_a2", "at_ms": 4000})])
        merged = _merge_state_into_doc(doc, hist.state, 2, "split")
        clips = {c["id"]: c for c in merged["timelines"][0]["clips"]}
        self.assertEqual(clips["clip_a"]["source_in_ticks"], 500 * TPM)
        self.assertEqual(clips["clip_a2"]["source_in_ticks"], 2500 * TPM)
        # Aller-retour : re-dériver le bundle fusionné redonne l'état.
        self.assertEqual(derive_state(merged), hist.state)

    def test_speed_rationnelle_portee_illisible_refusee(self):
        # Vitesse != 1 portée en rationnel réduit (clip.set_speed,
        # 2026-12-22) : nombre décimal exact ou {num, den}.
        for speed, attendu in ((2, {"num": 2, "den": 1}),
                               (0.5, {"num": 1, "den": 2}),
                               ({"num": 6, "den": 4},
                                {"num": 3, "den": 2}),
                               (1, {"num": 1, "den": 1}),
                               (1.0, {"num": 1, "den": 1}),
                               ({"num": 3, "den": 3},
                                {"num": 1, "den": 1})):
            with self.subTest(speed=speed):
                state = derive_state(doc_with_clip(speed=speed))
                self.assertEqual(state["clips"]["clip_a"]["speed"],
                                 attendu)
        # Illisible ou hors bornes du rendu : refus honnête.
        for speed in ("vite", 0, -1, 16, 0.01, {"num": 1, "den": 0},
                      {"num": "2", "den": 1}, True, None):
            with self.subTest(speed=speed):
                with self.assertRaises(AgentLoopError) as ctx:
                    derive_state(doc_with_clip(speed=speed))
                self.assertEqual(ctx.exception.code, "write_not_available")

    def test_non_ms_aligned_source_in_refused(self):
        doc = doc_with_clip()
        doc["timelines"][0]["clips"][0]["source_in_ticks"] += 1
        with self.assertRaises(AgentLoopError):
            derive_state(doc)

    def test_clip_trim_schema_exposes_source_in(self):
        spec = {s["name"]: s for s in WRITE_TOOL_SPECS}["yourcut.clip_trim"]
        self.assertIn("source_in_ms",
                      spec["inputSchema"]["properties"])


class LegacyJournalReplay(unittest.TestCase):
    """Journal écrit avant source_in_ms : hash proposé sans le champ."""

    def test_restart_replays_legacy_proposed_hash(self):
        key = b"test-approval-key-0123456789ab"
        ops = [{"op": "clip.add", "params": {
                    "clip_id": "c1", "track_id": "V1", "asset_id": "a1",
                    "start_ms": 0, "duration_ms": 4000,
                    "source_in_ms": 500}},
               {"op": "clip.split", "params": {
                    "clip_id": "c1", "new_clip_id": "c2", "at_ms": 1500}}]
        with tempfile.TemporaryDirectory() as tmp:
            journal = Path(tmp) / "journal.jsonl"
            wp = WritePath(journal, approval_key=key)
            wp.register_project("proj-1", revision=7)
            preview = wp.plan_preview("proj-1", 7, ops, actor_id="agent")
            proof = mint_approval_proof(
                key, plan_id=preview["plan_id"],
                plan_hash=preview["plan_hash"], project_id="proj-1",
                approver_id="user:test",
                expires_at=datetime.fromisoformat(preview["expires_at"]),
                approval_level=preview.get("approval_level", "plan"))
            wp.approve(preview["plan_id"], preview["plan_hash"],
                       approver_id="user:test", proof=proof)
            wp.apply("proj-1", preview["plan_id"], preview["plan_hash"],
                     7, ops, idempotency_key="k1", actor_id="agent")
            state = wp.project_state("proj-1")["state"]
            self.assertEqual(state["clips"]["c2"]["source_in_ms"], 2000)

            # Réécrire le journal comme l'ancien code : proposed hash
            # sans source_in_ms, chaîne de hash recalculée.
            legacy = project_state_for_plan(state)
            for clip in legacy["clips"].values():
                clip.pop("source_in_ms", None)
            records = [json.loads(line) for line in
                       journal.read_text(encoding="utf-8").splitlines()
                       if line.strip()]
            prev = ZERO_HASH
            for rec in records:
                if rec["type"] == "tx.prepared":
                    rec["payload"]["proposed_state_hash"] = \
                        _projection_hash(legacy)
                rec["prev_hash"] = prev
                rec["event_hash"] = _event_hash(rec)
                prev = rec["event_hash"]
            journal.write_text(
                "".join(json.dumps(r, ensure_ascii=False) + "\n"
                        for r in records), encoding="utf-8")

            restarted = WritePath(journal, approval_key=key)
            replayed = restarted.project_state("proj-1")
            self.assertEqual(replayed["revision"], 8)
            self.assertEqual(
                replayed["state"]["clips"]["c2"]["source_in_ms"], 2000)


class EnginesTimelineSourceIn(unittest.TestCase):
    def state(self):
        return {"clips": {
            "clip1": {"track_id": "v1", "asset_id": "asset1",
                      "start_ms": 1000, "duration_ms": 10000,
                      "source_in_ms": 500, "gain_db": -3.0},
            "clip2": {"track_id": "v1", "asset_id": "asset2",
                      "start_ms": 11000, "duration_ms": 4000,
                      "source_in_ms": 0, "gain_db": 0.0}},
            "captions": {}, "effects": {}}

    def test_ripple_segments_carry_exact_source(self):
        # Fenêtre source [500, 10500) ; coupes tête + intérieur.
        result = ripple_remove_ranges(
            self.state(), "clip1", [(500, 1000), (2500, 4000)])
        hist = AtomicHistory(self.state())
        hist.apply_batch("silences", list(result.operations))
        clips = hist.state["clips"]
        for seg in result.segment_map:
            clip = clips[seg["clip_id"]]
            self.assertEqual(clip["source_in_ms"], seg["source_start_ms"])
            self.assertEqual(clip["start_ms"], seg["timeline_start_ms"])
            self.assertEqual(clip["duration_ms"], seg["duration_ms"])
        self.assertEqual(result.unverified, ())

    def test_split_boundaries_carry_exact_source(self):
        result = split_at_boundaries(self.state(), "clip1", [3500, 7000])
        hist = AtomicHistory(self.state())
        hist.apply_batch("scènes", list(result.operations))
        clips = hist.state["clips"]
        self.assertEqual(
            [clips[c]["source_in_ms"]
             for c in ("clip1", "clip1_s001", "clip1_s002")],
            [500, 3500, 7000])

    def test_explicit_offset_mismatch_refused(self):
        with self.assertRaises(TimelineApplyError):
            ripple_remove_ranges(self.state(), "clip1", [(500, 1000)],
                                 source_offset_ms=0)
        # Concordant : accepté.
        ripple_remove_ranges(self.state(), "clip1", [(500, 1000)],
                             source_offset_ms=500)


if __name__ == "__main__":
    unittest.main()
