"""Tests du modèle d'accueil natif (premier lancement).

Invariants : aucun e-mail livré en dur (config locale seulement,
sans privilège), OAuth 2.1 + PKCE S256 vers l'issuer Quantum unique,
whoami accepté uniquement après un flux OAuth complet, rôle admin
serveur seulement.
"""
import base64
import hashlib
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yourcut.connexion.accueil import (
    CLIENT_ID_OFFICIEL, DOMAINE_AUTH, ISSUER, URL_AUTH, AccueilNatif,
    EtatAccueil, charger_choix, enregistrer_choix,
)
from yourcut.connexion.modele import DonneeInvalide, TransitionInterdite

CLIENT_ID = "yourcut-natif-test"
REDIRECT_URI = "http://127.0.0.1:8765/callback"
EMAIL_LOCAL = "perso@exemple.fr"


def demarrer(a, **kw):
    kw.setdefault("client_id", CLIENT_ID)
    kw.setdefault("redirect_uri", REDIRECT_URI)
    return a.demarrer_connexion(**kw)


def retour(a, intention, **kw):
    kw.setdefault("state", intention["state"])
    kw.setdefault("iss", ISSUER)
    return a.recevoir_retour_oauth(**kw)


class AccueilTest(unittest.TestCase):
    def setUp(self):
        # Aucune config locale héritée de la machine de test.
        env = mock.patch.dict(os.environ, {
            "YOURCUT_PREFILL_EMAIL": "",
            "YOURCUT_OAUTH_CLIENT_ID": "",
            "YOURCUT_OAUTH_REDIRECT_URI": "",
        })
        env.start()
        self.addCleanup(env.stop)

    def _en_attente_whoami(self, a=None):
        a = a or AccueilNatif.premier_lancement()
        retour(a, demarrer(a))
        return a


class TestPremierLancement(AccueilTest):
    def test_inconnu_sans_email_livre_sans_privilege(self):
        a = AccueilNatif.premier_lancement()
        self.assertIs(a.etat, EtatAccueil.INCONNU)
        # Aucun e-mail codé dans le produit : défaut vide.
        self.assertEqual(a.email_prefill, "")
        self.assertTrue(a.afficher_ecran_accueil)
        self.assertFalse(a.est_admin)
        self.assertIsNone(a.email_compte)
        self.assertIsNone(a.choix)

    def test_email_config_locale_seulement_sans_privilege(self):
        with mock.patch.dict(os.environ,
                             {"YOURCUT_PREFILL_EMAIL": EMAIL_LOCAL}):
            a = AccueilNatif.premier_lancement()
        self.assertEqual(a.email_prefill, EMAIL_LOCAL)
        self.assertIs(a.etat, EtatAccueil.INCONNU)
        self.assertFalse(a.est_admin)
        # Config locale invalide = vide, jamais un privilège.
        with mock.patch.dict(os.environ,
                             {"YOURCUT_PREFILL_EMAIL": "pas-un-email"}):
            self.assertEqual(
                AccueilNatif.premier_lancement().email_prefill, "")
        # Explicite (config de l'appelant natif) aussi accepté.
        b = AccueilNatif.premier_lancement(email_prefill=EMAIL_LOCAL)
        self.assertEqual(b.email_prefill, EMAIL_LOCAL)
        self.assertFalse(b.est_admin)

    def test_email_prefill_modifiable_et_effacable_sans_effet(self):
        a = AccueilNatif.premier_lancement()
        a.modifier_email_prefill("  Autre@Exemple.fr ")
        self.assertEqual(a.email_prefill, "autre@exemple.fr")
        self.assertIs(a.etat, EtatAccueil.INCONNU)
        self.assertFalse(a.est_admin)
        a.modifier_email_prefill("")
        self.assertEqual(a.email_prefill, "")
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


