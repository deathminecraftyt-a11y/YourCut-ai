"""Tests du simulateur partition sauvegarde — fixtures en mémoire seulement.

Aucun fichier réel lu, aucun secret, aucun scan : hashes fabriqués.
Lancer : python3 -m pytest yourcut/catalogue/sauvegarde_partition_sim/ -q
(ou unittest discover sur ce dossier).
"""

from __future__ import annotations

import dataclasses
import hashlib
import unittest

from .partition_sim import (
    EntreeFixture,
    EntreeRestauree,
    Motif,
    RefusPartition,
    RegleClasse,
    absents_attendus,
    ajouter_evenement,
    construire_metadonnees_v1,
    hash_projection,
    journal_vide,
    partitionner,
    projection,
    regles_par_defaut,
    valider_regles,
    verifier_deux_temps,
    verifier_metadonnees_v1,
    verifier_projection,
)


def h(nom: str) -> str:
    return hashlib.sha256(nom.encode()).hexdigest()


def e(chemin, statut="??", octets=10, mode="100644", type_="fichier", origine=None):
    sha = None if ("D" in statut or type_ == "dossier_vide") else h(chemin)
    if sha is None:
        octets = 0
    return EntreeFixture(chemin=chemin, statut=statut, octets=octets,
                         sha256=sha, mode_git=mode, type_entree=type_,
                         chemin_origine=origine)


def fixture_complete():
    """Un chemin par grande classe, porcelain + ignorés à verdict."""
    return [
        e("LICENSE", " M"),
        e("LICENSES/Apache-2.0.txt"),
        e(".github/workflows/ci.yml", " M"),
        e("craft/filmcraft/src/lib.rs", " M"),
        e("craft/effectcraft/src/lib.rs"),
        e("craft/soundcraft/src/lib.rs"),
        e("yourcut/engines/mlt.py"),
        e("yourcut/web/icons/app.png", " M"),  # asset produit, pas capture
        e("yourcut/mcp/serveur.py"),
        e("yourcut/catalogue/agent_001/module.py"),
        e("yourcut/qa/runner.py"),             # L7, rattrapé par la borne
        e("docs/catalogue/plan.md"),
        e("docs/catalogue/capture.PNG"),       # EXCLU par type, casse incluse
        e("docs/captures-linux/ecran.png"),    # EXCLU-PRIVÉ
        e("docs/mcp-quantum-yourcut-staged.patch"),  # EXCLU-PRIVÉ
        e("docs/connexion/guide.md"),          # L10
        e("scripts/stage-linux-tarball.sh", mode="100755"),  # L11
        e("assets/logo/yourcut.ico"),
        e("yourcut/catalogue/ancien.py", " D"),  # supprimé, lot, hors projection
        e("yourcut/catalogue/nouveau.py", "R ",
          origine="yourcut/catalogue/vieux.py"),
        e("target/debug/binaire", "!!"),
        e("yourcut/catalogue/__pycache__/module.cpython-312.pyc", "!!"),
        e("models/poids.bin", "!!"),
        e(".cache/sauvegarde-catalogue.tar.gz", "!!"),
        e(".venv/lib/python.py", "!!"),
    ]


def fixture_valide():
    return fixture_complete()


