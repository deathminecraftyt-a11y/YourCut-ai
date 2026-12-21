"""Tests du prototype séquence clôture+normalisation (logique pure).

Lancer : python3 -m unittest yourcut.catalogue.sequence_cloture_sim.test_sequence_cloture_sim -v
"""
import hashlib
import json
import unittest

from yourcut.catalogue.sequence_cloture_sim.sequence import (
    ETAPES, GENESE, PREUVES_REQUISES, MachineSequence, PorteRefusee,
    fabriquer_preuve, verifier_chaine,
)


def arbre(nom):
    return hashlib.sha256(nom.encode()).hexdigest()


def elements_ok(etape):
    return {k: ("A" if k.startswith("decision_") else True)
            for k in PREUVES_REQUISES[etape]}


class Base(unittest.TestCase):
    def setUp(self):
        self.m = MachineSequence(arbre_initial=arbre("arbre-0"))
        self.t = 1_000

    def preuve(self, etape, avant=None, apres=None, elements=None,
               emise=None, expire=None, precedente=None):
        avant = self.m.arbre_attendu if avant is None else avant
        if apres is None:
            apres = avant if etape == "gel" else arbre(f"arbre-{etape}")
        emise = self.t if emise is None else emise
        return fabriquer_preuve(
            etape, self.m.hash_derniere if precedente is None else precedente,
            avant, apres, elements_ok(etape) if elements is None else elements,
            emise, emise + 600 if expire is None else expire)

    def franchir(self, etape, **kw):
        p = self.preuve(etape, **kw)
        h = self.m.franchir(p, self.m.arbre_attendu, self.t)
        self.t += 10
        return p, h

    def franchir_jusqua(self, etape_cible):
        for etape in ETAPES:
            self.franchir(etape)
            if etape == etape_cible:
                break

    def assert_refus(self, motif, fn):
        avant = (len(self.m.preuves), self.m.hash_derniere, self.m.arbre_attendu)
        with self.assertRaises(PorteRefusee) as ctx:
            fn()
        self.assertEqual(ctx.exception.motif, motif)
        apres = (len(self.m.preuves), self.m.hash_derniere, self.m.arbre_attendu)
        self.assertEqual(avant, apres, "un refus ne doit pas changer l'état")
        self.assertEqual(self.m.journal[-1]["type"], "refus")
        self.assertEqual(self.m.journal[-1]["motif"], motif)


class TestCheminNominal(Base):
    def test_sequence_complete_gel_a_short(self):
        hashes = [self.franchir(e)[1] for e in ETAPES]
        self.assertTrue(self.m.terminee)
        self.assertIsNone(self.m.etape_attendue)
        self.assertEqual(len(set(hashes)), len(ETAPES))
        self.assertTrue(verifier_chaine(self.m.preuves, arbre("arbre-0")))

    def test_cloture_puis_normalisation_ordre_impose(self):
        self.franchir_jusqua("sauvegarde")
        self.assertEqual(self.m.etape_attendue, "cloture")
        self.franchir("cloture")
        self.assertEqual(self.m.etape_attendue, "normalisation")

    def test_journal_sans_valeurs(self):
        self.franchir_jusqua("cloture")
        texte = json.dumps(self.m.journal)
        self.assertNotIn('"A"', texte)  # valeur de décision jamais journalisée
        for evt in self.m.journal:
            self.assertEqual(set(evt), {"seq", "type", "etape", "motif",
                                        "hash_preuve", "cles"})


