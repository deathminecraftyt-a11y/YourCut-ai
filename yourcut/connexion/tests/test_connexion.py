"""Tests du prototype de connexion Quantum (fail-closed, faux backend)."""
import json
import unittest
from datetime import datetime, timedelta, timezone

from yourcut.connexion import (
    AppairageRefuse, BackendFactice, BackendIndisponible, ConnexionError,
    DonneeInvalide, EtatConnexion, ServiceConnexion, StatutConnexion,
)

T0 = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
DEMANDE = {"yourcut": {"profil:lire", "projets:lire"},
           "wiki-ai": {"articles:lire"}}


class Horloge:
    def __init__(self):
        self.maintenant = T0

    def __call__(self):
        return self.maintenant

    def avancer(self, **kw):
        self.maintenant += timedelta(**kw)


def service_connecte(backend=None):
    horloge = Horloge()
    svc = ServiceConnexion(backend=backend, horloge=horloge)
    code = svc.demarrer_appairage(DEMANDE)
    svc.confirmer_appairage(code)
    return svc, horloge


class TestAppairage(unittest.TestCase):
    def test_flux_complet(self):
        svc, _ = service_connecte()
        self.assertIs(svc.etat.statut, StatutConnexion.CONNECTE)
        self.assertTrue(svc.a_scope("yourcut", "projets:lire"))
        self.assertTrue(svc.a_scope("wiki-ai", "articles:lire"))
        # Scope non accordé / service non demandé / inconnu : refusés.
        self.assertFalse(svc.a_scope("yourcut", "publication:publier"))
        self.assertFalse(svc.a_scope("quantum-ai", "profil:lire"))
        self.assertFalse(svc.a_scope("inconnu", "profil:lire"))
        self.assertFalse(svc.a_scope("yourcut", "scope:invente"))

    def test_code_faux_puis_verrouillage(self):
        svc = ServiceConnexion(horloge=Horloge())
        code = svc.demarrer_appairage(DEMANDE)
        for _ in range(3):
            with self.assertRaises(AppairageRefuse):
                svc.confirmer_appairage("MAUVAIS1")
        # Verrouillé : même le bon code est refusé.
        with self.assertRaises(AppairageRefuse):
            svc.confirmer_appairage(code)
        self.assertFalse(svc.a_scope("yourcut", "profil:lire"))

    def test_code_expire(self):
        horloge = Horloge()
        svc = ServiceConnexion(horloge=horloge)
        code = svc.demarrer_appairage(DEMANDE)
        horloge.avancer(minutes=11)
        with self.assertRaises(AppairageRefuse):
            svc.confirmer_appairage(code)
        self.assertEqual(svc.vue_interface()["statut"], "expire")

    def test_code_usage_unique(self):
        svc, _ = service_connecte()
        with self.assertRaises(ConnexionError):
            svc.confirmer_appairage("PEUIMPORTE")

    def test_demande_invalide_refusee_en_bloc(self):
        svc = ServiceConnexion(horloge=Horloge())
        demandes_invalides = [
            {},                                            # vide
            {"inconnu": {"profil:lire"}},                  # service inconnu
            {"yourcut": set()},                            # scopes vides
            {"yourcut": {"articles:publier"}},             # scope d'un autre
            {"yourcut": {"profil:lire"}, "inconnu": {"x:y"}},  # partiel
        ]
        for demande in demandes_invalides:
            with self.assertRaises(DonneeInvalide, msg=str(demande)):
                svc.demarrer_appairage(demande)
            self.assertIs(svc.etat.statut, StatutConnexion.DECONNECTE)

    def test_double_appairage_interdit(self):
        svc = ServiceConnexion(horloge=Horloge())
        svc.demarrer_appairage(DEMANDE)
        with self.assertRaises(ConnexionError):
            svc.demarrer_appairage(DEMANDE)

    def test_annulation(self):
        svc = ServiceConnexion(horloge=Horloge())
        svc.demarrer_appairage(DEMANDE)
        svc.annuler_appairage()
        self.assertIs(svc.etat.statut, StatutConnexion.DECONNECTE)
        self.assertEqual(svc.vue_interface()["actions"],
                         ["demarrer_appairage"])


