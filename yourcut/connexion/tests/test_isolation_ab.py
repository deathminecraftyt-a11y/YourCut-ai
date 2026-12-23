"""Isolation A/B du compte unique, côté YourCut (file L23).

Prépare localement la preuve « isolation A/B » d'agent-29 pour la
surface YourCut : deux comptes Quantum distincts sur le même
appareil ne doivent jamais hériter l'un de l'autre (e-mail, rôle
admin, scopes), et un renouvellement de refresh qui aboutirait sur
un autre compte est refusé + révoqué, jamais absorbé en silence.

Transport factice scripté en file (aucun réseau). Ceci prouve le
comportement du client YourCut, pas le compte unique live : la
preuve réelle (comptes frais A/B, MCP déployé, appareil) reste dans
``docs/connexion/file-preuves-compte-unique.md``, décisions D8 de
Nlox non tranchées.
"""
import json
import os
import unittest
import urllib.parse
from unittest import mock

from yourcut.connexion.accueil import ISSUER, AccueilNatif, EtatAccueil
from yourcut.connexion.client_natif import (
    ClientQuantumNatif, ErreurServeurQuantum)

ENV_VIDE = {"YOURCUT_PREFILL_EMAIL": "", "YOURCUT_OAUTH_CLIENT_ID": "",
            "YOURCUT_OAUTH_REDIRECT_URI": ""}
READ = "quantum:yourcut:read"
WRITE = "quantum:yourcut:write"
EMAIL_A = "compte-a@exemple.fr"
EMAIL_B = "compte-b@exemple.fr"


def _token(access, refresh, scope):
    return (200, {"access_token": access, "refresh_token": refresh,
                  "token_type": "Bearer", "expires_in": 900,
                  "scope": scope})


class TransportFile:
    """Réponses /token et /whoami en file, /revoke toujours 200."""

    def __init__(self, tokens, whoamis):
        self.tokens = list(tokens)
        self.whoamis = list(whoamis)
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
            statut, payload = self.whoamis.pop(0)
        else:
            statut, payload = 200, {}
        return statut, {}, json.dumps(payload).encode()

    def chemins(self):
        return [c for _m, c, _f in self.appels]


class IsolationABTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, ENV_VIDE)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _connecter(self, client, accueil, scopes):
        intention = accueil.demarrer_connexion(
            client_id="yourcut-natif",
            redirect_uri="http://127.0.0.1:49152/oauth/callback",
            scopes=scopes)
        return client.terminer_connexion(
            accueil, code="code-autorisation-factice",
            state=intention["state"], iss=ISSUER,
            scopes_demandes=intention["scopes"])

    def test_changement_compte_a_vers_b_sans_heritage(self):
        # A : admin + write. Puis déconnexion/révocation, puis B :
        # user + read seul, sur le même accueil/appareil.
        transport = TransportFile(
            tokens=[_token("access-a-0123456789abcdef",
                           "refresh-a-0123456789abcdef",
                           f"{READ} {WRITE}"),
                    _token("access-b-0123456789abcdef",
                           "refresh-b-0123456789abcdef", READ)],
            whoamis=[(200, {"authenticated": True, "email": EMAIL_A,
                            "role": "admin"}),
                     (200, {"authenticated": True, "email": EMAIL_B,
                            "role": "user"})])
        client = ClientQuantumNatif(transport=transport)
        accueil = AccueilNatif.premier_lancement()
        session_a = self._connecter(client, accueil, [READ, WRITE])
        self.assertTrue(accueil.est_admin)
        self.assertTrue(session_a.a_scope(WRITE))
        self.assertEqual(session_a.email_compte, EMAIL_A)

        resultat = client.revoquer(session_a, accueil=accueil)
        self.assertTrue(resultat["serveur_confirme"])
        self.assertFalse(session_a.active)
        self.assertIsNone(session_a.email_compte)
        self.assertIs(accueil.etat, EtatAccueil.NON_CONNECTE)
        self.assertFalse(accueil.est_admin)
        self.assertIsNone(accueil.email_compte)
        self.assertIsNone(accueil.role_serveur)

        session_b = self._connecter(client, accueil, [READ])
        self.assertIs(accueil.etat, EtatAccueil.CONNECTE)
        self.assertEqual(accueil.email_compte, EMAIL_B)
        self.assertFalse(accueil.est_admin)       # admin de A non hérité
        self.assertTrue(session_b.a_scope(READ))
        self.assertFalse(session_b.a_scope(WRITE))  # write de A non hérité
        self.assertEqual(session_b.email_compte, EMAIL_B)
        self.assertNotIn(EMAIL_A, json.dumps(accueil.vue_accueil()))

    def test_renouvellement_autre_compte_refuse_et_revoque(self):
        # Session A prouvée ; le refresh aboutit sur le compte B
        # (jeton échangé / enveloppe remplacée / bug serveur) :
        # refus + révocation, jamais continuation sous A.
        transport = TransportFile(
            tokens=[_token("access-a-0123456789abcdef",
                           "refresh-a-0123456789abcdef", READ),
                    _token("access-b-0123456789abcdef",
                           "refresh-b-0123456789abcdef", READ)],
            whoamis=[(200, {"authenticated": True, "email": EMAIL_A,
                            "role": "admin"}),
                     (200, {"authenticated": True, "email": EMAIL_B,
                            "role": "user"})])
        client = ClientQuantumNatif(transport=transport)
        accueil = AccueilNatif.premier_lancement()
        session = self._connecter(client, accueil, [READ])
        with self.assertRaises(ErreurServeurQuantum):
            client.renouveler(session)
        self.assertFalse(session.active)
        self.assertIsNone(session.email_compte)
        self.assertIn("/revoke", transport.chemins())

    def test_renouvellement_meme_compte_ok(self):
        transport = TransportFile(
            tokens=[_token("access-a-0123456789abcdef",
                           "refresh-a-0123456789abcdef", READ),
                    _token("access-a2-0123456789abcdef",
                           "refresh-a2-0123456789abcdef", READ)],
            whoamis=[(200, {"authenticated": True, "email": EMAIL_A,
                            "role": "user"}),
                     (200, {"authenticated": True, "email": EMAIL_A,
                            "role": "user"})])
        client = ClientQuantumNatif(transport=transport)
        accueil = AccueilNatif.premier_lancement()
        session = self._connecter(client, accueil, [READ])
        renouvelee = client.renouveler(session)
        self.assertIs(renouvelee, session)
        self.assertTrue(session.active)
        self.assertEqual(session.email_compte, EMAIL_A)
        self.assertNotIn("/revoke", transport.chemins())

    def test_renouvellement_sans_email_serveur_inchange(self):
        # whoami sans e-mail des deux côtés : rien de vérifiable,
        # comportement historique conservé (limite documentée dans
        # la file de preuves, pas un faux « isolation prouvée »).
        transport = TransportFile(
            tokens=[_token("access-a-0123456789abcdef",
                           "refresh-a-0123456789abcdef", READ),
                    _token("access-a2-0123456789abcdef",
                           "refresh-a2-0123456789abcdef", READ)],
            whoamis=[(200, {"authenticated": True, "role": "user"}),
                     (200, {"authenticated": True, "role": "user"})])
        client = ClientQuantumNatif(transport=transport)
        accueil = AccueilNatif.premier_lancement()
        session = self._connecter(client, accueil, [READ])
        self.assertIsNone(session.email_compte)
        client.renouveler(session)
        self.assertTrue(session.active)


if __name__ == "__main__":
    unittest.main()
