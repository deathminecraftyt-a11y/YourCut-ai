"""Tests du normaliseur spec.json v2 : fixtures synthétiques.

Aucun spec réel n'est lu ni modifié ; le balayage lecture seule des
149 spec réels est une preuve consignée dans
``docs/catalogue/spec-normalizer-v2.md`` (commande exacte incluse).
Seul contact disque : vérifier que ``agent_045/spec.json`` n'existe
toujours pas (à retirer le jour où la migration le créera).
"""

import copy
import unittest
from pathlib import Path

from .normalizer import (
    SpecConflictError,
    SpecError,
    normalize_spec,
    reconstruct_agent_045,
)


def tool_of(raw_tool, **root):
    return normalize_spec({"agent": 1, "tools": [raw_tool], **root})["tools"][0]


class TestPertesFeatures(unittest.TestCase):
    """P1-1 : les 6 sondes QA + comptabilité des clés."""

    def test_combinaisons_features_conflit(self):
        for feature in (
                {"id": 1, "ai_tool": {"name": "yourcut.a"},
                 "tool": "yourcut.b"},
                {"id": 1, "ai_tool": {"name": "yourcut.a"},
                 "tools": [{"name": "yourcut.b"}]},
                {"id": 1, "tools": [{"name": "yourcut.b"}],
                 "ai_tool": "yourcut.a"},
                {"id": 1, "ai_tool": None, "tool": {"name": "yourcut.b"}},
                {"id": 1, "tool": None, "tools": [{"name": "yourcut.b"}]}):
            with self.assertRaises(SpecConflictError):
                normalize_spec({"agent": 1, "features": [feature]})

    def test_formes_features_non_admises(self):
        for feature in ({"id": 1, "ai_tool": ["yourcut.b"]},
                        {"id": 1, "tools": {"name": "yourcut.b"}},
                        {"id": 1, "tools": []},
                        {"id": 1, "tools": ["yourcut.b"]},
                        {"id": 1, "tool": ["yourcut.b"]},
                        {"id": 1, "ai_tool": None},
                        {"id": 1, "tool": True},
                        {"id": 1, "tools": None}):
            with self.assertRaises(SpecError):
                normalize_spec({"agent": 1, "features": [feature]})

    def test_tool_str_en_feature_normalise(self):
        out = normalize_spec({"agent": 1, "features": [
            {"id": 5, "name": "Libellé.", "status": "a_creer",
             "tool": "yourcut.b"}]})
        self.assertEqual(out["tools"][0]["name"], "yourcut.b")
        self.assertEqual(out["tools"][0]["label_fr"], "Libellé.")
        self.assertEqual(out["tools"][0]["status"], "a_creer")
        self.assertEqual(out["feature_ids"], [5])

    def test_feature_booleen_rejete(self):
        for bad in (True, False, 1.5, ["x"], {"x": 1}):
            with self.assertRaises(SpecError):
                tool_of({"feature": bad, "name": "yourcut.x"})

    def test_feature_sans_outil_verbatim_accumule(self):
        raw = {"agent": 4, "features": [
            {"id": 28, "name": "Sans outil.", "domain": "D",
             "status": "a_creer", "custom": {"deep": [1]}},
            {"id": 29, "name": "Autre sans outil."},
            {"id": 30, "ai_tool": "yourcut.c"}]}
        out = normalize_spec(raw)
        self.assertEqual([t["name"] for t in out["tools"]], ["yourcut.c"])
        self.assertEqual(out["extra"]["features_sans_outil"],
                         raw["features"][:2])
        self.assertEqual(out["feature_ids"], [28, 29, 30])
        self.assertEqual(normalize_spec(out), out)  # idempotent

    def test_feature_sans_outil_reprise_partielle(self):
        deja = {"id": 28, "name": "Sans outil."}
        out = normalize_spec({
            "agent": 4, "extra": {"features_sans_outil": [deja]},
            "features": [dict(deja), {"id": 29, "name": "Nouveau."}]})
        self.assertEqual(out["extra"]["features_sans_outil"],
                         [deja, {"id": 29, "name": "Nouveau."}])
        with self.assertRaises(SpecError):
            normalize_spec({"agent": 4,
                            "extra": {"features_sans_outil": "pas-liste"},
                            "features": [{"id": 28}]})

    def test_outil_vide_rejete(self):
        # Asymétrie assumée : tools[{}] sans candidat = erreur,
        # feature sans outil = préservée verbatim (test ci-dessus).
        with self.assertRaises(SpecError):
            tool_of({})
        with self.assertRaises(SpecError):
            tool_of({"name": None, "label_fr": "Libellé."})


