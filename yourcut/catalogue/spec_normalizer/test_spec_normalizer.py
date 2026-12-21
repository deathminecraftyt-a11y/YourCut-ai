"""Tests du normaliseur spec.json v1 : fixtures synthétiques.

Aucun spec réel n'est lu ni modifié ; la mesure sur les 149 spec réels
est une preuve manuelle consignée dans
``docs/catalogue/spec-normalizer-prototype.md``. Seul contact disque :
vérifier que ``agent_045/spec.json`` n'a pas été créé par ce prototype
(à retirer le jour où la migration le créera pour de bon).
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


class TestAlias(unittest.TestCase):
    def test_skill_skill2(self):
        out = normalize_spec({"agent": 17, "skill": "a", "skill2": "b"})
        self.assertEqual(out["skills"], ["a", "b"])
        self.assertEqual(out["schema_version"], 1)

    def test_skills_lus_source_dans_extra(self):
        out = normalize_spec({"agent": 36, "skills_lus": ["x", "y"]})
        self.assertEqual(out["skills"], ["x", "y"])
        self.assertEqual(out["extra"], {"skills_source": "skills_lus"})

    def test_alias_racine_fr(self):
        out = normalize_spec({
            "agent": 24, "domaine": "D", "note_fr": "n",
            "regles": ["r1"], "ids": [3, 4],
            "security_note": "s", "non_verifie": ["u"],
        })
        self.assertEqual(out["domain"], "D")
        self.assertEqual(out["notes"], ["n"])
        self.assertEqual(out["rules"], ["r1"])
        self.assertEqual(out["feature_ids"], [3, 4])
        self.assertEqual(out["security"], ["s"])
        self.assertEqual(out["unverified"], ["u"])

    def test_rules_dict_et_str_preserves(self):
        self.assertEqual(normalize_spec(
            {"agent": 1, "rules": {"a": 1}})["rules"], {"a": 1})
        self.assertEqual(normalize_spec(
            {"agent": 1, "rules": "seule"})["rules"], ["seule"])

    def test_domains_vers_extra_pas_de_choix(self):
        out = normalize_spec({"agent": 1, "domains": ["A", "B"]})
        self.assertIsNone(out["domain"])
        self.assertEqual(out["extra"]["domains"], ["A", "B"])

    def test_outils_dict_indexe(self):
        out = normalize_spec({"agent": 36, "outils": {
            "309": {"name": "yourcut.mask.ai_rotoscope",
                    "params": {"asset_id": {"type": "string"}}}}})
        tool = out["tools"][0]
        self.assertEqual(tool["feature_id"], 309)
        self.assertEqual(tool["parameters"],
                         {"asset_id": {"type": "string"}})
        self.assertEqual(out["feature_ids"], [309])

    def test_alias_outil(self):
        out = normalize_spec({"agent": 1, "tools": [{
            "feature": 150, "name": "yourcut.timeline_snap_set",
            "params": {"enabled": "bool"}, "state": "existing",
            "moteur": "filmcraft", "contraintes": ["asset_id"],
            "approbation": "plan"}]})
        tool = out["tools"][0]
        self.assertEqual(tool["feature_id"], 150)
        self.assertEqual(tool["parameters"], {"enabled": "bool"})
        self.assertEqual(tool["status"], "existing")
        self.assertEqual(tool["engine"], "filmcraft")
        self.assertEqual(tool["constraints"], ["asset_id"])
        self.assertEqual(tool["approval"], "plan")

    def test_approval_required_bool(self):
        out = normalize_spec({"agent": 1, "tools": [{
            "name": "yourcut.x", "approval_required": True}]})
        tool = out["tools"][0]
        self.assertEqual(tool["approval"], "required")
        self.assertEqual(tool["extra"]["approval_required"], True)

    def test_nom_absent_tool_et_libelle_fr(self):
        out = normalize_spec({"agent": 17, "tools": [
            {"feature_id": 141, "feature_name": "Découpage précis.",
             "tool": "yourcut.clip_split_frame"},
            {"feature_id": 142, "name": "Découpage au timecode.",
             "ai_tool": "yourcut.clip_split_timecode"},
            {"feature_id": 143, "name": "Libellé seul."},
        ]})
        self.assertEqual(out["tools"][0]["name"],
                         "yourcut.clip_split_frame")
        self.assertEqual(out["tools"][0]["label_fr"], "Découpage précis.")
        self.assertEqual(out["tools"][1]["name"],
                         "yourcut.clip_split_timecode")
        self.assertEqual(out["tools"][1]["label_fr"],
                         "Découpage au timecode.")
        self.assertIsNone(out["tools"][2]["name"])  # rien d'inventé
        self.assertEqual(out["tools"][2]["label_fr"], "Libellé seul.")

    def test_nom_annote_agent051(self):
        raw_name = "yourcut.color_update sections.wheels (propose)"
        out = normalize_spec({"agent": 51, "features": [{
            "id": 441, "name": "Roues chromatiques.",
            "status": "codee_non_prouvee",
            "ai_tool": {"name": raw_name, "approval": "plan"}}]})
        tool = out["tools"][0]
        self.assertEqual(tool["name"], "yourcut.color_update")
        self.assertEqual(tool["ai_tool_raw"], raw_name)
        self.assertEqual(tool["extra"]["ai_tool_note"],
                         "sections.wheels (propose)")
        self.assertEqual(tool["label_fr"], "Roues chromatiques.")
        self.assertEqual(tool["status"], "codee_non_prouvee")

    def test_feature_str_libelle_int_id(self):
        # Cas réels : feature str + feature_id (agent_007, 71 items),
        # feature int seul (agent_018, 9 items), security dict (041).
        out = normalize_spec({"agent": 7, "security": {"asset_id_only": True},
                              "tools": [
            {"feature_id": 53, "feature": "Importer des fichiers AAF.",
             "name": "yourcut.import_aaf"},
            {"feature": 150, "name": "yourcut.timeline_snap_set"},
        ]})
        self.assertEqual(out["security"], {"asset_id_only": True})
        self.assertEqual(out["tools"][0]["label_fr"],
                         "Importer des fichiers AAF.")
        self.assertEqual(out["tools"][0]["feature_id"], 53)
        self.assertEqual(out["tools"][1]["feature_id"], 150)
        self.assertIsNone(out["tools"][1]["label_fr"])

    def test_segment_numerique_a_trancher(self):
        out = normalize_spec({"agent": 39, "tools": [
            {"name": "yourcut.animation.2d"}]})
        tool = out["tools"][0]
        self.assertIsNone(tool["name"])       # alias 2d non décidé
        self.assertIsNone(tool["label_fr"])   # pas un libellé français
        self.assertEqual(tool["ai_tool_raw"], "yourcut.animation.2d")
        self.assertEqual(tool["extra"]["ai_tool_note"], "a_trancher")

    def test_features_variantes(self):
        out = normalize_spec({"agent": 4, "features": [
            27,
            {"id": 28, "name": "Sans outil.", "domain": "D",
             "status": "a_creer"},
            {"id": 29, "tools": [{"name": "yourcut.a"},
                                 {"name": "yourcut.b"}]},
            {"id": 30, "tool": {"name": "yourcut.c", "motor": "ffmpeg"}},
        ]})
        self.assertEqual(out["feature_ids"], [27, 28, 29, 30])
        sans_outil = out["tools"][0]
        self.assertIsNone(sans_outil["name"])
        self.assertEqual(sans_outil["label_fr"], "Sans outil.")
        self.assertEqual(sans_outil["extra"]["feature_domain"], "D")
        self.assertEqual([t["name"] for t in out["tools"][1:]],
                         ["yourcut.a", "yourcut.b", "yourcut.c"])
        self.assertEqual(out["tools"][-1]["engine"], "ffmpeg")


class TestExtraPreserve(unittest.TestCase):
    def test_cles_inconnues_verbatim(self):
        raw = {"agent": 9, "branched": True, "zone": "z",
               "planner": {"steps": [1, {"deep": None}]},
               "tools": [{"name": "yourcut.x", "ux": {"hover": True},
                          "description_fr": "desc"}]}
        out = normalize_spec(raw)
        self.assertEqual(out["extra"], {
            "branched": True, "zone": "z",
            "planner": {"steps": [1, {"deep": None}]}})
        self.assertEqual(out["tools"][0]["extra"],
                         {"ux": {"hover": True},
                          "description_fr": "desc"})

    def test_entree_non_mutee_et_copie_profonde(self):
        raw = {"agent": 9, "planner": {"steps": [1]}}
        snapshot = copy.deepcopy(raw)
        out = normalize_spec(raw)
        out["extra"]["planner"]["steps"].append(2)
        self.assertEqual(raw, snapshot)

    def test_idempotence(self):
        raw = {"agent": 51, "note": "n", "skill": "a", "skill2": "b",
               "features": [{"id": 441, "name": "Roues.",
                             "ai_tool": {
                                 "name": "yourcut.color_update x (p)",
                                 "approval_required": False}}],
               "inconnu": [1, 2]}
        once = normalize_spec(raw)
        self.assertEqual(normalize_spec(once), once)


class TestConflits(unittest.TestCase):
    def assertConflit(self, raw):
        with self.assertRaises(SpecConflictError):
            normalize_spec(raw)

    def test_alias_racine_co_presents(self):
        for raw in ({"agent": 1, "note": "a", "notes": "b"},
                    {"agent": 1, "rules": [], "regles": []},
                    {"agent": 1, "domain": "A", "domaine": "B"},
                    {"agent": 1, "ids": [1], "feature_ids": [1]},
                    {"agent": 1, "skills": [], "skill": "a"},
                    {"agent": 1, "skill2": "orphelin"},
                    {"agent": 1, "security": [], "security_notes": []},
                    {"agent": 1, "tools": [], "outils": []}):
            self.assertConflit(raw)

    def test_alias_outil_co_presents(self):
        for tool in ({"name": "yourcut.x", "params": {},
                      "parameters": {}},
                     {"name": "yourcut.x", "status": "a", "state": "b"},
                     {"name": "yourcut.x", "engine": "a", "moteur": "b"},
                     {"name": "yourcut.x", "approval": "plan",
                      "approval_required": True},
                     {"name": "yourcut.x", "tool": "yourcut.y"},
                     {"feature_id": 1, "feature": 1,
                      "name": "yourcut.x"}):
            self.assertConflit({"agent": 1, "tools": [tool]})

    def test_feature_id_divergent(self):
        self.assertConflit({"agent": 1, "tools": {
            "10": {"feature_id": 11, "name": "yourcut.x"}}})
        self.assertConflit({"agent": 1, "features": [{
            "id": 10, "ai_tool": {"feature_id": 11,
                                  "name": "yourcut.x"}}]})

    def test_extra_collision(self):
        self.assertConflit({"agent": 1, "zone": "a",
                            "extra": {"zone": "b"}})

    def test_erreurs_schema(self):
        for raw in ({"skills": []},               # agent absent
                    {"agent": "45"},              # agent non int
                    {"agent": True},              # bool n'est pas un id
                    {"agent": 1, "schema_version": 2},
                    {"agent": 1, "tools": "pas-une-liste"},
                    {"agent": 1, "features": [{"name": "sans id"}]}):
            with self.assertRaises(SpecError):
                normalize_spec(raw)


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
    {"id": fid, "name": label, "status": status, "ai_tool": tool,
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
        self.assertEqual(spec["skills"],
                         ["video-sound-design", "critic-loop"])
        self.assertEqual(spec["feature_ids"], list(range(388, 397)))
        self.assertEqual(spec["module"], "text_overlays.py")
        self.assertEqual(spec["extra"], {"reconstructed": True})
        for tool in spec["tools"]:
            self.assertEqual(tool["parameters"], {})
            self.assertEqual(tool["extra"]["parameters_status"],
                             "non_specifie")
            self.assertIsNone(tool["approval"])
            self.assertIsNone(tool["engine"])
        self.assertEqual(normalize_spec(spec), spec)  # point fixe

    def test_reconstruction_refuse_divergence(self):
        with self.assertRaises(SpecConflictError):
            reconstruct_agent_045(SLICE_45, REPORT_45[:-1])
        with self.assertRaises(SpecError):
            reconstruct_agent_045({"agent": 44, "features": []}, [])

    def test_aucun_spec_reel_cree(self):
        # Prototype mémoire seulement : le vrai fichier reste absent
        # jusqu'à la migration décidée séparément (plan §3.4).
        spec_reel = (Path(__file__).resolve().parent.parent
                     / "agent_045" / "spec.json")
        self.assertFalse(spec_reel.exists(),
                         "agent_045/spec.json créé hors migration ?")


if __name__ == "__main__":
    unittest.main()
