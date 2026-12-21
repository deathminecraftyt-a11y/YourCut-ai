"""Tests ciblés de la porte d'intégration (entrées fictives étiquetées).

Lancement : python3 -m unittest \
    yourcut.catalogue.integration_gate_sim.test_integration_gate_sim
"""

from __future__ import annotations

import copy
import unittest

from .demo import SCENARIOS
from .gate import ETAPES_FINALES, evaluer_etat


def prouve(ref="fictif:ref"):
    return {"statut": "prouve", "preuve": ref}


def tout_prouve():
    return copy.deepcopy(SCENARIOS["4_tout_prouve_release_autorisee"])


class TestPorteIntegration(unittest.TestCase):
    def assertToutRefuse(self, verdict):
        self.assertEqual(
            verdict["autorisations"], {etape: False for etape in ETAPES_FINALES}
        )

    # --- chemins nominaux, dans l'ordre obligatoire -------------------
    def test_etat_vide_premiere_etape_decisions(self):
        v = evaluer_etat({})
        self.assertEqual(v["prochaine_etape_autorisee"], "obtenir_decisions_p0_immediates")
        self.assertToutRefuse(v)
        self.assertEqual(len(v["bloquants"]), 8)
        for etape in ETAPES_FINALES:
            self.assertIn(etape, v["refus_explicites"])

    def test_tout_prouve_release_seule_autorisee(self):
        v = evaluer_etat(tout_prouve())
        self.assertEqual(v["prochaine_etape_autorisee"], "release_publique")
        self.assertEqual(
            v["autorisations"],
            {"release_publique": True, "mcp_quantum_unique": False, "short_officiel": False},
        )
        # MCP et Short explicitement refusés : la release manque avant eux.
        self.assertEqual(v["refus_explicites"]["mcp_quantum_unique"], ["release_publique"])
        self.assertEqual(
            v["refus_explicites"]["short_officiel"],
            ["release_publique", "mcp_quantum_unique"],
        )

    def test_release_faite_mcp_autorise_short_refuse(self):
        etat = tout_prouve()
        etat["release_publique"] = prouve()
        v = evaluer_etat(etat)
        self.assertEqual(v["prochaine_etape_autorisee"], "mcp_quantum_unique")
        self.assertTrue(v["autorisations"]["mcp_quantum_unique"])
        self.assertFalse(v["autorisations"]["short_officiel"])
        self.assertEqual(v["refus_explicites"]["short_officiel"], ["mcp_quantum_unique"])
        self.assertEqual(v["deja_declare_fait"], ["release_publique"])

    def test_mcp_fait_short_autorise(self):
        etat = tout_prouve()
        etat["release_publique"] = prouve()
        etat["mcp_quantum_unique"] = prouve()
        v = evaluer_etat(etat)
        self.assertEqual(v["prochaine_etape_autorisee"], "short_officiel")
        self.assertTrue(v["autorisations"]["short_officiel"])

    def test_tout_fait_aucune_etape(self):
        etat = tout_prouve()
        for etape in ETAPES_FINALES:
            etat[etape] = prouve()
        v = evaluer_etat(etat)
        self.assertEqual(v["prochaine_etape_autorisee"], "aucune_etape_restante_declaree")
        self.assertToutRefuse(v)
        self.assertEqual(v["refus_explicites"], {})

    # --- fail-closed sur chaque prérequis ------------------------------
    def test_chaque_prerequis_manquant_bloque_les_finales(self):
        for nom in tout_prouve():
            with self.subTest(prerequis=nom):
                etat = tout_prouve()
                del etat[nom]
                v = evaluer_etat(etat)
                self.assertToutRefuse(v)
                self.assertIn(nom, v["refus_explicites"]["release_publique"])
                self.assertIn(nom, v["refus_explicites"]["mcp_quantum_unique"])
                self.assertIn(nom, v["refus_explicites"]["short_officiel"])

    def test_declare_sans_preuve_ne_franchit_pas(self):
        etat = tout_prouve()
        etat["tests_complets"] = {"statut": "declare", "preuve": "fictif:affirme"}
        v = evaluer_etat(etat)
        self.assertEqual(v["prochaine_etape_autorisee"], "prouver_tests_complets")
        self.assertToutRefuse(v)

    def test_prouve_sans_reference_ne_franchit_pas(self):
        for preuve in (None, "", "   ", 42, "x" * 201, "ligne1\nligne2"):
            with self.subTest(preuve=repr(preuve)[:20]):
                etat = tout_prouve()
                etat["notices_licences"] = {"statut": "prouve", "preuve": preuve}
                v = evaluer_etat(etat)
                self.assertEqual(v["prochaine_etape_autorisee"], "prouver_notices_licences")
                self.assertToutRefuse(v)

    def test_statuts_non_prouves_bloquent(self):
        for statut in ("en_attente", "absent", "echoue"):
            with self.subTest(statut=statut):
                etat = tout_prouve()
                etat["gel_registre_noms"] = {"statut": statut}
                v = evaluer_etat(etat)
                self.assertEqual(v["prochaine_etape_autorisee"], "geler_registre_et_noms")

    def test_decision_en_attente_bloque_meme_si_prouve(self):
        etat = tout_prouve()
        etat["decisions_p0_immediates"]["decisions"]["P0-7"] = "en_attente"
        v = evaluer_etat(etat)
        self.assertEqual(v["prochaine_etape_autorisee"], "obtenir_decisions_p0_immediates")
        self.assertToutRefuse(v)

    def test_decisions_incompletes_bloquent(self):
        etat = tout_prouve()
        del etat["decisions_p0_immediates"]["decisions"]["P0-9"]
        v = evaluer_etat(etat)
        self.assertEqual(v["prochaine_etape_autorisee"], "obtenir_decisions_p0_immediates")

    def test_sauvegarde_dans_vm_bloque(self):
        for hors_vm in (False, None, 1, "oui"):
            with self.subTest(hors_vm=hors_vm):
                etat = tout_prouve()
                etat["sauvegarde_hors_vm"]["hors_vm"] = hors_vm
                v = evaluer_etat(etat)
                self.assertEqual(
                    v["prochaine_etape_autorisee"], "prouver_sauvegarde_hors_vm"
                )
                self.assertToutRefuse(v)

    def test_agent_loop_non_prouve_bloque_mcp(self):
        v = evaluer_etat(copy.deepcopy(SCENARIOS["3_tout_sauf_agent_loop"]))
        self.assertEqual(
            v["prochaine_etape_autorisee"], "prouver_agent_loop_approbation"
        )
        self.assertIn(
            "agent_loop_approbation", v["refus_explicites"]["mcp_quantum_unique"]
        )

    def test_premier_manquant_gagne_sans_saut(self):
        # Des prérequis tardifs prouvés ne sautent pas les premiers manquants.
        etat = tout_prouve()
        del etat["sauvegarde_hors_vm"]
        del etat["tests_complets"]
        v = evaluer_etat(etat)
        self.assertEqual(v["prochaine_etape_autorisee"], "prouver_sauvegarde_hors_vm")

    # --- formats invalides / adversariaux ------------------------------
    def test_etat_non_dict_refuse_tout(self):
        for etat in (None, [], "prouve", True, 1):
            with self.subTest(etat=repr(etat)):
                v = evaluer_etat(etat)
                self.assertEqual(v["prochaine_etape_autorisee"], "corriger_etat_declare")
                self.assertToutRefuse(v)

    def test_entree_mal_typee_bloque(self):
        for entree in (True, 1, "prouve", ["prouve"]):
            with self.subTest(entree=repr(entree)):
                etat = tout_prouve()
                etat["branchement_integration"] = entree
                v = evaluer_etat(etat)
                self.assertEqual(
                    v["prochaine_etape_autorisee"], "brancher_integration_hors_mcp"
                )

    def test_statut_booleen_ou_inconnu_bloque(self):
        for statut in (True, 1, "ok", "PROUVE"):
            with self.subTest(statut=repr(statut)):
                etat = tout_prouve()
                etat["preuves_release"] = {"statut": statut, "preuve": "fictif:x"}
                v = evaluer_etat(etat)
                self.assertEqual(
                    v["prochaine_etape_autorisee"], "prouver_release_candidate"
                )

    def test_cle_inconnue_refuse_tout(self):
        etat = tout_prouve()
        etat["tests_complet"] = prouve()  # faute de frappe simulée
        v = evaluer_etat(etat)
        self.assertEqual(v["prochaine_etape_autorisee"], "corriger_etat_declare")
        self.assertToutRefuse(v)

    def test_cle_inconnue_dans_entree_bloque(self):
        etat = tout_prouve()
        etat["tests_complets"]["hors_vm"] = True  # champ hors de sa zone
        v = evaluer_etat(etat)
        self.assertEqual(v["prochaine_etape_autorisee"], "prouver_tests_complets")

    def test_cle_sensible_refuse_sans_echo(self):
        etat = tout_prouve()
        etat["api_token"] = "valeur-qui-ne-doit-pas-sortir"
        v = evaluer_etat(etat)
        self.assertToutRefuse(v)
        self.assertNotIn("api_token", repr(v))
        self.assertNotIn("valeur-qui-ne-doit-pas-sortir", repr(v))

    def test_cle_sensible_dans_entree_bloque_sans_echo(self):
        etat = tout_prouve()
        etat["tests_complets"]["password"] = "valeur-qui-ne-doit-pas-sortir"
        v = evaluer_etat(etat)
        self.assertEqual(v["prochaine_etape_autorisee"], "prouver_tests_complets")
        self.assertNotIn("valeur-qui-ne-doit-pas-sortir", repr(v))

    # --- incohérences : finale déclarée sans prérequis -----------------
    def test_mcp_declare_sans_tests_incoherent(self):
        v = evaluer_etat(copy.deepcopy(SCENARIOS["6_incoherent_mcp_sans_tests"]))
        self.assertEqual(
            v["prochaine_etape_autorisee"],
            "corriger_incoherence_avant_toute_etape_finale",
        )
        self.assertToutRefuse(v)
        self.assertIn(
            "etape_finale_sans_prerequis:mcp_quantum_unique", v["incoherences"]
        )

    def test_short_sans_mcp_incoherent(self):
        etat = tout_prouve()
        etat["release_publique"] = prouve()
        etat["short_officiel"] = prouve()
        v = evaluer_etat(etat)
        self.assertToutRefuse(v)
        self.assertIn("etape_finale_sans_prerequis:short_officiel", v["incoherences"])

    def test_release_sans_decisions_incoherent(self):
        etat = {"release_publique": prouve()}
        v = evaluer_etat(etat)
        self.assertToutRefuse(v)
        self.assertIn("etape_finale_sans_prerequis:release_publique", v["incoherences"])

    # --- hygiène --------------------------------------------------------
    def test_etiquette_declare_non_verifie(self):
        self.assertEqual(
            evaluer_etat({})["etiquette"],
            "etat_declare_non_verifie_par_le_prototype",
        )

    def test_entree_non_mutee_et_deterministe(self):
        etat = tout_prouve()
        copie = copy.deepcopy(etat)
        v1 = evaluer_etat(etat)
        v2 = evaluer_etat(etat)
        self.assertEqual(etat, copie)
        self.assertEqual(v1, v2)

    def test_valeurs_entree_jamais_recopiees(self):
        etat = tout_prouve()
        etat["tests_complets"]["preuve"] = "reference-privee-fictive"
        v = evaluer_etat(etat)
        self.assertNotIn("reference-privee-fictive", repr(v))


if __name__ == "__main__":
    unittest.main()
