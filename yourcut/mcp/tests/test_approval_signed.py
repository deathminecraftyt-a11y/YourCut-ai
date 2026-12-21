"""Tests approbation signée unique P0-3 (clé appareil hors-ligne).

Couvre : vecteur RFC 8032, assertion liée au plan_hash exact,
altération/forgerie/clonage (autre épingle) refusés, scopes
publication/clonage fermés, anti-rejeu jti durable (registre +
journal WritePath après redémarrage), graine hors racine, double-clic
idempotent, rejeu d'action refusé sans ré-exécution.

Lancer : python3 -m unittest yourcut.mcp.tests.test_approval_signed -v
"""

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from yourcut.mcp import approval as A
from yourcut.mcp.agent_loop import AgentLoop, AgentLoopError, ApprovalInbox
from yourcut.mcp.tests.test_agent_loop_security import (
    CAPTION_OPS, make_bundle)
from yourcut.mcp.write_path import (
    WritePath, WritePathError, mint_approval_proof)

HASH = "sha256:" + "a" * 64


def _deadline(seconds=600):
    return datetime.now(timezone.utc) + timedelta(seconds=seconds)


class Ed25519VectorTest(unittest.TestCase):
    def test_rfc8032_test1(self):
        seed = bytes.fromhex(
            "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031"
            "cae7f60")
        public = A.ed25519_public_key(seed)
        self.assertEqual(
            public.hex(),
            "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f"
            "707511a")
        key = A.DeviceKey(seed)
        sig = key.sign(b"")
        self.assertEqual(
            sig.hex(),
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e0652"
            "24901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655"
            "141438e7a100b")


class AssertionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name) / ".yourcut-mcp"
        self.key = A.DeviceKey(b"\x01" * 32)
        self.pin = A.ensure_pin(self.base, self.key, "user:nlox")
        self.kw = dict(
            scope=A.SCOPE_WRITE_PATH, plan_id="plan_1", plan_hash=HASH,
            project_id="yc_demo", tool="yourcut.plan_preview",
            approval_level="plan", actor_id="mcp:test",
            target={"project_id": "yc_demo", "base_revision": 3,
                    "result_revision": 4},
            approver_id="user:nlox", deadline=_deadline())

    def sign(self, **over):
        kw = {**self.kw, **over}
        deadline = kw.pop("deadline")
        return A.sign_assertion(self.key, expires_at=deadline, **kw)

    def test_sign_verify_bound_to_plan_hash(self):
        token, claims = self.sign()
        got = A.verify_assertion(token, self.pin, **self.kw)
        self.assertEqual(got["jti"], claims["jti"])
        self.assertEqual(got["plan_hash"], HASH)
        with self.assertRaises(A.ApprovalAssertionError):
            A.verify_assertion(token, self.pin,
                               **{**self.kw,
                                  "plan_hash": "sha256:" + "b" * 64})
        with self.assertRaises(A.ApprovalAssertionError):
            A.verify_assertion(token, self.pin,
                               **{**self.kw, "actor_id": "mcp:autre"})

    def test_tampered_and_cloned_refused(self):
        token, _ = self.sign()
        body, sig = token.split(".")
        forged = body + "." + ("A" if sig[0] != "A" else "B") + sig[1:]
        with self.assertRaises(A.ApprovalAssertionError):
            A.verify_assertion(forged, self.pin, **self.kw)
        # Racine clonée d'un autre appareil : autre épingle, refus.
        other = A.DeviceKey(b"\x02" * 32)
        other_base = Path(self.tmp.name) / "clone" / ".yourcut-mcp"
        other_pin = A.ensure_pin(other_base, other, "user:nlox")
        with self.assertRaises(A.ApprovalAssertionError):
            A.verify_assertion(token, other_pin, **self.kw)
        # ensure_pin ne remplace jamais une épingle existante.
        with self.assertRaises(A.ApprovalAssertionError):
            A.ensure_pin(self.base, other, "user:nlox")

    def test_publish_and_clone_scopes_closed(self):
        for scope in ("yourcut.export.publish.approve",
                      "yourcut.voice.clone.approve"):
            with self.assertRaises(A.ApprovalAssertionError) as ctx:
                self.sign(scope=scope)
            self.assertEqual(ctx.exception.code, "approval_scope_closed")
            token, _ = self.sign()
            with self.assertRaises(A.ApprovalAssertionError) as ctx:
                A.verify_assertion(token, self.pin,
                                   **{**self.kw, "scope": scope})
            self.assertEqual(ctx.exception.code, "approval_scope_closed")

    def test_expired_and_long_ttl_refused(self):
        token, _ = self.sign()
        later = datetime.now(timezone.utc) + timedelta(seconds=601)
        with self.assertRaises(A.ApprovalAssertionError):
            A.verify_assertion(token, self.pin,
                               **{**self.kw, "deadline": _deadline(1200)},
                               now=later)
        with self.assertRaises(A.ApprovalAssertionError):
            self.sign(deadline=_deadline(3600))