class TestPartitionExhaustive(unittest.TestCase):
    def test_chaque_chemin_exactement_une_fois_reliquat_zero(self):
        entrees = fixture_valide()
        res = partitionner(entrees)
        preuve = res.preuve
        self.assertEqual(preuve["reliquat"], 0)
        self.assertTrue(preuve["exactement_une_fois"])
        self.assertEqual(preuve["somme_classes"], len(entrees))
        self.assertEqual(res.classe_de("docs/catalogue/capture.PNG").classe,
                         "EXCLU_PRIVE")
        self.assertEqual(res.classe_de("yourcut/web/icons/app.png").classe,
                         "L5_web")
        self.assertEqual(res.classe_de("yourcut/qa/runner.py").classe,
                         "L7_divers_yourcut")
        self.assertEqual(res.classe_de("target/debug/binaire").verdict,
                         "regenerable")
        self.assertEqual(res.classe_de("models/poids.bin").verdict, "tar_exclus")

    def test_regles_par_defaut_disjointes(self):
        valider_regles(regles_par_defaut())  # ne lève pas

    def test_reliquat_refuse_nomme(self):
        # Un fichier racine hors règles (ex. futur .gitignore modifié) :
        entrees = fixture_valide() + [e("racine-inconnue.txt")]
        with self.assertRaises(RefusPartition) as ctx:
            partitionner(entrees)
        self.assertEqual(ctx.exception.code, "RELIQUAT_NON_NUL")
        self.assertEqual(ctx.exception.chemins, ("racine-inconnue.txt",))
        self.assertEqual(ctx.exception.details["reliquat"], 1)

    def test_ignore_sans_verdict_est_reliquat_nomme(self):
        entrees = fixture_valide() + [e("home-fresh/profil.json", "!!")]
        with self.assertRaises(RefusPartition) as ctx:
            partitionner(entrees)
        self.assertEqual(ctx.exception.code, "RELIQUAT_NON_NUL")
        self.assertEqual(ctx.exception.details["ignores_sans_verdict"],
                         ["home-fresh/profil.json"])

    def test_ignore_ne_tombe_jamais_en_lot(self):
        # Ignoré sous yourcut/catalogue mais hors classes à verdict.
        with self.assertRaises(RefusPartition) as ctx:
            partitionner([e("yourcut/catalogue/secret-local.json", "!!")])
        self.assertEqual(ctx.exception.code, "RELIQUAT_NON_NUL")

    def test_comptes_annonces_divergents_refuses(self):
        with self.assertRaises(RefusPartition) as ctx:
            partitionner(fixture_valide(), comptes_annonces={"L5_web": 99})
        self.assertEqual(ctx.exception.code, "COMPTES_ANNONCES_DIVERGENTS")


class TestClassesRecouvrantes(unittest.TestCase):
    def test_recouvrement_structurel_refuse(self):
        regles = regles_par_defaut() + (
            RegleClasse(nom="L7bis_attrape_tout", destination="LOT",
                        motifs=(Motif(prefixe="yourcut/"),)),)
        with self.assertRaises(RefusPartition) as ctx:
            partitionner(fixture_valide(), regles)
        self.assertEqual(ctx.exception.code, "CLASSES_RECOUVRANTES")

    def test_recouvrement_par_chemin_refuse(self):
        # Motifs à composant : hors analyse structurelle, rattrapés par chemin.
        regles = (
            RegleClasse(nom="A", destination="LOT",
                        motifs=(Motif(composant="catalogue"),)),
            RegleClasse(nom="B", destination="LOT",
                        motifs=(Motif(prefixe="yourcut/"),)),
        )
        with self.assertRaises(RefusPartition) as ctx:
            partitionner([e("yourcut/catalogue/x.py")], regles)
        self.assertEqual(ctx.exception.code, "CLASSES_RECOUVRANTES")
        self.assertEqual(ctx.exception.details["classes"], ["A", "B"])

    def test_classe_ignoree_sans_verdict_refusee(self):
        regles = (RegleClasse(nom="IGN_x", destination="IGNORE",
                              motifs=(Motif(prefixe="x/"),)),)
        with self.assertRaises(RefusPartition) as ctx:
            valider_regles(regles)
        self.assertEqual(ctx.exception.code, "CLASSE_IGNOREE_SANS_VERDICT")

    def test_regenerable_sans_commande_refuse(self):
        regles = (RegleClasse(nom="IGN_x", destination="IGNORE",
                              motifs=(Motif(prefixe="x/"),),
                              verdict="regenerable", justification="cache"),)
        with self.assertRaises(RefusPartition) as ctx:
            valider_regles(regles)
        self.assertEqual(ctx.exception.code, "CLASSE_IGNOREE_SANS_VERDICT")

    def test_abandon_sans_signature_refuse(self):
        regles = regles_par_defaut() + (
            RegleClasse(nom="ABANDON", destination="ABANDON",
                        motifs=(Motif(exact="vieux.txt"),)),)
        with self.assertRaises(RefusPartition) as ctx:
            valider_regles(regles)
        self.assertEqual(ctx.exception.code, "ABANDON_SANS_SIGNATURE")

    def test_abandon_signe_classe_et_absent(self):
        regles = regles_par_defaut() + (
            RegleClasse(nom="ABANDON", destination="ABANDON",
                        motifs=(Motif(exact="vieux.txt"),),
                        decision="decision-nlox-fixture-1"),)
        entrees = [e("vieux.txt"), e("LICENSE", " M")]
        res = partitionner(entrees, regles)
        self.assertEqual(res.classe_de("vieux.txt").destination, "ABANDON")
        self.assertIn("vieux.txt", absents_attendus(entrees, res))
        self.assertNotIn("vieux.txt",
                         [c for c, _, _ in projection(entrees, res)])


