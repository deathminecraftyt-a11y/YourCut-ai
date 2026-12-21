"""Tests du contrat QC cadence : exactitude, refus nommés, bornes."""
from __future__ import annotations

import copy
import json
import unittest

from yourcut.catalogue.frame_rate_qc_sim import (
    RefusCadenceQC, declaration_a_revoir, declaration_conforme,
    declaration_non_conforme, evaluer_qc_cadence,
)


def r(num, den=1):
    return {"numerateur": num, "denominateur": den}


def base(**kw):
    decl = declaration_conforme()
    decl.update(kw)
    return decl


def segment(**kw):
    seg = {
        "id": "plan-001", "debut": r(0), "fin": r(10),
        "fps_declare": r(25), "images_declarees": 250,
        "images_dupliquees": 0, "images_perdues": 0,
    }
    seg.update(kw)
    return seg


def decl_segments(segments, duree=r(10), cible=r(25)):
    return {"version": 1, "duree_totale": duree, "fps_cible": cible,
            "segments": segments}


class TestCalculsExacts(unittest.TestCase):
    def test_conforme_24000_1001_exact(self):
        prop = evaluer_qc_cadence(declaration_conforme())
        self.assertEqual(prop["verdict"], "conforme")
        self.assertFalse(prop["appliquee"])
        self.assertFalse(prop["conversion_effectuee"])
        seg = prop["segments"][0]
        self.assertEqual(seg["images_attendues"], r(240))
        self.assertEqual(seg["ecart_images"], r(0))
        self.assertEqual(seg["fps_effectif"], r(24000, 1001))
        self.assertEqual(seg["ecart_duree"], r(0))
        self.assertEqual(prop["couverture"], r(1))
        self.assertEqual(prop["constats_total"], 0)

    def test_a_revoir_changement_cadence_et_proportions(self):
        prop = evaluer_qc_cadence(declaration_a_revoir())
        self.assertEqual(prop["verdict"], "a_revoir")
        self.assertEqual(prop["changements_cadence_total"], 1)
        ch = prop["changements_cadence"][0]
        self.assertEqual((ch["de"], ch["vers"], ch["delta"]),
                         (r(25), r(50), r(25)))
        seg = prop["segments"][0]
        self.assertEqual(seg["proportion_dupliquees"], r(5, 252))
        self.assertEqual(seg["proportion_perdues"], r(3, 250))
        self.assertEqual(seg["ecart_images"], r(0))  # dup/perd compensées
        codes = {c["code"] for c in prop["constats"]}
        self.assertIn("changement_cadence", codes)
        self.assertIn("ecart_fps_cible", codes)  # avertissement, pas échec
        self.assertTrue(all(a.startswith("revue_humaine:")
                            for a in prop["actions_proposees"]))

    def test_non_conforme(self):
        prop = evaluer_qc_cadence(declaration_non_conforme())
        self.assertEqual(prop["verdict"], "non_conforme")
        self.assertEqual(prop["couverture"], r(1, 3))
        self.assertEqual(prop["totaux"]["proportion_dupliquees"], r(1, 5))
        niveaux = {c["code"]: c["niveau"] for c in prop["constats"]}
        self.assertEqual(niveaux["couverture_incomplete"], "echec")
        self.assertEqual(niveaux["proportion_perdues_elevee"], "echec")

    def test_ecart_duree_attendue_vs_declaree(self):
        # 240 images uniques à 25 fps = 48/5 s attendues pour 10 s déclarées.
        prop = evaluer_qc_cadence(decl_segments(
            [segment(images_declarees=240)]))
        seg = prop["segments"][0]
        self.assertEqual(seg["duree_attendue"], r(48, 5))
        self.assertEqual(seg["ecart_duree"], r(-2, 5))
        self.assertEqual(seg["ecart_images"], r(-10))
        self.assertEqual(prop["ecart_duree_totale"], r(-2, 5))
        self.assertEqual(prop["verdict"], "non_conforme")

    def test_tolerance_une_image(self):
        prop = evaluer_qc_cadence(decl_segments(
            [segment(images_declarees=249)]))
        self.assertEqual(prop["verdict"], "conforme")

    def test_aucune_image_unique_sans_division_par_zero(self):
        prop = evaluer_qc_cadence(decl_segments([segment(
            images_declarees=10, images_dupliquees=10)]))
        seg = prop["segments"][0]
        self.assertIsNone(seg["proportion_perdues"])
        self.assertEqual(seg["proportion_dupliquees"], r(1))
        self.assertEqual(prop["verdict"], "non_conforme")

    def test_zero_image_declaree(self):
        prop = evaluer_qc_cadence(decl_segments([segment(
            images_declarees=0, images_perdues=250)]))
        seg = prop["segments"][0]
        self.assertIsNone(seg["proportion_dupliquees"])
        self.assertEqual(seg["proportion_perdues"], r(1))
        self.assertEqual(prop["verdict"], "non_conforme")

    def test_timestamp_non_aligne_avertissement(self):
        prop = evaluer_qc_cadence(decl_segments(
            [segment(fin=r(201, 20), images_declarees=251)], duree=r(201, 20)))
        codes = {c["code"] for c in prop["constats"]}
        self.assertIn("timestamp_non_aligne_cadence", codes)
        self.assertEqual(prop["verdict"], "a_revoir")

    def test_sortie_json_serialisable(self):
        for fabrique in (declaration_conforme, declaration_a_revoir,
                         declaration_non_conforme):
            json.dumps(evaluer_qc_cadence(fabrique()))


