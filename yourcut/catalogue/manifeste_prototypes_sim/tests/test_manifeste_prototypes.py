"""Tests du prototype manifeste prototypes simulé (logique pure)."""
from __future__ import annotations

import hashlib
import json
import unittest

from yourcut.catalogue.manifeste_prototypes_sim import (
    Entree, charger_json, evaluer, manifeste_casse, manifeste_valide,
    normaliser_statut, valider_transition, verifier_hash_declares, vers_json,
)


def _hash(etiquette: str) -> str:
    return hashlib.sha256(f"test:{etiquette}".encode()).hexdigest()


def _canonique(chemin="yourcut/catalogue/exemple_x", **kw) -> Entree:
    base = dict(
        chemin=chemin, type="prototype", famille="audio",
        fonction="loudness", statut="canonique", raison="canonique-retenu",
        cible_integration="yourcut/qa/loudness.py", fichiers=3,
        lignes_py=100, sha256_arbre=_hash(chemin), decision="test",
    )
    base.update(kw)
    return Entree(**base)


def _gele(chemin="yourcut/catalogue/exemple_y", **kw) -> Entree:
    base = dict(
        chemin=chemin, type="prototype", famille="audio", statut="gele",
        raison="absorbe-canonique", fichiers=2, lignes_py=50,
        sha256_arbre=_hash(chemin), date_gel="2026-12-21",
        decision="test", rollback="statut -> canonique",
    )
    base.update(kw)
    return Entree(**base)


def _codes(rapport) -> set[str]:
    return {f.code for f in rapport.violations}


class TestStatuts(unittest.TestCase):
    def test_normalisation_accents_et_casse(self):
        self.assertEqual(normaliser_statut("Gelé"), "gele")
        self.assertEqual(normaliser_statut(" archivé "), "archive")
        self.assertEqual(normaliser_statut("RÉSERVOIR"), "reservoir")
        self.assertEqual(normaliser_statut("canonique"), "canonique")

    def test_statut_inconnu_refuse(self):
        for mauvais in ("actif", "supprime", "canonique-candidat", ""):
            with self.assertRaises(ValueError):
                normaliser_statut(mauvais)
        with self.assertRaises(TypeError):
            normaliser_statut(None)

    def test_raison_incompatible_avec_statut(self):
        with self.assertRaises(ValueError):
            _canonique(raison="doublon-version")
        with self.assertRaises(ValueError):
            _gele(raison="raison-inventee")

    def test_transitions(self):
        self.assertTrue(valider_transition("canonique", "gelé"))
        self.assertTrue(valider_transition("gele", "archive"))
        self.assertTrue(valider_transition("gele", "canonique"))  # dégel
        self.assertTrue(valider_transition("archive", "gele"))    # rollback
        self.assertFalse(valider_transition("canonique", "archive"))
        self.assertFalse(valider_transition("archive", "canonique"))
        self.assertFalse(valider_transition("reservoir", "canonique"))
        self.assertFalse(valider_transition("canonique", "reservoir"))
        self.assertTrue(valider_transition("gele", "gele"))


class TestStructure(unittest.TestCase):
    def test_chemins_dangereux_refuses(self):
        for mauvais in ("/etc/passwd", "../secret", "yourcut//catalogue/x",
                        "yourcut/catalogue/x/", "yourcut\\catalogue\\x",
                        " yourcut/catalogue/x", "yourcut/catalogue/.."):
            with self.assertRaises((ValueError, TypeError), msg=mauvais):
                _canonique(chemin=mauvais)

    def test_forme_chemin_par_type(self):
        with self.assertRaises(ValueError):
            _canonique(chemin="yourcut/catalogue/sous/dossier")
        with self.assertRaises(ValueError):
            _canonique(chemin="docs/catalogue/x.md")  # prototype ≠ document
        with self.assertRaises(ValueError):
            Entree(chemin="yourcut/catalogue/x", type="document",
                   famille="audio", statut="canonique", raison="reference",
                   cible_integration="docs/catalogue/INDEX.md",
                   sha256_arbre=_hash("doc"), decision="test")

    def test_archive_hors_archive_refuse(self):
        with self.assertRaises(ValueError):
            _gele(statut="archive", raison="archive-physique")

    def test_hash_declare_format_strict(self):
        for mauvais in ("abc", "A" * 64, "g" * 64, "0" * 64, ""):
            with self.assertRaises(ValueError, msg=mauvais):
                _canonique(sha256_arbre=mauvais)

    def test_compteurs_bool_et_negatifs_refuses(self):
        with self.assertRaises(TypeError):
            _canonique(fichiers=True)
        with self.assertRaises(ValueError):
            _canonique(fichiers=0)
        with self.assertRaises(ValueError):
            _canonique(lignes_py=-1)

    def test_date_gel_iso_reelle(self):
        with self.assertRaises(ValueError):
            _gele(date_gel="21/12/2026")
        with self.assertRaises(ValueError):
            _gele(date_gel="2026-02-30")

    def test_decision_requise(self):
        with self.assertRaises(ValueError):
            _canonique(decision="  ")


