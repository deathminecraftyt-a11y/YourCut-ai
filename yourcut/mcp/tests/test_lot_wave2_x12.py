"""Lot wave2-x12 (2026-12-27) — IDs 947-951, 954-957, 969, 975,
978-982 prouvés par appel MCP réel (McpServer.handle), aucun nouvel
outil (plafond 167 intact) : vues comment_list, kinds
collab_review_create, action resolve_conflict, verrous typés
clip/piste/séquence, matrice permissions, sonde encodage matériel,
cache inventaire/plan/politique/nettoyage confiné réversible.
Limites honnêtes : magasin collaboration local à l'appareil (pas de
sync multi-comptes ni transfert serveur), cache sans daemon
arrière-plan (nettoyage seulement sur plan exact approuvé),
encodage matériel selon le GPU réel de la machine de test.
"""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": 3,
        "settings": {"width": 1080, "height": 1920,
                     "fps": {"num": 30, "den": 1}},
        "assets": [{"id": "asset_1", "kind": "video",
                    "paths": ["media/a.mp4"]}],
        "timelines": [{"id": "tl_1", "name": "Principal",
                       "clips": [{"id": "clip_1", "track": "V1",
                                  "asset": "asset_1",
                                  "start_ticks": 0,
                                  "duration_ticks": 1000}]}],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc), encoding="utf-8")
    # Cache confiné mesurable : catégories + âges distincts.
    now = time.time()
    files = {
        "cache/waveform/w1.bin": (300, now - 4000),
        "cache/audio/a1.bin": (300, now - 3000),
        "cache/render/r1.bin": (500, now - 5000),
        "cache/proxy/p1.bin": (400, now - 2000),
    }
    for rel, (size, mtime) in files.items():
        path = bundle / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
        os.utime(path, (mtime, mtime))
    return bundle


