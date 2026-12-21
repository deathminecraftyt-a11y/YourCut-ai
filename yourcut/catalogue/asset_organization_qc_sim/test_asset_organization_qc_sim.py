"""Tests du prototype QC organisation assets (logique pure)."""
import copy
import json
import unittest

from yourcut.catalogue.asset_organization_qc_sim.sim import (
    MAX_ASSETS, RefusOrganisation, evaluer_organisation,
)


def asset(asset_id="asset_a01", kind="video", nom="Plan ouverture",
          categorie="rush", licence="proprietaire",
          etiquettes=("hero",)):
    return {"asset_id": asset_id, "kind": kind, "nom_declare": nom,
            "categorie": categorie, "licence": licence,
            "etiquettes": list(etiquettes)}


class TestCalculs(unittest.TestCase):
    def test_conforme(self):
        r = evaluer_organisation({"assets": [asset()]})
        self.assertEqual(r["verdict"], "conforme")
        self.assertEqual(r["total_assets"], 1)
        self.assertEqual(r["compteurs"]["par_categorie"]["rush"], 1)
        self.assertEqual(r["compteurs"]["par_licence"]["proprietaire"], 1)
        self.assertEqual(r["compteurs"]["par_kind"]["audio"], 0)
        self.assertFalse(r["appliquee"])
        self.assertFalse(r["action_automatique"])
        self.assertEqual(r["propositions_revue"], [])

    def test_sans_categorie_licence_non_conforme(self):
        r = evaluer_organisation({"assets": [
            asset(categorie=None, licence=None, etiquettes=())]})
        self.assertEqual(r["verdict"], "non_conforme")
        self.assertEqual(r["sans_categorie"]["asset_ids"], ["asset_a01"])
        self.assertEqual(r["sans_licence"]["total"], 1)
        codes = {a["code"] for a in r["avertissements"]}
        self.assertEqual(codes, {"sans_categorie", "sans_licence",
                                 "sans_etiquette"})
        types = {p["type"] for p in r["propositions_revue"]}
        self.assertEqual(types, {"classer_categorie_a_revoir",
                                 "declarer_licence_a_revoir"})
        for p in r["propositions_revue"]:
            self.assertFalse(p["appliquee"])
            self.assertFalse(p["action_automatique"])

    def test_sans_categorie_seule_a_revoir(self):
        r = evaluer_organisation({"assets": [asset(categorie=None)]})
        self.assertEqual(r["verdict"], "a_revoir")

    def test_licence_inconnue_non_conforme(self):
        r = evaluer_organisation({"assets": [asset(licence="inconnue")]})
        self.assertEqual(r["verdict"], "non_conforme")
        self.assertEqual(r["licence_inconnue"]["total"], 1)
        self.assertEqual(r["sans_licence"]["total"], 0)

    def test_doublon_nom_normalise(self):
        r = evaluer_organisation({"assets": [
            asset(),
            asset("asset_a02", "audio", "plan  OUVERTURE", "musique",
                  "cc0", ("final",)),
            asset("asset_a03", "image", "Autre", "miniature", "cc_by",
                  ("valide",)),
        ]})
        self.assertEqual(r["verdict"], "non_conforme")
        groupes = r["doublons_nom_declare"]
        self.assertEqual(groupes["total_groupes"], 1)
        self.assertEqual(groupes["groupes"][0]["asset_ids"],
                         ["asset_a01", "asset_a02"])
        self.assertEqual(groupes["groupes"][0]["kinds"],
                         ["audio", "video"])
        # Le nom déclaré n'est jamais échoé en sortie.
        self.assertNotIn("ouverture", json.dumps(r).casefold())

    def test_doublon_nfkc_pleine_largeur(self):
        r = evaluer_organisation({"assets": [
            asset(nom="CLIP"),
            asset("asset_a02", nom="ｃｌｉｐ"),
        ]})
        self.assertEqual(r["doublons_nom_declare"]["total_groupes"], 1)

    def test_accent_different_pas_doublon(self):
        r = evaluer_organisation({"assets": [
            asset(nom="Café"), asset("asset_a02", nom="Cafe")]})
        self.assertEqual(r["doublons_nom_declare"]["total_groupes"], 0)

    def test_incoherence_categorie_kind_avertissement(self):
        r = evaluer_organisation({"assets": [asset(categorie="musique")]})
        self.assertEqual(r["verdict"], "a_revoir")
        self.assertIn("categorie_kind_incoherente",
                      {a["code"] for a in r["avertissements"]})

    def test_vide_a_revoir(self):
        r = evaluer_organisation({"assets": []})
        self.assertEqual(r["verdict"], "a_revoir")
        self.assertEqual(r["total_assets"], 0)
        self.assertEqual(r["avertissements"][0]["code"], "aucun_asset")

    def test_troncatures_signalees(self):
        assets = [asset(f"asset_a{i:02d}", nom=f"Nom {i}",
                        categorie=None, licence=None, etiquettes=())
                  for i in range(5)]
        r = evaluer_organisation({"assets": assets, "limite_liste": 2})
        self.assertEqual(len(r["sans_categorie"]["asset_ids"]), 2)
        self.assertEqual(r["sans_categorie"]["total"], 5)
        self.assertTrue(r["sans_categorie"]["tronque"])
        self.assertTrue(r["avertissements_tronques"])
        self.assertEqual(r["total_avertissements"], 15)
        for p in r["propositions_revue"]:
            self.assertTrue(p["tronque"])
            self.assertEqual(p["total"], 5)

    def test_troncature_groupes_et_membres(self):
        assets = [asset(f"asset_a{i:02d}", nom="Même nom")
                  for i in range(4)]
        r = evaluer_organisation({"assets": assets, "limite_liste": 2})
        groupe = r["doublons_nom_declare"]["groupes"][0]
        self.assertEqual(groupe["total_membres"], 4)
        self.assertTrue(groupe["tronque"])
        self.assertEqual(len(groupe["asset_ids"]), 2)

    def test_idempotence_ordre_et_non_mutation(self):
        payload = {"assets": [
            asset(etiquettes=("hero", "final")),
            asset("asset_a02", "audio", "Musique", None, None, ()),
        ]}
        copie = copy.deepcopy(payload)
        r1 = evaluer_organisation(payload)
        r2 = evaluer_organisation(copy.deepcopy(payload))
        inverse = {"assets": [dict(reversed(list(a.items())))
                              for a in reversed(payload["assets"])]}
        inverse["assets"][1]["etiquettes"] = ["final", "hero"]
        r3 = evaluer_organisation(inverse)
        self.assertEqual(r1, r2)
        self.assertEqual(r1, r3)
        self.assertEqual(payload, copie)


