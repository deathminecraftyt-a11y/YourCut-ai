"""Lot wave6 ACCESS (2026-12-27, base 9076156) — IDs 1071, 1076,
1077, 1080, 1082, 1083, 1084, appel MCP réel + mesure, 0 nouvel
outil (169 inchangé).

Wave5 avait codé/prouvé ces IDs mais compté +0 (politique fallback
A/B non choisie). Wave6 ferme les trous mesurables restants :
1071 présence d'un secret sans lire/renvoyer sa valeur (env: nom
seul testé, vault/keyring non contactés present=null), contrebande
de valeur en segment de chemin refusée, valeur en clair refusée
dans attribution/source/étiquette de lien, scan du stockage ;
1076/1077 compteurs active/expired/revoked, durée 0/366 refusée
côté serveur (0 ne devient plus 30), lien d'un autre projet
not_found, expiré refusé ; 1080 verdict d'export groupé +
manifeste d'attributions, inconnu bloque ; 1082 audit mesuré du
vrai yourcut/web/index.html, noms accessibles calculés (aucun
texte supposé, contrairement à wave5), 115/115 nommés ;
1083 palette relue dans le vrai styles.css, ratios >= 7 mesurés,
contrôle web contraste (aria-pressed) ; 1084 contrôle web taille
de texte étiqueté 85..200 % mémorisé. Limites honnêtes : aucun
vault/keyring OS contacté, aucun lien public (public_url=null,
sent=false), aucun lecteur d'écran/navigateur/tablette réel,
contrôles JS dynamiques non audités. Promotions bornées seulement
(libellé-limite dans chaque ligne de matrice).
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

REPO = Path(__file__).resolve().parents[3]
SENTINEL = "sentinelle-wave6-ne-doit-jamais-apparaitre-42"


class LotWave6AccessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-acc6-")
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
            {"name": "Access wave6", "expected_revision": 0},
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
        args = {"idempotency_key": f"acc6-{self.n}", **args}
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
        """Refus avant approbation OU après approbation signée."""
        self.n += 1
        args = {"idempotency_key": f"acc6-bad-{self.n}", **args}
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

    # -- 1071 secrets jamais en clair --------------------------------
    def test_1071_presence_sans_valeur_scan_stockage(self):
        self.ui("secret_reference_set", secret_id="api",
                reference="env:YC_WAVE6_TEST_SECRET")
        with mock.patch.dict(os.environ,
                             {"YC_WAVE6_TEST_SECRET": SENTINEL}):
            check = self.ui("secret_reference_check",
                            secret_id="api")
        self.assertEqual(check["feature_id"], 1071)
        self.assertTrue(check["present"])
        self.assertEqual(check["reason"], "env_present")
        self.assertFalse(check["value_read"])
        self.assertNotIn(SENTINEL, str(check))
        absent = self.ui("secret_reference_check", secret_id="api")
        self.assertFalse(absent["present"])
        self.assertEqual(absent["reason"], "env_absent")
        self.ui("secret_reference_set", secret_id="coffre",
                reference="vault://yourcut/coffre")
        vault = self.ui("secret_reference_check",
                        secret_id="coffre")
        self.assertIsNone(vault["present"])  # non contacté, honnête
        self.assertFalse(vault["vault_contacted"])
        # Contrebande : valeur cachée en segment de chemin refusée.
        err = self.ui_refused(
            "secret_reference_set", secret_id="piege",
            reference="vault://x/" + "a1" * 24)
        self.assertEqual(err["code"], "invalid_argument")
        err = self.ui_refused(
            "secret_reference_set", secret_id="piege2",
            reference="vault://x/github_pat_" + "x" * 20)
        self.assertEqual(err["code"], "invalid_argument")
        # Valeur en clair refusée aussi dans les champs libres.
        err = self.ui_refused(
            "asset_rights_set", asset_id="m1", license="own",
            attribution="sk-" + "x" * 24)
        self.assertEqual(err["code"], "invalid_argument")
        # Scan : la sentinelle n'est dans aucun fichier du stockage.
        for path in self.root.rglob("*"):
            if path.is_file():
                self.assertNotIn(
                    SENTINEL.encode(), path.read_bytes(),
                    f"secret en clair dans {path}")
        self.ui("secret_reference_revoke", secret_id="api")
        revoked = self.ui("secret_reference_check", secret_id="api")
        self.assertFalse(revoked["present"])
        self.assertEqual(revoked["reason"], "revoked")

    # -- 1076/1077 liens : contrôle, expiration, isolation -----------
    def test_1076_1077_liens_expires_refuses_compteurs(self):
        share = self.write("yourcut.share_link_create", {
            "role": "viewer", "label": "relecture",
            "expires_in_days": 7})
        self.assertIsNone(share["public_url"])
        self.assertFalse(share["sent"])
        listed = self.call("yourcut.share_link_list",
                           {"project_id": self.project_id})
        self.assertEqual(listed["feature_ids"], [1076, 1077])
        self.assertEqual(listed["counts"],
                         {"active": 1, "expired": 0, "revoked": 0})
        ok = self.call("yourcut.share_link_list", {
            "project_id": self.project_id,
            "share_id": share["share_id"], "token": share["token"]})
        self.assertTrue(ok["verdict"]["allowed"])
        # Expiré : refusé, compteur mesuré. B3 : horloge serveur
        # seule, injection interne aux tests (jamais now_epoch MCP,
        # refusé — voir test_lot_wave6_access_b3b4).
        from yourcut.mcp import extra_tools
        with mock.patch.object(
                extra_tools, "_now",
                return_value=share["expires_at"] + 1):
            expired = self.call("yourcut.share_link_list", {
                "project_id": self.project_id,
                "share_id": share["share_id"],
                "token": share["token"]})
        self.assertEqual(expired["counts"]["expired"], 1)
        self.assertFalse(expired["verdict"]["allowed"])
        self.assertEqual(expired["verdict"]["reason"], "expired")
        self.assertEqual(
            expired["share_links"][0]["remaining_seconds"], 0)
        # Durées invalides refusées (perpétuel impossible).
        for days in (0, 366, -1):
            err = self.write_refused("yourcut.share_link_create", {
                "role": "viewer", "expires_in_days": days})
            self.assertEqual(err["code"], "invalid_argument",
                             f"days={days}: {err}")
        # Étiquette portant un secret en clair refusée.
        err = self.write_refused("yourcut.share_link_create", {
            "role": "viewer", "label": "sk-" + "x" * 24})
        self.assertEqual(err["code"], "invalid_argument")
        # Isolation : le lien est introuvable depuis un autre projet.
        other = self.write("yourcut.project_create",
                           {"name": "Autre", "expected_revision": 0},
                           project=False)["project_id"]
        cross = self.call("yourcut.share_link_list", {
            "project_id": other, "share_id": share["share_id"],
            "token": share["token"]})
        self.assertFalse(cross["verdict"]["allowed"])
        self.assertEqual(cross["verdict"]["reason"], "not_found")
        self.assertEqual(cross["total"], 0)

    # -- 1080 droits : export groupé + manifeste ---------------------
    def test_1080_export_check_manifeste(self):
        self.ui("asset_rights_set", asset_id="musique-1",
                license="cc-by", attribution="Artiste Exemple")
        self.ui("asset_rights_set", asset_id="photo-1",
                license="editorial_only", attribution="Agence")
        self.ui("asset_rights_set", asset_id="mien",
                license="own")
        blocked = self.ui(
            "asset_rights_export_check",
            asset_ids=["musique-1", "photo-1", "inconnu"],
            use="commercial")
        self.assertEqual(blocked["feature_id"], 1080)
        self.assertFalse(blocked["export_allowed"])
        self.assertEqual(sorted(blocked["blocked_asset_ids"]),
                         ["inconnu", "photo-1"])
        self.assertTrue(any("Artiste Exemple" in text for text in
                            blocked["attribution_manifest"]))
        self.assertFalse(blocked["legal_advice"])
        allowed = self.ui("asset_rights_export_check",
                          asset_ids=["musique-1", "mien"],
                          use="commercial")
        self.assertTrue(allowed["export_allowed"])
        self.assertEqual(allowed["blocked_asset_ids"], [])
        noncom = self.ui("asset_rights_export_check",
                         asset_ids=["photo-1"],
                         use="noncommercial")
        self.assertTrue(noncom["export_allowed"])
        err = self.ui_refused("asset_rights_export_check",
                              asset_ids=[], use="commercial")
        self.assertEqual(err["code"], "invalid_argument")

    # -- 1082 lecteur d'écran : audit mesuré du HTML livré -----------
    def test_1082_audit_web_noms_calcules(self):
        audit = self.ui("screen_reader_audit_web")
        self.assertEqual(audit["feature_id"], 1082)
        self.assertTrue(audit["ok"], audit["issues"])
        self.assertEqual(audit["lang"], "fr")
        self.assertTrue(audit["skip_link"])
        self.assertGreaterEqual(audit["landmarks"].get("main", 0), 1)
        self.assertGreaterEqual(audit["aria_live_regions"], 1)
        self.assertEqual(audit["controls_unnamed"], 0)
        self.assertEqual(audit["controls_named"],
                         audit["controls_total"])
        self.assertGreaterEqual(audit["controls_total"], 115)
        self.assertEqual(audit["issues"], [])
        self.assertEqual(audit["duplicate_ids"], [])
        self.assertEqual(audit["positive_tabindex"], [])
        self.assertFalse(audit["real_screen_reader_tested"])
        self.assertFalse(audit["dynamic_js_controls_audited"])
        # Contrôle négatif : un contrôle sans nom est bien détecté.
        bad = self.ui("screen_reader_audit", controls=[
            {"id": "ok", "aria_label": "Lire"},
            {"id": "muet"}])
        self.assertFalse(bad["ok"])
        self.assertEqual([i["id"] for i in bad["issues"]], ["muet"])

    # -- 1083/1084 contraste mesuré CSS + taille de texte ------------
    def test_1083_1084_contraste_css_texte_controles_web(self):
        check = self.ui("contrast_check", pairs=[
            {"id": "noir-blanc", "foreground": "#000000",
             "background": "#ffffff"},
            {"id": "gris-faible", "foreground": "#999999",
             "background": "#ffffff"}])
        by_id = {r["id"]: r for r in check["results"]}
        self.assertAlmostEqual(by_id["noir-blanc"]["ratio"], 21.0,
                               places=1)
        self.assertFalse(by_id["gris-faible"]["aa"])
        high = self.ui("high_contrast_set", enabled=True)
        self.assertEqual(high["feature_id"], 1083)
        self.assertIn("styles.css", high["palette_source"])
        self.assertGreaterEqual(len(high["palette"]), 5)
        self.assertGreaterEqual(high["min_ratio"], 7.0)
        self.assertTrue(all(r["aaa"] for r in high["palette"]))
        self.assertIn("prefers-contrast: more", high["css_media_measured"])
        self.assertIn("forced-colors: active", high["css_media_measured"])
        scale = self.ui("text_scale_set", scale=2.0)
        self.assertEqual(scale["font_px"], 32.0)
        err = self.ui_refused("text_scale_set", scale=2.5)
        self.assertEqual(err["code"], "invalid_argument")
        # Contrôles web réels (wave6 : avant, rien n'écrivait le
        # choix localStorage) étiquetés selon les guidelines web.
        html = (REPO / "yourcut" / "web" / "index.html").read_text(
            encoding="utf-8")
        self.assertIn('id="contrast-btn"', html)
        self.assertIn('aria-pressed="false"', html)
        self.assertIn('<label for="text-scale-select">', html)
        self.assertIn('id="text-scale-select"', html)
        for value in ("0.85", "1", "1.25", "1.5", "2"):
            self.assertIn(f'value="{value}"', html)
        js = (REPO / "yourcut" / "web" / "app.js").read_text(
            encoding="utf-8")
        self.assertIn('setItem(\n          "yourcut-contrast"', js)
        self.assertIn('"yourcut-text-scale", String(scale)', js)
        self.assertIn('addEventListener("change"', js)

    def test_aucun_nouvel_outil_169(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        tools = lst["result"]["tools"]
        self.assertEqual(len(tools), 169)
        spec = next(t for t in tools
                    if t["name"] == "yourcut.mode_set")
        description = spec["inputSchema"]["properties"]["ui"][
            "description"]
        for op in ("secret_reference_check",
                   "asset_rights_export_check",
                   "screen_reader_audit_web"):
            self.assertIn(op, description)


if __name__ == "__main__":
    unittest.main()
