"""Tests du modèle d'accueil natif (premier lancement)."""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from yourcut.connexion.accueil import (
    EMAIL_SUGGERE, URL_AUTH, AccueilNatif, EtatAccueil,
    charger_choix, enregistrer_choix,
)
from yourcut.connexion.modele import DonneeInvalide, TransitionInterdite


class TestPremierLancement(unittest.TestCase):
    def test_inconnu_email_suggere_sans_privilege(self):
        a = AccueilNatif.premier_lancement()
        self.assertIs(a.etat, EtatAccueil.INCONNU)
        self.assertEqual(a.email_prefill, "nloxyt.official@gmail.com")
        self.assertEqual(a.email_prefill, EMAIL_SUGGERE)
        self.assertTrue(a.afficher_ecran_accueil)
        self.assertFalse(a.est_admin)
        self.assertIsNone(a.email_compte)
        self.assertIsNone(a.choix)

    def test_email_suggere_modifiable_sans_effet(self):
        a = AccueilNatif.premier_lancement()
        a.modifier_email_prefill("  Autre@Exemple.fr ")
        self.assertEqual(a.email_prefill, "autre@exemple.fr")
        self.assertIs(a.etat, EtatAccueil.INCONNU)
        self.assertFalse(a.est_admin)
        with self.assertRaises(DonneeInvalide):
            a.modifier_email_prefill("pas-un-email")

    def test_continuer_sans_compte(self):
        a = AccueilNatif.premier_lancement()
        a.continuer_sans_compte()
        self.assertIs(a.etat, EtatAccueil.LOCAL_SANS_COMPTE)
        self.assertFalse(a.afficher_ecran_accueil)
        self.assertFalse(a.est_admin)
        self.assertEqual(a.choix, "local")
        self.assertEqual(a.vue_accueil()["actions"], ["se_connecter_navigateur"])


class TestConnexionNavigateurSysteme(unittest.TestCase):
    def test_demarrer_ne_connecte_pas(self):
        a = AccueilNatif.premier_lancement()
        intention = a.demarrer_connexion()
        self.assertEqual(intention["type"], "ouvrir_navigateur_systeme")
        self.assertEqual(intention["url"], URL_AUTH)
        self.assertTrue(intention["url"].startswith("https://"))
        self.assertEqual(intention["login_hint"], EMAIL_SUGGERE)
        self.assertIs(a.etat, EtatAccueil.NON_CONNECTE)
        self.assertTrue(a.en_attente_navigateur)
        self.assertFalse(a.est_admin)

    def test_retour_oauth_seul_ne_connecte_pas(self):
        a = AccueilNatif.premier_lancement()
        a.demarrer_connexion()
        a.recevoir_retour_oauth()
        self.assertIs(a.etat, EtatAccueil.NON_CONNECTE)
        self.assertFalse(a.en_attente_navigateur)

    def test_annuler_et_echec_navigateur(self):
        a = AccueilNatif.premier_lancement()
        a.demarrer_connexion()
        a.annuler_connexion()
        self.assertIs(a.etat, EtatAccueil.NON_CONNECTE)
        self.assertIn("annulée", a.message)
        a.demarrer_connexion()
        a.echec_navigateur()
        self.assertIn(URL_AUTH, a.message)
        with self.assertRaises(TransitionInterdite):
            a.annuler_connexion()

    def test_retour_sans_attente_refuse(self):
        a = AccueilNatif.premier_lancement()
        with self.assertRaises(TransitionInterdite):
            a.recevoir_retour_oauth()


class TestWhoamiEtAdmin(unittest.TestCase):
    def _en_attente(self):
        a = AccueilNatif.premier_lancement()
        a.demarrer_connexion()
        a.recevoir_retour_oauth()
        return a

    def test_whoami_admin_serveur_seul_donne_admin(self):
        a = self._en_attente()
        a.confirmer_whoami(
            {"authenticated": True, "email": EMAIL_SUGGERE, "role": "admin"}
        )
        self.assertIs(a.etat, EtatAccueil.CONNECTE)
        self.assertTrue(a.est_admin)
        self.assertFalse(a.afficher_ecran_accueil)

    def test_email_suggere_avec_role_user_pas_admin(self):
        # Le cœur de la règle : l'e-mail suggéré ne vaut aucun privilège.
        a = self._en_attente()
        a.confirmer_whoami(
            {"authenticated": True, "email": EMAIL_SUGGERE, "role": "user"}
        )
        self.assertIs(a.etat, EtatAccueil.CONNECTE)
        self.assertFalse(a.est_admin)

    def test_roles_non_admins(self):
        for role in (None, "", "Admin", "ADMIN", "superadmin", 1, True):
            a = self._en_attente()
            a.confirmer_whoami(
                {"authenticated": True, "email": "x@exemple.fr", "role": role}
            )
            self.assertFalse(a.est_admin, f"role={role!r}")

    def test_whoami_non_authentifie_reste_non_connecte(self):
        for payload in (
            {"authenticated": False, "email": EMAIL_SUGGERE, "role": "admin"},
            {"email": EMAIL_SUGGERE, "role": "admin"},
            {"authenticated": "true", "role": "admin"},
            {},
        ):
            a = self._en_attente()
            a.confirmer_whoami(payload)
            self.assertIs(a.etat, EtatAccueil.NON_CONNECTE, payload)
            self.assertFalse(a.est_admin)
            self.assertIsNone(a.role_serveur)

    def test_whoami_mal_forme_refuse(self):
        a = self._en_attente()
        with self.assertRaises(DonneeInvalide):
            a.confirmer_whoami("admin")
        self.assertIs(a.etat, EtatAccueil.NON_CONNECTE)

    def test_whoami_en_mode_local_refuse(self):
        a = AccueilNatif.premier_lancement()
        a.continuer_sans_compte()
        with self.assertRaises(TransitionInterdite):
            a.confirmer_whoami({"authenticated": True, "role": "admin"})
        self.assertFalse(a.est_admin)

    def test_deconnecter_puis_local(self):
        a = self._en_attente()
        a.confirmer_whoami({"authenticated": True, "role": "admin"})
        with self.assertRaises(TransitionInterdite):
            a.continuer_sans_compte()
        with self.assertRaises(TransitionInterdite):
            a.demarrer_connexion()
        a.deconnecter()
        self.assertIs(a.etat, EtatAccueil.NON_CONNECTE)
        self.assertFalse(a.est_admin)
        self.assertIsNone(a.role_serveur)
        a.continuer_sans_compte()
        self.assertIs(a.etat, EtatAccueil.LOCAL_SANS_COMPTE)


