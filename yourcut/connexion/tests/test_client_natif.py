"""Client natif Quantum : échange PKCE, whoami gardien, révocation.

Transport factice injecté (aucun réseau sauf loopback 127.0.0.1 du
test d'écoute). Prouve le fail-closed : whoami non authentifié /
en panne / mal formé = pas de session ; scopes en plus = refus ;
rôle admin seulement via whoami ; aucun token en repr/persistance.
"""
import json
import os
import threading
import unittest
import urllib.parse
import urllib.request
from unittest import mock

from yourcut.connexion.accueil import ISSUER, AccueilNatif, EtatAccueil
from yourcut.connexion.client_natif import (
    ClientQuantumNatif, EcouteLoopback, ErreurServeurQuantum,
    connecter_via_navigateur, ouvrir_navigateur_systeme,
)

ENV_VIDE = {"YOURCUT_PREFILL_EMAIL": "", "YOURCUT_OAUTH_CLIENT_ID": "",
            "YOURCUT_OAUTH_REDIRECT_URI": ""}
ACCESS = "access-token-factice-0123456789"
REFRESH = "refresh-token-factice-0123456789"
CODE = "code-autorisation-factice"


class TransportFactice:
    """Réponses scriptées par chemin ; journalise (méthode, chemin,
    champs) sans jamais exposer de token dans les assertions."""

    def __init__(self, token=None, whoami=None, revoke_statut=200,
                 panne_sur=()):
        self.token = token if token is not None else (200, {
            "access_token": ACCESS, "refresh_token": REFRESH,
            "token_type": "Bearer", "expires_in": 900,
            "scope": "quantum:yourcut:read"})
        self.whoami = whoami if whoami is not None else (200, {
            "authenticated": True, "email": "compte@exemple.fr",
            "role": "user"})
        self.revoke_statut = revoke_statut
        self.panne_sur = set(panne_sur)
        self.appels = []

    def __call__(self, methode, url, en_tetes, corps, timeout):
        assert url.startswith(ISSUER + "/"), url
        chemin = url[len(ISSUER):]
        champs = dict(urllib.parse.parse_qsl(
            (corps or b"").decode("ascii"))) if corps else {}
        self.appels.append((methode, chemin, champs,
                            en_tetes.get("Authorization")))
        if chemin in self.panne_sur:
            raise OSError("panne simulée")
        statut, payload = {"/token": self.token, "/whoami": self.whoami,
                           "/revoke": (self.revoke_statut, {})}[chemin]
        corps_reponse = payload if isinstance(payload, bytes) \
            else json.dumps(payload).encode()
        return statut, {}, corps_reponse

    def chemins(self):
        return [c for _m, c, _f, _a in self.appels]


class ClientNatifTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, ENV_VIDE)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _flux(self, transport, accueil=None):
        accueil = accueil or AccueilNatif.premier_lancement()
        intention = accueil.demarrer_connexion(
            client_id="yourcut-natif",
            redirect_uri="http://127.0.0.1:49152/oauth/callback")
        client = ClientQuantumNatif(transport=transport)
        return accueil, intention, client

    def _terminer(self, transport, accueil=None):
        accueil, intention, client = self._flux(transport, accueil)
        session = client.terminer_connexion(
            accueil, code=CODE, state=intention["state"], iss=ISSUER,
            scopes_demandes=intention["scopes"])
        return accueil, session, client

    def test_flux_complet_connecte_role_serveur_user(self):
        transport = TransportFactice()
        accueil, session, _ = self._terminer(transport)
        self.assertIs(accueil.etat, EtatAccueil.CONNECTE)
        self.assertFalse(accueil.est_admin)
        self.assertTrue(session.active)
        self.assertEqual(transport.chemins(), ["/token", "/whoami"])
        champs = transport.appels[0][2]
        self.assertEqual(champs["grant_type"], "authorization_code")
        self.assertEqual(champs["client_id"], "yourcut-natif")
        self.assertTrue(43 <= len(champs["code_verifier"]) <= 128)
        self.assertEqual(transport.appels[1][3], f"Bearer {ACCESS}")
        # Aucun token dans repr ni persistance du choix.
        self.assertNotIn(ACCESS, repr(session))
        self.assertNotIn(REFRESH, repr(session))
        self.assertNotIn(ACCESS, json.dumps(accueil.vers_dict()))

    def test_admin_seulement_via_whoami(self):
        transport = TransportFactice(
            token=(200, {"access_token": ACCESS, "token_type": "Bearer",
                         "expires_in": 900, "role": "admin",
                         "scope": "quantum:yourcut:read"}),
            whoami=(200, {"authenticated": True, "role": "user"}))
        accueil, _s, _c = self._terminer(transport)
        self.assertFalse(accueil.est_admin)  # /token admin ignoré
        transport2 = TransportFactice(whoami=(
            200, {"authenticated": True, "role": "admin"}))
        accueil2, _s2, _c2 = self._terminer(transport2)
        self.assertTrue(accueil2.est_admin)

    def test_whoami_non_authentifie_ou_panne_pas_de_session(self):
        for whoami, panne in (
                ((200, {"authenticated": False, "role": "admin"}), ()),
                ((401, {"authenticated": True, "role": "admin"}), ()),
                ((200, b"pas du json"), ()),
                ((200, {"authenticated": "true", "role": "admin"}), ()),
                (None, ("/whoami",))):
            transport = TransportFactice(whoami=whoami, panne_sur=panne)
            accueil, intention, client = self._flux(transport)
            with self.assertRaises(ErreurServeurQuantum):
                client.terminer_connexion(
                    accueil, code=CODE, state=intention["state"],
                    iss=ISSUER, scopes_demandes=intention["scopes"])
            self.assertIs(accueil.etat, EtatAccueil.NON_CONNECTE)
            self.assertFalse(accueil.est_admin)
            self.assertIsNone(accueil.role_serveur)
            # Tokens de l'échange révoqués au mieux, jamais gardés.
            self.assertIn("/revoke", transport.chemins())

    def test_echange_refuse_scopes_en_plus_et_mal_forme(self):
        base = {"access_token": ACCESS, "token_type": "Bearer",
                "expires_in": 900, "scope": "quantum:yourcut:read"}
        for reponse in (
                {**base, "scope": "quantum:yourcut:read quantum:full"},
                {**base, "scope": ""},
                {**base, "token_type": "MAC"},
                {**base, "expires_in": 0},
                {**base, "expires_in": 10 ** 9},
                {**base, "access_token": "court"},
                (401, {"error": "invalid_grant"})):
            token = reponse if isinstance(reponse, tuple) else (200, reponse)
            transport = TransportFactice(token=token)
            accueil, intention, client = self._flux(transport)
            with self.assertRaises(ErreurServeurQuantum):
                client.terminer_connexion(
                    accueil, code=CODE, state=intention["state"],
                    iss=ISSUER, scopes_demandes=intention["scopes"])
            self.assertIs(accueil.etat, EtatAccueil.NON_CONNECTE)
            self.assertNotIn("/whoami", transport.chemins())

    def test_state_ou_iss_faux_aucun_appel_serveur(self):
        transport = TransportFactice()
        accueil, intention, client = self._flux(transport)
        with self.assertRaises(Exception):
            client.terminer_connexion(
                accueil, code=CODE, state="faux", iss=ISSUER,
                scopes_demandes=intention["scopes"])
        self.assertEqual(transport.appels, [])

    def test_revocation_serveur_et_effacement_immediat(self):
        transport = TransportFactice()
        accueil, session, client = self._terminer(transport)
        resultat = client.revoquer(session, accueil=accueil)
        self.assertEqual(resultat, {"local_efface": True,
                                    "coffre_efface": True,
                                    "serveur_confirme": True})
        self.assertFalse(session.active)
        self.assertIs(accueil.etat, EtatAccueil.NON_CONNECTE)
        revokes = [f for _m, c, f, _a in transport.appels
                   if c == "/revoke"]
        self.assertEqual([f["token"] for f in revokes], [REFRESH, ACCESS])

    def test_revocation_hors_ligne_locale_quand_meme(self):
        transport = TransportFactice(panne_sur=("/revoke",))
        accueil, session, client = self._terminer(transport)
        resultat = client.revoquer(session, accueil=accueil)
        self.assertTrue(resultat["local_efface"])
        self.assertFalse(resultat["serveur_confirme"])  # dit honnêtement
        self.assertFalse(session.active)
        self.assertFalse(accueil.est_admin)

    def test_navigateur_url_epinglee_seulement(self):
        accueil, intention, _c = self._flux(TransportFactice())
        ouvertes = []
        ouvrir_navigateur_systeme(
            intention, ouvreur=lambda u: ouvertes.append(u) or True)
        self.assertTrue(ouvertes[0].startswith(ISSUER + "/authorize?"))
        with self.assertRaises(ErreurServeurQuantum):
            ouvrir_navigateur_systeme(
                {"type": "ouvrir_navigateur_systeme",
                 "url_complete": "https://pirate.test/authorize?x=1"},
                ouvreur=lambda u: True)

    def test_loopback_retour_unique_sans_fuite(self):
        with EcouteLoopback() as ecoute:
            self.assertTrue(ecoute.redirect_uri.startswith(
                "http://127.0.0.1:"))
            resultat = {}

            def attendre():
                resultat["retour"] = ecoute.attendre(timeout=5)

            fil = threading.Thread(target=attendre)
            fil.start()
            url = (ecoute.redirect_uri +
                   f"?code={CODE}&state=etat&iss=" +
                   urllib.parse.quote(ISSUER, safe=""))
            with urllib.request.urlopen(url, timeout=5) as reponse:
                page = reponse.read().decode()
                self.assertEqual(
                    reponse.headers.get("Referrer-Policy"), "no-referrer")
                self.assertEqual(
                    reponse.headers.get("Cache-Control"), "no-store")
            fil.join(timeout=5)
            self.assertEqual(resultat["retour"]["code"], CODE)
            self.assertNotIn(CODE, page)  # code jamais réaffiché

    def test_connecter_via_navigateur_bout_en_bout_factice(self):
        transport = TransportFactice(whoami=(
            200, {"authenticated": True, "role": "admin"}))
        accueil = AccueilNatif.premier_lancement()
        client = ClientQuantumNatif(transport=transport)

        def navigateur(url):
            # Simule le navigateur système + serveur d'auth : suit le
            # redirect_uri loopback avec code/state/iss.
            parametres = dict(urllib.parse.parse_qsl(
                urllib.parse.urlsplit(url).query))
            self.assertEqual(parametres["code_challenge_method"], "S256")
            retour = (parametres["redirect_uri"] +
                      f"?code={CODE}&state={parametres['state']}&iss=" +
                      urllib.parse.quote(ISSUER, safe=""))

            def suivre():
                with urllib.request.urlopen(retour, timeout=5):
                    pass

            # Le navigateur système rend la main immédiatement.
            threading.Thread(target=suivre, daemon=True).start()
            return True

        session = connecter_via_navigateur(
            accueil, client=client, client_id="yourcut-natif",
            ouvreur=navigateur, timeout=10)
        self.assertIs(accueil.etat, EtatAccueil.CONNECTE)
        self.assertTrue(accueil.est_admin)
        self.assertTrue(session.active)
        # Aucun e-mail livré : pas de login_hint sans config locale.
        self.assertEqual(accueil.email_prefill, "")