class TestRefusPortes(Base):
    def test_saut_etape(self):
        p = self.preuve("cloture")
        self.assert_refus("SAUT_ETAPE",
                          lambda: self.m.franchir(p, arbre("arbre-0"), self.t))

    def test_etape_inconnue(self):
        p = fabriquer_preuve("deploiement", GENESE, arbre("arbre-0"),
                             arbre("arbre-0"), {}, self.t, self.t + 60)
        self.assert_refus("ETAPE_INCONNUE",
                          lambda: self.m.franchir(p, arbre("arbre-0"), self.t))

    def test_rejeu_etape_franchie(self):
        self.franchir("gel")
        p = self.preuve("gel")
        self.assert_refus("REJEU_ETAPE",
                          lambda: self.m.franchir(p, arbre("arbre-0"), self.t))

    def test_chaine_rompue(self):
        p = self.preuve("gel", precedente=arbre("autre-preuve"))
        self.assert_refus("CHAINE_ROMPUE",
                          lambda: self.m.franchir(p, arbre("arbre-0"), self.t))

    def test_arbre_bouge_courant(self):
        p = self.preuve("gel")
        self.assert_refus("ARBRE_BOUGE",
                          lambda: self.m.franchir(p, arbre("arbre-modifie"), self.t))

    def test_arbre_bouge_entre_cloture_et_normalisation(self):
        self.franchir_jusqua("cloture")
        p = self.preuve("normalisation")
        self.assert_refus("ARBRE_BOUGE", lambda: self.m.franchir(
            p, arbre("ecriture-parallele"), self.t))

    def test_gel_qui_modifie_arbre_refuse(self):
        p = self.preuve("gel", apres=arbre("arbre-1"))
        self.assert_refus("ARBRE_BOUGE",
                          lambda: self.m.franchir(p, arbre("arbre-0"), self.t))

    def test_arbre_format_invalide(self):
        p = self.preuve("gel", avant="pas-un-hash", apres="pas-un-hash")
        self.assert_refus("ARBRE_INVALIDE",
                          lambda: self.m.franchir(p, arbre("arbre-0"), self.t))

    def test_preuve_perimee_expiree(self):
        p = self.preuve("gel", emise=self.t - 700, expire=self.t - 100)
        self.assert_refus("PREUVE_PERIMEE",
                          lambda: self.m.franchir(p, arbre("arbre-0"), self.t))

    def test_preuve_fenetre_trop_longue(self):
        p = self.preuve("gel", expire=self.t + 999_999)
        self.assert_refus("PREUVE_PERIMEE",
                          lambda: self.m.franchir(p, arbre("arbre-0"), self.t))

    def test_preuve_future(self):
        p = self.preuve("gel", emise=self.t + 60, expire=self.t + 660)
        self.assert_refus("PREUVE_FUTURE",
                          lambda: self.m.franchir(p, arbre("arbre-0"), self.t))

    def test_emission_non_monotone(self):
        self.franchir("gel")  # émise à t=1000
        p = self.preuve("sauvegarde", emise=900, expire=1500)
        self.assert_refus("PREUVE_PERIMEE", lambda: self.m.franchir(
            p, arbre("arbre-0"), self.t))

    def test_decision_en_attente_ferme(self):
        el = elements_ok("gel")
        el["decision_p0_1"] = "en_attente"
        p = self.preuve("gel", elements=el)
        self.assert_refus("DECISION_MANQUANTE",
                          lambda: self.m.franchir(p, arbre("arbre-0"), self.t))

    def test_preuve_requise_absente(self):
        self.franchir_jusqua("sauvegarde")
        el = elements_ok("cloture")
        del el["relecteur_distinct_auteur"]
        p = self.preuve("cloture", elements=el)
        self.assert_refus("PREUVE_INCOMPLETE", lambda: self.m.franchir(
            p, self.m.arbre_attendu, self.t))

    def test_preuve_requise_fausse(self):
        self.franchir_jusqua("cloture")
        el = elements_ok("normalisation")
        el["anti_doublon_matrice_vert"] = False
        p = self.preuve("normalisation", elements=el)
        self.assert_refus("PREUVE_INCOMPLETE", lambda: self.m.franchir(
            p, self.m.arbre_attendu, self.t))

    def test_secret_refuse_et_jamais_journalise(self):
        el = elements_ok("gel")
        el["api_token"] = "valeur-qui-ne-doit-pas-fuiter"
        p = self.preuve("gel", elements=el)
        self.assert_refus("SECRET_INTERDIT",
                          lambda: self.m.franchir(p, arbre("arbre-0"), self.t))
        self.assertNotIn("valeur-qui-ne-doit-pas-fuiter",
                         json.dumps(self.m.journal))

    def test_flottant_refuse(self):
        el = elements_ok("gel")
        el["compteur"] = 72.0
        p = self.preuve("gel", elements=el)
        self.assert_refus("ELEMENT_INVALIDE",
                          lambda: self.m.franchir(p, arbre("arbre-0"), self.t))

    def test_apres_short_tout_refuse(self):
        self.franchir_jusqua("short")
        p = self.preuve("short")
        self.assert_refus("SEQUENCE_TERMINEE", lambda: self.m.franchir(
            p, self.m.arbre_attendu, self.t))


class TestRollback(Base):
    def test_rollback_derniere_etape_restaure_arbre(self):
        self.franchir_jusqua("sauvegarde")
        p, h = self.franchir("cloture")
        restaure = self.m.rollback("cloture", h)
        self.assertEqual(restaure, arbre("arbre-sauvegarde"))
        self.assertEqual(self.m.etape_attendue, "cloture")
        self.assertEqual(self.m.journal[-1]["type"], "rollback")

    def test_rollback_non_lifo_refuse(self):
        _, h_gel = self.franchir("gel")
        self.franchir("sauvegarde")
        self.assert_refus("ROLLBACK_NON_LIFO",
                          lambda: self.m.rollback("gel", h_gel))

    def test_rollback_hash_inexact_refuse(self):
        self.franchir("gel")
        self.assert_refus("ROLLBACK_HASH_INEXACT",
                          lambda: self.m.rollback("gel", arbre("faux")))

    def test_rollback_vide_refuse(self):
        self.assert_refus("ROLLBACK_VIDE",
                          lambda: self.m.rollback("gel", GENESE))

    def test_rejeu_preuve_defaite_refuse_nouvelle_acceptee(self):
        self.franchir_jusqua("sauvegarde")
        p, h = self.franchir("cloture")
        self.m.rollback("cloture", h)
        self.assert_refus("REJEU_PREUVE", lambda: self.m.franchir(
            p, self.m.arbre_attendu, self.t))
        self.t += 10  # preuve nouvelle : émission ultérieure
        self.franchir("cloture")
        self.assertEqual(self.m.etape_attendue, "normalisation")


class TestChaineExportee(Base):
    def test_alteration_element_detectee(self):
        self.franchir_jusqua("normalisation")
        preuves = list(self.m.preuves)
        self.assertTrue(verifier_chaine(preuves, arbre("arbre-0")))
        falsifiee = fabriquer_preuve(
            "cloture", preuves[2].hash_precedente, preuves[2].arbre_avant,
            preuves[2].arbre_apres,
            {**dict(preuves[2].elements), "compteurs_recomptes": False},
            preuves[2].emise_a, preuves[2].expire_a)
        preuves[2] = falsifiee
        self.assertFalse(verifier_chaine(preuves, arbre("arbre-0")))

    def test_chaine_tronquee_ou_desordonnee(self):
        self.franchir_jusqua("cloture")
        preuves = list(self.m.preuves)
        self.assertFalse(verifier_chaine(preuves[1:], arbre("arbre-0")))
        self.assertFalse(verifier_chaine(
            [preuves[0], preuves[2], preuves[1]], arbre("arbre-0")))


if __name__ == "__main__":
    unittest.main()
