"""Cohérence registre durable <-> code réel (2026-12-26).

Échoue si :
- une fonctionnalité codée (commande web ``yourcut/web/core.js``
  ou outil MCP ``yourcut/mcp/modes_tools.py``) n'a pas d'entrée
  dans ``yourcut/registry/features.json`` ;
- un champ obligatoire manque ou un statut est hors vocabulaire
  honnête ;
- un chemin de code enregistré n'existe pas dans le repo ;
- les paramètres du registre divergent des schémas MCP réels
  (nom, type, requis, valeurs, défaut) ;
- la commande CLI enregistrée n'est pas celle générée du
  registre gelé, ou le manifeste CLI généré a dérivé.
"""
import json
import re
import unittest
from pathlib import Path

from yourcut.mcp import registry as registre_gele
from yourcut.core.read_tools import tool_specs as read_tool_specs
from yourcut.mcp.media_tools import MEDIA_ORGANIZE_TOOL_SPECS
from yourcut.mcp.extra_tools import EXTRA_TOOL_SPECS
from yourcut.mcp.server import (
    CANONICAL_TOOL_SPECS, WRITE_TOOL_SPECS)
from yourcut.mcp.modes_tools import (
    CLIP_PARAMS_SCHEMA, MODES_TOOL_SPECS, WEB_COMMANDS)
from yourcut.registry.generate_cli_manifest import construire

REPO = Path(__file__).resolve().parents[3]
REGISTRE = REPO / "yourcut" / "registry" / "features.json"

CHAMPS = {"id", "mode", "description_fr", "code_paths",
          "parameters", "cli_command", "cli_status", "mcp_tool",
          "mcp_status", "web_command", "status", "proof",
          "licence_provenance", "export"}
STATUTS = {"codee_prouvee", "codee_non_prouvee", "placeholder",
           "non_integree", "bloquee"}
MODES = {"transverse", "montage", "animation", "sound", "photo",
         "vfx", "capcut", "motion"}


class RegistryCoherenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(REGISTRE.read_text(encoding="utf-8"))
        cls.features = cls.data["features"]
        cls.par_id = {f["id"]: f for f in cls.features}

    def test_schema_et_unicite(self):
        self.assertEqual(self.data["schema"],
                         "yourcut.feature-registry/1")
        ids = [f["id"] for f in self.features]
        self.assertEqual(len(ids), len(set(ids)),
                         "ids dupliqués au registre")
        self.assertEqual(len(ids), 158)  # wave6 intégration 18 lots (2026-12-28)

    def test_champs_obligatoires_et_statuts(self):
        for f in self.features:
            with self.subTest(id=f.get("id")):
                self.assertTrue(CHAMPS <= set(f),
                                f"champs manquants : "
                                f"{sorted(CHAMPS - set(f))}")
                self.assertIn(f["mode"], MODES)
                self.assertIn(f["status"], STATUTS)
                self.assertTrue(f["description_fr"])
                self.assertTrue(f["licence_provenance"])
                self.assertTrue(f["export"])
                for champ in ("date", "test", "resultat"):
                    self.assertTrue(f["proof"].get(champ),
                                    f"proof.{champ} manquant")
                if f["mcp_tool"] is None:
                    self.assertTrue(
                        f["mcp_status"].startswith(
                            ("a_brancher", "sans_objet")),
                        "outil MCP absent non marqué honnêtement")
                if f["cli_command"] is None:
                    self.assertTrue(
                        f["cli_status"].startswith(
                            ("a_", "sans_objet")),
                        "CLI absente non marquée honnêtement")

    def test_chemins_code_existent(self):
        for f in self.features:
            for chemin in f["code_paths"]:
                with self.subTest(id=f["id"], chemin=chemin):
                    self.assertTrue(
                        (REPO / chemin).exists(),
                        f"chemin inexistant : {chemin}")

    def test_outils_modes_enregistres(self):
        outils_registre = {f["mcp_tool"] for f in self.features
                           if f["mcp_tool"]}
        outils_codes = {s["name"] for s in MODES_TOOL_SPECS}
        self.assertEqual(outils_codes - outils_registre, set(),
                         "outils MCP codés sans entrée registre")
        # Chaque outil modes a son entrée propre prouvée ; les lots
        # médias/timeline 2026-12-27 ajoutent asset_list étendu +
        # media_organize + timeline_analyze, prouvés aussi.
        prouvees = {f["mcp_tool"] for f in self.features
                    if f["status"] == "codee_prouvee"}
        self.assertEqual(prouvees, outils_codes | {
            "yourcut.asset_list", "yourcut.media_organize",
            "yourcut.timeline_analyze", "yourcut.color_update",
            "yourcut.collab_member_update",
            # Lots vague50 (2026-12-27), un outil représentatif
            # prouvé par lot dans le registre durable, + lots
            # timeline ops et audio/export du même jour.
            "yourcut.workspace_set", "yourcut.asset_import",
            "yourcut.timeline_sync_update", "yourcut.effect_add",
            "yourcut.automation_log_list",
            "yourcut.text_preset_save",
            "yourcut.transcript_update",
            "yourcut.export_interchange",
            "yourcut.voice_synthesize", "yourcut.library_list",
            "yourcut.scene3d_scene_get",
            "yourcut.timeline_apply_operations",
            "yourcut.render_create",
            "yourcut.scene3d_render_create",
            # Lot wave2-z07 : fallback procédural 330/331/332/343
            # prouvé via template_render_create existant.
            "yourcut.template_render_create", "yourcut.stock_search",
            "yourcut.plugin_list",
            # Intégration wave2 (2026-12-27) : outils existants
            # prouvés par les lots x01-x16/y/z et les registres
            # séparés pliés, aucun nouvel outil.
            "yourcut.audio_bounce_create",
            "yourcut.automation_trigger_create",
            "yourcut.automation_workflow_validate",
            "yourcut.collab_lock_acquire",
            "yourcut.collab_member_list",
            "yourcut.collab_review_create",
            "yourcut.collab_review_decide",
            "yourcut.comment_list", "yourcut.preset_create",
            "yourcut.preset_list", "yourcut.project_create",
            "yourcut.publish_metadata_generate",
            # Lot wave3-lot11 : publication locale 900-918 via
            # publish_list existant (0 nouvel outil).
            "yourcut.publish_list",
            "yourcut.system_capability_list",
            "yourcut.thumbnail_generate",
            # Lot wave5 interp649 : interpolation 649/650 prouvée.
            "yourcut.frame_interpolation_create",
            "yourcut.inbetween_frame_generate",
            # Intégration wave6 (2026-12-28) : 4 outils existants
            # nouvellement prouvés par les lots audiosep,
            # publication, reserve et transcription.
            "yourcut.audio_dialogue_restore_create",
            "yourcut.publish_create",
            "yourcut.keyframe_set",
            "yourcut.captions_generate"})

    def test_commandes_web_enregistrees(self):
        core = REPO / "yourcut" / "web" / "core.js"
        self.assertTrue(core.is_file(),
                        "yourcut/web/core.js absent du repo")
        texte = core.read_text(encoding="utf-8")
        commandes = set(re.findall(
            r"name:\s*'(yourcut\.[a-z_.]+)'", texte))
        self.assertEqual(len(commandes), 15,
                         f"commandes web trouvées : {commandes}")
        enregistrees = {f["web_command"] for f in self.features
                        if f["web_command"]}
        self.assertEqual(commandes - enregistrees, set(),
                         "commandes web codées sans entrée")
        # Correspondance web -> MCP identique des deux côtés.
        for f in self.features:
            if f["web_command"] and f["status"] == "codee_prouvee":
                self.assertEqual(
                    WEB_COMMANDS[f["web_command"]], f["mcp_tool"])

    def test_parametres_conformes_aux_schemas_mcp(self):
        specs = {s["name"]: s for s in
                 MODES_TOOL_SPECS + MEDIA_ORGANIZE_TOOL_SPECS
                 + read_tool_specs()}
        core_texte = (REPO / "yourcut" / "web"
                      / "core.js").read_text(encoding="utf-8")
        for f in self.features:
            if f["status"] != "codee_prouvee":
                continue
            if f.get("parameters_scope") == "clip.params":
                # Sous-fonction lot 3 branchée via params typés
                # de clip_update : paramètres = schéma validé
                # côté serveur (modes_tools.CLIP_PARAMS_SCHEMA).
                with self.subTest(id=f["id"]):
                    for p in f["parameters"]:
                        reel = CLIP_PARAMS_SCHEMA[p["name"]]
                        self.assertEqual(p["type"], reel["type"])
                        self.assertEqual(p.get("values"),
                                         reel.get("values"))
                        self.assertEqual(p["default"],
                                         reel["default"])
                        self.assertTrue(p["description_fr"])
                continue
            if f.get("parameters_scope") == "color_update.params":
                # Sous-fonction Lot A branchée via paramètres fins
                # de color_update : chaque paramètre du registre
                # doit exister dans le schéma MCP réel, même type
                # et même caractère requis (schéma complet plus
                # large, autres paramètres fins hors Lot A).
                spec = next(s for s in WRITE_TOOL_SPECS
                            if s["name"] == "yourcut.color_update")
                schema = spec["inputSchema"]
                with self.subTest(id=f["id"]):
                    for p in f["parameters"]:
                        reel = schema["properties"][p["name"]]
                        self.assertEqual(p["type"],
                                         reel.get("type", "string"))
                        self.assertEqual(
                            p["required"],
                            p["name"] in schema["required"])
                        self.assertTrue(p["description_fr"])
                continue
            if f.get("parameters_scope") == "collab.params":
                spec = next(s for s in EXTRA_TOOL_SPECS
                            if s["name"] == f["mcp_tool"])
                schema = spec["inputSchema"]
                with self.subTest(id=f["id"]):
                    for p in f["parameters"]:
                        reel = schema["properties"][p["name"]]
                        self.assertEqual(p["type"],
                                         reel.get("type", "string"))
                        self.assertEqual(
                            p["required"],
                            p["name"] in schema["required"])
                        self.assertEqual(p.get("values"),
                                         reel.get("enum"))
                        self.assertTrue(p["description_fr"])
                continue
            if f.get("parameters_scope") in (
                    "timeline_ops.params", "render_export.params"):
                # Lots 2026-12-27 branchés via outils existants
                # timeline_apply_operations / render_create :
                # chaque paramètre du registre doit exister dans
                # le schéma MCP réel, même type/requis/valeurs.
                spec = next(
                    s for s in WRITE_TOOL_SPECS
                    + CANONICAL_TOOL_SPECS
                    if s["name"] == f["mcp_tool"])
                schema = spec["inputSchema"]
                with self.subTest(id=f["id"]):
                    for p in f["parameters"]:
                        reel = schema["properties"][p["name"]]
                        self.assertEqual(p["type"],
                                         reel.get("type", "string"))
                        self.assertEqual(
                            p["required"],
                            p["name"] in schema["required"])
                        self.assertEqual(p.get("values"),
                                         reel.get("enum"))
                        self.assertTrue(p["description_fr"])
                continue
            if f.get("parameters_scope") == "web_command":
                with self.subTest(id=f["id"]):
                    self.assertIn(f["web_command"], core_texte)
                    for p in f["parameters"]:
                        self.assertIn(p["name"], core_texte)
                        self.assertTrue(p["description_fr"])
                continue
            if f.get("parameters_scope") == "mcp_tool.params":
                # Lot vague50 : paramètres représentatifs vérifiés
                # contre le schéma MCP réel de l'outil du lot
                # (schéma complet plus large).
                from yourcut.mcp import server as _server
                toutes = {s["name"]: s for groupe in (
                    _server.WRITE_TOOL_SPECS,
                    _server.EXTRA_TOOL_SPECS,
                    _server.WORKSPACE_TOOL_SPECS,
                    _server.TIMELINE_SYNC_TOOL_SPECS,
                    _server.TRANSCRIPT_TOOL_SPECS,
                    _server.SCENE3D_TOOL_SPECS,
                    _server.INTERPOLATION_TOOL_SPECS,
                    _server.CANONICAL_TOOL_SPECS)
                    for s in groupe}
                toutes.update(specs)
                schema = toutes[f["mcp_tool"]]["inputSchema"]
                with self.subTest(id=f["id"]):
                    for p in f["parameters"]:
                        reel = schema["properties"][p["name"]]
                        type_reel = reel.get("type", "string")
                        if isinstance(type_reel, list):
                            type_reel = "|".join(type_reel)
                        self.assertEqual(p["type"], type_reel)
                        self.assertEqual(
                            p["required"],
                            p["name"] in schema["required"])
                        self.assertEqual(p.get("values"),
                                         reel.get("enum"))
                        self.assertEqual(p["default"],
                                         reel.get("default"))
                        self.assertTrue(p["description_fr"])
                continue
            if f.get("parameters_scope") == \
                    "mcp_tool.sous_ensemble":
                # Lots wave2 pliés (2026-12-27) : paramètres
                # représentatifs (sous-ensemble, valeurs parfois
                # resserrées au cas prouvé) d'un outil existant.
                # Chaque paramètre doit exister dans le schéma MCP
                # réel de l'outil (ou d'un outil associé, ou en
                # propriété imbriquée, ou tête d'un chemin pointé
                # params.*), type compatible, valeurs liste
                # incluses dans l'enum réel quand il existe.
                from yourcut.mcp import server as _server
                toutes = {s["name"]: s for groupe in (
                    _server.WRITE_TOOL_SPECS,
                    _server.EXTRA_TOOL_SPECS,
                    _server.WORKSPACE_TOOL_SPECS,
                    _server.TIMELINE_SYNC_TOOL_SPECS,
                    _server.TRANSCRIPT_TOOL_SPECS,
                    _server.SCENE3D_TOOL_SPECS,
                    _server.INTERPOLATION_TOOL_SPECS,
                    _server.CANONICAL_TOOL_SPECS)
                    for s in groupe}
                toutes.update(specs)

                def _proprietes(schema):
                    trouvees = {}
                    pile = [schema]
                    while pile:
                        noeud = pile.pop()
                        if isinstance(noeud, dict):
                            for nom, sous in (
                                    noeud.get("properties")
                                    or {}).items():
                                trouvees.setdefault(nom, sous)
                                pile.append(sous)
                            pile.extend(
                                v for v in noeud.values()
                                if isinstance(v, (dict, list)))
                        elif isinstance(noeud, list):
                            pile.extend(noeud)
                    return trouvees

                outils = [f["mcp_tool"]] + list(
                    f.get("mcp_tools_associes") or [])
                props = {}
                for outil in outils:
                    props.update(_proprietes(
                        toutes[outil]["inputSchema"]))
                with self.subTest(id=f["id"]):
                    for p in f["parameters"]:
                        tete = p["name"].split(".")[0].split(
                            "/")[0]
                        self.assertIn(
                            tete, props,
                            f"paramètre {p['name']} absent du "
                            f"schéma MCP de {outils}")
                        reel = props[tete]
                        if p["name"] == tete and isinstance(
                                reel, dict):
                            type_reel = reel.get("type")
                            if isinstance(type_reel, list):
                                self.assertIn(p["type"],
                                              type_reel)
                            elif type_reel:
                                self.assertEqual(p["type"],
                                                 type_reel)
                            if isinstance(p.get("values"), list) \
                                    and reel.get("enum"):
                                self.assertLessEqual(
                                    set(p["values"]),
                                    set(reel["enum"]))
                        self.assertTrue(p["description_fr"])
                continue
            spec = specs[f["mcp_tool"]]
            schema = spec["inputSchema"]
            with self.subTest(id=f["id"]):
                self.assertEqual(
                    [p["name"] for p in f["parameters"]],
                    list(schema["properties"]),
                    "paramètres registre != schéma MCP")
                for p in f["parameters"]:
                    reel = schema["properties"][p["name"]]
                    type_reel = reel.get("type", "string")
                    if isinstance(type_reel, list):
                        type_reel = "|".join(type_reel)
                    self.assertEqual(p["type"], type_reel)
                    self.assertEqual(
                        p["required"],
                        p["name"] in schema["required"])
                    self.assertEqual(p.get("values"),
                                     reel.get("enum"))
                    self.assertEqual(p["default"],
                                     reel.get("default"))
                    self.assertTrue(p["description_fr"])

    def test_cli_generee_du_registre_gele(self):
        entrees = {e.nom_complet: e
                   for e in registre_gele.ENTREES}
        for f in self.features:
            if not f["cli_command"]:
                continue
            with self.subTest(id=f["id"]):
                # yourcut <groupe> <action> --args '{}'
                morceaux = f["cli_command"].split()
                self.assertEqual(morceaux[0], "yourcut")
                outil = f"yourcut.{morceaux[1]}_{morceaux[2]}"
                self.assertIn(outil, entrees,
                              "commande CLI hors registre gelé")
                self.assertEqual(entrees[outil].statut, "branche")
                if f["status"] == "codee_prouvee":
                    self.assertEqual(outil, f["mcp_tool"])

    def test_manifeste_cli_a_jour(self):
        manifeste = json.loads(
            (REPO / "yourcut" / "registry"
             / "cli_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifeste, construire())
        self.assertEqual(manifeste["counts"]["features"], 158)
        self.assertEqual(manifeste["counts"]["mcp_tools_wired"],
                         53)  # 48 wave5 + 4 wave6 (audiosep,
        # publication, reserve, transcription)

    def test_licences_documentees(self):
        texte = REGISTRE.read_text(encoding="utf-8")
        for marqueur in ("CapCraft", "AGPL-3.0-or-later",
                         "clean-room", "jub0t/Concat",
                         "AbsentMotion", "Apache-2.0",
                         "marque tierce"):
            self.assertIn(marqueur, texte)
        capcut = self.par_id["yc.capcut.clean_room_mvp"]
        self.assertIn("CapCraft", capcut["description_fr"])
        self.assertIn("Aucun code CapCraft ni Concat",
                      capcut["description_fr"])


if __name__ == "__main__":
    unittest.main()
