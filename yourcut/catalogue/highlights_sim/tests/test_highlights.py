"""Tests du contrat sélection des meilleurs moments (logique pure)."""
from __future__ import annotations

import copy
import json
import unittest
from fractions import Fraction

from yourcut.catalogue.highlights_sim import HighlightsRefusal, select_highlights
from yourcut.catalogue.highlights_sim.fixtures import copie_exemple


def seg(sid, debut_ms, duree_ms, scores, **extra):
    base = {"segment_id": sid, "debut": {"ms": debut_ms},
            "duree": {"ms": duree_ms}, "scores": scores}
    base.update(extra)
    return base


def entree(segments, demande_extra=None, totale_ms=120_000):
    demande = {
        "duree_cible": {"ms": 30_000},
        "nombre_max_moments": 3,
        "duree_min_moment": {"ms": 5_000},
        "duree_max_moment": {"ms": 20_000},
        "ecart_minimal": {"ms": 2_000},
        "ordre_sortie": "chronologique",
    }
    if demande_extra:
        demande.update(demande_extra)
    return {"actif": {"asset_id": "asset-1",
                      "duree_totale": {"ms": totale_ms}},
            "segments": segments, "demande": demande}


def ids(resultat):
    return [m["segment_id"] for m in resultat["moments"]]


