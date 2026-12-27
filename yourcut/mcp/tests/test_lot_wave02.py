"""Lot wave02 (2026-12-27) — workspace prouvé par appel MCP réel.

15 plusieurs fenêtres, 16/17 espaces de travail personnalisables,
18 disposition des panneaux, 19 panneaux redimensionnables,
20 panneaux détachables, 21 plein écran, 22 cinéma,
27 raccourcis personnalisables, 30 préférences globales.
État persisté (.yourcut-workspace.json), relu par workspace_get
et après redémarrage du serveur. Limite : état local persisté,
aucun rendu de fenêtre OS prétendu.
"""
import json
import tempfile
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
        "assets": [], "timelines": [],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc), encoding="utf-8")


class LotWave02Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave02-")
        make_bundle(self.root)
        self.srv = self._server()
        self.addCleanup(lambda: self.srv.close())
        self.n = 0

    def _server(self):
        srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        srv.handle({"jsonrpc": "2.0", "id": 0,
                    "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18"}})
        return srv

    def call(self, name, args=None, srv=None):
        r = (srv or self.srv).handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": name, "arguments": args or {}}})
        return r["result"]["structuredContent"]

    def write(self, args):
        self.n += 1
        args = {**args, "idempotency_key": f"wave02-{self.n}"}
        first = self.call("yourcut.workspace_set", args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         first)
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call("yourcut.workspace_set",
                         {**args, "approval_request_id": req})
        self.assertNotIn("error", done, done)
        return done

    def get(self, section="all", **kw):
        got = self.call("yourcut.workspace_get",
                        {"section": section, **kw})
        self.assertNotIn("error", got, got)
        return got

    def test_wave02_workspace_complet(self):
        # Outils listés (131 = 129 + workspace_get/set).
        listed = self.srv.handle({
            "jsonrpc": "2.0", "id": 1, "method": "tools/list",
            "params": {}})["result"]["tools"]
        names = {t["name"] for t in listed}
        self.assertEqual(len(listed), 169)
        self.assertTrue({"yourcut.workspace_get",
                         "yourcut.workspace_set"} <= names)
        base = self.get()
        self.assertEqual(base["active_workspace_id"], "montage")
        self.assertIn("audio", base["workspaces"])  # presets 16

        # 15 : plusieurs fenêtres, focus, fermeture.
        w1 = self.write({"action": "window_open",
                         "view": "timeline",
                         "project_id": "yc_demo"})["window"]
        w2 = self.write({"action": "window_open",
                         "view": "preview", "x": 1400,
                         "width_px": 960})["window"]
        wins = self.get("windows")["windows"]
        self.assertEqual([w["view"] for w in wins],
                         ["timeline", "preview"])
        self.assertTrue(wins[1]["focused"])
        self.write({"action": "window_focus",
                    "window_id": w1["window_id"]})
        wins = self.get("windows")["windows"]
        self.assertTrue(wins[0]["focused"])
        self.write({"action": "window_close",
                    "window_id": w2["window_id"]})
        self.assertEqual(len(self.get("windows")["windows"]), 1)

        # 16/17 : espace personnalisé créé, modifié, activé,
        # dupliqué puis supprimé.
        self.write({"action": "workspace_create",
                    "workspace_id": "perso", "name": "Mon espace",
                    "preset": "vertical", "theme": "light",
                    "accent": "#FF6D00"})
        self.write({"action": "workspace_update",
                    "workspace_id": "perso",
                    "name": "Espace Mahmoudi"})
        self.write({"action": "workspace_activate",
                    "workspace_id": "perso"})
        state = self.get("workspaces")
        self.assertEqual(state["active_workspace_id"], "perso")
        self.assertEqual(state["workspaces"]["perso"]["name"],
                         "Espace Mahmoudi")
        self.assertEqual(state["workspaces"]["perso"]["theme"],
                         "light")
        dup = self.write({"action": "workspace_duplicate",
                          "workspace_id": "perso"})
        self.write({"action": "workspace_delete",
                    "workspace_id": dup["workspace_id"]})
        self.assertNotIn(dup["workspace_id"],
                         self.get("workspaces")["workspaces"])

        # 18/19/20 : disposition, redimensionnement borné,
        # détaché puis re-ancré — relus dans le layout.
        self.write({"action": "panel_update",
                    "panel_id": "captions", "visible": True,
                    "dock": "left", "order": 5})
        self.write({"action": "panel_resize",
                    "panel_id": "timeline", "height_px": 420})
        self.write({"action": "panel_detach",
                    "panel_id": "preview", "x": 1500, "y": 100,
                    "width_px": 800, "height_px": 450})
        panels = self.get("layout")["layout"]["panels"]
        self.assertEqual(panels["captions"]["dock"], "left")
        self.assertEqual(panels["captions"]["order"], 5)
        self.assertEqual(panels["timeline"]["height_px"], 420)
        self.assertEqual(panels["preview"]["dock"], "floating")
        self.assertEqual(panels["preview"]["x"], 1500)
        self.write({"action": "panel_dock",
                    "panel_id": "preview", "dock": "top"})
        panels = self.get("layout")["layout"]["panels"]
        self.assertEqual(panels["preview"]["dock"], "top")
        self.assertIsNone(panels["preview"]["x"])

        # 21/22 : plein écran -> cinéma -> sortie = retour
        # plein écran -> normal.
        self.write({"action": "mode_set", "mode": "fullscreen"})
        self.assertEqual(self.get("mode")["display_mode"],
                         "fullscreen")
        self.write({"action": "mode_set", "mode": "cinema"})
        mode = self.get("mode")
        self.assertEqual(mode["display_mode"], "cinema")
        self.assertTrue(mode["cinema_was_fullscreen"])
        self.write({"action": "mode_set", "mode": "normal"})
        self.assertEqual(self.get("mode")["display_mode"],
                         "fullscreen")
        self.write({"action": "mode_set", "mode": "normal"})
        self.assertEqual(self.get("mode")["display_mode"],
                         "normal")

        # 27 : raccourci personnalisé, conflit refusé, reset.
        self.write({"action": "shortcut_set",
                    "command_id": "timeline.split",
                    "binding": "ctrl+alt+s"})
        self.assertEqual(
            self.get("shortcuts")["shortcuts"]["timeline.split"],
            "Ctrl+Alt+S")
        conflict = self.call("yourcut.workspace_set", {
            "action": "shortcut_set", "command_id": "edit.undo",
            "binding": "Ctrl+Alt+S",
            "idempotency_key": "wave02-conflit"})
        self.assertEqual(conflict["error"]["code"],
                         "shortcut_conflict", conflict)
        self.write({"action": "shortcut_reset",
                    "command_id": "timeline.split"})
        self.assertEqual(
            self.get("shortcuts")["shortcuts"]["timeline.split"],
            "S")

        # 30 : préférences globales typées, clé inconnue et
        # valeur hors bornes refusées avant approbation.
        self.write({"action": "preferences_update",
                    "preferences": {"theme": "light",
                                    "autosave_interval_s": 60,
                                    "ui_scale_percent": 120}})
        prefs = self.get("preferences")["preferences"]
        self.assertEqual(prefs["theme"], "light")
        self.assertEqual(prefs["autosave_interval_s"], 60)
        for bad in ({"inconnue": 1}, {"ui_scale_percent": 999},
                    {"autosave_enabled": "oui"}):
            refused = self.call("yourcut.workspace_set", {
                "action": "preferences_update",
                "preferences": bad,
                "idempotency_key": f"wave02-bad-{bad}"})
            self.assertEqual(refused["error"]["code"],
                             "invalid_argument", refused)

        # Persistance : fichier sur disque + nouveau serveur,
        # état relu à l'identique (révision comprise).
        before = self.get()
        self.assertTrue((Path(self.root)
                         / ".yourcut-workspace.json").is_file())
        self.srv.close()
        self.srv = self._server()
        after = self.get()
        self.assertEqual(after, before)
        self.assertEqual(after["active_workspace_id"], "perso")
        self.assertEqual(
            after["layout"]["panels"]["timeline"]["height_px"],
            420)


if __name__ == "__main__":
    unittest.main()
