"""Tests du contrat QC déclaratif de miniature (logique pure)."""

from __future__ import annotations

import copy
import json
import unittest
from fractions import Fraction

from yourcut.catalogue.thumbnail_qc_sim.fixtures import (
    exemple_a_revoir,
    exemple_valide,
)
from yourcut.catalogue.thumbnail_qc_sim.qc import (
    ThumbnailQcContractError,
    contraste_recalcule,
    controler_miniature,
)


def r(num: int, den: int) -> dict:
    return {"numerator": num, "denominator": den}


class TestCalculs(unittest.TestCase):
    def test_fixture_valide_sans_ecart(self) -> None:
        res = controler_miniature(exemple_valide())
        self.assertEqual(res["verdict"]["code"],
                         "aucun_ecart_detecte_sur_valeurs_declarees")
        self.assertEqual(res["avertissements"]["total"], 0)
        self.assertIs(res["applique"], False)
        self.assertEqual(res["mode"], "proposition_revue_seulement")
        self.assertEqual(res["prediction_performance"], "aucune")
        self.assertEqual(res["confiance"], "declare_non_verifie")

    def test_dimensions_et_echelle_exactes(self) -> None:
        res = controler_miniature(exemple_valide())
        self.assertEqual(res["dimensions"]["ratio"], "16/9")
        self.assertEqual(res["affichage_cible"]["echelle_largeur"], "1/4")
        self.assertEqual(res["affichage_cible"]["ecart_ratio_relatif"], "0/1")

    def test_contraste_wcag_connu(self) -> None:
        # Noir/blanc = 21, blanc/blanc = 1, #767676 sur blanc ≈ 4.54.
        self.assertEqual(contraste_recalcule((0, 0, 0), (255, 255, 255)),
                         Fraction(21))
        self.assertEqual(contraste_recalcule((255, 255, 255), (255, 255, 255)),
                         Fraction(1))
        self.assertEqual(contraste_recalcule((118, 118, 118), (255, 255, 255)),
                         Fraction("4.5422"))
        # Symétrie.
        self.assertEqual(contraste_recalcule((10, 20, 30), (200, 210, 220)),
                         contraste_recalcule((200, 210, 220), (10, 20, 30)))

    def test_aires_et_stats_texte(self) -> None:
        res = controler_miniature(exemple_valide())
        titre = res["elements"][0]
        self.assertEqual(titre["aire"], "1/10")
        self.assertEqual(titre["texte_stats"],
                         {"mots": 2, "caracteres": 13,
                          "caracteres_sans_espaces": 12, "mot_plus_long": 7})
        self.assertEqual(titre["contraste"]["recalcule"], "21/1")
        self.assertEqual(titre["contraste"]["ecart_declare"], "0/1")
        self.assertIs(titre["contraste"]["seuil_atteint"], True)
        self.assertEqual(res["totaux"]["mots_total"], 2)
        self.assertEqual(res["totaux"]["elements_par_role"],
                         {"texte": 1, "sujet": 1, "decor": 1})

    def test_texte_jamais_echoe(self) -> None:
        res = controler_miniature(exemple_valide())
        self.assertNotIn("ENFIN", json.dumps(res, ensure_ascii=False))

    def test_fixture_a_revoir(self) -> None:
        res = controler_miniature(exemple_a_revoir())
        self.assertEqual(res["verdict"]["code"], "revue_recommandee")
        codes = {a["code"] for a in res["avertissements"]["liste"]}
        self.assertIn("CONTRASTE_TEXTE_FAIBLE", codes)
        self.assertIn("TROP_DE_MOTS", codes)
        self.assertTrue(res["recommandations_revue"]["liste"])

    def test_chevauchement_exact(self) -> None:
        entree = exemple_valide()
        entree["elements"] = [
            {"id": "a", "role": "sujet",
             "boite": {"x": r(0, 1), "y": r(0, 1),
                       "largeur": r(1, 2), "hauteur": r(1, 2)},
             "couleur_dominante": {"r": 255, "g": 255, "b": 255}},
            {"id": "b", "role": "sujet",
             "boite": {"x": r(1, 4), "y": r(1, 4),
                       "largeur": r(1, 2), "hauteur": r(1, 2)},
             "couleur_dominante": {"r": 255, "g": 255, "b": 255}},
        ]
        res = controler_miniature(entree)
        chev = res["chevauchements"]["liste"]
        self.assertEqual(len(chev), 1)
        self.assertEqual(chev[0]["aire"], "1/16")
        self.assertEqual(chev[0]["ratio_plus_petite_boite"], "1/4")
        codes = {a["code"] for a in res["avertissements"]["liste"]}
        self.assertIn("CHEVAUCHEMENT_SUJET_SUJET", codes)
        self.assertIn("AUCUN_TEXTE_DECLARE", codes)
        # L'info seule ne dégrade pas au-delà du mineur présent.
        self.assertEqual(res["verdict"]["code"], "a_verifier")

    def test_boites_tangentes_sans_chevauchement(self) -> None:
        entree = exemple_valide()
        entree["elements"] = [
            {"id": "a", "role": "decor",
             "boite": {"x": r(0, 1), "y": r(0, 1),
                       "largeur": r(1, 2), "hauteur": r(1, 1)},
             "couleur_dominante": {"r": 0, "g": 0, "b": 0}},
            {"id": "b", "role": "decor",
             "boite": {"x": r(1, 2), "y": r(0, 1),
                       "largeur": r(1, 2), "hauteur": r(1, 1)},
             "couleur_dominante": {"r": 9, "g": 9, "b": 9}},
        ]
        res = controler_miniature(entree)
        self.assertEqual(res["chevauchements"]["total"], 0)

    def test_ecart_contraste_declare(self) -> None:
        entree = exemple_valide()
        entree["elements"][0]["contraste_declare"] = r(10, 1)
        res = controler_miniature(entree)
        codes = {(a["code"], a["niveau"])
                 for a in res["avertissements"]["liste"]}
        self.assertIn(("ECART_CONTRASTE_DECLARE", "majeur"), codes)
        self.assertEqual(
            res["elements"][0]["contraste"]["ecart_declare"], "11/1")

    def test_profil_strict_plus_exigeant(self) -> None:
        entree = exemple_valide()
        # #767676 sur blanc : 4.5422 >= 4.5 (standard) mais < 7 (strict).
        entree["elements"][0]["couleur_texte"] = {"r": 118, "g": 118, "b": 118}
        entree["elements"][0]["couleur_fond_local"] = {
            "r": 255, "g": 255, "b": 255}
        del entree["elements"][0]["contraste_declare"]
        standard = controler_miniature(copy.deepcopy(entree))
        self.assertEqual(standard["verdict"]["code"],
                         "aucun_ecart_detecte_sur_valeurs_declarees")
        entree["profil"] = "strict"
        strict = controler_miniature(entree)
        self.assertEqual(strict["verdict"]["code"], "revue_recommandee")

    def test_texte_petit_affichage(self) -> None:
        entree = exemple_valide()
        entree["affichage_cible"] = {"largeur_px": 160, "hauteur_px": 90}
        entree["elements"][0]["boite"]["hauteur"] = r(1, 20)  # 4.5 px cible
        res = controler_miniature(entree)
        codes = {(a["code"], a["niveau"])
                 for a in res["avertissements"]["liste"]}
        self.assertIn(("TEXTE_PETIT_AFFICHAGE", "majeur"), codes)

    def test_deformation_et_agrandissement(self) -> None:
        entree = exemple_valide()
        entree["affichage_cible"] = {"largeur_px": 2560, "hauteur_px": 720}
        res = controler_miniature(entree)
        codes = {a["code"] for a in res["avertissements"]["liste"]}
        self.assertIn("DEFORMATION_RATIO", codes)
        self.assertIn("AGRANDISSEMENT_AFFICHAGE", codes)

    def test_promesse_dans_texte_signalee_sans_echo(self) -> None:
        entree = exemple_valide()
        entree["elements"][0]["texte"] = "RESULTAT GARANTI"
        res = controler_miniature(entree)
        codes = {a["code"] for a in res["avertissements"]["liste"]}
        self.assertIn("PROMESSE_DANS_TEXTE", codes)
        self.assertNotIn("GARANTI", json.dumps(res))

    def test_troncature_chevauchements_signalee(self) -> None:
        entree = exemple_valide()
        entree["elements"] = [
            {"id": f"d{i:02d}", "role": "decor",
             "boite": {"x": r(i, 100), "y": r(0, 1),
                       "largeur": r(1, 2), "hauteur": r(1, 1)},
             "couleur_dominante": {"r": i, "g": 0, "b": 0}}
            for i in range(24)
        ]
        res = controler_miniature(entree)
        chev = res["chevauchements"]
        self.assertEqual(chev["total"], 24 * 23 // 2)
        self.assertEqual(chev["affiches"], 50)
        self.assertIs(chev["tronque"], True)

    def test_texte_duplique_info(self) -> None:
        entree = exemple_valide()
        doublon = copy.deepcopy(entree["elements"][0])
        doublon["id"] = "titre-bis"
        doublon["boite"] = {"x": r(1, 20), "y": r(2, 5),
                            "largeur": r(1, 2), "hauteur": r(1, 5)}
        entree["elements"].append(doublon)
        res = controler_miniature(entree)
        codes = {(a["code"], a["niveau"], a["element_id"])
                 for a in res["avertissements"]["liste"]}
        self.assertIn(("TEXTE_DUPLIQUE", "info", "titre-bis"), codes)
        self.assertEqual(res["verdict"]["code"],
                         "aucun_ecart_detecte_sur_valeurs_declarees")

    def test_troncature_avertissements_signalee(self) -> None:
        entree = exemple_valide()
        entree["elements"] = [
            {"id": f"t{i:02d}", "role": "texte",
             "boite": {"x": r(i % 6, 6), "y": r(i // 6, 4),
                       "largeur": r(1, 7), "hauteur": r(1, 5)},
             "texte": "RESULTAT GARANTI POUR TOUT LE MONDE ICI",
             "couleur_texte": {"r": 90, "g": 90, "b": 90},
             "couleur_fond_local": {"r": 110, "g": 110, "b": 110}}
            for i in range(24)
        ]
        res = controler_miniature(entree)
        avert = res["avertissements"]
        self.assertGreater(avert["total"], 50)
        self.assertEqual(avert["affiches"], 50)
        self.assertIs(avert["tronque"], True)
        # Le verdict est calculé avant troncature de l'affichage.
        self.assertEqual(res["verdict"]["code"], "revue_recommandee")

    def test_idempotence_non_mutation_json(self) -> None:
        entree = exemple_a_revoir()
        copie = copy.deepcopy(entree)
        premier = controler_miniature(entree)
        second = controler_miniature(entree)
        self.assertEqual(premier, second)
        self.assertEqual(entree, copie)
        json.dumps(premier, ensure_ascii=False)  # sérialisable


class TestRefus(unittest.TestCase):
    def assertRefus(self, entree: object, code: str) -> None:
        with self.assertRaises(ThumbnailQcContractError) as ctx:
            controler_miniature(entree)
        self.assertEqual(ctx.exception.code, code)

    def test_entree_non_objet(self) -> None:
        for mauvaise in (None, [], "x", 42, True):
            self.assertRefus(mauvaise, "TYPE_INVALID")

    def test_schema_et_espace_et_profil(self) -> None:
        entree = exemple_valide()
        entree["schema_version"] = "thumbnail-qc-sim/2"
        self.assertRefus(entree, "SCHEMA_VERSION_UNSUPPORTED")
        entree = exemple_valide()
        entree["espace_couleur"] = "display_p3"
        self.assertRefus(entree, "COLOR_SPACE_UNSUPPORTED")
        entree = exemple_valide()
        entree["profil"] = "permissif"
        self.assertRefus(entree, "PROFILE_UNKNOWN")

    def test_champ_inconnu_et_manquant(self) -> None:
        entree = exemple_valide()
        entree["note_libre"] = "x"
        self.assertRefus(entree, "UNKNOWN_FIELD")
        entree = exemple_valide()
        del entree["fond"]
        self.assertRefus(entree, "MISSING_FIELD")
        entree = exemple_valide()
        entree["elements"][1]["texte"] = "interdit pour un sujet"
        self.assertRefus(entree, "UNKNOWN_FIELD")

    def test_champs_interdits_nommes(self) -> None:
        for cle in ("path", "image_path", "url", "generate_image",
                    "auto_fix", "apply_correction", "ctr_prediction",
                    "vues_garanties", "prediction_clics", "token",
                    "email", "face_id", "performance_score",
                    "publish_now", "upload", "render_final"):
            entree = exemple_valide()
            entree[cle] = "x"
            self.assertRefus(entree, "FORBIDDEN_FIELD")
        # Imbriqué aussi.
        entree = exemple_valide()
        entree["elements"][0]["modifier_auto"] = True
        self.assertRefus(entree, "FORBIDDEN_FIELD")

    def test_booleens_et_flottants_refuses(self) -> None:
        entree = exemple_valide()
        entree["dimensions"]["largeur_px"] = True
        self.assertRefus(entree, "BOOLEAN_NOT_ALLOWED")
        entree = exemple_valide()
        entree["dimensions"]["largeur_px"] = 1280.0
        self.assertRefus(entree, "FLOAT_NOT_ALLOWED")
        entree = exemple_valide()
        entree["elements"][0]["boite"]["x"] = 0.05
        self.assertRefus(entree, "TYPE_INVALID")
        entree = exemple_valide()
        entree["elements"][0]["couleur_texte"]["r"] = "255"
        self.assertRefus(entree, "TYPE_INVALID")

    def test_dimensions_bornees(self) -> None:
        for mauvaise in (0, 15, 7681, -1280):
            entree = exemple_valide()
            entree["dimensions"]["largeur_px"] = mauvaise
            self.assertRefus(entree, "DIMENSION_OUT_OF_RANGE")

    def test_couleur_bornee(self) -> None:
        entree = exemple_valide()
        entree["fond"]["couleur"]["r"] = 256
        self.assertRefus(entree, "COMPONENT_OUT_OF_RANGE")

    def test_boite_hors_cadre_et_degeneree(self) -> None:
        entree = exemple_valide()
        entree["elements"][0]["boite"]["x"] = r(3, 4)  # 3/4 + 1/2 > 1
        self.assertRefus(entree, "BOX_OUT_OF_FRAME")
        entree = exemple_valide()
        entree["elements"][0]["boite"]["largeur"] = r(0, 1)
        self.assertRefus(entree, "BOX_DEGENERATE")
        entree = exemple_valide()
        entree["elements"][0]["boite"]["y"] = r(3, 2)
        self.assertRefus(entree, "RATIONAL_OUT_OF_RANGE")

    def test_rationnel_borne(self) -> None:
        entree = exemple_valide()
        entree["elements"][0]["boite"]["x"] = r(1, 0)
        self.assertRefus(entree, "RATIONAL_OUT_OF_RANGE")
        entree = exemple_valide()
        entree["elements"][0]["boite"]["x"] = r(1, 10001)
        self.assertRefus(entree, "RATIONAL_OUT_OF_RANGE")
        entree = exemple_valide()
        entree["elements"][0]["contraste_declare"] = r(22, 1)
        self.assertRefus(entree, "RATIONAL_OUT_OF_RANGE")

    def test_doublons(self) -> None:
        entree = exemple_valide()
        entree["elements"][1]["id"] = "titre"
        self.assertRefus(entree, "DUPLICATE_ID")
        entree = exemple_valide()
        entree["elements"][2]["boite"] = copy.deepcopy(
            entree["elements"][1]["boite"])
        self.assertRefus(entree, "DUPLICATE_BOX")

    def test_role_ferme(self) -> None:
        entree = exemple_valide()
        entree["elements"][0]["role"] = "visage"
        # « visage » est une valeur, pas une clé : refus par rôle fermé.
        self.assertRefus(entree, "ROLE_UNKNOWN")

    def test_texte_borne_sans_echo_en_erreur(self) -> None:
        cas = [
            ("", "TEXT_EMPTY"),
            ("X" * 81, "TEXT_TOO_LONG"),
            (" MOT", "TEXT_FORMAT"),
            ("DEUX  ESPACES", "TEXT_FORMAT"),
            ("SAUT\nLIGNE", "TEXT_CONTROL_CHAR"),
            ("VOIR https://exemple.invalid", "TEXT_FORBIDDEN_PATTERN"),
            ("/chemin/secret", "TEXT_FORBIDDEN_PATTERN"),
            ("DOSSIER\\SECRET", "TEXT_FORBIDDEN_PATTERN"),
            ("VOIR WWW.EXEMPLE.INVALID", "TEXT_FORBIDDEN_PATTERN"),
        ]
        for texte, code in cas:
            entree = exemple_valide()
            entree["elements"][0]["texte"] = texte
            with self.assertRaises(ThumbnailQcContractError) as ctx:
                controler_miniature(entree)
            self.assertEqual(ctx.exception.code, code)
            if texte.strip():
                self.assertNotIn(texte.strip(), str(ctx.exception))

    def test_id_chemin_refuse(self) -> None:
        entree = exemple_valide()
        entree["elements"][0]["id"] = "../titre"
        self.assertRefus(entree, "PATH_LIKE_ID")

    def test_elements_bornes(self) -> None:
        entree = exemple_valide()
        entree["elements"] = []
        self.assertRefus(entree, "EMPTY_LIST")
        entree = exemple_valide()
        entree["elements"] = entree["elements"] * 9  # 27 > 24
        self.assertRefus(entree, "LIMIT_EXCEEDED")

    def test_sous_classes_refusees(self) -> None:
        class MonEntier(int):
            pass

        class MonDict(dict):
            pass

        entree = exemple_valide()
        entree["dimensions"]["largeur_px"] = MonEntier(1280)
        self.assertRefus(entree, "TYPE_INVALID")
        entree = exemple_valide()
        entree["elements"] = tuple(entree["elements"])  # type: ignore[assignment]
        self.assertRefus(entree, "TYPE_INVALID")
        self.assertRefus(MonDict(exemple_valide()), "TYPE_INVALID")

    def test_profondeur_excessive(self) -> None:
        imbrique: object = "x"
        for _ in range(15):
            imbrique = {"a": imbrique}
        entree = exemple_valide()
        entree["fond"] = imbrique  # type: ignore[assignment]
        self.assertRefus(entree, "LIMIT_EXCEEDED")


if __name__ == "__main__":
    unittest.main()
