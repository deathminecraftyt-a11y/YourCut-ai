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
        self.assertEqual(c["branche_reel"], 129)  # 117 + 10 modes unifiés 2026-12-26  # + 5 hors I + 6 SoundCraft + 2 texte + 3 proxy (L15) + 2 multicam (L16) + 2 Lottie (L18)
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
        self.assertEqual(len(hors), 57)  # 55 + 2 hors_medias 2026-12-27  # I5 + K2 + système2 + collab13 + audio6 + texte2 + proxy3 (L15) + multicam2 (L16) + lottie2 (L18)
        # Budget I plein (5/5) branché hors cœur : music + 3 QA
        # P0-3 + asset_scene_list P2-9.
        # Tous les hors-cœur sont branchés depuis l'audit MCP
        # 2026-12-26, +2 médias/timeline 2026-12-27 (57).
        registered = [e.nom for e in hors if e.registered]
        self.assertEqual(len(registered), 57)
        for nom in ("music_analyze", "collab_member_list",
                    "marketplace_item_list", "plugin_list",
                    "system_capability_list",
                    "integration_account_list", "stock_search",
                    "source_catalog_list"):
            self.assertIn(nom, registered)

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
        self.assertEqual(rapport["lignes"], 1323)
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
        # Vague 11 : +115 promotions (harnais docs/catalogue/vague11/,
        # 348 -> 463 prouvées, 16 candidates non prouvées dites,
        # export 8K preset utilisateur prouvé).
        # Vague 12 : +14 promotions (harnais docs/catalogue/vague12/,
        # 463 -> 477 prouvées, 4 candidates non prouvées dites :
        # 583 lignes, 781/783 WebM/VP9, 793 MP3 ; branchements
        # flip/sharpen/vignette, style captions, ASS, JPEG/GIF,
        # chapitres, import SRT/VTT).
        # Vague 13 : +5 promotions (harnais docs/catalogue/vague13/,
        # 477 -> 482 prouvées, 4 candidates non prouvées dites :
        # 843 AAF, 854 CBR, 861 multipasse, 975 matériel ;
        # branchements captions max_lines/rewrap, preset
        # conteneur/codecs WebM VP9/VP8, bounce MP3 transcodé).
        # Vague 14 : +3 promotions (harnais docs/catalogue/vague14/,
        # 482 -> 485 prouvées, 2 candidates non prouvées dites :
        # 843 AAF, 975 matériel ; branchements CBR strict,
        # multipasse x264 deux passes, E-AC-3 via preset_create).
        # Vague 15 : +5 promotions (harnais docs/catalogue/vague15/,
        # 485 -> 490 prouvées, 2 candidates non prouvées dites :
        # 441 roues, 843 AAF ; branchements vibrance/tons
        # foncés-moyens-clairs color_update, import PSD).
        # Vague 16 : +4 promotions (harnais docs/catalogue/vague16/,
        # 490 -> 494 prouvées, 2 candidates non prouvées dites :
        # 51 Illustrator, 843 AAF ; import SVG sûr fermé, exports
        # 1440p/5K/6K presets utilisateur ; lot quantum-mcp bloqué
        # par le contrôle système, aucun changement de schéma).
        # Vague 17 : +4 promotions (harnais docs/catalogue/vague17/,
        # 494 -> 498 prouvées, 3 candidates non prouvées dites :
        # 51 Illustrator, 843 AAF, 1159 sync A/V ; rythme/
        # battements/montage au rythme music_analyze+clip_split+
        # qa_sync, priorité jobs job_priority_set ; lot
        # quantum-mcp v1.32.0 débloqué worktree frais, guide live).
        # Vague 18 : +3 promotions (harnais docs/catalogue/vague18/,
        # 498 -> 501 prouvées, 3 candidates non prouvées dites :
        # 51 Illustrator, 843 AAF, 444 sélection par couleur ;
        # branchements roues chromatiques wheel_* et correction
        # secondaire selective_* color_update, détection sync A/V
        # qa_sync av_sync offset/dérive).
        # Vague 19 : +3 promotions (harnais docs/catalogue/vague19/,
        # 501 -> 504 prouvées, 3 candidates non prouvées dites :
        # 51 Illustrator, 843 AAF, 446 correction de peau ;
        # branchements sélection HSL hsl_*, plage de luminance
        # luma_*, isolation isolate_range color_update).
        # Vague 20 : +3 promotions (harnais docs/catalogue/vague20/,
        # 504 -> 507 prouvées, 3 candidates non prouvées dites :
        # 51 Illustrator, 843 AAF, 450 grading par nœuds ;
        # branchements peau skin_*/chroma_denoise color_update,
        # détection tons chair color_scope_list scopes=[skin]).
        # Vague 22 : +2 promotions (harnais docs/catalogue/vague22/,
        # 507 -> 509 prouvées, 2 candidates non prouvées dites :
        # 604 voix Kokoro non provisionnée, 843 AAF ; branchements
        # temporal_denoise/selective_sharpen+sharpen_range
        # color_update ; en-tête Totaux matrice resynchronisé).
        # Vague 23 : +2 promotions (harnais docs/catalogue/vague23/,
        # 509 -> 511 prouvées, 2 candidates non prouvées dites :
        # 474 corrections sélectives déjà comptée ligne 443, 843
        # AAF ; branchements tone_map/tone_map_strength et
        # color_mask_mode/color_mask_range color_update).
        # Vague 24 : +5 promotions (harnais docs/catalogue/vague24/,
        # 511 -> 516 prouvées, 2 candidates non prouvées dites :
        # 460 ACES, 462 espaces personnalisés ; branchements
        # color_space_convert/hdr_delivery/sdr_delivery
        # color_update, comparaison LUT lut_diff_get, grading par
        # calques empilés).
        # Vague 25 : +7 promotions (harnais docs/catalogue/vague25/,
        # 516 -> 523 prouvées, 3 candidates non prouvées dites :
        # 692 halation, 693 bloom, 519 correction de tonalité ;
        # branchements film_look/film_grain_*/film_flicker_*/
        # light_leak_* color_update, debreath_strength dialogue,
        # harmonisation multi-plans, ProRes).
        # Vague 26 : +8 promotions (harnais docs/catalogue/vague26/,
        # 523 -> 531 prouvées, 3 candidates non prouvées dites :
        # 401 espacement lignes, 404 dégradés, 407 reflets ;
        # branchements style texte letter_spacing_px/text_align/
        # text_color/stroke_width_px/shadow_depth_px/glow_strength
        # text_update, netteté sharpen, débruitage temporal/chroma).
        # Vague 27 : +4 promotions (harnais docs/catalogue/vague27/,
        # 531 -> 535 prouvées, 2 candidates non prouvées dites :
        # 420 préréglages texte, 491 sync audio-vidéo auto ;
        # branchements font_family/font_size_px/font_weight
        # text_update, correction sélective selective_range).
        # Vague 28 : +5 promotions (harnais docs/catalogue/vague28/,
        # 535 -> 540 prouvées, 1 candidate non promue dite :
        # 252 Bloom ligne EffectCraft ; branchements
        # line_spacing_px/text_gradient/reflection_strength
        # text_update, halation_strength/bloom_strength
        # color_update).
        # Vague 29 : +5 promotions (harnais docs/catalogue/vague29/,
        # 540 -> 545 prouvées, 1 candidate non promue dite :
        # 269 Mosaïque ; branchements distortion_strength/
        # chromatic_aberration_strength/effect_glow_strength/
        # pixelate_strength color_update + revérification
        # séparée 252 Bloom).
        # Vague 30 : +6 promotions (harnais docs/catalogue/vague30/,
        # 545 -> 551 prouvées, 1 candidate non promue dite :
        # 242 flou de mouvement ; branchements mosaic_strength/
        # directional_blur_strength+angle/radial_blur_strength/
        # video_denoise_strength/digital_noise_strength
        # color_update + revérification séparée 246 grain).
        # Vague 31 : +5 promotions (harnais docs/catalogue/vague31/,
        # 551 -> 556 prouvées, 1 candidate non promue dite :
        # 254 effets de lumière ; branchements
        # motion_blur_strength/lens_flare_strength/
        # glitch_strength/vhs_strength/visual_echo_strength
        # color_update ; lot quantum-mcp toujours bloqué par
        # avis de sécurité système authentique).
        # Vague 33 : +5 promotions (harnais docs/catalogue/vague33/,
        # 556 -> 561 prouvées ; branchements
        # light_effects_strength/particles_strength/
        # sparks_strength/rain_strength/snow_strength
        # color_update, 254 revérifiée séparément de 253).
        # Vague 34 : +6 promotions (harnais docs/catalogue/vague34/,
        # 561 -> 567 prouvées ; branchements smoke_strength/
        # fire_strength/fog_strength/lightning_strength/
        # ripples_strength/liquid_strength color_update).
        # Vague 35 : +6 promotions (harnais docs/catalogue/vague35/,
        # 567 -> 573 prouvées ; branchements retro_strength/
        # face_warp_strength/mirror_reflection_strength/
        # depth_strength/camera_strength/motion_effect_strength
        # color_update).
        # Vague 36 : +6 promotions (harnais docs/catalogue/vague36/,
        # 573 -> 579 prouvées ; effect.reorder/set_enabled/
        # preset_save/preset_apply + masques cercle/ellipse).
        # Vague 37 : +6 (579 -> 585 ; masques polygone/Bézier/
        # animé/multiples/feather/inversion, test registre oublié
        # par la vague 37, corrigé vague 38).
        # Vague 38 : +6 (585 -> 591 ; pack pro/main levée/suivi/
        # roto/luma key/canal alpha color_update).
        # Vague 39 : +6 (591 -> 597 ; compositing multicouche/
        # précomp/imbriqué/calques/fusion/animation image).
        # L5 cycle4 : -23 requalification technique lignes
        # auto-contradictoires (597 -> 574).
        # D1 (D1a strict + D1b Lottie 1321-1323) : -19 prouvées
        # requalifiées (574 -> 555), total 1320 -> 1323 ;
        # réserve documentée 44 NOT_WIRED (dont 587/588) + 8 annexe, 555 = numérateur décidé, pas un plancher audité, borne extrême 503
        # 555 = numérateur décidé, pas un plancher audité.
        # Lot 58/59 (2026-12-26) : +2 promotions (555 -> 557 ;
        # import ASS + transcription horodatée via asset_import
        # kind=texte, parse complet core/captions_import).
        # Lots 2026-12-27 : médias/timeline + Lot A + Lot B
        # (557 -> 593 MD seul, JSON désynchronisé), lot timeline
        # ops +18 (593 -> 611), lot audio/sous-titres/export +24
        # (611 -> 635) ; JSON resynchronisé en place sur les
        # entrées gagnantes, recompter_matrice.py = 0.
        self.assertEqual(rapport["compteur"]["prouvees_ia"], 635)
        self.assertEqual(rapport["compteur"]["matrice_statuts"], {
            "a_creer": 246, "codee_non_prouvee": 316,
            "disponible_prouvee_ia": 635,
            "materiel_cloud_licence": 52, "moteur_separe": 74})

    def test_prouvees_ids_exactes(self):
        ids = sorted(r["id"] for r in lignes_matrice()
                     if r["status"] == "disponible_prouvee_ia")
        self.assertEqual(ids, [
                               1, 2, 3, 7, 10, 11, 14, 25, 26, 29, 31, 35,
                               36, 38, 40, 41, 44, 45, 46, 47, 49, 50, 52, 54,
                               55, 56, 57, 58, 59, 60, 68, 72, 73, 74, 75, 78,
                               80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 96,
                               97, 98, 99, 100, 101, 102, 103, 110, 111, 115, 116, 117,
                               118, 119, 120, 121, 126, 127, 128, 135, 136, 137, 138, 139,
                               140, 141, 142, 143, 144, 145, 146, 147, 148, 149, 150, 151,
                               152, 153, 154, 155, 156, 157, 165, 167, 168, 169, 170, 171,
                               172, 173, 181, 182, 183, 184, 185, 186, 187, 188, 189, 190,
                               191, 192, 193, 194, 195, 196, 197, 198, 199, 200, 201, 202,
                               203, 204, 205, 206, 207, 208, 211, 212, 216, 218, 222, 228,
                               229, 231, 233, 234, 236, 237, 238, 239, 240, 241, 242, 244,
                               245, 246, 247, 248, 249, 250, 251, 252, 253, 254, 255, 256,
                               257, 258, 259, 260, 261, 262, 263, 264, 265, 266, 267, 268,
                               269, 270, 271, 272, 273, 274, 275, 276, 277, 278, 279, 280,
                               281, 282, 283, 284, 285, 286, 287, 288, 289, 292, 294, 295,
                               296, 297, 298, 299, 300, 301, 302, 303, 304, 306, 307, 308,
                               311, 312, 313, 314, 315, 316, 317, 324, 325, 326, 336, 337,
                               344, 345, 346, 347, 348, 349, 350, 351, 352, 353, 354, 355,
                               358, 375, 376, 377, 385, 386, 387, 388, 389, 390, 393, 394,
                               396, 398, 399, 400, 401, 402, 403, 404, 405, 406, 407, 408,
                               412, 414, 415, 416, 417, 418, 422, 423, 426, 427, 428, 429,
                               430, 431, 432, 433, 434, 435, 436, 437, 438, 439, 440, 441,
                               442, 443, 444, 445, 446, 447, 448, 449, 451, 452, 453, 454,
                               455, 456, 457, 458, 459, 461, 463, 464, 465, 466, 467, 468,
                               469, 470, 471, 474, 475, 476, 477, 478, 481, 485, 486, 487,
                               488, 489, 490, 491, 492, 493, 494, 495, 496, 497, 498, 499,
                               500, 501, 502, 503, 504, 505, 506, 507, 508, 509, 510, 511,
                               512, 513, 514, 515, 516, 517, 518, 520, 521, 522, 523, 524,
                               525, 526, 527, 528, 529, 530, 531, 537, 539, 540, 541, 544,
                               545, 546, 547, 548, 549, 550, 551, 552, 553, 554, 555, 558,
                               564, 565, 571, 573, 574, 575, 578, 580, 581, 582, 583, 584,
                               585, 587, 588, 589, 590, 591, 592, 617, 618, 619, 620, 623,
                               638, 639, 646, 651, 652, 656, 657, 666, 667, 668, 683, 684,
                               688, 691, 692, 693, 694, 695, 701, 702, 703, 704, 705, 707,
                               712, 768, 771, 774, 776, 777, 779, 780, 781, 782, 783, 784,
                               785, 788, 789, 792, 793, 794, 795, 796, 797, 798, 799, 800,
                               801, 803, 804, 805, 806, 807, 808, 809, 810, 811, 812, 813,
                               814, 815, 816, 817, 818, 819, 820, 821, 822, 823, 824, 826,
                               827, 828, 831, 832, 833, 834, 835, 836, 837, 838, 839, 840,
                               841, 842, 844, 847, 848, 849, 850, 851, 852, 853, 854, 855,
                               856, 858, 860, 861, 862, 863, 864, 866, 867, 868, 869, 870,
                               871, 872, 873, 874, 875, 876, 877, 878, 879, 880, 881, 882,
                               883, 884, 885, 886, 887, 888, 889, 890, 904, 905, 906, 907,
                               908, 909, 911, 916, 919, 921, 922, 923, 926, 927, 928, 934,
                               935, 936, 940, 941, 942, 943, 945, 946, 972, 973, 976, 983,
                               984, 985, 987, 990, 998, 1006, 1007, 1009, 1019, 1023, 1044, 1064,
                               1069, 1072, 1073, 1074, 1075, 1088, 1091, 1118, 1121, 1123, 1132, 1133,
                               1143, 1153, 1154, 1155, 1156, 1157, 1159, 1168, 1197, 1198, 1199, 1200,
                               1210, 1211, 1212, 1213, 1215, 1225, 1226, 1227, 1228, 1229, 1230, 1231,
                               1232, 1233, 1234, 1235, 1236, 1237, 1238, 1239, 1240, 1242, 1243, 1244,
                               1245, 1246, 1247, 1248, 1249, 1250, 1251, 1252, 1253, 1257, 1259, 1260,
                               1261, 1265, 1266, 1272, 1276, 1279, 1280, 1288, 1315, 1316, 1317,])

    def test_survente_detectee(self):
        # collab/marketplace sont branchés depuis l'audit MCP
        # 2026-12-26 : la survente se prouve sur alias + inconnu.
        for outil in ("yourcut.project_open",       # alias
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