class TestIdempotenceNoms(unittest.TestCase):
    """Bloquant QA-plan §2 : annoté / numérique / libellé seul."""

    def assertPointFixe(self, raw):
        once = normalize_spec(raw)
        self.assertEqual(normalize_spec(once), once)
        return once

    def test_nom_annote_espace_et_tabulation(self):
        for sep in (" ", "\t", "  \n "):
            raw_name = f"yourcut.color_update{sep}sections.wheels (propose)"
            out = self.assertPointFixe({"agent": 51, "features": [{
                "id": 441, "name": "Roues.", "status": "codee_non_prouvee",
                "ai_tool": {"name": raw_name, "approval": "plan"}}]})
            tool = out["tools"][0]
            self.assertEqual(tool["name"], "yourcut.color_update")
            self.assertEqual(tool["ai_tool_raw"], raw_name)
            self.assertEqual(tool["extra"]["ai_tool_note"],
                             "sections.wheels (propose)")

    def test_segment_numerique(self):
        out = self.assertPointFixe({"agent": 39, "tools": [
            {"name": "yourcut.animation.2d"}]})
        tool = out["tools"][0]
        self.assertIsNone(tool["name"])
        self.assertIsNone(tool["label_fr"])
        self.assertEqual(tool["ai_tool_raw"], "yourcut.animation.2d")
        self.assertEqual(tool["extra"]["ai_tool_note"], "a_trancher")

    def test_libelle_seul(self):
        out = self.assertPointFixe({"agent": 1, "tools": [
            {"feature_id": 3, "name": "Libellé seul."}]})
        tool = out["tools"][0]
        self.assertIsNone(tool["name"])
        self.assertEqual(tool["label_fr"], "Libellé seul.")
        self.assertEqual(tool["ai_tool_raw"], "Libellé seul.")
        self.assertEqual(tool["extra"]["ai_tool_note"], "a_trancher")

    def test_ai_tool_raw_incoherent_conflit(self):
        for raw_tool in (
                {"name": "yourcut.x", "ai_tool_raw": "yourcut.y"},
                {"name": "yourcut.x", "ai_tool_raw": "autre chose"},
                {"name": "Libellé.", "ai_tool_raw": "yourcut.y"},
                {"name": None, "ai_tool_raw": "yourcut.animation.2d",
                 "extra": {"ai_tool_note": "autre"}}):
            with self.assertRaises(SpecConflictError):
                tool_of(raw_tool)

    def test_deux_candidats_annotes(self):
        with self.assertRaises(SpecConflictError):  # notes divergentes
            tool_of({"name": "yourcut.x note-a", "tool": "yourcut.x note-b"})
        out = self.assertPointFixe({"agent": 1, "tools": [
            {"name": "yourcut.x note", "tool": "yourcut.x\tnote"}]})
        tool = out["tools"][0]
        self.assertEqual(tool["ai_tool_raw"], "yourcut.x note")
        # Le candidat non retenu comme raw est préservé, pas perdu.
        self.assertEqual(tool["extra"]["name_from_tool"], "yourcut.x\tnote")

    def test_libelle_et_vrai_outil(self):
        out = self.assertPointFixe({"agent": 17, "tools": [
            {"feature_id": 141, "feature_name": "Découpage précis.",
             "tool": "yourcut.clip_split_frame"},
            {"feature_id": 142, "name": "Découpage au timecode.",
             "ai_tool": "yourcut.clip_split_timecode"}]})
        self.assertEqual(out["tools"][0]["label_fr"], "Découpage précis.")
        self.assertEqual(out["tools"][1]["name"],
                         "yourcut.clip_split_timecode")
        self.assertEqual(out["tools"][1]["label_fr"],
                         "Découpage au timecode.")


