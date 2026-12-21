"""Tests du prototype manifest_diff (logique pure, aucune archive réelle)."""

import copy
import hashlib
import json
import unittest

from yourcut.catalogue.manifest_diff import (
    ManifestRefuseError,
    appliquer_diff,
    comparer_manifestes,
    construire_manifeste,
    hash_contenu,
    normaliser_manifeste,
)

H_VIDE = hashlib.sha256(b"").hexdigest()


def manifeste(contenus):
    return construire_manifeste(contenus).exiger_valide()


def diff(avant, apres):
    return comparer_manifestes(manifeste(avant), manifeste(apres)).exiger_valide()


class TestConstruction(unittest.TestCase):
    def test_hash_et_taille_connus(self):
        m = manifeste({"a.txt": b"abc", "dossier/b.txt": "héllo"})
        par = m.par_chemin
        self.assertEqual(par["a.txt"].sha256, hashlib.sha256(b"abc").hexdigest())
        self.assertEqual(par["a.txt"].taille, 3)
        self.assertEqual(par["dossier/b.txt"].taille, len("héllo".encode()))
        self.assertEqual(m.nombre_fichiers, 2)
        self.assertEqual(m.total_octets, 3 + len("héllo".encode()))

    def test_hash_agrege_format_sha256sum(self):
        m = manifeste({"b.txt": b"2", "a.txt": b"1"})
        attendu = hashlib.sha256(
            f"{hash_contenu(b'1')}  a.txt\n{hash_contenu(b'2')}  b.txt\n".encode()
        ).hexdigest()
        self.assertEqual(m.hash_agrege, attendu)
        # Indépendant de l'ordre d'entrée.
        self.assertEqual(manifeste({"a.txt": b"1", "b.txt": b"2"}).hash_agrege, attendu)

    def test_manifeste_vide(self):
        m = manifeste({})
        self.assertEqual(m.hash_agrege, H_VIDE)
        self.assertEqual((m.nombre_fichiers, m.total_octets), (0, 0))

    def test_normaliser_formes_equivalentes(self):
        h = hash_contenu(b"x")
        formes = [
            {"a.txt": (h, 1)},
            {"a.txt": {"sha256": h, "taille": 1}},
            [("a.txt", (h, 1))],
            [{"chemin": "a.txt", "sha256": h, "taille": 1}],
        ]
        agreges = {normaliser_manifeste(f).exiger_valide().hash_agrege for f in formes}
        self.assertEqual(len(agreges), 1)

    def test_chemins_dangereux_refuses(self):
        for chemin in ("/abs.txt", "../evasion.txt", "a/../b.txt", "a//b.txt",
                       "./a.txt", "a.txt/", "a\\b.txt", "", " a.txt"):
            with self.subTest(chemin=chemin):
                r = construire_manifeste({chemin: b"x"})
                self.assertFalse(r.ok)
                self.assertIsNone(r.manifeste)
                self.assertEqual(r.erreurs[0].code, "chemin_invalide")

    def test_hash_et_taille_invalides_refuses(self):
        cas = [
            ({"a.txt": ("xyz", 1)}, "hash_invalide"),
            ({"a.txt": (hash_contenu(b"x").upper(), 1)}, "hash_invalide"),
            ({"a.txt": (hash_contenu(b"x"), -1)}, "taille_invalide"),
            ({"a.txt": (hash_contenu(b"x"), True)}, "taille_invalide"),
            ({"a.txt": (hash_contenu(b"x"), 1.0)}, "taille_invalide"),
        ]
        for source, code in cas:
            with self.subTest(code=code, source=source):
                r = normaliser_manifeste(source)
                self.assertFalse(r.ok)
                self.assertIn(code, [e.code for e in r.erreurs])

    def test_doublon_chemin_refuse(self):
        h = hash_contenu(b"x")
        r = normaliser_manifeste([("a.txt", (h, 1)), ("a.txt", (h, 1))])
        self.assertFalse(r.ok)
        self.assertIn("doublon_chemin", [e.code for e in r.erreurs])

    def test_meme_hash_deux_tailles_refuse(self):
        h = hash_contenu(b"x")
        r = normaliser_manifeste({"a.txt": (h, 1), "b.txt": (h, 2)})
        self.assertFalse(r.ok)
        self.assertIn("incoherence_hash_taille", [e.code for e in r.erreurs])

    def test_contenu_invalide_refuse_sans_crash(self):
        for source in ({"a.txt": 42}, None, "texte", 123):
            with self.subTest(source=source):
                self.assertFalse(construire_manifeste(source).ok)


