"""Tests du contrat d'analyse de composition déclarative (logique pure)."""
import copy
import unittest

from yourcut.catalogue.composition_sim import (
    CompositionRefusal, analyze_composition,
)

ALL_RULES = ["regle_des_tiers", "headroom", "espace_regard",
             "espace_mouvement", "equilibre", "chevauchement_texte",
             "horizon"]


def host_ok():
    return {
        "asset_id": "plan-001",
        "frame_width": 1920, "frame_height": 1080,
        "declared_ratio": "16/9",
        "subjects": [
            {"subject_id": "sujet-a", "role": "sujet_principal",
             "box": {"x0": "1/6", "y0": "1/6", "x1": "1/2", "y1": "1/2"},
             "gaze": "droite", "motion": "droite"},
            {"subject_id": "sujet-b", "role": "sujet_secondaire",
             "box": {"x0": "1/2", "y0": "1/2", "x1": "5/6", "y1": "5/6"}},
        ],
        "text_zones": [
            {"zone_id": "captions-bas", "kind": "captions",
             "box": {"x0": "1/4", "y0": "7/8", "x1": "3/4", "y1": "15/16"}},
        ],
        "horizon": {"y": "1/3", "tilt": "plat"},
    }


def request_ok():
    return {"profile": "equilibre_classique", "rules": list(ALL_RULES)}


def verdicts(result):
    return {r["regle"]: r["verdict"] for r in result["regles"]}


class TestConformeEtMesures(unittest.TestCase):
    def test_tout_conforme_declare_jamais_safe(self):
        result = analyze_composition(host_ok(), request_ok())
        self.assertEqual(result["verdict_global"], "conforme_declare")
        self.assertEqual(set(verdicts(result).values()), {"conforme"})
        self.assertEqual(result["confiance"], "declare_non_verifie")
        self.assertNotIn("safe", str(result).lower())
        self.assertFalse(result["applique"])
        self.assertFalse(result["recadrage_automatique"])
        self.assertEqual(result["suppression"], "aucune")
        self.assertEqual(result["recommandations"], [])
        self.assertEqual(result["recadrage_futur_exige"],
                         ["plan_exact", "apercu", "approbation_humaine"])

    def test_mesures_exactes_rationnelles(self):
        m = analyze_composition(host_ok(), request_ok())["mesures"]
        self.assertEqual(m["cadre"], {"largeur": 1920, "hauteur": 1080,
                                      "ratio": "16/9"})
        p = m["sujet_principal"]
        self.assertEqual(p["centre"], {"x": "1/3", "y": "1/3"})
        self.assertEqual(p["distance2_intersection_tiers_proche"], "0/1")
        self.assertEqual(p["distance2_centre"], "1/18")
        self.assertEqual(p["headroom"], "1/6")
        self.assertEqual(p["espace_regard"]["espace_devant"], "1/2")
        self.assertEqual(p["espace_regard"]["espace_derriere"], "1/6")
        eq = m["equilibre_masses_declarees"]
        self.assertEqual(eq["gauche"], eq["droite"])
        self.assertEqual(eq["ecart_gauche_droite"], "0/1")
        self.assertEqual(eq["ecart_haut_bas"], "0/1")
        self.assertEqual(m["chevauchements_texte"][0]["chevauchement"], "0/1")
        self.assertEqual(m["horizon"]["distance_ligne_tiers"], "0/1")

    def test_equilibre_boite_a_cheval_mediane_exact(self):
        host = host_ok()
        host["subjects"] = [host["subjects"][0]]
        host["subjects"][0]["box"] = {"x0": "1/4", "y0": "1/4",
                                      "x1": "3/4", "y1": "3/4"}
        m = analyze_composition(host, request_ok())["mesures"]
        eq = m["equilibre_masses_declarees"]
        # Aire 1/4 coupée en 4 quarts égaux par les deux médianes.
        self.assertEqual(eq["gauche"], "1/8")
        self.assertEqual(eq["droite"], "1/8")
        self.assertEqual(eq["haut"], "1/8")
        self.assertEqual(eq["bas"], "1/8")

    def test_idempotence_permutations_et_non_mutation(self):
        host, request = host_ok(), request_ok()
        host_snapshot, request_snapshot = copy.deepcopy(host), copy.deepcopy(request)
        first = analyze_composition(host, request)
        host["subjects"].reverse()
        request["rules"].reverse()
        second = analyze_composition(host, request)
        self.assertEqual(first, second)
        self.assertEqual(analyze_composition(host_ok(), request_ok()), first)
        host2, request2 = host_ok(), request_ok()
        analyze_composition(host2, request2)
        self.assertEqual(host2, host_snapshot)
        self.assertEqual(request2, request_snapshot)