class TestConformitePlan(unittest.TestCase):
    def test_description_fr_vers_label(self):
        tool = tool_of({"name": "yourcut.x", "description_fr": "Desc FR"})
        self.assertEqual(tool["label_fr"], "Desc FR")
        self.assertNotIn("description_fr", tool["extra"])
        with self.assertRaises(SpecConflictError):
            tool_of({"name": "yourcut.x", "description_fr": "A",
                     "label_fr": "B"})
        # description_fr null = absent (alias de label), pas une erreur.
        tool = tool_of({"name": "yourcut.x", "description_fr": None,
                        "label_fr": "B"})
        self.assertEqual(tool["label_fr"], "B")

    def test_security_dict_vers_liste(self):
        out = normalize_spec({"agent": 41,
                              "security": {"asset_id_only": True}})
        self.assertEqual(out["security"], [{"asset_id_only": True}])
        self.assertEqual(normalize_spec(out), out)
        self.assertEqual(normalize_spec(
            {"agent": 1, "security_note": "s"})["security"], ["s"])

    def test_constraints_str_items_et_racine(self):
        tool = tool_of({"name": "yourcut.x", "contraintes": "asset_id"})
        self.assertEqual(tool["constraints"], ["asset_id"])
        self.assertEqual(normalize_spec({"agent": 1, "tools": [tool]}),
                         normalize_spec({"agent": 1, "tools": [
                             {"name": "yourcut.x",
                              "constraints": ["asset_id"]}]}))
        self.assertEqual(normalize_spec(
            {"agent": 1, "contraintes": "c"})["constraints"], ["c"])
        self.assertEqual(normalize_spec(
            {"agent": 1, "constraints": {"a": 1}})["constraints"], {"a": 1})
        self.assertIsNone(tool_of({"name": "yourcut.x"})["constraints"])

    def test_module_verbatim_avec_chemin(self):
        for module in ("yourcut/catalogue/agent_009/media_import_logic.py",
                       "mod.py (annoté)", "nom.py"):
            out = normalize_spec({"agent": 9, "module": module})
            self.assertEqual(out["module"], module)
            self.assertEqual(normalize_spec(out), out)
        for bad in ({"x": 1}, "", "a\x00b.py", 42):
            with self.assertRaises(SpecError):
                normalize_spec({"agent": 1, "module": bad})

    def test_parameters_null_vs_vide(self):
        self.assertIsNone(tool_of({"name": "yourcut.x"})["parameters"])
        self.assertEqual(
            tool_of({"name": "yourcut.x", "parameters": {}})["parameters"],
            {})
        with self.assertRaises(SpecError):
            tool_of({"name": "yourcut.x", "parameters": "asset_id"})

    def test_tri_stable_feature_id(self):
        out = normalize_spec({"agent": 4, "tools": [
            {"feature_id": 27, "name": "yourcut.shortcuts_set"},
            {"feature_id": 9, "name": "yourcut.b"},
            {"feature_id": 27, "name": "yourcut.shortcuts_list"},
            {"name": "yourcut.sans_id"},
            {"feature_id": 2, "name": "yourcut.a"}]})
        self.assertEqual(
            [(t["feature_id"], t["name"]) for t in out["tools"]],
            [(2, "yourcut.a"), (9, "yourcut.b"),
             (27, "yourcut.shortcuts_set"),
             (27, "yourcut.shortcuts_list"),
             (None, "yourcut.sans_id")])
        # feature_ids : ordre source avant tri.
        self.assertEqual(out["feature_ids"], [27, 9, 2])
        self.assertEqual(normalize_spec(out), out)

    def test_dedup_strictement_identiques(self):
        item = {"feature_id": 1, "name": "yourcut.x", "extra": {"n": 1}}
        autre = {"feature_id": 1, "name": "yourcut.x", "extra": {"n": True}}
        out = normalize_spec({"agent": 1,
                              "tools": [item, dict(item), autre]})
        self.assertEqual(len(out["tools"]), 2)  # 1 != True : pas fusionnés

    def test_collision_extra_valeurs_egales(self):
        out = normalize_spec({"agent": 1, "zone": "a",
                              "extra": {"zone": "a"}})
        self.assertEqual(out["extra"], {"zone": "a"})
        with self.assertRaises(SpecConflictError):
            normalize_spec({"agent": 1, "zone": "a",
                            "extra": {"zone": "b"}})
        with self.assertRaises(SpecConflictError):  # 1 vs True strict
            normalize_spec({"agent": 1, "zone": 1,
                            "extra": {"zone": True}})

    def test_alias_racine_et_outil(self):
        out = normalize_spec({
            "agent": 24, "domaine": "D", "note_fr": "n",
            "regles": ["r1"], "ids": [3, 4], "security_note": "s",
            "non_verifie": ["u"], "skill": "a", "skill2": "b",
            "tools": [{"feature": 150, "name": "yourcut.timeline_snap_set",
                       "params": {"enabled": "bool"}, "state": "existing",
                       "moteur": "filmcraft", "approbation": "plan"}]})
        self.assertEqual(
            (out["domain"], out["notes"], out["rules"], out["security"],
             out["unverified"], out["skills"]),
            ("D", ["n"], ["r1"], ["s"], ["u"], ["a", "b"]))
        tool = out["tools"][0]
        self.assertEqual(
            (tool["feature_id"], tool["parameters"], tool["status"],
             tool["engine"], tool["approval"]),
            (150, {"enabled": "bool"}, "existing", "filmcraft", "plan"))
        self.assertEqual(out["feature_ids"], [3, 4, 150])

    def test_outils_dict_et_cles_strictes(self):
        out = normalize_spec({"agent": 36, "outils": {
            "309": {"name": "yourcut.mask.ai_rotoscope",
                    "params": {"asset_id": {"type": "string"}}}}})
        self.assertEqual(out["tools"][0]["feature_id"], 309)
        for bad_key in ("01", " +2 ", "+2", "0", "-1", "x"):
            with self.assertRaises(SpecError):
                normalize_spec({"agent": 1, "tools": {
                    bad_key: {"name": "yourcut.x"}}})

    def test_approval_required(self):
        tool = tool_of({"name": "yourcut.x", "approval_required": True})
        self.assertEqual(tool["approval"], "required")
        self.assertEqual(tool["extra"]["approval_required"], True)
        # Présence compte : approval null + approval_required = conflit.
        with self.assertRaises(SpecConflictError):
            tool_of({"name": "yourcut.x", "approval": None,
                     "approval_required": True})
        with self.assertRaises(SpecError):
            tool_of({"name": "yourcut.x", "approval_required": "oui"})

    def test_domains_et_skills_source(self):
        out = normalize_spec({"agent": 36, "domains": ["A", "B"],
                              "skills_lus": ["x", "x", "y"]})
        self.assertIsNone(out["domain"])
        self.assertEqual(out["extra"]["domains"], ["A", "B"])
        self.assertEqual(out["skills"], ["x", "y"])  # dédup ordre gardé
        self.assertEqual(out["extra"]["skills_source"], "skills_lus")
        self.assertEqual(normalize_spec(out), out)

    def test_union_tools_features(self):
        out = normalize_spec({"agent": 18,
                              "tools": [{"feature_id": 2,
                                         "name": "yourcut.a"}],
                              "features": [1, {"id": 3,
                                               "ai_tool": "yourcut.b"}]})
        self.assertEqual([t["name"] for t in out["tools"]],
                         ["yourcut.a", "yourcut.b"])
        self.assertEqual(out["feature_ids"], [1, 2, 3])