class TestDiff(unittest.TestCase):
    def test_identiques(self):
        d = diff({"a.txt": b"1", "b.txt": b"2"}, {"b.txt": b"2", "a.txt": b"1"})
        self.assertTrue(d.identiques)
        self.assertEqual(d.octets_a_copier, 0)
        self.assertEqual(d.plan(), ())
        self.assertEqual([e.chemin for e in d.inchanges], ["a.txt", "b.txt"])

    def test_ajout(self):
        d = diff({"a.txt": b"1"}, {"a.txt": b"1", "nouveau.txt": b"12345"})
        self.assertEqual([e.chemin for e in d.ajoutes], ["nouveau.txt"])
        self.assertEqual((d.supprimes, d.modifies, d.renommes), ((), (), ()))
        self.assertEqual(d.octets_a_copier, 5)
        self.assertEqual(d.octets_economises, 1)
        self.assertEqual([op.type for op in d.plan()], ["copier"])

    def test_suppression(self):
        d = diff({"a.txt": b"1", "vieux.txt": b"123"}, {"a.txt": b"1"})
        self.assertEqual([e.chemin for e in d.supprimes], ["vieux.txt"])
        self.assertEqual(d.octets_a_copier, 0)
        self.assertEqual([(op.type, op.chemin) for op in d.plan()],
                         [("supprimer", "vieux.txt")])

    def test_modification(self):
        d = diff({"a.txt": b"avant"}, {"a.txt": b"apres-plus-long"})
        self.assertEqual(len(d.modifies), 1)
        m = d.modifies[0]
        self.assertEqual(m.sha256_avant, hash_contenu(b"avant"))
        self.assertEqual(m.sha256_apres, hash_contenu(b"apres-plus-long"))
        self.assertEqual((m.taille_avant, m.taille_apres), (5, 15))
        self.assertEqual(d.octets_a_copier, 15)
        self.assertEqual(d.ajoutes, ())
        self.assertEqual(d.supprimes, ())

    def test_modification_meme_taille_detectee_par_hash(self):
        d = diff({"a.txt": b"aaaa"}, {"a.txt": b"bbbb"})
        self.assertEqual(len(d.modifies), 1)
        self.assertEqual(d.octets_a_copier, 4)

    def test_renommage_pur_zero_octet(self):
        d = diff({"ancien/nom.txt": b"contenu", "a.txt": b"1"},
                 {"nouveau/nom.txt": b"contenu", "a.txt": b"1"})
        self.assertEqual(len(d.renommes), 1)
        r = d.renommes[0]
        self.assertEqual((r.de, r.vers), ("ancien/nom.txt", "nouveau/nom.txt"))
        self.assertEqual((d.ajoutes, d.supprimes), ((), ()))
        self.assertEqual(d.octets_a_copier, 0)
        self.assertEqual(d.octets_economises, len(b"contenu") + 1)
        self.assertEqual([(op.type, op.source, op.chemin) for op in d.plan()],
                         [("renommer", "ancien/nom.txt", "nouveau/nom.txt")])

    def test_renommage_avec_modification_non_devine(self):
        # Hash changé : suppression + ajout (recopie), jamais un renommage deviné.
        d = diff({"a.txt": b"v1"}, {"b.txt": b"v2"})
        self.assertEqual(d.renommes, ())
        self.assertEqual([e.chemin for e in d.ajoutes], ["b.txt"])
        self.assertEqual([e.chemin for e in d.supprimes], ["a.txt"])
        self.assertEqual(d.octets_a_copier, 2)

    def test_renommage_ambigu_non_devine(self):
        # Même contenu supprimé à 2 endroits, ajouté à 1 : appariement incertain.
        d = diff({"x.txt": b"dup", "y.txt": b"dup"}, {"z.txt": b"dup"})
        self.assertEqual(d.renommes, ())
        self.assertEqual(len(d.ambigus), 1)
        self.assertEqual(d.ambigus[0].supprimes, ("x.txt", "y.txt"))
        self.assertEqual(d.ambigus[0].ajoutes, ("z.txt",))
        self.assertEqual([e.chemin for e in d.ajoutes], ["z.txt"])
        self.assertEqual(d.octets_a_copier, 3)  # recopie sûre plutôt que deviner

    def test_contenu_duplique_mais_appariement_certain(self):
        # Un doublon inchangé ne rend pas le renommage de l'autre ambigu.
        d = diff({"garde.txt": b"dup", "bouge.txt": b"dup"},
                 {"garde.txt": b"dup", "arrive.txt": b"dup"})
        self.assertEqual([(r.de, r.vers) for r in d.renommes],
                         [("bouge.txt", "arrive.txt")])
        self.assertEqual(d.ambigus, ())

    def test_mixte_complet_et_ordre_du_plan(self):
        avant = {"garde.txt": b"g", "modif.txt": b"v1", "part.txt": b"p",
                 "ancien.txt": b"renomme-moi"}
        apres = {"garde.txt": b"g", "modif.txt": b"v2-plus", "neuf.txt": b"n",
                 "nouveau.txt": b"renomme-moi"}
        d = diff(avant, apres)
        self.assertEqual([e.chemin for e in d.ajoutes], ["neuf.txt"])
        self.assertEqual([e.chemin for e in d.supprimes], ["part.txt"])
        self.assertEqual([m.chemin for m in d.modifies], ["modif.txt"])
        self.assertEqual([(r.de, r.vers) for r in d.renommes],
                         [("ancien.txt", "nouveau.txt")])
        self.assertEqual([e.chemin for e in d.inchanges], ["garde.txt"])
        self.assertEqual(d.octets_a_copier, 1 + len(b"v2-plus"))
        # Copier d'abord, renommer, supprimer en dernier (sûreté).
        self.assertEqual([op.type for op in d.plan()],
                         ["copier", "copier", "renommer", "supprimer"])

    def test_depuis_vide_et_vers_vide(self):
        d = diff({}, {"a.txt": b"1", "b.txt": b"22"})
        self.assertEqual(len(d.ajoutes), 2)
        self.assertEqual(d.octets_a_copier, 3)
        d2 = diff({"a.txt": b"1"}, {})
        self.assertEqual(len(d2.supprimes), 1)
        self.assertTrue(diff({}, {}).identiques)

    def test_incoherence_croisee_refusee(self):
        h = hash_contenu(b"x")
        r = comparer_manifestes({"a.txt": (h, 1)}, {"a.txt": (h, 99)})
        self.assertFalse(r.ok)
        self.assertIsNone(r.diff)
        self.assertIn("incoherence_hash_taille", [e.code for e in r.erreurs])
        with self.assertRaises(ManifestRefuseError):
            r.exiger_valide()

    def test_entrees_invalides_aucun_diff_partiel(self):
        r = comparer_manifestes({"a.txt": b"1"}, {"../x.txt": ("bad", -1)})
        self.assertFalse(r.ok)
        self.assertIsNone(r.diff)
        self.assertFalse(r.resume()["ok"])

    def test_resume_json_serialisable(self):
        d = diff({"a.txt": b"1"}, {"b.txt": b"1", "c.txt": b"22"})
        resume = json.loads(json.dumps(d.resume()))
        self.assertEqual(resume["renommes"][0]["de"], "a.txt")
        self.assertEqual(resume["octets_a_copier"], 2)
        self.assertNotEqual(resume["hash_agrege_avant"], resume["hash_agrege_apres"])


