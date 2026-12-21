"""Tests du prototype pur « contrat détection doublons médias IA ».

Fixtures mémoire seulement : aucun fichier, aucun réseau, aucune
suppression. Lancement depuis la racine du dépôt :
``python3 -m unittest yourcut.catalogue.media_dedupe_sim.test_media_dedupe_sim -v``
"""
from __future__ import annotations

import contextlib
import io
import json
import unittest

from yourcut.catalogue.media_dedupe_sim.sim import (
    BornesDedupe, MediaDeclare, RegistreDedupe, main,
)

SHA_A, SHA_B, SHA_C, SHA_D = "a" * 64, "b" * 64, "c" * 64, "d" * 64


def media(asset_id, kind="video", sha=SHA_A, taille=1000,
          algo=None, phash=None, etat="actif"):
    return MediaDeclare(asset_id, kind, sha, taille, algo, phash, etat)


def registre(*medias, bornes=None):
    reg = RegistreDedupe(bornes)
    for m in medias:
        reg.enregistrer(m)
    return reg


class TestExact(unittest.TestCase):
    def test_paire_exacte_groupee_singleton_exclu(self):
        reg = registre(media("asset_clip_un"), media("asset_clip_deux"),
                       media("asset_clip_trois", sha=SHA_B))
        r = reg.analyser({"mode": "exact"})
        self.assertEqual((r.statut, r.code),
                         ("rapport", "rapport_lecture_seule"))
        self.assertEqual(len(r.groupes), 1)
        g = r.groupes[0]
        self.assertEqual(g.type, "exact")
        self.assertEqual(g.membres, ("asset_clip_deux", "asset_clip_un"))
        self.assertEqual(g.sha256, SHA_A)
        self.assertEqual(g.confiance, "exact_declare_non_verifie")
        self.assertEqual(r.medias_examines, 3)

    def test_aucune_suppression_ni_membre_designe(self):
        reg = registre(media("asset_clip_un"), media("asset_clip_deux"))
        d = reg.analyser({"mode": "exact"}).to_dict()
        self.assertIs(d["suppression_automatique"], False)
        g = d["groupes"][0]
        self.assertIs(g["suppression_automatique"], False)
        self.assertIsNone(g["membre_designe_suppression"])
        self.assertEqual(g["action"], "aucune_lecture_seule")
        self.assertEqual(g["recommandation"], "revue_humaine_uniquement")
        serialise = json.dumps(d)
        for interdit in ("chemin", '"path"', "filename"):
            self.assertNotIn(interdit, serialise)

    def test_meme_hash_kinds_differents_anomalie_groupe_exclu(self):
        reg = registre(media("asset_clip_un"), media("asset_clip_deux"),
                       media("asset_voix_un", kind="audio"))
        r = reg.analyser({"mode": "exact"})
        self.assertEqual(r.groupes, ())
        self.assertEqual(r.anomalies,
                         (f"hash_partage_kinds_differents:{SHA_A[:12]}",))

    def test_taille_incoherente_meme_hash_exclu(self):
        reg = registre(media("asset_clip_un", taille=1000),
                       media("asset_clip_deux", taille=999))
        r = reg.analyser({"mode": "exact"})
        self.assertEqual(r.groupes, ())
        self.assertEqual(
            r.anomalies,
            (f"taille_incoherente_meme_hash:video:{SHA_A[:12]}",))

    def test_revoque_exclu_et_compte(self):
        reg = registre(media("asset_clip_un"),
                       media("asset_clip_deux", etat="revoque"))
        r = reg.analyser({"mode": "exact"})
        self.assertEqual(r.groupes, ())
        self.assertEqual(r.medias_examines, 1)
        self.assertEqual(r.medias_exclus_revoques, 1)

    def test_filtre_kind(self):
        reg = registre(media("asset_clip_un"), media("asset_clip_deux"),
                       media("asset_voix_un", kind="audio", sha=SHA_B),
                       media("asset_voix_deux", kind="audio", sha=SHA_B))
        r = reg.analyser({"mode": "exact", "kind": "audio"})
        self.assertEqual([g.kind for g in r.groupes], ["audio"])
        self.assertEqual(r.medias_examines, 2)