class TestConnexionNavigateurSysteme(AccueilTest):
    def test_demarrer_pkce_s256_ne_connecte_pas(self):
        a = AccueilNatif.premier_lancement()
        intention = demarrer(a)
        self.assertEqual(intention["type"], "ouvrir_navigateur_systeme")
        self.assertEqual(intention["url"], URL_AUTH)
        self.assertTrue(intention["url"].endswith("/authorize"))
        self.assertEqual(intention["issuer"], ISSUER)
        self.assertEqual(intention["code_challenge_method"], "S256")
        self.assertTrue(intention["state"])
        self.assertTrue(intention["code_challenge"])
        self.assertNotIn("code_verifier", intention)
        self.assertIn("code_challenge_method=S256",
                      intention["url_complete"])
        self.assertIn("response_type=code", intention["url_complete"])
        self.assertEqual(intention["scope"], "quantum:yourcut:read")
        self.assertIsNone(intention["login_hint"])  # aucun e-mail livré
        self.assertIs(a.etat, EtatAccueil.NON_CONNECTE)
        self.assertTrue(a.en_attente_navigateur)
        self.assertFalse(a.est_admin)
        # Le verifier remis au retour correspond au challenge S256.
        echange = retour(a, intention)
        attendu = base64.urlsafe_b64encode(hashlib.sha256(
            echange["code_verifier"].encode("ascii")).digest()
        ).rstrip(b"=").decode("ascii")
        self.assertEqual(attendu, intention["code_challenge"])
        self.assertGreaterEqual(len(echange["code_verifier"]), 43)

    def test_login_hint_email_local_seulement(self):
        a = AccueilNatif.premier_lancement(email_prefill=EMAIL_LOCAL)
        intention = demarrer(a)
        self.assertEqual(intention["login_hint"], EMAIL_LOCAL)
        self.assertFalse(a.est_admin)

    def test_client_officiel_par_defaut_override_dev(self):
        # Lot local : défaut officiel yourcut-natif sans config ;
        # argument/env = override dev/test seulement.
        self.assertEqual(CLIENT_ID_OFFICIEL, "yourcut-natif")
        a = AccueilNatif.premier_lancement()
        intention = a.demarrer_connexion(redirect_uri=REDIRECT_URI)
        self.assertEqual(intention["client_id"], "yourcut-natif")
        self.assertIn("client_id=yourcut-natif",
                      intention["url_complete"])
        self.assertEqual(intention["scope"], "quantum:yourcut:read")
        b = AccueilNatif.premier_lancement()
        with mock.patch.dict(os.environ,
                             {"YOURCUT_OAUTH_CLIENT_ID": "dev-client"}):
            self.assertEqual(
                b.demarrer_connexion(
                    redirect_uri=REDIRECT_URI)["client_id"],
                "dev-client")
        c = AccueilNatif.premier_lancement()
        with self.assertRaises(DonneeInvalide):
            c.demarrer_connexion(client_id="mauvais id!",
                                 redirect_uri=REDIRECT_URI)
        self.assertFalse(c.en_attente_navigateur)

    def test_redirect_et_scopes_invalides_refus_ferme(self):
        a = AccueilNatif.premier_lancement()
        with self.assertRaises(DonneeInvalide):
            demarrer(a, redirect_uri="http://exemple.fr/callback")
        with self.assertRaises(DonneeInvalide):
            demarrer(a, redirect_uri="https://exemple.fr/cb#fragment")
        with self.assertRaises(DonneeInvalide):
            demarrer(a, scopes=["quantum:full"])
        with self.assertRaises(DonneeInvalide):
            demarrer(a, scopes=["quantum:yourcut:admin"])
        self.assertFalse(a.en_attente_navigateur)

    def test_retour_oauth_seul_ne_connecte_pas(self):
        a = AccueilNatif.premier_lancement()
        retour(a, demarrer(a))
        self.assertIs(a.etat, EtatAccueil.NON_CONNECTE)
        self.assertFalse(a.en_attente_navigateur)
        self.assertFalse(a.est_admin)

    def test_retour_state_ou_iss_invalide_refuse_et_consomme(self):
        for kw in ({"state": "faux"}, {"state": None},
                   {"iss": "https://autre.exemple"}):
            a = AccueilNatif.premier_lancement()
            intention = demarrer(a)
            with self.assertRaises(TransitionInterdite, msg=str(kw)):
                retour(a, intention, **kw)
            self.assertIs(a.etat, EtatAccueil.NON_CONNECTE)
            self.assertFalse(a.est_admin)
            # Flux consommé : même le bon retour ensuite est un rejeu.
            with self.assertRaises(TransitionInterdite):
                retour(a, intention)
            with self.assertRaises(TransitionInterdite):
                a.confirmer_whoami(
                    {"authenticated": True, "role": "admin"})

    def test_annuler_et_echec_navigateur(self):
        a = AccueilNatif.premier_lancement()
        demarrer(a)
        a.annuler_connexion()
        self.assertIs(a.etat, EtatAccueil.NON_CONNECTE)
        self.assertIn("annulée", a.message)
        demarrer(a)
        a.echec_navigateur()
        self.assertIn(DOMAINE_AUTH, a.message)
        with self.assertRaises(TransitionInterdite):
            a.annuler_connexion()

    def test_retour_sans_attente_refuse(self):
        a = AccueilNatif.premier_lancement()
        with self.assertRaises(TransitionInterdite):
            a.recevoir_retour_oauth(state="x", iss=ISSUER)


