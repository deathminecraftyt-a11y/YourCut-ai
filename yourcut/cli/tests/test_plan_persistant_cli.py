"""P1-6 : plan CLI one-shot persistant entre processus séparés.

Preuve demandée (PROBLEMES-YOURCUT §6) : ``plan_preview`` CLI →
approbation humaine CLI (hash exact) → ``timeline_apply_operations``
CLI, **trois processus distincts** (plus show/approve), sans session
persistante. Le plan déposé dans ``<root>/.yourcut-mcp/pending/`` est
réhydraté par le processus d'apply avec hash recalculé sur l'état
courant : altération du fichier, symlink, expiration et rejeu
(copies restaurées, autre clé d'idempotence) sont refusés, révision
inchangée. Aucun appel direct au serveur/noyau : seuls des processus
CLI ``python3 -m yourcut.cli``.

Lancer : python3 -m unittest yourcut.cli.tests.test_plan_persistant_cli -v
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
READ = "quantum:yourcut:read"
WRITE = "quantum:yourcut:write"


class PlanPersistantCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.root = base / "bundles"
        self.root.mkdir()
        self.env = {**os.environ,
                    "YOURCUT_APPROVAL_KEY_FILE": str(base / "device.key")}
        self.project_id = self._create_project()
        self.revision = self._project_revision()

    # -- chaque appel = un processus CLI séparé -----------------------
    def run_cli(self, *argv):
        return subprocess.run(
            [sys.executable, "-m", "yourcut.cli", "--root",
             str(self.root), *argv],
            capture_output=True, text=True, encoding="utf-8",
            cwd=REPO, env=self.env, timeout=120)

    def call(self, tool, args, scope=WRITE):
        proc = self.run_cli("--scope", scope, "--json", "call", tool,
                            "--args", json.dumps(args))
        return proc.returncode, json.loads(proc.stdout)

    def approve(self, ident):
        show = self.run_cli("approve", "show", ident)
        self.assertEqual(show.returncode, 0, show.stderr)
        match = re.search(r"hash exact\s+:\s+(sha256:[0-9a-f]{64})",
                          show.stdout)
        self.assertIsNotNone(match, show.stdout)
        done = self.run_cli("approve", "approve", ident,
                            "--hash", match.group(1))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("Approuvé et signé", done.stdout)
        return match.group(1)

    def _create_project(self):
        args = {"name": "Plan persistant", "width": 180, "height": 320,
                "expected_revision": 0,
                "idempotency_key": "persist-create"}
        code, payload = self.call("yourcut.project_create", args)
        self.assertEqual(code, 1, payload)
        self.assertEqual(payload["error"]["code"], "approval_required")
        request_id = payload["error"]["approval_request_id"]
        self.approve(request_id)
        code, payload = self.call(
            "yourcut.project_create",
            {**args, "approval_request_id": request_id})
        self.assertEqual(code, 0, payload)
        return payload["project_id"]

    def _project_revision(self):
        code, payload = self.call(
            "yourcut.project_get", {"project_id": self.project_id},
            scope=READ)
        self.assertEqual(code, 0, payload)
        return payload["revision"]

    def preview(self, caption_id, text):
        operations = [{"op": "caption.set", "params": {
            "caption_id": caption_id, "start_ms": 0, "end_ms": 500,
            "text": text}}]
        code, plan = self.call("yourcut.plan_preview", {
            "project_id": self.project_id,
            "expected_revision": self.revision,
            "operations": operations})
        self.assertEqual(code, 0, plan)
        pending = (self.root / ".yourcut-mcp" / "pending"
                   / f"{plan['plan_id']}.json")
        self.assertTrue(pending.is_file(), "plan déposé sur disque")
        return plan, operations, pending

    def apply(self, plan, operations, key):
        return self.call("yourcut.timeline_apply_operations", {
            "project_id": self.project_id,
            "operations": operations,
            "plan_id": plan["plan_id"],
            "plan_hash": plan["plan_hash"],
            "expected_revision": self.revision,
            "idempotency_key": key})

    # -- le flux §6 : preview / approve / apply, 3 processus ----------
    def test_trois_processus_et_anti_rejeu(self):
        plan, operations, pending = self.preview("cue_1", "Persistant")
        # Avant approbation : refus, rien consommé, révision intacte.
        code, payload = self.apply(plan, operations, "persist-apply")
        self.assertEqual(code, 1, payload)
        self.assertEqual(payload["error"]["code"], "plan_not_approved")
        self.assertEqual(self._project_revision(), self.revision)

        approved_hash = self.approve(plan["plan_id"])
        self.assertEqual(approved_hash, plan["plan_hash"])
        # Copies pour l'attaque rejeu après consommation.
        approval_file = (self.root / ".yourcut-mcp" / "approvals"
                         / f"{plan['plan_id']}.json")
        saved = {pending: pending.read_bytes(),
                 approval_file: approval_file.read_bytes()}

        code, payload = self.apply(plan, operations, "persist-apply")
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["result_revision"], self.revision + 1)
        self.assertFalse(pending.exists(), "pending consommé")
        self.assertEqual(self._project_revision(), self.revision + 1)

        # Rejeu même clé : résultat stocké, rien réexécuté.
        code, payload = self.apply(plan, operations, "persist-apply")
        self.assertEqual(code, 0, payload)
        self.assertTrue(payload.get("replayed"), payload)
        self.assertEqual(self._project_revision(), self.revision + 1)

        # Rejeu autre clé : plan consommé, refusé.
        code, payload = self.apply(plan, operations, "persist-autre")
        self.assertEqual(code, 1, payload)
        self.assertEqual(payload["error"]["code"], "plan_not_approved")

        # Copies pending+approbation restaurées : anti-rejeu durable
        # (révision avancée + jti brûlé), autre clé refusée…
        for path, data in saved.items():
            path.write_bytes(data)
        code, payload = self.apply(plan, operations, "persist-autre")
        self.assertEqual(code, 1, payload)
        self.assertIn(payload["error"]["code"],
                      ("revision_conflict", "approval_replay",
                       "plan_not_approved"))
        self.assertEqual(self._project_revision(), self.revision + 1)
        # …mais même clé = rejeu idempotent légitime, copies nettoyées.
        code, payload = self.apply(plan, operations, "persist-apply")
        self.assertEqual(code, 0, payload)
        self.assertTrue(payload.get("replayed"), payload)
        self.assertFalse(pending.exists())

    def test_plan_altere_apres_approbation_refuse(self):
        from yourcut.mcp.craft_plan_mapping import operations_hash

        plan, operations, pending = self.preview("cue_2", "Original")
        self.approve(plan["plan_id"])
        record = json.loads(pending.read_text(encoding="utf-8"))
        # Altération forte : opérations + operations_hash cohérents,
        # seul le plan_hash approuvé ne correspond plus au contenu.
        record["operations"][0]["params"]["text"] = "Altéré"
        forged = operations_hash(record["operations"])
        record["operations_hash"] = forged
        record["target"]["operations_hash"] = forged
        pending.write_text(json.dumps(record), encoding="utf-8")
        tampered = [{"op": "caption.set", "params": {
            "caption_id": "cue_2", "start_ms": 0, "end_ms": 500,
            "text": "Altéré"}}]
        code, payload = self.apply(plan, tampered, "persist-altere")
        self.assertEqual(code, 1, payload)
        self.assertEqual(payload["error"]["code"], "plan_hash_mismatch")
        self.assertEqual(self._project_revision(), self.revision)

        # Diff figé altéré (opérations/hash intacts) : refusé aussi,
        # l'humain n'a pas vu ce diff-là.
        plan, operations, pending = self.preview("cue_3", "Diff")
        self.approve(plan["plan_id"])
        record = json.loads(pending.read_text(encoding="utf-8"))
        record["diff"]["added"] = 999
        pending.write_text(json.dumps(record), encoding="utf-8")
        code, payload = self.apply(plan, operations, "persist-diff")
        self.assertEqual(code, 1, payload)
        self.assertEqual(payload["error"]["code"], "plan_hash_mismatch")
        self.assertEqual(self._project_revision(), self.revision)

    def test_symlink_pending_refuse(self):
        plan, operations, pending = self.preview("cue_4", "Lien")
        self.approve(plan["plan_id"])
        outside = Path(self.tmp.name) / "hors-racine.json"
        shutil.copyfile(pending, outside)
        pending.unlink()
        pending.symlink_to(outside)
        code, payload = self.apply(plan, operations, "persist-lien")
        self.assertEqual(code, 1, payload)
        self.assertEqual(payload["error"]["code"], "plan_not_approved")
        self.assertEqual(self._project_revision(), self.revision)

    def test_plan_expire_ou_fenetre_forgee_refuse(self):
        plan, operations, pending = self.preview("cue_5", "Expiré")
        self.approve(plan["plan_id"])
        record = json.loads(pending.read_text(encoding="utf-8"))
        past = datetime.now(timezone.utc) - timedelta(seconds=700)
        record["created_at"] = past.isoformat()
        record["expires_at"] = (past + timedelta(seconds=600)).isoformat()
        pending.write_text(json.dumps(record), encoding="utf-8")
        code, payload = self.apply(plan, operations, "persist-expire")
        self.assertEqual(code, 1, payload)
        self.assertEqual(payload["error"]["code"], "plan_expired")
        self.assertEqual(self._project_revision(), self.revision)

        # Fenêtre forgée trop longue : un fichier ne prolonge pas un plan.
        plan, operations, pending = self.preview("cue_6", "Fenêtre")
        self.approve(plan["plan_id"])
        record = json.loads(pending.read_text(encoding="utf-8"))
        now = datetime.now(timezone.utc)
        record["created_at"] = now.isoformat()
        record["expires_at"] = (now + timedelta(hours=2)).isoformat()
        pending.write_text(json.dumps(record), encoding="utf-8")
        code, payload = self.apply(plan, operations, "persist-fenetre")
        self.assertEqual(code, 1, payload)
        self.assertEqual(payload["error"]["code"], "plan_hash_mismatch")
        self.assertEqual(self._project_revision(), self.revision)


if __name__ == "__main__":
    unittest.main()