class TestPerceptuel(unittest.TestCase):
    def test_proche_sous_seuil_distance_max(self):
        reg = registre(
            media("asset_clip_un", algo="phash64",
                  phash="0000000000000000"),
            media("asset_clip_deux", sha=SHA_B, algo="phash64",
                  phash="0000000000000007"),
            media("asset_clip_trois", sha=SHA_C, algo="phash64",
                  phash="ffffffffffffffff"))
        r = reg.analyser({"mode": "perceptuel", "seuil_hamming": 4})
        self.assertEqual(len(r.groupes), 1)
        g = r.groupes[0]
        self.assertEqual(g.type, "perceptuel")
        self.assertEqual(g.distance_max, 3)
        self.assertIsNone(g.sha256)
        self.assertEqual(g.confiance, "perceptuel_declare_non_verifie")

    def test_au_dela_du_seuil_aucun_groupe(self):
        reg = registre(
            media("asset_clip_un", algo="phash64",
                  phash="0000000000000000"),
            media("asset_clip_deux", sha=SHA_B, algo="phash64",
                  phash="000000000000001f"))  # distance 5
        r = reg.analyser({"mode": "perceptuel", "seuil_hamming": 4})
        self.assertEqual(r.groupes, ())

    def test_pas_enchainement_liaison_complete(self):
        # A-B = 4, B-C = 4, A-C = 8 : seuil 4 ne doit pas fusionner
        # les trois par transitivité.
        # Ids triés aaa < bbb < ccc : graine aaa, bbb rejoint
        # (distance 4), ccc rejeté (distance 8 à aaa malgré 4 à bbb).
        reg = registre(
            media("asset_aaa", algo="phash64",
                  phash="0000000000000000"),
            media("asset_bbb", sha=SHA_B, algo="phash64",
                  phash="000000000000000f"),
            media("asset_ccc", sha=SHA_C, algo="phash64",
                  phash="00000000000000ff"))
        r = reg.analyser({"mode": "perceptuel", "seuil_hamming": 4})
        self.assertEqual(len(r.groupes), 1)
        self.assertEqual(r.groupes[0].membres,
                         ("asset_aaa", "asset_bbb"))
        self.assertLessEqual(r.groupes[0].distance_max, 4)

    def test_algos_differents_jamais_compares(self):
        reg = registre(
            media("asset_clip_un", algo="phash64",
                  phash="0000000000000000"),
            media("asset_clip_deux", sha=SHA_B, algo="dhash64",
                  phash="0000000000000000"))
        r = reg.analyser({"mode": "perceptuel", "seuil_hamming": 16})
        self.assertEqual(r.groupes, ())

    def test_kinds_differents_jamais_groupes(self):
        reg = registre(
            media("asset_clip_un", algo="phash64",
                  phash="0000000000000000"),
            media("asset_voix_un", kind="audio", sha=SHA_B,
                  algo="phash64", phash="0000000000000000"))
        r = reg.analyser({"mode": "perceptuel", "seuil_hamming": 16})
        self.assertEqual(r.groupes, ())

    def test_sans_phash_compte_et_avertissement(self):
        reg = registre(media("asset_clip_un"), media("asset_clip_deux",
                                                      sha=SHA_B))
        r = reg.analyser({"mode": "perceptuel", "seuil_hamming": 4})
        self.assertEqual(r.groupes, ())
        self.assertEqual(r.medias_sans_phash, 2)
        self.assertIn("aucun_phash_declare", r.avertissements)

    def test_seuil_zero_phash_identique_reste_perceptuel(self):
        reg = registre(
            media("asset_clip_un", algo="phash64",
                  phash="0123456789abcdef"),
            media("asset_clip_deux", sha=SHA_B, algo="phash64",
                  phash="0123456789abcdef"))
        r = reg.analyser({"mode": "perceptuel", "seuil_hamming": 0})
        self.assertEqual(len(r.groupes), 1)
        self.assertEqual(r.groupes[0].type, "perceptuel")
        self.assertEqual(r.groupes[0].distance_max, 0)
        self.assertIsNone(r.groupes[0].sha256)


