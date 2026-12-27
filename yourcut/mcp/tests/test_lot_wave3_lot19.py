"""Lot wave3-lot19 (2026-12-27) — IDs 1311, 1312, 1313, 1314,
1321, 1322 + réserve NOT_WIRED 41, 44, 45, 46.

Preuve par appel MCP réel (McpServer.handle + approbation signée
locale) + mesure relue (ffprobe, hash, fichiers de sync relus,
métadonnées Lottie comparées). Aucun nouvel outil (167).

- 41/44/45/46 : asset_import vidéo MP4 / audio WAV / GIF animé /
  WebP animé déposés en confiné, probe animé mesuré, fichier du
  bundle relu par hash + ffprobe (frames/durée).
- 1311 gestion de projet : media_organize
  action=project_mgmt_sync (NOUVEAU) — sync bidirectionnelle
  confinée des tâches (tasks.json + tasks.csv), tâche externe
  éditée réimportée avec mapping de statut, conflits listés ;
  + export_interchange format=project_mgmt (package + CSV).
  Fallback honnête : aucun compte Notion/Trello/Asana, aucun
  réseau ; dossier de sync local confiné seulement.
- 1312 collaboration : media_organize action=collab_sync
  (NOUVEAU) — membres/rôles + commentaires synchronisés en
  confiné, membre et commentaire externes réimportés, relus par
  collab_member_list/comment_list, permission vérifiée.
  Fallback : aucun outil externe contacté.
- 1313 DAM : media_organize action=dam_sync bidirectionnel
  (métadonnée éditée côté DAM réimportée, média par hash) +
  export_interchange format=dam. Fallback local confiné.
- 1314 production : media_organize action=production_sync
  (entrée externe réimportée, relue comment_list) +
  export_interchange format=production. Fallback local.
- 1321 Lottie import : lottie_import local=true (NOUVEAU) importe
  .json ET .lottie déposés dans le bundle (asset animation +
  métadonnées mesurées), sans moteur EffectCraft.
- 1322 Lottie export : lottie_export local=true (NOUVEAU) depuis
  l'asset importé, format=json puis format=lottie (dotLottie),
  contenu relu (layers/métadonnées égales, zip manifest +
  animations/), hash vérifié. Moteur EffectCraft non requis ;
  chemin moteur inchangé quand local absent.
"""
import hashlib
import io
import json
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.asset_import import deposit
from yourcut.mcp.server import McpServer

LOTTIE = {
    "v": "5.7.4", "fr": 10, "ip": 0, "op": 20, "w": 320, "h": 180,
    "nm": "lot19", "ddd": 0, "assets": [],
    "layers": [
        {"ddd": 0, "ind": 1, "ty": 4, "nm": "rect", "sr": 1,
         "ks": {"o": {"a": 0, "k": 100}, "r": {"a": 0, "k": 0},
                "p": {"a": 1, "k": [
                    {"t": 0, "s": [60, 90, 0], "e": [260, 90, 0]},
                    {"t": 20, "s": [260, 90, 0]}]},
                "a": {"a": 0, "k": [0, 0, 0]},
                "s": {"a": 0, "k": [100, 100, 100]}},
         "ao": 0, "shapes": [{"ty": "gr", "nm": "g", "it": [
             {"ty": "rc", "s": {"a": 0, "k": [80, 80]},
              "p": {"a": 0, "k": [0, 0]}},
             {"ty": "fl", "c": {"a": 0, "k": [0.2, 0.4, 1, 1]},
              "o": {"a": 0, "k": 100}}]}],
         "ip": 0, "op": 20, "st": 0, "bm": 0},
        {"ddd": 0, "ind": 2, "ty": 1, "nm": "fond", "sr": 1,
         "sc": "#101828", "sw": 320, "sh": 180,
         "ks": {"o": {"a": 0, "k": 100}, "r": {"a": 0, "k": 0},
                "p": {"a": 0, "k": [160, 90, 0]},
                "a": {"a": 0, "k": [0, 0, 0]},
                "s": {"a": 0, "k": [100, 100, 100]}},
         "ao": 0, "ip": 0, "op": 20, "st": 0, "bm": 0}],
}


def dotlottie_bytes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("manifest.json", json.dumps(
            {"version": "1", "animations": [{"id": "lot19"}]}))
        archive.writestr("animations/lot19.json",
                         json.dumps(LOTTIE))
    return buf.getvalue()


