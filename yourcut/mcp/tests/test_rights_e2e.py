"""Bout en bout §2 : import avec preuve -> bundle -> crédits/preuve.

Dépôt (CLI locale) avec source/URL/auteur/licence/crédit/date,
enregistrement dans le bundle, relecture du document, génération du
bloc crédits de description et export de preuve Content ID. Le
réimport du même contenu avec une preuve corrigée met à jour le
registre ET le bundle (aucune preuve périmée).
"""
import base64
import contextlib
import hashlib
import io
import json
import pathlib
import tempfile
import unittest

from yourcut.cli.main import main as cli_main
from yourcut.core.bundle import validate_document
from yourcut.mcp.asset_import import (
    AssetImportError, deposit, execute_import, project_credits,
    project_proof, validate_import)

# PNG 1×1 réellement décodable (l'ancienne fixture avait un IDAT
# corrompu — CRC/zlib faux — que le gate L14 refuse à juste titre).
PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR4nGNg"
    "AAIAAAUAAXpeqz8AAAAASUVORK5CYII=")
RIGHTS = {
    "source": "Uppbeat",
    "source_url": "https://uppbeat.io/track/exemple/titre",
    "author": "Artiste Exemple",
    "licence": "Uppbeat Free License",
    "credit": "Music from Uppbeat: https://uppbeat.io/t/exemple/titre",
    "attribution_required": True,
    "retrieved_at": "2026-12-22",
}


class RightsE2ETest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "root"
        self.bundle = self.root / "demo.yourcut"
        self.bundle.mkdir(parents=True)
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Démo droits",
            "revision": 3, "settings": {"width": 1080, "height": 1920},
            "documents": [], "assets": [], "timelines": [],
            "effects": [], "captions": [],
            "history": {"head": None, "operations": []},
        }
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        self.source = pathlib.Path(self.tmp.name) / "titre.png"
        self.source.write_bytes(PNG_1PX)
        self.sha = hashlib.sha256(PNG_1PX).hexdigest()

    def import_with_rights(self, rights):
        deposited = deposit(self.root, "yc_demo", self.source,
                            kind="image", rights=rights)
        clean = validate_import(self.root, {
            "project_id": "yc_demo", "expected_revision": 3,
            "asset_id": deposited["asset_id"], "kind": "image",
            "sha256": deposited["sha256"]})
        return deposited, execute_import(self.root, clean)

    def test_import_vers_credits_et_preuve(self):
        deposited, result = self.import_with_rights(RIGHTS)
        self.assertEqual(deposited["rights"]["author"],
                         "Artiste Exemple")
        self.assertEqual(result["rights"]["licence"],
                         "Uppbeat Free License")
        # Persistance bundle : preuve complète + hash + date d'import.
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        entry = doc["assets"][0]
        self.assertEqual(entry["rights"]["source_url"],
                         RIGHTS["source_url"])
        self.assertEqual(entry["rights"]["credit"], RIGHTS["credit"])
        self.assertEqual(entry["rights"]["retrieved_at"], "2026-12-22")
        self.assertEqual(entry["rights"]["sha256"], self.sha)
        self.assertTrue(entry["rights"]["imported_at"])
        # Preuve valide selon le schéma bundle (le doc minimal de test
        # peut échouer sur d'autres champs, jamais sur .rights).
        try:
            validate_document(doc)
        except Exception as exc:  # noqa: BLE001 - liste d'issues lue
            self.assertNotIn(".rights", str(exc))
        # Bloc crédits de description : crédit exact, rien d'autre.
        credits = project_credits(self.root, "yc_demo")
        self.assertEqual(credits["credits_block"],
                         "Crédits / Credits:\n" + RIGHTS["credit"])
        # Export preuve Content ID : tout y est, hash compris.
        proof = project_proof(self.root, "yc_demo")
        asset = proof["assets"][0]
        self.assertTrue(asset["proof_complete"], asset)
        self.assertEqual(asset["sha256"], self.sha)
        for needle in (RIGHTS["source_url"], RIGHTS["author"],
                       RIGHTS["licence"], RIGHTS["credit"], self.sha):
            self.assertIn(needle, proof["markdown"])

    def test_reimport_preuve_corrigee_met_a_jour_bundle(self):
        self.import_with_rights(RIGHTS)
        corrected = {**RIGHTS, "author": "Vrai Auteur",
                     "credit": "Music: Vrai Auteur (Uppbeat)"}
        _dep, result = self.import_with_rights(corrected)
        self.assertTrue(result["already_imported"])
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        self.assertEqual(len(doc["assets"]), 1)
        self.assertEqual(doc["assets"][0]["rights"]["author"],
                         "Vrai Auteur")
        self.assertIn("Vrai Auteur",
                      project_credits(self.root, "yc_demo")
                      ["credits_block"])

    def test_preuve_invalide_refusee_avant_depot(self):
        with self.assertRaises(AssetImportError) as ctx:
            deposit(self.root, "yc_demo", self.source, kind="image",
                    rights={**RIGHTS, "source_url": "http://x.example/a"})
        self.assertEqual(ctx.exception.code, "rights_invalid")
        with self.assertRaises(AssetImportError):
            deposit(self.root, "yc_demo", self.source, kind="image",
                    rights={k: v for k, v in RIGHTS.items()
                            if k != "credit"})

    def test_cli_deposit_credits_proof(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli_main([
                "--root", str(self.root), "--json", "import", "deposit",
                str(self.source), "--project-id", "yc_demo",
                "--kind", "image", "--source", "Uppbeat",
                "--source-url", RIGHTS["source_url"],
                "--author", RIGHTS["author"],
                "--licence", RIGHTS["licence"],
                "--credit", RIGHTS["credit"],
                "--attribution-required",
                "--retrieved-at", "2026-12-22"])
        self.assertEqual(code, 0, out.getvalue())
        deposited = json.loads(out.getvalue())
        clean = validate_import(self.root, {
            "project_id": "yc_demo", "expected_revision": 3,
            "asset_id": deposited["asset_id"], "kind": "image",
            "sha256": deposited["sha256"]})
        execute_import(self.root, clean)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli_main(["--root", str(self.root), "import",
                             "credits", "--project-id", "yc_demo"])
        self.assertEqual(code, 0)
        self.assertIn(RIGHTS["credit"], out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli_main(["--root", str(self.root), "import",
                             "proof", "--project-id", "yc_demo"])
        self.assertEqual(code, 0)
        self.assertIn(self.sha, out.getvalue())
        self.assertIn(RIGHTS["source_url"], out.getvalue())


if __name__ == "__main__":
    unittest.main()
