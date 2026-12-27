"""Lot 39 vague max50 (2026-12-27) — stockage/production, aucun
nouvel outil (147 outils inchangés).

IDs a_creer prouvés par appels MCP réels (McpServer.handle +
approbation signée locale), persistance relue, fichiers vérifiés
par hash/ffprobe :
1201-1206, 1216, 1217 (médias partagés/bibliothèques/volumes/
déplacement/relocalisation/archivage/historique/sync),
1254 (corrections réversibles), 1262-1264, 1267-1271, 1273-1275
(idées/scripts/storyboards/personnages/lieux/ressources/tâches/
checklist/workflows/réutilisation), et a_creer 1276-1323 :
1277, 1278, 1281-1284, 1289, 1290, 1292, 1295, 1298, 1299,
1301, 1302, 1311, 1313, 1314, 1318, 1320, 1323 (réutilisation,
temps/coûts/crédits, séries, intégrations locales, marketplace
templates, Lottie timeline). Aucun envoi externe : dossiers
locaux confinés seulement.
Limites : packages d'échange locaux (pas de formats
propriétaires natifs), renderer Lottie formes/solides.
"""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.asset_import import deposit
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000


def make_illustrator_pdf() -> bytes:
    content = b"1 0 0 rg 20 20 160 160 re f\n"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] "
        b"/Contents 4 0 R /Resources << >> >>",
        b"<< /Length %d >>\nstream\n%sendstream" % (len(content),
                                                    content),
        b"<< /Title (Logo) /Creator (Adobe Illustrator 28.0) "
        b"/Producer (Adobe PDF library) >>",
    ]
    out = bytearray(b"%PDF-1.6\n%Adobe Illustrator\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, body)
    xref = len(out)
    out += b"xref\n0 %d\n" % (len(objects) + 1)
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += (b"trailer\n<< /Size %d /Root 1 0 R /Info 5 0 R >>\n"
            b"startxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref))
    return bytes(out)


def make_lottie() -> dict:
    return {
        "v": "5.7.0", "fr": 10, "ip": 0, "op": 20, "w": 320,
        "h": 180, "nm": "lot39",
        "layers": [
            {"ty": 4, "nm": "rect", "ip": 0, "op": 20,
             "ks": {"o": {"a": 0, "k": 100},
                    "p": {"a": 1, "k": [
                        {"t": 0, "s": [60, 90, 0],
                         "e": [260, 90, 0]},
                        {"t": 20, "s": [260, 90, 0]}]},
                    "s": {"a": 0, "k": [100, 100, 100]},
                    "r": {"a": 0, "k": 0}},
             "shapes": [{"ty": "gr", "it": [
                 {"ty": "rc", "s": {"a": 0, "k": [80, 80]},
                  "p": {"a": 0, "k": [0, 0]}},
                 {"ty": "fl",
                  "c": {"a": 0, "k": [0.2, 0.4, 1, 1]},
                  "o": {"a": 0, "k": 100}}]}]},
            {"ty": 1, "nm": "fond", "ip": 0, "op": 20,
             "sc": "#101828", "sw": 320, "sh": 180,
             "ks": {"o": {"a": 0, "k": 100},
                    "p": {"a": 0, "k": [160, 90, 0]},
                    "s": {"a": 0, "k": [100, 100, 100]},
                    "r": {"a": 0, "k": 0}}},
        ]}


@unittest.skipUnless(shutil.which("ffmpeg")
                     and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe requis")
class LotWave39Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-wave39-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.root.mkdir(parents=True)
        self.external = Path(self.tmp.name) / "external"
        self.external.mkdir()
        env = mock.patch.dict(os.environ, {
            "YOURCUT_EXTERNAL_LIBRARY_ROOT": str(self.external)})
        env.start()
        self.addCleanup(env.stop)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.n = 0
        created = self.write("yourcut.project_create", {
            "name": "Lot 39", "expected_revision": 0},
            project=False)
        self.project_id = created["project_id"]
        self.bundle = next(
            p for p in self.root.iterdir()
            if (p / "yourcut.json").is_file())
        self.assets = {}
        self._seed_media()

    # -- harnais MCP réel ---------------------------------------------------

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def revision(self, project_id=None):
        return self.call("yourcut.project_get", {
            "project_id": project_id or self.project_id})["revision"]

    def write(self, name, args, project=True, project_id=None):
        self.n += 1
        args = {"idempotency_key": f"wave39-{self.n}", **args}
        if project:
            args = {"project_id": project_id or self.project_id,
                    "expected_revision": self.revision(project_id),
                    **args}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(self.root)
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call(name, {**args,
                                "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        return done

    def _ffmpeg(self, args):
        proc = subprocess.run(["ffmpeg", "-v", "error", "-y", *args],
                              capture_output=True, text=True,
                              timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def _seed_media(self):
        src = Path(self.tmp.name) / "src"
        src.mkdir()
        video = src / "rush.mp4"
        self._ffmpeg(["-f", "lavfi", "-i",
                      "testsrc=size=320x180:rate=10:duration=2",
                      "-f", "lavfi", "-i",
                      "sine=frequency=440:duration=2",
                      "-shortest", "-c:v", "libx264",
                      "-pix_fmt", "yuv420p", "-c:a", "aac",
                      str(video)])
        video2 = src / "rush2.mp4"
        self._ffmpeg(["-f", "lavfi", "-i",
                      "color=c=red:size=320x180:rate=10:duration=2",
                      "-c:v", "libx264", "-pix_fmt", "yuv420p",
                      str(video2)])
        audio = src / "voix.wav"
        self._ffmpeg(["-f", "lavfi", "-i",
                      "sine=frequency=220:duration=2",
                      "-ar", "48000", str(audio)])
        image = src / "photo.png"
        self._ffmpeg(["-f", "lavfi", "-i",
                      "color=c=blue:size=160x90", "-frames:v", "1",
                      str(image)])
        for key, path, kind in (("video", video, "video"),
                                ("video2", video2, "video"),
                                ("audio", audio, "audio"),
                                ("image", image, "image")):
            deposited = deposit(self.root, self.project_id, path,
                                kind=kind)
            done = self.write("yourcut.asset_import", {
                "asset_id": deposited["asset_id"], "kind": kind,
                "sha256": deposited["sha256"]})
            self.assets[key] = done["asset_id"]
        # Timeline + organisation volontairement sale (corrections).
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        doc["timelines"] = [{
            "id": "tl_1", "name": "Principal", "clips": [
                {"id": "clip_v", "asset": self.assets["video"],
                 "track": "V1", "start_ticks": 0,
                 "duration_ticks": 2 * TICKS, "source_in_ticks": 0},
                {"id": "clip_a", "asset": self.assets["audio"],
                 "track": "A1", "start_ticks": 0,
                 "duration_ticks": 2 * TICKS, "source_in_ticks": 0},
            ]}]
        for asset in doc["assets"]:
            if asset["id"] == self.assets["video"]:
                asset["organization"] = {
                    "folder": " Rushs ", "collections": [],
                    "tags": [" hero ", "hero", ""],
                    "favorite": True, "note": " note ",
                    "rating": 9, "custom_order": 1}
                asset["proxy"] = {"path": "proxies/absent.mp4",
                                  "sha256": "0" * 64}
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")

    def doc(self):
        return json.loads((self.bundle / "yourcut.json").read_text())

    # -- tests ---------------------------------------------------------------

    def test_aucun_nouvel_outil(self):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                             "method": "tools/list", "params": {}})
        tools = r["result"]["tools"]
        names = [t["name"] for t in tools]
        self.assertEqual(len(names), 169)
        self.assertEqual(len(names), len(set(names)))
        by_name = {t["name"]: t for t in tools}
        self.assertIn("action", by_name["yourcut.media_organize"]
                      ["inputSchema"]["properties"])
        self.assertIn("fields", by_name["yourcut.comment_create"]
                      ["inputSchema"]["properties"])
        self.assertIn("timeline_render",
                      by_name["yourcut.lottie_import"]
                      ["inputSchema"]["properties"])

    def test_stockage_1201_1206_1216_1217(self):
        vid, img = self.assets["video"], self.assets["image"]
        # 1201 médias partagés + filtre asset_list.
        shared = self.write("yourcut.media_organize", {
            "action": "share_set", "asset_id": vid,
            "shared_with": [{"member_id": "solarus",
                             "role": "editor"}]})
        self.assertEqual(shared["visibility"], "shared")
        listed = self.call("yourcut.asset_list", {
            "project_id": self.project_id, "shared_with": "solarus"})
        self.assertEqual([a["id"] for a in listed["assets"]], [vid])
        # 1202 bibliothèque centralisée + 1217 sync vers 2e projet.
        self.write("yourcut.media_organize", {
            "action": "library_create", "library_id": "centrale",
            "library_name": "Bibliothèque centrale"})
        added = self.write("yourcut.media_organize", {
            "action": "library_add", "library_id": "centrale",
            "asset_id": vid})
        self.assertTrue(added["entry"]["sha256"])
        other = self.write("yourcut.project_create", {
            "name": "Autre projet", "expected_revision": 0},
            project=False)
        synced = self.write("yourcut.media_organize", {
            "action": "library_sync", "library_id": "centrale"},
            project_id=other["project_id"])
        self.assertIn(vid, synced["imported"])
        # 1203 volumes + 1204 déplacement automatique.
        self.write("yourcut.media_organize", {
            "action": "volume_create", "volume_id": "rapide",
            "volume_name": "Volume rapide",
            "quota_bytes": 10 ** 9})
        self.write("yourcut.media_organize", {
            "action": "volume_create", "volume_id": "archive-vol",
            "volume_name": "Volume archive"})
        assigned = self.write("yourcut.media_organize", {
            "action": "volume_assign", "volume_id": "rapide",
            "asset_id": img})
        self.assertTrue(assigned["moved"])
        volume_file = (self.root / ".yourcut-volumes" / "rapide"
                       / "media" / f"{assigned['sha256']}.png")
        self.assertTrue(volume_file.is_file())
        self.assertEqual(
            hashlib.sha256(volume_file.read_bytes()).hexdigest(),
            assigned["sha256"])
        moved = self.write("yourcut.media_organize", {
            "action": "auto_move", "volume_id": "rapide",
            "rule_kind": "audio"})
        self.assertIn(self.assets["audio"], moved["moved"])
        on_volume = self.call("yourcut.asset_list", {
            "project_id": self.project_id, "volume_id": "rapide"})
        self.assertEqual(
            {a["id"] for a in on_volume["assets"]},
            {img, self.assets["audio"]})
        # 1216 historique de localisation.
        history = self.write("yourcut.media_organize", {
            "action": "location_history", "asset_id": img})
        self.assertTrue(history["online"])
        self.assertEqual(history["volume_id"], "rapide")
        self.assertGreaterEqual(len(history["location_history"]), 1)
        # 1205 relocalisation : cache bundle supprimé, retrouvé
        # par hash sur le volume.
        asset = next(a for a in self.doc()["assets"]
                     if a["id"] == img)
        cache = self.bundle / asset["paths"][0]
        cache.unlink()
        offline = self.call("yourcut.asset_list", {
            "project_id": self.project_id, "online": False})
        self.assertIn(img, [a["id"] for a in offline["assets"]])
        relocalised = self.write("yourcut.media_organize", {
            "action": "relocalise", "asset_id": img})
        self.assertTrue(relocalised["relocalised"])
        self.assertTrue(cache.is_file())
        # 1206 archivage + restauration.
        archived = self.write("yourcut.project_snapshot", {
            "label": "final", "destination": "archive"})
        self.assertFalse(archived["replayed"])
        manifest = json.loads((
            self.root / ".yourcut-archive" / archived["archive_id"]
            / "archive-manifest.json").read_text())
        self.assertEqual(manifest["project_id"], self.project_id)
        summary = self.call("yourcut.project_get", {
            "project_id": self.project_id})
        self.assertEqual(
            summary["production"]["archived"]["archive_id"],
            archived["archive_id"])
        restored = self.write("yourcut.project_create", {
            "name": "Restauré", "expected_revision": 0,
            "restore_archive_id": archived["archive_id"]},
            project=False)
        self.assertNotEqual(restored["project_id"], self.project_id)
        self.assertEqual(
            len(self.call("yourcut.asset_list", {
                "project_id": restored["project_id"]})["assets"]),
            len(self.assets))

    def test_corrections_1254_et_temps_1281(self):
        applied = self.write("yourcut.media_organize", {
            "action": "qa_correction_apply",
            "correction_kind": "all"})
        self.assertGreaterEqual(applied["assets_corrected"], 1)
        asset = next(a for a in self.doc()["assets"]
                     if a["id"] == self.assets["video"])
        self.assertEqual(asset["organization"]["folder"], "Rushs")
        self.assertEqual(asset["organization"]["tags"], ["hero"])
        self.assertEqual(asset["organization"]["rating"], 5)
        self.assertNotIn("proxy", asset)
        reverted = self.write("yourcut.media_organize", {
            "action": "qa_correction_revert",
            "correction_id": applied["correction_id"]})
        self.assertTrue(reverted["reverted"])
        asset = next(a for a in self.doc()["assets"]
                     if a["id"] == self.assets["video"])
        self.assertEqual(asset["organization"]["rating"], 9)
        self.assertIn("proxy", asset)
        # 1281 suivi du temps de montage.
        logged = self.write("yourcut.media_organize", {
            "action": "time_log", "minutes": 45,
            "activity": "montage", "session_id": "session-1"})
        self.assertEqual(logged["total_minutes"], 45)
        logged = self.write("yourcut.media_organize", {
            "action": "time_log", "minutes": 15,
            "activity": "mixage"})
        self.assertEqual(logged["total_hours"], 1.0)
        summary = self.call("yourcut.project_get", {
            "project_id": self.project_id})
        self.assertEqual(
            summary["production"]["editing_minutes_total"], 60)

    def test_production_board(self):
        entries = [
            ("idea", "Short sur les volumes",
             {"hook": "Ton disque est plein ?", "format": "9:16"}),
            ("script", "Script épisode 1",
             {"scene_count": 4, "version": 2}),
            ("storyboard", "Storyboard épisode 1",
             {"shots": [{"description": "Plan large",
                         "duration_s": 3},
                        {"description": "Gros plan",
                         "duration_s": 2}]}),
            ("character", "Omni",
             {"role": "présentateur", "description": "Archanges"}),
            ("location", "Studio violet",
             {"location_type": "studio",
              "description": "Fond galaxie"}),
            ("resource", "Micro cravate",
             {"resource_type": "audio", "quantity": 1}),
            ("task", "Exporter le short",
             {"assignee": "mahmoudi", "due": "2026-12-28"}),
            ("checklist", "Avant montage",
             {"items": [{"label": "Rushs importés", "done": True},
                        {"label": "Script relu", "done": False}]}),
            ("cost", "Location studio",
             {"amount": 50, "currency": "EUR",
              "category": "tournage"}),
            ("ai_credit", "Voix IA",
             {"provider": "local", "credits": 120}),
        ]
        created = {}
        for kind, text, fields in entries:
            done = self.write("yourcut.comment_create", {
                "author_id": "mahmoudi", "kind": kind, "text": text,
                "fields": fields})
            created[kind] = done["comment_id"]
            listed = self.call("yourcut.comment_list", {
                "project_id": self.project_id, "kind": kind})
            self.assertEqual(listed["total"], 1, kind)
        self.write("yourcut.comment_create", {
            "author_id": "mahmoudi", "kind": "cost",
            "text": "Accessoires",
            "fields": {"amount": 25.5, "currency": "EUR"}})
        costs = self.call("yourcut.comment_list", {
            "project_id": self.project_id, "kind": "cost"})
        self.assertEqual(costs["summary"]["cost_totals"]["EUR"],
                         75.5)
        credits = self.call("yourcut.comment_list", {
            "project_id": self.project_id, "kind": "ai_credit"})
        self.assertEqual(credits["summary"]["credits_total"], 120)
        # Tâche faite + checklist complétée via comment_update.
        updated = self.write("yourcut.comment_update", {
            "comment_id": created["task"], "status": "fait"})
        self.assertTrue(updated["resolved"])
        updated = self.write("yourcut.comment_update", {
            "comment_id": created["checklist"],
            "fields": {"items": [
                {"label": "Rushs importés", "done": True},
                {"label": "Script relu", "done": True}]},
            "status": "fait"})
        self.assertTrue(updated["resolved"])
        checklist = self.call("yourcut.comment_list", {
            "project_id": self.project_id, "kind": "checklist"})
        self.assertEqual(checklist["summary"]["checklist_done"], 2)
        self.assertEqual(checklist["summary"]["checklist_total"], 2)

    def test_workflows_reutilisation_marketplace(self):
        # 1273 workflows + 1275/1277/1278 réutilisation.
        for kind in ("intro", "outro", "transition", "animation",
                     "workflow"):
            listed = self.call("yourcut.template_unified_list",
                               {"kind": kind})
            self.assertGreaterEqual(listed["total"], 1, kind)
        draft = self.call("yourcut.template_apply", {
            "reuse_template_id": "reuse-intro-royale",
            "text": "Bienvenue"})
        self.assertEqual(draft["draft"]["kind"], "intro")
        before = len(self.call("yourcut.project_unified_get", {})
                     ["project"]["clips"])
        done = self.write("yourcut.template_montage_create", {
            "reuse_template_id": "reuse-transition-fondu"},
            project=False)
        self.assertEqual(done["clip"]["params"]["transition"],
                         "fondu")
        done = self.write("yourcut.template_montage_create", {
            "reuse_template_id": "reuse-animation-logo"},
            project=False)
        self.assertIn("keyframes", done["clip"]["params"])
        # Réutiliser un clip existant.
        clip_id = done["clip"]["id"]
        reused = self.write("yourcut.template_montage_create", {
            "reuse_clip_id": clip_id, "title": "Logo réutilisé"},
            project=False)
        self.assertEqual(reused["clip"]["title"], "Logo réutilisé")
        # Workflow complet + série d'épisodes (1289 côté clips).
        workflow = self.write("yourcut.template_montage_create", {
            "workflow_id": "wf-short-quotidien",
            "series_episodes": 2}, project=False)
        self.assertEqual(len(workflow["clips"]), 8)
        project = self.call("yourcut.project_unified_get", {})[
            "project"]
        self.assertGreater(len(project["clips"]), before)
        self.assertEqual(project["workflows"][-1]["episodes"], 2)
        # 1320 marketplace templates : publier localement (geste
        # catalogue), lister type=modele, installer + poser.
        from yourcut.communaute.ajouts import MENTION, empreinte
        from yourcut.community import Catalogue
        item = {
            "schema": "yourcut.community/1",
            "id": "template-intro-test", "type": "modele",
            "version": "1.0.0", "licence": "MIT",
            "titre": "Template intro test",
            "description": "Intro réutilisable de test",
            "mention": MENTION,
            "auteur": {"nom_affiche": "Nlox",
                       "compte_id": "nlox-test"},
            "payload": {"parametres": {
                "duration": {"genre": "nombre", "valeur": 3,
                             "min": 1, "max": 10},
                "mode": {"genre": "texte", "valeur": "montage"}}},
        }
        Catalogue(self.root).publier(item, empreinte(item))
        listed = self.call("yourcut.marketplace_item_list",
                           {"type": "modele"})
        self.assertEqual(listed["total"], 1)
        self.assertFalse(listed["items"][0]["installed"])
        installed = self.write("yourcut.template_montage_create", {
            "marketplace_item_id": "template-intro-test"},
            project=False)
        self.assertEqual(installed["installed"]["statut"],
                         "installe")
        listed = self.call("yourcut.marketplace_item_list",
                           {"type": "template"})
        self.assertTrue(listed["items"][0]["installed"])

    def test_reutilisation_projets_series_remplacement(self):
        # 1274 réutilisation + 1290 remplacement automatique.
        duplicate = self.write("yourcut.project_create", {
            "name": "Copie remplacée", "expected_revision": 0,
            "reuse_from_project_id": self.project_id,
            "media_replacements": {
                self.assets["video"]: self.assets["video2"]}},
            project=False)
        self.assertEqual(duplicate["clips_replaced"], 1)
        timeline = self.call("yourcut.timeline_get", {
            "project_id": duplicate["project_id"]})
        clip = next(c for c in timeline["clips"]
                    if c["id"] == "clip_v")
        self.assertEqual(clip["asset"], self.assets["video2"])
        # 1289 productions en série depuis le modèle.
        series = self.write("yourcut.project_create", {
            "name": "Série Quantum", "expected_revision": 0,
            "reuse_from_project_id": self.project_id,
            "series_episodes": 3,
            "episode_titles": ["Épisode un", "Épisode deux",
                               "Épisode trois"]}, project=False)
        self.assertEqual(series["episodes"], 3)
        self.assertEqual(
            [p["name"] for p in series["projects"]],
            ["Épisode un", "Épisode deux", "Épisode trois"])
        self.assertEqual(
            len({p["project_id"] for p in series["projects"]}), 3)

    def test_integrations_locales(self):
        # Tâche pour le package gestion de projet.
        self.write("yourcut.comment_create", {
            "author_id": "mahmoudi", "kind": "task",
            "text": "Livrer le montage",
            "fields": {"assignee": "mahmoudi",
                       "due": "2026-12-28"}})
        # 1292 Illustrator bridge SVG éditable.
        ai_path = Path(self.tmp.name) / "logo.ai"
        ai_path.write_bytes(make_illustrator_pdf())
        deposited = deposit(self.root, self.project_id, ai_path,
                            kind="image")
        bridged = self.write("yourcut.asset_import", {
            "asset_id": deposited["asset_id"], "kind": "image",
            "sha256": deposited["sha256"],
            "bridge": "illustrator"})
        svg = (self.bundle / "exports" / "illustrator"
               / f"{deposited['asset_id']}.svg")
        self.assertTrue(svg.is_file())
        self.assertIn(b"<svg", svg.read_bytes()[:4096])
        self.assertEqual(
            hashlib.sha256(svg.read_bytes()).hexdigest(),
            bridged["illustrator_bridge"]["svg_sha256"])
        # 1295 Media Encoder : file locale.
        queue = self.write("yourcut.render_batch_create", {
            "encoder": "media_encoder",
            "items": [{"preset_id": "yourcut-youtube-1080p"},
                      {"preset_id": "yourcut-shorts"}]})
        self.assertEqual(queue["total"], 2)
        queue_file = (self.bundle / "exports"
                      / "media-encoder-queue"
                      / f"{queue['queue_id']}.json")
        self.assertTrue(queue_file.is_file())
        self.assertEqual(
            hashlib.sha256(queue_file.read_bytes()).hexdigest(),
            queue["queue_file_sha256"])
        # 1298/1299 stems Pro Tools / Logic Pro.
        for target in ("pro_tools", "logic_pro"):
            package = self.write("yourcut.audio_bounce_create", {
                "handoff_target": target, "mode": "stems",
                "format": "wav"})
            self.assertGreaterEqual(package["total"], 1)
            stem = (self.bundle / "exports" / package["package_id"]
                    / package["stems"][0]["file"])
            self.assertTrue(stem.is_file())
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries",
                 "stream=codec_name,sample_rate", "-of", "json",
                 str(stem)], capture_output=True, text=True)
            stream = json.loads(probe.stdout)["streams"][0]
            self.assertEqual(stream["sample_rate"], "48000")
        # 1301/1302/1311/1313/1314 packages d'échange.
        for fmt in ("cinema4d", "unreal", "project_mgmt", "dam",
                    "production"):
            package = self.write("yourcut.export_interchange", {
                "format": fmt})
            manifest = (self.bundle / "exports"
                        / package["package_id"] / "manifest.json")
            self.assertTrue(manifest.is_file(), fmt)
            data = json.loads(manifest.read_text())
            self.assertEqual(data["project_id"], self.project_id)
            self.assertGreaterEqual(len(package["media"]), 1)
        tasks_csv = list((self.bundle / "exports").glob(
            "project_mgmt_*/tasks.csv"))
        self.assertTrue(tasks_csv)
        self.assertIn("Livrer le montage",
                      tasks_csv[0].read_text())
        # 1313 DAM sync : métadonnée éditée côté DAM réimportée.
        self.write("yourcut.media_organize", {
            "action": "dam_sync", "dam_id": "dam-local"})
        dam_manifest_path = (self.root / ".yourcut-dam"
                             / "dam-local" / "dam-manifest.json")
        dam = json.loads(dam_manifest_path.read_text())
        dam["assets"][self.assets["image"]]["organization"] = {
            "folder": "Depuis DAM", "collections": [],
            "tags": ["dam"], "favorite": False, "note": "",
            "rating": 4, "custom_order": None}
        dam_manifest_path.write_text(json.dumps(dam))
        synced = self.write("yourcut.media_organize", {
            "action": "dam_sync", "dam_id": "dam-local"})
        self.assertIn(self.assets["image"],
                      synced["metadata_imported"])
        asset = next(a for a in self.doc()["assets"]
                     if a["id"] == self.assets["image"])
        self.assertEqual(asset["organization"]["folder"],
                         "Depuis DAM")
        # 1314 production sync : entrée éditée côté sync réimportée.
        self.write("yourcut.media_organize", {
            "action": "production_sync",
            "production_id": "prod-locale"})
        sync_path = (self.root / ".yourcut-production-sync"
                     / "prod-locale" / "production.json")
        remote = json.loads(sync_path.read_text())
        remote["entries"].append({
            "comment_id": "task_externe", "kind": "task",
            "text": "Tâche importée", "author_id": "sync",
            "fields": {"assignee": "mahmoudi"},
            "status": "a_faire", "resolved": False,
            "created_at": 9999999999, "updated_at": 9999999999})
        sync_path.write_text(json.dumps(remote))
        synced = self.write("yourcut.media_organize", {
            "action": "production_sync",
            "production_id": "prod-locale"})
        self.assertIn("task_externe", synced["imported"])
        tasks = self.call("yourcut.comment_list", {
            "project_id": self.project_id, "kind": "task"})
        self.assertIn("Tâche importée",
                      [t["text"] for t in tasks["comments"]])
        # 1318 sync bibliothèque externe (dossier hôte local).
        external_dir = self.external / "banque-locale"
        external_dir.mkdir()
        self._ffmpeg(["-f", "lavfi", "-i",
                      "sine=frequency=330:duration=1",
                      str(external_dir / "musique.wav")])
        synced = self.write("yourcut.media_organize", {
            "action": "external_library_sync",
            "external_library_id": "banque-locale"})
        self.assertIn("musique.wav", synced["scanned_files"])
        self.assertEqual(len(synced["imported"]), 1)
        self.assertTrue(
            (external_dir / "yourcut-library.json").is_file())

    def test_estimation_1282_et_lottie_1323(self):
        estimate = self.call("yourcut.render_estimate_time", {
            "preset_id": "yourcut-youtube-1080p",
            "project_id": self.project_id, "calibrate": True,
            "sample_seconds": 1})
        self.assertTrue(estimate["calibrated"])
        self.assertGreater(
            estimate["benchmark"]
            ["megapixel_frames_per_second"], 0)
        self.assertLessEqual(estimate["estimated_seconds_min"],
                             estimate["estimated_seconds_max"])
        # 1323 Lottie rendu dans la timeline.
        lottie_path = Path(self.tmp.name) / "anim.json"
        lottie_path.write_text(json.dumps(make_lottie()))
        deposited = deposit(self.root, self.project_id,
                            lottie_path, kind="lottie")
        rendered = self.write("yourcut.lottie_import", {
            "asset_id": deposited["asset_id"],
            "sha256": deposited["sha256"],
            "timeline_render": True, "track": "V2",
            "start_ms": 0, "width": 320, "height": 180,
            "fps": 10})
        self.assertEqual(rendered["frames"], 20)
        self.assertTrue(rendered["frames_differ"])
        self.assertGreater(
            rendered["stats_first"]["non_transparent_ratio"], 0.5)
        webm = (self.bundle / "exports"
                / f"{rendered['render_id']}.webm")
        self.assertTrue(webm.is_file())
        self.assertEqual(
            hashlib.sha256(webm.read_bytes()).hexdigest(),
            rendered["webm_sha256"])
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "format=duration", "-of", "json", str(webm)],
            capture_output=True, text=True)
        duration = float(json.loads(probe.stdout)["format"]
                         ["duration"])
        self.assertAlmostEqual(duration, 2.0, delta=0.6)
        timeline = self.call("yourcut.timeline_get", {
            "project_id": self.project_id})
        clip = next(c for c in timeline["clips"]
                    if c["id"] == rendered["clip_id"])
        self.assertEqual(clip["asset"], rendered["asset_id"])
        self.assertEqual(clip["track"], "V2")


if __name__ == "__main__":
    unittest.main()
