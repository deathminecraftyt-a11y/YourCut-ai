"""Wave6 B3+B4 (2026-12-28) — durcissement access 1076/1077 + 1071.

B3 : ``now_epoch`` fourni par l'appelant MCP pouvait faire paraître
actif un lien de partage expiré (horloge client). L'horloge serveur
seule décide ; ``now_epoch`` est refusé côté MCP (l'injection de
temps reste interne aux tests, via ``extra_tools._now`` patché,
jamais exposée).

B4 : la garde anti-secret était contournable par découpage/préfixe
(``sk - …``, chunks pointés/espacés, pleine largeur, zéro-largeur,
préfixes variantes, référence ``vault://`` découpée en segments) et
la valeur brute était alors stockée puis réémise (label de lien,
attribution/source, référence). Détection normalisée + motifs
connus, refus avant stockage, et masquage (hash) à la réémission
pour toute donnée héritée déjà stockée.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yourcut.mcp import extra_tools
from yourcut.mcp.access_security_wave5 import contains_raw_secret
from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

# Valeur factice découpée : jamais un vrai secret.
CHUNKS = ["Ab3dEf7h", "Ij9kLm2n", "Op4qRs5t", "Uv6wXy8z"]
RAW_JOINED = "".join(CHUNKS)


class LotWave6AccessB3B4Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-b3b4-")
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
        self.project_id = self.write(
            "yourcut.project_create",
            {"name": "B3B4", "expected_revision": 0},
            project=False)["project_id"]

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def revision(self):
        return self.call("yourcut.project_get",
                         {"project_id": self.project_id})["revision"]

    def write(self, name, args, project=True):
        self.n += 1
        args = {"idempotency_key": f"b3b4-{self.n}", **args}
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

    def write_refused(self, name, args, project=True):
        self.n += 1
        args = {"idempotency_key": f"b3b4-bad-{self.n}", **args}
        if project:
            args = {"project_id": self.project_id,
                    "expected_revision": self.revision(), **args}
        first = self.call(name, args)
        err = first.get("error") or {}
        if err.get("code") == "approval_required":
            req = err["approval_request_id"]
            loop = ApprovalInbox(self.root)
            loop.approve(req, expected_hash=loop.pending(req)[
                "action_hash"])
            done = self.call(name, {**args,
                                    "approval_request_id": req})
            self.assertIn("error", done, f"{name}: {done}")
            return done["error"]
        self.assertIn("error", first, f"{name}: {first}")
        return err

    def ui(self, operation, **args):
        return self.write("yourcut.mode_set",
                          {"ui": {"operation": operation, **args}},
                          project=False)

    def ui_refused(self, operation, **args):
        return self.write_refused(
            "yourcut.mode_set",
            {"ui": {"operation": operation, **args}},
            project=False)

    # -- B3 : horloge serveur seule ----------------------------------
    def test_b3_now_epoch_client_refuse_lien_expire_reste_expire(self):
        share = self.write("yourcut.share_link_create", {
            "role": "viewer", "label": "relecture",
            "expires_in_days": 1})
        # Attaque : now_epoch dans le passé pour paraître actif,
        # alors que l'horloge serveur (patchée en interne, jamais
        # exposée MCP) est après l'expiration.
        with mock.patch.object(extra_tools, "_now",
                               return_value=share["expires_at"] + 60):
            attack = self.call("yourcut.share_link_list", {
                "project_id": self.project_id, "now_epoch": 1,
                "share_id": share["share_id"],
                "token": share["token"]})
            self.assertIn("error", attack, attack)
            self.assertEqual(attack["error"]["code"],
                             "invalid_argument")
            # Sans now_epoch : expiré selon l'horloge serveur.
            expired = self.call("yourcut.share_link_list", {
                "project_id": self.project_id,
                "share_id": share["share_id"],
                "token": share["token"]})
            self.assertEqual(expired["counts"]["expired"], 1)
            self.assertFalse(expired["verdict"]["allowed"])
            self.assertEqual(expired["verdict"]["reason"], "expired")
        # Légitime : lien actif, verdict ok, aucun now_epoch.
        ok = self.call("yourcut.share_link_list", {
            "project_id": self.project_id,
            "share_id": share["share_id"], "token": share["token"]})
        self.assertTrue(ok["verdict"]["allowed"])
        self.assertEqual(ok["counts"]["active"], 1)
        # Le schéma MCP n'expose plus now_epoch.
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        spec = next(t for t in lst["result"]["tools"]
                    if t["name"] == "yourcut.share_link_list")
        self.assertNotIn("now_epoch",
                         spec["inputSchema"]["properties"])

    # -- B4 : découpage / préfixes / normalisation -------------------
    def test_b4_detecteur_normalise(self):
        attacks = [
            "sk - " + RAW_JOINED,                 # préfixe découpé
            "s k-" + RAW_JOINED,
            "sk_" + "x" * 24,                     # préfixe variante
            "sk" + "x" * 24,                      # préfixe collé
            "ghp" + "A1" * 18,                    # ghp sans _
            "xoxa-1234567890-abcdefghij",         # motif connu
            ".".join(CHUNKS),                     # chunks pointés
            " ".join(CHUNKS),                     # chunks espacés
            "-".join(c.lower() for c in CHUNKS),  # chunks tirets
            "ｓｋ－" + "x" * 24,                    # pleine largeur
            "sk\u200b-" + "x" * 24,          # zéro-largeur
            "e y J " + " ".join(CHUNKS),          # JWT découpé
            "vault://x/" + CHUNKS[0] + CHUNKS[1][:8] + "/"
            + CHUNKS[2] + CHUNKS[3][:8],          # segments vault
        ]
        for text in attacks:
            self.assertTrue(contains_raw_secret(text), text)
        legit = [
            "relecture équipe 2026",
            "Artiste Exemple — photo 2026",
            "Photo de Jean Dupont (CC BY 4.0)",
            "bibliotheque locale",
            "https://example.com/photos/montagne-2026",
            "montage-final-version-2026-12-27-export",
            "vault://yourcut/openrouter",
            "env:OPENROUTER_API_KEY",
            "keyring://yourcut/compte-principal",
        ]
        for text in legit:
            self.assertFalse(contains_raw_secret(text), text)

    def test_b4_refus_avant_stockage_et_legitime_ok(self):
        # Label de lien découpé : refusé, rien stocké/réémis.
        err = self.write_refused("yourcut.share_link_create", {
            "role": "viewer", "label": ".".join(CHUNKS)})
        self.assertEqual(err["code"], "invalid_argument")
        # Attribution / source découpées : refusées.
        err = self.ui_refused(
            "asset_rights_set", asset_id="m1", license="own",
            attribution=" ".join(CHUNKS))
        self.assertEqual(err["code"], "invalid_argument")
        err = self.ui_refused(
            "asset_rights_set", asset_id="m2", license="own",
            source="sk - " + RAW_JOINED)
        self.assertEqual(err["code"], "invalid_argument")
        # Référence vault découpée en segments : refusée.
        err = self.ui_refused(
            "secret_reference_set", secret_id="piege",
            reference="vault://x/" + CHUNKS[0] + CHUNKS[1][:8]
            + "/" + CHUNKS[2] + CHUNKS[3][:8])
        self.assertEqual(err["code"], "invalid_argument")
        err = self.ui_refused(
            "secret_reference_set", secret_id="piege2",
            reference="vault://x/" + ".".join(CHUNKS))
        self.assertEqual(err["code"], "invalid_argument")
        # Aucune trace brute dans le stockage.
        for path in self.root.rglob("*"):
            if path.is_file():
                data = path.read_bytes()
                self.assertNotIn(RAW_JOINED.encode(), data, path)
                for chunk in CHUNKS:
                    self.assertNotIn(chunk.encode(), data, path)
        # Légitime : référence, attribution et label normaux passent
        # et sont réémis tels quels (ce ne sont pas des secrets).
        self.ui("secret_reference_set", secret_id="api",
                reference="vault://yourcut/openrouter")
        self.ui("asset_rights_set", asset_id="musique-1",
                license="cc-by", attribution="Artiste Exemple",
                source="bibliotheque locale")
        check = self.ui("asset_rights_check", asset_id="musique-1",
                        use="commercial")
        self.assertIn("Artiste Exemple", check["attribution_text"])
        share = self.write("yourcut.share_link_create", {
            "role": "viewer", "label": "relecture équipe 2026"})
        listed = self.call("yourcut.share_link_list",
                           {"project_id": self.project_id})
        self.assertEqual(listed["share_links"][0]["label"],
                         "relecture équipe 2026")
        self.assertEqual(share["label"], "relecture équipe 2026")

    def test_b4_donnees_heritees_masquees_a_la_reemission(self):
        # Donnée héritée (stockée avant le durcissement) : le label
        # brut planté dans le magasin collab ne doit jamais ressortir.
        share = self.write("yourcut.share_link_create", {
            "role": "viewer", "label": "relecture"})
        collab = self.root / ".yourcut-collab.json"
        data = json.loads(collab.read_text(encoding="utf-8"))
        entry = data["projects"][self.project_id]
        entry["share_links"][0]["label"] = ".".join(CHUNKS)
        collab.write_text(json.dumps(data), encoding="utf-8")
        listed = self.call("yourcut.share_link_list",
                           {"project_id": self.project_id})
        label = listed["share_links"][0]["label"]
        self.assertNotIn(CHUNKS[0], label)
        self.assertIn("sha256:", label)
        self.assertNotIn(RAW_JOINED, str(listed))
        self.assertEqual(share["share_id"],
                         listed["share_links"][0]["share_id"])


if __name__ == "__main__":
    unittest.main()