class TestRefus(unittest.TestCase):
    def refus(self, payload, code):
        with self.assertRaises(RefusOrganisation) as ctx:
            evaluer_organisation(payload)
        self.assertEqual(ctx.exception.code, code)
        self.assertEqual(str(ctx.exception), code)

    def test_payload_types(self):
        for mauvais in (None, True, [], "x", 1):
            self.refus(mauvais, "type_invalide")
        self.refus({}, "champ_manquant")
        self.refus({"assets": {}}, "type_invalide")
        self.refus({"assets": [True]}, "type_invalide")

    def test_champs_inconnus_chemin_action(self):
        self.refus({"assets": [], "surprise": 1}, "champ_inconnu")
        self.refus({"assets": [], "chemin": "/tmp/x"}, "chemin_interdit")
        self.refus({"assets": [], "renommer": True},
                   "action_automatique_interdite")
        # Même désactivée, une action automatique est refusée.
        self.refus({"assets": [], "appliquer": False},
                   "action_automatique_interdite")
        a = asset()
        a["path"] = "/secret/plan.mp4"
        self.refus({"assets": [a]}, "chemin_interdit")
        a = asset()
        a["deplacer"] = "archive"
        self.refus({"assets": [a]}, "action_automatique_interdite")
        a = asset()
        a["note_libre"] = "x"
        self.refus({"assets": [a]}, "champ_inconnu")
        a = asset()
        del a["licence"]
        self.refus({"assets": [a]}, "champ_manquant")

    def test_booleens_deguises_et_limites(self):
        self.refus({"assets": [], "limite_liste": True}, "type_invalide")
        self.refus({"assets": [], "limite_liste": 1.0}, "type_invalide")
        self.refus({"assets": [], "limite_liste": 0}, "limite_invalide")
        self.refus({"assets": [], "limite_liste": 201}, "limite_invalide")
        self.refus({"assets": [asset(kind=True)]}, "type_invalide")
        self.refus({"assets": [asset(categorie=1)]}, "type_invalide")
        self.refus({"assets": [asset(etiquettes=[True])]},
                   "type_invalide")

    def test_sous_classes_refusees(self):
        class FauxInt(int):
            pass

        class FausseChaine(str):
            pass

        class FauxDict(dict):
            pass

        self.refus(FauxDict(assets=[]), "type_invalide")
        self.refus({"assets": [], "limite_liste": FauxInt(5)},
                   "type_invalide")
        self.refus({"assets": [asset(kind=FausseChaine("video"))]},
                   "type_invalide")

    def test_vocabulaire_ferme(self):
        self.refus({"assets": [asset(kind="texte")]}, "kind_inconnu")
        self.refus({"assets": [asset(categorie="divers")]},
                   "categorie_inconnue")
        self.refus({"assets": [asset(licence="gratuit")]},
                   "licence_inconnue")
        self.refus({"assets": [asset(etiquettes=("urgent",))]},
                   "etiquette_inconnue")

    def test_ids(self):
        self.refus({"assets": [asset(asset_id="/tmp/plan")]},
                   "asset_id_invalide")
        self.refus({"assets": [asset(asset_id="asset_A01")]},
                   "asset_id_invalide")
        self.refus({"assets": [asset(), asset(nom="Autre")]},
                   "asset_id_duplique")

    def test_etiquettes(self):
        self.refus({"assets": [asset(etiquettes=("hero", "hero"))]},
                   "etiquette_dupliquee")
        trop = ("hero", "valide", "brouillon", "final", "temporaire",
                "a_verifier", "client", "interne", "externe")
        self.refus({"assets": [asset(etiquettes=trop)]},
                   "trop_etiquettes")
        a = asset()
        a["etiquettes"] = ("hero",)  # tuple : pas du JSON, refusé
        self.refus({"assets": [a]}, "type_invalide")

    def test_nom_declare(self):
        for nom, code in (
                ("dossier/plan", "nom_declare_interdit"),
                ("dossier\\plan", "nom_declare_interdit"),
                ("C:plan", "nom_declare_interdit"),
                ("https://exemple.invalid/x", "nom_declare_interdit"),
                ("plan\u200bsecret", "nom_declare_interdit"),
                ("plan\u202esecret", "nom_declare_interdit"),
                ("", "nom_declare_invalide"),
                (" plan", "nom_declare_invalide"),
                ("..", "nom_declare_invalide"),
                ("x" * 81, "nom_declare_invalide")):
            self.refus({"assets": [asset(nom=nom)]}, code)

    def test_nom_jamais_echoe_en_erreur(self):
        secret = "nom-tres-secret-xyz"
        with self.assertRaises(RefusOrganisation) as ctx:
            evaluer_organisation({"assets": [asset(
                nom=secret, categorie="inconnue-xyz")]})
        self.assertNotIn(secret, str(ctx.exception))
        self.assertNotIn("inconnue-xyz", str(ctx.exception))

    def test_trop_assets(self):
        self.refus({"assets": [asset()] * (MAX_ASSETS + 1)},
                   "trop_assets")


if __name__ == "__main__":
    unittest.main()
