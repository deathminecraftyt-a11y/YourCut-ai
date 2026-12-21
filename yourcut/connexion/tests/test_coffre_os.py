"""Coffre OS du refresh token : fail-closed, aucun repli fichier/env.

Runner factice injecté (aucun vrai trousseau touché, aucun réseau).
Prouve : secret par stdin jamais argv, backend absent = refus,
enveloppe stricte, stockage après whoami seulement, échec coffre =
session abandonnée/révoquée, restauration = grant refresh +
rotation au coffre + whoami gardien, révocation efface le coffre.
"""
import json
import os
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from yourcut.connexion.accueil import ISSUER, AccueilNatif, EtatAccueil
from yourcut.connexion.client_natif import (
    ClientQuantumNatif, ErreurServeurQuantum,
)
from yourcut.connexion.coffre_os import CoffreOS, ErreurCoffre

ENV_VIDE = {"YOURCUT_PREFILL_EMAIL": "", "YOURCUT_OAUTH_CLIENT_ID": "",
            "YOURCUT_OAUTH_REDIRECT_URI": ""}
ACCESS = "access-token-factice-0123456789"
ACCESS2 = "access-token-factice-9876543210"
REFRESH = "refresh-token-factice-0123456789"
REFRESH2 = "refresh-token-factice-9876543210"
CODE = "code-autorisation-factice"
CLIENT = "yourcut-natif"
SCOPES = ("quantum:yourcut:read",)


class RunnerFactice:
    """Simule secret-tool/security : magasin mémoire, journal argv."""

    def __init__(self, rc_store=0):
        self.magasin = {}
        self.appels = []
        self.rc_store = rc_store

    def __call__(self, argv, stdin_texte):
        self.appels.append((list(argv), stdin_texte))
        if "store" in argv or "add-generic-password" in argv:
            if self.rc_store != 0:
                return self.rc_store, ""
            compte = argv[argv.index("account") + 1] \
                if "account" in argv else argv[argv.index("-a") + 1]
            self.magasin[compte] = (stdin_texte or "").strip()
            return 0, ""
        if "lookup" in argv or "find-generic-password" in argv:
            compte = argv[argv.index("account") + 1] \
                if "account" in argv else argv[argv.index("-a") + 1]
            if compte in self.magasin:
                return 0, self.magasin[compte] + "\n"
            return 1, ""
        if "clear" in argv or "delete-generic-password" in argv:
            compte = argv[argv.index("account") + 1] \
                if "account" in argv else argv[argv.index("-a") + 1]
            return (0, "") if self.magasin.pop(compte, None) else (1, "")
        return 2, ""


def coffre_linux(runner):
    return CoffreOS(platform="linux", runner=runner,
                    which=lambda nom: "/usr/bin/" + nom)