class DurableJtiTest(unittest.TestCase):
    def test_consume_survives_restart_and_corruption_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            exp = int(_deadline().timestamp())
            store = A.DurableJtiStore(base)
            self.assertTrue(store.consume(
                "jti_abc", exp=exp, scope=A.SCOPE_WRITE_PATH,
                plan_id="plan_1"))
            self.assertFalse(store.consume(
                "jti_abc", exp=exp, scope=A.SCOPE_WRITE_PATH,
                plan_id="plan_1"))
            # Nouvelle instance (redémarrage) : toujours brûlé.
            store2 = A.DurableJtiStore(base)
            self.assertTrue(store2.is_consumed("jti_abc"))
            self.assertFalse(store2.consume(
                "jti_abc", exp=exp, scope=A.SCOPE_WRITE_PATH,
                plan_id="plan_2"))
            with open(base / "approval-jti.jsonl", "a",
                      encoding="utf-8") as fh:
                fh.write("pas du json\n")
            with self.assertRaises(A.ApprovalAssertionError):
                store2.is_consumed("jti_autre")


class WritePathDurableReplayTest(unittest.TestCase):
    def test_jti_restored_from_journal_after_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = Path(tmp) / "j.jsonl"
            key = b"test-approval-key-0123456789ab"
            ops = [{"op": "caption.set", "params": {
                "caption_id": "c1", "start_ms": 0, "end_ms": 10,
                "text": "x"}}]
            wp = WritePath(journal, approval_key=key)
            wp.register_project("p", {"clips": {}, "captions": {},
                                      "effects": {}}, revision=0)
            preview = wp.plan_preview("p", 0, ops, actor_id="mcp:test")
            proof = mint_approval_proof(
                key, plan_id=preview["plan_id"],
                plan_hash=preview["plan_hash"], project_id="p",
                approver_id="user:nlox",
                expires_at=datetime.fromisoformat(preview["expires_at"]),
                nonce="jti-durable-123456")
            wp.approve(preview["plan_id"], preview["plan_hash"],
                       approver_id="user:nlox", proof=proof)
            # Redémarrage : même jti sur un nouveau plan = rejeu.
            wp2 = WritePath(journal, approval_key=key)
            preview2 = wp2.plan_preview("p", 0, ops, actor_id="mcp:test")
            proof2 = mint_approval_proof(
                key, plan_id=preview2["plan_id"],
                plan_hash=preview2["plan_hash"], project_id="p",
                approver_id="user:nlox",
                expires_at=datetime.fromisoformat(preview2["expires_at"]),
                nonce="jti-durable-123456")
            with self.assertRaises(WritePathError) as ctx:
                wp2.approve(preview2["plan_id"], preview2["plan_hash"],
                            approver_id="user:nlox", proof=proof2)
            self.assertEqual(ctx.exception.code, "approval_replay")


class AgentLoopSignedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.key_file = Path(self.tmp.name) / "device" / "device.key"
        env = mock.patch.dict(
            os.environ, {"YOURCUT_APPROVAL_KEY_FILE": str(self.key_file)})
        env.start()
        self.addCleanup(env.stop)
        self.root = Path(self.tmp.name) / "root"
        self.root.mkdir()
        make_bundle(self.root)
        self.loop = AgentLoop(self.root, actor_id="mcp:test")
        self.inbox = ApprovalInbox(self.root)

    def test_signed_loop_seed_outside_root_double_click(self):
        preview = self.loop.plan_preview(
            "yc_demo", 3, CAPTION_OPS, summary="Résumé IA")
        approval = self.inbox.approve(
            preview["plan_id"], expected_hash=preview["plan_hash"])
        self.assertTrue(approval["assertion"])
        self.assertTrue(approval["jti"].startswith("jti_"))
        # Graine hors racine ; la racine ne contient que l'épingle.
        self.assertTrue(self.key_file.is_file())
        seed_b64 = json.loads(
            self.key_file.read_text(encoding="utf-8"))["seed"]
        for path in self.root.rglob("*"):
            if path.is_file():
                self.assertNotIn(
                    seed_b64, path.read_text(
                        encoding="utf-8", errors="ignore"), str(path))
        pin = json.loads((self.root / ".yourcut-mcp"
                          / A.PIN_FILENAME).read_text(encoding="utf-8"))
        self.assertNotIn("seed", pin)
        self.assertEqual(pin["kid"], approval["kid"])
        # Double-clic : même assertion, même jti.
        again = self.inbox.approve(
            preview["plan_id"], expected_hash=preview["plan_hash"])
        self.assertEqual(again["jti"], approval["jti"])
        result = self.loop.apply_plan(
            "yc_demo", preview["plan_id"], preview["plan_hash"], 3,
            CAPTION_OPS, idempotency_key="cap-1", label="test",
            tool="yourcut.captions_update", approval_level="plan")
        self.assertEqual(result["result_revision"], 4)
        # Jti brûlé durablement dans la racine.
        store = A.DurableJtiStore(self.root / ".yourcut-mcp")
        self.assertTrue(store.is_consumed(approval["jti"]))

    def test_unsigned_forged_approval_refused(self):
        preview = self.loop.plan_preview("yc_demo", 3, CAPTION_OPS)
        approvals = self.root / ".yourcut-mcp" / "approvals"
        approvals.mkdir(parents=True, exist_ok=True)
        pending = self.inbox.pending(preview["plan_id"])
        forged = {**{k: pending.get(k) for k in (
            "kind", "plan_hash", "project_id", "approval_level", "tool",
            "target", "actor_id")},
            "id": preview["plan_id"], "action_hash": None,
            "approver_id": "user:qui-que-ce-soit"}
        (approvals / f"{preview['plan_id']}.json").write_text(
            json.dumps(forged), encoding="utf-8")
        with self.assertRaises(AgentLoopError) as ctx:
            self.loop.apply_plan(
                "yc_demo", preview["plan_id"], preview["plan_hash"], 3,
                CAPTION_OPS, idempotency_key="forge-1", label="test",
                tool="yourcut.captions_update", approval_level="plan")
        self.assertEqual(ctx.exception.code, "plan_not_approved")

    def test_action_replay_refused_without_reexecution(self):
        calls = []

        def executor():
            calls.append(1)
            return {"ok": True}

        with self.assertRaises(AgentLoopError) as ctx:
            self.loop.execute_approved_action(
                "history_undo", {"project_id": "yc_demo",
                                 "expected_revision": 3},
                approval_request_id=None, idempotency_key="u1",
                executor=executor, tool="yourcut.history_undo")
        request_id = ctx.exception.extra["approval_request_id"]
        pending = self.inbox.pending(request_id)
        approval = self.inbox.approve(
            request_id, expected_hash=pending["action_hash"])
        result = self.loop.execute_approved_action(
            "history_undo", {"project_id": "yc_demo",
                             "expected_revision": 3},
            approval_request_id=request_id, idempotency_key="u1",
            executor=executor, tool="yourcut.history_undo")
        self.assertTrue(result["ok"])
        # Rejeu : mêmes fichiers redéposés, autre clé d'idempotence.
        base = self.root / ".yourcut-mcp"
        (base / "pending" / f"{request_id}.json").write_text(
            json.dumps(pending), encoding="utf-8")
        (base / "approvals" / f"{request_id}.json").write_text(
            json.dumps(approval), encoding="utf-8")
        with self.assertRaises(AgentLoopError) as ctx:
            self.loop.execute_approved_action(
                "history_undo", {"project_id": "yc_demo",
                                 "expected_revision": 3},
                approval_request_id=request_id, idempotency_key="u2",
                executor=executor, tool="yourcut.history_undo")
        self.assertEqual(ctx.exception.code, "approval_replay")
        self.assertEqual(len(calls), 1)

    def test_publish_clone_actions_closed(self):
        for action, tool in (("publish", "yourcut.publish"),
                             ("voice_clone", "yourcut.voice_clone"),
                             ("voice_generate", "yourcut.voice_generate")):
            with self.assertRaises(AgentLoopError) as ctx:
                self.loop.execute_approved_action(
                    action, {"project_id": "yc_demo"},
                    approval_request_id=None, idempotency_key="x",
                    executor=lambda: {}, tool=tool)
            self.assertEqual(ctx.exception.code, "approval_scope_closed",
                             tool)


if __name__ == "__main__":
    unittest.main()