class TestDepotsImbriquesEtEntrees(unittest.TestCase):
    def test_git_imbrique_detecte(self):
        for chemin in ("sous-projet/.git/config", "sous-projet/.git"):
            with self.subTest(chemin=chemin):
                with self.assertRaises(RefusPartition) as ctx:
                    partitionner([e(chemin)])
                self.assertEqual(ctx.exception.code, "DEPOT_GIT_IMBRIQUE")

    def test_gitlink_sous_module_detecte(self):
        with self.assertRaises(RefusPartition) as ctx:
            partitionner([e("vendor/lib", mode="160000")])
        self.assertEqual(ctx.exception.code, "DEPOT_GIT_IMBRIQUE")

    def test_doublon_refuse(self):
        with self.assertRaises(RefusPartition) as ctx:
            partitionner([e("LICENSE"), e("LICENSE", " M")])
        self.assertEqual(ctx.exception.code, "DOUBLON_CHEMIN")

    def test_chemins_dangereux_refuses(self):
        for chemin in ("../hors.txt", "/absolu.txt", "a//b.txt", "a/./b.txt"):
            with self.subTest(chemin=chemin):
                with self.assertRaises(RefusPartition) as ctx:
                    partitionner([e(chemin)])
                self.assertEqual(ctx.exception.code, "ENTREES_INVALIDES")

    def test_hash_mal_forme_refuse(self):
        mauvaise = dataclasses.replace(e("LICENSE"), sha256="XYZ")
        with self.assertRaises(RefusPartition) as ctx:
            partitionner([mauvaise])
        self.assertEqual(ctx.exception.code, "ENTREES_INVALIDES")

    def test_typechange_refuse(self):
        with self.assertRaises(RefusPartition) as ctx:
            partitionner([e("yourcut/catalogue/x.py", " T")])
        self.assertEqual(ctx.exception.code, "TYPECHANGE_MANUEL")

    def test_nom_sensible_en_lot_refuse_par_nom_seul(self):
        with self.assertRaises(RefusPartition) as ctx:
            partitionner([e("yourcut/catalogue/prod.env")])
        self.assertEqual(ctx.exception.code, "NOM_SENSIBLE_EN_LOT")
        # .env.example documenté : classé normalement.
        res = partitionner([e("yourcut/catalogue/.env.example")])
        self.assertEqual(res.total, 1)

    def test_dossier_vide_en_lot_refuse(self):
        with self.assertRaises(RefusPartition) as ctx:
            partitionner([e("yourcut/core/vide", type_="dossier_vide",
                            mode="040000")])
        self.assertEqual(ctx.exception.code, "DOSSIER_VIDE_EN_LOT")

    def test_supprime_hors_lot_refuse(self):
        with self.assertRaises(RefusPartition) as ctx:
            partitionner([e("docs/capture.png", " D")])
        self.assertEqual(ctx.exception.code, "SUPPRIME_HORS_LOT")


