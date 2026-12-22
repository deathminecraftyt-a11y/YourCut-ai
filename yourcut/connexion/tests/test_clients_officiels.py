"""Manifeste client_id officiel pré-enregistré (activation 2026-12-22) :
aucun secret, preuves live à cocher une à une."""
import copy
import unittest
from pathlib import Path

from yourcut.connexion.accueil import ISSUER, SCOPES_DEFAUT
from yourcut.connexion.client_natif import EcouteLoopback
from yourcut.connexion.clients_officiels import (
    MANIFESTE, PREUVES_REQUISES, STATUT_A_ENREGISTRER,
    STATUT_ENREGISTRE, ManifesteInvalide,
    pret_a_activer, raisons_non_activation, valider_manifeste,
)

RACINE = Path(__file__).resolve().parents[3]


def _copie():
    return copy.deepcopy(MANIFESTE)


class TestManifeste(unittest.TestCase):
    def test_manifeste_actuel_valide_mais_non_actif(self):
        m = valider_manifeste()
        self.assertEqual(m["issuer"], ISSUER)
        self.assertEqual(m["statut"], STATUT_A_ENREGISTRER)
        self.assertFalse(pret_a_activer())
        raisons = " ".join(raisons_non_activation())
        self.assertIn("non enregistrés", raisons)
        self.assertIn("whoami_authentifie", raisons)
        self.assertNotIn("redirect vide", raisons)

    def test_deux_clients_publics_sans_secret_pkce_s256(self):
        ids = [c["client_id_propose"] for c in MANIFESTE["clients"]]
        self.assertEqual(ids, ["yourcut-natif", "yourcut-web"])
        for client in MANIFESTE["clients"]:
            self.assertTrue(client["public"])
            self.assertEqual(client["token_endpoint_auth_method"], "none")
            self.assertEqual(client["pkce"],
                             {"required": True, "methods": ["S256"]})
            self.assertEqual(client["response_types"], ["code"])
            self.assertNotIn("quantum:full", client["scopes_autorises"])
            self.assertTrue(all(s.endswith(":read")
                                for s in client["scopes_defaut"]))

    def test_natif_loopback_exact_et_scope_yourcut_seul(self):
        natif = MANIFESTE["clients"][0]
        self.assertEqual(natif["redirect"]["host"], "127.0.0.1")
        self.assertEqual(natif["redirect"]["path"],
                         EcouteLoopback.CHEMIN)
        self.assertEqual(natif["scopes_autorises"],
                         ["quantum:yourcut:read",
                          "quantum:yourcut:write"])
        self.assertEqual(tuple(natif["scopes_defaut"]), SCOPES_DEFAUT)
        self.assertEqual(natif["refresh_token"]["stockage"], "coffre_os")

    def test_web_perimetre_b_redirects_exactes(self):
        # Périmètre serveur (b) : 6 services, lecture par défaut
        # (yourcut:read inclus), write opt-in, redirects exactes.
        web = MANIFESTE["clients"][1]
        self.assertEqual(web["redirect"], {"type": "https_exact", "uris": [
            "https://yourcut-web.vercel.app/",
            "https://yourcut-web-nlox.vercel.app/"]})
        self.assertIn("quantum:yourcut:read", web["scopes_autorises"])
        self.assertIn("quantum:yourcut:write", web["scopes_autorises"])
        self.assertEqual(len(web["scopes_autorises"]), 12)
        self.assertEqual(web["scopes_defaut"], [
            "quantum:chat:read", "quantum:wiki:read",
            "quantum:search:read", "quantum:hub:read",
            "quantum:releases:read", "quantum:yourcut:read"])
        self.assertEqual(web["refresh_token"]["stockage"],
                         "memoire_seule")

    def test_activation_client_appliquee_preuves_a_cocher(self):
        # Activation : clientId web épinglé + défaut natif ; le
        # manifeste reste non "pret" tant que les preuves live du
        # déploiement ne sont pas cochées une à une.
        js = (RACINE / "yourcut/web/app.js").read_text(encoding="utf-8")
        self.assertIn('clientId: "yourcut-web"', js)
        self.assertNotIn("clientId: null", js)
        from yourcut.connexion.accueil import CLIENT_ID_OFFICIEL
        self.assertEqual(CLIENT_ID_OFFICIEL, "yourcut-natif")
        self.assertFalse(pret_a_activer())


