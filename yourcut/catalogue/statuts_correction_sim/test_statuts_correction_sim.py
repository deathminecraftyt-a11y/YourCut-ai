"""Tests du simulateur dry-run correction statuts (logique pure).

Mode réel optionnel, lecture seule :
``YOURCUT_CATALOGUE_REEL=1 python3 -m unittest
yourcut.catalogue.statuts_correction_sim.test_statuts_correction_sim``
— vérifie totaux 16/854/82, golden builder v2 avant/après, diff des
6 JSON, rollback byte-pour-byte, et SHA256 de ``MATRICE-1320.md`` + des
6 JSON inchangés avant/après (aucune écriture).
"""

from __future__ import annotations

import hashlib
import json
import os
import unittest
from pathlib import Path

from yourcut.catalogue.statuts_correction_sim import (
    CORRECTIONS,
    FICHIERS_TOUCHES,
    IDS_PROUVEES_APRES,
    TOTAUX_APRES,
    TOTAUX_AVANT,
    appliquer_inverse,
    rollback,
    simuler_correction,
)

# Golden builder v2 du catalogue réel, 2026-12-21 (renommage canonique en
# mémoire seulement). Avant = golden déjà figé par matrix-builder-v2.md ;
# après = golden attendu si le coordinateur applique le lot tel quel.
GOLDEN_AVANT_SHA256 = "9aae9569c69de70534c7323c0ae1691d23da6e84bb5302d267334358605a5853"
GOLDEN_APRES_SHA256 = "e6f76beac2a85e28f5b60c9d96ff338d1e75c306fe351698e9863d3c50c4d89c"
MATRICE_SHA256 = "822684afb004ce2207759c7788c12490e76e830ae6232ae1e3613ff571e53521"


def _ligne(correction):
    return {
        "id": correction.id,
        "domain": "1. Domaine test",
        "name": f"Fonctionnalité {correction.id}.",
        "status": correction.status_avant,
        "evidence": f"preuve moteur id {correction.id}",
        "ai_tool": correction.ai_tool_avant,
        "next_action": f"ancienne action id {correction.id}",
        "created_files": [],
    }


def _fixture():
    """6 fichiers touchés (9 cibles) + 1 fichier hors lot, format réel."""
    par_fichier = {}
    for correction in CORRECTIONS:
        par_fichier.setdefault(correction.fichier, []).append(_ligne(correction))
    fichiers = {}
    for nom, lignes in par_fichier.items():
        texte = json.dumps(lignes, ensure_ascii=False, indent=2)
        # Mélange volontaire : agent-060/63/094 réels n'ont pas de \n final.
        fichiers[nom] = texte if nom in ("agent-060.json", "agent-63.json", "agent-094.json") else texte + "\n"
    hors_lot = [{
        "id": 999, "domain": "1. Domaine test", "name": "Hors lot.",
        "status": "codee_non_prouvee", "evidence": "preuve", "ai_tool": "yourcut.x",
        "next_action": "rien", "created_files": [],
    }]
    fichiers["agent-002.json"] = json.dumps(hors_lot, ensure_ascii=False, indent=2) + "\n"
    return fichiers


def _simuler(fichiers, **kwargs):
    kwargs.setdefault("totaux_apres_attendus", None)
    kwargs.setdefault("ids_prouvees_apres_attendus", None)
    return simuler_correction(fichiers, **kwargs)


def _par_id(texte):
    return {ligne["id"]: ligne for ligne in json.loads(texte)}