class TestCouvertureEtDoublons(unittest.TestCase):
    def test_fixture_valide_passe_100_pct(self):
        entrees, inventaire = manifeste_valide()
        rapport = evaluer(entrees, inventaire)
        self.assertTrue(rapport.passed, rapport.violations)
        self.assertEqual(rapport.couverture_pct, 100.0)
        self.assertEqual(rapport.par_statut, {
            "canonique": 2, "gele": 1, "archive": 1, "reservoir": 1})
        self.assertEqual(rapport.non_classes, ())
        self.assertEqual(rapport.fantomes, ())

    def test_non_classe_et_fantome(self):
        rapport = evaluer([_canonique()],
                          ["yourcut/catalogue/exemple_x",
                           "yourcut/catalogue/exemple_oublie"])
        self.assertFalse(rapport.passed)
        self.assertIn("NON_CLASSE", _codes(rapport))
        self.assertEqual(rapport.couverture_pct, 50.0)
        rapport2 = evaluer([_canonique()], [])
        self.assertIn("INVENTAIRE_VIDE", _codes(rapport2))
        self.assertIn("FANTOME", _codes(rapport2))
        self.assertEqual(rapport2.couverture_pct, 0.0)  # jamais 100 %

    def test_doublon_chemin_refuse(self):
        entree = _canonique()
        rapport = evaluer([entree, entree], [entree.chemin])
        self.assertIn("DOUBLON_CHEMIN", _codes(rapport))
        self.assertFalse(rapport.passed)

    def test_doublon_inventaire_refuse(self):
        entree = _canonique()
        rapport = evaluer([entree], [entree.chemin, entree.chemin])
        self.assertIn("DOUBLON_INVENTAIRE", _codes(rapport))

    def test_doublon_hash_refuse(self):
        a = _canonique("yourcut/catalogue/exemple_a")
        b = _canonique("yourcut/catalogue/exemple_b", fonction="autre",
                       sha256_arbre=a.sha256_arbre)
        rapport = evaluer([a, b], [a.chemin, b.chemin])
        self.assertIn("DOUBLON_HASH", _codes(rapport))

    def test_deux_canoniques_meme_fonction_refuses(self):
        a = _canonique("yourcut/catalogue/exemple_a")
        b = _canonique("yourcut/catalogue/exemple_b")  # même fonction
        rapport = evaluer([a, b], [a.chemin, b.chemin])
        self.assertIn("DOUBLON_CANONIQUE", _codes(rapport))

    def test_fixture_cassee_familles(self):
        entrees, inventaire = manifeste_casse()
        rapport = evaluer(entrees, inventaire)
        self.assertFalse(rapport.passed)
        attendus = {
            "CANONIQUE_SANS_CIBLE", "DOUBLON_CANONIQUE", "DOUBLON_CHEMIN",
            "DOUBLON_HASH", "DOUBLON_INVENTAIRE", "NON_CLASSE", "FANTOME",
            "GEL_AVANT_DIFF", "FIGE_SANS_DATE_GEL", "FIGE_SANS_ROLLBACK",
            "REMPLACANT_ABSENT", "ARCHIVE_SANS_ORIGINE",
        }
        self.assertTrue(attendus <= _codes(rapport),
                        attendus - _codes(rapport))
        self.assertLess(rapport.couverture_pct, 100.0)

    def test_rapport_deterministe(self):
        entrees, inventaire = manifeste_casse()
        r1 = evaluer(entrees, inventaire)
        r2 = evaluer(list(reversed(entrees)), list(reversed(inventaire)))
        self.assertEqual(r1.violations, r2.violations)