class TestReglesARevoir(unittest.TestCase):
    def test_tiers_centre_a_revoir_avec_deplacement_a_tester(self):
        host = host_ok()
        host["subjects"][0]["box"] = {"x0": "1/3", "y0": "1/3",
                                      "x1": "2/3", "y1": "2/3"}
        result = analyze_composition(host, request_ok())
        self.assertEqual(verdicts(result)["regle_des_tiers"], "a_revoir")
        self.assertEqual(result["verdict_global"], "a_revoir")
        rec = [r for r in result["recommandations"]
               if r["regle"] == "regle_des_tiers"][0]
        self.assertEqual(rec["action"], "recadrage_a_tester")
        self.assertFalse(rec["appliquee"])
        self.assertTrue(rec["exige_apercu_et_approbation_humaine"])
        self.assertIn(rec["deplacement_centre"]["x"], ("-1/6", "1/6"))

    def test_headroom_trop_petit_et_trop_grand(self):
        for y0, y1, code in (("0/1", "1/3", "tester_plus_de_headroom"),
                             ("1/2", "5/6", "tester_moins_de_headroom")):
            host = host_ok()
            host["subjects"][0]["box"]["y0"] = y0
            host["subjects"][0]["box"]["y1"] = y1
            result = analyze_composition(host, request_ok())
            self.assertEqual(verdicts(result)["headroom"], "a_revoir")
            self.assertIn(code, [r["code"] for r in result["recommandations"]])

    def test_headroom_bornes_inclusives(self):
        host = host_ok()
        host["subjects"][0]["box"]["y0"] = "1/20"   # headroom_min du profil
        host["subjects"][0]["box"]["y1"] = "1/3"
        result = analyze_composition(host, request_ok())
        self.assertEqual(verdicts(result)["headroom"], "conforme")

    def test_espace_regard_insuffisant_direction_gauche(self):
        host = host_ok()
        host["subjects"][0]["gaze"] = "gauche"
        host["subjects"][0]["box"]["x0"] = "0/1"
        host["subjects"][0]["box"]["x1"] = "1/3"
        result = analyze_composition(host, request_ok())
        self.assertEqual(verdicts(result)["espace_regard"], "a_revoir")
        m = result["mesures"]["sujet_principal"]["espace_regard"]
        self.assertEqual(m["espace_devant"], "0/1")

    def test_direction_absente_non_evaluable_pas_conforme(self):
        host = host_ok()
        del host["subjects"][0]["gaze"]
        host["subjects"][0]["motion"] = "aucune"
        result = analyze_composition(host, request_ok())
        self.assertEqual(verdicts(result)["espace_regard"], "non_evaluable")
        self.assertEqual(verdicts(result)["espace_mouvement"], "non_evaluable")
        self.assertEqual(result["verdict_global"], "partiellement_evaluable")
        codes = [w["code"] for w in result["avertissements"]]
        self.assertIn("espace_regard_non_declare", codes)

    def test_equilibre_desequilibre_cote_lourd(self):
        host = host_ok()
        host["subjects"] = [host["subjects"][0]]
        result = analyze_composition(host, request_ok())
        self.assertEqual(verdicts(result)["equilibre"], "a_revoir")
        rec = [r for r in result["recommandations"]
               if r["regle"] == "equilibre"][0]
        self.assertEqual(rec["cote_plus_lourd_declare"], "gauche")
        self.assertEqual(rec["action"], "revue_humaine")

    def test_chevauchement_texte_sur_sujet(self):
        host = host_ok()
        host["text_zones"][0]["box"] = {"x0": "1/6", "y0": "1/6",
                                        "x1": "1/2", "y1": "1/2"}
        result = analyze_composition(host, request_ok())
        self.assertEqual(verdicts(result)["chevauchement_texte"], "a_revoir")
        overlap = result["mesures"]["chevauchements_texte"][0]
        self.assertEqual(overlap["part_du_sujet_principal"], "1/1")
        rec = [r for r in result["recommandations"]
               if r["regle"] == "chevauchement_texte"][0]
        self.assertEqual(rec["zone"], "captions-bas")
        # Aucune recommandation ne désigne un élément à supprimer.
        self.assertNotIn("supprim", str(result["recommandations"]).lower())

    def test_aucune_zone_texte_non_evaluable(self):
        host = host_ok()
        del host["text_zones"]
        result = analyze_composition(host, request_ok())
        self.assertEqual(verdicts(result)["chevauchement_texte"],
                         "non_evaluable")

    def test_horizon_penche_et_absent(self):
        host = host_ok()
        host["horizon"] = {"y": "1/3", "tilt": "penche_gauche"}
        result = analyze_composition(host, request_ok())
        self.assertEqual(verdicts(result)["horizon"], "a_revoir")
        self.assertIn("horizon_penche_declare",
                      [w["code"] for w in result["avertissements"]])
        del host["horizon"]
        result = analyze_composition(host, request_ok())
        self.assertEqual(verdicts(result)["horizon"], "non_evaluable")

    def test_regard_contre_mouvement_avertissement_pas_refus(self):
        host = host_ok()
        host["subjects"][0]["motion"] = "gauche"
        result = analyze_composition(host, request_ok())
        self.assertIn("regard_contre_mouvement_declare",
                      [w["code"] for w in result["avertissements"]])

    def test_avertissements_tronques_avec_total(self):
        host = host_ok()
        # 32 boîtes distinctes qui se chevauchent toutes deux à deux.
        host["subjects"] = [{
            "subject_id": "sujet-a", "role": "sujet_principal",
            "box": {"x0": "0/1", "y0": "0/1", "x1": "1/2", "y1": "1/2"},
        }] + [{
            "subject_id": f"s{i:02d}", "role": "objet",
            "box": {"x0": f"{i}/1000", "y0": "0/1",
                    "x1": "1/2", "y1": "1/2"},
        } for i in range(1, 32)]
        result = analyze_composition(
            host, {"profile": "equilibre_classique", "rules": ["equilibre"]})
        self.assertTrue(result["avertissements_tronques"])
        self.assertEqual(len(result["avertissements"]), 32)
        self.assertGreater(result["avertissements_total"], 32)
        codes = [(w["code"], w["sujet"] or "", w["zone"] or "")
                 for w in result["avertissements"]]
        self.assertEqual(codes, sorted(codes))