class TestWhoamiEtAdmin(AccueilTest):
    def test_whoami_admin_serveur_seul_donne_admin(self):
        a = self._en_attente_whoami()
        a.confirmer_whoami(
            {"authenticated": True, "email": EMAIL_LOCAL, "role": "admin"}
        )
        self.assertIs(a.etat, EtatAccueil.CONNECTE)
        self.assertTrue(a.est_admin)
        self.assertFalse(a.afficher_ecran_accueil)

    def test_email_local_avec_role_user_pas_admin(self):
        # Le cœur de la règle : l'e-mail local ne vaut aucun privilège,
        # même confirmé par le serveur avec un rôle non-admin.
        a = AccueilNatif.premier_lancement(email_prefill=EMAIL_LOCAL)
        self._en_attente_whoami(a)
        a.confirmer_whoami(
            {"authenticated": True, "email": EMAIL_LOCAL, "role": "user"}
        )
        self.assertIs(a.etat, EtatAccueil.CONNECTE)
        self.assertFalse(a.est_admin)

    def test_roles_non_admins(self):
        for role in (None, "", "Admin", "ADMIN", "superadmin", 1, True):
            a = self._en_attente_whoami()
            a.confirmer_whoami(
                {"authenticated": True, "email": "x@exemple.fr", "role": role}
            )
            self.assertFalse(a.est_admin, f"role={role!r}")

    def test_whoami_sans_flux_oauth_refuse(self):
        # Depuis INCONNU, sans démarrage ni retour navigateur.
        a = AccueilNatif.premier_lancement()
        with self.assertRaises(TransitionInterdite):
            a.confirmer_whoami({"authenticated": True,
                                "email": "x@exemple.fr", "role": "admin"})
        self.assertIs(a.etat, EtatAccueil.INCONNU)
        self.assertFalse(a.est_admin)
        # Flux démarré mais retour navigateur pas encore validé.
        b = AccueilNatif.premier_lancement()
        demarrer(b)
        with self.assertRaises(TransitionInterdite):
            b.confirmer_whoami({"authenticated": True, "role": "admin"})
        self.assertFalse(b.est_admin)
        # Choix « compte » restauré : whoami seul ne reconnecte pas.
        c = AccueilNatif.depuis_dict(
            {"schema": "yourcut.connexion.accueil/1", "choix": "compte",
             "email_prefill": EMAIL_LOCAL})
        with self.assertRaises(TransitionInterdite):
            c.confirmer_whoami({"authenticated": True, "role": "admin"})
        self.assertFalse(c.est_admin)

    def test_whoami_rejeu_apres_succes_refuse(self):
        a = self._en_attente_whoami()
        a.confirmer_whoami({"authenticated": True, "role": "user"})
        with self.assertRaises(TransitionInterdite):
            a.confirmer_whoami({"authenticated": True, "role": "admin"})
        self.assertFalse(a.est_admin)

    def test_whoami_non_authentifie_reste_non_connecte(self):
        for payload in (
            {"authenticated": False, "email": EMAIL_LOCAL, "role": "admin"},
            {"email": EMAIL_LOCAL, "role": "admin"},
            {"authenticated": "true", "role": "admin"},
            {},
        ):
            a = self._en_attente_whoami()
            a.confirmer_whoami(payload)
            self.assertIs(a.etat, EtatAccueil.NON_CONNECTE, payload)
            self.assertFalse(a.est_admin)
            self.assertIsNone(a.role_serveur)

    def test_whoami_mal_forme_refuse(self):
        a = self._en_attente_whoami()
        with self.assertRaises(DonneeInvalide):
            a.confirmer_whoami("admin")
        self.assertIs(a.etat, EtatAccueil.NON_CONNECTE)
        self.assertFalse(a.est_admin)

    def test_whoami_en_mode_local_refuse(self):
        a = AccueilNatif.premier_lancement()
        a.continuer_sans_compte()
        with self.assertRaises(TransitionInterdite):
            a.confirmer_whoami({"authenticated": True, "role": "admin"})
        self.assertFalse(a.est_admin)

    def test_deconnecter_puis_local(self):
        a = self._en_attente_whoami()
        a.confirmer_whoami({"authenticated": True, "role": "admin"})
        with self.assertRaises(TransitionInterdite):
            a.continuer_sans_compte()
        with self.assertRaises(TransitionInterdite):
            demarrer(a)
        a.deconnecter()
        self.assertIs(a.etat, EtatAccueil.NON_CONNECTE)
        self.assertFalse(a.est_admin)
        self.assertIsNone(a.role_serveur)
        a.continuer_sans_compte()
        self.assertIs(a.etat, EtatAccueil.LOCAL_SANS_COMPTE)