class TestLotSynthetique(unittest.TestCase):
    def test_lot_complet_7_retrogradations_2_renommages(self):
        fichiers = _fixture()
        r = _simuler(fichiers)
        self.assertTrue(r.ok, [e.vers_dict() for e in r.erreurs])
        # 31 changements : 7 status + 8 ai_tool + 7 evidence + 9 next_action.
        self.assertEqual(len(r.changements), 31)
        par_champ = {}
        for c in r.changements:
            par_champ[c.champ] = par_champ.get(c.champ, 0) + 1
        self.assertEqual(par_champ, {"status": 7, "ai_tool": 8, "evidence": 7, "next_action": 9})
        statuts = {c.id: c.apres for c in r.changements if c.champ == "status"}
        self.assertEqual(
            statuts,
            {73: "codee_non_prouvee", 528: "codee_non_prouvee", 553: "codee_non_prouvee",
             819: "codee_non_prouvee", 771: "moteur_separe", 772: "moteur_separe",
             773: "moteur_separe"},
        )
        # Renommages : statut inchangé, nom réel branché.
        self.assertEqual(_par_id(r.fichiers_corriges["agent-001.json"])[2]["ai_tool"], "yourcut.project_get")
        self.assertEqual(_par_id(r.fichiers_corriges["agent-001.json"])[2]["status"], "disponible_prouvee_ia")
        self.assertEqual(_par_id(r.fichiers_corriges["agent-009.json"])[74]["ai_tool"], "yourcut.qa_report")
        self.assertEqual(_par_id(r.fichiers_corriges["agent-009.json"])[74]["status"], "disponible_prouvee_ia")
        # Evidence appendée, jamais effacée ; ids 2/74 evidence inchangée.
        for correction in CORRECTIONS:
            ligne = _par_id(r.fichiers_corriges[correction.fichier])[correction.id]
            if correction.evidence_suffixe:
                self.assertTrue(ligne["evidence"].startswith(f"preuve moteur id {correction.id}"))
                self.assertTrue(ligne["evidence"].endswith(correction.evidence_suffixe))
            else:
                self.assertEqual(ligne["evidence"], f"preuve moteur id {correction.id}")
            self.assertEqual(ligne["next_action"], correction.next_action_apres)
        # Delta de totaux de la fixture : 9 prouvées -> 2, +4 codee, +3 moteur.
        self.assertEqual(r.totaux_avant["disponible_prouvee_ia"], 9)
        self.assertEqual(r.totaux_apres["disponible_prouvee_ia"], 2)
        self.assertEqual(r.totaux_apres["codee_non_prouvee"], 5)  # 4 + hors lot
        self.assertEqual(r.totaux_apres["moteur_separe"], 3)
        self.assertEqual(r.ids_prouvees_apres, (2, 74))

    def test_diff_limite_aux_6_json_et_hors_lot_intact(self):
        fichiers = _fixture()
        r = _simuler(fichiers)
        self.assertTrue(r.ok)
        self.assertIs(r.fichiers_corriges["agent-002.json"], fichiers["agent-002.json"])
        for nom in FICHIERS_TOUCHES:
            self.assertNotEqual(r.fichiers_corriges[nom], fichiers[nom])
            self.assertIn(f"a/docs/catalogue/agents/{nom}", r.diff_unifie)
            self.assertIn(f"b/docs/catalogue/agents/{nom}", r.diff_unifie)
        self.assertNotIn("agent-002.json", r.diff_unifie)
        # Format préservé : présence/absence du \n final comme l'original.
        for nom in FICHIERS_TOUCHES:
            self.assertEqual(
                r.fichiers_corriges[nom].endswith("\n"), fichiers[nom].endswith("\n"), nom
            )

    def test_rollback_et_inverse_byte_pour_byte(self):
        fichiers = _fixture()
        r = _simuler(fichiers)
        self.assertTrue(r.ok)
        self.assertEqual(rollback(r), fichiers)
        self.assertEqual(appliquer_inverse(r), fichiers)

    def test_refus_si_lot_deja_applique(self):
        r = _simuler(_fixture())
        self.assertTrue(r.ok)
        r2 = _simuler(r.fichiers_corriges)
        self.assertFalse(r2.ok)
        self.assertIsNone(r2.fichiers_corriges)
        codes = {e.code for e in r2.erreurs}
        self.assertIn("status_avant_inattendu", codes)
        self.assertIn("ai_tool_avant_inattendu", codes)
        with self.assertRaises(ValueError):
            appliquer_inverse(r2)

    def test_refus_derive_ai_tool_et_status(self):
        for champ, valeur in (("ai_tool", "yourcut.autre"), ("status", "a_creer")):
            fichiers = _fixture()
            lignes = json.loads(fichiers["agent-88.json"])
            lignes[0][champ] = valeur
            fichiers["agent-88.json"] = json.dumps(lignes, ensure_ascii=False, indent=2) + "\n"
            r = _simuler(fichiers)
            self.assertFalse(r.ok, champ)
            self.assertIsNone(r.fichiers_corriges)
            self.assertTrue(any(e.id == 771 and e.champ == champ for e in r.erreurs))

    def test_refus_cible_manquante_double_ou_mauvais_fichier(self):
        fichiers = _fixture()
        del fichiers["agent-094.json"]
        self.assertFalse(_simuler(fichiers).ok)

        fichiers = _fixture()
        fichiers["agent-002.json"] = fichiers["agent-094.json"]  # id 819 en double
        r = _simuler(fichiers)
        self.assertFalse(r.ok)
        self.assertTrue(any(e.code == "cible_absente_ou_double" and e.id == 819 for e in r.erreurs))

        fichiers = _fixture()
        fichiers["agent-002.json"], fichiers["agent-094.json"] = (
            fichiers["agent-094.json"], fichiers["agent-002.json"],
        )
        r = _simuler(fichiers)
        self.assertFalse(r.ok)
        self.assertTrue(any(e.code == "fichier_inattendu" and e.id == 819 for e in r.erreurs))

    def test_refus_entrees_absurdes_sans_crash(self):
        for entree in (None, {}, [], "texte", {"agent-001.json": 42},
                       {"agent-001.json": "{cassé"}, {"agent-001.json": "{}"}):
            r = _simuler(entree)
            self.assertFalse(r.ok, repr(entree))
            self.assertIsNone(r.fichiers_corriges)

    def test_refus_golden_si_tranches_invalides(self):
        r = simuler_correction(
            _fixture(), "{tranches cassées",
            totaux_apres_attendus=None, ids_prouvees_apres_attendus=None,
        )
        self.assertFalse(r.ok)
        self.assertIsNone(r.fichiers_corriges)
        self.assertTrue(any(e.code.startswith("builder_v2_") for e in r.erreurs))

    def test_resume_serialisable(self):
        r = _simuler(_fixture())
        resume = json.loads(json.dumps(r.resume(), ensure_ascii=False))
        self.assertTrue(resume["ok"])
        self.assertEqual(resume["nb_changements"], 31)
        self.assertEqual(resume["fichiers_touches"], list(FICHIERS_TOUCHES))


