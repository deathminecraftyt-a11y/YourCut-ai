"""Scopes YourCut côté client : allowlist yourcut-only, fail-closed.

Contrat : docs/connexion/spec-serveur-scopes-yourcut.md +
docs/connexion-quantum.md §6. L'app YourCut ne demande, n'accepte
et ne persiste QUE quantum:yourcut:read|write. quantum:full, les
scopes des autres services (chat/wiki/search/hub/releases/
ecosystem), les jokers et les formes mal formées sont refusés en
bloc à chaque couche : accueil, client natif (même en contournant
l'accueil), réponse /token, whoami, coffre OS. Aucun réseau.
"""
import json
import os
import time
import unittest
from unittest import mock

from yourcut.connexion.accueil import (
    ISSUER, SCOPES_AUTORISES, SCOPES_DEFAUT, AccueilNatif,
)
from yourcut.connexion.client_natif import (
    ClientQuantumNatif, ErreurServeurQuantum, SessionNatif,
)
from yourcut.connexion.coffre_os import CoffreOS, ErreurCoffre
from yourcut.connexion.modele import DonneeInvalide

ENV_VIDE = {"YOURCUT_PREFILL_EMAIL": "", "YOURCUT_OAUTH_CLIENT_ID": "",
            "YOURCUT_OAUTH_REDIRECT_URI": ""}
CLIENT = "yourcut-natif"
REDIRECT = "http://127.0.0.1:49152/oauth/callback"
ACCESS = "access-token-factice-0123456789"
REFRESH = "refresh-token-factice-0123456789"
CODE = "code-autorisation-factice"
READ = "quantum:yourcut:read"
WRITE = "quantum:yourcut:write"

# Tout ce qui ne doit JAMAIS passer depuis l'app YourCut.
INTERDITS = (
    "quantum:full", "quantum:yourcut:admin", "quantum:yourcut:*",
    "quantum:yourcut:render", "quantum:chat:read",
    "quantum:chat:write", "quantum:wiki:write",
    "quantum:search:read", "quantum:hub:write",
    "quantum:releases:write", "quantum:ecosystem:read",
    "quantum:ecosystem:write", "quantum:YourCut:read",
    " quantum:yourcut:read", "quantum:yourcut:read ",
    "yourcut:read", "", None, 42,
)


class TransportFactice:
    def __init__(self, token_scope=READ, whoami_scopes="absent"):
        self.appels = []
        self.token_scope = token_scope
        self.whoami_scopes = whoami_scopes

    def __call__(self, methode, url, en_tetes, corps, timeout):
        chemin = url[len(ISSUER):]
        self.appels.append(chemin)
        if chemin == "/token":
            payload = {"access_token": ACCESS,
                       "refresh_token": REFRESH,
                       "token_type": "Bearer", "expires_in": 900}
            if self.token_scope is not None:
                payload["scope"] = self.token_scope
        elif chemin == "/whoami":
            payload = {"authenticated": True,
                       "email": "compte@exemple.fr", "role": "user"}
            if self.whoami_scopes != "absent":
                payload["scopes"] = self.whoami_scopes
        else:  # /revoke
            payload = {}
        return 200, {}, json.dumps(payload).encode()


def _accueil_et_echange(scopes=None):
    accueil = AccueilNatif.premier_lancement()
    intention = accueil.demarrer_connexion(
        client_id=CLIENT, redirect_uri=REDIRECT, scopes=scopes)
    echange = accueil.recevoir_retour_oauth(
        state=intention["state"], iss=ISSUER)
    return accueil, intention, echange


class ScopesYourcutTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, ENV_VIDE)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_allowlist_exacte_et_defaut_moindre_privilege(self):
        self.assertEqual(SCOPES_AUTORISES, frozenset({READ, WRITE}))
        self.assertEqual(SCOPES_DEFAUT, (READ,))

    def test_accueil_refuse_tout_sauf_yourcut(self):
        for scope in INTERDITS:
            a = AccueilNatif.premier_lancement()
            with self.assertRaises(DonneeInvalide, msg=repr(scope)):
                a.demarrer_connexion(client_id=CLIENT,
                                     redirect_uri=REDIRECT,
                                     scopes=[scope])
            self.assertFalse(a.en_attente_navigateur, repr(scope))
        # Mixte valide + interdit : refus en bloc, aucun flux.
        a = AccueilNatif.premier_lancement()
        with self.assertRaises(DonneeInvalide):
            a.demarrer_connexion(
                client_id=CLIENT, redirect_uri=REDIRECT,
                scopes=[READ, "quantum:chat:read"])
        self.assertFalse(a.en_attente_navigateur)

    def test_accueil_escalade_write_explicite_seulement(self):
        _a, intention, _e = _accueil_et_echange(scopes=[WRITE])
        self.assertEqual(intention["scopes"], [WRITE])
        _a, intention, _e = _accueil_et_echange(scopes=[READ, WRITE])
        self.assertEqual(intention["scope"], READ + " " + WRITE)

    def test_client_contournement_accueil_refuse_sans_reseau(self):
        _a, _i, echange = _accueil_et_echange()
        for demandes in ([s] for s in INTERDITS):
            transport = TransportFactice()
            client = ClientQuantumNatif(transport=transport)
            with self.assertRaises(ErreurServeurQuantum,
                                   msg=repr(demandes)):
                client.echanger_code(echange, CODE, demandes)
            self.assertEqual(transport.appels, [], repr(demandes))
        # Chaîne unique / None : refusés, pas découpés en scopes.
        for demandes in (READ, None, []):
            transport = TransportFactice()
            client = ClientQuantumNatif(transport=transport)
            with self.assertRaises(ErreurServeurQuantum,
                                   msg=repr(demandes)):
                client.echanger_code(echange, CODE, demandes)
            self.assertEqual(transport.appels, [], repr(demandes))

    def test_token_serveur_gonfle_refuse_en_bloc(self):
        for scope_serveur in (READ + " quantum:full",
                              READ + " quantum:chat:read",
                              WRITE,  # write accordé, read demandé
                              "", 42):
            _a, _i, echange = _accueil_et_echange()
            transport = TransportFactice(token_scope=scope_serveur)
            client = ClientQuantumNatif(transport=transport)
            with self.assertRaises(ErreurServeurQuantum,
                                   msg=repr(scope_serveur)):
                client.echanger_code(echange, CODE, [READ])
            self.assertNotIn("/whoami", transport.appels)

    def test_token_reduit_accepte_write_inclut_read(self):
        # Demandé read+write, accordé write seul : session write,
        # a_scope(read) vrai par inclusion, jamais l'inverse.
        _a, _i, echange = _accueil_et_echange(scopes=[READ, WRITE])
        transport = TransportFactice(token_scope=WRITE)
        client = ClientQuantumNatif(transport=transport)
        session = client.echanger_code(echange, CODE, [READ, WRITE])
        self.assertEqual(session.scopes, (WRITE,))
        self.assertTrue(session.a_scope(WRITE))
        self.assertTrue(session.a_scope(READ))
        _a, _i, echange = _accueil_et_echange()
        transport = TransportFactice(token_scope=READ)
        session = ClientQuantumNatif(
            transport=transport).echanger_code(echange, CODE, [READ])
        self.assertTrue(session.a_scope(READ))
        self.assertFalse(session.a_scope(WRITE))

    def test_a_scope_fail_closed(self):
        session = SessionNatif(
            client_id=CLIENT, scopes=(WRITE,),
            _access_token=ACCESS,
            _expire_a=time.monotonic() + 900)
        for scope in INTERDITS:
            self.assertFalse(session.a_scope(scope), repr(scope))
        # Session construite à la main avec full/autre service :
        # aucun scope ne devient vrai pour autant.
        gonflee = SessionNatif(
            client_id=CLIENT,
            scopes=("quantum:full", "quantum:chat:write"),
            _access_token=ACCESS,
            _expire_a=time.monotonic() + 900)
        self.assertFalse(gonflee.a_scope(READ))
        self.assertFalse(gonflee.a_scope(WRITE))
        self.assertFalse(gonflee.a_scope("quantum:full"))
        # Expirée / effacée : tout faux.
        session._expire_a = time.monotonic() - 1
        self.assertFalse(session.a_scope(READ))
        session._expire_a = time.monotonic() + 900
        session.effacer()
        self.assertFalse(session.a_scope(WRITE))

    def test_whoami_scopes_contre_verifies(self):
        # whoami sans scopes : accepté (scopes /token font foi).
        # whoami ⊆ session (write déplié inclus) : accepté.
        for whoami_scopes, scopes, token_scope in (
                ("absent", None, READ),
                ([READ], None, READ),
                ([READ, WRITE], [WRITE], WRITE)):
            accueil = AccueilNatif.premier_lancement()
            intention = accueil.demarrer_connexion(
                client_id=CLIENT, redirect_uri=REDIRECT, scopes=scopes)
            transport = TransportFactice(
                token_scope=token_scope, whoami_scopes=whoami_scopes)
            session = ClientQuantumNatif(
                transport=transport).terminer_connexion(
                    accueil, code=CODE, state=intention["state"],
                    iss=ISSUER, scopes_demandes=intention["scopes"])
            self.assertTrue(session.active, repr(whoami_scopes))
        # whoami gonflé / illisible : session refusée + révoquée.
        for whoami_scopes in (["quantum:full"],
                              ["quantum:chat:read"],
                              [READ, WRITE],  # write non accordé
                              READ, [], [42], None):
            accueil = AccueilNatif.premier_lancement()
            intention = accueil.demarrer_connexion(
                client_id=CLIENT, redirect_uri=REDIRECT)
            transport = TransportFactice(whoami_scopes=whoami_scopes)
            with self.assertRaises(ErreurServeurQuantum,
                                   msg=repr(whoami_scopes)):
                ClientQuantumNatif(
                    transport=transport).terminer_connexion(
                        accueil, code=CODE, state=intention["state"],
                        iss=ISSUER,
                        scopes_demandes=intention["scopes"])
            self.assertIn("/revoke", transport.appels,
                          repr(whoami_scopes))

    def test_coffre_refuse_scopes_autres_services(self):
        magasin = {}

        def runner(argv, stdin_texte):
            compte = argv[argv.index("account") + 1]
            if "store" in argv:
                magasin[compte] = (stdin_texte or "").strip()
                return 0, ""
            if "lookup" in argv:
                return (0, magasin[compte] + "\n") \
                    if compte in magasin else (1, "")
            return 2, ""

        coffre = CoffreOS(platform="linux", runner=runner,
                          which=lambda nom: "/usr/bin/" + nom)
        for scope in INTERDITS:
            with self.assertRaises(ErreurCoffre, msg=repr(scope)):
                coffre.enregistrer_refresh(CLIENT, (scope,), REFRESH)
        self.assertEqual(magasin, {})
        # Enveloppe trafiquée déjà au coffre : lecture refusée.
        magasin[CLIENT] = json.dumps({
            "v": 1, "client_id": CLIENT,
            "scopes": ["quantum:chat:write"],
            "refresh_token": REFRESH})
        with self.assertRaises(ErreurCoffre):
            coffre.lire_refresh(CLIENT)
        # YourCut read/write : acceptés.
        coffre.enregistrer_refresh(CLIENT, (READ, WRITE), REFRESH)
        self.assertEqual(coffre.lire_refresh(CLIENT)["scopes"],
                         (READ, WRITE))


if __name__ == "__main__":
    unittest.main()
