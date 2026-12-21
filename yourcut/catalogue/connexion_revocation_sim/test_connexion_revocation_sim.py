"""Tests purs du contrat révocation + appairage QR (horloge injectée)."""

import itertools
import re
import unittest

from yourcut.catalogue.connexion_revocation_sim import (
    ROLE_ADMIN,
    ROLE_MEMBRE,
    SCOPE_ECRITURE,
    SCOPE_LECTURE,
    RefusConnexion,
    SimulateurConnexion,
    extraire_code_qr,
    normaliser_code,
)

T0 = 1_700_000_000.0


class Horloge:
    def __init__(self, instant=T0):
        self.instant = instant

    def __call__(self):
        return self.instant

    def avancer(self, secondes):
        self.instant += secondes


def entropie_deterministe():
    compteur = itertools.count(1)

    def _entropie(n):
        graine = next(compteur)
        return bytes((graine * 37 + i * 11) % 256 for i in range(n))

    return _entropie


class Base(unittest.TestCase):
    def setUp(self):
        self.horloge = Horloge()
        self.sim = SimulateurConnexion(
            horloge=self.horloge, entropie=entropie_deterministe())
        self.sim.provisionner_compte_serveur("compte-nlox", ROLE_MEMBRE)
        self.sim.provisionner_compte_serveur("compte-admin", ROLE_ADMIN)
        self.sim.provisionner_compte_serveur("compte-autre", ROLE_MEMBRE)

    def assertRefus(self, code, fn, *args, **kwargs):
        with self.assertRaises(RefusConnexion) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception

    def appairer(self, account="compte-nlox", device="appareil-1",
                 scopes=(SCOPE_ECRITURE,)):
        offre = self.sim.demarrer_appairage(account, scopes)
        return offre, self.sim.reclamer_appairage(offre.code, device)


