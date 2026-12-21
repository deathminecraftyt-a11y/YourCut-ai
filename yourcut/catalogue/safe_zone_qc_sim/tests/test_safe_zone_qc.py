"""Tests du prototype QC zones sûres — calculs exacts, refus nommés."""

import copy
import unittest

from yourcut.catalogue.safe_zone_qc_sim.fixtures import (
    marges_declarees,
    vertical_a_revoir,
    vertical_conforme,
)
from yourcut.catalogue.safe_zone_qc_sim.qc import (
    SafeZoneQcError,
    evaluate_safe_zones,
)


def element(eid="e1", role="texte", crit="critique",
            box=("1/4", "1/4", "3/4", "1/2")):
    return {"id": eid, "role": role, "criticality": crit,
            "box": dict(zip(("x_min", "y_min", "x_max", "y_max"), box))}


def request(elements, profile="vertical_9_16_provisoire", **extra):
    req = {"contract_version": "safe-zone-qc/1", "mode": "revue_seulement",
           "profile": profile, "elements": elements}
    req.update(extra)
    return req


class TestVerdicts(unittest.TestCase):
    def test_fixture_conforme_mais_profil_provisoire_signale(self):
        report = evaluate_safe_zones(vertical_conforme())
        self.assertEqual(report["verdict"], "conforme")
        self.assertFalse(report["applique"])
        self.assertFalse(report["deplacement_automatique"])
        self.assertTrue(report["profil"]["provisoire"])
        self.assertFalse(report["profil"]["officiel"])
        self.assertEqual(
            [w["code"] for w in report["avertissements"]],
            ["PROFIL_PROVISOIRE_NON_OFFICIEL"],
        )
        self.assertEqual(report["pire_element"]["part_recouverte"], "0/1")

    def test_fixture_a_revoir_calculs_exacts(self):
        report = evaluate_safe_zones(vertical_a_revoir())
        self.assertEqual(report["verdict"], "non_conforme")
        by_id = {e["id"]: e for e in report["elements"]}
        # sous-titre : (7/8-4/5)/(7/8-3/4) = (3/40)/(1/8) = 3/5
        self.assertEqual(by_id["sous-titre"]["part_recouverte"], "3/5")
        self.assertEqual(by_id["sous-titre"]["verdict"], "non_conforme")
        self.assertEqual(by_id["sous-titre"]["zones_touchees"], ["bande_bas"])
        # décor : moitié de sa largeur dans le rail droit
        self.assertEqual(by_id["decor"]["part_recouverte"], "1/2")
        self.assertEqual(by_id["decor"]["verdict"], "avertissement")
        self.assertEqual(report["pire_element"]["id"], "sous-titre")
        self.assertEqual(report["intersections"][0]["element"], "sous-titre")
        self.assertEqual(report["intersections"][0]["part_element"], "3/5")

    def test_marges_declarees_exactes(self):
        report = evaluate_safe_zones(marges_declarees())
        self.assertFalse(report["profil"]["provisoire"])
        self.assertEqual(report["elements"][0]["part_recouverte"], "1/5")
        self.assertEqual(report["verdict"], "non_conforme")  # important > 1/20
        self.assertEqual(
            report["avertissements"][0]["code"],
            "MARGES_DECLAREES_NON_VERIFIEES",
        )

    def test_contact_de_bord_aire_nulle_conforme_avec_avertissement(self):
        # y_max exactement sur le début de la bande basse (4/5).
        report = evaluate_safe_zones(request(
            [element(box=("1/4", "3/5", "3/4", "4/5"))]))
        self.assertEqual(report["elements"][0]["part_recouverte"], "0/1")
        self.assertEqual(report["verdict"], "conforme_avec_avertissements")
        self.assertIn("CONTACT_BORD_ZONE",
                      [w["code"] for w in report["avertissements"]])

    def test_zones_qui_se_chevauchent_comptees_une_fois(self):
        # Profil carré : coin haut-gauche, marges haut et gauche se
        # chevauchent. Élément 1/10 x 1/10 au coin : union recouverte
        # = 1/10*1/20 + 1/20*1/10 - 1/20*1/20 = 3/400, aire 1/100,
        # part = 3/4 (et non la somme des parts par zone, 1/2+1/2).
        report = evaluate_safe_zones(request(
            [element(box=("0", "0", "1/10", "1/10"))],
            profile="carre_1_1_provisoire"))
        el = report["elements"][0]
        self.assertEqual(el["aire_recouverte"], "3/400")
        self.assertEqual(el["part_recouverte"], "3/4")
        self.assertEqual(sorted(el["zones_touchees"]),
                         ["marge_gauche", "marge_haut"])
        parts = sorted(i["part_element"] for i in report["intersections"])
        self.assertEqual(parts, ["1/2", "1/2"])

    def test_seuils_bornes_exactes(self):
        margins = {"gauche": "1/20", "droite": "0", "haut": "0", "bas": "0"}
        # important recouvert exactement 1/20 de sa largeur... boîte
        # x 0..1 : part = 1/20, seuil strict > : avertissement seulement.
        report = evaluate_safe_zones(request(
            [element(crit="important", box=("0", "1/4", "1", "1/2"))],
            profile="marges_declarees", declared_margins=margins))
        self.assertEqual(report["elements"][0]["part_recouverte"], "1/20")
        self.assertEqual(report["elements"][0]["verdict"], "avertissement")
        # critique : le moindre recouvrement > 0 est non conforme.
        report = evaluate_safe_zones(request(
            [element(crit="critique", box=("0", "1/4", "1", "1/2"))],
            profile="marges_declarees", declared_margins=margins))
        self.assertEqual(report["verdict"], "non_conforme")

    def test_pire_element_egalite_deterministe(self):
        report = evaluate_safe_zones(request([
            element("b-decor", "decor", "decoratif", ("1/4", "1/4", "1/2", "1/2")),
            element("a-texte", "texte", "critique", ("1/2", "1/4", "3/4", "1/2")),
        ]))
        # Part égale (0) : la criticité la plus forte gagne, puis l'id.
        self.assertEqual(report["pire_element"]["id"], "a-texte")

    def test_idempotence_et_non_mutation(self):
        req = vertical_a_revoir()
        snapshot = copy.deepcopy(req)
        first = evaluate_safe_zones(req)
        second = evaluate_safe_zones(req)
        self.assertEqual(first, second)
        self.assertEqual(req, snapshot)

    def test_sortie_sans_flottant_ni_nouvelle_boite(self):
        report = evaluate_safe_zones(vertical_a_revoir())

        def walk(value):
            self.assertNotIsInstance(value, float)
            if isinstance(value, dict):
                for item in value.values():
                    walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)

        walk(report)
        self.assertNotIn("nouvelle_boite", str(report))
        self.assertEqual(report["statut"], "proposition_de_revue")

    def test_troncature_intersections_signalee(self):
        # 64 éléments distincts mordant tous sur bande_bas + rail_droit
        # impossible sans doublon de boîte : on varie y_min par 1/1000.
        elements = []
        for i in range(64):
            elements.append(element(
                f"e{i:02d}", "texte", "critique",
                ("3/4", f"{700 + i}/1000", "1", "7/8")))
        report = evaluate_safe_zones(request(elements))
        self.assertTrue(report["troncatures"]["intersections_tronquees"])
        self.assertGreater(report["troncatures"]["intersections_total"], 48)
        self.assertEqual(len(report["intersections"]), 48)
        self.assertEqual(len(report["elements"]), 64)  # résumé jamais tronqué


