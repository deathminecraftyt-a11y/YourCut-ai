"""Lot21 automatisation (2026-12-27) — appel MCP réel, persistance.

1002 raccourcis, 1008 API import (asset_import+asset_probe),
1010 automatisation rendus (render_create+job_status),
1014 organisation, 1016 sauvegardes, 1017 tâches répétitives,
1018 déclencheurs, 1020 workflows, 1025 journal.
Limites honnêtes : magasin local par projet ; organisation =
plan persisté sans déplacement appliqué ; sauvegarde = politique
+ rétention sans suppression ; tâche/déclencheur/workflow
persistés, exécution toujours soumise à approbation (pas de
planificateur système branché).
"""
import base64
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.asset_import import deposit
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR4nGNg"
    "AAIAAAUAAXpeqz8AAAAASUVORK5CYII=")
NEW_TOOLS = {
    "yourcut.shortcuts_validate", "yourcut.automation_organize_plan",
    "yourcut.automation_backup_policy",
    "yourcut.automation_recurring_create",
    "yourcut.automation_trigger_create",
    "yourcut.automation_workflow_validate",
    "yourcut.automation_log_list"}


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
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo lot21", "revision": 3,
        "parent_revision_hash": "sha256:" + "0" * 64,
        "generator": "test",
        "settings": {"width": 180, "height": 320,
                     "fps": {"num": 30, "den": 1},
                     "color": {"working": "rec709", "output": "rec709"},
                     "language": "fr",
                     "export_preset": "yourcut-shorts"},
        "documents": [],
        "assets": [{"id": "asset_1", "kind": "video",
                    "created_month": "2026-12",
                    "sha256": hashlib.sha256(
                        src.read_bytes()).hexdigest(),
                    "paths": ["media/clip1.mp4"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [
                           {"id": "clip_1", "track": "V1",
                            "asset": "asset_1", "start_ticks": 0,
                            "source_in_ticks": 0,
                            "duration_ticks": TICKS, "speed": 1,
                            "effects": [], "gain_db": 0}]}],
        "effects": [],
        "captions": [{"id": "cap_1", "language": "fr", "cues": [
            {"id": "cue_1", "start_ticks": int(0.1 * TICKS),
             "end_ticks": int(0.9 * TICKS), "text": "Bonjour"}]}],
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
class LotWave21Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.bundle = make_bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args, srv=None):
        r = (srv or self.srv).handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        return r["result"]["structuredContent"], r["result"]["isError"]

    def write(self, name, args, key, revision=3):
        args = {"project_id": "yc_demo",
                "expected_revision": revision,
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

    def test_automatisation_bout_en_bout(self):
        listed = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                                  "method": "tools/list",
                                  "params": {}})
        names = {t["name"] for t in listed["result"]["tools"]}
        self.assertTrue(NEW_TOOLS <= names, NEW_TOOLS - names)

        # 1002 : raccourcis valides persistés, puis conflit refusé.
        ok = self.write("yourcut.shortcuts_validate", {
            "bindings": [{"command_id": "export.open",
                          "shortcut": "Ctrl+Shift+E"},
                         {"command_id": "clip.split",
                          "shortcut": "ctrl + k"}],
            "reserved": ["Ctrl+Q"]}, "w21-sc1")
        self.assertTrue(ok["ok"] and ok["persisted"], ok)
        self.assertEqual(ok["shortcuts"][0]["shortcut"],
                         "ctrl+shift+e")
        bad = self.write("yourcut.shortcuts_validate", {
            "bindings": [{"command_id": "a.x", "shortcut": "Ctrl+Q"},
                         {"command_id": "b.y", "shortcut": "ctrl+q"}],
            "reserved": ["Ctrl+Q"]},
            "w21-sc2")
        self.assertFalse(bad["ok"] or bad["persisted"], bad)
        self.assertEqual(len(bad["conflicts"]), 2, bad)
        # Persistance intacte malgré le refus.
        self.assertEqual(bad["shortcuts"], ok["shortcuts"])

        # 1014 : plan d'organisation sur l'asset réel du bundle.
        plan = self.write("yourcut.automation_organize_plan", {},
                          "w21-org")
        self.assertEqual(plan["plan"], [{
            "asset_id": "asset_1", "target_folder": "video/2026-12",
            "current_folder": None, "needs_move": True}], plan)
        self.assertFalse(plan["applied"])

        # 1016 : politique sauvegarde + rétention, rien supprimé.
        policy = self.write("yourcut.automation_backup_policy", {
            "interval_s": 3600, "keep_last": 2, "keep_named": True,
            "snapshots": [
                {"snapshot_id": "snap_1", "created_at": 10},
                {"snapshot_id": "snap_2", "created_at": 20,
                 "named": True},
                {"snapshot_id": "snap_3", "created_at": 30},
                {"snapshot_id": "snap_4", "created_at": 40}]},
            "w21-backup")
        self.assertEqual(policy["retention"]["keep"],
                         ["snap_4", "snap_3", "snap_2"], policy)
        self.assertEqual(policy["retention"]["drop_candidates"],
                         ["snap_1"], policy)

        # 1017 : tâche répétitive, occurrences exactes.
        task = self.write("yourcut.automation_recurring_create", {
            "name": "Rendu nuit", "action": "yourcut.render_create",
            "interval_s": 3600, "start_epoch": 1000000}, "w21-rec")
        self.assertEqual(task["next_runs"],
                         [1003600, 1007200, 1010800], task)
        self.assertTrue(task["approval_required_before_run"])

        # 1018 : déclencheur + correspondance d'exemple.
        trig = self.write("yourcut.automation_trigger_create", {
            "event": "asset_imported",
            "action": "yourcut.media_organize",
            "conditions": {"kind": "video"},
            "sample_event": {"type": "asset_imported",
                             "kind": "video"}}, "w21-trig")
        self.assertTrue(trig["sample_matched"], trig)

        # 1020 : workflow valide persisté, cycle refusé.
        wf = self.write("yourcut.automation_workflow_validate", {
            "name": "Import puis rendu",
            "steps": [
                {"step_id": "rendu", "action": "yourcut.render_create",
                 "depends_on": ["sonde"]},
                {"step_id": "sonde", "action": "yourcut.asset_probe"}]},
            "w21-wf1")
        self.assertTrue(wf["valid"] and wf["persisted"], wf)
        self.assertEqual(wf["order"], ["sonde", "rendu"], wf)
        cycle = self.write("yourcut.automation_workflow_validate", {
            "name": "Cycle",
            "steps": [
                {"step_id": "a", "action": "yourcut.asset_probe",
                 "depends_on": ["b"]},
                {"step_id": "b", "action": "yourcut.asset_probe",
                 "depends_on": ["a"]}]}, "w21-wf2")
        self.assertFalse(cycle["valid"] or cycle["persisted"], cycle)

        # 1008 : API import réelle (dépôt confiné -> asset_import
        # approuvé -> asset_probe).
        png = Path(self.tmp.name) / "photo.png"
        png.write_bytes(PNG_1PX)
        deposited = deposit(self.root, "yc_demo", png)
        imported = self.write("yourcut.asset_import", {
            "asset_id": deposited["asset_id"],
            "kind": deposited["kind"],
            "sha256": deposited["sha256"]}, "w21-import")
        self.assertNotIn("error", imported)
        probe, is_err = self.call("yourcut.asset_probe", {
            "project_id": "yc_demo",
            "asset_id": deposited["asset_id"]})
        self.assertFalse(is_err, probe)
        self.assertIn(deposited["asset_id"], json.dumps(probe))

        # 1010 : automatisation des rendus = render_create approuvé
        # suivi par job_status jusqu'à succès, artefact réel.
        revision = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))["revision"]
        started = self.write("yourcut.render_create", {
            "preset_id": "yourcut-shorts", "width": 180,
            "height": 320}, "w21-render", revision=revision)
        job_id = started["job_id"]
        deadline = time.time() + 60
        while time.time() < deadline:
            status, is_err = self.call("yourcut.job_status",
                                       {"job_id": job_id})
            self.assertFalse(is_err, status)
            if status["status"] in ("succeeded", "failed",
                                    "cancelled"):
                break
            time.sleep(0.1)
        self.assertEqual(status["status"], "succeeded", status)
        artifact = status["result"]["artifact"]
        self.assertTrue((self.bundle / "exports"
                         / f"{artifact['render_id']}.mp4").is_file())

        # 1025 : journal persisté, filtre + résumé, relu après
        # redémarrage du serveur (persistance prouvée).
        self.srv.close()
        srv2 = McpServer(self.root, scopes=["quantum:yourcut:read"])
        self.addCleanup(srv2.close)
        srv2.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                     "params": {"protocolVersion": "2025-06-18"}})
        log, is_err = self.call("yourcut.automation_log_list",
                                {"project_id": "yc_demo"}, srv=srv2)
        self.assertFalse(is_err, log)
        self.assertEqual(log["total"], 8, log)
        self.assertEqual(log["summary"]["by_status"],
                         {"committed": 6, "aborted": 2}, log)
        aborted, _ = self.call("yourcut.automation_log_list", {
            "project_id": "yc_demo", "status": "aborted"}, srv=srv2)
        self.assertEqual(aborted["total"], 2, aborted)
        by_tool, _ = self.call("yourcut.automation_log_list", {
            "project_id": "yc_demo",
            "tool": "yourcut.automation_workflow_validate"}, srv=srv2)
        self.assertEqual(by_tool["total"], 2, by_tool)
        store = json.loads((self.root / ".yourcut-automation.json")
                           .read_text(encoding="utf-8"))
        entry = store["projects"]["yc_demo"]
        self.assertEqual(len(entry["recurring"]), 1)
        self.assertEqual(len(entry["triggers"]), 1)
        self.assertEqual(len(entry["workflows"]), 1)
        self.assertEqual(entry["backup_policy"]["interval_s"], 3600)


if __name__ == "__main__":
    unittest.main()
