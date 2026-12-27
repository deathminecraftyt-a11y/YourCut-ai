"""Lot wave3-lot11 (2026-12-27) — IDs 900, 901, 902, 903, 912,
913, 914, 915, 917, 918. Fallback local honnête, 0 nouvel outil
(167), aucun compte plateforme, aucun OAuth réel, aucun envoi.

- 900 autres plateformes : publish_create platform=other/vimeo/
  twitch + platform_label libre assaini, paquet local mesuré
  (zip relu, sha256), published=false.
- 901 OAuth : integration_account_list provider_check=oauth,
  intention PKCE S256 validée localement (scopes minimaux),
  aucun navigateur ouvert, aucun jeton stocké, connecté=false.
- 902/903 comptes/chaînes : publish_list view=accounts dérive
  comptes et chaînes déclarés du journal local, connected=false
  dit tel quel (déclaré localement ≠ connecté OAuth).
- 912 prévisualisation : publish_list view=preview, carte
  mesurée (caractères vs limites paquet, problèmes), avant ou
  après paquet, rien n'est publié.
- 913 programmation : publish_create schedule_at (futur, fuseau
  obligatoire) figé au paquet + journal, auto_publish=false,
  téléversement manuel à l'échéance.
- 914 calendrier éditorial : publish_list view=calendar,
  groupé par jour UTC, conflits même plateforme+heure mesurés.
- 915 file d'attente : publish_list view=queue at=<instant>,
  due_manual_upload/upcoming/blocked_unscheduled mesurés.
- 917 erreurs : publish_list view=errors classe les échecs du
  journal (catégorie, réessayable, action FR, secret masqué).
- 918 réessai : publish_list view=retry plan_hash+attempt,
  backoff mesuré, refus already_published/plafond.

Limites honnêtes : harnais local, aucun test tablette, aucune
plateforme contactée ; le fallback ne remplace ni un connecteur
officiel, ni un compte OAuth, ni un envoi programmé réel.
"""
import hashlib
import json
import pathlib
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta, timezone

from yourcut.core.journal import Journal
from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

ARTIFACT_ID = "art_" + "a" * 24
VIDEO = b"\x00\x00\x00\x18ftypmp42" + b"x" * 512


def _bundle(root):
    bundle = pathlib.Path(root) / "demo.yourcut"
    (bundle / "exports").mkdir(parents=True)
    doc = {"format": "yourcut.project", "schema_version": 1,
           "project_id": "yc_demo", "name": "Lot11", "revision": 3,
           "assets": [], "timelines": []}
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    (bundle / "exports" / f"{ARTIFACT_ID}.mp4").write_bytes(VIDEO)
    sidecar = {"tool": "yourcut.render_create", "params": {},
               "artifact": {
                   "artifact_id": ARTIFACT_ID, "kind": "render",
                   "format": "mp4",
                   "sha256": "sha256:" + hashlib.sha256(
                       VIDEO).hexdigest(),
                   "size_bytes": len(VIDEO)},
               "measurements": {}}
    (bundle / "exports" / f"{ARTIFACT_ID}.json").write_text(
        json.dumps(sidecar), encoding="utf-8")
    return bundle