class TestRefus(unittest.TestCase):
    def assert_refused(self, req, code):
        with self.assertRaises(SafeZoneQcError) as ctx:
            evaluate_safe_zones(req)
        self.assertEqual(ctx.exception.code, code)

    def test_champ_inconnu_et_manquant(self):
        req = request([element()])
        req["commentaire"] = "x"
        self.assert_refused(req, "CHAMP_INCONNU")
        req = request([element()])
        del req["profile"]
        self.assert_refused(req, "CHAMP_MANQUANT")
        bad = element()
        bad["couleur"] = "bleu"
        self.assert_refused(request([bad]), "CHAMP_INCONNU")

    def test_chemin_et_correction_auto(self):
        req = request([element()])
        req["path"] = "/tmp/x.mp4"
        self.assert_refused(req, "CHEMIN_INTERDIT")
        bad = element()
        bad["box"]["x_min"] = "../secret"
        self.assert_refused(request([bad]), "CHEMIN_INTERDIT")
        req = request([element()])
        req["auto_fix"] = "oui"
        self.assert_refused(req, "CORRECTION_AUTO_INTERDITE")
        req = request([element()])
        req["mode"] = "appliquer"
        self.assert_refused(req, "CORRECTION_AUTO_INTERDITE")

    def test_booleen_deguise_et_flottant_ambigu(self):
        bad = element()
        bad["box"]["x_min"] = True
        self.assert_refused(request([bad]), "BOOLEEN_DEGUISE")
        bad = element()
        bad["box"]["x_min"] = 0.25
        self.assert_refused(request([bad]), "FLOTTANT_AMBIGU")
        # Même caché dans un champ qui serait de toute façon inconnu.
        req = request([element()])
        req["extra"] = [0.5]
        self.assert_refused(req, "FLOTTANT_AMBIGU")

    def test_rationnels(self):
        for value in ("1/0", "abc", "1e-2", " 1/2", "1 /2", "", "+1/2",
                      "1000001/1", "1/1000001"):
            bad = element()
            bad["box"]["x_min"] = value
            self.assert_refused(request([bad]), "RATIONNEL_INVALIDE")
        # Décimal en chaîne accepté, exact : 0.125 = 1/8.
        report = evaluate_safe_zones(request(
            [element(box=("0.125", "0.25", "0.75", "0.5"))]))
        self.assertEqual(report["elements"][0]["box"]["x_min"], "1/8")
        # Entier accepté.
        report = evaluate_safe_zones(request(
            [element(box=(0, "1/4", 1, "1/2"))]))
        self.assertEqual(report["elements"][0]["box"]["x_max"], "1/1")

    def test_boites(self):
        self.assert_refused(
            request([element(box=("-1/10", "1/4", "1/2", "1/2"))]),
            "BOITE_HORS_CADRE")
        self.assert_refused(
            request([element(box=("1/4", "1/4", "11/10", "1/2"))]),
            "BOITE_HORS_CADRE")
        self.assert_refused(
            request([element(box=("3/4", "1/4", "1/4", "1/2"))]),
            "BOITE_INVERSEE_OU_VIDE")
        self.assert_refused(
            request([element(box=("1/4", "1/4", "1/4", "1/2"))]),
            "BOITE_INVERSEE_OU_VIDE")
        self.assert_refused(
            request([element("a"), element("b", "logo", "important")]),
            "BOITE_DUPLIQUEE")
        self.assert_refused(
            request([element("a"), element(
                "a", "logo", "important", ("0", "0", "1/8", "1/8"))]),
            "ID_DUPLIQUE")

    def test_roles_profils_version_fermes(self):
        self.assert_refused(request([element(role="titre")]), "ROLE_INCONNU")
        self.assert_refused(request([element(crit="urgent")]),
                            "CRITICITE_INCONNUE")
        self.assert_refused(request([element()], profile="tiktok_officiel"),
                            "PROFIL_INCONNU")
        req = request([element()])
        req["contract_version"] = "safe-zone-qc/2"
        self.assert_refused(req, "VERSION_INCONNUE")
        self.assert_refused(request([element()], profile="marges_declarees"),
                            "CHAMP_MANQUANT")
        self.assert_refused(
            request([element()],
                    declared_margins={"gauche": "1/10", "droite": "0",
                                      "haut": "0", "bas": "0"}),
            "CHAMP_INCONNU")

    def test_marges_invalides(self):
        base = {"gauche": "0", "droite": "0", "haut": "0", "bas": "0"}
        self.assert_refused(
            request([element()], profile="marges_declarees",
                    declared_margins=base),
            "MARGES_INVALIDES")  # QC vide
        for margins in (
            {"gauche": "1/2", "droite": "0", "haut": "0", "bas": "0"},
            {"gauche": "-1/10", "droite": "0", "haut": "0", "bas": "0"},
            {"gauche": "2/5", "droite": "2/5", "haut": "3/5", "bas": "0"},
        ):
            self.assert_refused(
                request([element()], profile="marges_declarees",
                        declared_margins=margins),
                "MARGES_INVALIDES")

    def test_bornes_elements_et_id(self):
        self.assert_refused(request([]), "AUCUN_ELEMENT")
        many = [element(f"e{i}", box=("0", f"{i}/1000", "1/8",
                                       f"{i + 1}/1000"))
                for i in range(65)]
        self.assert_refused(request(many), "TROP_ELEMENTS")
        for bad_id in ("", "A majuscule", "../x", "a" * 65, "-debut"):
            self.assert_refused(request([element(bad_id)]), "ID_INVALIDE")

    def test_types_hors_contrat(self):
        self.assert_refused([], "TYPE_INVALIDE")
        self.assert_refused(request("pas-une-liste"), "TYPE_INVALIDE")
        bad = element()
        bad["box"] = ["1/4", "1/4", "3/4", "1/2"]
        self.assert_refused(request([bad]), "TYPE_INVALIDE")
        bad = element()
        bad["box"]["x_min"] = None
        self.assert_refused(request([bad]), "TYPE_INVALIDE")