class TestSeuilsExacts(unittest.TestCase):
    def thresholds(self, **overrides):
        base = {"tiers_tolerance": "1/12", "headroom_min": "1/20",
                "headroom_max": "1/3", "look_space_min": "1/10",
                "balance_tolerance": "1/3", "text_overlap_max": "1/20"}
        base.update(overrides)
        return {"thresholds": base, "rules": list(ALL_RULES)}

    def test_seuils_personnalises_acceptes(self):
        result = analyze_composition(host_ok(), self.thresholds())
        self.assertIsNone(result["profil"])
        self.assertEqual(result["verdict_global"], "conforme_declare")
        self.assertEqual(result["seuils"]["tiers_tolerance"], "1/12")

    def test_profil_et_seuils_ou_aucun_refuses(self):
        for request in ({"rules": ALL_RULES},
                        {"profile": "equilibre_classique",
                         "thresholds": self.thresholds()["thresholds"],
                         "rules": ALL_RULES}):
            with self.assertRaises(CompositionRefusal) as ctx:
                analyze_composition(host_ok(), request)
            self.assertEqual(ctx.exception.code, "profil_ou_seuils_requis")

    def test_seuils_hors_bornes_et_incoherents(self):
        cases = [
            ({"tiers_tolerance": "0/1"}, "seuil_hors_bornes"),
            ({"tiers_tolerance": "2/3"}, "seuil_hors_bornes"),
            ({"look_space_min": "3/2"}, "seuil_hors_bornes"),
            ({"headroom_min": "1/3", "headroom_max": "1/3"},
             "seuils_incoherents"),
            ({"balance_tolerance": "-1/10"}, "seuil_hors_bornes"),
        ]
        for overrides, code in cases:
            with self.assertRaises(CompositionRefusal) as ctx:
                analyze_composition(host_ok(), self.thresholds(**overrides))
            self.assertEqual(ctx.exception.code, code, overrides)

    def test_profils_fermes(self):
        for profile in ("centre_documentaire", "vertical_social"):
            request = {"profile": profile, "rules": ["headroom"]}
            result = analyze_composition(host_ok(), request)
            self.assertEqual(result["profil"], profile)
        with self.assertRaises(CompositionRefusal) as ctx:
            analyze_composition(host_ok(),
                                {"profile": "cinema", "rules": ["headroom"]})
        self.assertEqual(ctx.exception.code, "profil_inconnu")


