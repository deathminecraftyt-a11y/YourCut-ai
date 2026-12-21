"""Tests du prototype registre candidat fermé (logique pure)."""
import dataclasses
import json
import unittest

from yourcut.catalogue.registre_candidat_sim.demo import EXEMPLES
from yourcut.catalogue.registre_candidat_sim.registre import (
    MAX_PROPOSES, SCOPE_READ, SCOPE_WRITE, Entree, RegistreInvalide,
    charger, construire, depuis_dicts, distance_edition, empreinte,
    serialiser, valider,
)


def entree(nom="yourcut.projet_lister", **kw):
    base = dict(statut="branche", palier="socle", scope=SCOPE_READ,
                effet="read", approbation="none", proprietaire="test",
                resume="Résumé déclaré.")
    base.update(kw)
    return Entree(nom, **base)


def codes(entrees, plafond=120):
    return valider(entrees, plafond).codes()


class TestValide(unittest.TestCase):
    def test_exemples_demo_valides(self):
        r = construire(EXEMPLES)
        self.assertTrue(r.rapport.ok)
        self.assertEqual(r.rapport.compteurs["comptes_plafond"], 4)
        self.assertEqual(r.rapport.compteurs["exposes"], 3)

    def test_exposes_branche_seulement_sans_alias(self):
        r = construire(EXEMPLES)
        self.assertEqual(r.noms_exposes(), (
            "yourcut.projet_creer", "yourcut.projet_lister",
            "yourcut.rendu_lancer"))
        for alias in ("yourcut.projets_lister",):
            self.assertNotIn(alias, r.noms_exposes())
            self.assertFalse(r.contient(alias))
            with self.assertRaises(KeyError):
                r.obtenir(alias)

    def test_alias_resolu_en_interne_seulement(self):
        r = construire(EXEMPLES)
        self.assertEqual(r.resoudre_alias("yourcut.projets_lister"),
                         "yourcut.projet_lister")
        self.assertIsNone(r.resoudre_alias("yourcut.inconnu_lire"))

    def test_alias_proche_de_sa_cible_tolere(self):
        # Migration pluriel -> singulier : tolérée pour sa propre cible.
        self.assertEqual(codes([entree(alias=("yourcut.projets_lister",))]), ())

    def test_immuable_et_copie_defensive(self):
        alias = ["yourcut.projets_lister"]
        e = entree(alias=alias)
        alias.append("yourcut.autre_lire")
        self.assertEqual(e.alias, ("yourcut.projets_lister",))
        with self.assertRaises(dataclasses.FrozenInstanceError):
            e.nom = "yourcut.autre_lire"  # type: ignore[misc]

    def test_prefixe_partage_avertissement_pas_erreur(self):
        rapport = valider([entree(), entree("yourcut.projet_lister_tout")])
        self.assertTrue(rapport.ok)
        self.assertEqual([p.code for p in rapport.avertissements],
                         ["prefixe_partage"])


class TestNomsStatutsPaliers(unittest.TestCase):
    def test_noms_non_plats_refuses(self):
        for nom in ("yourcut.projet.lister", "projet_lister",
                    "yourcut.Projet_lister", "yourcut.projet__lister",
                    "yourcut.projet-lister", "yourcut.projet",
                    "yourcut.projet_lister_", "yourcut.1projet_lister",
                    "yourcut.pröjet_lister", ""):
            with self.subTest(nom=nom):
                self.assertIn("nom_invalide", codes([entree(nom)]))

    def test_suffixe_reserve_refuse(self):
        self.assertIn("nom_reserve", codes([entree("yourcut.projet_dispatch")]))

    def test_statuts_fermes_alias_et_ui_only_refuses(self):
        for statut in ("alias", "ui_only", "canonique_v2", "actif", ""):
            with self.subTest(statut=statut):
                self.assertIn("statut_inconnu",
                              codes([entree(statut=statut)]))

    def test_matrice_statut_palier(self):
        self.assertIn("matrice_statut_palier",
                      codes([entree(statut="propose", palier="v2",
                                    justification="x")]))
        self.assertIn("matrice_statut_palier",
                      codes([entree(statut="candidat", palier="socle",
                                    justification="x")]))
        self.assertIn("palier_inconnu", codes([entree(palier="v3")]))

    def test_justification_et_remplacant(self):
        self.assertIn("justification_manquante",
                      codes([entree(statut="candidat", palier="v2")]))
        self.assertIn("remplacant_manquant",
                      codes([entree(statut="deprecie", palier="hors")]))
        self.assertIn("remplacant_inattendu",
                      codes([entree(remplacant="yourcut.projet_lister")]))
        self.assertIn("remplacant_inconnu", codes([
            entree(), entree("yourcut.ancien_lire", statut="deprecie",
                             palier="hors",
                             remplacant="yourcut.absent_lire")]))
        self.assertIn("remplacant_deprecie", codes([
            entree("yourcut.vieux_lire", statut="deprecie", palier="hors",
                   remplacant="yourcut.ancien_lire"),
            entree("yourcut.ancien_lire", statut="deprecie", palier="hors",
                   remplacant="yourcut.vieux_lire")]))

    def test_proprietaire_resume_obligatoires(self):
        self.assertIn("proprietaire_manquant", codes([entree(proprietaire=" ")]))
        self.assertIn("resume_invalide", codes([entree(resume="")]))
        self.assertIn("resume_invalide", codes([entree(resume="x" * 201)]))


