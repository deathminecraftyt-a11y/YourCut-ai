"""Tests logique pure : aucune lecture disque, aucun git, que du déclaré."""
import copy
import hashlib
import unicodedata
import unittest

from yourcut.catalogue.manifeste_gel_sim import (
    ClasseGit, Entree, ManifesteGel, ManifesteRefuse, comparer, juger_ignore,
)


def h(texte):
    return hashlib.sha256(texte.encode()).hexdigest()


def e(chemin, classe=ClasseGit.SUIVI_PROPRE, contenu=None, **kw):
    contenu = chemin if contenu is None else contenu
    if classe is ClasseGit.SUPPRIME:
        return Entree(chemin, classe, **kw)
    return Entree(chemin, classe, len(contenu), h(contenu), **kw)


class TestChemins(unittest.TestCase):
    def test_relatif_canonique_accepte(self):
        self.assertEqual(e("a/b/c.py").chemin, "a/b/c.py")
        self.assertEqual(e("fichier-avec_tirets.md").chemin,
                         "fichier-avec_tirets.md")

    def test_absolus_et_urls_refuses(self):
        for chemin in ["/etc/passwd", "/home/nlox/x.py", "C:/Users/x.py",
                       "c:\\Users\\x.py", "\\\\serveur\\partage\\x.py",
                       "~/x.py", "~nlox/x.py",
                       "https://exemple.test/x.py"]:
            with self.subTest(chemin=chemin):
                with self.assertRaises(ManifesteRefuse):
                    e(chemin)

    def test_traversee_et_non_canoniques_refuses(self):
        for chemin in ["../x.py", "a/../../x.py", "a/./b.py", "./a.py",
                       "a//b.py", "a/b.py/", "a\\b.py", "", " a.py",
                       "a.py ", "a/b./c.py", "-rf.py", "a\x00b.py",
                       "a\nb.py"]:
            with self.subTest(chemin=chemin):
                with self.assertRaises(ManifesteRefuse):
                    e(chemin)

    def test_noms_reserves_windows_refuses(self):
        for chemin in ["CON", "dossier/nul.txt", "aux.py", "COM1.log"]:
            with self.subTest(chemin=chemin):
                with self.assertRaises(ManifesteRefuse):
                    e(chemin)

    def test_unicode_normalise_nfc(self):
        nfd = unicodedata.normalize("NFD", "café/module.py")
        self.assertEqual(e(nfd).chemin, "café/module.py")

    def test_non_chaine_refuse(self):
        for chemin in [None, 42, b"a.py"]:
            with self.subTest(chemin=chemin):
                with self.assertRaises(ManifesteRefuse):
                    Entree(chemin, ClasseGit.SUIVI_PROPRE, 1, h("x"))


class TestSecrets(unittest.TestCase):
    def test_secrets_refuses_toutes_classes(self):
        for chemin in [".env", "config/.env.production", "prod.env",
                       ".netrc", "cles/id_rsa", "cles/id_ed25519.pub",
                       "certs/serveur.pem", "certs/cle.key",
                       "app/credentials.json", "docs/mon-secret.md",
                       "src/api_key.txt", ".ssh/config", ".aws/credentials",
                       "config/passwords.txt", "auth_token.json",
                       "config/credentials/prod.json", ".env/config",
                       "secrets/prod.yaml", "token.txt", ".envrc"]:
            for classe in ClasseGit:
                with self.subTest(chemin=chemin, classe=classe):
                    with self.assertRaises(ManifesteRefuse) as ctx:
                        e(chemin, classe)
                    self.assertEqual(ctx.exception.porte, "secret")

    def test_ancien_chemin_secret_refuse(self):
        with self.assertRaises(ManifesteRefuse):
            e("nouveau.py", ClasseGit.RENOMME, ancien_chemin=".env")

    def test_faux_positifs_assumes(self):
        # Documenté : l'heuristique refuse aussi ces noms innocents.
        for chemin in ["docs/secretariat.md", "src/password_strength.py"]:
            with self.subTest(chemin=chemin):
                with self.assertRaises(ManifesteRefuse):
                    e(chemin)


