"""Lot wave6 agents (2026-12-27) — IDs 659, 660, 661, 662,
664, 665. Appel MCP réel + mesure, 0 nouvel outil (169).

Chaque agent est EXÉCUTÉ après approbation signée sur un projet
test réel (vidéo à dominante orange + audio rafales/silence) et
produit un résultat vérifiable relu dans le bundle : timeline
persistée (659/660/661/662), artefacts hash relus, mesures
avant/après. 664 exécute ses contrôles (hash fichiers relus).
665 exécute séquentiellement les 5 rôles. Agents locaux
déterministes, aucun LLM/cloud revendiqué ; 663 captions refusé.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
FFMPEG = shutil.which("ffmpeg")


def _ff(*argv):
    subprocess.run([FFMPEG, "-y", "-v", "error", *argv], check=True,
                   capture_output=True, timeout=120)


@unittest.skipUnless(FFMPEG, "ffmpeg requis")
class LotWave6AgentsTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave6-")
        bundle = Path(self.root) / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        # Vidéo 6 s dominante orange (cast mesurable) + audio
        # rafales 0-2 s / silence 2-3,5 s / rafale 3,5-6 s.
        _ff("-f", "lavfi", "-i",
            "color=c=0xC08040:size=320x180:rate=10:duration=6",
            "-f", "lavfi", "-i",
            "aevalsrc=if(lt(t\\,2)+gte(t\\,3.5)\\,"
            "0.05*sin(2*PI*440*t)\\,0):s=16000:d=6",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest",
            str(bundle / "media" / "rush.mp4"))
        from yourcut.core.bundle import new_project
        doc = new_project(
            "Démo agents", project_id="yc_demo",
            settings={"width": 320, "height": 180,
                      "fps": {"num": 10, "den": 1}})
        doc["revision"] = 3
        doc["assets"] = [{
            "id": "asset_rush", "kind": "video",
            "paths": ["media/rush.mp4"],
            "sha256": hashlib.sha256(
                (bundle / "media" / "rush.mp4")
                .read_bytes()).hexdigest()}]
        doc["timelines"] = [{
            "id": "tl_1", "name": "Principal",
            "sequence_id": "tl_1", "clips": [{
                "id": "clip_1", "track": "V1",
                "asset": "asset_rush", "start_ticks": 0,
                "source_in_ticks": 0,
                "duration_ticks": 6 * TICKS, "speed": 1,
                "effects": [], "gain_db": 0}]}]
        doc["captions"] = [{"id": "cap_fr", "language": "fr",
                            "cues": [
            {"text": "bonjour le monde", "start_ticks": 0,
             "end_ticks": 2 * TICKS},
            {"text": "la montagne est belle",
             "start_ticks": int(3.5 * TICKS),
             "end_ticks": 6 * TICKS}]}]
        (bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        self.bundle = bundle
        self.revision = 3
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def doc(self):
        return json.loads((self.bundle / "yourcut.json")
                          .read_text(encoding="utf-8"))

    def agent(self, operation, key, **extra):
        args = {"project_id": "yc_demo", "platform": "youtube",
                "expected_revision": self.revision,
                "idempotency_key": key,
                "ai_operation": operation, **extra}
        first = self.call("yourcut.publish_metadata_generate",
                          args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{operation}: {first}")
        req = err["approval_request_id"]
        inbox = ApprovalInbox(Path(self.root))
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done = self.call("yourcut.publish_metadata_generate",
                         {**args, "approval_request_id": req})
        self.assertNotIn("error", done, f"{operation}: {done}")
        self.assertTrue(done["executed"], done)
        self.assertFalse(done["algorithm"]["llm"], done)
        for artifact in done["artifacts"]:
            path = self.bundle / "exports" / (
                artifact.get("file_name")
                or f"{artifact['artifact_id']}."
                   f"{artifact['format']}")
            self.assertTrue(path.is_file(), artifact)
            self.assertEqual(
                "sha256:" + hashlib.sha256(
                    path.read_bytes()).hexdigest(),
                artifact["sha256"])
        self.revision = self.doc()["revision"]
        return done

    def timeline(self, timeline_id):
        found = [t for t in self.doc()["timelines"]
                 if t["id"] == timeline_id]
        self.assertEqual(len(found), 1, timeline_id)
        return found[0]

    def test_169_outils_inchanges(self):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 9,
                             "method": "tools/list", "params": {}})
        self.assertEqual(len(r["result"]["tools"]), 169)

    def test_659_realisateur_decoupage_persiste(self):
        got = self.agent("agent_director_run", "wave6-659",
                         text="Vidéo courte dynamique")
        self.assertEqual(got["matrix_id"], 659, got)
        self.assertTrue(got["applied"], got)
        result = got["result"]
        self.assertEqual([a["act"] for a in result["acts"]],
                         ["accroche", "developpement",
                          "conclusion"])
        self.assertAlmostEqual(result["acts_cover_duration_s"],
                               result["duration_s"], places=2)
        clips = self.timeline(result["timeline_id"])["clips"]
        self.assertGreaterEqual(len(clips), 3)
        self.assertEqual({c["agent_act"] for c in clips},
                         {"accroche", "developpement",
                          "conclusion"})
        total = sum(c["duration_ticks"] for c in clips) / TICKS
        self.assertAlmostEqual(total, 6.0, places=2)

    def test_660_monteur_silences_retires(self):
        got = self.agent("agent_editor_run", "wave6-660",
                         asset_id="asset_rush")
        self.assertEqual(got["matrix_id"], 660, got)
        result = got["result"]
        self.assertGreaterEqual(len(result["silences"]), 1,
                                result)
        self.assertLess(result["duration_after_s"],
                        result["duration_before_s"], result)
        self.assertGreater(result["removed_s"], 0.5, result)
        self.assertEqual(result["max_gap_after_s"], 0.0, result)
        clips = self.timeline(result["timeline_id"])["clips"]
        self.assertGreaterEqual(len(clips), 2)

    def test_661_coloriste_balance_mesuree(self):
        got = self.agent("agent_colorist_run", "wave6-661",
                         asset_id="asset_rush")
        self.assertEqual(got["matrix_id"], 661, got)
        result = got["result"]
        self.assertGreater(result["channel_spread_before"], 40,
                           result)
        self.assertLess(result["channel_spread_after"],
                        result["channel_spread_before"] / 2,
                        result)
        clips = self.timeline(result["timeline_id"])["clips"]
        effects = {e["id"]: e for e in self.doc()["effects"]}
        for clip in clips:
            self.assertTrue(clip["effects"], clip)
            effect = effects[clip["effects"][-1]]
            self.assertEqual(effect["effect"], "color")
            self.assertIn("temperature", effect["params"])

    def test_662_sound_designer_mix_remesure(self):
        got = self.agent("agent_sound_design_run", "wave6-662",
                         asset_id="asset_rush")
        self.assertEqual(got["matrix_id"], 662, got)
        result = got["result"]
        self.assertLess(
            abs(result["rms_db_after"] - result["target_rms_db"]),
            abs(result["rms_db_before"]
                - result["target_rms_db"]), result)
        self.assertLessEqual(result["peak_after"], 0.9, result)
        clips = self.timeline(result["timeline_id"])["clips"]
        sfx = [c for c in clips if c["track"] == "A2"]
        self.assertEqual(len(sfx), 1, clips)
        asset_ids = {a["id"] for a in self.doc()["assets"]}
        self.assertIn(sfx[0]["asset"], asset_ids)
        gains = {c["gain_db"] for c in clips
                 if c["track"] == "V1"}
        self.assertEqual(gains, {result["gain_db"]})

    def test_664_verification_executee(self):
        got = self.agent("agent_verification_run", "wave6-664")
        self.assertEqual(got["matrix_id"], 664, got)
        self.assertFalse(got["applied"], got)
        result = got["result"]
        self.assertIn(result["verdict"], ("pass", "warn"), result)
        self.assertGreaterEqual(result["checks_total"], 5)
        codes = {c["code"]: c for c in result["checks"]}
        self.assertEqual(codes["assets_hash"]["status"], "pass")
        self.assertEqual(codes["assets_hash"]["measured"]["ok"],
                         1)
        self.assertEqual(result["counts"]["captions_cues"], 2)

    def test_665_orchestration_executee(self):
        got = self.agent(
            "agents_orchestrate_run", "wave6-665",
            asset_id="asset_rush",
            agent_tasks=[
                {"task_id": "verify", "role": "verification",
                 "depends_on": ["sound"]},
                {"task_id": "direct", "role": "director"},
                {"task_id": "edit", "role": "editor",
                 "depends_on": ["direct"]},
                {"task_id": "color", "role": "colorist",
                 "depends_on": ["edit"]},
                {"task_id": "sound", "role": "sound",
                 "depends_on": ["color"]}])
        self.assertEqual(got["matrix_id"], 665, got)
        self.assertTrue(got["applied"], got)
        result = got["result"]
        self.assertEqual(result["roles_executed"],
                         ["director", "editor", "colorist",
                          "sound", "verification"], result)
        self.assertTrue(result["verification_included"])
        # Défaut inchangé : single, aucune tâche sautée.
        self.assertEqual(result["approval_mode"], "single",
                         result)
        self.assertEqual(result["skipped_task_ids"], [], result)
        self.assertEqual(
            result["approved_task_ids"],
            ["direct", "edit", "color", "sound", "verify"],
            result)
        for task in result["tasks"]:
            self.assertTrue(task["executed"], task)
            self.assertTrue(task["artifacts"], task)
        timelines = {t["id"] for t in self.doc()["timelines"]}
        for task in result["tasks"][:4]:
            self.assertIn(task["timeline_id"], timelines)
        self.assertIn(result["tasks"][-1]["verdict"],
                      ("pass", "warn"), result)

    def test_665_approbation_par_tache_optionnelle(self):
        # Mode per_task : l'approbation signée couvre la sélection
        # exacte par tâche ; la tâche non approuvée n'est PAS
        # exécutée (signalée skipped_not_approved), les approuvées
        # le sont dans l'ordre topologique, résultat relu.
        got = self.agent(
            "agents_orchestrate_run", "wave6-665-per-task",
            asset_id="asset_rush",
            agent_approval_mode="per_task",
            approved_agent_task_ids=["direct", "edit"],
            agent_tasks=[
                {"task_id": "verify", "role": "verification",
                 "depends_on": ["edit"]},
                {"task_id": "direct", "role": "director"},
                {"task_id": "edit", "role": "editor",
                 "depends_on": ["direct"]}])
        result = got["result"]
        self.assertEqual(result["approval_mode"], "per_task",
                         result)
        self.assertEqual(result["approved_task_ids"],
                         ["direct", "edit"], result)
        self.assertEqual(result["skipped_task_ids"], ["verify"],
                         result)
        self.assertEqual(result["roles_executed"],
                         ["director", "editor"], result)
        self.assertFalse(result["verification_included"], result)
        self.assertTrue(result["warning_fr"], result)
        by_id = {t["task_id"]: t for t in result["tasks"]}
        self.assertTrue(by_id["direct"]["executed"], by_id)
        self.assertTrue(by_id["edit"]["executed"], by_id)
        self.assertFalse(by_id["verify"]["executed"], by_id)
        self.assertEqual(by_id["verify"]["status"],
                         "skipped_not_approved", by_id)
        self.assertEqual(by_id["verify"]["artifacts"], [], by_id)
        timelines = {t["id"] for t in self.doc()["timelines"]}
        self.assertIn(by_id["direct"]["timeline_id"], timelines)
        self.assertIn(by_id["edit"]["timeline_id"], timelines)
        # 2 tâches appliquées = 2 révisions, pas 3.
        self.assertEqual(result["final_revision"], 5, result)
        self.assertEqual(self.doc()["revision"], 5)

    def test_665_per_task_refus_avant_approbation(self):
        tasks = [
            {"task_id": "direct", "role": "director"},
            {"task_id": "edit", "role": "editor",
             "depends_on": ["direct"]}]
        cases = [
            # per_task sans sélection approuvée
            {"agent_approval_mode": "per_task"},
            # sélection vide
            {"agent_approval_mode": "per_task",
             "approved_agent_task_ids": []},
            # tâche approuvée inconnue
            {"agent_approval_mode": "per_task",
             "approved_agent_task_ids": ["inconnue"]},
            # doublon dans la sélection
            {"agent_approval_mode": "per_task",
             "approved_agent_task_ids": ["direct", "direct"]},
            # dépendance non approuvée (edit sans direct)
            {"agent_approval_mode": "per_task",
             "approved_agent_task_ids": ["edit"]},
            # sélection fournie en mode single (ambigu)
            {"approved_agent_task_ids": ["direct"]},
        ]
        for index, extra in enumerate(cases):
            bad = self.call(
                "yourcut.publish_metadata_generate", {
                    "project_id": "yc_demo", "platform": "youtube",
                    "expected_revision": self.revision,
                    "idempotency_key": f"wave6-per-task-bad-{index}",
                    "ai_operation": "agents_orchestrate_run",
                    "asset_id": "asset_rush",
                    "agent_tasks": tasks, **extra})
            self.assertEqual(bad["error"]["code"],
                             "invalid_argument", bad)
            self.assertNotIn("approval_request_id", bad["error"])
        # per_task sans agent_tasks explicites : refusé avant
        # approbation (pas de repli sur les rôles par défaut,
        # la sélection ne peut pas être rattachée à des tâches).
        bad = self.call("yourcut.publish_metadata_generate", {
            "project_id": "yc_demo", "platform": "youtube",
            "expected_revision": self.revision,
            "idempotency_key": "wave6-per-task-bad-no-tasks",
            "ai_operation": "agents_orchestrate_run",
            "asset_id": "asset_rush",
            "agent_approval_mode": "per_task",
            "approved_agent_task_ids": ["direct"]})
        self.assertEqual(bad["error"]["code"],
                         "invalid_argument", bad)
        self.assertNotIn("approval_request_id", bad["error"])
        # per_task hors orchestration : refusé aussi.
        bad = self.call("yourcut.publish_metadata_generate", {
            "project_id": "yc_demo", "platform": "youtube",
            "expected_revision": self.revision,
            "idempotency_key": "wave6-per-task-bad-op",
            "ai_operation": "agent_director_run",
            "agent_approval_mode": "per_task",
            "approved_agent_task_ids": ["direct"]})
        self.assertEqual(bad["error"]["code"],
                         "invalid_argument", bad)
        self.assertNotIn("approval_request_id", bad["error"])
        self.assertEqual(self.doc()["revision"], self.revision)

    def test_665_per_task_selection_modifiee_apres_approbation(
            self):
        # La sélection per_task est couverte par le hash signé :
        # l'élargir après approbation (même approval_request_id,
        # même clé d'idempotence, sélection par ailleurs valide)
        # casse le hash -> refusé, rien exécuté. Le réappel exact
        # d'origine reste ensuite exécutable une fois.
        args = {
            "project_id": "yc_demo", "platform": "youtube",
            "expected_revision": self.revision,
            "idempotency_key": "wave6-665-per-task-hash",
            "ai_operation": "agents_orchestrate_run",
            "asset_id": "asset_rush",
            "agent_approval_mode": "per_task",
            "approved_agent_task_ids": ["direct"],
            "agent_tasks": [
                {"task_id": "direct", "role": "director"},
                {"task_id": "edit", "role": "editor",
                 "depends_on": ["direct"]}]}
        first = self.call("yourcut.publish_metadata_generate",
                          args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         first)
        req = err["approval_request_id"]
        inbox = ApprovalInbox(Path(self.root))
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        mutated = self.call(
            "yourcut.publish_metadata_generate",
            {**args,
             "approved_agent_task_ids": ["direct", "edit"],
             "approval_request_id": req})
        self.assertEqual(mutated["error"]["code"],
                         "approval_not_found", mutated)
        self.assertEqual(self.doc()["revision"], self.revision)
        done = self.call("yourcut.publish_metadata_generate",
                         {**args, "approval_request_id": req})
        self.assertNotIn("error", done, done)
        self.assertTrue(done["executed"], done)
        result = done["result"]
        self.assertEqual(result["approved_task_ids"], ["direct"],
                         result)
        self.assertEqual(result["skipped_task_ids"], ["edit"],
                         result)
        self.assertEqual(result["roles_executed"], ["director"],
                         result)
        self.assertEqual(self.doc()["revision"],
                         self.revision + 1)

    def test_refus_avant_approbation(self):
        # 663 captions hors lot : refusé, aucune approbation.
        bad = self.call("yourcut.publish_metadata_generate", {
            "project_id": "yc_demo", "platform": "youtube",
            "expected_revision": self.revision,
            "idempotency_key": "wave6-bad-captions",
            "ai_operation": "agents_orchestrate_run",
            "asset_id": "asset_rush",
            "agent_tasks": [{"task_id": "caps",
                             "role": "captions"}]})
        self.assertEqual(bad["error"]["code"],
                         "invalid_argument", bad)
        self.assertNotIn("approval_request_id", bad["error"])
        # asset_id requis pour le monteur.
        bad2 = self.call("yourcut.publish_metadata_generate", {
            "project_id": "yc_demo", "platform": "youtube",
            "expected_revision": self.revision,
            "idempotency_key": "wave6-bad-asset",
            "ai_operation": "agent_editor_run"})
        self.assertEqual(bad2["error"]["code"],
                         "invalid_argument", bad2)
        self.assertNotIn("approval_request_id", bad2["error"])


if __name__ == "__main__":
    unittest.main()
