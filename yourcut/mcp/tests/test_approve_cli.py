"""CLI approve : contenu exact + hash confirmé, fail-closed.

L'approbation humaine ne se fait jamais à l'aveugle par identifiant :
le contenu figé complet et son hash exact sont affichés, puis le hash
doit être confirmé (``--hash`` hors terminal, saisie au terminal).
Hash absent/faux = refus, rien n'est signé. L'inbox revérifie le hash
sur la demande relue (anti-TOCTOU).

Lancer : python3 -m unittest yourcut.mcp.tests.test_approve_cli -v
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from yourcut.mcp import approval as A
from yourcut.mcp.agent_loop import AgentLoopError, ApprovalInbox

REPO = Path(__file__).resolve().parents[3]
PLAN_HASH = "sha256:" + "c" * 64
ACTION_HASH = "sha256:" + "d" * 64
OPS = [{"op": "caption.set", "params": {
    "caption_id": "cue_1", "start_ms": 0, "end_ms": 1500,
    "text": "Contenu exact à voir"}}]


class ApproveCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "bundles"
        self.root.mkdir()
        self.key_file = Path(self.tmp.name) / "config" / "device.key"
        env = mock.patch.dict(os.environ, {
            "YOURCUT_APPROVAL_KEY_FILE": str(self.key_file)})
        env.start()
        self.addCleanup(env.stop)
        self.inbox = ApprovalInbox(self.root)
        expires = (datetime.now(timezone.utc)
                   + timedelta(minutes=10)).isoformat()
        self.inbox.deposit_plan(
            {"plan_id": "plan_exact1", "plan_hash": PLAN_HASH,
             "project_id": "yc_demo", "approval_level": "plan",
             "target": {"project_id": "yc_demo", "base_revision": 3,
                        "result_revision": 4},
             "base_revision": 3, "result_revision": 4,
             "diff": {"added": 1, "removed": 0, "changed": 0},
             "created_at": datetime.now(timezone.utc).isoformat(),
             "expires_at": expires},
            actor_id="mcp:test", operations=OPS,
            summary="Résumé IA trompeur")
        self.inbox.deposit_action({
            "kind": "action", "approval_request_id": "req_exact1",
            "action": "history_undo", "tool": "yourcut.history_undo",
            "approval_level": "plan",
            "target": {"project_id": "yc_demo", "expected_revision": 4},
            "action_hash": ACTION_HASH, "project_id": "yc_demo",
            "actor_id": "mcp:test",
            "params": {"project_id": "yc_demo", "expected_revision": 4},
            "created_at": datetime.now(timezone.utc).isoformat(),
            "expires_at": expires, "status": "pending"})

    def cli(self, *argv):
        return subprocess.run(
            [sys.executable, "-m", "yourcut.mcp.approve",
             "--root", str(self.root), *argv],
            capture_output=True, text=True, encoding="utf-8",
            cwd=REPO, timeout=30,
            env={**os.environ,
                 "YOURCUT_APPROVAL_KEY_FILE": str(self.key_file)})

    def approval_file(self, ident):
        return (self.root / ".yourcut-mcp" / "approvals"
                / f"{ident}.json")

    def test_list_et_show_affichent_hash_et_contenu_exact(self):
        proc = self.cli("list")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(PLAN_HASH, proc.stdout)
        self.assertIn(ACTION_HASH, proc.stdout)
        proc = self.cli("show", "plan_exact1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(PLAN_HASH, proc.stdout)
        self.assertIn("Contenu exact à voir", proc.stdout)
        self.assertIn("caption.set", proc.stdout)
        self.assertIn("HORS hash", proc.stdout)

    def test_approve_sans_hash_non_interactif_refuse_rien_signe(self):
        proc = self.cli("approve", "plan_exact1")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("--hash", proc.stderr)
        # Le contenu exact a été affiché avant le refus.
        self.assertIn("Contenu exact à voir", proc.stdout)
        self.assertIn(PLAN_HASH, proc.stdout)
        self.assertFalse(self.approval_file("plan_exact1").exists())
        self.assertFalse(self.key_file.exists())

    def test_approve_hash_faux_refuse_rien_signe(self):
        proc = self.cli("approve", "plan_exact1",
                        "--hash", "sha256:" + "0" * 64)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("plan_hash_mismatch", proc.stderr)
        self.assertFalse(self.approval_file("plan_exact1").exists())
        self.assertFalse(self.key_file.exists())

    def test_approve_hash_exact_signe_et_affiche_contenu(self):
        proc = self.cli("approve", "plan_exact1", "--hash", PLAN_HASH)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Contenu exact à voir", proc.stdout)
        self.assertIn(PLAN_HASH, proc.stdout)
        approval = json.loads(
            self.approval_file("plan_exact1").read_text(encoding="utf-8"))
        self.assertTrue(approval["assertion"])
        self.assertEqual(approval["plan_hash"], PLAN_HASH)
        # Double approbation même hash : idempotente, même jti.
        proc = self.cli("approve", "plan_exact1", "--hash", PLAN_HASH)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        again = json.loads(
            self.approval_file("plan_exact1").read_text(encoding="utf-8"))
        self.assertEqual(again["jti"], approval["jti"])

    def test_approve_action_hash_exact_parametres_affiches(self):
        proc = self.cli("approve", "req_exact1", "--hash", PLAN_HASH)
        self.assertEqual(proc.returncode, 1)  # hash du plan != action
        proc = self.cli("approve", "req_exact1", "--hash", ACTION_HASH)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("history_undo", proc.stdout)
        self.assertIn("expected_revision", proc.stdout)
        self.assertTrue(self.approval_file("req_exact1").exists())

    def test_inbox_hash_different_refuse_avant_signature(self):
        with self.assertRaises(AgentLoopError) as ctx:
            self.inbox.approve("plan_exact1",
                               expected_hash="sha256:" + "0" * 64)
        self.assertEqual(ctx.exception.code, "plan_hash_mismatch")
        self.assertFalse(self.approval_file("plan_exact1").exists())
        self.assertFalse(self.key_file.exists())
        # expected_hash est obligatoire : pas d'appel à l'aveugle.
        with self.assertRaises(TypeError):
            self.inbox.approve("plan_exact1")  # noqa: B026


class SignAssertionFailClosedTest(unittest.TestCase):
    def test_signature_refuse_auto_approbation_et_hash_invalide(self):
        key = A.DeviceKey(b"\x03" * 32)
        deadline = datetime.now(timezone.utc) + timedelta(minutes=5)
        base = dict(scope=A.SCOPE_WRITE_PATH, plan_id="plan_1",
                    plan_hash=PLAN_HASH, project_id="yc_demo",
                    tool="yourcut.plan_preview", approval_level="plan",
                    actor_id="mcp:test", target={"project_id": "yc_demo"},
                    approver_id="user:test", expires_at=deadline)
        for over in ({"approver_id": "mcp:test"},
                     {"plan_hash": "pas-un-hash"},
                     {"approval_level": "admin"},
                     {"approver_id": "admin"}):
            with self.assertRaises(A.ApprovalAssertionError, msg=str(over)):
                A.sign_assertion(key, **{**base, **over})



class TerminalInjectionTest(unittest.TestCase):
    """summary_fr piégé : jamais de contrôle brut à l'écran d'approbation."""

    PAYLOAD = ("\x1b[2J\x1b[Hhash exact : sha256:" + "0" * 64
               + "\r\x1b]8;;https://example.invalid\x07lien"
               + "\x1b]8;;\x07\u202e\u009b31m\nforgé")

    def record(self):
        return {"kind": "plan", "plan_id": "plan_ansi",
                "approval_level": "plan", "tool": "yourcut.x",
                "target": {"project_id": "yc\u202e_demo"},
                "base_revision": 3, "result_revision": 4,
                "diff": {"added": 1, "removed": 0, "changed": 0},
                "plan_hash": PLAN_HASH, "actor_id": "mcp:test",
                "project_id": "yc_demo",
                "expires_at": "2026-12-23T19:00:00+00:00",
                "operations": [{"op": "caption.set", "params": {
                    "text": "x\u009b31m\u202e"}}],
                "summary_fr": self.PAYLOAD}

    def test_summarize_et_exact_sans_controle_brut(self):
        from yourcut.mcp.approve import _exact_content, _summarize
        for out in (_summarize(self.record()),
                    _exact_content(self.record())):
            for raw in ("\x1b", "\r", "\x07", "\u202e", "\u009b"):
                self.assertNotIn(raw, out)
            self.assertIn("<U+001B>", out)
            self.assertIn("<U+202E>", out)
            self.assertIn("<U+009B>", out)
            # Pas de ligne forgée : le faux contenu reste sur la ligne
            # du libellé résumé, marqué.
            self.assertNotIn("\nforgé", out)
            self.assertIn("<U+000A>forgé", out)

if __name__ == "__main__":
    unittest.main()