class TestTypesBornesNull(unittest.TestCase):
    def test_agent_et_schema_version(self):
        for bad in (0, 151, -1, 999, True, "45", 45.0, None):
            with self.assertRaises(SpecError):
                normalize_spec({"agent": bad})
        for bad in (True, 1.0, 2, "1", None):
            with self.assertRaises(SpecError):
                normalize_spec({"agent": 1, "schema_version": bad})

    def test_types_racine(self):
        for raw in ({"agent": 1, "notes": [1, None]},
                    {"agent": 1, "notes": {"a": 1}},
                    {"agent": 1, "unverified": [2]},
                    {"agent": 1, "skills": ["a", 2]},
                    {"agent": 1, "skills": [""]},
                    {"agent": 1, "skill": None, "skill2": "b"},
                    {"agent": 1, "domain": 42},
                    {"agent": 1, "feature_ids": [0]},
                    {"agent": 1, "feature_ids": [True]},
                    {"agent": 1, "rules": 42},
                    {"agent": 1, "extra": "pas-dict"}):
            with self.assertRaises(SpecError):
                normalize_spec(raw)

    def test_types_outil(self):
        for raw_tool in ({"name": "yourcut.x", "approval": 1},
                         {"name": "yourcut.x", "status": []},
                         {"name": "yourcut.x", "engine": {}},
                         {"name": "yourcut.x", "ai_tool_raw": 123},
                         {"name": "yourcut.x", "description": 3},
                         {"name": "yourcut.x", "label_fr": 3},
                         {"name": 42},
                         {"feature_id": 0, "name": "yourcut.x"},
                         {"feature_id": True, "name": "yourcut.x"}):
            with self.assertRaises(SpecError):
                tool_of(raw_tool)

    def test_null_conteneurs_racine_absents(self):
        out = normalize_spec({
            "agent": 1, "skills": None, "feature_ids": None,
            "tools": None, "features": None, "notes": None,
            "rules": None, "constraints": None, "security": None,
            "unverified": None, "module": None, "tests": None,
            "extra": None, "domain": None})
        self.assertEqual(
            (out["skills"], out["feature_ids"], out["tools"],
             out["notes"], out["rules"], out["constraints"],
             out["security"], out["unverified"], out["extra"]),
            ([], [], [], [], [], [], [], [], {}))
        self.assertEqual(normalize_spec(out), out)

    def test_null_alias_co_presents_conflit(self):
        for raw in ({"agent": 1, "note": None, "notes": []},
                    {"agent": 1, "domain": None, "domaine": "D"},
                    {"agent": 1, "tools": None, "outils": []},
                    {"agent": 1, "ids": None, "feature_ids": []},
                    {"agent": 1, "constraints": None, "contraintes": []}):
            with self.assertRaises(SpecConflictError):
                normalize_spec(raw)
        for raw_tool in ({"name": "yourcut.x", "params": None,
                          "parameters": {}},
                         {"name": "yourcut.x", "status": None,
                          "state": "a"}):
            with self.assertRaises(SpecConflictError):
                tool_of(raw_tool)

    def test_profondeur_et_cycles(self):
        deep = current = {}
        for _ in range(60):
            current["n"] = {}
            current = current["n"]
        out = normalize_spec({"agent": 1, "planner": deep})
        self.assertEqual(out["extra"]["planner"], deep)
        too_deep = current = {}
        for _ in range(200):
            current["n"] = {}
            current = current["n"]
        with self.assertRaises(SpecError):
            normalize_spec({"agent": 1, "planner": too_deep})
        cycle = {"agent": 1}
        cycle["self"] = cycle
        with self.assertRaises(SpecError):
            normalize_spec(cycle)
        with self.assertRaises(SpecError):  # hors JSON-like
            normalize_spec({"agent": 1, "planner": (1, 2)})
        with self.assertRaises(SpecError):  # clé non-str
            normalize_spec({"agent": 1, "tools": {1: {"name": "yourcut.x"}}})

    def test_extra_verbatim_et_non_mutation(self):
        raw = {"agent": 9, "branched": True, "zone": None,
               "planner": {"steps": [1, {"deep": None}]},
               "tools": [{"name": "yourcut.x", "ux": {"hover": True}}]}
        snapshot = copy.deepcopy(raw)
        out = normalize_spec(raw)
        self.assertEqual(out["extra"], {
            "branched": True, "zone": None,
            "planner": {"steps": [1, {"deep": None}]}})
        self.assertEqual(out["tools"][0]["extra"], {"ux": {"hover": True}})
        out["extra"]["planner"]["steps"].append(2)
        self.assertEqual(raw, snapshot)

    def test_idempotence_cas_riche(self):
        raw = {"agent": 51, "note": "n", "skill": "a", "skill2": "b",
               "security": {"k": True}, "module": "a/b.py (annoté)",
               "features": [{"id": 441, "name": "Roues.",
                             "ai_tool": {
                                 "name": "yourcut.color_update x (p)",
                                 "description_fr": "Roues desc",
                                 "contraintes": "asset_id",
                                 "approval_required": False}},
                            {"id": 442, "name": "Sans outil."}],
               "inconnu": [1, 2]}
        once = normalize_spec(raw)
        self.assertEqual(normalize_spec(once), once)


