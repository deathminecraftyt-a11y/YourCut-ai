"""Tests du prototype ``animation_alias_sim`` (simulation mémoire).

Corpus réel en lecture seule pour les preuves 1320/1151 ; corpus
synthétiques minimaux pour les refus fail-closed. Aucun fichier
écrit : l'empreinte des sources est vérifiée avant/après.
"""
import copy
import hashlib
import json
import pathlib
import unittest

from yourcut.catalogue.ai_tool_mapping_v2 import map_ai_tool
from yourcut.catalogue.animation_alias_sim import (
    ALIAS, RACINE, RENOMMAGES, SPEC_039, SimulationRefusee,
    charger_corpus, empreinte, restaurer, simuler,
)
from yourcut.catalogue.spec_normalizer_v2 import (
    SpecConflictError, normalize_spec,
)


def corpus_synthetique():
    """2 cibles + 337/338 sains ; spec 039 à 9 outils (7/8 = cibles)."""
    lignes = [
        {"id": 337, "ai_tool": "yourcut.animation.image"},
        {"id": 338, "ai_tool": "yourcut.animation.video"},
        {"id": 342, "ai_tool": "yourcut.animation.2d"},
        {"id": 343, "ai_tool": "yourcut.animation.3d"},
    ]
    noms = ["yourcut.depth.reconstruct", "yourcut.animation.text",
            "yourcut.animation.image", "yourcut.animation.video",
            "yourcut.animation.shape", "yourcut.animation.logo",
            "yourcut.animation.character", "yourcut.animation.2d",
            "yourcut.animation.3d"]
    specs = {SPEC_039: {"agent": 39,
                        "tools": [{"name": n} for n in noms]}}
    return lignes, specs


def simuler_synthetique(lignes, specs):
    return simuler(lignes, specs, total_rapports=4, total_outils_spec=9)


class TestConstantes(unittest.TestCase):
    def test_renommages_ids_342_343_pas_337_338(self):
        self.assertEqual(
            [(r.feature_id, r.ancien, r.nouveau, r.spec_index)
             for r in RENOMMAGES],
            [(342, "yourcut.animation.2d", "yourcut.animation_2d", 7),
             (343, "yourcut.animation.3d", "yourcut.animation_3d", 8)])
        self.assertEqual(ALIAS, {
            "yourcut.animation.2d": "yourcut.animation_2d",
            "yourcut.animation.3d": "yourcut.animation_3d"})


