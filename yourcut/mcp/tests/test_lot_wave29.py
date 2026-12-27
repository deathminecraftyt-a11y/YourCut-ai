"""Lot 29 vague max50 (2026-12-27) — projet/import, aucun nouvel outil.

IDs a_creer 23/24 (layouts compact/professionnel via mode_set),
28 (profils d'utilisation via mode_set/mode_list), 32 (sauvegarde
externe via project_snapshot destination=external), 34 (verrou
projet persistant via collab_lock_* + porte serveur), 37 (notes de
production via comment_* kind=production_note), 39 (modèles de
séquences via template_*), 42 (import multiple via asset_import
assets), 51 (Illustrator .ai rasterisé), 61 (polices kind=police),
70 (URL sans réseau : dépôt confiné + preuve rights, refus
anti-SSRF), 71 (glisser-déposer origin=drag_drop confiné classé).

Preuves par appels MCP réels (McpServer.handle) + approbation
signée locale, persistance relue, fichiers vérifiés par hash.
Limites honnêtes : pas de fetch URL (refus/dépôt confiné), pas de
geste UI drag-drop (chaîne dépôt confiné -> classification ->
import prouvée), sauvegarde externe seulement vers la racine
configurée par l'hôte, Illustrator page 1 rasterisée bornée.
"""
import base64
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
from yourcut.mcp.asset_import import AssetImportError, deposit
from yourcut.mcp.server import McpServer

PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR4nGNg"
    "AAIAAAUAAXpeqz8AAAAASUVORK5CYII=")
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]


def make_illustrator_pdf() -> bytes:
    """PDF Illustrator minimal réel (page dessinée, xref correct)."""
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