# Fixture agent 045 transcrite de slices-150.json + agent-45.json
# (ids, libellés, outils, statuts réels ; evidence raccourcie).
SLICE_45 = {
    "agent": 45, "skill": "video-sound-design", "skill2": "critic-loop",
    "features": [
        {"id": fid, "domain": "8. Titres, textes et typographie",
         "name": label}
        for fid, label in [
            (388, "Ajouter des génériques."), (389, "Ajouter des crédits."),
            (390, "Ajouter des bandeaux."), (391, "Ajouter des annotations."),
            (392, "Ajouter des bulles de dialogue."),
            (393, "Ajouter des légendes."), (394, "Ajouter des textes 2D."),
            (395, "Ajouter des textes 3D."), (396, "Choisir les polices."),
        ]],
}
REPORT_45 = [
    {"id": fid, "domain": "8. Titres, textes et typographie",
     "name": label, "status": status, "ai_tool": tool,
     "evidence": "…", "next_action": "…",
     "created_files": ["yourcut/catalogue/agent_045/text_overlays.py"]}
    for fid, label, status, tool in [
        (388, "Ajouter des génériques.", "codee_non_prouvee",
         "yourcut.text.add_credits_roll"),
        (389, "Ajouter des crédits.", "codee_non_prouvee",
         "yourcut.text.add_credits"),
        (390, "Ajouter des bandeaux.", "codee_non_prouvee",
         "yourcut.text.add_lower_third"),
        (391, "Ajouter des annotations.", "a_creer",
         "yourcut.text.add_annotation"),
        (392, "Ajouter des bulles de dialogue.", "a_creer",
         "yourcut.text.add_speech_bubble"),
        (393, "Ajouter des légendes.", "codee_non_prouvee",
         "yourcut.text.add_caption"),
        (394, "Ajouter des textes 2D.", "codee_non_prouvee",
         "yourcut.text.add_text_2d"),
        (395, "Ajouter des textes 3D.", "a_creer",
         "yourcut.text.add_text_3d"),
        (396, "Choisir les polices.", "codee_non_prouvee",
         "yourcut.text.choose_font"),
    ]]