class TestAppairage(Base):
    def test_code_format_xxxx_xxxx_et_qr(self):
        offre = self.sim.demarrer_appairage("compte-nlox", [SCOPE_LECTURE])
        self.assertRegex(offre.code, r"^[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}$")
        self.assertEqual(extraire_code_qr(offre.qr_payload), offre.code)
        self.assertTrue(offre.qr_payload.startswith(
            "https://quantum-mcp-nlox.vercel.app/pair?"))
        self.assertEqual(offre.expire_a, T0 + 300)
        self.assertEqual(offre.role_serveur, ROLE_MEMBRE)

    def test_claim_saisie_tolerante_et_write_inclut_read(self):
        offre = self.sim.demarrer_appairage("compte-nlox", [SCOPE_ECRITURE])
        saisie = offre.code.replace("-", " ").lower()
        reussi = self.sim.reclamer_appairage(saisie, "appareil-1", "Tablette")
        self.assertEqual(set(reussi.scopes), {SCOPE_LECTURE, SCOPE_ECRITURE})
        self.sim.autoriser(reussi.jeton_appareil, SCOPE_LECTURE)
        self.sim.autoriser(reussi.jeton_appareil, SCOPE_ECRITURE)

    def test_claim_via_qr_scanne(self):
        offre = self.sim.demarrer_appairage("compte-nlox", [SCOPE_LECTURE])
        reussi = self.sim.reclamer_appairage(offre.qr_payload, "appareil-1")
        self.assertEqual(reussi.device_id, "appareil-1")

    def test_code_rejoue_refuse(self):
        offre, _ = self.appairer()
        self.assertRefus("code_rejoue", self.sim.reclamer_appairage,
                         offre.code, "appareil-2")

    def test_code_expire_refuse_et_horloge_retour_ne_ressuscite_pas(self):
        offre = self.sim.demarrer_appairage("compte-nlox", [SCOPE_LECTURE],
                                            ttl_s=60)
        self.horloge.avancer(60)  # borne exacte = expiré
        self.assertRefus("code_expire", self.sim.reclamer_appairage,
                         offre.code, "appareil-1")
        self.horloge.instant = T0  # retour d'horloge
        self.assertRefus("code_expire", self.sim.reclamer_appairage,
                         offre.code, "appareil-1")

    def test_code_inconnu_et_malforme_refuses(self):
        self.sim.demarrer_appairage("compte-nlox", [SCOPE_LECTURE])
        self.assertRefus("code_inconnu", self.sim.reclamer_appairage,
                         "ZZZZ-ZZZZ", "appareil-1")
        for mauvais in ("", "ABC", "OOOO-OOOO", "1111-1111", None, 12345678):
            self.assertRefus("code_malforme", self.sim.reclamer_appairage,
                             mauvais, "appareil-1")

    def test_nouveau_code_remplace_ancien(self):
        ancien = self.sim.demarrer_appairage("compte-nlox", [SCOPE_LECTURE])
        nouveau = self.sim.demarrer_appairage("compte-nlox", [SCOPE_LECTURE])
        self.assertNotEqual(ancien.code, nouveau.code)
        self.assertRefus("code_remplace", self.sim.reclamer_appairage,
                         ancien.code, "appareil-1")
        self.sim.reclamer_appairage(nouveau.code, "appareil-1")

    def test_ttl_code_borne(self):
        for ttl in (0, 29, 601, float("nan"), float("inf"), "300", True):
            self.assertRefus("ttl_code_invalide", self.sim.demarrer_appairage,
                             "compte-nlox", [SCOPE_LECTURE], ttl)
        self.sim.demarrer_appairage("compte-nlox", [SCOPE_LECTURE], ttl_s=600)

    def test_scopes_refuses_hors_yourcut(self):
        for scopes in (["quantum:full"], ["quantum:wiki:write"], [],
                       SCOPE_LECTURE, None, [SCOPE_LECTURE, "admin"]):
            with self.assertRaises(RefusConnexion):
                self.sim.demarrer_appairage("compte-nlox", scopes)

    def test_compte_inconnu_refuse(self):
        self.assertRefus("compte_inconnu", self.sim.demarrer_appairage,
                         "compte-fantome", [SCOPE_LECTURE])
        self.assertRefus("compte_inconnu", self.sim.qui_suis_je,
                         "compte-fantome")

    def test_appareil_deja_appaire_refuse(self):
        self.appairer()
        offre = self.sim.demarrer_appairage("compte-nlox", [SCOPE_LECTURE])
        self.assertRefus("appareil_deja_appaire",
                         self.sim.reclamer_appairage, offre.code, "appareil-1")

    def test_appareil_malforme_et_label_spoof_refuses(self):
        offre = self.sim.demarrer_appairage("compte-nlox", [SCOPE_LECTURE])
        for device in ("", "x", "a b", None, "../etc"):
            self.assertRefus("appareil_invalide",
                             self.sim.reclamer_appairage, offre.code, device)
        self.assertRefus("label_invalide", self.sim.reclamer_appairage,
                         offre.code, "appareil-1", "Tablette\u202eevil")

    def test_verrouillage_apres_echecs_code_correct_non_brule(self):
        offre = self.sim.demarrer_appairage("compte-nlox", [SCOPE_LECTURE])
        for _ in range(10):
            self.assertRefus("code_inconnu", self.sim.reclamer_appairage,
                             "ZZZZ-ZZZZ", "appareil-1")
        self.assertRefus("appairage_verrouille", self.sim.reclamer_appairage,
                         offre.code, "appareil-1")
        self.horloge.avancer(61)
        self.sim.reclamer_appairage(offre.code, "appareil-1")  # pas brûlé

    def test_qr_domaine_ressemblant_et_params_refuses(self):
        offre = self.sim.demarrer_appairage("compte-nlox", [SCOPE_LECTURE])
        code = offre.code
        for payload in (
                f"https://quantum-mcp-nlox.vercel.app.evil.example/pair?v=1&code={code}",
                f"http://quantum-mcp-nlox.vercel.app/pair?v=1&code={code}",
                f"https://quantum-mcp-nlox.vercel.app/pair?v=1&code={code}&admin=1",
                f"https://quantum-mcp-nlox.vercel.app/pair?v=2&code={code}",
                f"https://quantum-mcp-nlox.vercel.app/pair?v=1&code={code}#x",
                f"https://quantum-mcp-nlox.vercel.app/autre?v=1&code={code}"):
            self.assertRefus("qr_invalide", extraire_code_qr, payload)
            self.assertRefus("qr_invalide", self.sim.reclamer_appairage,
                             payload, "appareil-1")


