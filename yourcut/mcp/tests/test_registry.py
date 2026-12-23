"""Tests du registre canonique gelé yourcut.* (P0-7 / P0-9 strict)."""

import json
import pathlib
import unittest

from yourcut.mcp import registry
from yourcut.mcp.registry import (
    ALIAS, ENTREES, Entree, compteur, resoudre_alias,
    valider_enregistrement, valider_matrice, valider_registre,
    valider_serveur_reel,
)

RACINE = pathlib.Path(__file__).resolve().parents[3]


def lignes_matrice():
    lignes = []
    for chemin in sorted(
            (RACINE / "docs/catalogue/agents").glob("agent-*.json")):
        data = json.loads(chemin.read_text(encoding="utf-8"))
        lignes += data if isinstance(data, list) else data.get(
            "features", data.get("entries", []))
    return lignes


class RegistreTest(unittest.TestCase):
    def test_coeur_72_exact(self):
        c = compteur()
        self.assertEqual(c["formule"], "72 = 38 + 12 + 19 + 1 + 2")
        self.assertEqual(c["coeur"], 72)
        self.assertEqual(c["zones"], {"base": 38, "ad": 12, "e": 19,
                                       "normalisation": 1, "h": 2})
        # Honnêteté : 72 gelés, 34/34 canoniques branchés depuis
        # publish_* (paquet local + refus sans connecteur, aucune
        # publication réelle) ; transition/keyframe branchés en base
        # (35 base, 3 déclarés historiques voice/render/export).
        self.assertEqual(c["branche_reel"], 85)  # + 5 hors I + 6 SoundCraft + 2 texte
        self.assertEqual(c["branche_base"], 38)
        self.assertEqual(c["branche_canonique"], 34)
        self.assertEqual(c["declare_non_branche"], 0)
        self.assertEqual(c["canonique_non_enregistre"], 0)
        self.assertLessEqual(c["total_max_possible"], c["plafond_dur"])

    def test_registre_coherent_sans_doublon(self):
        self.assertEqual(valider_registre(), [])
        noms = [e.nom for e in ENTREES]
        self.assertEqual(len(noms), len(set(noms)))

    def test_base_38_egale_serveur_reel(self):
        self.assertEqual(valider_serveur_reel(), [])

    def test_hors_coeur_jamais_dans_les_72(self):
        hors = [e for e in ENTREES if not e.coeur]
        self.assertEqual(len(hors), 30)  # I5 + K2 + système2 + collab13 + audio6 + texte2
        # Budget I plein (5/5) branché hors cœur : music + 3 QA
        # P0-3 + asset_scene_list P2-9.
        self.assertEqual([e.nom for e in hors if e.registered],
                         ["music_analyze", "qa_sync",
                          "qa_freeze_check",
                          "qa_contact_sheet_generate",
                          "asset_scene_list",
                          "audio_session_get", "audio_plugin_list",
                          "audio_command_list",
                          "audio_session_create",
                          "audio_session_update",
                          "audio_bounce_create",
                          "text_list", "text_get"])

    def test_gel_enregistrement(self):
        self.assertTrue(
            valider_enregistrement("yourcut.publish_metric_get"))
        self.assertTrue(valider_enregistrement("yourcut.qa_check"))
        self.assertTrue(valider_enregistrement("yourcut.publish_list"))
        self.assertTrue(valider_enregistrement("yourcut.project_create"))
        self.assertTrue(valider_enregistrement("yourcut.invente_get"))
        self.assertTrue(valider_enregistrement("yourcut.project_open"))
        self.assertTrue(valider_enregistrement("yourcut.publish_metrics_get"))

    def test_alias_jamais_outil(self):
        noms = {e.nom for e in ENTREES}
        self.assertTrue(set(ALIAS).isdisjoint(noms))
        self.assertEqual(resoudre_alias("yourcut.project_open"),
                         ("yourcut.project_get", {}))
        self.assertEqual(resoudre_alias("yourcut.export_h264"),
                         ("yourcut.render_create",
                          {"video_codec": "h264"}))
        self.assertIsNone(resoudre_alias("yourcut.qa_check"))

    def test_noms_geles_decisions(self):
        noms = {e.nom for e in ENTREES}
        for attendu in ("color_scope_list", "lut_diff_get",
                        "color_match_apply", "audio_meter_list",
                        "audio_ducking_create",
                        "audio_dialogue_restore_create", "template_list",
                        "template_render_create", "publish_metric_get",
                        "audio_normalize_create", "captions_generate",
                        "voice_synthesize"):
            self.assertIn(attendu, noms)
        self.assertNotIn("publish_metrics_get", noms)
        self.assertFalse(any(n.endswith("_plan") for n in noms
                             if n not in {e.nom for e in ENTREES
                                          if e.zone == "base"}))

    def test_anti_doublon_detecte(self):
        doublon = ENTREES + (ENTREES[0],)
        self.assertTrue(any(e.startswith("doublon_exact")
                            for e in valider_registre(doublon)))
        quasi = ENTREES + (Entree("list_project", "hors_k", "candidat_hors_coeur",
                                  registry.READ, "K"),)
        erreurs = valider_registre(quasi)
        self.assertTrue(any(e.startswith("quasi_homonyme")
                            for e in erreurs), erreurs)
        mauvais_verbe = ENTREES + (Entree(
            "audio_dialogue_restore", "h", "canonique",
            registry.WRITE, "H"),)
        erreurs = valider_registre(mauvais_verbe)
        self.assertTrue(any("restore_non_archive" in e
                            or "alias_masque" in e for e in erreurs),
                        erreurs)


