"""Tests du prototype d'alignement queue_manager <-> catalogue.

Fixtures synthétiques en mémoire (aucune E/S), plus un test réel
optionnel en lecture seule : ``YOURCUT_CATALOGUE_REEL=1``. Aucun test
n'écrit la queue réelle ; le test réel vérifie même que le SHA-256 de
``managers/queue.json`` est identique avant et après.
"""

import copy
import hashlib
import json
import os
import re
import unittest
from pathlib import Path

from yourcut.catalogue.queue_alignement import (
    QueueAlignementRefuseError,
    nom_canonique,
    regenerer_queue,
)

# Les 20 noms non paddés réels (mesure 2026-12-21).
NON_PADDES_REELS = [
    18, 22, 43, 44, 45, 51, 55, 63, 86, 87,
    88, 89, 90, 91, 92, 93, 95, 97, 98, 99,
]


def tranches_synthetiques():
    """150 tranches, ids globaux uniques (2 par agent)."""
    return [
        {"agent": n, "features": [{"id": 2 * n - 1}, {"id": 2 * n}]}
        for n in range(1, 151)
    ]


def rapport(agent):
    return json.dumps([{"id": 2 * agent - 1}, {"id": 2 * agent}])


def inventaire_complet():
    return {nom_canonique(n): rapport(n) for n in range(1, 151)}


def codes(resultat):
    return [e.code for e in resultat.erreurs]


class TestQueueComplete(unittest.TestCase):
    def test_150_sur_150_termines(self):
        resultat = regenerer_queue(inventaire_complet(),
                                   tranches_synthetiques())
        self.assertTrue(resultat.ok, resultat.resume())
        queue = resultat.exiger_valide()
        self.assertEqual(queue["agents_done"], 150)
        self.assertEqual(queue["agents_missing"], 0)
        self.assertEqual(queue["agents_invalid"], 0)
        self.assertEqual(len(queue["managers"]), 10)
        for i, manager in enumerate(queue["managers"]):
            self.assertEqual(manager["manager"], i + 1)
            self.assertEqual(manager["zone_agents"],
                             [15 * i + 1, 15 * i + 15])
            self.assertEqual(manager["done"],
                             list(range(15 * i + 1, 15 * i + 16)))
            self.assertEqual(manager["missing_reassigned_next"], [])
            self.assertEqual(manager["invalid_to_fix"], [])
            self.assertEqual(manager["next_task"], "audit qualité")

    def test_format_exact_queue_manager(self):
        queue = regenerer_queue(inventaire_complet(),
                                tranches_synthetiques()).queue
        self.assertEqual(list(queue),
                         ["managers", "agents_done", "agents_missing",
                          "agents_invalid"])
        self.assertEqual(
            list(queue["managers"][0]),
            ["manager", "zone_agents", "done", "missing_reassigned_next",
             "invalid_to_fix", "next_task"])
        json.dumps(queue)  # sérialisable tel quel

    def test_ordre_inventaire_sans_effet_et_entrees_non_mutees(self):
        inventaire = inventaire_complet()
        tranches = tranches_synthetiques()
        copie_inv, copie_tr = copy.deepcopy(inventaire), copy.deepcopy(tranches)
        melange = dict(reversed(list(inventaire.items())))
        a = regenerer_queue(inventaire, tranches)
        b = regenerer_queue(melange, list(reversed(tranches)))
        self.assertEqual(a.queue, b.queue)
        self.assertEqual(a.queue_sha256(), b.queue_sha256())
        self.assertEqual(inventaire, copie_inv)
        self.assertEqual(tranches, copie_tr)

    def test_formes_rapport_acceptees(self):
        inventaire = inventaire_complet()
        inventaire["agent-001.json"] = json.dumps(
            {"features": [{"id": 2}, {"id": 1}]})  # ordre indifférent
        inventaire["agent-002.json"] = json.dumps(
            {"entries": [{"id": 3}, {"id": 4}]})
        inventaire["agent-003.json"] = rapport(3).encode()  # bytes
        resultat = regenerer_queue(inventaire, tranches_synthetiques())
        self.assertEqual(resultat.queue["agents_done"], 150)