class TestRevocation(Base):
    def test_revocation_bloque_jeton_et_scopes_immediatement(self):
        _, reussi = self.appairer()
        self.sim.autoriser(reussi.jeton_appareil, SCOPE_ECRITURE)
        resultat = self.sim.revoquer_appareil(
            "compte-nlox", "compte-nlox", "appareil-1")
        self.assertFalse(resultat.deja_revoque)
        self.assertEqual(resultat.epoch_revocation, 1)
        # Même seconde, aucune avance d'horloge : lecture et écriture mortes.
        for scope in (SCOPE_LECTURE, SCOPE_ECRITURE):
            self.assertRefus("appareil_revoque", self.sim.autoriser,
                             reussi.jeton_appareil, scope)

    def test_revocation_idempotente_sans_resurrection(self):
        _, reussi = self.appairer()
        self.sim.revoquer_appareil("compte-nlox", "compte-nlox", "appareil-1")
        encore = self.sim.revoquer_appareil(
            "compte-nlox", "compte-nlox", "appareil-1")
        self.assertTrue(encore.deja_revoque)
        self.assertEqual(encore.epoch_revocation, 1)
        self.assertRefus("appareil_revoque", self.sim.autoriser,
                         reussi.jeton_appareil, SCOPE_LECTURE)

    def test_appareil_revoque_ne_se_reappaire_pas_meme_id(self):
        _, ancien = self.appairer()
        self.sim.revoquer_appareil("compte-nlox", "compte-nlox", "appareil-1")
        offre = self.sim.demarrer_appairage("compte-nlox", [SCOPE_ECRITURE])
        self.assertRefus("appareil_revoque", self.sim.reclamer_appairage,
                         offre.code, "appareil-1")
        # Nouvel identifiant d'appareil : nouvel appairage, ancien jeton mort.
        nouveau = self.sim.reclamer_appairage(offre.code, "appareil-2")
        self.sim.autoriser(nouveau.jeton_appareil, SCOPE_ECRITURE)
        self.assertRefus("appareil_revoque", self.sim.autoriser,
                         ancien.jeton_appareil, SCOPE_LECTURE)

    def test_revoquer_appareil_inconnu_refuse(self):
        self.assertRefus("appareil_inconnu", self.sim.revoquer_appareil,
                         "compte-nlox", "compte-nlox", "appareil-fantome")
        self.appairer()  # appareil-1 appartient à compte-nlox
        self.assertRefus("appareil_inconnu", self.sim.revoquer_appareil,
                         "compte-admin", "compte-autre", "appareil-1")

    def test_membre_ne_revoque_pas_autrui_sans_fuite_existence(self):
        self.appairer()
        # Existant chez autrui et inexistant : même refus, pas d'énumération.
        self.assertRefus("interdit", self.sim.revoquer_appareil,
                         "compte-autre", "compte-nlox", "appareil-1")
        self.assertRefus("interdit", self.sim.revoquer_appareil,
                         "compte-autre", "compte-nlox", "appareil-fantome")

    def test_admin_serveur_revoque_autrui(self):
        _, reussi = self.appairer()
        self.sim.revoquer_appareil("compte-admin", "compte-nlox", "appareil-1")
        self.assertRefus("appareil_revoque", self.sim.autoriser,
                         reussi.jeton_appareil, SCOPE_LECTURE)

    def test_jeton_inconnu_expire_scope_non_accorde(self):
        _, reussi = self.appairer(scopes=(SCOPE_LECTURE,))
        self.assertRefus("jeton_inconnu", self.sim.autoriser,
                         "qyc_dev_" + "0" * 64, SCOPE_LECTURE)
        self.assertRefus("scope_non_accorde", self.sim.autoriser,
                         reussi.jeton_appareil, SCOPE_ECRITURE)
        self.assertRefus("scope_non_autorise", self.sim.autoriser,
                         reussi.jeton_appareil, "quantum:full")
        self.horloge.avancer(31 * 24 * 3600)
        self.assertRefus("jeton_expire", self.sim.autoriser,
                         reussi.jeton_appareil, SCOPE_LECTURE)