class MatriceStricteTest(unittest.TestCase):
    def test_matrice_reelle_compteur_strict(self):
        rapport = valider_matrice(lignes_matrice())
        self.assertEqual(rapport["erreurs"], [])
        self.assertTrue(rapport["ok"])
        self.assertEqual(rapport["lignes"], 1320)
        # Vague 5 : matrice MD/JSON réconciliée sans perte
        # (57 écarts rétro-portés, preuves ajoutées jamais écrasées).
        # Vague 6 : +38 promotions sur preuve exécutée par ligne
        # (harnais docs/catalogue/vague6/, 33 -> 71 prouvées).
        # Vague 7 : +71 promotions (harnais docs/catalogue/vague7/,
        # 71 -> 142 prouvées, 5 candidates non prouvées dites).
        # Vague 8 : +34 promotions (harnais docs/catalogue/vague8/,
        # 142 -> 176 prouvées, 7 candidates non prouvées dites).
        # Vague 9 : +77 promotions (harnais docs/catalogue/vague9/,
        # 176 -> 253 prouvées, 22 candidates non prouvées dites).
        # Vague 10 : +95 promotions (harnais docs/catalogue/vague10/,
        # 253 -> 348 prouvées, 7 candidates non prouvées dites) +
        # heartbeat honnête et cap lanceur SoundCraft.
        self.assertEqual(rapport["compteur"]["prouvees_ia"], 348)
        self.assertEqual(rapport["compteur"]["matrice_statuts"], {
            "a_creer": 282, "codee_non_prouvee": 556,
            "disponible_prouvee_ia": 348,
            "materiel_cloud_licence": 52, "moteur_separe": 82})

    def test_prouvees_ids_exactes(self):
        ids = sorted(r["id"] for r in lignes_matrice()
                     if r["status"] == "disponible_prouvee_ia")
        self.assertEqual(ids, [1, 2, 3, 7, 11, 14, 25, 26, 31, 35, 36, 38,
                               41, 43, 44, 45, 46, 52, 54, 55, 60, 73, 74,
                               78, 80, 81, 82, 83, 84, 85, 86, 88, 90, 91,
                               111, 115, 116, 117, 118, 119, 120, 121, 127,
                               128, 135, 136, 137, 138, 139, 140, 141, 142,
                               147, 148, 149, 167, 182, 183, 184, 185, 187,
                               188, 189, 190, 191, 192, 193, 194, 200, 201,
                               202, 203, 204, 205, 206, 208, 216, 218, 222,
                               228, 229, 230, 231, 233, 234, 239, 282, 285,
                               288, 289, 311, 312, 313, 315, 316, 324, 325,
                               336, 344, 345, 346, 347, 352, 353, 354, 355,
                               375, 376, 377, 380, 385, 386, 387, 388, 389,
                               390, 393, 394, 412, 414, 417, 418, 422, 423,
                               427, 428, 430, 431, 432, 434, 435, 442, 452,
                               453, 455, 457, 459, 466, 467, 468, 469, 470,
                               471, 481, 485, 486, 487, 488, 489, 490, 492,
                               494, 495, 496, 497, 500, 501, 502, 503, 504,
                               505, 506, 507, 508, 509, 510, 511, 512, 513,
                               514, 515, 516, 517, 518, 520, 521, 523, 524,
                               525, 526, 527, 528, 529, 530, 531, 537, 544,
                               545, 546, 547, 549, 550, 552, 553, 558, 564,
                               565, 571, 574, 575, 584, 585, 587, 588, 591,
                               592, 617, 618, 619, 623, 638, 639, 652, 656,
                               657, 666, 667, 668, 683, 684, 701, 702, 703,
                               704, 705, 707, 768, 792, 794, 795, 796, 799,
                               803, 804, 805, 807, 811, 812, 813, 814, 815,
                               816, 817, 818, 819, 820, 821, 822, 823, 824,
                               826, 827, 828, 832, 837, 839, 840, 841, 842,
                               844, 847, 849, 850, 851, 852, 853, 855, 856,
                               858, 860, 862, 863, 864, 866, 867, 868, 870,
                               871, 875, 877, 878, 879, 880, 881, 882, 883,
                               885, 886, 888, 889, 890, 904, 905, 906, 907,
                               908, 912, 916, 921, 922, 923, 926, 927, 928,
                               983, 998, 1006, 1007, 1008, 1009, 1010,
                               1019, 1044, 1064, 1069, 1074, 1075, 1088,
                               1132, 1143, 1152, 1153, 1154, 1155, 1156,
                               1157, 1158, 1198, 1199, 1200, 1210, 1211,
                               1226, 1233, 1242, 1243, 1244, 1245, 1246,
                               1247, 1249, 1250, 1251, 1256, 1257, 1259,
                               1315, 1316])

    def test_survente_detectee(self):
        for outil in ("yourcut.collab_member_list",  # candidat hors cœur
                      "yourcut.project_open",       # alias
                      "yourcut.marketplace_item_list",  # candidat hors cœur
                      "yourcut.invente_get"):       # inconnu
            rapport = valider_matrice([{
                "id": 9999, "status": "disponible_prouvee_ia",
                "ai_tool": outil}])
            self.assertFalse(rapport["ok"], outil)
            self.assertTrue(any(e.startswith("prouvee_sur_vendue")
                                for e in rapport["erreurs"]), outil)

    def test_id_doublon_detecte(self):
        ligne = {"id": 1, "status": "a_creer", "ai_tool": "ui_only"}
        rapport = valider_matrice([ligne, dict(ligne)])
        self.assertFalse(rapport["ok"])


if __name__ == "__main__":
    unittest.main()