class TestReconstruction(unittest.TestCase):
    def test_appliquer_reconstruit_apres(self):
        avant = {"garde.txt": b"g", "modif.txt": b"v1", "part.txt": b"p",
                 "ancien.txt": b"r"}
        apres = {"garde.txt": b"g", "modif.txt": b"v2", "neuf.txt": b"n",
                 "nouveau.txt": b"r"}
        d = diff(avant, apres)
        reconstruit = appliquer_diff(manifeste(avant), d).exiger_valide()
        self.assertEqual(reconstruit.hash_agrege, manifeste(apres).hash_agrege)
        self.assertEqual(reconstruit.entrees, manifeste(apres).entrees)

    def test_appliquer_sur_mauvais_avant_refuse(self):
        d = diff({"a.txt": b"1"}, {"a.txt": b"2"})
        r = appliquer_diff(manifeste({"autre.txt": b"9"}), d)
        self.assertFalse(r.ok)
        self.assertEqual(r.erreurs[0].code, "avant_incoherent")


class TestPurete(unittest.TestCase):
    def test_entrees_non_mutees_et_ordre_indifferent(self):
        avant = {"b.txt": (hash_contenu(b"2"), 1), "a.txt": (hash_contenu(b"1"), 1)}
        apres = {"c.txt": (hash_contenu(b"1"), 1), "b.txt": (hash_contenu(b"2"), 1)}
        copie_avant, copie_apres = copy.deepcopy(avant), copy.deepcopy(apres)
        r1 = comparer_manifestes(avant, apres).exiger_valide()
        r2 = comparer_manifestes(dict(reversed(list(avant.items()))),
                                 dict(reversed(list(apres.items())))).exiger_valide()
        self.assertEqual((avant, apres), (copie_avant, copie_apres))
        self.assertEqual(r1.resume(), r2.resume())
        self.assertEqual([(r.de, r.vers) for r in r1.renommes], [("a.txt", "c.txt")])


if __name__ == "__main__":
    unittest.main()