class TestCoherence(unittest.TestCase):
    def test_classe_inconnue_refusee(self):
        with self.assertRaises(ManifesteRefuse):
            Entree("a.py", "modifie", 1, h("x"))

    def test_classe_chaine_acceptee(self):
        self.assertIs(e("a.py", "indexe").classe, ClasseGit.INDEXE)

    def test_taille_invalide_refusee(self):
        for taille in [None, -1, 1.5, "10", True]:
            with self.subTest(taille=taille):
                with self.assertRaises(ManifesteRefuse):
                    Entree("a.py", ClasseGit.SUIVI_PROPRE, taille, h("x"))

    def test_taille_zero_acceptee(self):
        self.assertEqual(Entree("vide.py", ClasseGit.SUIVI_PROPRE, 0,
                                h("")).taille, 0)

    def test_sha_invalide_refuse(self):
        for sha in [None, "", "abc", "g" * 64, h("x") + "0", 42]:
            with self.subTest(sha=sha):
                with self.assertRaises(ManifesteRefuse):
                    Entree("a.py", ClasseGit.SUIVI_PROPRE, 1, sha)

    def test_sha_majuscules_normalise(self):
        self.assertEqual(Entree("a.py", ClasseGit.SUIVI_PROPRE, 1,
                                h("x").upper()).sha256, h("x"))

    def test_supprime_sans_taille_ni_hash(self):
        entree = e("vieux.py", ClasseGit.SUPPRIME)
        self.assertIsNone(entree.taille)
        with self.assertRaises(ManifesteRefuse):
            Entree("vieux.py", ClasseGit.SUPPRIME, 10, h("x"))
        with self.assertRaises(ManifesteRefuse):
            Entree("vieux.py", ClasseGit.SUPPRIME, None, h("x"))

    def test_renomme_exige_ancien_different(self):
        entree = e("nouveau.py", ClasseGit.RENOMME, ancien_chemin="vieux.py")
        self.assertEqual(entree.ancien_chemin, "vieux.py")
        with self.assertRaises(ManifesteRefuse):
            e("nouveau.py", ClasseGit.RENOMME)
        with self.assertRaises(ManifesteRefuse):
            e("meme.py", ClasseGit.RENOMME, ancien_chemin="MEME.py")

    def test_ancien_interdit_hors_renomme(self):
        with self.assertRaises(ManifesteRefuse):
            e("a.py", ClasseGit.SUIVI_MODIFIE, ancien_chemin="b.py")


class TestManifeste(unittest.TestCase):
    def test_tri_et_resume(self):
        m = ManifesteGel([e("b.py"), e("a.py", ClasseGit.SUIVI_MODIFIE),
                          e("c.pyc", ClasseGit.IGNORE)])
        self.assertEqual([x.chemin for x in m.entrees],
                         ["a.py", "b.py", "c.pyc"])
        resume = m.resume()
        self.assertEqual(resume["entrees"], 3)
        self.assertEqual(resume["entrees_gel"], 2)
        self.assertEqual(resume["ignorees"], 1)
        self.assertEqual(resume["par_classe"]["suivi_propre"], 1)
        self.assertEqual(resume["par_classe"]["conflit"], 0)

    def test_doublons_refuses_casse_incluse(self):
        with self.assertRaises(ManifesteRefuse):
            ManifesteGel([e("a.py"), e("a.py", ClasseGit.SUIVI_MODIFIE)])
        with self.assertRaises(ManifesteRefuse):
            ManifesteGel([e("Module.py"), e("module.py")])

    def test_collision_ancien_chemin_refusee(self):
        with self.assertRaises(ManifesteRefuse):
            ManifesteGel([e("vieux.py"),
                          e("nouveau.py", ClasseGit.RENOMME,
                            ancien_chemin="VIEUX.py")])
        with self.assertRaises(ManifesteRefuse):
            ManifesteGel([
                e("n1.py", ClasseGit.RENOMME, ancien_chemin="vieux.py"),
                e("n2.py", ClasseGit.RENOMME, ancien_chemin="vieux.py")])

    def test_entree_non_entree_refusee(self):
        with self.assertRaises(ManifesteRefuse):
            ManifesteGel([{"chemin": "a.py"}])


