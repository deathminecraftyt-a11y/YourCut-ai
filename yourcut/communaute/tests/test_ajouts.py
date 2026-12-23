import math
import tempfile
import unittest

from yourcut.communaute import Catalogue, Refus, apercu, empreinte
from yourcut.communaute.ajouts import AjoutInvalide, valider


def ajout(**kw):
    base = {
        "schema": "yourcut.community/1", "id": "flou-royal",
        "type": "effet_visuel", "titre": "Flou royal",
        "description": "Flou bleu royal translucide",
        "version": "1.0.0", "licence": "CC-BY-4.0",
        "auteur": {"nom_affiche": "Ada", "compte_id": "ada-1"},
        "payload": {"parametres": {
            "intensite": {"genre": "nombre", "valeur": 0.5,
                          "min": 0, "max": 1},
            "teinte": {"genre": "couleur", "valeur": "#1D4ED8"}}},
    }
    base.update(kw)
    return base


class TestSchema(unittest.TestCase):
    def test_valide_et_mention(self):
        propre = valider(ajout())
        self.assertIn("créé par Nlox", propre["mention"])
        self.assertEqual(len(empreinte(ajout())), 64)

    def test_code_et_secret_refuses(self):
        for mauvais in (
                ajout(payload={"script": "rm -rf /"}),
                ajout(description="cle ghp_" + "a" * 30),
                ajout(payload={"parametres": {"x": {
                    "genre": "texte", "valeur": "<script>1</script>"}}}),
                ajout(type="fonctionnalite", payload={"etapes": [
                    {"outil": "yourcut.command_run"}]}),
                ajout(licence="proprietaire"),
                ajout(payload={"parametres": {"x": {
                    "genre": "nombre", "valeur": 9, "min": 0, "max": 1}}})):
            with self.assertRaises(AjoutInvalide):
                valider(mauvais)

    def test_nombres_non_finis_refuses(self):
        # NaN contournait les bornes (comparaisons fausses) et
        # produisait un JSON invalide dans le hash/magasin.
        for valeur in (math.nan, math.inf, -math.inf):
            with self.assertRaises(AjoutInvalide):
                valider(ajout(payload={"parametres": {"x": {
                    "genre": "nombre", "valeur": valeur,
                    "min": 0, "max": 1}}}))
        with self.assertRaises(AjoutInvalide):  # borne booléenne
            valider(ajout(payload={"parametres": {"x": {
                "genre": "nombre", "valeur": 0.5, "min": True}}}))

    def test_fonctionnalite_outils_types_ok(self):
        item = ajout(type="fonctionnalite", payload={"etapes": [
            {"outil": "yourcut.effect_catalog"}]})
        self.assertEqual(valider(item)["type"], "fonctionnalite")


class TestCatalogue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cat = Catalogue(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_cycle_complet(self):
        plan = apercu(ajout())
        with self.assertRaises(Refus):  # hash non approuvé
            self.cat.publier(ajout(), "0" * 64)
        publie = self.cat.publier(ajout(), plan["plan_hash"])
        self.assertEqual(publie["statut"], "publie")  # direct public
        self.assertEqual([i["id"] for i in self.cat.parcourir(
            type_="effet_visuel", recherche="royal")], ["flou-royal"])
        with self.assertRaises(Refus):  # version immuable
            self.cat.publier(ajout(), plan["plan_hash"])
        inst = self.cat.installer("flou-royal", plan["plan_hash"])
        self.assertFalse(inst["actif"])
        self.assertTrue(self.cat.activer("flou-royal")["actif"])
        self.assertEqual(self.cat.compteur(),
                         {"publies": 1, "revoques": 0,
                          "installes": 1, "actifs": 1})
        # Révocation auteur : désactive l'installation.
        with self.assertRaises(Refus):
            self.cat.revoquer("flou-royal", "autre-compte")
        self.cat.revoquer("flou-royal", "ada-1")
        self.assertEqual(self.cat.parcourir(), [])
        self.assertFalse(self.cat.installes()["flou-royal"]["actif"])
        with self.assertRaises(Refus):
            self.cat.activer("flou-royal")
        actions = [e["action"] for e in self.cat.journal()]
        self.assertEqual(actions, ["publier", "installer", "activer",
                                   "revoquer"])
        journal = self.cat.journal()
        self.assertEqual(journal[1]["precedent"], journal[0]["hash"])

    def test_suppression_admin_serveur_seulement(self):
        plan = apercu(ajout())
        self.cat.publier(ajout(), plan["plan_hash"])
        for faux in ({"authenticated": True, "role": "user"},
                     {"role": "admin"},  # non authentifié
                     {"authenticated": True,
                      "email": "admin@exemple.fr"}):  # e-mail ≠ rôle
            with self.assertRaises(Refus):
                self.cat.supprimer_admin("flou-royal", faux)
        with self.assertRaises(Refus):  # raison obligatoire
            self.cat.supprimer_admin(
                "flou-royal", {"authenticated": True, "role": "admin"})
        ok = self.cat.supprimer_admin(
            "flou-royal", {"authenticated": True, "role": "admin",
                           "email": "a@exemple.fr"},
            raison="droits tiers")
        self.assertEqual(ok["statut"], "supprime")
        self.assertEqual(self.cat.parcourir(), [])


class TestAliasCommunity(unittest.TestCase):
    """yourcut.community = alias de compatibilité, zéro implémentation.

    La CLI commitée et le web importent encore ce chemin (autres
    zones) ; il doit ré-exporter les objets canoniques, à l'identique.
    """

    def test_meme_implementation(self):
        import yourcut.communaute as canonique
        import yourcut.community as alias
        import yourcut.community.schema as alias_schema
        import yourcut.community.store as alias_store

        self.assertIs(alias.Catalogue, canonique.Catalogue)
        self.assertIs(alias.Refus, canonique.Refus)
        self.assertIs(alias.apercu, canonique.apercu)
        self.assertIs(alias_schema.AjoutInvalide, canonique.AjoutInvalide)
        self.assertIs(alias_schema.valider, canonique.valider_ajout)
        self.assertIs(alias_store.Catalogue, canonique.Catalogue)
        self.assertEqual(alias.SCHEMA, "yourcut.community/1")
        self.assertEqual(alias.TYPES, canonique.TYPES_AJOUT)
        self.assertEqual(alias.LICENCES, canonique.LICENCES_AJOUT)


if __name__ == "__main__":
    unittest.main()