class Wave2X12Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-x12-")
        self.bundle = make_bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)
        self._n = 0

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def write(self, name, args):
        self._n += 1
        args = {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": f"x12-{self._n}", **args}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call(name, {**args,
                                "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        return done

    def test_collab_947_951_954_957_969(self):
        # 969 : permissions par projet (matrice relue).
        for member, role in (("mahmoudi", "admin"),
                             ("monteur1", "editor"),
                             ("lecteur1", "viewer")):
            self.write("yourcut.collab_member_update", {
                "member_id": member, "action": "upsert",
                "role": role, "display_name": member.title()})
        members = self.call("yourcut.collab_member_list", {
            "project_id": "yc_demo", "include_permissions": True})
        perms = {m["member_id"]: m["permissions"]
                 for m in members["members"]}
        self.assertEqual(perms["mahmoudi"],
                         ["read", "comment", "edit", "admin"])
        self.assertEqual(perms["lecteur1"], ["read"])
        self.assertNotIn("admin", perms["monteur1"])

        # 949/950/951 : verrous typés clip / piste / séquence,
        # conflit refusé pour un autre détenteur, libération.
        for target_type, target_id in (("clip", "clip_1"),
                                       ("track", "V1"),
                                       ("sequence", "tl_1")):
            lock = self.write("yourcut.collab_lock_acquire", {
                "holder_id": "monteur1",
                "target_type": target_type,
                "target_id": target_id, "ttl_s": 600})
            self.assertEqual(lock["scope"],
                             f"{target_type}:{target_id}")
            self.assertEqual(lock["target_type"], target_type)
        refused = self.call("yourcut.collab_lock_acquire", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "x12-lock-refus",
            "holder_id": "lecteur1", "target_type": "clip",
            "target_id": "clip_1"})
        # Validation avant approbation : le conflit métier est
        # détecté à l'exécution approuvée ou dès la validation ;
        # dans les deux cas jamais de verrou volé.
        if (refused.get("error") or {}).get(
                "code") == "approval_required":
            req = refused["error"]["approval_request_id"]
            loop = ApprovalInbox(Path(self.root))
            loop.approve(req, expected_hash=loop.pending(
                req)["action_hash"])
            refused = self.call("yourcut.collab_lock_acquire", {
                "project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": "x12-lock-refus",
                "holder_id": "lecteur1", "target_type": "clip",
                "target_id": "clip_1",
                "approval_request_id": req})
        self.assertEqual(refused["error"]["code"], "lock_held")
        bad = self.call("yourcut.collab_lock_acquire", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "x12-lock-bad",
            "holder_id": "monteur1", "target_type": "clip",
            "target_id": "clip_inexistant"})
        self.assertEqual(bad["error"]["code"],
                         "lock_target_not_found")
        for target_type, target_id in (("clip", "clip_1"),
                                       ("track", "V1"),
                                       ("sequence", "tl_1")):
            rel = self.write("yourcut.collab_lock_release", {
                "holder_id": "monteur1",
                "target_type": target_type,
                "target_id": target_id})
            self.assertTrue(rel["released"])

        # Contribution commentée (alimente 947/948).
        self.write("yourcut.comment_create", {
            "author_id": "monteur1", "text": "Note clip",
            "target_type": "clip", "target_id": "clip_1"})

        # 955 : version partagée (snapshot révision + auteur).
        version = self.write("yourcut.collab_review_create", {
            "author_id": "mahmoudi", "title": "Version client v1",
            "kind": "shared_version"})
        self.assertTrue(version["version_id"], version)
        self.assertEqual(version["revision"], 3)
        # 956 : partage de média vers un membre vérifié.
        share = self.write("yourcut.collab_review_create", {
            "author_id": "mahmoudi", "title": "Partage rush",
            "kind": "media_share", "target_id": "asset_1",
            "recipient_ids": ["monteur1"], "role": "editor"})
        self.assertTrue(share["share_id"], share)
        bad_share = self.call("yourcut.collab_review_create", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "x12-share-bad",
            "author_id": "mahmoudi", "title": "X",
            "kind": "media_share", "target_id": "asset_1",
            "recipient_ids": ["inconnu"]})
        self.assertEqual(bad_share["error"]["code"],
                         "assignee_not_member")
        # 957 : partage de bibliothèque.
        lib = self.write("yourcut.collab_review_create", {
            "author_id": "mahmoudi", "title": "Biblio LUTs",
            "kind": "library_share", "target_id": "lib_luts",
            "item_ids": ["lut_a", "lut_b"],
            "recipient_ids": ["lecteur1"], "role": "viewer"})
        self.assertTrue(lib["share_id"], lib)
        shares = self.call("yourcut.comment_list", {
            "project_id": "yc_demo", "view": "shares"})
        kinds = {s["kind"] for s in shares["items"]}
        self.assertEqual(kinds, {"media_share", "library_share"})
        versions = self.call("yourcut.comment_list", {
            "project_id": "yc_demo", "view": "versions"})
        self.assertEqual(versions["total"], 1)
        self.assertEqual(versions["items"][0]["author_id"],
                         "mahmoudi")

        # 954 : conflit déclaré puis résolu (stratégie + valeur).
        conflict = self.write("yourcut.collab_review_create", {
            "author_id": "monteur1", "title": "Titre clip",
            "kind": "conflict", "field": "clip_1.title",
            "local_value": "Intro A", "remote_value": "Intro B"})
        cid = conflict["conflict_id"]
        resolved = self.write("yourcut.collab_review_decide", {
            "action": "resolve_conflict", "conflict_id": cid,
            "decider_id": "mahmoudi", "strategy": "manual",
            "resolved_value": "Intro finale"})
        self.assertEqual(resolved["status"], "resolved")
        self.assertEqual(resolved["resolved_value"],
                         "Intro finale")
        conflicts = self.call("yourcut.comment_list", {
            "project_id": "yc_demo", "view": "conflicts"})
        self.assertEqual(conflicts["items"][0]["status"],
                         "resolved")

        # 947 : historique des contributions, auteurs identifiés.
        history = self.call("yourcut.comment_list", {
            "project_id": "yc_demo", "view": "contributions"})
        kinds = {c["kind"] for c in history["items"]}
        self.assertTrue({"comment", "shared_version",
                         "media_share", "library_share",
                         "conflict"} <= kinds, kinds)
        self.assertTrue(all(c.get("author_id")
                            for c in history["items"]))
        # 948 : identification des auteurs (rôle + compteurs).
        authors = self.call("yourcut.comment_list", {
            "project_id": "yc_demo", "view": "authors"})
        by_id = {a["author_id"]: a for a in authors["items"]}
        self.assertEqual(by_id["mahmoudi"]["role"], "admin")
        self.assertGreaterEqual(
            by_id["mahmoudi"]["contributions"], 3)
        self.assertGreaterEqual(
            by_id["monteur1"]["contributions"], 2)

    def test_cache_978_982(self):
        # 978 : inventaire mesuré + 979 plan intelligent
        # (waveform/audio d'abord, render en dernier).
        got = self.call("yourcut.timeline_analyze", {
            "project_id": "yc_demo",
            "cache": {"mode": "smart", "budget_bytes": 900}})
        cache = got["cache"]
        self.assertEqual(cache["total_bytes"], 1500)
        self.assertEqual(cache["total_files"], 4)
        self.assertEqual(cache["by_category"]["render"]
                         ["bytes"], 500)
        evict = [e["path"] for e in cache["plan"]["evict"]]
        self.assertEqual(evict, ["cache/waveform/w1.bin",
                                 "cache/audio/a1.bin"])
        self.assertEqual(cache["plan"]["bytes_freed"], 600)
        self.assertTrue(cache["plan"]["plan_hash"])
        # 980 : plan automatique LRU (plus vieux d'abord).
        auto = self.call("yourcut.timeline_analyze", {
            "project_id": "yc_demo",
            "cache": {"mode": "auto", "budget_bytes": 900}})
        self.assertEqual(
            [e["path"] for e in auto["cache"]["plan"]["evict"]],
            ["cache/render/r1.bin", "cache/waveform/w1.bin"])
        # 981 : manuel = aucune éviction, dépassement rapporté.
        manual = self.call("yourcut.timeline_analyze", {
            "project_id": "yc_demo",
            "cache": {"mode": "manual", "budget_bytes": 900}})
        self.assertEqual(manual["cache"]["plan"]["evict"], [])
        self.assertEqual(manual["cache"]["plan"]
                         ["overflow_bytes"], 600)

        # Politique persistée (980 activation + budget) relue.
        policy = self.write("yourcut.media_organize", {
            "action": "cache_policy", "cache_mode": "smart",
            "budget_bytes": 900})
        self.assertEqual(policy["cache_policy"]["mode"], "smart")
        reread = self.call("yourcut.timeline_analyze", {
            "project_id": "yc_demo", "cache": {}})
        self.assertEqual(reread["cache"]["mode"], "smart")
        self.assertEqual(reread["cache"]["budget_bytes"], 900)

        # 981 : épinglage protégé du plan.
        self.write("yourcut.media_organize", {
            "action": "cache_pin",
            "cache_path": "cache/waveform/w1.bin",
            "pinned": True})
        pinned = self.call("yourcut.timeline_analyze", {
            "project_id": "yc_demo", "cache": {}})
        evict = [e["path"]
                 for e in pinned["cache"]["plan"]["evict"]]
        self.assertNotIn("cache/waveform/w1.bin", evict)
        plan_hash = pinned["cache"]["plan"]["plan_hash"]

        # 982 : hash périmé refusé, plan exact nettoyé en
        # corbeille confinée, restauration annule.
        stale = self.call("yourcut.media_organize", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "x12-clean-stale",
            "action": "cache_clean", "plan_hash": "0" * 64})
        self.assertEqual(stale["error"]["code"],
                         "cache_plan_stale")
        cleaned = self.write("yourcut.media_organize", {
            "action": "cache_clean", "plan_hash": plan_hash})
        self.assertGreater(cleaned["bytes_freed"], 0)
        self.assertTrue(cleaned["trash_id"])
        for rel in evict:
            self.assertFalse((self.bundle / rel).exists(), rel)
        self.assertTrue(
            (self.bundle / "cache/waveform/w1.bin").exists())
        restored = self.write("yourcut.media_organize", {
            "action": "cache_restore",
            "trash_id": cleaned["trash_id"]})
        self.assertEqual(restored["restored_files"], len(evict))
        for rel in evict:
            self.assertTrue((self.bundle / rel).exists(), rel)
        # Confinement : chemin hors cache refusé.
        escape = self.call("yourcut.media_organize", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "x12-pin-escape",
            "action": "cache_pin", "cache_path": "../yourcut.json",
            "pinned": True})
        self.assertEqual(escape["error"]["code"],
                         "invalid_argument")

    def test_encodage_materiel_975_sonde_reelle(self):
        got = self.call("yourcut.system_capability_list", {
            "probe_hardware_encoders": True})
        hw = got["hardware_encoding"]
        self.assertIn("any_working", hw)
        self.assertTrue(hw["encoders"])
        for entry in hw["encoders"]:
            self.assertIsInstance(entry["works"], bool)
            if entry["works"]:
                self.assertTrue(entry["listed_by_ffmpeg"])
        # Mesure consignée pour le registre (pas d'assertion
        # GPU : dépend de la machine, honnête dans les deux cas).
        print("975 any_working=", hw["any_working"],
              [e["encoder"] for e in hw["encoders"]
               if e["works"]])


if __name__ == "__main__":
    unittest.main()