class TestRefusNommes(unittest.TestCase):
    def assertRefus(self, decl, code):
        with self.assertRaises(RefusCadenceQC) as ctx:
            evaluer_qc_cadence(decl)
        self.assertEqual(ctx.exception.code, code)

    def test_formes_racine(self):
        self.assertRefus([], "type_invalide")
        self.assertRefus(True, "type_invalide")
        self.assertRefus(base(extra=1), "champ_inconnu")
        decl = base(); del decl["segments"]
        self.assertRefus(decl, "champ_manquant")
        self.assertRefus(base(version=True), "booleen_deguise")
        self.assertRefus(base(version=2), "valeur_hors_bornes")
        self.assertRefus(base(version=1.0), "flottant_ambigu")

    def test_chemin_et_conversion_interdits(self):
        self.assertRefus(base(chemin="/tmp/video.mp4"), "chemin_interdit")
        self.assertRefus(base(url="https://exemple.invalid/v"),
                         "chemin_interdit")
        self.assertRefus(base(conversion_automatique=True),
                         "conversion_automatique_interdite")
        seg = segment(); seg["fps_sortie"] = r(30)
        self.assertRefus(decl_segments([seg]),
                         "conversion_automatique_interdite")
        seg = segment(); seg["fichier"] = "plan.mp4"
        self.assertRefus(decl_segments([seg]), "chemin_interdit")

    def test_rationnels(self):
        self.assertRefus(base(fps_cible=23.976), "flottant_ambigu")
        self.assertRefus(base(fps_cible=r(48000, 2002)),
                         "rationnel_non_reduit")
        self.assertRefus(base(fps_cible=r(0, 5)), "rationnel_non_reduit")
        self.assertRefus(base(fps_cible={"numerateur": True,
                                         "denominateur": 1}),
                         "booleen_deguise")
        self.assertRefus(base(fps_cible=r(10**10, 1)), "valeur_hors_bornes")
        self.assertRefus(base(fps_cible=r(1, 100)), "fps_hors_bornes")
        self.assertRefus(base(fps_cible=r(2000)), "fps_hors_bornes")
        self.assertRefus(base(duree_totale=r(0)), "duree_hors_bornes")
        self.assertRefus(base(duree_totale=r(604801)), "duree_hors_bornes")

    def test_segments_structure(self):
        self.assertRefus(decl_segments([]), "segments_vides")
        self.assertRefus(base(segments=()), "type_invalide")
        self.assertRefus(decl_segments([segment(id="../etc/passwd")]),
                         "id_invalide")
        self.assertRefus(decl_segments([segment(id="plan 1")]), "id_invalide")
        self.assertRefus(decl_segments([segment(id="x" * 65)]), "id_invalide")
        self.assertRefus(decl_segments([segment(id="b", debut=r(10),
                         fin=r(10))]), "segment_duree_nulle_ou_negative")
        self.assertRefus(decl_segments([segment(debut=r(-1))]),
                         "timestamp_negatif")
        self.assertRefus(decl_segments([segment(fin=r(11))]),
                         "segment_hors_duree")
        self.assertRefus(decl_segments([
            segment(id="a", debut=r(0), fin=r(5),
                    images_declarees=125),
            segment(id="a", debut=r(5), fin=r(10),
                    images_declarees=125)]), "segment_duplique")
        self.assertRefus(decl_segments([
            segment(id="a", debut=r(5), fin=r(10),
                    images_declarees=125),
            segment(id="b", debut=r(0), fin=r(5),
                    images_declarees=125)]), "segments_non_ordonnes")
        self.assertRefus(decl_segments([
            segment(id="a", debut=r(0), fin=r(6),
                    images_declarees=150),
            segment(id="b", debut=r(5), fin=r(10),
                    images_declarees=125)]), "chevauchement_segments")

    def test_compteurs(self):
        self.assertRefus(decl_segments([segment(images_declarees=True)]),
                         "booleen_deguise")
        self.assertRefus(decl_segments([segment(images_declarees=250.0)]),
                         "flottant_ambigu")
        self.assertRefus(decl_segments([segment(images_declarees=-1)]),
                         "valeur_hors_bornes")
        self.assertRefus(decl_segments([segment(images_declarees=10**10)]),
                         "valeur_hors_bornes")
        self.assertRefus(decl_segments([segment(
            images_declarees=10, images_dupliquees=11)]),
            "compteurs_incoherents")
        seg = segment(); seg["inconnu"] = 1
        self.assertRefus(decl_segments([seg]), "champ_inconnu")

    def test_trop_de_segments(self):
        segs = [segment(id=f"s{i}", debut=r(i), fin=r(i + 1),
                        images_declarees=25) for i in range(513)]
        self.assertRefus(decl_segments(segs, duree=r(513)),
                         "trop_de_segments")