class TestPersistanceSansSecret(unittest.TestCase):
    def test_vers_dict_choix_et_email_seulement(self):
        a = AccueilNatif.premier_lancement()
        a.demarrer_connexion()
        a.confirmer_whoami(
            {"authenticated": True, "email": EMAIL_SUGGERE, "role": "admin"}
        )
        d = a.vers_dict()
        self.assertEqual(set(d), {"schema", "choix", "email_prefill"})
        self.assertEqual(d["choix"], "compte")
        texte = json.dumps(d)
        for interdit in ("admin", "token", "password", "role", "connecte"):
            self.assertNotIn(interdit, texte)

    def test_restauration_compte_repart_non_connecte(self):
        a = AccueilNatif.premier_lancement()
        a.demarrer_connexion()
        a.confirmer_whoami({"authenticated": True, "role": "admin"})
        b = AccueilNatif.depuis_dict(a.vers_dict())
        self.assertIs(b.etat, EtatAccueil.NON_CONNECTE)
        self.assertFalse(b.est_admin)
        self.assertTrue(b.afficher_ecran_accueil)

    def test_restauration_local_et_inconnu(self):
        a = AccueilNatif.premier_lancement()
        a.continuer_sans_compte()
        self.assertIs(
            AccueilNatif.depuis_dict(a.vers_dict()).etat,
            EtatAccueil.LOCAL_SANS_COMPTE,
        )
        b = AccueilNatif.depuis_dict(AccueilNatif.premier_lancement().vers_dict())
        self.assertIs(b.etat, EtatAccueil.INCONNU)
        self.assertEqual(b.email_prefill, EMAIL_SUGGERE)

    def test_fichier_trafique_refuse(self):
        base = AccueilNatif.premier_lancement().vers_dict()
        for cle, valeur in (
            ("role", "admin"), ("est_admin", True), ("token", "x"),
            ("password", "x"), ("choix", "connecte"), ("schema", "autre"),
            ("inconnue", 1),
        ):
            d = dict(base, **{cle: valeur})
            with self.assertRaises(DonneeInvalide, msg=cle):
                AccueilNatif.depuis_dict(d)

    def test_fichier_disque_aller_retour_et_corrompu(self):
        with tempfile.TemporaryDirectory() as tmp:
            chemin = Path(tmp) / "sous" / "accueil.json"
            a = AccueilNatif.premier_lancement()
            a.continuer_sans_compte()
            enregistrer_choix(a, chemin)
            self.assertEqual(stat.S_IMODE(os.stat(chemin).st_mode), 0o600)
            self.assertIs(charger_choix(chemin).etat, EtatAccueil.LOCAL_SANS_COMPTE)
            chemin.write_text("{corrompu", encoding="utf-8")
            self.assertIs(charger_choix(chemin).etat, EtatAccueil.INCONNU)
            chemin.write_text(
                json.dumps({"schema": "yourcut.connexion.accueil/1",
                            "choix": "compte", "role": "admin"}),
                encoding="utf-8",
            )
            charge = charger_choix(chemin)
            self.assertIs(charge.etat, EtatAccueil.INCONNU)
            self.assertFalse(charge.est_admin)
            self.assertIs(
                charger_choix(Path(tmp) / "absent.json").etat,
                EtatAccueil.INCONNU,
            )


class TestVue(unittest.TestCase):
    def test_vue_sans_champ_secret(self):
        a = AccueilNatif.premier_lancement()
        vue = a.vue_accueil()
        self.assertEqual(
            vue["actions"], ["se_connecter_navigateur", "continuer_sans_compte"]
        )
        self.assertEqual(vue["domaine_auth"], "quantum-mcp-nlox.vercel.app")
        self.assertIn("jamais votre mot de passe", vue["texte_connexion"])
        for cle in vue:
            self.assertNotIn("password", cle)
            self.assertNotIn("token", cle)

    def test_oublier_choix_revient_au_premier_lancement(self):
        a = AccueilNatif.premier_lancement()
        a.continuer_sans_compte()
        a.oublier_choix()
        self.assertIs(a.etat, EtatAccueil.INCONNU)
        self.assertEqual(a.email_prefill, EMAIL_SUGGERE)


if __name__ == "__main__":
    unittest.main()