class TestCoherenceRenvois(unittest.TestCase):
    def test_remplacant_non_canonique_et_soi_meme(self):
        gele_a = _gele("yourcut/catalogue/exemple_a", raison="doublon-version",
                       remplace_par="yourcut/catalogue/exemple_b")
        gele_b = _gele("yourcut/catalogue/exemple_b")
        rapport = evaluer([gele_a, gele_b], [gele_a.chemin, gele_b.chemin])
        self.assertIn("REMPLACANT_NON_CANONIQUE", _codes(rapport))
        soi = _gele(raison="doublon-version",
                    remplace_par="yourcut/catalogue/exemple_y")
        rapport = evaluer([soi], [soi.chemin])
        self.assertIn("REMPLACE_SOI_MEME", _codes(rapport))

    def test_cycle_remplacement(self):
        a = _gele("yourcut/catalogue/exemple_a", raison="doublon-version",
                  remplace_par="yourcut/catalogue/exemple_b")
        b = _gele("yourcut/catalogue/exemple_b", raison="doublon-version",
                  remplace_par="yourcut/catalogue/exemple_a")
        rapport = evaluer([a, b], [a.chemin, b.chemin])
        self.assertIn("CYCLE_REMPLACEMENT", _codes(rapport))

    def test_doublon_version_sans_remplacant(self):
        gele = _gele(raison="doublon-version")
        rapport = evaluer([gele], [gele.chemin])
        self.assertIn("DOUBLON_SANS_REMPLACANT", _codes(rapport))

    def test_canonique_avec_date_gel_ou_remplace(self):
        rapport = evaluer([_canonique(date_gel="2026-12-21")],
                          ["yourcut/catalogue/exemple_x"])
        self.assertIn("CANONIQUE_AVEC_DATE_GEL", _codes(rapport))
        rapport = evaluer(
            [_canonique(remplace_par="yourcut/catalogue/exemple_z")],
            ["yourcut/catalogue/exemple_x"])
        self.assertIn("CANONIQUE_REMPLACE", _codes(rapport))

    def test_gel_avant_diff_refuse_mais_canonique_tolere(self):
        gele = _gele(diff_requis_avant_gel=True)
        self.assertIn("GEL_AVANT_DIFF",
                      _codes(evaluer([gele], [gele.chemin])))
        canonique = _canonique(diff_requis_avant_gel=True)
        self.assertNotIn("GEL_AVANT_DIFF",
                         _codes(evaluer([canonique], [canonique.chemin])))

    def test_origine_sans_archivage(self):
        gele = _gele(chemin_origine="yourcut/catalogue/exemple_y")
        rapport = evaluer([gele], [gele.chemin])
        self.assertIn("ORIGINE_SANS_ARCHIVAGE", _codes(rapport))


class TestHashDeclares(unittest.TestCase):
    def test_hash_conformes_passent(self):
        entrees, _ = manifeste_valide()
        observes = {e.chemin: e.sha256_arbre for e in entrees}
        rapport = verifier_hash_declares(entrees, observes)
        self.assertTrue(rapport.passed, rapport.violations)

    def test_gele_modifie_alerte_canonique_evolue_warning(self):
        entrees, _ = manifeste_valide()
        observes = {e.chemin: e.sha256_arbre for e in entrees}
        observes["yourcut/catalogue/exemple_verificateur"] = _hash("modifie")
        observes["yourcut/catalogue/exemple_verificateur_v2"] = _hash("evolue")
        rapport = verifier_hash_declares(entrees, observes)
        self.assertFalse(rapport.passed)
        self.assertIn("HASH_MODIFIE_ALERTE", _codes(rapport))
        self.assertIn("HASH_CANONIQUE_EVOLUE",
                      {f.code for f in rapport.warnings})

    def test_observation_manquante_fige_fail_closed(self):
        entrees, _ = manifeste_valide()
        rapport = verifier_hash_declares(entrees, {})
        self.assertFalse(rapport.passed)
        # 3 figés (gelé, archivé, réservoir) en violation, 2 canoniques warning.
        self.assertEqual(
            sum(1 for f in rapport.violations
                if f.code == "HASH_NON_VERIFIE"), 3)
        self.assertEqual(
            sum(1 for f in rapport.warnings
                if f.code == "HASH_NON_VERIFIE"), 2)

    def test_observation_fantome_et_illisible(self):
        entrees, _ = manifeste_valide()
        observes = {e.chemin: e.sha256_arbre for e in entrees}
        observes["yourcut/catalogue/exemple_inconnu"] = _hash("x")
        observes["yourcut/catalogue/agent_001"] = "pas-un-hash"
        rapport = verifier_hash_declares(entrees, observes)
        self.assertIn("OBSERVATION_FANTOME", _codes(rapport))
        self.assertIn("HASH_OBSERVE_ILLISIBLE", _codes(rapport))


