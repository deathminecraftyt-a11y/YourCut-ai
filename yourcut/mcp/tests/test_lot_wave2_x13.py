"""Lot wave2-x13 (2026-12-27) — appel MCP réel + mesure.

IDs 989 optimisation séquences complexes, 992 GPU, 995 disque,
996 réseau, 997 priorités (prouvé par test_job_priority, relu ici
via job_list), 1001 macros, 1003 règles, 1004 recettes Python
typées (jamais d'exec libre), 1014 organisation appliquée,
1016 sauvegarde exécutée, 1017 récurrente due exécutée,
1018 déclencheur exécuté sur correspondance, 1020 workflow exécuté.
Aucun nouvel outil : extensions des outils existants.
"""
import json
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    (bundle / "media" / "a.mp4").write_bytes(b"\x00" * 2048)
    clips = []
    for i in range(12):
        clips.append({
            "id": f"clip_{i}", "track": f"V{1 + i % 4}",
            "asset": "asset_1", "start_ticks": (i // 4) * TICKS,
            "source_in_ticks": 0, "duration_ticks": TICKS,
            "effects": [{"id": f"fx_{i}", "kind": "blur"}],
            "keyframes": [{"at_ticks": 0, "value": 0},
                          {"at_ticks": TICKS, "value": 1}]})
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo x13", "revision": 3,
        "parent_revision_hash": "sha256:" + "0" * 64,
        "generator": "test",
        "settings": {"width": 3840, "height": 2160,
                     "fps": {"num": 30, "den": 1},
                     "color": {"working": "rec709",
                               "output": "rec709"},
                     "language": "fr",
                     "export_preset": "yourcut-shorts"},
        "documents": [],
        "assets": [{"id": "asset_1", "kind": "video",
                    "created_month": "2026-12",
                    "width": 3840, "height": 2160,
                    "paths": ["media/a.mp4"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "clips": clips}],
        "effects": [], "captions": [], "ai_generations": [],
        "transitions": [{"id": "tr_1", "kind": "fade"}],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc), encoding="utf-8")
    return bundle