class TestManifesteDeuxTemps(unittest.TestCase):
    def _v1(self, decisions=None):
        entrees = fixture_valide()
        regles = regles_par_defaut()
        part = partitionner(entrees, regles)
        v1 = construire_metadonnees_v1(
            entrees, part, regles,
            decisions if decisions is not None else {"route": "R1"},
            "2026-12-21T16:00:00+01:00")
        return entrees, part, v1

    def test_v1_figee_sans_journal_hash_externe(self):
        _, part, v1 = self._v1()
        self.assertNotIn("journal", v1.contenu)
        self.assertNotIn("sha256_v1", v1.contenu)
        self.assertEqual(v1.contenu["reliquat"], 0)
        self.assertEqual(v1.contenu["total"], part.total)
        preuve = verifier_metadonnees_v1(v1, sha256_v1_attendu=v1.sha256_v1)
        self.assertEqual(preuve["lignes"], part.total)

    def test_route_non_decidee_refusee(self):
        with self.assertRaises(RefusPartition) as ctx:
            self._v1(decisions={})
        self.assertEqual(ctx.exception.code, "DECISION_ROUTE_MANQUANTE")

    def test_r2_sans_accord_publication_refusee(self):
        with self.assertRaises(RefusPartition) as ctx:
            self._v1(decisions={"route": "R2"})
        self.assertEqual(ctx.exception.code, "DECISION_ROUTE_MANQUANTE")

    def test_v1_alteree_detectee(self):
        _, _, v1 = self._v1()
        alteree = dataclasses.replace(
            v1, contenu={**v1.contenu, "total": v1.contenu["total"] + 1})
        with self.assertRaises(RefusPartition) as ctx:
            verifier_metadonnees_v1(alteree, sha256_v1_attendu=v1.sha256_v1)
        self.assertEqual(ctx.exception.code, "MANIFESTE_DIVERGENT")

    def test_v1_avec_journal_refusee(self):
        _, _, v1 = self._v1()
        polluee = dataclasses.replace(
            v1, contenu={**v1.contenu, "journal": []})
        with self.assertRaises(RefusPartition) as ctx:
            verifier_metadonnees_v1(polluee)
        self.assertEqual(ctx.exception.code, "MANIFESTE_DEUX_TEMPS_VIOLE")

    def test_journal_chaine_lie_au_manifeste(self):
        _, _, v1 = self._v1()
        journal = journal_vide(v1)
        journal = ajouter_evenement(journal, "gel", "2026-12-21T16:00:00+01:00")
        journal = ajouter_evenement(
            journal, "commit_lot", "2026-12-21T16:10:00+01:00",
            {"lot": "L1_licences_racine", "arbre_sha256": h("arbre-l1")})
        journal = ajouter_evenement(
            journal, "bundle", "2026-12-21T16:20:00+01:00",
            {"sha256": h("bundle-fixture")})
        preuve = verifier_deux_temps(v1, journal, v1.sha256_v1)
        self.assertEqual(preuve["journal"]["evenements"], 3)

    def test_journal_evenement_altere_detecte(self):
        _, _, v1 = self._v1()
        journal = ajouter_evenement(journal_vide(v1), "gel",
                                    "2026-12-21T16:00:00+01:00")
        ev = dataclasses.replace(journal.evenements[0],
                                 details={"injecte": True})
        journal_altere = dataclasses.replace(journal, evenements=(ev,))
        with self.assertRaises(RefusPartition) as ctx:
            verifier_deux_temps(v1, journal_altere)
        self.assertEqual(ctx.exception.code, "JOURNAL_DIVERGENT")

    def test_journal_autre_manifeste_refuse(self):
        _, _, v1 = self._v1()
        autre = dataclasses.replace(journal_vide(v1),
                                    manifeste_sha256=h("autre"))
        with self.assertRaises(RefusPartition) as ctx:
            verifier_deux_temps(v1, autre)
        self.assertEqual(ctx.exception.code, "MANIFESTE_DEUX_TEMPS_VIOLE")

    def test_journal_artefact_sans_hash_refuse(self):
        _, _, v1 = self._v1()
        with self.assertRaises(RefusPartition) as ctx:
            ajouter_evenement(journal_vide(v1), "upload",
                              "2026-12-21T16:30:00+01:00", {})
        self.assertEqual(ctx.exception.code, "JOURNAL_INVALIDE")

    def test_journal_horodatage_non_monotone_refuse(self):
        _, _, v1 = self._v1()
        journal = ajouter_evenement(journal_vide(v1), "gel",
                                    "2026-12-21T16:00:00+01:00")
        with self.assertRaises(RefusPartition) as ctx:
            ajouter_evenement(journal, "scan", "2026-12-21T15:00:00+01:00")
        self.assertEqual(ctx.exception.code, "JOURNAL_DIVERGENT")


