"""Lot wave5 access1071 (2026-12-27) — IDs 1071-1084
accessibilité/sécurité, appel MCP réel + mesure, 0 nouvel outil.

Nouveau : 1071 références de secrets (jamais de valeur brute,
rotation/révocation), 1076/1077 contrôle + expiration des liens
partagés locaux (statut mesuré, verdict jeton), 1080 registre de
droits par asset + verdict d'usage, 1083 contraste élevé (ratios
WCAG mesurés, palette >= 7, CSS prefers-contrast/forced-colors),
1084 taille de texte réglable persistée (0,85..2,0).
Re-prouvé : 1072/1073 refus hostile/extension, 1074 import vérifié
hash, 1075 isolation projets, 1078 révocation d'octroi, 1079 média
privé, 1081 clavier, 1082 audit lecteur d'écran mesuré sur le vrai
yourcut/web/index.html (aucun lecteur d'écran réel testé).
Limites honnêtes : aucun vault/keyring OS contacté (références
seulement), aucun lien public (public_url=null, sent=false), aucun
navigateur/appareil/lecteur d'écran réel ; politique fallback A/B
non choisie, gain matrice compté +0, statuts inchangés.
"""
import base64
import hashlib
import re
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.asset_import import AssetImportError, deposit
from yourcut.mcp.server import McpServer

PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
    "/x8AAwMCAO+ip1sAAAAASUVORK5CYII=")
REPO = Path(__file__).resolve().parents[3]