@unittest.skipUnless(shutil.which("ffmpeg")
                     and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe requis")
class LotWave3Lot19Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-lot19-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.root.mkdir(parents=True)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.n = 0
        created = self.write("yourcut.project_create", {
            "name": "Lot 19", "expected_revision": 0},
            project=False)
        self.project_id = created["project_id"]
        self.bundle = next(
            p for p in self.root.iterdir()
            if (p / "yourcut.json").is_file())

    # -- harnais MCP réel --------------------------------------------
    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def revision(self):
        return self.call("yourcut.project_get", {
            "project_id": self.project_id})["revision"]

    def write(self, name, args, project=True):
        self.n += 1
        args = {"idempotency_key": f"lot19-{self.n}", **args}
        if project:
            args = {"project_id": self.project_id,
                    "expected_revision": self.revision(), **args}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(self.root)
        loop.approve(req, expected_hash=loop.pending(req)[
            "action_hash"])
        done = self.call(name, {**args,
                                "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        return done

    def doc(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))

    def ffmpeg(self, args):
        proc = subprocess.run(["ffmpeg", "-v", "error", "-y", *args],
                              capture_output=True, text=True,
                              timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def probe(self, path):
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-count_frames",
             "-show_entries",
             "stream=codec_type,codec_name,width,height,"
             "nb_read_frames:format=duration",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def import_media(self, source, kind):
        dep = deposit(self.root, self.project_id, source, kind=kind)
        result = self.write("yourcut.asset_import", {
            "asset_id": dep["asset_id"], "kind": kind,
            "sha256": dep["sha256"]})
        entry = next(a for a in self.doc()["assets"]
                     if a.get("sha256") == dep["sha256"]
                     or a["id"] == result.get("asset_id"))
        stored = self.bundle / entry["paths"][0]
        self.assertTrue(stored.is_file())
        self.assertEqual(
            hashlib.sha256(stored.read_bytes()).hexdigest(),
            dep["sha256"])
        return dep, result, entry, stored

    # -- réserve 41/44/45/46 ------------------------------------------
    def test_reserve_41_44_45_46_imports_mesures(self):
        src = Path(self.tmp.name) / "src"
        src.mkdir()
        video = src / "rush.mp4"
        self.ffmpeg(["-f", "lavfi", "-i",
                     "testsrc=size=160x90:rate=10:duration=1",
                     "-f", "lavfi", "-i",
                     "sine=frequency=440:duration=1",
                     "-shortest", "-c:v", "libx264",
                     "-pix_fmt", "yuv420p", "-c:a", "aac",
                     str(video)])
        dep, result, entry, stored = self.import_media(
            video, "video")  # 41
        self.assertEqual(result["kind"], "video")
        probe = self.probe(stored)
        kinds = {s["codec_type"] for s in probe["streams"]}
        self.assertEqual(kinds, {"video", "audio"})
        self.assertGreater(float(probe["format"]["duration"]), 0.5)

        audio = src / "voix.wav"
        self.ffmpeg(["-f", "lavfi", "-i",
                     "sine=frequency=880:duration=1",
                     "-c:a", "pcm_s16le", str(audio)])
        dep, result, entry, stored = self.import_media(
            audio, "audio")  # 44
        self.assertEqual(result["kind"], "audio")
        probe = self.probe(stored)
        self.assertEqual([s["codec_type"]
                          for s in probe["streams"]], ["audio"])
        self.assertGreater(float(probe["format"]["duration"]), 0.5)

        gif = src / "anim.gif"
        self.ffmpeg(["-f", "lavfi", "-i",
                     "testsrc=size=80x60:rate=10:duration=1",
                     str(gif)])
        dep, result, entry, stored = self.import_media(
            gif, "image")  # 45
        self.assertEqual(result["format"], "gif")
        self.assertTrue((entry.get("probe") or {}).get("animated"),
                        entry)
        probe = self.probe(stored)
        self.assertGreaterEqual(
            int(probe["streams"][0]["nb_read_frames"]), 5)

        webp = src / "anim.webp"
        self.ffmpeg(["-f", "lavfi", "-i",
                     "testsrc=size=80x60:rate=10:duration=1",
                     "-c:v", "libwebp_anim", "-loop", "0",
                     str(webp)])
        dep, result, entry, stored = self.import_media(
            webp, "image")  # 46 animations
        self.assertEqual(result["format"], "webp")
        self.assertTrue((entry.get("probe") or {}).get("animated"),
                        entry)
        probe = self.probe(stored)
        self.assertGreaterEqual(
            int(probe["streams"][0]["nb_read_frames"]), 5)

    # -- 1311/1312/1313/1314 intégrations locales ---------------------
    def _seed_task_and_asset(self):
        self.write("yourcut.comment_create", {
            "author_id": "mahmoudi", "kind": "task",
            "text": "Livrer le montage", "status": "a_faire",
            "fields": {"assignee": "mahmoudi"}})
        src = Path(self.tmp.name) / "seed.png"
        self.ffmpeg(["-f", "lavfi", "-i",
                     "color=c=blue:size=64x64", "-frames:v", "1",
                     str(src)])
        dep, result, entry, stored = self.import_media(src, "image")
        return entry

    def test_1311_project_mgmt_sync_et_package(self):
        self._seed_task_and_asset()
        synced = self.write("yourcut.media_organize", {
            "action": "project_mgmt_sync",
            "project_mgmt_id": "gestion-locale"})
        self.assertGreaterEqual(synced["exported_tasks"], 1)
        directory = (self.root / ".yourcut-project-mgmt"
                     / "gestion-locale")
        tasks = json.loads((directory / "tasks.json").read_text())
        self.assertIn("Livrer le montage",
                      [t["title"] for t in tasks["tasks"]])
        self.assertIn("Livrer le montage",
                      (directory / "tasks.csv").read_text())
        # Tâche créée côté outil de gestion (statut anglais) +
        # édition de la tâche existante, puis réimport.
        tasks["tasks"].append({
            "id": "task_externe_1", "title": "Valider la miniature",
            "status": "in_progress", "assignee": "mahmoudi",
            "updated_at": 9999999999})
        for task in tasks["tasks"]:
            if task["title"] == "Livrer le montage":
                task["status"] = "done"
                task["updated_at"] = 9999999999
        (directory / "tasks.json").write_text(json.dumps(tasks))
        synced = self.write("yourcut.media_organize", {
            "action": "project_mgmt_sync",
            "project_mgmt_id": "gestion-locale"})
        self.assertIn("task_externe_1", synced["imported"])
        board = self.call("yourcut.comment_list", {
            "project_id": self.project_id, "kind": "task"})
        by_text = {c["text"]: c for c in board["comments"]}
        self.assertEqual(by_text["Valider la miniature"]["status"],
                         "en_cours")
        self.assertEqual(by_text["Livrer le montage"]["status"],
                         "termine")
        package = self.write("yourcut.export_interchange", {
            "format": "project_mgmt"})
        manifest = (self.bundle / "exports" / package["package_id"]
                    / "manifest.json")
        self.assertEqual(json.loads(manifest.read_text())[
            "project_id"], self.project_id)
        self.assertTrue((manifest.parent / "tasks.csv").is_file())

    def test_1311_tasks_csv_symlink_sentinelle_intacte(self):
        # Confinement : tasks.csv symlinké hors root ne doit
        # jamais écraser le fichier externe (sentinelle).
        self.write("yourcut.comment_create", {
            "author_id": "mahmoudi", "kind": "task",
            "text": "Tâche confinement", "status": "a_faire",
            "fields": {"assignee": "mahmoudi"}})
        directory = (self.root / ".yourcut-project-mgmt"
                     / "gestion-symlink")
        directory.mkdir(parents=True)
        sentinel = Path(self.tmp.name) / "sentinelle-hors-root.txt"
        sentinel.write_text("SENTINELLE-INTACTE\n",
                            encoding="utf-8")
        (directory / "tasks.csv").symlink_to(sentinel)
        synced = self.write("yourcut.media_organize", {
            "action": "project_mgmt_sync",
            "project_mgmt_id": "gestion-symlink"})
        self.assertGreaterEqual(synced["exported_tasks"], 1)
        self.assertEqual(sentinel.read_text(encoding="utf-8"),
                         "SENTINELLE-INTACTE\n")
        self.assertFalse((directory / "tasks.csv").is_symlink())
        self.assertIn("Tâche confinement",
                      (directory / "tasks.csv").read_text(
                          encoding="utf-8"))
        tasks = json.loads((directory / "tasks.json").read_text(
            encoding="utf-8"))
        self.assertIn("Tâche confinement",
                      [t["title"] for t in tasks["tasks"]])

    def test_syncs_manifeste_symlink_refuse_avant_approbation(self):
        # Lecture confinée : manifeste symlinké hors root refusé
        # (erreur typée) pour les 4 syncs, avant approbation.
        cases = [
            ("dam_sync", "dam_id", "dam-symlink",
             ".yourcut-dam", "dam-manifest.json"),
            ("production_sync", "production_id", "prod-symlink",
             ".yourcut-production-sync", "production.json"),
            ("project_mgmt_sync", "project_mgmt_id",
             "gestion-manifeste-symlink",
             ".yourcut-project-mgmt", "tasks.json"),
            ("collab_sync", "collab_id", "collab-symlink",
             ".yourcut-collab", "collab.json"),
        ]
        for action, key, sync_id, dirname, filename in cases:
            with self.subTest(action=action):
                directory = self.root / dirname / sync_id
                directory.mkdir(parents=True)
                sentinel = (Path(self.tmp.name)
                            / f"sentinelle-{action}.json")
                sentinel.write_text('{"sentinelle": true}\n',
                                    encoding="utf-8")
                (directory / filename).symlink_to(sentinel)
                refused = self.call("yourcut.media_organize", {
                    "project_id": self.project_id,
                    "expected_revision": self.revision(),
                    "idempotency_key": f"lot19-symlink-{action}",
                    "action": action, key: sync_id})
                self.assertIn("error", refused, refused)
                self.assertEqual(refused["error"]["code"],
                                 "invalid_argument", refused)
                self.assertEqual(
                    sentinel.read_text(encoding="utf-8"),
                    '{"sentinelle": true}\n')

    def test_1312_collab_sync_membres_commentaires(self):
        self.write("yourcut.collab_member_update", {
            "member_id": "mahmoudi", "action": "upsert",
            "role": "admin"})
        synced = self.write("yourcut.media_organize", {
            "action": "collab_sync", "collab_id": "equipe-locale"})
        self.assertGreaterEqual(synced["exported_members"], 1)
        path = (self.root / ".yourcut-collab" / "equipe-locale"
                / "collab.json")
        data = json.loads(path.read_text())
        self.assertEqual(data["members"]["mahmoudi"]["role"],
                         "admin")
        # Membre + commentaire créés côté outil de collaboration.
        data["members"]["invite_1"] = {
            "member_id": "invite_1", "role": "editor",
            "display_name": "Invité"}
        data["comments"].append({
            "comment_id": "comment_externe_1", "kind": "comment",
            "text": "Retour externe", "author_id": "invite_1",
            "status": None, "resolved": False,
            "created_at": 9999999999, "updated_at": 9999999999})
        path.write_text(json.dumps(data))
        synced = self.write("yourcut.media_organize", {
            "action": "collab_sync", "collab_id": "equipe-locale"})
        self.assertIn("invite_1", synced["imported_members"])
        self.assertIn("comment_externe_1",
                      synced["imported_comments"])
        members = self.call("yourcut.collab_member_list", {
            "project_id": self.project_id})
        roles = {m["member_id"]: m["role"]
                 for m in members["members"]}
        self.assertEqual(roles.get("invite_1"), "editor")
        check = self.call("yourcut.collab_permission_check", {
            "project_id": self.project_id, "member_id": "invite_1",
            "permission": "edit"})
        self.assertTrue(check.get("allowed"), check)
        comments = self.call("yourcut.comment_list", {
            "project_id": self.project_id})
        self.assertIn("Retour externe",
                      [c["text"] for c in comments["comments"]])

    def test_1313_dam_sync_et_1314_production_sync(self):
        entry = self._seed_task_and_asset()
        self.write("yourcut.media_organize", {
            "action": "dam_sync", "dam_id": "dam-local"})
        manifest_path = (self.root / ".yourcut-dam" / "dam-local"
                         / "dam-manifest.json")
        manifest = json.loads(manifest_path.read_text())
        self.assertIn(entry["id"], manifest["assets"])
        manifest["assets"][entry["id"]]["organization"] = {
            "folder": "Depuis DAM lot19", "collections": [],
            "tags": ["dam"], "favorite": False, "note": "",
            "rating": 5, "custom_order": None}
        manifest_path.write_text(json.dumps(manifest))
        synced = self.write("yourcut.media_organize", {
            "action": "dam_sync", "dam_id": "dam-local"})
        self.assertIn(entry["id"], synced["metadata_imported"])
        asset = next(a for a in self.doc()["assets"]
                     if a["id"] == entry["id"])
        self.assertEqual(asset["organization"]["folder"],
                         "Depuis DAM lot19")
        package = self.write("yourcut.export_interchange", {
            "format": "dam"})
        self.assertTrue((self.bundle / "exports"
                         / package["package_id"]
                         / "manifest.json").is_file())

        self.write("yourcut.media_organize", {
            "action": "production_sync",
            "production_id": "prod-locale"})
        sync_path = (self.root / ".yourcut-production-sync"
                     / "prod-locale" / "production.json")
        remote = json.loads(sync_path.read_text())
        remote["entries"].append({
            "comment_id": "task_prod_externe", "kind": "task",
            "text": "Tâche production importée",
            "author_id": "sync", "fields": {"assignee": "mahmoudi"},
            "status": "a_faire", "resolved": False,
            "created_at": 9999999999, "updated_at": 9999999999})
        sync_path.write_text(json.dumps(remote))
        synced = self.write("yourcut.media_organize", {
            "action": "production_sync",
            "production_id": "prod-locale"})
        self.assertIn("task_prod_externe", synced["imported"])
        board = self.call("yourcut.comment_list", {
            "project_id": self.project_id, "kind": "task"})
        self.assertIn("Tâche production importée",
                      [c["text"] for c in board["comments"]])
        package = self.write("yourcut.export_interchange", {
            "format": "production"})
        self.assertTrue((self.bundle / "exports"
                         / package["package_id"]
                         / "manifest.json").is_file())

    # -- 1321/1322 Lottie local ----------------------------------------
    def test_1321_1322_lottie_local_json_et_dotlottie(self):
        src = Path(self.tmp.name) / "anim.json"
        src.write_text(json.dumps(LOTTIE), encoding="utf-8")
        dep = deposit(self.root, self.project_id, src, kind="lottie")
        imported = self.write("yourcut.lottie_import", {
            "asset_id": dep["asset_id"], "sha256": dep["sha256"],
            "local": True})
        self.assertEqual(imported["metadata"]["layers"], 2)
        self.assertEqual(imported["metadata"]["duration_s"], 2.0)
        self.assertEqual(imported["metadata"]["width"], 320)
        entry = next(a for a in self.doc()["assets"]
                     if a["id"] == imported["bundle_asset_id"])
        self.assertEqual(entry["kind"], "animation")
        stored = self.bundle / entry["paths"][0]
        self.assertEqual(
            hashlib.sha256(stored.read_bytes()).hexdigest(),
            dep["sha256"])

        exported = self.write("yourcut.lottie_export", {
            "format": "json", "local": True,
            "bundle_asset_id": imported["bundle_asset_id"]})
        out = (self.bundle / "exports"
               / f"{exported['export_id']}.json")
        self.assertEqual(hashlib.sha256(
            out.read_bytes()).hexdigest(), exported["sha256"])
        reparsed = json.loads(out.read_text())
        self.assertEqual(len(reparsed["layers"]), 2)
        self.assertEqual(reparsed["nm"], "lot19")
        self.assertEqual(exported["metadata"]["layers"], 2)

        exported = self.write("yourcut.lottie_export", {
            "format": "lottie", "local": True,
            "bundle_asset_id": imported["bundle_asset_id"]})
        out = (self.bundle / "exports"
               / f"{exported['export_id']}.lottie")
        self.assertEqual(hashlib.sha256(
            out.read_bytes()).hexdigest(), exported["sha256"])
        with zipfile.ZipFile(out) as archive:
            names = archive.namelist()
            self.assertIn("manifest.json", names)
            anims = [n for n in names
                     if n.startswith("animations/")
                     and n.endswith(".json")]
            self.assertEqual(len(anims), 1)
            inner = json.loads(archive.read(anims[0]))
        self.assertEqual(len(inner["layers"]), 2)
        self.assertEqual(exported["metadata"]["duration_s"], 2.0)

        # Import .lottie (dotLottie) local aussi (1321).
        src2 = Path(self.tmp.name) / "anim.lottie"
        src2.write_bytes(dotlottie_bytes())
        dep2 = deposit(self.root, self.project_id, src2,
                       kind="lottie")
        imported2 = self.write("yourcut.lottie_import", {
            "asset_id": dep2["asset_id"], "sha256": dep2["sha256"],
            "local": True})
        self.assertEqual(imported2["format"], "dotlottie")
        self.assertEqual(imported2["metadata"]["layers"], 2)
        # Refus typé : export local d'un asset inconnu, avant
        # approbation (pas de approval_required).
        refused = self.call("yourcut.lottie_export", {
            "project_id": self.project_id,
            "expected_revision": self.revision(),
            "idempotency_key": "lot19-refus",
            "format": "json", "local": True,
            "bundle_asset_id": "asset_inconnu"})
        self.assertIn("error", refused)
        self.assertNotEqual(refused["error"]["code"],
                            "approval_required")


if __name__ == "__main__":
    unittest.main()