class LotWave29Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-wave29-")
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
            "name": "Lot 29", "expected_revision": 0})
        self.project_id = created["project_id"]
        self.revision = self.call(
            "yourcut.project_get",
            {"project_id": self.project_id})["revision"]
        self.bundle = next(
            p for p in self.root.iterdir()
            if (p / "yourcut.json").is_file())

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def write(self, name, args, project=False):
        self.n += 1
        args = {"idempotency_key": f"wave29-{self.n}", **args}
        if project:
            args = {"project_id": self.project_id,
                    "expected_revision": self.revision, **args}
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

    def doc(self):
        return json.loads(
            (self.bundle / "yourcut.json").read_text(
                encoding="utf-8"))

    def test_aucun_nouvel_outil(self):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                             "method": "tools/list", "params": {}})
        names = [t["name"] for t in r["result"]["tools"]]
        self.assertEqual(len(names), 167)  # lot 18 inclus, lot 29 +0
        self.assertEqual(len(names), len(set(names)))

    def test_23_24_layouts_et_28_profils(self):
        compact = self.write("yourcut.mode_set",
                             {"mode": "montage",
                              "layout": "compact"})
        self.assertEqual(compact["layout"], "compact")
        self.assertEqual(compact["layout_detail"]["panels"],
                         ["preview", "timeline"])
        pro = self.write("yourcut.mode_set", {
            "layout": "professional", "profile_id": "studio",
            "profile_name": "Studio pro"})
        self.assertEqual(pro["layout"], "professional")
        self.assertIn("scopes", pro["layout_detail"]["panels"])
        self.assertEqual(pro["active_profile"], "studio")
        # Profil compact créé puis réactivé seul (mode+layout relus).
        self.write("yourcut.mode_set", {
            "mode": "capcut", "layout": "compact",
            "profile_id": "mobile", "profile_name": "Mobile"})
        back = self.write("yourcut.mode_set",
                          {"profile_id": "studio"})
        self.assertEqual(
            (back["active_mode"], back["layout"]),
            ("montage", "professional"))
        listed = self.call("yourcut.mode_list", {})
        self.assertEqual(
            {p["id"] for p in listed["profiles"]},
            {"studio", "mobile"})
        self.assertEqual(listed["active_profile"], "studio")
        # Persistance relue dans le magasin unifié.
        project = self.call("yourcut.project_unified_get",
                            {})["project"]
        self.assertEqual(project["layout"], "professional")
        self.assertEqual(len(project["profiles"]), 2)
        # Refus avant approbation : profil inconnu, rien à faire.
        bad = self.call("yourcut.mode_set", {
            "profile_id": "inconnu", "idempotency_key": "w29-bad1"})
        self.assertEqual(bad["error"]["code"], "profile_not_found")
        bad = self.call("yourcut.mode_set",
                        {"idempotency_key": "w29-bad2"})
        self.assertEqual(bad["error"]["code"], "invalid_argument")

    def test_39_modeles_de_sequences(self):
        seqs = self.call("yourcut.template_unified_list",
                         {"kind": "sequence"})
        self.assertEqual(seqs["total"], 3)
        self.assertTrue(all(t["kind"] == "sequence"
                            for t in seqs["templates"]))
        draft = self.call("yourcut.template_apply", {
            "template_id": "seq-intro-plan-outro"})
        self.assertFalse(draft["saved"])
        self.assertEqual(len(draft["draft"]["clips"]), 3)
        self.assertEqual(draft["draft"]["duration"], 14)
        before = len(self.call(
            "yourcut.project_unified_get", {})["project"]["clips"])
        done = self.write("yourcut.template_montage_create", {
            "template_id": "seq-intro-plan-outro"})
        self.assertEqual(len(done["clips"]), 3)
        starts = [c["start"] for c in done["clips"]]
        self.assertEqual(starts, sorted(starts))
        self.assertEqual(
            [c["title"] for c in done["clips"]],
            ["Intro", "Plan principal", "Outro"])
        project = self.call("yourcut.project_unified_get",
                            {})["project"]
        self.assertEqual(len(project["clips"]), before + 3)
        self.assertEqual(project["activeMode"], "montage")

    def test_37_notes_de_production(self):
        note = self.write("yourcut.comment_create", {
            "author_id": "mahmoudi", "kind": "production_note",
            "category": "livraison", "priority": "haute",
            "text": "Exporter en 9:16 avant vendredi"},
            project=True)
        self.assertEqual(note["kind"], "production_note")
        self.write("yourcut.comment_create", {
            "author_id": "mahmoudi", "text": "Commentaire simple"},
            project=True)
        notes = self.call("yourcut.comment_list", {
            "project_id": self.project_id,
            "kind": "production_note"})
        self.assertEqual(notes["total"], 1)
        self.assertEqual(notes["comments"][0]["category"],
                         "livraison")
        self.assertEqual(notes["comments"][0]["priority"], "haute")
        # Persistance magasin collab relue.
        store = json.loads(
            (self.root / ".yourcut-collab.json").read_text())
        kinds = [c["kind"] for c in
                 store["projects"][self.project_id]["comments"]]
        self.assertEqual(kinds, ["production_note", "comment"])

    def test_34_verrou_projet_persistant(self):
        lock = self.write("yourcut.collab_lock_acquire", {
            "holder_id": "mahmoudi", "scope": "project",
            "persistent": True, "reason": "montage final"},
            project=True)
        self.assertTrue(lock["persistent"])
        self.assertIsNone(lock["expires_at"])
        # Écriture par un autre : refusée avant approbation.
        blocked = self.call("yourcut.comment_create", {
            "project_id": self.project_id,
            "expected_revision": self.revision,
            "idempotency_key": "w29-locked",
            "author_id": "autre", "text": "Je modifie"})
        self.assertEqual(blocked["error"]["code"], "project_locked")
        # Lecture toujours possible, état du verrou relu.
        members = self.call("yourcut.collab_member_list",
                            {"project_id": self.project_id})
        self.assertEqual(
            members["locks"]["project"]["holder_id"], "mahmoudi")
        # Le détenteur peut écrire (author_id = détenteur).
        self.write("yourcut.comment_create", {
            "author_id": "mahmoudi", "text": "Note du détenteur"},
            project=True)
        # Libération par un autre : refusée à l'exécution approuvée.
        args = {"project_id": self.project_id,
                "expected_revision": self.revision,
                "idempotency_key": "w29-unlock-bad",
                "holder_id": "autre"}
        first = self.call("yourcut.collab_lock_release", args)
        req = first["error"]["approval_request_id"]
        loop = ApprovalInbox(self.root)
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        refused = self.call("yourcut.collab_lock_release",
                            {**args, "approval_request_id": req})
        self.assertEqual(refused["error"]["code"], "lock_held")
        released = self.write("yourcut.collab_lock_release",
                              {"holder_id": "mahmoudi"},
                              project=True)
        self.assertTrue(released["released"])
        self.write("yourcut.comment_create", {
            "author_id": "autre", "text": "Après libération"},
            project=True)

    def test_32_sauvegarde_externe(self):
        # Non configurée : refus typé avant approbation.
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("YOURCUT_EXTERNAL_BACKUP_ROOT", None)
            refused = self.call("yourcut.project_snapshot", {
                "project_id": self.project_id,
                "expected_revision": self.revision,
                "idempotency_key": "w29-ext0", "label": "avant",
                "destination": "external",
                "destination_id": "disque-usb"})
        self.assertEqual(refused["error"]["code"],
                         "destination_not_configured")
        external = Path(self.tmp.name) / "external"
        external.mkdir()
        with mock.patch.dict(
                os.environ,
                {"YOURCUT_EXTERNAL_BACKUP_ROOT": str(external)}):
            done = self.write("yourcut.project_snapshot", {
                "label": "avant", "destination": "external",
                "destination_id": "disque-usb"}, project=True)
        self.assertTrue(done["verified"])
        self.assertFalse(done["replayed"])
        backup = external / "disque-usb" / done["backup_id"]
        manifest = json.loads(
            (backup / "backup-manifest.json").read_text())
        self.assertEqual(manifest["manifest_sha256"],
                         done["manifest_sha256"])
        self.assertIn("yourcut.json", manifest["files"])
        for rel, meta in manifest["files"].items():
            data = (backup / rel).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(),
                             meta["sha256"], rel)
        self.assertEqual(
            json.loads((backup / "yourcut.json").read_text())
            ["project_id"], self.project_id)
        # Rejeu même manifeste : pas d'écrasement ni doublon.
        with mock.patch.dict(
                os.environ,
                {"YOURCUT_EXTERNAL_BACKUP_ROOT": str(external)}):
            again = self.write("yourcut.project_snapshot", {
                "label": "avant", "destination": "external",
                "destination_id": "disque-usb"}, project=True)
        self.assertTrue(again["replayed"])
        self.assertEqual(again["backup_id"], done["backup_id"])

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg requis")
    def test_42_import_multiple_et_71_glisser_deposer(self):
        deposited = []
        for i, color in enumerate(("red", "blue")):
            src = Path(self.tmp.name) / f"rush{i}.mp4"
            subprocess.run(
                ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v",
                 "error", "-f", "lavfi", "-i",
                 f"color=c={color}:size=160x90:rate=10:duration=0.5",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", str(src)],
                check=True, timeout=120)
            deposited.append(deposit(self.root, self.project_id,
                                     src, kind="video"))
        items = [{"asset_id": d["asset_id"], "kind": d["kind"],
                  "sha256": d["sha256"]} for d in deposited]
        # Lot avec un hash faux : tout-ou-rien, rien d'importé.
        bad_items = [dict(items[0]),
                     {**items[1], "sha256": "0" * 64}]
        refused = self.call("yourcut.asset_import", {
            "project_id": self.project_id,
            "expected_revision": self.revision,
            "idempotency_key": "w29-batch-bad",
            "assets": bad_items, "origin": "drag_drop"})
        self.assertEqual(refused["error"]["code"],
                         "asset_hash_mismatch")
        self.assertEqual(self.doc()["assets"], [])
        # Glisser-déposer confiné : lot classé et importé en entier.
        done = self.write("yourcut.asset_import", {
            "assets": items, "origin": "drag_drop"}, project=True)
        self.assertEqual(done["total"], 2)
        self.assertEqual(done["origin"], "drag_drop")
        doc = self.doc()
        self.assertEqual(len(doc["assets"]), 2)
        for entry in doc["assets"]:
            self.assertEqual(entry["kind"], "video")
            self.assertEqual(entry["probe"]["origin"], "drag_drop")
            media = self.bundle / entry["paths"][0]
            self.assertEqual(
                hashlib.sha256(media.read_bytes()).hexdigest(),
                entry["sha256"])

    @unittest.skipUnless(shutil.which("pdftoppm"),
                         "pdftoppm requis")
    def test_51_illustrator_rasterise(self):
        src = Path(self.tmp.name) / "logo.ai"
        src.write_bytes(make_illustrator_pdf())
        deposited = deposit(self.root, self.project_id, src,
                            kind="image")
        self.assertEqual(deposited["format"], "illustrator")
        self.assertEqual(deposited["illustrator"]["pages"], 1)
        done = self.write("yourcut.asset_import", {
            "asset_id": deposited["asset_id"], "kind": "image",
            "sha256": deposited["sha256"]}, project=True)
        self.assertEqual(done["format"], "illustrator")
        self.assertGreater(done["illustrator"]["raster_width"], 0)
        entry = self.doc()["assets"][0]
        raster = self.bundle / entry["paths"][0]
        original = self.bundle / entry["paths"][1]
        self.assertTrue(raster.read_bytes().startswith(
            b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(
            hashlib.sha256(raster.read_bytes()).hexdigest(),
            done["illustrator"]["raster_sha256"])
        self.assertEqual(original.read_bytes(),
                         make_illustrator_pdf())
        # EPS/PostScript et PDF générique : refusés au dépôt.
        eps = Path(self.tmp.name) / "vieux.ai"
        eps.write_bytes(b"%!PS-Adobe-3.0\n%%Creator: Illustrator\n")
        with self.assertRaises(AssetImportError):
            deposit(self.root, self.project_id, eps, kind="image")
        plain = Path(self.tmp.name) / "doc.pdf"
        plain.write_bytes(b"%PDF-1.6\nplain\n%%EOF\n")
        with self.assertRaises(AssetImportError):
            deposit(self.root, self.project_id, plain, kind="image")

    def test_61_police_licence_declaree(self):
        font = next((p for p in FONT_CANDIDATES
                     if Path(p).is_file()), None)
        if font is None:
            self.skipTest("aucune police système de fixture")
        src = Path(self.tmp.name) / "police.ttf"
        src.write_bytes(Path(font).read_bytes())
        deposited = deposit(self.root, self.project_id, src,
                            kind="police")
        self.assertEqual(deposited["kind"], "police")
        self.assertEqual(deposited["format"], "ttf")
        self.assertTrue(deposited["font"]["family"])
        # Sans licence déclarée : refus avant approbation.
        refused = self.call("yourcut.asset_import", {
            "project_id": self.project_id,
            "expected_revision": self.revision,
            "idempotency_key": "w29-font-nolic",
            "asset_id": deposited["asset_id"], "kind": "police",
            "sha256": deposited["sha256"]})
        self.assertEqual(refused["error"]["code"],
                         "licence_required")
        done = self.write("yourcut.asset_import", {
            "asset_id": deposited["asset_id"], "kind": "police",
            "sha256": deposited["sha256"],
            "font_licence": "OFL-1.1 déclarée par l'utilisateur"},
            project=True)
        self.assertEqual(done["kind"], "police")
        self.assertTrue(done["font"]["font_family"])
        entry = self.doc()["assets"][0]
        self.assertEqual(entry["kind"], "police")
        self.assertIn("OFL-1.1", entry["probe"]["font_licence"])
        media = self.bundle / entry["paths"][0]
        self.assertEqual(
            hashlib.sha256(media.read_bytes()).hexdigest(),
            deposited["sha256"])

    def test_70_url_sans_reseau_depot_confine(self):
        src = Path(self.tmp.name) / "photo.png"
        src.write_bytes(PNG_1PX)
        rights = {
            "source": "Exemple libre",
            "source_url": "https://example.org/photo.png",
            "author": "Auteur test", "licence": "CC0",
            "retrieved_at": "2026-12-27"}
        deposited = deposit(self.root, self.project_id, src,
                            kind="image", rights=rights)
        base = {"project_id": self.project_id,
                "expected_revision": self.revision,
                "asset_id": deposited["asset_id"], "kind": "image",
                "sha256": deposited["sha256"]}
        # Anti-SSRF / schémas refusés, aucun réseau contacté.
        for i, url in enumerate((
                "https://127.0.0.1/photo.png",
                "https://192.168.1.10/photo.png",
                "https://localhost/photo.png",
                "file:///etc/passwd",
                "http://example.org/photo.png")):
            refused = self.call("yourcut.asset_import", {
                **base, "idempotency_key": f"w29-url-bad{i}",
                "source_url": url})
            self.assertEqual(refused["error"]["code"], "url_refused",
                             url)
        # Provenance divergente : refus, pas de fetch de secours.
        refused = self.call("yourcut.asset_import", {
            **base, "idempotency_key": "w29-url-mismatch",
            "source_url": "https://example.org/autre.png"})
        self.assertEqual(refused["error"]["code"],
                         "url_provenance_mismatch")
        self.assertEqual(self.doc()["assets"], [])
        # URL exacte + dépôt confiné : import, réseau jamais touché.
        done = self.write("yourcut.asset_import", {
            "asset_id": deposited["asset_id"], "kind": "image",
            "sha256": deposited["sha256"],
            "source_url": "https://example.org/photo.png"},
            project=True)
        self.assertEqual(done["origin"], "url")
        self.assertFalse(done["network_fetched"])
        entry = self.doc()["assets"][0]
        self.assertEqual(entry["probe"]["source_url"],
                         "https://example.org/photo.png")
        self.assertEqual(entry["rights"]["source_url"],
                         "https://example.org/photo.png")


if __name__ == "__main__":
    unittest.main()