class TestScopes(unittest.TestCase):
    def test_scopes_fermes(self):
        for scope in ("quantum:full", "quantum:yourcut:enhanced",
                      "quantum:wiki:read", "read", ""):
            with self.subTest(scope=scope):
                self.assertIn("scope_invalide", codes([entree(scope=scope)]))

    def test_coherence_effet_scope_approbation(self):
        self.assertIn("incoherence_lecture",
                      codes([entree(approbation="plan")]))
        self.assertIn("incoherence_lecture",
                      codes([entree(scope=SCOPE_WRITE)]))
        self.assertIn("incoherence_ecriture", codes([
            entree(effet="write", scope=SCOPE_WRITE, approbation="none")]))
        self.assertEqual(codes([
            entree(effet="write", scope=SCOPE_WRITE,
                   approbation="enhanced")]), ())
        self.assertIn("approbation_inconnue",
                      codes([entree(approbation="toujours")]))


class TestPlafond(unittest.TestCase):
    MOTS = ("alpha bravo charlie delta echo foxtrot golf hotel india "
            "juliet kilo lima mike november oscar papa quebec romeo "
            "sierra tango uniform victor whisky xray yankee zulu "
            "abricot banane cerise datte figue grenade kiwi mangue "
            "orange poire raisin").split()

    def _n(self, n, statut="branche", palier="socle", **kw):
        return [entree(f"yourcut.{self.MOTS[i]}_lire", statut=statut,
                       palier=palier, **kw) for i in range(n)]

    def test_borne_exacte_et_depassement(self):
        self.assertTrue(valider(self._n(3), plafond=3).ok)
        rapport = valider(self._n(4), plafond=3)
        self.assertIn("depassement_plafond", rapport.codes())
        self.assertEqual(rapport.compteurs["depassement"], 1)
        self.assertEqual(rapport.compteurs["restant"], -1)

    def test_propose_hors_plafond_mais_borne(self):
        entrees = self._n(2) + self._n(
            MAX_PROPOSES + 1, statut="propose", palier="hors",
            justification="x")
        # noms propose distincts des branche
        entrees = entrees[:2] + [
            dataclasses.replace(e, nom=f"yourcut.{self.MOTS[i + 2]}_voir")
            for i, e in enumerate(entrees[2:])]
        self.assertIn("trop_proposes", codes(entrees, plafond=2))

    def test_plafond_invalide(self):
        for plafond in (0, 121, True, "120", 12.5):
            with self.subTest(plafond=plafond):
                self.assertIn("plafond_invalide",
                              codes([entree()], plafond=plafond))

    def test_registre_vide_refuse_avec_compteurs(self):
        rapport = valider([])
        self.assertEqual(rapport.codes(), ("registre_vide",))
        self.assertEqual(rapport.compteurs["total"], 0)


class TestDoublonsQuasi(unittest.TestCase):
    def test_doublon_exact_et_normalise(self):
        self.assertIn("doublon", codes([entree(), entree()]))
        self.assertIn("doublon_normalise", codes([
            entree(), entree("yourcut.projet-lister")]))

    def test_quasi_pluriel_jetons_distance(self):
        self.assertIn("quasi_homonyme", codes([
            entree(), entree("yourcut.projets_lister")]))
        self.assertIn("quasi_homonyme", codes([
            entree(), entree("yourcut.lister_projet")]))
        self.assertIn("quasi_homonyme", codes([
            entree(), entree("yourcut.projet_listez")]))

    def test_noms_legitimes_distincts_acceptes(self):
        # Paires réelles de forme proche mais distinctes : pas de faux positif.
        paires = [("yourcut.history_undo", "yourcut.history_redo"),
                  ("yourcut.job_list", "yourcut.job_start"),
                  ("yourcut.clip_move", "yourcut.clip_trim"),
                  ("yourcut.asset_list", "yourcut.asset_probe")]
        for a, b in paires:
            with self.subTest(a=a, b=b):
                self.assertNotIn("quasi_homonyme",
                                 codes([entree(a), entree(b)]))

    def test_alias_masque_partage_chaine(self):
        self.assertIn("alias_masque_canonique", codes([
            entree(), entree("yourcut.timeline_lire",
                             alias=("yourcut.projet_lister",))]))
        self.assertIn("alias_duplique", codes([
            entree(alias=("yourcut.ancien_lire",)),
            entree("yourcut.timeline_lire",
                   alias=("yourcut.ancien_lire",))]))
        self.assertIn("alias_soi",
                      codes([entree(alias=("yourcut.projet_lister",))]))
        self.assertIn("trop_alias", codes([entree(alias=tuple(
            f"yourcut.ancien{i}_lire" for i in range(4)))]))

    def test_alias_quasi_autre_canonique_refuse(self):
        self.assertIn("alias_quasi_homonyme", codes([
            entree(),
            entree("yourcut.timeline_lire",
                   alias=("yourcut.projets_lister",))]))

    def test_distance_edition(self):
        self.assertEqual(distance_edition("lister", "lister"), 0)
        self.assertEqual(distance_edition("lister", "listez"), 1)
        self.assertEqual(distance_edition("", "abc"), 3)


