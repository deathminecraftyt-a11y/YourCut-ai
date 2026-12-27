"""Lot wave41 moteurs séparés (290,291,327,330,331,332,335,341,
343,421) : preuve par appel MCP réel sur les outils EXISTANTS
(plafond 130, aucun nouvel outil).

Sur cette machine aucun moteur séparé n'est présent (pas
d'effectcraft-cli/helper-host, pas de moteur nodal/génératif/
profondeur/rig, pas de Blender, pas de venv faster-whisper +
poids) : chaque action doit donner un refus typé
engine_unavailable AVANT approbation, marqué non promouvable,
sans fichier produit. Les lectures réelles (plugin_list,
system_capability_list) exposent l'état mesuré des 10 IDs.
343/421 sont branchés en exécution (Blender zip PNG alpha,
captions script_asset_id) et rendront un fichier dès le moteur
provisionné ; ici le refus est la preuve honnête.
Serveur local réel, aucun réseau, rien téléchargé.
"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.external_engines import MATRIX_IDS, detect
from yourcut.mcp.server import McpServer

IDS = [65, 76, 290, 291, 327, 330, 331, 332, 335, 341,
       343, 421]  # +65/76 et fallback local wave2-z06


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    files = {
        "asset_clip": ("video", "media/clip.mp4", b"fake-video"),
        "asset_mask": ("image", "media/mask.png", b"\x89PNGmask"),
        "asset_voice": ("audio", "media/voice.wav", b"fake-wav"),
        "asset_script": ("captions", "media/script.txt",
                         "Bonjour le monde exact.".encode()),
    }
    assets = []
    for asset_id, (kind, rel, data) in files.items():
        (bundle / rel).write_bytes(data)
        assets.append({
            "id": asset_id, "kind": kind,
            "sha256": hashlib.sha256(data).hexdigest(),
            "paths": [rel]})
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo wave41",
        "revision": 3,
        "settings": {"fps": {"num": 30, "den": 1}},
        "assets": assets,
        "timelines": [{"id": "tl_main", "name": "Principal",
                       "clips": []}],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc), encoding="utf-8")
    return bundle


class LotWave41MoteursSeparesTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-lot41-")
        self.bundle = make_bundle(self.root)
        self.srv = McpServer(
            self.root,
            scopes=["quantum:yourcut:read",
                    "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return (r.get("result") or {}).get(
            "structuredContent") or r

    def write_args(self, **args):
        return {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": "lot41-" + str(
                    abs(hash(json.dumps(args, sort_keys=True,
                                        default=str)))),
                **args}

    def assert_refusal(self, got, matrix_id):
        err = got.get("error") or {}
        self.assertEqual(err.get("code"), "engine_unavailable", got)
        message = json.dumps(got, ensure_ascii=False)
        self.assertIn(str(matrix_id), message)
        self.assertIn("non promouvable", message)
        self.assertNotIn("approval_request_id", message)
        # Aucun artefact produit par un refus.
        exports = self.bundle / "exports"
        self.assertFalse(
            exports.is_dir() and any(exports.iterdir()),
            list(exports.iterdir()) if exports.is_dir() else [])

    def test_plafond_130_aucun_nouvel_outil(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        tools = lst["result"]["tools"]
        self.assertEqual(len(tools), 169)
        names = {t["name"] for t in tools}
        for forbidden in (
                "yourcut.plugin_execute",
                "yourcut.composite_node_graph_apply",
                "yourcut.object_remove", "yourcut.depth_reconstruct",
                "yourcut.animation_3d", "yourcut.text_sync_voice"):
            self.assertNotIn(forbidden, names)
        by_name = {t["name"]: t for t in tools}
        tpl = by_name["yourcut.template_render_create"]
        props = tpl["inputSchema"]["properties"]
        self.assertIn("external_engine_action", props)
        self.assertIn("blender-title-3d-alpha",
                      props["template_id"]["enum"])
        cap = by_name["yourcut.captions_generate"]
        self.assertIn("script_asset_id",
                      cap["inputSchema"]["properties"])

    def test_290_291_plugin_list_reel_non_promouvable(self):
        got = self.call("yourcut.plugin_list", {})
        self.assertNotIn("error", got, got)
        self.assertEqual(got["packages"], [])
        states = {s["matrix_id"]: s
                  for s in got["external_engines"]}
        self.assertEqual(sorted(states), [290, 291])
        for state in states.values():
            self.assertFalse(state["promotable"], state)
            self.assertTrue(state["read_wired"], state)
            self.assertIn(".aex", state["evidence"]
                          ["refused_in_process"])
            self.assertIn("wasm_abi1", state["evidence"]
                          ["declared_formats"])

    def test_capabilities_10_ids_etat_mesure(self):
        got = self.call("yourcut.system_capability_list", {})
        self.assertNotIn("error", got, got)
        states = got["external_engines"]
        self.assertEqual([s["matrix_id"] for s in states], IDS)
        self.assertEqual(list(MATRIX_IDS), IDS)
        for state in states:
            # Promouvable si moteur présent ET code branché, ou
            # fallback local pur stdlib branché (wave2-z06 :
            # 65/76/327/335/341/421) : jamais sur du code
            # source seul.
            self.assertEqual(
                state["promotable"],
                bool((state["engine_present"]
                      and state["code_wired"])
                     or state["fallback_local_wired"]), state)
            self.assertTrue(state["provisioning_fr"], state)

    def test_327_330_331_332_335_341_refus_types(self):
        actions = [
            (327, {"action": "composite_node_graph_apply",
                   "nodes": [{"node_id": "src", "kind": "source",
                              "asset_id": "asset_clip"},
                             {"node_id": "out", "kind": "output"}],
                   "edges": [{"from_node": "src",
                              "to_node": "out"}]}),
            (330, {"action": "scene_element_replace",
                   "asset_id": "asset_clip",
                   "mask_asset_id": "asset_mask",
                   "prompt": "remplacer par un arbre"}),
            (331, {"action": "object_remove",
                   "asset_id": "asset_clip",
                   "mask_asset_id": "asset_mask"}),
            (332, {"action": "object_insert",
                   "asset_id": "asset_clip",
                   "prompt": "ajouter une lampe"}),
            (335, {"action": "depth_reconstruct",
                   "asset_id": "asset_clip"}),
            (341, {"action": "animation_character",
                   "asset_id": "asset_clip",
                   "prompt": "personnage qui salue"}),
        ]
        for matrix_id, action in actions:
            with self.subTest(matrix_id=matrix_id):
                got = self.call(
                    "yourcut.template_render_create",
                    self.write_args(external_engine_action=action))
                self.assert_refusal(got, matrix_id)

    def test_formes_invalides_refusees_avant_moteur(self):
        cycle = self.call(
            "yourcut.template_render_create",
            self.write_args(external_engine_action={
                "action": "composite_node_graph_apply",
                "nodes": [{"node_id": "a"}, {"node_id": "b"}],
                "edges": [{"from_node": "a", "to_node": "b"},
                          {"from_node": "b", "to_node": "a"}]}))
        self.assertEqual((cycle.get("error") or {}).get("code"),
                         "invalid_argument", cycle)
        no_mask = self.call(
            "yourcut.template_render_create",
            self.write_args(external_engine_action={
                "action": "object_remove",
                "asset_id": "asset_clip"}))
        self.assertEqual((no_mask.get("error") or {}).get("code"),
                         "invalid_argument", no_mask)
        both = self.call(
            "yourcut.template_render_create",
            self.write_args(
                template_id="title-royal-center",
                external_engine_action={
                    "action": "depth_reconstruct",
                    "asset_id": "asset_clip"}))
        self.assertEqual((both.get("error") or {}).get("code"),
                         "invalid_argument", both)

    @unittest.skipIf(detect(343)["promotable"],
                     "Blender présent : rendu réel, pas un refus")
    def test_343_blender_refus_type_sans_moteur(self):
        got = self.call(
            "yourcut.template_render_create",
            self.write_args(
                template_id="blender-title-3d-alpha",
                format="landscape_16_9",
                texts=[{"name": "title", "value": "Royalis"},
                       {"name": "subtitle", "value": "wave41"}]))
        self.assert_refusal(got, 343)
        self.assertTrue(detect(343)["code_wired"])
        self.assertTrue(detect(343)["evidence"]
                        ["templates_verified"])

    @unittest.skipIf(detect(421)["engine_present"],
                     "faster-whisper provisionné : alignement réel")
    def test_421_text_sync_voice_refus_type_sans_moteur(self):
        got = self.call(
            "yourcut.captions_generate",
            self.write_args(asset_id="asset_voice",
                            script_asset_id="asset_script",
                            language="fr", model="small"))
        err = got.get("error") or {}
        self.assertEqual(err.get("code"), "engine_unavailable", got)
        self.assertNotIn("approval_request_id",
                         json.dumps(got, ensure_ascii=False))
        self.assertTrue(detect(421)["code_wired"])
        self.assertTrue(detect(421)["evidence"]
                        ["script_alignment_wired"])

    def test_template_normal_toujours_rendu_fichier(self):
        # Non-régression de l'outil hôte : le rendu template
        # existant produit toujours un vrai fichier approuvé.
        args = self.write_args(
            template_id="title-royal-center",
            format="portrait_9_16", width=540,
            texts=[{"name": "title", "value": "Wave41"}])
        first = self.call("yourcut.template_render_create", args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         first)
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call("yourcut.template_render_create",
                         {**args, "approval_request_id": req})
        self.assertNotIn("error", done, done)
        artifact = done["artifact"]
        produced = list((self.bundle / "exports").glob("*.png"))
        self.assertEqual(len(produced), 1, produced)
        digest = hashlib.sha256(
            produced[0].read_bytes()).hexdigest()
        self.assertIn(digest, json.dumps(artifact))


if __name__ == "__main__":
    unittest.main()