class TestSelection(unittest.TestCase):
    def assertRefus(self, code, entree_):
        with self.assertRaises(HighlightsRefusal) as ctx:
            select_highlights(entree_)
        self.assertEqual(ctx.exception.code, code)

    def test_exemple_short_30s(self):
        r = select_highlights(copie_exemple())
        self.assertEqual(r["statut"], "proposition")
        self.assertEqual(r["confiance"], "declare_non_verifie")
        # Densités : pic (850/12) > final (587,5/18) > intro (300/10)
        # > creux (50/12). 12+18=30 s exactes, intro/creux ne tiennent plus.
        self.assertEqual(ids(r), ["seg-pic", "seg-final"])
        self.assertTrue(r["cible_atteinte"])
        self.assertEqual(r["duree_totale_selectionnee"]["ms_exact"], 30_000)
        self.assertEqual(r["ecart_cible"]["ms_exact"], 0)
        self.assertEqual(r["ecartes"]["par_motif"]["depasse_duree_restante"], 2)
        self.assertEqual(r["ecartes"]["total"], 2)
        self.assertFalse(r["manifeste"]["rendu"])
        self.assertFalse(r["manifeste"]["timeline_modifiee"])
        self.assertFalse(r["manifeste"]["application_automatique"])
        self.assertFalse(r["manifeste"]["publication"])
        self.assertFalse(r["manifeste"]["suppression_automatique"])
        json.dumps(r)  # sortie JSON-sérialisable

    def test_score_pondere_exact_et_raisons(self):
        r = select_highlights(copie_exemple())
        pic = r["moments"][0]
        # (950+0+900+700)/4 = 637,5 — clarte absente comptée 0.
        self.assertEqual(pic["score_pondere"], {"num": 1275, "den": 2})
        self.assertEqual(pic["rang_densite"], 1)
        self.assertIn("interet_eleve_declare", pic["raisons"])
        self.assertIn("signal_visage_declare", pic["raisons"])
        self.assertLessEqual(len(pic["raisons"]), 6)
        total = sum(Fraction(m["score_pondere"]["num"],
                             m["score_pondere"]["den"]) for m in r["moments"])
        self.assertEqual(Fraction(r["score_total_pondere"]["num"],
                                  r["score_total_pondere"]["den"]), total)

    def test_ordre_score(self):
        e = copie_exemple()
        e["demande"]["ordre_sortie"] = "score"
        r = select_highlights(e)
        scores = [Fraction(m["score_pondere"]["num"],
                           m["score_pondere"]["den"]) for m in r["moments"]]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_rationnel_exact_non_ms(self):
        e = entree([seg("a", 0, 10_000, {"interet": 900})],
                   {"duree_cible": {"num": 1, "den": 3},
                    "duree_min_moment": {"num": 1, "den": 3},
                    "duree_max_moment": {"num": 1, "den": 3},
                    "ecart_minimal": {"ms": 0}})
        e["segments"][0]["duree"] = {"num": 1, "den": 3}
        r = select_highlights(e)
        self.assertTrue(r["cible_atteinte"])
        self.assertIsNone(r["duree_totale_selectionnee"]["ms_exact"])
        self.assertEqual(r["duree_totale_selectionnee"]["secondes"],
                         {"num": 1, "den": 3})

    def test_cible_non_atteinte_honnete(self):
        e = entree([seg("a", 0, 10_000, {"interet": 900})])
        r = select_highlights(e)
        self.assertFalse(r["cible_atteinte"])
        self.assertEqual(r["duree_totale_selectionnee"]["ms_exact"], 10_000)
        self.assertEqual(r["ecart_cible"]["ms_exact"], 20_000)
        self.assertIn("cible_non_atteinte_par_algorithme_glouton",
                      r["avertissements"])
        self.assertIn("aucune impossibilité", r["note_cible"])

    def test_aucun_moment_eligible(self):
        e = entree([seg("court", 0, 2_000, {"interet": 900}),
                    seg("nul", 10_000, 10_000, {"interet": 0})])
        r = select_highlights(e)
        self.assertEqual(r["moments"], [])
        self.assertEqual(r["ecartes"]["par_motif"]["duree_hors_bornes"], 1)
        self.assertEqual(r["ecartes"]["par_motif"]["score_pondere_nul"], 1)

    def test_ecart_minimal_et_limite_nombre(self):
        e = entree([seg("a", 0, 10_000, {"interet": 1000}),
                    seg("b", 11_000, 10_000, {"interet": 900}),
                    seg("c", 40_000, 10_000, {"interet": 800}),
                    seg("d", 60_000, 10_000, {"interet": 700})],
                   {"nombre_max_moments": 2})
        r = select_highlights(e)
        self.assertEqual(ids(r), ["a", "c"])
        self.assertEqual(
            r["ecartes"]["par_motif"]["ecart_minimal_insuffisant"], 1)
        self.assertEqual(
            r["ecartes"]["par_motif"]["limite_nombre_moments"], 1)

    def test_chevauchants_declares_selection_non_chevauchante(self):
        e = entree([seg("a", 0, 15_000, {"interet": 1000}),
                    seg("b", 5_000, 15_000, {"interet": 900}),
                    seg("c", 40_000, 15_000, {"interet": 800})],
                   {"autoriser_candidats_chevauchants": True})
        r = select_highlights(e)
        self.assertEqual(ids(r), ["a", "c"])
        self.assertEqual(
            r["ecartes"]["par_motif"]["chevauchement_avec_selection"], 1)
        self.assertIn("candidats_chevauchants_declares", r["avertissements"])

    def test_ponderations_changent_le_classement(self):
        segments = [seg("action", 0, 10_000, {"action": 1000}),
                    seg("clarte", 20_000, 10_000, {"clarte": 1000})]
        e = entree(segments, {"duree_cible": {"ms": 10_000},
                              "ponderations": {"clarte": 10}})
        r = select_highlights(e)
        self.assertEqual(ids(r), ["clarte"])
        # action pondérée 0 -> écartée comme score nul.
        self.assertEqual(r["ecartes"]["par_motif"]["score_pondere_nul"], 1)

    def test_tie_break_deterministe(self):
        # Même densité/score : début croissant, puis segment_id.
        e = entree([seg("z", 40_000, 10_000, {"interet": 500}),
                    seg("b", 0, 10_000, {"interet": 500}),
                    seg("a", 20_000, 10_000, {"interet": 500})],
                   {"duree_cible": {"ms": 10_000}, "nombre_max_moments": 1})
        self.assertEqual(ids(select_highlights(e)), ["b"])

    def test_idempotence_non_mutation(self):
        e = copie_exemple()
        avant = copy.deepcopy(e)
        r1 = select_highlights(e)
        r2 = select_highlights(e)
        self.assertEqual(e, avant)
        self.assertEqual(r1, r2)

    def test_details_ecartes_tronques_signales(self):
        segments = [seg(f"s{i:03d}", i * 6_000, 5_000, {"interet": 100})
                    for i in range(150)]
        e = entree(segments, {"duree_cible": {"ms": 5_000},
                              "nombre_max_moments": 1,
                              "duree_max_moment": {"ms": 5_000},
                              "ecart_minimal": {"ms": 0}},
                   totale_ms=1_000_000)
        r = select_highlights(e)
        self.assertEqual(r["ecartes"]["details_total"], 149)
        self.assertEqual(len(r["ecartes"]["details"]), 100)
        self.assertTrue(r["ecartes"]["details_tronques"])
        self.assertEqual(r["ecartes"]["total"], 149)