class TestRoleAdminServeurSeul(Base):
    def test_role_vient_du_registre_serveur(self):
        self.assertEqual(self.sim.qui_suis_je("compte-nlox")["role"],
                         ROLE_MEMBRE)
        self.assertEqual(self.sim.qui_suis_je("compte-admin")["role"],
                         ROLE_ADMIN)
        _, reussi = self.appairer(account="compte-admin", device="appareil-a")
        self.assertEqual(reussi.role_serveur, ROLE_ADMIN)

    def test_client_ne_peut_pas_declarer_role_ni_mot_de_passe(self):
        for charge in ({"account_id": "compte-nlox", "role": "admin"},
                       {"account_id": "compte-nlox", "is_admin": True},
                       {"account_id": "compte-nlox", "password": "x"},
                       {"account_id": "compte-nlox", "mot_de_passe": "x"}):
            self.assertRefus("champ_interdit", self.sim.traiter_demande,
                             "qui_suis_je", charge)
        offre = self.sim.demarrer_appairage("compte-nlox", [SCOPE_LECTURE])
        self.assertRefus("champ_interdit", self.sim.traiter_demande,
                         "reclamer_appairage",
                         {"code": offre.code, "device_id": "appareil-1",
                          "password": "x"})
        self.assertRefus("champ_interdit", self.sim.traiter_demande,
                         "demarrer_appairage",
                         {"account_id": "compte-nlox",
                          "scopes": [SCOPE_LECTURE], "role": "admin"})

    def test_aucune_action_cliente_ne_provisionne_un_role(self):
        for action in ("provisionner_compte_serveur", "set_role",
                       "devenir_admin", ""):
            self.assertRefus("action_inconnue", self.sim.traiter_demande,
                             action, {"account_id": "compte-nlox",
                                      "role": "admin"})
        self.assertEqual(self.sim.qui_suis_je("compte-nlox")["role"],
                         ROLE_MEMBRE)

    def test_champ_inconnu_et_charge_non_dict_refuses(self):
        self.assertRefus("champ_inconnu", self.sim.traiter_demande,
                         "qui_suis_je",
                         {"account_id": "compte-nlox", "debug": True})
        self.assertRefus("charge_invalide", self.sim.traiter_demande,
                         "qui_suis_je", "compte-nlox")

    def test_retrogradation_admin_immediate(self):
        self.appairer()
        self.sim.provisionner_compte_serveur("compte-admin", ROLE_MEMBRE)
        self.assertRefus("interdit", self.sim.revoquer_appareil,
                         "compte-admin", "compte-nlox", "appareil-1")

    def test_flux_complet_via_charges_utiles(self):
        offre = self.sim.traiter_demande(
            "demarrer_appairage",
            {"account_id": "compte-nlox", "scopes": [SCOPE_ECRITURE]})
        reussi = self.sim.traiter_demande(
            "reclamer_appairage",
            {"code": offre.qr_payload, "device_id": "appareil-1"})
        auto = self.sim.traiter_demande(
            "autoriser",
            {"jeton_appareil": reussi.jeton_appareil, "scope": SCOPE_LECTURE})
        self.assertEqual(auto.role_serveur, ROLE_MEMBRE)
        self.sim.traiter_demande(
            "revoquer_appareil",
            {"acteur_account_id": "compte-nlox",
             "account_id": "compte-nlox", "device_id": "appareil-1"})
        self.assertRefus("appareil_revoque", self.sim.traiter_demande,
                         "autoriser",
                         {"jeton_appareil": reussi.jeton_appareil,
                          "scope": SCOPE_LECTURE})


class TestSecretsEtPurete(Base):
    def test_code_et_jeton_hors_repr_et_journal(self):
        offre, reussi = self.appairer()
        self.assertNotIn(offre.code, repr(offre))
        self.assertNotIn(reussi.jeton_appareil, repr(reussi))
        journal = repr(self.sim.journal_audit())
        self.assertNotIn(offre.code, journal)
        self.assertNotIn(reussi.jeton_appareil, journal)
        # QR : le code seul, ni jeton ni mot de passe.
        self.assertNotIn(reussi.jeton_appareil, offre.qr_payload)
        self.assertNotIn("password", offre.qr_payload)

    def test_aucun_mot_de_passe_dans_les_signatures(self):
        import inspect

        from yourcut.catalogue.connexion_revocation_sim import simulateur
        for nom in ("demarrer_appairage", "reclamer_appairage",
                    "revoquer_appareil", "autoriser", "qui_suis_je"):
            params = inspect.signature(
                getattr(SimulateurConnexion, nom)).parameters
            self.assertFalse(
                {"password", "mot_de_passe", "role", "admin"} & set(params),
                nom)
        source = inspect.getsource(simulateur)
        for interdit in ("import socket", "urllib.request", "requests",
                         "time.time", "datetime.now", "open("):
            self.assertNotIn(interdit, source)

    def test_horloge_et_entropie_injectees_validees(self):
        for horloge in (lambda: float("nan"), lambda: "maintenant",
                        lambda: True):
            sim = SimulateurConnexion(horloge=horloge,
                                      entropie=entropie_deterministe())
            sim.provisionner_compte_serveur("compte-x", ROLE_MEMBRE)
            with self.assertRaises(ValueError):
                sim.demarrer_appairage("compte-x", [SCOPE_LECTURE])
        sim = SimulateurConnexion(horloge=Horloge(),
                                  entropie=lambda n: b"\x00" * (n - 1))
        sim.provisionner_compte_serveur("compte-x", ROLE_MEMBRE)
        with self.assertRaises(ValueError):
            sim.demarrer_appairage("compte-x", [SCOPE_LECTURE])

    def test_normaliser_code(self):
        self.assertEqual(normaliser_code("abcd-efgh"), "ABCD-EFGH")
        self.assertEqual(normaliser_code("ABCDEFGH"), "ABCD-EFGH")
        self.assertTrue(re.fullmatch(r"[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}",
                                     normaliser_code("2345 6789")))


if __name__ == "__main__":
    unittest.main()