class _Mcp:
    def __init__(self, root):
        self.root = pathlib.Path(root)
        self.srv = McpServer(root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize", "params": {
                             "protocolVersion": "2025-06-18"}})
        self.mid = 0
        self.n = 0

    def call(self, name, args):
        self.mid += 1
        r = self.srv.handle({"jsonrpc": "2.0", "id": self.mid,
                             "method": "tools/call", "params": {
                                 "name": name, "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def ok(self, name, args):
        payload, err = self.call(name, args)
        assert not err, payload
        return payload

    def approved(self, name, args):
        self.n += 1
        args = {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": f"lot11-{self.n}", **args}
        payload, err = self.call(name, args)
        assert err, payload
        assert payload["error"]["code"] == "approval_required", \
            payload
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(req)[
            "action_hash"])
        return self.ok(name, {**args, "approval_request_id": req})

    def package(self, **extra):
        return self.approved("yourcut.publish_create", {
            "artifact_id": ARTIFACT_ID, "platform": "other",
            "platform_label": "PeerTube perso",
            "account_id": "nlox", "channel_id": "chaine_nlox",
            "channel_label": "Chaîne Nlox",
            "title": "Vidéo lot11", "description": "Desc lot11",
            "hashtags": ["yourcut"], "visibility": "private",
            **extra})

    def close(self):
        self.srv.close()


class LotWave3Lot11Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.bundle = _bundle(self.root)
        self.mcp = _Mcp(self.root)
        self.when = (datetime.now(timezone.utc)
                     + timedelta(days=2)).replace(microsecond=0)

    def tearDown(self):
        self.mcp.close()
        self.tmp.cleanup()

    def test_900_903_913_paquet_autre_plateforme_programme(self):
        out = self.mcp.package(
            schedule_at=self.when.isoformat())
        self.assertFalse(out["published"], out)
        meta = out["metadata"]
        self.assertEqual(meta["platform"], "other")
        self.assertEqual(meta["platform_label"], "PeerTube perso")
        self.assertEqual(meta["channel_id"], "chaine_nlox")
        self.assertEqual(meta["channel_label"], "Chaîne Nlox")
        schedule = meta["schedule"]
        self.assertEqual(schedule["publish_at_utc"],
                         self.when.isoformat())
        self.assertFalse(schedule["auto_publish"], schedule)
        self.assertEqual(schedule["status"],
                         "awaiting_manual_upload")
        # Mesure : le zip du paquet existe, hash relu, metadata
        # interne identique (platform_label/channel/schedule).
        zips = list((self.bundle / "exports").glob("*.zip"))
        self.assertEqual(len(zips), 1, zips)
        data = zips[0].read_bytes()
        self.assertEqual(
            "sha256:" + hashlib.sha256(data).hexdigest(),
            out["artifact"]["sha256"])
        with zipfile.ZipFile(zips[0]) as archive:
            inner = json.loads(archive.read("metadata.json"))
        self.assertEqual(inner["platform_label"],
                         "PeerTube perso")
        self.assertEqual(inner["schedule"]["publish_at_utc"],
                         self.when.isoformat())

    def test_902_903_comptes_chaines_declares_non_connectes(self):
        self.mcp.package(schedule_at=self.when.isoformat())
        payload = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "accounts"})
        accounts = payload["accounts_view"]
        self.assertFalse(accounts["network_used"], accounts)
        self.assertEqual(accounts["total_accounts"], 1, accounts)
        account = accounts["accounts"][0]
        self.assertEqual(account["platform"], "other")
        self.assertEqual(account["platform_label"],
                         "PeerTube perso")
        self.assertEqual(account["account_id"], "nlox")
        # Déclaré localement ≠ connecté : dit honnêtement.
        self.assertFalse(account["connected"], account)
        self.assertEqual(account["packages_prepared"], 1)
        self.assertEqual(
            [c["channel_id"] for c in account["channels"]],
            ["chaine_nlox"], account)
        self.assertEqual(account["channels"][0]["channel_label"],
                         "Chaîne Nlox")

    def test_914_915_calendrier_et_file_mesures(self):
        self.mcp.package(schedule_at=self.when.isoformat())
        # Deuxième paquet même plateforme + même heure = conflit.
        self.mcp.package(title="Vidéo lot11 bis",
                         schedule_at=self.when.isoformat())
        # Troisième sans programmation = bloqué file.
        self.mcp.package(title="Vidéo lot11 sans date")
        calendar = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "calendar"})
        view = calendar["calendar"]
        self.assertEqual(view["count"], 2, view)
        self.assertEqual(len(view["conflicts"]), 1, view)
        self.assertEqual(view["conflicts"][0]["platform"],
                         "other")
        day = self.when.date().isoformat()
        self.assertEqual(len(view["days"][day]), 2, view)
        before = (self.when - timedelta(hours=1)).isoformat()
        queue = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "queue",
            "at": before})["queue"]
        self.assertFalse(queue["auto_publish"], queue)
        self.assertEqual(len(queue["upcoming"]), 2, queue)
        self.assertEqual(len(queue["due_manual_upload"]), 0)
        self.assertEqual(len(queue["blocked_unscheduled"]), 1,
                         queue)
        after = (self.when + timedelta(hours=1)).isoformat()
        queue = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "queue",
            "at": after})["queue"]
        self.assertEqual(len(queue["due_manual_upload"]), 2,
                         queue)
        self.assertEqual(len(queue["upcoming"]), 0, queue)

    def test_912_previsualisation_mesuree(self):
        # Avant paquet : plan fourni, titre trop long pour x.
        payload = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "preview",
            "preview_plan": {
                "platform": "x", "title": "T" * 300,
                "description": "Desc", "hashtags": ["a", "b"],
                "visibility": "public"}})
        card = payload["preview"]
        self.assertFalse(card["published"], card)
        self.assertFalse(card["network_used"], card)
        self.assertEqual(card["title_chars"], 300, card)
        self.assertEqual(card["hashtags_count"], 2, card)
        self.assertFalse(card["ready_for_package"], card)
        self.assertTrue(any("titre" in issue
                            for issue in card["issues"]), card)
        # Après paquet : carte relue du journal, prête.
        out = self.mcp.package(
            schedule_at=self.when.isoformat())
        payload = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "preview",
            "plan_hash": out["plan_hash"]})
        card = payload["preview"]
        self.assertEqual(card["plan_hash"], out["plan_hash"])
        self.assertEqual(card["title"], "Vidéo lot11")
        self.assertEqual(card["title_chars"],
                         len("Vidéo lot11"), card)
        self.assertEqual(card["platform_label"],
                         "PeerTube perso")
        self.assertEqual(card["channel_id"], "chaine_nlox")
        self.assertTrue(card["ready_for_package"], card)
        self.assertEqual(card["issues"], [], card)

    def test_901_oauth_intention_pkce_sans_connexion(self):
        payload = self.mcp.ok(
            "yourcut.integration_account_list", {
                "provider_check": "oauth",
                "oauth_intention": {
                    "platform": "youtube",
                    "redirect_uri":
                        "https://example.invalid/oauth/callback",
                    "state": "s" * 32,
                    "code_challenge": "c" * 43}})
        check = payload["provider_check"]
        self.assertFalse(check["connected"], check)
        self.assertFalse(check["browser_opened"], check)
        self.assertFalse(check["token_stored"], check)
        self.assertFalse(check["external_call_made"], check)
        intention = check["intention"]
        self.assertEqual(intention["platform"], "youtube")
        self.assertEqual(intention["code_challenge_method"],
                         "S256")
        self.assertIn("youtube.upload", intention["scope"])
        # Le state n'est pas réémis en clair : hash mesuré seul.
        self.assertNotIn("state", intention)
        self.assertRegex(intention["state_sha256"],
                         r"^[0-9a-f]{64}$")
        self.assertGreaterEqual(
            len(check["platforms"]), 5, check)
        self.assertTrue(all(
            not p["connected"] for p in check["platforms"]),
            check)
        # Redirect non HTTPS refusé, aucune intention produite.
        payload, err = self.mcp.call(
            "yourcut.integration_account_list", {
                "provider_check": "oauth",
                "oauth_intention": {
                    "platform": "youtube",
                    "redirect_uri": "http://example.invalid/cb",
                    "state": "s" * 32,
                    "code_challenge": "c" * 43}})
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"],
                         "invalid_argument", payload)

    def test_917_918_erreurs_et_reessai_journal(self):
        journal = Journal(
            self.bundle / "history" / "journal.jsonl")
        journal.append_event({
            "kind": "publish.started", "plan_hash": "plan_echec",
            "platform": "youtube", "account": "nlox",
            "title": "Échec simulé connecteur"})
        journal.append_event({
            "kind": "publish.failed", "plan_hash": "plan_echec",
            "platform": "youtube", "account": "nlox",
            "error": {"code": "publisher_failed",
                      "message": "boom token=SECRET123 fin"}})
        journal.append_event({
            "kind": "publish.done", "plan_hash": "plan_ok",
            "platform": "youtube", "account": "nlox",
            "remote_id": "vid123"})
        payload = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "errors"})
        errors = payload["errors_view"]
        self.assertEqual(errors["total_errors"], 1, errors)
        entry = errors["errors"][0]
        self.assertEqual(entry["code"], "publisher_failed")
        self.assertEqual(entry["category"], "plateforme")
        self.assertTrue(entry["retryable"], entry)
        self.assertTrue(entry["user_action_fr"], entry)
        self.assertNotIn("SECRET123",
                         json.dumps(payload), payload)
        retry = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "retry",
            "plan_hash": "plan_echec", "attempt": 1})["retry"]
        self.assertTrue(retry["allowed"], retry)
        self.assertEqual(retry["delay_s"], 30, retry)
        self.assertFalse(retry["auto_retry"], retry)
        retry = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "retry",
            "plan_hash": "plan_echec", "attempt": 4,
            "max_attempts": 3})["retry"]
        self.assertFalse(retry["allowed"], retry)
        self.assertEqual(retry["reason"],
                         "max_attempts_reached", retry)
        retry = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "retry",
            "plan_hash": "plan_ok", "attempt": 1})["retry"]
        self.assertFalse(retry["allowed"], retry)
        self.assertEqual(retry["reason"], "already_published",
                         retry)

    def test_refus_avant_approbation(self):
        past = (datetime.now(timezone.utc)
                - timedelta(days=1)).isoformat()
        for extra in (
                {"schedule_at": past},
                {"schedule_at": "2027-01-01T10:00:00"},
                {"platform_label": "token=SECRET123"},
                {"channel_label": "https://example.invalid/x"}):
            payload, err = self.mcp.call(
                "yourcut.publish_create", {
                    "project_id": "yc_demo",
                    "artifact_id": ARTIFACT_ID,
                    "platform": "other", "account_id": "nlox",
                    "title": "Refus lot11",
                    "expected_revision": 3,
                    "idempotency_key": "lot11-refus",
                    **extra})
            self.assertTrue(err, payload)
            self.assertEqual(payload["error"]["code"],
                             "invalid_argument", payload)
        payload, err = self.mcp.call("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "retry"})
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"],
                         "invalid_argument", payload)


if __name__ == "__main__":
    unittest.main()