class TestRefusFailClosed(unittest.TestCase):
    def _refuse(self, mutation):
        m = _copie()
        mutation(m)
        with self.assertRaises(ManifesteInvalide):
            valider_manifeste(m)

    def test_secret_meme_imbrique_refuse(self):
        self._refuse(lambda m: m["clients"][0].update(
            client_secret="x"))
        self._refuse(lambda m: m["clients"][1]["pkce"].update(
            code_verifier="x"))

    def test_issuer_repointe_et_statut_invente_refuses(self):
        self._refuse(lambda m: m.update(
            issuer="https://pirate.test"))
        self._refuse(lambda m: m.update(statut="enregistre"))

    def test_client_confidentiel_pkce_plain_grants_refuses(self):
        self._refuse(lambda m: m["clients"][0].update(public=False))
        self._refuse(lambda m: m["clients"][0].update(
            token_endpoint_auth_method="client_secret_post"))
        self._refuse(lambda m: m["clients"][0]["pkce"].update(
            methods=["plain"]))
        self._refuse(lambda m: m["clients"][0].update(
            grant_types=["password"]))
        self._refuse(lambda m: m["clients"][0].update(
            response_types=["token"]))

    def test_scope_full_et_defaut_ecriture_refuses(self):
        self._refuse(lambda m: m["clients"][0].update(
            scopes_autorises=["quantum:full"]))
        self._refuse(lambda m: m["clients"][0].update(
            scopes_defaut=["quantum:yourcut:write"]))

    def test_redirect_wildcard_ou_loopback_large_refuses(self):
        self._refuse(lambda m: m["clients"][1].update(redirect={
            "type": "https_exact", "uris": ["https://*.example.test/"]}))
        self._refuse(lambda m: m["clients"][1].update(redirect={
            "type": "https_exact",
            "uris": ["https://example.test/cb#fragment"]}))
        self._refuse(lambda m: m["clients"][0]["redirect"].update(
            host="0.0.0.0"))
        self._refuse(lambda m: m["clients"][0]["redirect"].update(
            path="/autre"))

    def test_client_id_double_ou_mal_forme_refuse(self):
        self._refuse(lambda m: m["clients"][1].update(
            client_id_propose="yourcut-natif"))
        self._refuse(lambda m: m["clients"][1].update(
            client_id_propose="mauvais id!"))


def _manifeste_pret():
    """Répétition du jour J (plan §4) : preuves + redirects + statut.

    URI .invalid : répétition locale, aucune origine réelle devinée.
    """
    m = _copie()
    for preuve in m["preuves_serveur"]:
        m["preuves_serveur"][preuve] = True
    m["clients"][1]["redirect"]["uris"] = [
        "https://yourcut.example.invalid/oauth/callback"]
    m["statut"] = STATUT_ENREGISTRE
    return m


class TestRepetitionActivation(unittest.TestCase):
    def test_porte_peut_s_ouvrir_quand_tout_est_prouve(self):
        m = _manifeste_pret()
        valider_manifeste(m)
        self.assertEqual(raisons_non_activation(m), [])
        self.assertTrue(pret_a_activer(m))

    def test_chaque_preuve_manquante_bloque(self):
        for preuve in sorted(PREUVES_REQUISES):
            m = _manifeste_pret()
            m["preuves_serveur"][preuve] = False
            with self.assertRaises(ManifesteInvalide, msg=preuve):
                valider_manifeste(m)
            m["statut"] = STATUT_A_ENREGISTRER
            self.assertFalse(pret_a_activer(m), preuve)
            self.assertIn(preuve, " ".join(raisons_non_activation(m)))

    def test_preuve_supprimee_ajoutee_ou_non_booleenne_refusee(self):
        for mutation in (
                lambda m: m["preuves_serveur"].pop("whoami_authentifie"),
                lambda m: m["preuves_serveur"].update(preuve_bonus=True),
                lambda m: m["preuves_serveur"].update(
                    scopes_yourcut_live="oui")):
            m = _manifeste_pret()
            mutation(m)
            with self.assertRaises(ManifesteInvalide):
                valider_manifeste(m)

    def test_redirect_web_vide_bloque_meme_preuves_ok(self):
        m = _manifeste_pret()
        m["clients"][1]["redirect"]["uris"] = []
        self.assertFalse(pret_a_activer(m))


if __name__ == "__main__":
    unittest.main()