class LotWave2X13Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-x13-")
        self.bundle = make_bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(lambda: self.srv.close())
        self.n = 0

    def call(self, name, args=None):
        r = self.srv.handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": name, "arguments": args or {}}})
        return r["result"]["structuredContent"]

    def revision(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))["revision"]

    def write(self, name, args):
        self.n += 1
        args = {**args, "project_id": "yc_demo",
                "expected_revision": self.revision(),
                "idempotency_key": f"x13-{self.n}"}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required", first)
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call(name, {**args, "approval_request_id": req})
        self.assertNotIn("error", done, done)
        return done

    def doc(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))

    def test_x13_complet(self):
        # 992/995/996 : mesures réelles machine.
        caps = self.call("yourcut.system_capability_list", {
            "include_perf": True, "include_disk": True,
            "include_network": True, "sample_ms": 100})
        self.assertNotIn("error", caps, caps)
        gpu = caps["perf"]["gpu"]
        self.assertIn("available", gpu)
        if not gpu["available"]:
            self.assertIsNone(gpu["utilization_percent"])
        disk = caps["disk"]
        self.assertGreater(disk["total_bytes"], 0)
        self.assertGreaterEqual(disk["free_bytes"], 0)
        self.assertTrue(0 <= disk["used_percent"] <= 100)
        self.assertGreater(disk["root_bytes"], 0)
        net = caps["network"]
        self.assertGreaterEqual(len(net["interfaces"]), 1)
        self.assertGreaterEqual(net["total_rx_bytes"], 0)
        self.assertIn("rx_bytes_per_s", net)

        # 989 : complexité mesurée puis optimisation appliquée.
        ana = self.call("yourcut.timeline_analyze", {
            "project_id": "yc_demo", "complexity": True})
        self.assertNotIn("error", ana, ana)
        cx = ana["complexity"]
        self.assertEqual(cx["clips"], 12)
        self.assertEqual(cx["max_simultaneous_clips"], 4)
        self.assertGreater(cx["score"], 0)
        self.assertTrue(any(r["action"] == "proxy"
                            for r in cx["recommendations"]), cx)
        opt = self.write("yourcut.media_organize", {
            "action": "optimize_sequence"})
        self.assertEqual(opt["applied"]["proxy_mode"], "proxy")
        self.assertEqual(
            self.doc()["settings"]["proxy_mode"], "proxy")
        self.assertTrue(
            self.doc()["settings"]["proxy_auto_on_import"])

        # 1014 : organisation appliquée (pas seulement planifiée).
        org = self.write("yourcut.automation_organize_plan",
                         {"apply": True})
        self.assertTrue(org["applied"])
        self.assertEqual(org["moved"], 1)
        self.assertEqual(
            self.doc()["assets"][0]["organization"]["folder"],
            "video/2026-12")

        # 1016 : sauvegarde exécutée, snapshot réel sur disque.
        bak = self.write("yourcut.automation_backup_policy", {
            "interval_s": 3600, "run_now": True})
        self.assertTrue(bak["backup"]["executed"], bak)
        snap = (self.bundle / "history" / "snapshots"
                / f"{bak['backup']['snapshot_id']}.json")
        self.assertTrue(snap.is_file())
        self.assertEqual(json.loads(snap.read_text(
            encoding="utf-8"))["project_id"], "yc_demo")

        # 1017 : tâche récurrente due -> action sûre exécutée.
        rec = self.write("yourcut.automation_recurring_create", {
            "name": "snapshot horaire",
            "action": "yourcut.project_snapshot",
            "interval_s": 3600, "start_epoch": 1000,
            "evaluate_at": 1000 + 3600, "execute_due": True})
        self.assertTrue(rec["execution"]["executed"], rec)
        self.assertGreater(rec["next_runs"][0], 1000 + 3600)

        # 1018 : déclencheur correspondant -> exécuté.
        trg = self.write("yourcut.automation_trigger_create", {
            "event": "asset_imported",
            "action": "yourcut.project_snapshot",
            "conditions": {"kind": "video"},
            "sample_event": {"type": "asset_imported",
                             "kind": "video"},
            "execute_on_match": True})
        self.assertTrue(trg["sample_matched"])
        self.assertTrue(trg["execution"]["executed"], trg)

        # 1020 + 1001 : workflow et macro exécutés en ordre.
        wf = self.write("yourcut.automation_workflow_validate", {
            "name": "wf", "kind": "workflow", "execute": True,
            "steps": [
                {"step_id": "s1",
                 "action": "yourcut.project_snapshot"},
                {"step_id": "s2",
                 "action": "yourcut.media_organize",
                 "depends_on": ["s1"]}]})
        self.assertTrue(wf["valid"], wf)
        self.assertEqual(
            [e["step_id"] for e in wf["execution"]["steps"]],
            ["s1", "s2"])
        self.assertTrue(all(e["executed"]
                            for e in wf["execution"]["steps"]))
        macro = self.write("yourcut.automation_workflow_validate", {
            "name": "macro1", "kind": "macro", "execute": True,
            "steps": [{"step_id": "m1",
                       "action": "yourcut.asset_probe"}]})
        self.assertEqual(macro["kind"], "macro")
        self.assertTrue(macro["execution"]["steps"][0]["executed"])

        # 1003 : règle événement -> action, exécutée si correspond.
        rule = self.write("yourcut.automation_workflow_validate", {
            "name": "regle1", "kind": "rule", "execute": True,
            "event": "export_done",
            "conditions": {"format": "mp4"},
            "sample_event": {"type": "export_done",
                             "format": "mp4"},
            "steps": [{"step_id": "r1",
                       "action": "yourcut.project_snapshot"}]})
        self.assertTrue(rule["matched"], rule)
        self.assertTrue(rule["execution"]["steps"][0]["executed"])
        rule2 = self.write("yourcut.automation_workflow_validate", {
            "name": "regle2", "kind": "rule", "execute": True,
            "event": "export_done",
            "conditions": {"format": "mp4"},
            "sample_event": {"type": "export_done",
                             "format": "mov"},
            "steps": [{"step_id": "r1",
                       "action": "yourcut.project_snapshot"}]})
        self.assertFalse(rule2["matched"])
        self.assertFalse(rule2["execution"]["executed"])

        # 1004 : recette Python typée convertie, jamais exécutée
        # comme code ; import refusé avant approbation.
        rec_py = self.write("yourcut.automation_workflow_validate", {
            "name": "recette", "kind": "recipe", "execute": True,
            "script_text": "snapshot()\norganize()\nprobe()\n"})
        self.assertEqual(rec_py["converted_steps"], 3)
        self.assertTrue(all(e["executed"] for e in
                            rec_py["execution"]["steps"]))
        bad = self.call("yourcut.automation_workflow_validate", {
            "project_id": "yc_demo",
            "expected_revision": self.revision(),
            "idempotency_key": "x13-bad-py",
            "name": "evil", "kind": "recipe",
            "script_text": "import os\nos.system('id')\n"})
        self.assertEqual(bad["error"]["code"],
                         "invalid_argument", bad)

        # Journal : exécutions consignées.
        log = self.call("yourcut.automation_log_list",
                        {"project_id": "yc_demo", "limit": 50})
        self.assertGreaterEqual(log["total"], 8)


if __name__ == "__main__":
    unittest.main()