class TestCorpusReel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lignes, cls.specs = charger_corpus()
        cls.resultat = simuler(cls.lignes, cls.specs)

    def test_mapping_1318_avant_1320_apres(self):
        s = self.resultat.stats
        self.assertEqual(s["mapping_avant"],
                         {"total": 1320, "ok": 1318,
                          "non_ok_ids": [342, 343]})
        self.assertEqual(s["mapping_apres"],
                         {"total": 1320, "ok": 1320, "non_ok_ids": []})

    def test_spec_1149_avant_1151_apres_idempotente(self):
        s = self.resultat.stats
        self.assertEqual(s["spec_avant"]["specs"], 149)
        self.assertEqual(s["spec_avant"]["total"], 1151)
        self.assertEqual(s["spec_avant"]["nommes"], 1149)
        self.assertEqual(
            [x["ai_tool_raw"] for x in s["spec_avant"]["sans_nom"]],
            ["yourcut.animation.2d", "yourcut.animation.3d"])
        self.assertEqual(s["spec_apres"]["nommes"], 1151)
        self.assertEqual(s["spec_apres"]["sans_nom"], [])
        self.assertTrue(s["spec_idempotente"])

    def test_quatre_changements_seulement_337_338_intacts(self):
        self.assertEqual(len(self.resultat.changements), 4)
        self.assertEqual(
            {(c["surface"], c["feature_id"])
             for c in self.resultat.changements},
            {("rapport", 342), ("rapport", 343),
             ("spec", 342), ("spec", 343)})
        avant = {l["id"]: l for l in self.lignes}
        apres = {l["id"]: l for l in self.resultat.lignes}
        for ident in (337, 338):
            self.assertEqual(apres[ident], avant[ident])
        for ident in avant:
            if ident not in (342, 343):
                self.assertEqual(apres[ident], avant[ident])
        for chemin in self.specs:
            if chemin != SPEC_039:
                self.assertEqual(self.resultat.specs[chemin],
                                 self.specs[chemin])

    def test_alias_consignes_raw_preserve(self):
        apres = {l["id"]: l for l in self.resultat.lignes}
        self.assertEqual(apres[342]["ai_tool"], "yourcut.animation_2d")
        self.assertEqual(apres[342]["ai_tool_raw"], "yourcut.animation.2d")
        self.assertEqual(apres[343]["ai_tool"], "yourcut.animation_3d")
        self.assertEqual(apres[343]["ai_tool_raw"], "yourcut.animation.3d")
        # ai_tool_raw inséré juste après ai_tool, reste inchangé.
        cles = list(apres[342])
        self.assertEqual(cles[cles.index("ai_tool") + 1], "ai_tool_raw")
        outils = self.resultat.specs[SPEC_039]["tools"]
        self.assertEqual(outils[7]["name"], "yourcut.animation_2d")
        self.assertEqual(outils[8]["name"], "yourcut.animation_3d")
        self.assertEqual(
            [(a["alias"], a["canonique"], a["expose_mcp"])
             for a in self.resultat.alias],
            [("yourcut.animation.2d", "yourcut.animation_2d", False),
             ("yourcut.animation.3d", "yourcut.animation_3d", False)])

    def test_aucune_collision_avant(self):
        # Nouveaux noms absents de toutes les surfaces avant renommage.
        self.assertFalse(any(
            l["ai_tool"] in ALIAS.values() for l in self.lignes))
        outils_mapping = set()
        for ligne in self.lignes:
            m = map_ai_tool(ligne["ai_tool"])
            outils_mapping |= set(m.tools) | set(m.mentioned_tools)
        self.assertNotIn("animation_2d", outils_mapping)
        self.assertNotIn("animation_3d", outils_mapping)
        for spec in self.specs.values():
            for outil in normalize_spec(copy.deepcopy(spec))["tools"]:
                self.assertNotIn(outil["name"], ALIAS.values())
                self.assertNotIn(outil["ai_tool_raw"], ALIAS.values())

    def test_entrees_non_mutees_sources_intactes(self):
        lignes, specs = charger_corpus()
        avant = empreinte({"lignes": lignes, "specs": specs})
        sources = [RACINE / "docs/catalogue/agents/agent-039.json",
                   RACINE / SPEC_039]
        hashes = [hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in sources]
        simuler(lignes, specs)
        self.assertEqual(empreinte({"lignes": lignes, "specs": specs}),
                         avant)
        self.assertEqual(
            [hashlib.sha256(p.read_bytes()).hexdigest() for p in sources],
            hashes)

    def test_rollback_exact(self):
        lignes_rb, specs_rb = restaurer(self.resultat.lignes,
                                        self.resultat.specs)
        self.assertEqual(lignes_rb, self.lignes)
        self.assertEqual(specs_rb, self.specs)
        # Ordre des clés restauré aussi (ai_tool_raw retiré).
        for avant, apres in zip(self.lignes, lignes_rb):
            self.assertEqual(list(apres), list(avant))
        self.assertEqual(
            empreinte({"lignes": lignes_rb, "specs": specs_rb}),
            self.resultat.stats["empreinte_avant"])
        self.assertNotEqual(self.resultat.stats["empreinte_avant"],
                            self.resultat.stats["empreinte_apres"])

    def test_idempotence_second_passage_noop(self):
        second = simuler(self.resultat.lignes, self.resultat.specs)
        self.assertTrue(second.deja_migre)
        self.assertEqual(second.changements, ())
        self.assertEqual(second.lignes, self.resultat.lignes)
        self.assertEqual(second.specs, self.resultat.specs)
        self.assertEqual(second.stats["mapping_avant"]["ok"], 1320)
        self.assertEqual(second.stats["spec_avant"]["nommes"], 1151)

    def test_to_dict_json_strict(self):
        texte = json.dumps(self.resultat.to_dict(), allow_nan=False)
        self.assertIn("animation_2d", texte)