class LotWave5Access1071Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-acc1071-")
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
            {"name": "Access 1071", "expected_revision": 0},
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
        args = {"idempotency_key": f"acc1071-{self.n}", **args}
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

    def ui(self, operation, **args):
        return self.write("yourcut.mode_set",
                          {"ui": {"operation": operation, **args}},
                          project=False)

    def ui_refused(self, operation, **args):
        self.n += 1
        result = self.call("yourcut.mode_set", {
            "ui": {"operation": operation, **args},
            "idempotency_key": f"acc1071-bad-{self.n}"})
        self.assertIn("error", result, f"{operation}: {result}")
        return result["error"]

    # -- 1071 secrets : références seulement -------------------------
    def test_1071_secret_references_rotation_revocation(self):
        created = self.ui(
            "secret_reference_set", secret_id="openrouter",
            reference="vault://yourcut/openrouter")
        self.assertEqual(created["feature_id"], 1071)
        secret = created["secret"]
        self.assertEqual(secret["storage"], "vault")
        self.assertEqual(secret["version"], 1)
        self.assertFalse(secret["value_stored"])
        self.assertFalse(secret["revoked"])
        # Valeur brute refusée, jamais stockée (aucun secret lu).
        err = self.ui_refused(
            "secret_reference_set", secret_id="brut",
            reference="sk-" + "x" * 24)
        self.assertEqual(err["code"], "invalid_argument")
        err = self.ui_refused(
            "secret_reference_set", secret_id="brut2",
            reference="motdepasse-en-clair")
        self.assertEqual(err["code"], "invalid_argument")
        rotated = self.ui(
            "secret_reference_rotate", secret_id="openrouter",
            reference="env:OPENROUTER_API_KEY")
        self.assertEqual(rotated["secret"]["version"], 2)
        self.assertEqual(rotated["secret"]["storage"], "env")
        self.assertTrue(rotated["previous_reference_revoked"])
        listed = self.ui("secret_reference_list")
        self.assertEqual(listed["total"], 1)
        self.assertNotIn("sk-", str(listed))
        revoked = self.ui("secret_reference_revoke",
                          secret_id="openrouter")
        self.assertTrue(revoked["secret"]["revoked"])
        err = self.ui_refused(
            "secret_reference_rotate", secret_id="openrouter",
            reference="vault://yourcut/autre")
        self.assertEqual(err["code"], "invalid_argument")
        # Persistance relue via le projet unifié.
        unified = self.call("yourcut.project_unified_get", {})
        refs = unified["project"]["ui"]["security"]["secret_refs"]
        self.assertTrue(refs["openrouter"]["revoked"])
        self.assertEqual(refs["openrouter"]["version"], 2)

    # -- 1072-1075 import hostile / vérification / isolation ---------
    def test_1072_1075_import_hostile_isolation(self):
        src = Path(self.tmp.name) / "src"
        src.mkdir()
        hostile = src / "piege.mp4"  # 1072 exécutable déguisé
        hostile.write_bytes(b"MZ" + b"\x00" * 512)
        with self.assertRaises(AssetImportError):
            deposit(self.root, self.project_id, hostile)
        fake = src / "faux.mp4"  # 1073 extension != contenu
        fake.write_text("pas une vidéo", encoding="utf-8")
        with self.assertRaises(AssetImportError):
            deposit(self.root, self.project_id, fake)
        png = src / "ok.png"  # 1074 import vérifié par hash
        png.write_bytes(PNG_1PX)
        dep = deposit(self.root, self.project_id, png)
        self.assertEqual(dep["sha256"],
                         hashlib.sha256(PNG_1PX).hexdigest())
        imported = self.write("yourcut.asset_import", {
            "asset_id": dep["asset_id"], "kind": dep["kind"],
            "sha256": dep["sha256"]})
        self.assertEqual(imported["kind"], "image")
        assets = self.call("yourcut.asset_list",
                           {"project_id": self.project_id})
        self.assertGreaterEqual(
            len(assets.get("assets") or assets.get("items") or []), 1)
        # 1075 : un autre projet ne voit pas cet asset.
        other = self.write("yourcut.project_create",
                           {"name": "Autre", "expected_revision": 0},
                           project=False)["project_id"]
        other_assets = self.call("yourcut.asset_list",
                                 {"project_id": other})
        ids = [a.get("id") or a.get("asset_id") for a in
               (other_assets.get("assets")
                or other_assets.get("items") or [])]
        self.assertNotIn(dep["asset_id"], ids)

    # -- 1076/1077 liens partagés : contrôle + expiration ------------
    def test_1076_1077_share_link_controle_expiration(self):
        share = self.write("yourcut.share_link_create", {
            "role": "viewer", "label": "relecture",
            "expires_in_days": 7})
        self.assertIsNone(share["public_url"])
        self.assertFalse(share["sent"])
        self.assertGreater(share["expires_at"], 0)
        listed = self.call("yourcut.share_link_list",
                           {"project_id": self.project_id})
        item = listed["share_links"][0]
        self.assertEqual(item["status"], "active")
        self.assertGreater(item["remaining_seconds"], 6 * 86400)
        self.assertNotIn("token_sha256", item)
        # Verdict jeton : bon jeton accepté, mauvais refusé.
        ok = self.call("yourcut.share_link_list", {
            "project_id": self.project_id,
            "share_id": share["share_id"], "token": share["token"]})
        self.assertTrue(ok["verdict"]["allowed"])
        self.assertEqual(ok["verdict"]["role"], "viewer")
        ko = self.call("yourcut.share_link_list", {
            "project_id": self.project_id,
            "share_id": share["share_id"], "token": "mauvais"})
        self.assertFalse(ko["verdict"]["allowed"])
        self.assertEqual(ko["verdict"]["reason"], "token_mismatch")
        # 1077 : après expires_at, statut expiré + verdict refusé.
        # B3 wave6 : horloge serveur seule, injection interne aux
        # tests (now_epoch MCP refusé, voir b3b4).
        from unittest import mock

        from yourcut.mcp import extra_tools
        with mock.patch.object(
                extra_tools, "_now",
                return_value=share["expires_at"] + 60):
            expired = self.call("yourcut.share_link_list", {
                "project_id": self.project_id,
                "share_id": share["share_id"],
                "token": share["token"]})
        self.assertEqual(expired["share_links"][0]["status"],
                         "expired")
        self.assertEqual(expired["share_links"][0]
                         ["remaining_seconds"], 0)
        self.assertFalse(expired["verdict"]["allowed"])
        self.assertEqual(expired["verdict"]["reason"], "expired")
        # Révocation : verdict refusé même avant expiration.
        self.write("yourcut.share_link_revoke",
                   {"share_id": share["share_id"]})
        revoked = self.call("yourcut.share_link_list", {
            "project_id": self.project_id,
            "share_id": share["share_id"], "token": share["token"]})
        self.assertEqual(revoked["share_links"][0]["status"],
                         "revoked")
        self.assertEqual(revoked["verdict"]["reason"], "revoked")

    # -- 1078/1079 révocation + média privé (re-preuve) --------------
    def test_1078_1079_revocation_privacy(self):
        self.ui("access_grant", grant_id="g1", user_id="najou",
                asset_id="asset-1", permission="read")
        self.assertTrue(self.ui("access_check", grant_id="g1")
                        ["access_allowed"])
        self.ui("access_revoke", grant_id="g1")
        self.assertFalse(self.ui("access_check", grant_id="g1")
                         ["access_allowed"])
        self.ui("asset_privacy_set", asset_id="asset-1",
                visibility="private")
        status = self.ui("asset_privacy_status", asset_id="asset-1")
        self.assertTrue(status["owner_only"])
        self.assertIsNone(status["public_url"])

    # -- 1080 droits / propriété intellectuelle ----------------------
    def test_1080_asset_rights(self):
        self.ui("asset_rights_set", asset_id="musique-1",
                license="cc-by", attribution="Artiste Exemple",
                source="bibliotheque locale")
        check = self.ui("asset_rights_check", asset_id="musique-1",
                        use="commercial")
        self.assertEqual(check["feature_id"], 1080)
        self.assertTrue(check["allowed"])
        self.assertTrue(check["attribution_required"])
        self.assertIn("Artiste Exemple", check["attribution_text"])
        self.ui("asset_rights_set", asset_id="photo-1",
                license="editorial_only", attribution="Agence")
        blocked = self.ui("asset_rights_check", asset_id="photo-1",
                          use="commercial")
        self.assertFalse(blocked["allowed"])
        self.assertTrue(self.ui("asset_rights_check",
                                asset_id="photo-1",
                                use="noncommercial")["allowed"])
        unknown = self.ui("asset_rights_check", asset_id="inconnu",
                          use="commercial")
        self.assertFalse(unknown["allowed"])
        self.assertEqual(unknown["reason"], "droits_inconnus")
        err = self.ui_refused("asset_rights_set", asset_id="x",
                              license="licence-inventee")
        self.assertEqual(err["code"], "invalid_argument")

    # -- 1081/1082 clavier + lecteur d'écran mesuré sur le web -------
    def test_1081_1082_clavier_lecteur_ecran_html_reel(self):
        audit = self.ui("keyboard_audit", elements=[
            {"id": "lire", "tabindex": 0, "focus_visible": True},
            {"id": "piege", "tabindex": 3}])
        self.assertEqual(audit["feature_id"], 1081)
        self.assertFalse(audit["ok"])
        html = (REPO / "yourcut" / "web" / "index.html").read_text(
            encoding="utf-8")
        label_for = set(re.findall(
            r'<label[^>]*\bfor="([^"]+)"', html))
        controls = []
        in_label = 0
        pos = 0
        for i, match in enumerate(re.finditer(
                r"<(/?)(label|button|a|input|select|textarea)"
                r"\b([^>]*)>", html)):
            pos = match.end()
            if match.group(2) == "label":
                in_label += -1 if match.group(1) else 1
                continue
            if match.group(1):
                continue
            attrs = match.group(3)
            aria = re.search(r'aria-label="([^"]+)"', attrs)
            idm = re.search(r'\bid="([^"]+)"', attrs)
            named = bool(aria) or in_label > 0 or (
                idm and idm.group(1) in label_for)
            controls.append({
                "id": (idm.group(1) if idm
                       else f"{match.group(2)}-{i}"),
                "aria_label": aria.group(1) if aria else None,
                "label": "nom accessible" if named or
                match.group(2) in ("button", "a") else None})
        self.assertGreater(len(controls), 20)
        result = self.ui("screen_reader_audit",
                         controls=controls[:200])
        self.assertEqual(result["feature_id"], 1082)
        self.assertFalse(result["real_screen_reader_tested"])
        # Mesure honnête : le nombre de contrôles sans nom est compté,
        # pas masqué (boutons/liens supposés avoir du texte visible).
        self.assertEqual(len(result["issues"]),
                         sum(1 for c in controls[:200]
                             if not (c["aria_label"] or c["label"])))

    # -- 1083 contraste élevé + 1084 taille de texte -----------------
    def test_1083_1084_contraste_texte(self):
        check = self.ui("contrast_check", pairs=[
            {"id": "noir-blanc", "foreground": "#000000",
             "background": "#ffffff"},
            {"id": "gris-faible", "foreground": "#999999",
             "background": "#ffffff"},
            {"id": "grand-texte", "foreground": "#767676",
             "background": "#ffffff", "large_text": True}])
        self.assertEqual(check["feature_id"], 1083)
        by_id = {r["id"]: r for r in check["results"]}
        self.assertAlmostEqual(by_id["noir-blanc"]["ratio"], 21.0,
                               places=1)
        self.assertTrue(by_id["noir-blanc"]["aaa"])
        self.assertFalse(by_id["gris-faible"]["aa"])
        self.assertTrue(by_id["grand-texte"]["aa"])
        self.assertFalse(check["ok"])
        high = self.ui("high_contrast_set", enabled=True)
        self.assertTrue(high["a11y"]["high_contrast"])
        self.assertGreaterEqual(high["min_ratio"], 7.0)
        self.assertIn("prefers-contrast", high["css_media"])
        self.assertIn("forced-colors", high["css_media"])
        css = (REPO / "yourcut" / "web" / "styles.css").read_text(
            encoding="utf-8")
        self.assertIn("prefers-contrast: more", css)
        self.assertIn("forced-colors: active", css)
        self.assertIn("--yc-text-scale", css)
        scale = self.ui("text_scale_set", scale=1.5)
        self.assertEqual(scale["feature_id"], 1084)
        self.assertEqual(scale["a11y"]["text_scale"], 1.5)
        self.assertEqual(scale["font_px"], 24.0)
        self.assertEqual(self.ui("text_scale_set", scale=2.0)
                         ["font_px"], 32.0)
        err = self.ui_refused("text_scale_set", scale=3.0)
        self.assertEqual(err["code"], "invalid_argument")
        unified = self.call("yourcut.project_unified_get", {})
        self.assertEqual(unified["project"]["ui"]["a11y"]["text_scale"], 2.0)
        self.assertTrue(unified["project"]["ui"]["a11y"]["high_contrast"])

    def test_aucun_nouvel_outil_169(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        tools = lst["result"]["tools"]
        self.assertEqual(len(tools), 169)  # 167 + 2 interp649 intégrés wave5
        spec = next(t for t in tools
                    if t["name"] == "yourcut.mode_set")
        self.assertIn("secret_reference_set",
                      spec["inputSchema"]["properties"]["ui"]
                      ["description"])
        share = next(t for t in tools
                     if t["name"] == "yourcut.share_link_list")
        self.assertIn("token", share["inputSchema"]["properties"])


if __name__ == "__main__":
    unittest.main()