class CoffreOSTest(unittest.TestCase):
    def test_linux_secret_par_stdin_jamais_argv(self):
        runner = RunnerFactice()
        coffre = coffre_linux(runner)
        self.assertEqual(coffre.backend(), "secret-service")
        coffre.enregistrer_refresh(CLIENT, SCOPES, REFRESH)
        argv, stdin_texte = runner.appels[0]
        self.assertEqual(argv[0], "secret-tool")
        self.assertNotIn(REFRESH, " ".join(argv))
        self.assertIn(REFRESH, stdin_texte)
        enveloppe = coffre.lire_refresh(CLIENT)
        self.assertEqual(enveloppe["refresh_token"], REFRESH)
        self.assertEqual(enveloppe["scopes"], SCOPES)
        self.assertNotIn(REFRESH, repr(coffre))
        self.assertTrue(coffre.effacer_refresh(CLIENT))
        self.assertIsNone(coffre.lire_refresh(CLIENT))

    def test_macos_trousseau_secret_par_stdin(self):
        runner = RunnerFactice()
        coffre = CoffreOS(platform="darwin", runner=runner,
                          which=lambda nom: "/usr/bin/security")
        self.assertEqual(coffre.backend(), "macos-keychain")
        coffre.enregistrer_refresh(CLIENT, SCOPES, REFRESH)
        argv, stdin_texte = runner.appels[0]
        self.assertEqual(argv[0], "security")
        self.assertNotIn(REFRESH, " ".join(argv))
        self.assertIn(REFRESH, stdin_texte)
        self.assertEqual(coffre.lire_refresh(CLIENT)["refresh_token"],
                         REFRESH)

    def test_backend_absent_refus_sans_repli(self):
        for platform, which in (("linux", lambda nom: None),
                                ("darwin", lambda nom: None),
                                ("android", lambda nom: "/x"),
                                ("freebsd", lambda nom: "/x")):
            coffre = CoffreOS(platform=platform,
                              runner=RunnerFactice(), which=which)
            self.assertIsNone(coffre.backend(), platform)
            with self.assertRaises(ErreurCoffre):
                coffre.enregistrer_refresh(CLIENT, SCOPES, REFRESH)
            with self.assertRaises(ErreurCoffre):
                coffre.lire_refresh(CLIENT)
            with self.assertRaises(ErreurCoffre):
                coffre.effacer_refresh(CLIENT)

    def test_echec_backend_refus(self):
        coffre = coffre_linux(RunnerFactice(rc_store=1))
        with self.assertRaises(ErreurCoffre):
            coffre.enregistrer_refresh(CLIENT, SCOPES, REFRESH)

    def test_enveloppe_stricte(self):
        runner = RunnerFactice()
        coffre = coffre_linux(runner)
        cas = [
            "pas du json",
            json.dumps({"v": 1, "client_id": CLIENT,
                        "scopes": list(SCOPES),
                        "refresh_token": REFRESH, "role": "admin"}),
            json.dumps({"v": 2, "client_id": CLIENT,
                        "scopes": list(SCOPES),
                        "refresh_token": REFRESH}),
            json.dumps({"v": 1, "client_id": "autre-client",
                        "scopes": list(SCOPES),
                        "refresh_token": REFRESH}),
            json.dumps({"v": 1, "client_id": CLIENT,
                        "scopes": ["quantum:full"],
                        "refresh_token": REFRESH}),
            json.dumps({"v": 1, "client_id": CLIENT,
                        "scopes": list(SCOPES),
                        "refresh_token": "court"}),
        ]
        for brut in cas:
            runner.magasin[CLIENT] = brut
            with self.assertRaises(ErreurCoffre, msg=brut):
                coffre.lire_refresh(CLIENT)
        with self.assertRaises(ErreurCoffre):
            coffre.enregistrer_refresh(CLIENT, ("quantum:full",), REFRESH)
        with self.assertRaises(ErreurCoffre):
            coffre.enregistrer_refresh("../etc", SCOPES, REFRESH)

    def test_aucun_repli_fichier_env_dans_le_source(self):
        source = Path(
            "yourcut/connexion/coffre_os.py").read_text(encoding="utf-8")
        for interdit in ("os.environ", "open(", "Path(",
                         "tempfile", "getenv", "shell=True"):
            self.assertNotIn(interdit, source)


class CoffreFactice:
    """Coffre mémoire pour l'intégration client (panne simulable)."""

    def __init__(self, panne_enregistrer=False):
        self.magasin = {}
        self.panne_enregistrer = panne_enregistrer

    def enregistrer_refresh(self, client_id, scopes, refresh_token):
        if self.panne_enregistrer:
            raise ErreurCoffre("coffre du système indisponible")
        self.magasin[client_id] = {
            "client_id": client_id, "scopes": tuple(scopes),
            "refresh_token": refresh_token}

    def lire_refresh(self, client_id):
        enveloppe = self.magasin.get(client_id)
        return dict(enveloppe) if enveloppe else None

    def effacer_refresh(self, client_id):
        return self.magasin.pop(client_id, None) is not None


class TransportFactice:
    """Réponses /token en file, whoami et revoke scriptés."""

    def __init__(self, tokens, whoami=None):
        self.tokens = list(tokens)
        self.whoami = whoami or (200, {"authenticated": True,
                                       "role": "user"})
        self.appels = []

    def __call__(self, methode, url, en_tetes, corps, timeout):
        assert url.startswith(ISSUER + "/"), url
        chemin = url[len(ISSUER):]
        champs = dict(urllib.parse.parse_qsl(
            (corps or b"").decode("ascii"))) if corps else {}
        self.appels.append((methode, chemin, champs))
        if chemin == "/token":
            statut, payload = self.tokens.pop(0)
        elif chemin == "/whoami":
            statut, payload = self.whoami
        else:
            statut, payload = 200, {}
        return statut, {}, json.dumps(payload).encode()

    def chemins(self):
        return [c for _m, c, _f in self.appels]