class TestCombineEtBornes(unittest.TestCase):
    def test_meme_ensemble_exact_perceptuel_pas_de_doublon_rapport(self):
        reg = registre(
            media("asset_clip_un", algo="phash64",
                  phash="0000000000000000"),
            media("asset_clip_deux", algo="phash64",
                  phash="0000000000000000"))
        r = reg.analyser({"mode": "exact_et_perceptuel",
                          "seuil_hamming": 4})
        self.assertEqual(len(r.groupes), 1)
        self.assertEqual(r.groupes[0].type, "exact")
        self.assertNotIn("groupe_perceptuel_inclut_doublons_exacts",
                         r.avertissements)

    def test_meme_ensemble_tronque_pas_de_doublon_rapport(self):
        # Déduplication sur ensembles complets, pas sur l'affichage
        # tronqué : 5 identiques, 2 membres listés, un seul groupe.
        reg = registre(*[media(f"asset_clip_{i:02d}", algo="phash64",
                                phash="0000000000000000")
                          for i in range(5)])
        r = reg.analyser({"mode": "exact_et_perceptuel",
                          "seuil_hamming": 4, "limite_par_groupe": 2})
        self.assertEqual(len(r.groupes), 1)
        self.assertEqual(r.groupes[0].type, "exact")
        self.assertEqual(r.groupes[0].taille_reelle, 5)
        self.assertTrue(r.groupes[0].tronque)

    def test_hash_partage_kinds_sans_groupe_anomalie_signalee(self):
        reg = registre(media("asset_clip_un"),
                       media("asset_voix_un", kind="audio"))
        r = reg.analyser({"mode": "exact"})
        self.assertEqual(r.groupes, ())
        self.assertEqual(r.anomalies,
                         (f"hash_partage_kinds_differents:{SHA_A[:12]}",))

    def test_surensemble_perceptuel_conserve_avec_avertissement(self):
        reg = registre(
            media("asset_clip_un", algo="phash64",
                  phash="0000000000000000"),
            media("asset_clip_deux", algo="phash64",
                  phash="0000000000000000"),
            media("asset_clip_trois", sha=SHA_B, algo="phash64",
                  phash="0000000000000003"))
        r = reg.analyser({"mode": "exact_et_perceptuel",
                          "seuil_hamming": 4})
        self.assertEqual(sorted(g.type for g in r.groupes),
                         ["exact", "perceptuel"])
        self.assertIn("groupe_perceptuel_inclut_doublons_exacts",
                      r.avertissements)

    def test_limite_groupes_troncature_signalee_ordre_deterministe(self):
        medias = []
        for i, sha in enumerate((SHA_A, SHA_B, SHA_C)):
            for suffixe in ("un", "deux", "trois")[:3 if i == 0 else 2]:
                medias.append(media(f"asset_g{i}_{suffixe}", sha=sha))
        r = registre(*medias).analyser(
            {"mode": "exact", "limite_groupes": 2})
        self.assertEqual(r.groupes_total, 3)
        self.assertTrue(r.tronque_groupes)
        self.assertEqual(len(r.groupes), 2)
        self.assertEqual(r.groupes[0].taille_reelle, 3)

    def test_limite_par_groupe_taille_reelle_conservee(self):
        reg = registre(*[media(f"asset_clip_{i:02d}") for i in range(5)])
        r = reg.analyser({"mode": "exact", "limite_par_groupe": 2})
        g = r.groupes[0]
        self.assertEqual(len(g.membres), 2)
        self.assertEqual(g.taille_reelle, 5)
        self.assertTrue(g.tronque)

    def test_trop_de_medias_perceptuel_refus_entier_exact_ok(self):
        bornes = BornesDedupe(max_medias=10, max_medias_perceptuel=2)
        reg = registre(
            *[media(f"asset_clip_{i}", sha=chr(97 + i) * 64,
                    algo="phash64", phash="0000000000000000")
              for i in range(3)], bornes=bornes)
        r = reg.analyser({"mode": "exact_et_perceptuel",
                          "seuil_hamming": 4})
        self.assertEqual((r.statut, r.code),
                         ("refuse", "trop_de_medias_perceptuel"))
        self.assertEqual(reg.analyser({"mode": "exact"}).statut, "rapport")

    def test_registre_vide_rapport_honnete(self):
        r = RegistreDedupe().analyser({"mode": "exact"})
        self.assertEqual((r.statut, r.groupes), ("rapport", ()))
        self.assertIn("registre_vide", r.avertissements)

    def test_analyse_sans_mutation_idempotente(self):
        reg = registre(media("asset_clip_un"), media("asset_clip_deux"))
        avant = reg.snapshot()
        r1 = reg.analyser({"mode": "exact"})
        r2 = reg.analyser({"mode": "exact"})
        self.assertEqual(r1.to_dict(), r2.to_dict())
        self.assertEqual(reg.snapshot(), avant)