class TestAgent045(unittest.TestCase):
    def test_reconstruction_sans_invention(self):
        spec = reconstruct_agent_045(SLICE_45, REPORT_45)
        self.assertEqual(spec["agent"], 45)
        self.assertEqual(spec["domain"],
                         "8. Titres, textes et typographie")
        self.assertEqual(spec["skills"],
                         ["video-sound-design", "critic-loop"])
        self.assertEqual(spec["feature_ids"], list(range(388, 397)))
        self.assertEqual(spec["module"], "text_overlays.py")
        self.assertIsNone(spec["tests"])
        self.assertEqual(spec["extra"], {
            "reconstructed": True,
            "reconstructed_from": ["slices-150.json#45",
                                   "agents/agent-45.json",
                                   "text_overlays.py"]})
        self.assertEqual([t["label_fr"] for t in spec["tools"]],
                         [f["name"] for f in SLICE_45["features"]])
        for tool in spec["tools"]:
            self.assertEqual(tool["parameters"], {})
            self.assertEqual(tool["extra"]["parameters_status"],
                             "non_specifie")
            self.assertIsNone(tool["approval"])
            self.assertIsNone(tool["engine"])
            self.assertEqual(tool["ai_tool_raw"], tool["name"])
        self.assertEqual(normalize_spec(spec), spec)  # point fixe

    def test_reconstruction_skills_liste(self):
        slice_liste = {k: v for k, v in SLICE_45.items()
                       if k not in ("skill", "skill2")}
        slice_liste["skills"] = ["video-sound-design", "critic-loop"]
        spec = reconstruct_agent_045(slice_liste, REPORT_45)
        self.assertEqual(spec["skills"],
                         ["video-sound-design", "critic-loop"])
        slice_liste["skill"] = "autre"
        with self.assertRaises(SpecConflictError):
            reconstruct_agent_045(slice_liste, REPORT_45)

    def test_reconstruction_refuse_divergences(self):
        with self.assertRaises(SpecConflictError):  # id manquant
            reconstruct_agent_045(SLICE_45, REPORT_45[:-1])
        with self.assertRaises(SpecConflictError):  # doublon rapport
            reconstruct_agent_045(SLICE_45, REPORT_45 + [REPORT_45[0]])
        label_div = copy.deepcopy(REPORT_45)
        label_div[0]["name"] = "Autre libellé."
        with self.assertRaises(SpecConflictError):
            reconstruct_agent_045(SLICE_45, label_div)
        domaine_div = copy.deepcopy(REPORT_45)
        domaine_div[0]["domain"] = "Autre domaine"
        with self.assertRaises(SpecConflictError):
            reconstruct_agent_045(SLICE_45, domaine_div)
        slice_div = copy.deepcopy(SLICE_45)
        slice_div["features"][1]["domain"] = "Autre domaine"
        with self.assertRaises(SpecConflictError):
            reconstruct_agent_045(slice_div, REPORT_45)

    def test_reconstruction_erreurs_types(self):
        for slice_bad, report_bad in (
                ({"agent": 44, "features": []}, []),
                ({"agent": 45.0, "features": []}, []),
                ({"agent": 45, "skill": "a", "features": []}, []),
                (SLICE_45, []),
                ({"agent": 45, "features": SLICE_45["features"]},
                 REPORT_45)):  # skills absents : pas d'invention
            with self.assertRaises(SpecError):
                reconstruct_agent_045(slice_bad, report_bad)
        row_bad = copy.deepcopy(REPORT_45)
        row_bad[0]["ai_tool"] = "pas canonique"
        with self.assertRaises(SpecError):
            reconstruct_agent_045(SLICE_45, row_bad)
        row_bad = copy.deepcopy(REPORT_45)
        del row_bad[0]["status"]
        with self.assertRaises(SpecError):
            reconstruct_agent_045(SLICE_45, row_bad)

    def test_aucun_spec_reel_cree(self):
        spec_reel = (Path(__file__).resolve().parent.parent
                     / "agent_045" / "spec.json")
        self.assertFalse(spec_reel.exists(),
                         "agent_045/spec.json créé hors migration ?")


if __name__ == "__main__":
    unittest.main()