def reponse_token(access=ACCESS, refresh=REFRESH):
    payload = {"access_token": access, "token_type": "Bearer",
               "expires_in": 900, "scope": "quantum:yourcut:read"}
    if refresh is not None:
        payload["refresh_token"] = refresh
    return 200, payload


class IntegrationCoffreTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, ENV_VIDE)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _connexion(self, transport, coffre):
        accueil = AccueilNatif.premier_lancement()
        intention = accueil.demarrer_connexion(
            client_id=CLIENT,
            redirect_uri="http://127.0.0.1:49152/oauth/callback")
        client = ClientQuantumNatif(transport=transport, coffre=coffre)
        session = client.terminer_connexion(
            accueil, code=CODE, state=intention["state"], iss=ISSUER,
            scopes_demandes=intention["scopes"])
        return accueil, session, client

    def test_connexion_persiste_refresh_au_coffre(self):
        transport = TransportFactice([reponse_token()])
        coffre = CoffreFactice()
        accueil, session, client = self._connexion(transport, coffre)
        self.assertIs(accueil.etat, EtatAccueil.CONNECTE)
        self.assertTrue(session.refresh_persiste)
        self.assertEqual(
            coffre.magasin[CLIENT]["refresh_token"], REFRESH)
        resultat = client.revoquer(session, accueil=accueil)
        self.assertEqual(resultat, {"local_efface": True,
                                    "coffre_efface": True,
                                    "serveur_confirme": True})
        self.assertEqual(coffre.magasin, {})
        self.assertIs(accueil.etat, EtatAccueil.NON_CONNECTE)

    def test_coffre_en_panne_session_abandonnee_revoquee(self):
        transport = TransportFactice([reponse_token()])
        coffre = CoffreFactice(panne_enregistrer=True)
        accueil = AccueilNatif.premier_lancement()
        intention = accueil.demarrer_connexion(
            client_id=CLIENT,
            redirect_uri="http://127.0.0.1:49152/oauth/callback")
        client = ClientQuantumNatif(transport=transport, coffre=coffre)
        with self.assertRaises(ErreurCoffre):
            client.terminer_connexion(
                accueil, code=CODE, state=intention["state"], iss=ISSUER,
                scopes_demandes=intention["scopes"])
        self.assertIs(accueil.etat, EtatAccueil.NON_CONNECTE)
        self.assertFalse(accueil.est_admin)
        self.assertEqual(coffre.magasin, {})
        self.assertIn("/revoke", transport.chemins())

    def test_sans_refresh_emis_et_coffre_exige_refus(self):
        transport = TransportFactice([reponse_token(refresh=None)])
        coffre = CoffreFactice()
        accueil = AccueilNatif.premier_lancement()
        intention = accueil.demarrer_connexion(
            client_id=CLIENT,
            redirect_uri="http://127.0.0.1:49152/oauth/callback")
        client = ClientQuantumNatif(transport=transport, coffre=coffre)
        with self.assertRaises(ErreurCoffre):
            client.terminer_connexion(
                accueil, code=CODE, state=intention["state"], iss=ISSUER,
                scopes_demandes=intention["scopes"])
        self.assertIs(accueil.etat, EtatAccueil.NON_CONNECTE)
        self.assertIn("/revoke", transport.chemins())

    def test_restauration_rotation_et_whoami_gardien(self):
        transport = TransportFactice(
            [reponse_token(access=ACCESS2, refresh=REFRESH2)],
            whoami=(200, {"authenticated": True, "role": "admin"}))
        coffre = CoffreFactice()
        coffre.enregistrer_refresh(CLIENT, SCOPES, REFRESH)
        accueil = AccueilNatif.premier_lancement()
        client = ClientQuantumNatif(transport=transport, coffre=coffre)
        session = client.restaurer_session(accueil, CLIENT)
        self.assertIs(accueil.etat, EtatAccueil.CONNECTE)
        self.assertTrue(accueil.est_admin)  # rôle whoami seulement
        self.assertTrue(session.active)
        self.assertTrue(session.refresh_persiste)
        champs = transport.appels[0][2]
        self.assertEqual(champs["grant_type"], "refresh_token")
        self.assertEqual(champs["refresh_token"], REFRESH)
        # Rotation : l'ancien refresh est remplacé au coffre.
        self.assertEqual(
            coffre.magasin[CLIENT]["refresh_token"], REFRESH2)
        self.assertEqual(transport.chemins(), ["/token", "/whoami"])

    def test_restauration_absente_aucun_appel(self):
        transport = TransportFactice([])
        accueil = AccueilNatif.premier_lancement()
        client = ClientQuantumNatif(
            transport=transport, coffre=CoffreFactice())
        self.assertIsNone(client.restaurer_session(accueil, CLIENT))
        self.assertEqual(transport.appels, [])
        self.assertIs(accueil.etat, EtatAccueil.INCONNU)

    def test_restauration_sans_coffre_refus(self):
        transport = TransportFactice([])
        client = ClientQuantumNatif(transport=transport)
        with self.assertRaises(ErreurCoffre):
            client.restaurer_session(
                AccueilNatif.premier_lancement(), CLIENT)
        self.assertEqual(transport.appels, [])

    def test_restauration_whoami_refuse_coffre_efface(self):
        transport = TransportFactice(
            [reponse_token(access=ACCESS2, refresh=REFRESH2)],
            whoami=(200, {"authenticated": False, "role": "admin"}))
        coffre = CoffreFactice()
        coffre.enregistrer_refresh(CLIENT, SCOPES, REFRESH)
        accueil = AccueilNatif.premier_lancement()
        client = ClientQuantumNatif(transport=transport, coffre=coffre)
        with self.assertRaises(ErreurServeurQuantum):
            client.restaurer_session(accueil, CLIENT)
        self.assertIs(accueil.etat, EtatAccueil.NON_CONNECTE)
        self.assertFalse(accueil.est_admin)
        self.assertEqual(coffre.magasin, {})  # jamais rejoué
        self.assertIn("/revoke", transport.chemins())

    def test_restauration_grant_refuse_coffre_efface(self):
        transport = TransportFactice([(401, {"error": "invalid_grant"})])
        coffre = CoffreFactice()
        coffre.enregistrer_refresh(CLIENT, SCOPES, REFRESH)
        accueil = AccueilNatif.premier_lancement()
        client = ClientQuantumNatif(transport=transport, coffre=coffre)
        with self.assertRaises(ErreurServeurQuantum):
            client.restaurer_session(accueil, CLIENT)
        self.assertIs(accueil.etat, EtatAccueil.NON_CONNECTE)
        self.assertEqual(coffre.magasin, {})

    def test_renouveler_rotation_puis_echec_efface_tout(self):
        transport = TransportFactice([
            reponse_token(),
            reponse_token(access=ACCESS2, refresh=REFRESH2)])
        coffre = CoffreFactice()
        accueil, session, client = self._connexion(transport, coffre)
        client.renouveler(session)
        self.assertTrue(session.active)
        self.assertEqual(
            coffre.magasin[CLIENT]["refresh_token"], REFRESH2)
        # Renouvellement suivant refusé par whoami : tout effacé.
        transport.tokens.append(
            reponse_token(access=ACCESS, refresh=REFRESH))
        transport.whoami = (401, {"authenticated": False})
        with self.assertRaises(ErreurServeurQuantum):
            client.renouveler(session)
        self.assertFalse(session.active)
        self.assertFalse(session.refresh_persiste)
        self.assertEqual(coffre.magasin, {})

    def test_revoquer_refresh_persiste_sans_session(self):
        transport = TransportFactice([])
        coffre = CoffreFactice()
        coffre.enregistrer_refresh(CLIENT, SCOPES, REFRESH)
        client = ClientQuantumNatif(transport=transport, coffre=coffre)
        resultat = client.revoquer_refresh_persiste(CLIENT)
        self.assertTrue(resultat["coffre_efface"])
        self.assertTrue(resultat["serveur_confirme"])
        self.assertEqual(coffre.magasin, {})
        champs = transport.appels[0][2]
        self.assertEqual(champs["token"], REFRESH)
        # Deuxième fois : rien à révoquer, aucun appel.
        resultat = client.revoquer_refresh_persiste(CLIENT)
        self.assertTrue(resultat["rien_a_revoquer"])
        self.assertEqual(len(transport.appels), 1)


if __name__ == "__main__":
    unittest.main()