class DurcissementTest(unittest.TestCase):
    """Gardes ajoutés à l'audit 2026-12-22 : revalidation de
    l'échange, whoami borné, révocation typée, loopback Host,
    aucun proxy d'environnement."""

    def setUp(self):
        patcher = mock.patch.dict(os.environ, ENV_VIDE)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _echange(self, **surcharges):
        accueil = AccueilNatif.premier_lancement()
        intention = accueil.demarrer_connexion(
            client_id="yourcut-natif",
            redirect_uri="http://127.0.0.1:49152/oauth/callback")
        echange = accueil.recevoir_retour_oauth(
            state=intention["state"], iss=ISSUER)
        echange.update(surcharges)
        return echange

    def test_echange_revalide_scopes_redirect_resource_sans_reseau(self):
        transport = TransportFactice()
        client = ClientQuantumNatif(transport=transport)
        # quantum:full demandé en contournant l'accueil : refusé ici.
        with self.assertRaises(ErreurServeurQuantum):
            client.echanger_code(self._echange(), CODE, ["quantum:full"])
        with self.assertRaises(ErreurServeurQuantum):
            client.echanger_code(
                self._echange(redirect_uri="http://pirate.test/cb"),
                CODE, ["quantum:yourcut:read"])
        with self.assertRaises(ErreurServeurQuantum):
            client.echanger_code(
                self._echange(resource="https://pirate.test/mcp"),
                CODE, ["quantum:yourcut:read"])
        with self.assertRaises(ErreurServeurQuantum):
            client.echanger_code(
                self._echange(client_id="mauvais id!"),
                CODE, ["quantum:yourcut:read"])
        self.assertEqual(transport.appels, [])  # aucun appel réseau

    def test_whoami_champs_mal_formes_ecartes_sans_privilege(self):
        transport = TransportFactice(whoami=(200, {
            "authenticated": True, "email": "pas-un-email",
            "role": "Admin<script>" + "x" * 200}))
        accueil = AccueilNatif.premier_lancement()
        intention = accueil.demarrer_connexion(
            client_id="yourcut-natif",
            redirect_uri="http://127.0.0.1:49152/oauth/callback")
        client = ClientQuantumNatif(transport=transport)
        client.terminer_connexion(
            accueil, code=CODE, state=intention["state"], iss=ISSUER,
            scopes_demandes=intention["scopes"])
        self.assertIs(accueil.etat, EtatAccueil.CONNECTE)
        self.assertFalse(accueil.est_admin)
        self.assertIsNone(accueil.role_serveur)
        self.assertIsNone(accueil.email_compte)

    def test_revocation_token_type_hint(self):
        transport = TransportFactice()
        accueil = AccueilNatif.premier_lancement()
        intention = accueil.demarrer_connexion(
            client_id="yourcut-natif",
            redirect_uri="http://127.0.0.1:49152/oauth/callback")
        client = ClientQuantumNatif(transport=transport)
        session = client.terminer_connexion(
            accueil, code=CODE, state=intention["state"], iss=ISSUER,
            scopes_demandes=intention["scopes"])
        client.revoquer(session, accueil=accueil)
        indices = [f.get("token_type_hint")
                   for _m, c, f, _a in transport.appels if c == "/revoke"]
        self.assertEqual(indices, ["refresh_token", "access_token"])

    def test_loopback_host_etranger_ne_brule_pas_le_retour(self):
        with EcouteLoopback() as ecoute:
            resultat = {}
            fil = threading.Thread(
                target=lambda: resultat.update(
                    retour=ecoute.attendre(timeout=5)))
            fil.start()
            # Sonde tierce : mauvais Host, puis méthode interdite.
            requete = urllib.request.Request(
                ecoute.redirect_uri + f"?code={CODE}&state=etat",
                headers={"Host": "pirate.test"})
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(requete, timeout=5)
            self.assertEqual(ctx.exception.code, 404)
            requete_post = urllib.request.Request(
                ecoute.redirect_uri, data=b"x", method="POST")
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(requete_post, timeout=5)
            self.assertEqual(ctx.exception.code, 405)
            # Le vrai retour passe ensuite, intact.
            with urllib.request.urlopen(
                    ecoute.redirect_uri + f"?code={CODE}&state=etat",
                    timeout=5):
                pass
            fil.join(timeout=5)
            self.assertEqual(resultat["retour"]["code"], CODE)

    def test_transport_sans_proxy_environnement(self):
        from yourcut.connexion import client_natif
        gestionnaires = {}

        class FauxOuvreur:
            def open(self, requete, timeout=None):
                raise urllib.error.URLError("factice")

        def faux_build_opener(*handlers):
            gestionnaires["handlers"] = handlers
            return FauxOuvreur()

        with mock.patch.object(urllib.request, "build_opener",
                               faux_build_opener):
            with self.assertRaises(urllib.error.URLError):
                client_natif._transport_urllib(
                    "GET", ISSUER + "/whoami", {}, None, 1.0)
        proxies = [h for h in gestionnaires["handlers"]
                   if isinstance(h, urllib.request.ProxyHandler)]
        self.assertEqual(len(proxies), 1)
        self.assertEqual(proxies[0].proxies, {})


if __name__ == "__main__":
    unittest.main()