class TestEmpreinte(unittest.TestCase):
    def test_deterministe_ordre_indifferent(self):
        entrees = [e("b.py"), e("a.py", ClasseGit.INDEXE),
                   e("c.py", ClasseGit.SUPPRIME)]
        self.assertEqual(ManifesteGel(entrees).empreinte(),
                         ManifesteGel(list(reversed(entrees))).empreinte())

    def test_ignore_hors_empreinte(self):
        base = [e("a.py")]
        avec_ignore = base + [e("__pycache__/a.pyc", ClasseGit.IGNORE)]
        autre_ignore = base + [e("dist/x.js", ClasseGit.IGNORE,
                                 contenu="autre")]
        self.assertEqual(ManifesteGel(base).empreinte(),
                         ManifesteGel(avec_ignore).empreinte())
        self.assertEqual(ManifesteGel(avec_ignore).empreinte(),
                         ManifesteGel(autre_ignore).empreinte())

    def test_tout_champ_de_gel_change_empreinte(self):
        reference = ManifesteGel([e("a.py")]).empreinte()
        variantes = [
            [e("a.py", contenu="autre contenu")],          # taille+hash
            [Entree("a.py", ClasseGit.SUIVI_PROPRE, 999, h("a.py"))],
            [e("a.py", ClasseGit.SUIVI_MODIFIE)],           # classe
            [e("b.py")],                                    # chemin
            [e("a.py"), e("z.py", ClasseGit.SUPPRIME)],     # suppression
            [e("a.py", ClasseGit.RENOMME, ancien_chemin="vieux.py")],
        ]
        for variante in variantes:
            with self.subTest(variante=variante):
                self.assertNotEqual(ManifesteGel(variante).empreinte(),
                                    reference)


class TestVerdict(unittest.TestCase):
    def test_pret(self):
        m = ManifesteGel([e("a.py"), e("b.py", ClasseGit.INDEXE),
                          e("__pycache__/a.pyc", ClasseGit.IGNORE)])
        verdict = m.verdict()
        self.assertEqual(verdict.statut, "pret")
        self.assertEqual(verdict.motifs, ())

    def test_reserve_nouveau_non_suivi(self):
        m = ManifesteGel([e("a.py"),
                          e("nouveau.py", ClasseGit.NOUVEAU_NON_SUIVI)])
        verdict = m.verdict()
        self.assertEqual(verdict.statut, "pret_avec_reserves")
        self.assertIn("nouveau.py", verdict.motifs[0])

    def test_reserve_ignore_a_verifier(self):
        m = ManifesteGel([e("a.py"), e("notes.md", ClasseGit.IGNORE)])
        verdict = m.verdict()
        self.assertEqual(verdict.statut, "pret_avec_reserves")
        self.assertEqual(verdict.ignores[0].verdict, "a_verifier")

    def test_ignore_benin_sans_reserve(self):
        for chemin in ["__pycache__/a.pyc", "node_modules/x/index.js",
                       "dist/bundle.js", "journal.log", ".DS_Store",
                       ".pytest_cache/v/cache"]:
            with self.subTest(chemin=chemin):
                self.assertEqual(juger_ignore(chemin).verdict, "benin")

    def test_bloque_conflit_vide_que_des_ignores(self):
        conflit = ManifesteGel([e("a.py", ClasseGit.CONFLIT)])
        self.assertEqual(conflit.verdict().statut, "bloque")
        self.assertEqual(ManifesteGel([]).verdict().statut, "bloque")
        que_ignores = ManifesteGel([e("dist/x.js", ClasseGit.IGNORE)])
        self.assertEqual(que_ignores.verdict().statut, "bloque")

    def test_bloque_prime_sur_reserves_mais_les_liste(self):
        m = ManifesteGel([e("a.py", ClasseGit.CONFLIT),
                          e("nouveau.py", ClasseGit.NOUVEAU_NON_SUIVI)])
        verdict = m.verdict()
        self.assertEqual(verdict.statut, "bloque")
        self.assertEqual(len(verdict.motifs), 2)