class TestProjection(unittest.TestCase):
    def _proj(self):
        entrees = fixture_valide()
        part = partitionner(entrees)
        return entrees, part, projection(entrees, part)

    def test_projection_contenu(self):
        entrees, part, proj = self._proj()
        chemins = [c for c, _, _ in proj]
        self.assertIn("docs/captures-linux/ecran.png", chemins)   # EXCLU
        self.assertIn("models/poids.bin", chemins)               # ignoré tar
        self.assertNotIn("target/debug/binaire", chemins)        # régénérable
        self.assertNotIn("yourcut/catalogue/ancien.py", chemins)  # supprimé
        absents = absents_attendus(entrees, part)
        self.assertIn("yourcut/catalogue/ancien.py", absents)
        self.assertIn("yourcut/catalogue/vieux.py", absents)     # origine R
        self.assertIn("target/debug/binaire", absents)

    def test_restauration_conforme(self):
        entrees, part, proj = self._proj()
        restaurees = [EntreeRestauree(c, s, m) for c, s, m in proj]
        preuve = verifier_projection(proj, restaurees,
                                     absents_attendus(entrees, part))
        self.assertEqual(preuve["chemins"], len(proj))
        self.assertEqual(preuve["projection_sha256"], hash_projection(proj))

    def test_restauration_manquante_en_trop_divergente(self):
        entrees, part, proj = self._proj()
        restaurees = [EntreeRestauree(c, s, m) for c, s, m in proj[1:]]
        restaurees.append(EntreeRestauree("intrus.txt", h("intrus"), "100644"))
        c0, _, m0 = proj[1]
        restaurees[0] = EntreeRestauree(c0, h("autre-contenu"), m0)
        with self.assertRaises(RefusPartition) as ctx:
            verifier_projection(proj, restaurees,
                                absents_attendus(entrees, part))
        self.assertEqual(ctx.exception.code, "PROJECTION_DIVERGENTE")
        self.assertEqual(ctx.exception.details["manquants"], [proj[0][0]])
        self.assertEqual(ctx.exception.details["en_trop"], ["intrus.txt"])
        self.assertEqual(ctx.exception.details["divergents"], [c0])

    def test_mode_divergent_detecte(self):
        _, _, proj = self._proj()
        restaurees = [EntreeRestauree(c, s, m) for c, s, m in proj]
        c, s, _ = proj[0]
        restaurees[0] = EntreeRestauree(c, s, "100755")
        with self.assertRaises(RefusPartition) as ctx:
            verifier_projection(proj, restaurees)
        self.assertEqual(ctx.exception.details["divergents"], [c])

    def test_abandon_present_dans_restauration_refuse(self):
        entrees, part, proj = self._proj()
        restaurees = [EntreeRestauree(c, s, m) for c, s, m in proj]
        restaurees.append(EntreeRestauree("target/debug/binaire",
                                         h("target/debug/binaire"), "100644"))
        with self.assertRaises(RefusPartition) as ctx:
            verifier_projection(proj, restaurees,
                                absents_attendus(entrees, part))
        self.assertEqual(ctx.exception.details["absents_presents"],
                         ["target/debug/binaire"])


class TestDurcissementCritique(unittest.TestCase):
    def test_perimetre_vide_refuse(self):
        with self.assertRaises(RefusPartition) as ctx:
            partitionner([])
        self.assertEqual(ctx.exception.code, "PERIMETRE_VIDE")

    def test_motif_attrape_tout_refuse(self):
        regles = (RegleClasse(nom="TOUT", destination="LOT",
                              motifs=(Motif(),)),)
        with self.assertRaises(RefusPartition) as ctx:
            partitionner([e("x.txt")], regles)
        self.assertEqual(ctx.exception.code, "REGLE_INVALIDE")

    def test_pycache_dans_target_classe_target_pas_recouvrement(self):
        res = partitionner([e("target/__pycache__/x.pyc", "!!")])
        self.assertEqual(res.classe_de("target/__pycache__/x.pyc").classe,
                         "IGN_target")

    def test_push_en_route_r1_refuse(self):
        entrees = fixture_valide()
        regles = regles_par_defaut()
        v1 = construire_metadonnees_v1(
            entrees, partitionner(entrees, regles), regles,
            {"route": "R1"}, "2026-12-21T16:00:00+01:00")
        journal = ajouter_evenement(journal_vide(v1), "push",
                                    "2026-12-21T17:00:00+01:00")
        with self.assertRaises(RefusPartition) as ctx:
            verifier_deux_temps(v1, journal)
        self.assertEqual(ctx.exception.code, "ROUTE_VIOLEE")

    def test_journal_horodatage_illisible_refuse_nomme(self):
        entrees = fixture_valide()
        regles = regles_par_defaut()
        v1 = construire_metadonnees_v1(
            entrees, partitionner(entrees, regles), regles,
            {"route": "R1"}, "2026-12-21T16:00:00+01:00")
        with self.assertRaises(RefusPartition) as ctx:
            ajouter_evenement(journal_vide(v1), "gel", "pas-une-date")
        self.assertEqual(ctx.exception.code, "JOURNAL_INVALIDE")

    def test_partition_incoherente_avec_entrees_refusee(self):
        entrees = fixture_valide()
        part = partitionner(entrees)
        with self.assertRaises(RefusPartition) as ctx:
            projection(entrees[:-1], part)
        self.assertEqual(ctx.exception.code, "MANIFESTE_DIVERGENT")


if __name__ == "__main__":
    unittest.main()