class TestJson(unittest.TestCase):
    def test_aller_retour_deterministe(self):
        entrees, inventaire = manifeste_valide()
        texte1, texte2 = vers_json(entrees), vers_json(reversed(entrees))
        self.assertEqual(texte1, texte2)  # tri stable, pas de date injectée
        relues = charger_json(texte1)
        self.assertEqual({e.chemin for e in relues},
                         {e.chemin for e in entrees})
        self.assertTrue(evaluer(relues, inventaire).passed)

    def test_cle_json_dupliquee_refusee(self):
        entrees, _ = manifeste_valide()
        objet = json.loads(vers_json(entrees[:1]))
        ligne = json.dumps(objet["entrees"][0])
        # Même clé « statut » deux fois dans l'objet d'entrée.
        ligne_dup = ligne[:-1] + ', "statut": "gele"}'
        with self.assertRaises(ValueError):
            charger_json('{"entrees": [' + ligne_dup + "]}")

    def test_champs_inconnus_et_manquants_refuses(self):
        entrees, _ = manifeste_valide()
        objet = json.loads(vers_json(entrees[:1]))
        objet["entrees"][0]["champ_surprise"] = 1
        with self.assertRaises(ValueError):
            charger_json(json.dumps(objet))
        objet = json.loads(vers_json(entrees[:1]))
        del objet["entrees"][0]["sha256_arbre"]
        with self.assertRaises(ValueError):
            charger_json(json.dumps(objet))

    def test_texte_non_json_refuse(self):
        with self.assertRaises(ValueError):
            charger_json("pas du json")
        with self.assertRaises(TypeError):
            charger_json(None)  # type: ignore[arg-type]


class TestPasseCritique(unittest.TestCase):
    """Non-régressions de la passe adversariale (critic-loop)."""

    def test_rollback_espaces_ne_contourne_pas(self):
        gele = _gele(rollback="   ")
        self.assertIsNone(gele.rollback)
        self.assertIn("FIGE_SANS_ROLLBACK",
                      _codes(evaluer([gele], [gele.chemin])))

    def test_collision_de_casse_refusee(self):
        a = _canonique("yourcut/catalogue/Exemple_A")
        b = _canonique("yourcut/catalogue/exemple_a", fonction="autre")
        rapport = evaluer([a, b], [a.chemin, b.chemin])
        self.assertIn("DOUBLON_CHEMIN_CASSE", _codes(rapport))

    def test_hash_doublon_chemin_signale_aussi(self):
        entree = _gele()
        rapport = verifier_hash_declares(
            [entree, entree], {entree.chemin: entree.sha256_arbre})
        self.assertIn("DOUBLON_CHEMIN", _codes(rapport))
        self.assertFalse(rapport.passed)

    def test_couverture_hash_partielle_honnete(self):
        entrees, _ = manifeste_valide()
        observes = {entrees[0].chemin: entrees[0].sha256_arbre}
        rapport = verifier_hash_declares(entrees, observes)
        self.assertEqual(rapport.couverture_pct, 20.0)  # 1 conforme / 5

    def test_longue_chaine_sans_cycle_rapide(self):
        # 2 000 renvois en chaîne : détection linéaire, pas de faux cycle.
        entrees = [_canonique("yourcut/catalogue/exemple_0000")]
        for i in range(1, 2000):
            entrees.append(_gele(
                f"yourcut/catalogue/exemple_{i:04d}",
                raison="doublon-version",
                remplace_par=f"yourcut/catalogue/exemple_{i - 1:04d}"))
        rapport = evaluer(entrees, [e.chemin for e in entrees])
        self.assertNotIn("CYCLE_REMPLACEMENT", _codes(rapport))


if __name__ == "__main__":
    unittest.main()