class TestRefusDemande(unittest.TestCase):
    def setUp(self):
        self.reg = registre(media("asset_clip_un"),
                            media("asset_clip_deux"))

    def test_refus_fail_closed(self):
        cas = [
            (None, "entree_invalide"),
            ([{"mode": "exact"}], "entree_invalide"),
            ({1: "exact"}, "entree_invalide"),
            ({"mode": "exact", "supprimer": True},
             "suppression_interdite"),
            ({"mode": "exact", "fusionner": True},
             "suppression_interdite"),
            ({"mode": "exact", "suppression_automatique": False},
             "suppression_interdite"),
            ({"mode": "exact", "path": "/tmp/x"},
             "chemin_libre_interdit"),
            ({"mode": "exact", "sha256": SHA_A},
             "donnees_hote_interdites"),
            ({"mode": "exact", "medias": []}, "donnees_hote_interdites"),
            ({"mode": "exact", "inconnu": 1}, "champ_inconnu"),
            ({}, "champ_manquant"),
            ({"mode": "tout"}, "mode_invalide"),
            ({"mode": None}, "mode_invalide"),
            ({"mode": "perceptuel"}, "champ_manquant"),
            ({"mode": "exact", "seuil_hamming": 4}, "champ_superflu"),
            ({"mode": "perceptuel", "seuil_hamming": -1},
             "seuil_invalide"),
            ({"mode": "perceptuel", "seuil_hamming": True},
             "seuil_invalide"),
            ({"mode": "perceptuel", "seuil_hamming": 4.0},
             "seuil_invalide"),
            ({"mode": "perceptuel", "seuil_hamming": "4"},
             "seuil_invalide"),
            ({"mode": "perceptuel", "seuil_hamming": 17},
             "seuil_excessif"),
            ({"mode": "exact", "kind": "document"}, "kind_invalide"),
            ({"mode": "exact", "kind": None}, "kind_invalide"),
            ({"mode": "exact", "limite_groupes": 0}, "limite_invalide"),
            ({"mode": "exact", "limite_groupes": True},
             "limite_invalide"),
            ({"mode": "exact", "limite_groupes": 1001},
             "limite_excessive"),
            ({"mode": "exact", "limite_par_groupe": 201},
             "limite_excessive"),
        ]
        for demande, code in cas:
            with self.subTest(demande=demande):
                r = self.reg.analyser(demande)
                self.assertEqual((r.statut, r.code), ("refuse", code))
                self.assertEqual(r.groupes, ())
                self.assertIs(r.to_dict()["suppression_automatique"],
                              False)


class TestEnregistrementHote(unittest.TestCase):
    def test_declarations_invalides(self):
        invalides = [
            lambda: media("../asset_clip"),
            lambda: media("asset_clip_un", kind="document"),
            lambda: media("asset_clip_un", sha="A" * 64),
            lambda: media("asset_clip_un", sha="a" * 63),
            lambda: media("asset_clip_un", taille=0),
            lambda: media("asset_clip_un", taille=True),
            lambda: media("asset_clip_un", algo="phash64"),
            lambda: media("asset_clip_un", phash="0" * 16),
            lambda: media("asset_clip_un", algo="md5", phash="0" * 16),
            lambda: media("asset_clip_un", algo="phash64", phash="0" * 15),
            lambda: media("asset_clip_un", algo="phash64",
                          phash="A" * 16),
            lambda: media("asset_clip_un", etat="supprime"),
        ]
        for fabrique in invalides:
            with self.subTest(fabrique=fabrique):
                with self.assertRaises(ValueError):
                    fabrique()

    def test_reenregistrement_identique_idempotent_conflit_refuse(self):
        reg = registre(media("asset_clip_un"))
        self.assertFalse(reg.enregistrer(media("asset_clip_un")))
        with self.assertRaises(ValueError):
            reg.enregistrer(media("asset_clip_un", sha=SHA_B))

    def test_registre_plein_refuse_sans_ecrasement(self):
        reg = registre(media("asset_clip_un"),
                       bornes=BornesDedupe(max_medias=1,
                                           max_medias_perceptuel=1))
        with self.assertRaises(ValueError):
            reg.enregistrer(media("asset_clip_deux", sha=SHA_B))
        self.assertEqual(len(reg.snapshot()), 1)

    def test_bornes_invalides(self):
        for kwargs in ({"max_medias": 0}, {"max_medias": True},
                       {"max_medias": 50001},
                       {"limite_groupes_defaut": 1001},
                       {"max_medias": 10, "max_medias_perceptuel": 11}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    BornesDedupe(**kwargs)


class TestMain(unittest.TestCase):
    def test_main_preuve_rejouable(self):
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            self.assertEqual(main(), 0)
        texte = sortie.getvalue()
        self.assertIn('"rapport_lecture_seule"', texte)
        self.assertIn('"suppression_interdite"', texte)
        self.assertIn('"suppression_automatique": false', texte)


if __name__ == "__main__":
    unittest.main()
