"""Lot wave50-22 (2026-12-27) — interface MCP réel, aucun nouvel
outil (plafond 130 atteint par le lot13) : extension de
``yourcut.mode_set`` par un objet ``ui`` à opérations, état
persisté dans le projet unifié et relu par
``yourcut.project_unified_get``.

Ids : 1026 thème, 1027 personnalisation, 1028 couleur (contraste
WCAG), 1032 onglet, 1033 recherche globale, 1039 raccourcis,
1040 infobulles, 1041 tutoriel, 1042 prise en main, 1043 guide,
1045 favori, 1046 panneau repliable, 1047 zoom, 1048 audit
tactile, 1049 ordre de focus, 1051 disposition sauvegardée.
Limites : état UI du magasin unifié (pas de rendu web/desktop
prouvé), lectures ui via la même approbation renforcée.
"""
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer


class LotWave22UiTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave22-")
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)
        self.n = 0

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def ui(self, operation, **args):
        self.n += 1
        payload = {"ui": {"operation": operation, **args},
                   "idempotency_key": f"w22-{self.n}"}
        first = self.call("yourcut.mode_set", payload)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{operation}: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call("yourcut.mode_set",
                         {**payload, "approval_request_id": req})
        self.assertNotIn("error", done, f"{operation}: {done}")
        return done

    def test_plafond_130_aucun_nouvel_outil(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        tools = lst["result"]["tools"]
        self.assertEqual(len(tools), 169)
        spec = next(t for t in tools
                    if t["name"] == "yourcut.mode_set")
        self.assertIn("ui", spec["inputSchema"]["properties"])

    def test_ids_ui_persistance_et_relecture(self):
        # 1026/1027/1028 thème + couleur contrastée.
        self.assertEqual(self.ui("theme_set", theme_mode="dark")
                         ["theme"]["mode"], "dark")
        theme = self.ui("theme_customize", preset="saphir",
                        glass="crystal")["theme"]
        self.assertEqual((theme["preset"], theme["glass"]),
                         ("saphir", "crystal"))
        color = self.ui("color_set", theme_mode="dark",
                        token="accent.solid", hex="#93C5FD")
        self.assertEqual(color["theme"]["colors"]["dark"]
                         ["accent.solid"], "#93c5fd")
        self.assertGreaterEqual(color["contrast_text_background"],
                                4.5)
        # 1032 onglet actif par groupe.
        tabs = self.ui("tab_activate", group_id="side",
                       window_id="effects")["tabs"]
        self.assertEqual(tabs["active"]["side"], "effects")
        # 1033 recherche globale (accents/casse ignorés).
        hits = self.ui("global_search", query="THEME",
                       scope="settings")["results"]
        self.assertEqual(hits[0]["id"], "theme")
        hits = self.ui("global_search", query="motion",
                       scope="templates")["results"]
        self.assertTrue(any(h["id"] == "motion-logo"
                            for h in hits))
        # 1039 raccourcis par plateforme, 1040 infobulles.
        keys = self.ui("shortcuts_list", platform="mac")["shortcuts"]
        self.assertEqual(keys["annuler"], "Cmd+Z")
        self.assertEqual(keys["lecture_pause"], "Space")
        tips = self.ui("tooltips_list",
                       control_ids=["bouton_export", "inconnu"])
        self.assertIn("bouton_export", tips["tooltips"])
        self.assertEqual(tips["missing"], ["inconnu"])
        # 1041 tutoriel + 1043 guide interactif.
        start = self.ui("tutorial_start",
                        tutorial_id="premiers-pas")
        self.assertEqual(start["step"]["id"], "bienvenue")
        nxt = self.ui("guide_advance", guide_id="premiers-pas",
                      action="next")
        self.assertEqual(nxt["step"]["id"], "premier-clip")
        self.assertEqual(nxt["progress"],
                         {"step": 2, "total": 3, "done": False})
        back = self.ui("guide_advance", guide_id="premiers-pas",
                       action="back")
        self.assertEqual(back["step"]["id"], "bienvenue")
        # 1042 prise en main : état puis choix local persisté.
        self.assertEqual(self.ui("onboarding_state")
                         ["onboarding"]["step"], "welcome")
        ob = self.ui("onboarding_update", choice="local")
        self.assertEqual(ob["onboarding"]["step"], "first_project")
        ob = self.ui("onboarding_update",
                     action="complete_first_project")
        self.assertTrue(ob["onboarding"]["done"])
        # 1045 favori, 1046 panneau, 1047 zoom borné.
        self.assertTrue(self.ui("favorite_toggle",
                                asset_id="asset_1")["favorite"])
        self.assertFalse(self.ui("favorite_toggle",
                                 asset_id="asset_1")["favorite"])
        self.ui("favorite_toggle", asset_id="asset_2")
        panels = self.ui("panel_set_collapsed", panel_id="media",
                         collapsed=True)["panels"]
        self.assertTrue(panels["media"])
        self.assertEqual(self.ui("zoom_set", factor=3.5)["zoom"],
                         2.0)
        self.assertEqual(self.ui("zoom_set", factor=1.25)["zoom"],
                         1.25)
        # 1048 audit tactile, 1049 ordre de focus clavier.
        audit = self.ui("touch_audit", targets=[
            {"id": "ok", "w": 48, "h": 48},
            {"id": "petit", "w": 32, "h": 48}])
        self.assertEqual((audit["ok"], audit["too_small"]),
                         (False, ["petit"]))
        order = self.ui("focus_order", elements=[
            {"id": "b", "tabindex": 0, "x": 0, "y": 10},
            {"id": "a", "tabindex": 1, "x": 0, "y": 0},
            {"id": "c", "tabindex": 0, "x": 0, "y": 0},
            {"id": "d", "tabindex": 0, "disabled": True},
        ])["focus_order"]
        self.assertEqual(order, ["a", "c", "b"])
        # 1051 disposition sauvegardée.
        layout = self.ui("layout_save", layout_id="mon-layout", panels=[
            {"panel": "timeline", "x": 0, "y": 600, "w": 1200,
             "h": 300, "screen": 0},
            {"panel": "preview", "x": 0, "y": 0, "w": 800,
             "h": 600, "screen": 1}])
        self.assertEqual(layout["layouts"], ["mon-layout"])
        # Relecture d'état persisté via l'outil existant.
        project = self.call("yourcut.project_unified_get", {})
        ui = project["project"]["ui"]
        self.assertEqual(ui["theme"]["mode"], "dark")
        self.assertEqual(ui["theme"]["preset"], "saphir")
        self.assertEqual(ui["tabs"]["active"]["side"], "effects")
        self.assertEqual(ui["favorites"], ["asset_2"])
        self.assertTrue(ui["panels"]["media"])
        self.assertEqual(ui["zoom"], 1.25)
        self.assertTrue(ui["onboarding"]["done"])
        self.assertEqual(ui["guides"]["premiers-pas"]["index"], 0)
        self.assertEqual(
            ui["layouts"]["mon-layout"]["panels"][1]["screen"], 1)
        # mode_set classique toujours fonctionnel (non-régression).
        self.n += 1
        payload = {"mode": "motion",
                   "idempotency_key": f"w22-{self.n}"}
        first = self.call("yourcut.mode_set", payload)
        req = first["error"]["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call("yourcut.mode_set",
                         {**payload, "approval_request_id": req})
        self.assertEqual(done["active_mode"], "motion")

    def test_refus_avant_approbation(self):
        bad_ops = [
            # Contraste insuffisant (texte quasi fond).
            {"operation": "color_set", "theme_mode": "light",
             "token": "text.normal", "hex": "#fefefe"},
            {"operation": "tab_activate", "group_id": "side",
             "window_id": "montage"},
            {"operation": "tutorial_start", "tutorial_id": "absent"},
            {"operation": "zoom_set", "factor": "grand"},
            {"operation": "layout_save", "layout_id": "x",
             "panels": [{"panel": "timeline", "x": 0, "y": 0,
                         "w": -1, "h": 10}]},
            {"operation": "operation_inconnue"},
            {"operation": "theme_set", "theme_mode": "bleu"},
        ]
        for i, bad in enumerate(bad_ops):
            r = self.call("yourcut.mode_set",
                          {"ui": bad,
                           "idempotency_key": f"w22-bad-{i}"})
            self.assertEqual(r["error"]["code"], "invalid_argument",
                             f"{bad}: {r}")
        # Ni mode ni ui : refus typé.
        r = self.call("yourcut.mode_set",
                      {"idempotency_key": "w22-vide"})
        self.assertEqual(r["error"]["code"], "invalid_argument")


if __name__ == "__main__":
    unittest.main()
