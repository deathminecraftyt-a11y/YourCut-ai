"""Lot L21 : branchement communautaire préparé, fermé par défaut.

Prouve localement le contrat serveur (façade fermée, identité
forcée, tombstone ajouts, modération packs authentifiée) sans
rien publier de public : aucun outil MCP, aucun déploiement.
"""
import tempfile
import unittest

from yourcut.communaute import Refus, Registry, RegistryError
from yourcut.communaute.service import ServiceCommunaute
from yourcut.communaute.tests.test_ajouts import ajout
from yourcut.communaute.tests.test_communaute import sample

AUTEUR = {"authenticated": True, "compte_id": "ada-1", "role": "user"}
TIERS = {"authenticated": True, "compte_id": "bob-2", "role": "user"}
ADMIN = {"authenticated": True, "compte_id": "admin-1", "role": "admin"}


class TestServiceFermeParDefaut(unittest.TestCase):
    def test_tout_est_refuse_sans_activation(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = ServiceCommunaute(tmp)  # active=False par défaut
            appels = [
                lambda: service.list(),
                lambda: service.get("flou-royal"),
                lambda: service.journal(),
                lambda: service.plan_preview(ajout(), AUTEUR),
                lambda: service.publish(ajout(), "0" * 64, AUTEUR),
                lambda: service.report("flou-royal", "raison", TIERS),
                lambda: service.revoke("flou-royal", AUTEUR),
                lambda: service.delete_admin(
                    "flou-royal", "raison valable", ADMIN),
            ]
            for appel in appels:
                with self.assertRaises(Refus) as ctx:
                    appel()
                self.assertEqual(ctx.exception.code,
                                 "service_non_active")


class TestServiceActiveLocalement(unittest.TestCase):
    """active=True simulé en local seulement (accord Nlox non donné
    pour le public) : le contrat complet doit tenir."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.service = ServiceCommunaute(self.tmp.name, active=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_identite_forcee_et_cycle(self):
        # Le client déclare un autre compte : la session gagne, dès
        # le plan_preview (le hash approuvé est celui du publié).
        menteur = ajout(auteur={"nom_affiche": "Ada",
                                "compte_id": "bob-2"})
        plan = self.service.plan_preview(menteur, AUTEUR)
        self.assertEqual(plan["ajout"]["auteur"]["compte_id"], "ada-1")
        with self.assertRaises(Refus):  # hash non approuvé
            self.service.publish(menteur, "0" * 64, AUTEUR)
        publie = self.service.publish(menteur, plan["plan_hash"], AUTEUR)
        self.assertEqual(publie["auteur"]["compte_id"], "ada-1")
        self.assertEqual([i["id"] for i in self.service.list()],
                         ["flou-royal"])
        # Signalement tiers OK, révocation tierce refusée.
        self.service.report("flou-royal", "contenu à vérifier", TIERS)
        with self.assertRaises(Refus):
            self.service.revoke("flou-royal", TIERS)
        # Suppression admin : non-admin refusé, admin + raison OK.
        with self.assertRaises(Refus):
            self.service.delete_admin(
                "flou-royal", "droits tiers", AUTEUR)
        ok = self.service.delete_admin(
            "flou-royal", "droits tiers", ADMIN)
        self.assertEqual(ok["statut"], "supprime")
        self.assertEqual(self.service.list(), [])
        # Tombstone : ni l'auteur ni un tiers ne republient l'id.
        for whoami in (AUTEUR, TIERS):
            plan2 = self.service.plan_preview(ajout(), whoami)
            with self.assertRaises(Refus) as ctx:
                self.service.publish(ajout(), plan2["plan_hash"], whoami)
            self.assertEqual(ctx.exception.code, "supprime_admin")
        actions = [e["action"] for e in self.service.journal()]
        self.assertEqual(actions, ["publier", "signaler",
                                   "supprimer_admin"])

    def test_session_requise_pour_ecrire(self):
        for faux in (None, {}, {"compte_id": "ada-1"},
                     {"authenticated": True}):  # sans compte_id
            with self.assertRaises(Refus):
                self.service.plan_preview(ajout(), faux)


class TestModerationPacksAuthentifiee(unittest.TestCase):
    def test_sans_autorisation_refusee(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = Registry(tmp)
            reg.publish(sample())
            with self.assertRaises(RegistryError):
                reg.moderate("effet-test", "remove",
                             reason="droits tiers")  # rien d'explicite
            with self.assertRaises(RegistryError):
                reg.moderate("effet-test", "remove",
                             reason="droits tiers",
                             whoami_serveur=AUTEUR)  # non-admin
            with self.assertRaises(RegistryError):
                reg.moderate("effet-test", "remove",
                             reason="droits tiers",
                             whoami_serveur={"role": "admin"})
            self.assertEqual(len(reg.list_packs()), 1)  # intact
            ok = reg.moderate("effet-test", "remove",
                              reason="droits tiers",
                              whoami_serveur=ADMIN, by="usurpateur")
            self.assertEqual(ok["portee"], "serveur")
            self.assertEqual(ok["by"], "admin-1")  # dérivé du whoami
            self.assertEqual(reg.list_packs(), [])


if __name__ == "__main__":
    unittest.main()