class TestEtatsLegitimes(unittest.TestCase):
    def test_manquant_reassigne_dans_sa_zone(self):
        inventaire = inventaire_complet()
        del inventaire["agent-018.json"]
        resultat = regenerer_queue(inventaire, tranches_synthetiques())
        self.assertTrue(resultat.ok, resultat.resume())
        self.assertEqual(resultat.queue["agents_done"], 149)
        self.assertEqual(resultat.queue["agents_missing"], 1)
        manager2 = resultat.queue["managers"][1]
        self.assertEqual(manager2["missing_reassigned_next"], [18])
        self.assertEqual(manager2["next_task"],
                         "relancer agents manquants/invalides")

    def test_invalides_ids_json_et_types(self):
        inventaire = inventaire_complet()
        inventaire["agent-001.json"] = json.dumps([{"id": 1}])       # id manquant
        inventaire["agent-002.json"] = "{pas du json"                # illisible
        inventaire["agent-003.json"] = json.dumps(
            [{"id": "5"}, {"id": 6}])                               # id str
        inventaire["agent-004.json"] = json.dumps(
            [{"id": True}, {"id": 8}])                              # id bool
        inventaire["agent-005.json"] = json.dumps({"autre": []})    # forme
        resultat = regenerer_queue(inventaire, tranches_synthetiques())
        self.assertTrue(resultat.ok, resultat.resume())
        self.assertEqual(resultat.queue["agents_done"], 145)
        self.assertEqual(resultat.queue["agents_invalid"], 5)
        self.assertEqual(resultat.queue["managers"][0]["invalid_to_fix"],
                         [1, 2, 3, 4, 5])


class TestRefus(unittest.TestCase):
    _DEFAUT = object()

    def assertRefus(self, inventaire, tranches=_DEFAUT):
        resultat = regenerer_queue(
            inventaire,
            tranches_synthetiques() if tranches is self._DEFAUT else tranches)
        self.assertFalse(resultat.ok)
        self.assertIsNone(resultat.queue)  # jamais de queue partielle
        self.assertIsNone(resultat.resume()["agents_done"])
        with self.assertRaises(QueueAlignementRefuseError) as ctx:
            resultat.exiger_valide()
        self.assertIs(ctx.exception.resultat, resultat)
        return resultat

    def test_20_non_paddes_reels_refuses_un_par_un(self):
        inventaire = {
            (f"agent-{n}.json" if n in NON_PADDES_REELS
             else nom_canonique(n)): rapport(n)
            for n in range(1, 151)
        }
        resultat = self.assertRefus(inventaire)
        self.assertEqual(codes(resultat), ["nom_non_padde"] * 20)
        self.assertEqual(
            sorted(e.fichier for e in resultat.erreurs),
            sorted(f"agent-{n}.json" for n in NON_PADDES_REELS))
        self.assertIn("agent-018.json",
                      next(e.message for e in resultat.erreurs
                           if e.fichier == "agent-18.json"))

    def test_doublon_nom_exact(self):
        paires = list(inventaire_complet().items())
        paires.append(("agent-018.json", rapport(18)))
        resultat = self.assertRefus(paires)
        self.assertEqual(codes(resultat), ["doublon_nom"])

    def test_doublon_numero_padde_et_non_padde(self):
        inventaire = inventaire_complet()
        inventaire["agent-18.json"] = rapport(18)
        resultat = self.assertRefus(inventaire)
        self.assertEqual(sorted(codes(resultat)),
                         ["doublon_numero", "nom_non_padde"])

    def test_noms_refuses(self):
        cas = {
            "agent-0018.json": "nom_sur_padde",
            "agent-0150.json": "nom_sur_padde",
            "agent-000.json": "numero_hors_plage",
            "agent-151.json": "numero_hors_plage",
            "AGENT-018.json": "nom_non_conforme",
            "agent-018.JSON": "nom_non_conforme",
            "agent-x.json": "nom_non_conforme",
            "agents/agent-018.json": "chemin_interdit",
            "../agent-018.json": "chemin_interdit",
        }
        for nom, code in cas.items():
            with self.subTest(nom=nom):
                inventaire = inventaire_complet()
                inventaire[nom] = rapport(18)
                self.assertIn(code, codes(self.assertRefus(inventaire)))

    def test_contenu_non_texte_refuse(self):
        inventaire = inventaire_complet()
        inventaire["agent-018.json"] = 42
        self.assertEqual(codes(self.assertRefus(inventaire)),
                         ["contenu_invalide"])

    def test_tranches_incoherentes_refusees(self):
        inventaire = inventaire_complet()
        cas = []
        t = tranches_synthetiques(); del t[17]; cas.append((t, "tranche_manquante"))
        t = tranches_synthetiques(); t.append(dict(t[0])); cas.append((t, "doublon_tranche"))
        t = tranches_synthetiques(); t[0]["features"] = []; cas.append((t, "tranche_invalide"))
        t = tranches_synthetiques(); t[0]["features"][0]["id"] = "1"; cas.append((t, "tranche_invalide"))
        t = tranches_synthetiques(); t[1]["features"][0]["id"] = 1; cas.append((t, "doublon_id_tranche"))
        t = tranches_synthetiques(); t[0]["agent"] = 151; cas.append((t, "tranche_invalide"))
        for tranches, code in cas:
            with self.subTest(code=code):
                self.assertIn(code, codes(self.assertRefus(inventaire, tranches)))

    def test_entrees_absurdes_sans_crash(self):
        for inventaire, tranches in [
            (None, tranches_synthetiques()),
            ("agent-001.json", tranches_synthetiques()),
            (42, tranches_synthetiques()),
            ([("agent-001.json",)], tranches_synthetiques()),
            ([(1, rapport(1))], tranches_synthetiques()),
            (inventaire_complet(), None),
            (inventaire_complet(), "slices"),
            (inventaire_complet(), [42]),
        ]:
            with self.subTest(inventaire=repr(inventaire)[:40],
                              tranches=repr(tranches)[:40]):
                self.assertRefus(inventaire, tranches)