class TestFailClosedBackend(unittest.TestCase):
    def test_panne_au_demarrage_reste_deconnecte(self):
        svc = ServiceConnexion(backend=BackendFactice(panne=True),
                               horloge=Horloge())
        with self.assertRaises(BackendIndisponible):
            svc.demarrer_appairage(DEMANDE)
        self.assertIs(svc.etat.statut, StatutConnexion.DECONNECTE)
        self.assertFalse(svc.a_scope("yourcut", "profil:lire"))

    def test_panne_a_la_confirmation_aucun_acces(self):
        backend = BackendFactice()
        svc = ServiceConnexion(backend=backend, horloge=Horloge())
        code = svc.demarrer_appairage(DEMANDE)
        backend.panne = True
        with self.assertRaises(BackendIndisponible):
            svc.confirmer_appairage(code)
        self.assertFalse(svc.a_scope("yourcut", "profil:lire"))

    def test_backend_renvoie_plus_que_demande_refuse(self):
        # Scope supplémentaire non demandé.
        backend = BackendFactice(
            octrois_supplementaires={"yourcut": {"publication:publier"}})
        svc = ServiceConnexion(backend=backend, horloge=Horloge())
        code = svc.demarrer_appairage(DEMANDE)
        with self.assertRaises(DonneeInvalide):
            svc.confirmer_appairage(code)
        self.assertFalse(svc.a_scope("yourcut", "profil:lire"))
        # Service supplémentaire non demandé.
        backend = BackendFactice(
            octrois_supplementaires={"quantum-mcp": {"outils:executer"}})
        svc = ServiceConnexion(backend=backend, horloge=Horloge())
        code = svc.demarrer_appairage(DEMANDE)
        with self.assertRaises(DonneeInvalide):
            svc.confirmer_appairage(code)
        self.assertFalse(svc.a_scope("quantum-mcp", "outils:executer"))


class TestRevocation(unittest.TestCase):
    def test_revoquer_un_service(self):
        svc, _ = service_connecte()
        self.assertTrue(svc.revoquer_service("wiki-ai"))
        self.assertFalse(svc.a_scope("wiki-ai", "articles:lire"))
        self.assertTrue(svc.a_scope("yourcut", "projets:lire"))
        vue = {s["id"]: s for s in svc.vue_interface()["services"]}
        self.assertEqual(vue["wiki-ai"]["statut"], "revoque")
        self.assertEqual(vue["wiki-ai"]["actions"], [])

    def test_revoquer_tout(self):
        svc, _ = service_connecte()
        self.assertTrue(svc.revoquer_tout())
        self.assertIs(svc.etat.statut, StatutConnexion.REVOQUE)
        self.assertFalse(svc.a_scope("yourcut", "profil:lire"))
        self.assertIn("demarrer_appairage", svc.vue_interface()["actions"])

    def test_revocation_backend_en_panne_reste_effective_localement(self):
        backend = BackendFactice()
        svc, _ = service_connecte(backend=backend)
        backend.panne = True
        self.assertFalse(svc.revoquer_service("yourcut"))  # non confirmée
        self.assertFalse(svc.a_scope("yourcut", "profil:lire"))  # nié quand même
        vue = {s["id"]: s for s in svc.vue_interface()["services"]}
        self.assertTrue(vue["yourcut"]["revocation_en_attente"])

    def test_revoquer_service_sans_octroi_ou_inconnu(self):
        svc, _ = service_connecte()
        with self.assertRaises(DonneeInvalide):
            svc.revoquer_service("quantum-ai")   # connu mais non accordé
        with self.assertRaises(DonneeInvalide):
            svc.revoquer_service("inconnu")

    def test_deconnexion_immediate_meme_backend_en_panne(self):
        backend = BackendFactice()
        svc, _ = service_connecte(backend=backend)
        backend.panne = True
        svc.deconnecter()
        self.assertIs(svc.etat.statut, StatutConnexion.DECONNECTE)
        self.assertFalse(svc.a_scope("yourcut", "profil:lire"))
        self.assertIsNone(svc.vue_interface()["compte"])