class TestInvariants(unittest.TestCase):
    def test_proprietes_aleatoires_graine_fixe(self):
        import random
        rng = random.Random(20261221)
        for _ in range(60):
            segments, curseur = [], 0
            for i in range(rng.randint(1, 30)):
                duree = rng.choice([3_000, 5_000, 8_000, 12_000, 25_000])
                segments.append(seg(
                    f"s{i}", curseur, duree,
                    {"interet": rng.randint(0, 1000),
                     "action": rng.randint(0, 1000)}))
                curseur += duree + rng.choice([0, 1_000, 3_000])
            e = entree(segments,
                       {"duree_cible": {"ms": rng.choice([15_000, 30_000,
                                                           60_000])},
                        "nombre_max_moments": rng.randint(1, 6)},
                       totale_ms=max(curseur, 60_000))
            r = select_highlights(e)
            self.assertEqual(r, select_highlights(copy.deepcopy(e)))
            total = r["duree_totale_selectionnee"]["ms_exact"]
            self.assertLessEqual(total, e["demande"]["duree_cible"]["ms"])
            self.assertEqual(
                total, sum(m["duree"]["ms_exact"] for m in r["moments"]))
            self.assertEqual(r["ecartes"]["total"] + len(r["moments"]),
                             len(segments))
            self.assertEqual(sum(r["ecartes"]["par_motif"].values()),
                             r["ecartes"]["total"])
            bornes = sorted((m["debut"]["ms_exact"], m["fin"]["ms_exact"])
                            for m in r["moments"])
            for (_, fin), (debut2, _) in zip(bornes, bornes[1:]):
                self.assertGreaterEqual(debut2 - fin, 2_000)