class TestSerialisation(unittest.TestCase):
    def test_deterministe_ordre_independant(self):
        a = construire(EXEMPLES)
        b = construire(tuple(reversed(EXEMPLES)))
        self.assertEqual(serialiser(a), serialiser(b))
        self.assertEqual(empreinte(a), empreinte(b))
        self.assertEqual(len(empreinte(a)), 64)

    def test_alias_tries_dans_serialisation(self):
        e1 = entree(alias=("yourcut.zancien_lire", "yourcut.aancien_lire"))
        e2 = entree(alias=("yourcut.aancien_lire", "yourcut.zancien_lire"))
        self.assertEqual(serialiser(construire([e1])),
                         serialiser(construire([e2])))

    def test_aller_retour(self):
        r = construire(EXEMPLES, plafond=72)
        recharge = charger(serialiser(r))
        self.assertEqual(recharge.noms(), r.noms())
        self.assertEqual(recharge.plafond, 72)
        self.assertEqual(empreinte(recharge), empreinte(r))

    def test_alteration_detectee(self):
        texte = serialiser(construire(EXEMPLES))
        altere = texte.replace("projet_lister", "projet_listez", 1)
        with self.assertRaises(RegistreInvalide) as ctx:
            charger(altere)
        self.assertIn("empreinte_invalide", ctx.exception.rapport.codes())

    def test_non_canonique_refuse(self):
        objet = json.loads(serialiser(construire(EXEMPLES)))
        joli = json.dumps(objet, indent=2, ensure_ascii=False)
        with self.assertRaises(RegistreInvalide) as ctx:
            charger(joli)
        self.assertIn("non_canonique", ctx.exception.rapport.codes())

    def test_cle_json_dupliquee_refusee(self):
        texte = serialiser(construire(EXEMPLES))
        double = texte.replace('"empreinte":', '"empreinte":"x","empreinte":', 1)
        with self.assertRaises(RegistreInvalide) as ctx:
            charger(double)
        self.assertIn("json_invalide", ctx.exception.rapport.codes())

    def test_schema_et_enveloppe_fermes(self):
        for texte in ('{"empreinte":"x"}', '[]', 'pas du json'):
            with self.subTest(texte=texte):
                with self.assertRaises(RegistreInvalide):
                    charger(texte)


class TestDepuisDicts(unittest.TestCase):
    def _dict(self, **kw):
        d = dict(nom="yourcut.projet_lister", statut="branche",
                 palier="socle", scope=SCOPE_READ, effet="read",
                 approbation="none", proprietaire="test", resume="Résumé.")
        d.update(kw)
        return d

    def test_ok(self):
        self.assertEqual(depuis_dicts([self._dict()]).noms(),
                         ("yourcut.projet_lister",))

    def test_champ_inconnu_ou_manquant_refuse(self):
        with self.assertRaises(RegistreInvalide) as ctx:
            depuis_dicts([self._dict(handler="evil")])
        self.assertIn("champ_inconnu", ctx.exception.rapport.codes())
        d = self._dict()
        del d["scope"]
        with self.assertRaises(RegistreInvalide) as ctx:
            depuis_dicts([d])
        self.assertIn("champ_manquant", ctx.exception.rapport.codes())

    def test_alias_non_liste_refuse(self):
        with self.assertRaises(RegistreInvalide) as ctx:
            depuis_dicts([self._dict(alias="yourcut.projets_lister")])
        self.assertIn("alias_invalide", ctx.exception.rapport.codes())


class TestCritique(unittest.TestCase):
    def test_types_non_textuels_ne_levent_pas(self):
        rapport = valider([entree(statut=["branche"], remplacant=["x"],
                                  justification=123)])
        self.assertIn("statut_inconnu", rapport.codes())
        self.assertIn("remplacant_invalide", rapport.codes())
        self.assertIn("justification_invalide", rapport.codes())

    def test_alias_chaine_refuse_pas_eclate(self):
        with self.assertRaises(TypeError):
            entree(alias="yourcut.projets_lister")

    def test_alias_sur_deprecie_ou_propose_refuse(self):
        self.assertIn("alias_statut_invalide", codes([
            entree(),
            entree("yourcut.ancien_lire", statut="deprecie", palier="hors",
                   remplacant="yourcut.projet_lister",
                   alias=("yourcut.vieux_lire",))]))

    def test_remplacant_propose_refuse(self):
        self.assertIn("remplacant_non_retenu", codes([
            entree("yourcut.idee_lire", statut="propose", palier="hors",
                   justification="x"),
            entree("yourcut.ancien_lire", statut="deprecie", palier="hors",
                   remplacant="yourcut.idee_lire")]))

    def test_charger_texte_enorme_refuse(self):
        with self.assertRaises(RegistreInvalide):
            charger("x" * 1_000_001)


if __name__ == "__main__":
    unittest.main()