class TestExpirationSession(unittest.TestCase):
    def test_session_expiree_nie_tout(self):
        svc, horloge = service_connecte()
        horloge.avancer(days=31)
        self.assertFalse(svc.a_scope("yourcut", "profil:lire"))
        vue = svc.vue_interface()
        self.assertEqual(vue["statut"], "expire")
        self.assertIsNone(vue["compte"])
        self.assertTrue(all(s["scopes_accordes"] == []
                            for s in vue["services"]))


class TestSerialisation(unittest.TestCase):
    def test_aller_retour_sans_secret(self):
        svc, horloge = service_connecte()
        svc.revoquer_service("wiki-ai")
        donnees = svc.etat.vers_dict()
        texte = json.dumps(donnees).lower()
        for interdit in ("token", "secret", "password", "mot_de_passe",
                         "empreinte"):
            self.assertNotIn(interdit, texte)
        restaure = EtatConnexion.depuis_dict(json.loads(json.dumps(donnees)))
        self.assertTrue(restaure.a_scope("yourcut", "projets:lire", T0))
        self.assertFalse(restaure.a_scope("wiki-ai", "articles:lire", T0))

    def test_etat_corrompu_refuse(self):
        svc, _ = service_connecte()
        base = svc.etat.vers_dict()
        variantes = [
            {**base, "schema": "autre/9"},
            {**base, "statut": "super_admin"},
            {**base, "champ_surprise": True},
            {**base, "token": "abc"},
            {**base, "compte": None},  # connecté sans compte
            {**base, "octrois": {"inconnu": base["octrois"]["yourcut"]}},
            {**base, "octrois": {"yourcut": {
                **base["octrois"]["yourcut"],
                "scopes": ["publication:publier", "admin:tout"]}}},
        ]
        for variante in variantes:
            with self.assertRaises(DonneeInvalide, msg=str(variante)[:80]):
                EtatConnexion.depuis_dict(variante)

    def test_appairage_non_persiste(self):
        svc = ServiceConnexion(horloge=Horloge())
        svc.demarrer_appairage(DEMANDE)
        donnees = svc.etat.vers_dict()
        donnees["statut"] = "appairage_en_cours"
        restaure = EtatConnexion.depuis_dict(donnees)
        self.assertIs(restaure.statut, StatutConnexion.DECONNECTE)


class TestVueInterface(unittest.TestCase):
    def test_vue_deconnecte(self):
        vue = ServiceConnexion(horloge=Horloge()).vue_interface()
        self.assertEqual(vue["statut"], "deconnecte")
        self.assertIsNone(vue["compte"])
        self.assertEqual(vue["actions"], ["demarrer_appairage"])
        ids = {s["id"] for s in vue["services"]}
        self.assertEqual(ids, {"quantum-ai", "wiki-ai", "quantum-search",
                               "yourcut", "quantum-mcp"})
        self.assertTrue(all(s["statut"] == "non_connecte"
                            for s in vue["services"]))

    def test_vue_appairage_et_connecte(self):
        horloge = Horloge()
        svc = ServiceConnexion(horloge=horloge)
        code = svc.demarrer_appairage(DEMANDE)
        vue = svc.vue_interface()
        self.assertEqual(vue["statut"], "appairage_en_cours")
        self.assertEqual(vue["appairage"]["services_demandes"],
                         ["wiki-ai", "yourcut"])
        self.assertNotIn(code, json.dumps(vue))  # code jamais dans la vue
        svc.confirmer_appairage(code)
        vue = svc.vue_interface()
        self.assertEqual(vue["compte"]["id"], "compte-demo")
        self.assertEqual(vue["actions"], ["revoquer_tout", "deconnecter"])
        yourcut = next(s for s in vue["services"] if s["id"] == "yourcut")
        self.assertEqual(yourcut["scopes_accordes"],
                         ["profil:lire", "projets:lire"])
        self.assertEqual(yourcut["actions"], ["revoquer"])


if __name__ == "__main__":
    unittest.main()