@unittest.skipUnless(
    os.environ.get("YOURCUT_CATALOGUE_REEL") == "1",
    "catalogue réel : définir YOURCUT_CATALOGUE_REEL=1 (lecture seule)",
)
class TestCatalogueReel(unittest.TestCase):
    def test_dry_run_reel_sans_ecriture(self):
        racine = Path(__file__).resolve().parents[3]
        agents = racine / "docs" / "catalogue" / "agents"
        matrice = racine / "docs" / "catalogue" / "MATRICE-1320.md"

        def sha(chemin):
            return hashlib.sha256(chemin.read_bytes()).hexdigest()

        hash_avant = {nom: sha(agents / nom) for nom in FICHIERS_TOUCHES}
        self.assertEqual(sha(matrice), MATRICE_SHA256)

        fichiers = {p.name: p.read_text(encoding="utf-8") for p in sorted(agents.glob("*.json"))}
        self.assertEqual(len(fichiers), 150)
        tranches = (racine / "docs" / "catalogue" / "slices-150.json").read_text(encoding="utf-8")
        r = simuler_correction(fichiers, tranches)

        self.assertTrue(r.ok, [e.vers_dict() for e in r.erreurs])
        self.assertEqual(r.totaux_avant, TOTAUX_AVANT)
        self.assertEqual(r.totaux_apres, TOTAUX_APRES)
        self.assertEqual(r.ids_prouvees_apres, IDS_PROUVEES_APRES)
        self.assertEqual(len(r.changements), 31)
        self.assertEqual(r.golden_avant.sha256, GOLDEN_AVANT_SHA256)
        self.assertEqual(r.golden_apres.sha256, GOLDEN_APRES_SHA256)
        self.assertEqual(r.golden_apres.statuts, TOTAUX_APRES)
        self.assertEqual(rollback(r), fichiers)
        self.assertEqual(appliquer_inverse(r), fichiers)
        # Aucune écriture : matrice et 6 JSON byte-pour-byte inchangés.
        self.assertEqual(sha(matrice), MATRICE_SHA256)
        self.assertEqual({nom: sha(agents / nom) for nom in FICHIERS_TOUCHES}, hash_avant)


if __name__ == "__main__":
    unittest.main()