class TestRefusFailClosed(unittest.TestCase):
    def assert_refusal(self, code, mutate_host=None, mutate_request=None):
        host, request = host_ok(), request_ok()
        if mutate_host:
            mutate_host(host)
        if mutate_request:
            mutate_request(request)
        with self.assertRaises(CompositionRefusal) as ctx:
            analyze_composition(host, request)
        self.assertEqual(ctx.exception.code, code)

    def test_champs_inconnus_partout(self):
        self.assert_refusal("champ_inconnu",
                            mutate_host=lambda h: h.update(extra=1))
        self.assert_refusal(
            "champ_inconnu",
            mutate_host=lambda h: h["subjects"][0].update(couleur="rouge"))
        self.assert_refusal("champ_inconnu",
                            mutate_request=lambda r: r.update(note="x"))
        self.assert_refusal(
            "champ_inconnu",
            mutate_host=lambda h: h["subjects"][0]["box"].update(z0="0/1"))

    def test_chemin_recadrage_suppression_identite(self):
        self.assert_refusal("chemin_interdit",
                            mutate_host=lambda h: h.update(path="/tmp/a.mp4"))
        self.assert_refusal("chemin_interdit",
                            mutate_host=lambda h: h.update(asset_id="../a"))
        self.assert_refusal(
            "recadrage_automatique_interdit",
            mutate_request=lambda r: r.update(auto_crop="oui"))
        self.assert_refusal(
            "suppression_interdite",
            mutate_request=lambda r: r.update(delete="sujet-b"))
        self.assert_refusal(
            "identite_interdite",
            mutate_host=lambda h: h["subjects"][0].update(identity="x"))
        self.assert_refusal(
            "identite_interdite",
            mutate_host=lambda h: h["subjects"][0].update(biometrie="x"))

    def test_booleens_et_flottants_deguises(self):
        self.assert_refusal(
            "booleen_deguise",
            mutate_host=lambda h: h.update(frame_width=True))
        self.assert_refusal(
            "booleen_deguise",
            mutate_host=lambda h: h["subjects"][0].update(gaze=True))
        self.assert_refusal(
            "flottant_ambigu",
            mutate_host=lambda h: h["subjects"][0]["box"].update(x0=0.166))
        self.assert_refusal(
            "flottant_ambigu",
            mutate_host=lambda h: h.update(frame_width=1920.0))

    def test_rationnels_ambigus_refuses(self):
        for bad in ("0.5", " 1/2", "1/2 ", "+1/2", "1/-2", "1/0", "1e-1",
                    "01/2", "", "abc", "١/٢"):
            self.assert_refusal(
                "rationnel_invalide",
                mutate_host=lambda h, b=bad:
                h["subjects"][0]["box"].update(x0=b))
        # Dénominateur démesuré : refus nommé de borne, pas de calcul géant.
        self.assert_refusal(
            "borne_depassee",
            mutate_host=lambda h:
            h["subjects"][0]["box"].update(x0="1/9999999"))

    def test_boites_hors_cadre_inversees_dupliquees(self):
        self.assert_refusal(
            "boite_hors_cadre",
            mutate_host=lambda h: h["subjects"][0]["box"].update(x1="3/2"))
        self.assert_refusal(
            "boite_hors_cadre",
            mutate_host=lambda h: h["subjects"][0]["box"].update(x0="-1/6"))
        self.assert_refusal(
            "boite_inversee_ou_vide",
            mutate_host=lambda h: h["subjects"][0]["box"].update(
                x0="1/2", x1="1/6"))
        self.assert_refusal(
            "boite_inversee_ou_vide",
            mutate_host=lambda h: h["subjects"][0]["box"].update(
                x0="1/6", x1="1/6"))
        self.assert_refusal(
            "boite_dupliquee",
            mutate_host=lambda h: h["subjects"][1].update(
                box=dict(h["subjects"][0]["box"])))
        self.assert_refusal(
            "sujet_duplique",
            mutate_host=lambda h: h["subjects"][1].update(
                subject_id="sujet-a"))
        self.assert_refusal(
            "identifiant_en_collision",
            mutate_host=lambda h: h["text_zones"][0].update(
                zone_id="sujet-a"))

    def test_roles_directions_principal(self):
        self.assert_refusal(
            "role_inconnu",
            mutate_host=lambda h: h["subjects"][0].update(role="star"))
        self.assert_refusal(
            "direction_inconnue",
            mutate_host=lambda h: h["subjects"][0].update(gaze="nord"))
        self.assert_refusal(
            "direction_incoherente",
            mutate_host=lambda h: h["subjects"][1].update(
                role="objet", gaze="droite"))
        self.assert_refusal(
            "direction_incoherente",
            mutate_host=lambda h: h["subjects"][1].update(
                role="element_arriere_plan", motion="droite"))
        self.assert_refusal(
            "principal_unique_requis",
            mutate_host=lambda h: h["subjects"][1].update(
                role="sujet_principal"))
        self.assert_refusal(
            "principal_unique_requis",
            mutate_host=lambda h: h["subjects"][0].update(
                role="sujet_secondaire"))

    def test_dimensions_et_ratio(self):
        self.assert_refusal("dimension_hors_bornes",
                            mutate_host=lambda h: h.update(frame_width=8))
        self.assert_refusal("dimension_hors_bornes",
                            mutate_host=lambda h: h.update(frame_width=99999))
        self.assert_refusal("dimension_invalide",
                            mutate_host=lambda h: h.update(frame_width="1920"))
        self.assert_refusal("ratio_incoherent",
                            mutate_host=lambda h: h.update(
                                declared_ratio="4/3"))
        self.assert_refusal("ratio_invalide",
                            mutate_host=lambda h: h.update(
                                declared_ratio="16:9"))
        self.assert_refusal(
            "ratio_hors_bornes",
            mutate_host=lambda h: h.update(frame_width=16384,
                                           frame_height=16,
                                           declared_ratio=None))

    def test_regles_fermees(self):
        self.assert_refusal("regle_inconnue",
                            mutate_request=lambda r: r.update(
                                rules=["symetrie"]))
        self.assert_refusal("regle_dupliquee",
                            mutate_request=lambda r: r.update(
                                rules=["headroom", "headroom"]))
        self.assert_refusal("regles_requises",
                            mutate_request=lambda r: r.update(rules=[]))
        self.assert_refusal("champ_manquant",
                            mutate_request=lambda r: r.pop("rules"))

    def test_bornes_anti_abus(self):
        def too_many(h):
            h["subjects"] = h["subjects"] + [
                {"subject_id": f"x{i}", "role": "objet",
                 "box": {"x0": f"{i}/1000", "y0": "0/1",
                         "x1": "1/10", "y1": "1/10"}}
                for i in range(31)]
        self.assert_refusal("borne_depassee", mutate_host=too_many)
        self.assert_refusal("borne_depassee",
                            mutate_host=lambda h: h.update(subjects=[]))
        self.assert_refusal(
            "identifiant_invalide",
            mutate_host=lambda h: h.update(asset_id="a" * 65))
        self.assert_refusal(
            "horizon_hors_cadre",
            mutate_host=lambda h: h.update(
                horizon={"y": "3/2", "tilt": "plat"}))
        self.assert_refusal(
            "horizon_incline_inconnu",
            mutate_host=lambda h: h.update(
                horizon={"y": "1/3", "tilt": "tres_penche"}))
        self.assert_refusal(
            "zone_texte_inconnue",
            mutate_host=lambda h: h["text_zones"][0].update(kind="logo"))

    def test_imbrication_hostile_refus_nomme_pas_recursion(self):
        deep = current = {}
        for _ in range(200):
            current["x"] = {}
            current = current["x"]
        host = host_ok()
        host["subjects"][0]["box"] = deep
        with self.assertRaises(CompositionRefusal) as ctx:
            analyze_composition(host, request_ok())
        self.assertEqual(ctx.exception.code, "borne_depassee")

    def test_cle_et_regle_geantes_non_echouees(self):
        host = host_ok()
        host["k" * 5000] = 1
        with self.assertRaises(CompositionRefusal) as ctx:
            analyze_composition(host, request_ok())
        self.assertEqual(ctx.exception.code, "cle_invalide")
        self.assertLess(len(str(ctx.exception)), 300)
        request = request_ok()
        request["rules"] = ["r" * 5000]
        with self.assertRaises(CompositionRefusal) as ctx:
            analyze_composition(host_ok(), request)
        self.assertEqual(ctx.exception.code, "regle_inconnue")
        self.assertLess(len(str(ctx.exception)), 300)

    def test_petite_zone_texte_entierement_sur_grand_sujet(self):
        # Part du sujet faible mais zone 100 % sur le sujet : a_revoir.
        host = host_ok()
        host["subjects"][0]["box"] = {"x0": "0/1", "y0": "0/1",
                                      "x1": "1/1", "y1": "1/1"}
        host["text_zones"][0]["box"] = {"x0": "1/4", "y0": "7/8",
                                        "x1": "3/4", "y1": "15/16"}
        result = analyze_composition(host, request_ok())
        overlap = result["mesures"]["chevauchements_texte"][0]
        self.assertEqual(overlap["part_de_la_zone"], "1/1")
        self.assertEqual(verdicts(result)["chevauchement_texte"], "a_revoir")
        self.assertIn("sujet_principal_plein_cadre",
                      [w["code"] for w in result["avertissements"]])

    def test_types_top_level(self):
        for host, request in (([], request_ok()), (host_ok(), "x"),
                              (None, request_ok())):
            with self.assertRaises(CompositionRefusal) as ctx:
                analyze_composition(host, request)
            self.assertEqual(ctx.exception.code, "type_invalide")


if __name__ == "__main__":
    unittest.main()