class TestComparaison(unittest.TestCase):
    def test_identique(self):
        entrees = [e("a.py"), e("dist/x.js", ClasseGit.IGNORE)]
        ecart = comparer(ManifesteGel(entrees), ManifesteGel(entrees))
        self.assertEqual(ecart.statut, "identique")
        self.assertEqual(ecart.inchanges, ("a.py",))
        self.assertEqual(ecart.empreinte_avant, ecart.empreinte_apres)

    def test_ajoutes_retires_modifies(self):
        avant = ManifesteGel([e("a.py"), e("b.py"), e("c.py")])
        apres = ManifesteGel([
            e("a.py"),
            e("b.py", ClasseGit.SUIVI_MODIFIE, contenu="b v2 plus long"),
            e("d.py")])
        ecart = comparer(avant, apres)
        self.assertEqual(ecart.statut, "different")
        self.assertEqual(ecart.ajoutes, ("d.py",))
        self.assertEqual(ecart.retires, ("c.py",))
        self.assertEqual(ecart.inchanges, ("a.py",))
        self.assertEqual(len(ecart.modifies), 1)
        self.assertEqual(ecart.modifies[0].chemin, "b.py")
        self.assertEqual(set(ecart.modifies[0].champs),
                         {"classe", "taille", "sha256"})

    def test_changement_de_classe_seul(self):
        avant = ManifesteGel([e("a.py", ClasseGit.SUIVI_MODIFIE)])
        apres = ManifesteGel([e("a.py", ClasseGit.INDEXE)])
        ecart = comparer(avant, apres)
        self.assertEqual(ecart.modifies[0].champs, ("classe",))
        self.assertNotEqual(ecart.empreinte_avant, ecart.empreinte_apres)

    def test_gel_identique_ignores_differents(self):
        avant = ManifesteGel([e("a.py"),
                              e("__pycache__/a.pyc", ClasseGit.IGNORE)])
        apres = ManifesteGel([e("a.py"),
                              e("__pycache__/a.pyc", ClasseGit.IGNORE,
                                contenu="pyc v2"),
                              e("dist/x.js", ClasseGit.IGNORE)])
        ecart = comparer(avant, apres)
        self.assertEqual(ecart.statut, "gel_identique_ignores_differents")
        self.assertEqual(ecart.empreinte_avant, ecart.empreinte_apres)
        self.assertEqual(ecart.ignores_ajoutes, ("dist/x.js",))
        self.assertEqual([c.chemin for c in ecart.ignores_modifies],
                         ["__pycache__/a.pyc"])

    def test_bascule_gel_ignore_comptee_des_deux_cotes(self):
        avant = ManifesteGel([e("a.py"), e("notes.md",
                                           ClasseGit.NOUVEAU_NON_SUIVI)])
        apres = ManifesteGel([e("a.py"), e("notes.md", ClasseGit.IGNORE)])
        ecart = comparer(avant, apres)
        self.assertEqual(ecart.statut, "different")
        self.assertEqual(ecart.retires, ("notes.md",))
        self.assertEqual(ecart.ignores_ajoutes, ("notes.md",))

    def test_renommage_probable_unique(self):
        avant = ManifesteGel([e("vieux.py", contenu="même contenu"),
                              e("a.py")])
        apres = ManifesteGel([e("nouveau.py", contenu="même contenu"),
                              e("a.py")])
        ecart = comparer(avant, apres)
        self.assertEqual(ecart.renommages_probables,
                         (("vieux.py", "nouveau.py"),))

    def test_renommage_ambigu_non_devine(self):
        avant = ManifesteGel([e("v1.py", contenu="copie"),
                              e("v2.py", contenu="copie")])
        apres = ManifesteGel([e("n1.py", contenu="copie")])
        self.assertEqual(comparer(avant, apres).renommages_probables, ())

    def test_types_refuses(self):
        with self.assertRaises(ManifesteRefuse):
            comparer(ManifesteGel([]), {"entrees": []})


class TestSerialisation(unittest.TestCase):
    def setUp(self):
        self.manifeste = ManifesteGel([
            e("a.py"), e("nouveau.py", ClasseGit.RENOMME,
                         ancien_chemin="vieux.py"),
            e("supprime.py", ClasseGit.SUPPRIME),
            e("dist/x.js", ClasseGit.IGNORE)])

    def test_aller_retour(self):
        relu = ManifesteGel.from_dict(copy.deepcopy(self.manifeste.to_dict()))
        self.assertEqual(relu.empreinte(), self.manifeste.empreinte())
        self.assertEqual(relu.entrees, self.manifeste.entrees)

    def test_empreinte_alteree_refusee(self):
        data = self.manifeste.to_dict()
        data["entrees"][0]["taille"] += 1
        with self.assertRaises(ManifesteRefuse):
            ManifesteGel.from_dict(data)

    def test_schema_strict(self):
        for mutation in [
                lambda d: d.update(version=2),
                lambda d: d.update(version=True),
                lambda d: d.update(version=1.0),
                lambda d: d.update(surprise=1),
                lambda d: d.update(entrees={}),
                lambda d: d["entrees"].append({"chemin": "x.py"}),
                lambda d: d["entrees"][0].update(surprise=1),
                lambda d: d["entrees"][0].update(chemin="/absolu.py"),
                lambda d: d["entrees"][0].update(chemin=".env"),
        ]:
            data = copy.deepcopy(self.manifeste.to_dict())
            mutation(data)
            with self.subTest(data=data):
                with self.assertRaises(ManifesteRefuse):
                    ManifesteGel.from_dict(data)

    def test_sans_empreinte_accepte(self):
        data = self.manifeste.to_dict()
        del data["empreinte"]
        self.assertEqual(ManifesteGel.from_dict(data).empreinte(),
                         self.manifeste.empreinte())


if __name__ == "__main__":
    unittest.main()