class TestCriticLoop(unittest.TestCase):
    """Failles cherchées en passe adversariale, corrigées et verrouillées."""

    def test_doublon_boite_autre_ecriture(self):
        # 1/2, 0.5 et 2/4 sont le même rationnel : doublon quand même.
        req = request([
            element("a", box=("1/2", "1/4", "3/4", "1/2")),
            element("b", "logo", "important",
                    ("0.5", "2/8", "6/8", "0.50")),
        ])
        with self.assertRaises(SafeZoneQcError) as ctx:
            evaluate_safe_zones(req)
        self.assertEqual(ctx.exception.code, "BOITE_DUPLIQUEE")

    def test_element_entierement_en_zone_interdite(self):
        report = evaluate_safe_zones(request(
            [element(box=("1/4", "7/8", "3/4", "1"))]))
        self.assertEqual(report["elements"][0]["part_recouverte"], "1/1")
        self.assertEqual(report["verdict"], "non_conforme")

    def test_elements_qui_se_chevauchent_autorises(self):
        report = evaluate_safe_zones(request([
            element("sujet", "sujet", "important",
                    ("1/4", "1/4", "3/4", "3/5")),
            element("texte", "texte", "critique",
                    ("1/4", "1/2", "3/4", "3/5")),
        ]))
        self.assertEqual(report["verdict"], "conforme")

    def test_decoratif_au_seuil_exact(self):
        # Part exactement 1/4 : élément conforme, mais avertissement global.
        margins = {"gauche": "1/4", "droite": "0", "haut": "0", "bas": "0"}
        report = evaluate_safe_zones(request(
            [element("d", "decor", "decoratif", ("0", "1/4", "1", "1/2"))],
            profile="marges_declarees", declared_margins=margins))
        self.assertEqual(report["elements"][0]["part_recouverte"], "1/4")
        self.assertEqual(report["elements"][0]["verdict"], "conforme")
        self.assertEqual(report["verdict"], "conforme_avec_avertissements")

    def test_troncature_avertissements_signalee(self):
        elements = [
            element(f"d{i:02d}", "decor", "decoratif",
                    ("3/4", f"{500 + i}/1000", "1", f"{501 + i}/1000"))
            for i in range(40)
        ]
        report = evaluate_safe_zones(request(elements))
        self.assertTrue(report["troncatures"]["avertissements_tronques"])
        self.assertEqual(len(report["avertissements"]), 32)
        self.assertGreater(report["troncatures"]["avertissements_total"], 32)

    def test_structures_geantes_refusees_avant_parcours(self):
        req = request([element()])
        req["elements"] = [element()] * 10_000
        with self.assertRaises(SafeZoneQcError) as ctx:
            evaluate_safe_zones(req)
        self.assertEqual(ctx.exception.code, "TROP_ELEMENTS")
        req = request([element()])
        req["profile"] = "x" * 10_000
        with self.assertRaises(SafeZoneQcError) as ctx:
            evaluate_safe_zones(req)
        self.assertEqual(ctx.exception.code, "TEXTE_TROP_LONG")

    def test_sortie_mutee_sans_effet_sur_appel_suivant(self):
        req = vertical_a_revoir()
        first = evaluate_safe_zones(req)
        first["elements"].clear()
        first["verdict"] = "conforme"
        second = evaluate_safe_zones(req)
        self.assertEqual(second["verdict"], "non_conforme")
        self.assertEqual(len(second["elements"]), 2)


if __name__ == "__main__":
    unittest.main()