class TestSynthetique(unittest.TestCase):
    def test_simulation_et_rollback(self):
        lignes, specs = corpus_synthetique()
        resultat = simuler_synthetique(lignes, specs)
        self.assertEqual(len(resultat.changements), 4)
        self.assertEqual(resultat.stats["mapping_avant"]["ok"], 2)
        self.assertEqual(resultat.stats["mapping_apres"]["ok"], 4)
        self.assertEqual(resultat.stats["spec_avant"]["nommes"], 7)
        self.assertEqual(resultat.stats["spec_apres"]["nommes"], 9)
        lignes_rb, specs_rb = restaurer(resultat.lignes, resultat.specs)
        self.assertEqual((lignes_rb, specs_rb), (lignes, specs))

    def test_refus_collision_nouveau_nom_preexistant(self):
        lignes, specs = corpus_synthetique()
        lignes[0]["ai_tool"] = "yourcut.animation_2d"
        with self.assertRaises(SimulationRefusee) as ctx:
            simuler_synthetique(lignes, specs)
        self.assertEqual(ctx.exception.code, "collision")

    def test_refus_collision_spec(self):
        lignes, specs = corpus_synthetique()
        specs["yourcut/catalogue/agent_001/spec.json"] = {
            "agent": 1, "tools": [{"name": "yourcut.animation_3d"}]}
        with self.assertRaises(SimulationRefusee) as ctx:
            simuler(lignes, specs, total_rapports=4, total_outils_spec=10)
        self.assertEqual(ctx.exception.code, "collision")

    def test_refus_cible_337_338_au_lieu_de_342(self):
        # Le piège de l'audit : anciens noms portés par 337/338.
        lignes, specs = corpus_synthetique()
        lignes[0]["ai_tool"] = "yourcut.animation.2d"
        lignes[2]["ai_tool"] = "yourcut.animation.image"
        with self.assertRaises(SimulationRefusee) as ctx:
            simuler_synthetique(lignes, specs)
        self.assertEqual(ctx.exception.code, "cible_inattendue")

    def test_refus_spec_desynchronisee(self):
        lignes, specs = corpus_synthetique()
        specs[SPEC_039]["tools"][7]["name"] = "yourcut.animation_2d"
        with self.assertRaises(SimulationRefusee) as ctx:
            simuler_synthetique(lignes, specs)
        self.assertEqual(ctx.exception.code, "spec_desynchronisee")

    def test_refus_etat_partiel(self):
        lignes, specs = corpus_synthetique()
        lignes[2]["ai_tool"] = "yourcut.animation_2d"
        lignes[2]["ai_tool_raw"] = "yourcut.animation.2d"
        with self.assertRaises(SimulationRefusee) as ctx:
            simuler_synthetique(lignes, specs)
        self.assertEqual(ctx.exception.code, "etat_partiel")

    def test_refus_totaux(self):
        lignes, specs = corpus_synthetique()
        with self.assertRaises(SimulationRefusee) as ctx:
            simuler(lignes, specs)  # totaux réels 1320/1151 attendus
        self.assertEqual(ctx.exception.code, "total_rapports")

    def test_refus_rollback_incoherent(self):
        lignes, specs = corpus_synthetique()
        resultat = simuler_synthetique(lignes, specs)
        resultat.lignes[2]["ai_tool_raw"] = "yourcut.autre"
        with self.assertRaises(SimulationRefusee) as ctx:
            restaurer(resultat.lignes, resultat.specs)
        self.assertEqual(ctx.exception.code, "rollback_incoherent")

    def test_spec_raw_ancien_refuse_par_normaliseur_v2(self):
        # Limite documentée : ai_tool_raw=ancien + nouveau nom dans la
        # spec = conflit normaliseur v2 ; l'alias reste donc externe
        # à la spec simulée (table + ai_tool_raw du rapport).
        _, specs = corpus_synthetique()
        spec = copy.deepcopy(specs[SPEC_039])
        spec["tools"][7]["name"] = "yourcut.animation_2d"
        spec["tools"][7]["ai_tool_raw"] = "yourcut.animation.2d"
        with self.assertRaises(SpecConflictError):
            normalize_spec(spec)


if __name__ == "__main__":
    unittest.main()