class TestRefus(unittest.TestCase):
    def assertRefus(self, code, entree_):
        with self.assertRaises(HighlightsRefusal) as ctx:
            select_highlights(entree_)
        self.assertEqual(ctx.exception.code, code)

    def base(self):
        return entree([seg("a", 0, 10_000, {"interet": 900}),
                       seg("b", 20_000, 10_000, {"interet": 800})])

    def test_champ_inconnu_et_interdit(self):
        e = self.base(); e["demande"]["surprise"] = 1
        self.assertRefus("CHAMP_INCONNU", e)
        e = self.base(); e["demande"]["chemin"] = "/tmp/x.mp4"
        self.assertRefus("CHAMP_INTERDIT", e)
        e = self.base(); e["segments"][0]["publier"] = True
        self.assertRefus("CHAMP_INTERDIT", e)
        e = self.base(); e["demande"]["application_automatique"] = True
        self.assertRefus("CHAMP_INTERDIT", e)
        e = self.base(); del e["demande"]["ordre_sortie"]
        self.assertRefus("CHAMP_MANQUANT", e)

    def test_flottant_et_booleen_deguise(self):
        e = self.base(); e["segments"][0]["scores"]["interet"] = 0.9
        self.assertRefus("FLOTTANT_REFUSE", e)
        e = self.base(); e["segments"][0]["debut"] = {"ms": True}
        self.assertRefus("ENTIER_STRICT_REQUIS", e)
        e = self.base(); e["demande"]["nombre_max_moments"] = True
        self.assertRefus("ENTIER_STRICT_REQUIS", e)
        e = self.base()
        e["demande"]["autoriser_candidats_chevauchants"] = 1
        self.assertRefus("BOOLEEN_REQUIS", e)

    def test_temps_ambigus(self):
        e = self.base(); e["segments"][0]["debut"] = 0
        self.assertRefus("TEMPS_EXACT_REQUIS", e)
        e = self.base(); e["segments"][0]["debut"] = {"ms": 0, "num": 0, "den": 1}
        self.assertRefus("TEMPS_EXACT_REQUIS", e)
        e = self.base(); e["segments"][0]["debut"] = {"num": 1, "den": 0}
        self.assertRefus("ENTIER_HORS_BORNES", e)
        e = self.base(); e["segments"][0]["debut"] = {"ms": -1}
        self.assertRefus("ENTIER_HORS_BORNES", e)

    def test_segments_invalides(self):
        e = self.base(); e["segments"][1]["segment_id"] = "a"
        self.assertRefus("SEGMENT_ID_DUPLIQUE", e)
        e = self.base(); e["segments"][0]["fin"] = {"ms": 5_000}
        self.assertRefus("FIN_OU_DUREE_AMBIGU", e)
        e = self.base()
        e["segments"][0] = seg("a", 115_000, 10_000, {"interet": 1})
        self.assertRefus("SEGMENT_HORS_DUREE", e)
        e = self.base()
        e["segments"][0] = {"segment_id": "a", "debut": {"ms": 10_000},
                            "fin": {"ms": 10_000}, "scores": {"interet": 1}}
        self.assertRefus("SEGMENT_VIDE", e)
        e = self.base(); e["segments"] = []
        self.assertRefus("SEGMENTS_REQUIS", e)

    def test_chevauchants_non_declares(self):
        e = entree([seg("a", 0, 15_000, {"interet": 900}),
                    seg("b", 10_000, 15_000, {"interet": 800})])
        self.assertRefus("SEGMENTS_CHEVAUCHANTS_NON_DECLARES", e)
        # Adjacents (fin == début) : pas un chevauchement.
        e = entree([seg("a", 0, 10_000, {"interet": 900}),
                    seg("b", 10_000, 10_000, {"interet": 800})],
                   {"ecart_minimal": {"ms": 0},
                    "duree_cible": {"ms": 20_000}})
        self.assertEqual(ids(select_highlights(e)), ["a", "b"])

    def test_scores_signaux_labels(self):
        e = self.base(); e["segments"][0]["scores"] = {"beaute": 10}
        self.assertRefus("DIMENSION_INCONNUE", e)
        e = self.base(); e["segments"][0]["scores"] = {"interet": 1001}
        self.assertRefus("ENTIER_HORS_BORNES", e)
        e = self.base(); e["segments"][0]["scores"] = {}
        self.assertRefus("SCORES_REQUIS", e)
        e = self.base(); e["segments"][0]["signaux"] = ["visage", "visage"]
        self.assertRefus("SIGNAL_DUPLIQUE", e)
        e = self.base(); e["segments"][0]["signaux"] = ["identite_x"]
        self.assertRefus("SIGNAL_INCONNU", e)
        e = self.base(); e["segments"][0]["label"] = "/home/x/video"
        self.assertRefus("LABEL_INVALIDE", e)
        e = self.base(); e["segments"][0]["label"] = "x" * 81
        self.assertRefus("LABEL_TROP_LONG", e)
        e = self.base(); e["actif"]["asset_id"] = "../secret"
        self.assertRefus("IDENTIFIANT_INVALIDE", e)

    def test_demande_invalide(self):
        e = self.base(); e["demande"]["profil"] = "short_30s"
        self.assertRefus("CIBLE_AMBIGUE", e)
        e = self.base()
        del e["demande"]["duree_cible"]; e["demande"]["profil"] = "viral"
        self.assertRefus("PROFIL_INCONNU", e)
        e = self.base(); e["demande"]["duree_cible"] = {"ms": 999_000}
        self.assertRefus("CIBLE_SUPERIEURE_DUREE_TOTALE", e)
        e = self.base(); e["demande"]["ordre_sortie"] = "aleatoire"
        self.assertRefus("ORDRE_INCONNU", e)
        e = self.base(); e["demande"]["duree_min_moment"] = {"ms": 25_000}
        self.assertRefus("BORNES_MOMENT_INCOHERENTES", e)
        e = self.base(); e["demande"]["ponderations"] = {"interet": 0}
        self.assertRefus("PONDERATIONS_INVALIDES", e)
        e = self.base(); e["demande"]["nombre_max_moments"] = 0
        self.assertRefus("ENTIER_HORS_BORNES", e)

    def test_bornes_anti_abus(self):
        segments = [seg(f"s{i}", i * 6_000, 5_000, {"interet": 1})
                    for i in range(501)]
        e = entree(segments, totale_ms=10_000_000)
        self.assertRefus("TROP_DE_SEGMENTS", e)
        e = self.base(); e["segments"][0]["label"] = "x" * 300_000
        self.assertRefus("TAILLE_JSON_EXCESSIVE", e)

    def test_critic_types_non_hashables_et_demesures(self):
        # Critic-loop : un profil liste/dict ne doit pas lever TypeError
        # non nommé ; entiers/chaînes démesurés refusés avant sérialisation.
        e = self.base()
        del e["demande"]["duree_cible"]; e["demande"]["profil"] = ["short_30s"]
        self.assertRefus("PROFIL_INCONNU", e)
        e = self.base()
        del e["demande"]["duree_cible"]; e["demande"]["profil"] = {"x": 1}
        self.assertRefus("PROFIL_INCONNU", e)
        e = self.base(); e["demande"]["ordre_sortie"] = ["score"]
        self.assertRefus("ORDRE_INCONNU", e)
        e = self.base(); e["segments"][0]["signaux"] = [{"x": 1}]
        self.assertRefus("SIGNAL_INCONNU", e)
        e = self.base(); e["segments"][0]["scores"]["interet"] = 10 ** 100000
        self.assertRefus("ENTIER_HORS_BORNES", e)
        e = self.base(); e["segments"][0]["label"] = "x" * 5000
        self.assertRefus("TAILLE_JSON_EXCESSIVE", e)

    def test_types_racine(self):
        self.assertRefus("OBJET_ATTENDU", [])
        self.assertRefus("TYPE_REFUSE", {"actif": object()})
        profond = current = {}
        for _ in range(15):
            current["x"] = {}
            current = current["x"]
        self.assertRefus("PROFONDEUR_EXCESSIVE", profond)


if __name__ == "__main__":
    unittest.main()