class TestPersistanceSansSecret(AccueilTest):
    def _connecte_admin(self):
        a = self._en_attente_whoami()
        a.confirmer_whoami(
            {"authenticated": True, "email": EMAIL_LOCAL, "role": "admin"}
        )
        return a

    def test_vers_dict_choix_et_email_local_seulement(self):
        a = self._connecte_admin()
        d = a.vers_dict()
        self.assertEqual(set(d), {"schema", "choix", "email_prefill"})
        self.assertEqual(d["choix"], "compte")
        texte = json.dumps(d)
        for interdit in ("admin", "token", "password", "role", "connecte",
                         "verifier", "state"):
            self.assertNotIn(interdit, texte)

    def test_restauration_compte_repart_non_connecte(self):
        a = self._connecte_admin()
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
        self.assertEqual(b.email_prefill, "")

    def test_fichier_trafique_refuse(self):
        base = AccueilNatif.premier_lancement().vers_dict()
        for cle, valeur in (
            ("role", "admin"), ("est_admin", True), ("token", "x"),
            ("password", "x"), ("code_verifier", "x"), ("state", "x"),
            ("choix", "connecte"), ("schema", "autre"),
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


class TestVue(AccueilTest):
    def test_vue_sans_champ_secret(self):
        a = AccueilNatif.premier_lancement()
        vue = a.vue_accueil()
        self.assertEqual(
            vue["actions"], ["se_connecter_navigateur", "continuer_sans_compte"]
        )
        self.assertEqual(vue["domaine_auth"], DOMAINE_AUTH)
        self.assertEqual(vue["email_prefill"], "")
        self.assertIn("jamais votre mot de passe", vue["texte_connexion"])
        for cle in vue:
            for interdit in ("password", "token", "verifier", "state",
                             "role"):
                self.assertNotIn(interdit, cle)

    def test_oublier_choix_revient_au_premier_lancement(self):
        a = AccueilNatif.premier_lancement(email_prefill=EMAIL_LOCAL)
        a.continuer_sans_compte()
        a.oublier_choix()
        self.assertIs(a.etat, EtatAccueil.INCONNU)
        self.assertEqual(a.email_prefill, "")


if __name__ == "__main__":
    unittest.main()