class TestBornesEtProprietes(unittest.TestCase):
    def test_troncature_constats_signalee_verdict_complet(self):
        # 100 segments chacun avec dupliquées élevées -> > 64 constats,
        # verdict calculé sur l'ensemble, troncature signalée.
        segs = []
        for i in range(100):
            segs.append(segment(
                id=f"s{i}", debut=r(i), fin=r(i + 1),
                images_declarees=30, images_dupliquees=10,
                images_perdues=5))
        prop = evaluer_qc_cadence(decl_segments(segs, duree=r(100)))
        self.assertGreater(prop["constats_total"], 64)
        self.assertEqual(len(prop["constats"]), 64)
        self.assertTrue(prop["constats_tronques"])
        self.assertTrue(prop["actions_proposees_tronquees"])
        self.assertEqual(prop["verdict"], "non_conforme")

    def test_non_mutation_et_idempotence(self):
        decl = declaration_a_revoir()
        avant = copy.deepcopy(decl)
        prop1 = evaluer_qc_cadence(decl)
        prop2 = evaluer_qc_cadence(decl)
        self.assertEqual(decl, avant)
        self.assertEqual(prop1, prop2)

    def test_trous_localises_exactement(self):
        prop = evaluer_qc_cadence(decl_segments([
            segment(id="a", debut=r(2), fin=r(5), images_declarees=75),
            segment(id="b", debut=r(7), fin=r(9), images_declarees=50),
        ]))
        self.assertEqual(prop["trous_total"], 3)
        self.assertEqual([t["duree"] for t in prop["trous"]],
                         [r(2), r(2), r(1)])
        self.assertFalse(prop["trous_tronques"])

    def test_frontieres_seuils_strictes(self):
        # Couverture exactement 99/100 : avertissement, pas échec.
        prop = evaluer_qc_cadence(decl_segments(
            [segment(fin=r(99), images_declarees=2475)], duree=r(100)))
        niveaux = {c["code"]: c["niveau"] for c in prop["constats"]}
        self.assertEqual(niveaux["couverture_incomplete"], "avertissement")
        # Proportion dupliquées exactement 5/100 : avertissement.
        prop = evaluer_qc_cadence(decl_segments([segment(
            images_declarees=200, images_dupliquees=10,
            images_perdues=60)]))
        niveaux = {c["code"]: c["niveau"] for c in prop["constats"]}
        self.assertEqual(niveaux["proportion_dupliquees_elevee"],
                         "avertissement")

    def test_troncature_changements_cadence(self):
        segs = []
        for i in range(100):
            fps = 25 if i % 2 == 0 else 50
            segs.append(segment(id=f"s{i}", debut=r(i), fin=r(i + 1),
                                fps_declare=r(fps),
                                images_declarees=fps))
        prop = evaluer_qc_cadence(decl_segments(segs, duree=r(100)))
        self.assertEqual(prop["changements_cadence_total"], 99)
        self.assertEqual(len(prop["changements_cadence"]), 64)
        self.assertTrue(prop["changements_cadence_tronques"])

    def test_max_segments_accepte(self):
        segs = [segment(id=f"s{i}", debut=r(i), fin=r(i + 1),
                        images_declarees=25) for i in range(512)]
        prop = evaluer_qc_cadence(decl_segments(segs, duree=r(512)))
        self.assertEqual(prop["verdict"], "conforme")
        self.assertEqual(prop["totaux"]["segments"], 512)


if __name__ == "__main__":
    unittest.main()