@unittest.skipUnless(os.environ.get("YOURCUT_CATALOGUE_REEL") == "1",
                     "mesure réelle : YOURCUT_CATALOGUE_REEL=1")
class TestCatalogueReelLectureSeule(unittest.TestCase):
    def test_reel_refus_non_paddes_puis_150_sur_150_simule(self):
        racine = Path(__file__).resolve().parents[3]
        cat = racine / "docs" / "catalogue"
        queue_reelle = cat / "managers" / "queue.json"
        hash_avant = hashlib.sha256(queue_reelle.read_bytes()).hexdigest()
        tranches = json.loads((cat / "slices-150.json").read_text())
        inventaire = {p.name: p.read_bytes()
                      for p in sorted((cat / "agents").iterdir())}
        self.assertEqual(len(inventaire), 150)

        # État réel : refus nommé des 20 non paddés, aucune queue produite.
        reel = regenerer_queue(inventaire, tranches)
        self.assertFalse(reel.ok)
        self.assertIsNone(reel.queue)
        self.assertEqual(codes(reel), ["nom_non_padde"] * 20)
        self.assertEqual(
            sorted(e.fichier for e in reel.erreurs),
            sorted(f"agent-{n}.json" for n in NON_PADDES_REELS))

        # Simulation en mémoire du renommage canonique (rien sur disque) :
        # la queue régénérée doit passer à 150/150 terminés.
        simule = {}
        for nom, contenu in inventaire.items():
            numero = int(re.fullmatch(r"agent-([0-9]+)\.json", nom).group(1))
            simule[nom_canonique(numero)] = contenu
        resultat = regenerer_queue(simule, tranches)
        self.assertTrue(resultat.ok, resultat.resume())
        self.assertEqual(resultat.queue["agents_done"], 150)
        self.assertEqual(resultat.queue["agents_missing"], 0)
        self.assertEqual(resultat.queue["agents_invalid"], 0)

        # La queue réelle n'a pas été touchée.
        self.assertEqual(
            hashlib.sha256(queue_reelle.read_bytes()).hexdigest(),
            hash_avant)


if __name__ == "__main__":
    unittest.main()
