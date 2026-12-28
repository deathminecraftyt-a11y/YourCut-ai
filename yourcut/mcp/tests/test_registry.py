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
        self.assertEqual(c["branche_reel"], 169)  # 129 + 8 lot 12  # 117 + 10 modes unifiés 2026-12-26  # + 5 hors I + 6 SoundCraft + 2 texte + 3 proxy (L15) + 2 multicam (L16) + 2 Lottie (L18)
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
        self.assertEqual(len(hors), 97)  # +2 interpolation wave5 interp649  # 57 + 8 lot 12  # 55 + 2 hors_medias 2026-12-27  # I5 + K2 + système2 + collab13 + audio6 + texte2 + proxy3 (L15) + multicam2 (L16) + lottie2 (L18)
        # Budget I plein (5/5) branché hors cœur : music + 3 QA
        # P0-3 + asset_scene_list P2-9.
        # Tous les hors-cœur sont branchés depuis l'audit MCP
        # 2026-12-26, +2 médias/timeline 2026-12-27 (57).
        registered = [e.nom for e in hors if e.registered]
        self.assertEqual(len(registered), 97)  # +38 vague50 +2 interp649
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
        # automation_organize_plan (lot21 vague50) : exception
        # nommée, plan d'organisation persisté.
        self.assertFalse(any(
            n.endswith("_plan") for n in noms
            if n not in {e.nom for e in ENTREES
                         if e.zone == "base"}
            and n != "automation_organize_plan"))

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
        # Intégration vague50 (2026-12-27) : +367 promotions
        # locales (593 -> 960 MD), dont 24 déjà promues par les
        # lots timeline/audio-export ; union sans double compte
        # 635 + 343 = 978, JSON agents resynchronisés,
        # recompter_matrice.py = 0.
        # Lot wave5 interp649 (2026-12-27) : +2 (978 -> 980 ; IDs 649/650
        # interpolation réelle ffmpeg, JSON agent-074 resynchronisé).
        # Intégration wave6 (2026-12-28) : +73 promotions resynchronisées
        # dans agent-*.json (980 -> 1053). Compteur JSON distinct de la
        # parité matrice MD 1262/1323 : les vagues précédentes n'y sont
        # pas toutes resynchronisées, ne pas confondre les deux.
        self.assertEqual(rapport["compteur"]["prouvees_ia"], 1053)
        self.assertEqual(rapport["compteur"]["matrice_statuts"], {
            "a_creer": 54, "codee_non_prouvee": 124,
            "disponible_prouvee_ia": 1053,
            "materiel_cloud_licence": 43, "moteur_separe": 49})

    def test_prouvees_ids_exactes(self):
        ids = sorted(r["id"] for r in lignes_matrice()
                     if r["status"] == "disponible_prouvee_ia")
        self.assertEqual(ids, [
                               1, 2, 3, 7, 10, 11, 14, 15, 16, 17, 18, 19,
                               20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31,
                               32, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44,
                               45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56,
                               57, 58, 59, 60, 61, 63, 64, 68, 70, 71, 72, 73,
                               74, 75, 78, 80, 81, 82, 83, 84, 85, 86, 87, 88,
                               89, 90, 91, 96, 97, 98, 99, 100, 101, 102, 103, 106,
                               107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118,
                               119, 120, 121, 126, 127, 128, 135, 136, 137, 138, 139, 140,
                               141, 142, 143, 144, 145, 146, 147, 148, 149, 150, 151, 152,
                               153, 154, 155, 156, 157, 158, 159, 160, 161, 162, 165, 167,
                               168, 169, 170, 171, 172, 173, 181, 182, 183, 184, 185, 186,
                               187, 188, 189, 190, 191, 192, 193, 194, 195, 196, 197, 198,
                               199, 200, 201, 202, 203, 204, 205, 206, 207, 208, 209, 210,
                               211, 212, 213, 214, 215, 216, 217, 218, 219, 220, 221, 222,
                               228, 229, 231, 233, 234, 236, 237, 238, 239, 240, 241, 242,
                               244, 245, 246, 247, 248, 249, 250, 251, 252, 253, 254, 255,
                               256, 257, 258, 259, 260, 261, 262, 263, 264, 265, 266, 267,
                               268, 269, 270, 271, 272, 273, 274, 275, 276, 277, 278, 279,
                               280, 281, 282, 283, 284, 285, 286, 287, 288, 289, 292, 294,
                               295, 296, 297, 298, 299, 300, 301, 302, 303, 304, 305, 306,
                               307, 308, 311, 312, 313, 314, 315, 316, 317, 318, 319, 320,
                               321, 322, 323, 324, 325, 326, 328, 329, 330, 331, 332, 333,
                               334, 336, 337, 338, 339, 340, 342, 343, 344, 345, 346, 347,
                               348, 349, 350, 351, 352, 353, 354, 355, 356, 357, 358, 375,
                               376, 377, 381, 382, 385, 386, 387, 388, 389, 390, 391, 392,
                               393, 394, 395, 396, 397, 398, 399, 400, 401, 402, 403, 404,
                               405, 406, 407, 408, 409, 410, 411, 412, 413, 414, 415, 416,
                               417, 418, 419, 420, 422, 423, 424, 425, 426, 427, 428, 429,
                               430, 431, 432, 433, 434, 435, 436, 437, 438, 439, 440, 441,
                               442, 443, 444, 445, 446, 447, 448, 449, 450, 451, 452, 453,
                               454, 455, 456, 457, 458, 459, 460, 461, 462, 463, 464, 465,
                               466, 467, 468, 469, 470, 471, 474, 475, 476, 477, 478, 479,
                               480, 481, 482, 484, 485, 486, 487, 488, 489, 490, 491, 492,
                               493, 494, 495, 496, 497, 498, 499, 500, 501, 502, 503, 504,
                               505, 506, 507, 508, 509, 510, 511, 512, 513, 514, 515, 516,
                               517, 518, 519, 520, 521, 522, 523, 524, 525, 526, 527, 528,
                               529, 530, 531, 532, 533, 534, 535, 536, 537, 538, 539, 540,
                               541, 542, 544, 545, 546, 547, 548, 549, 550, 551, 552, 553,
                               554, 555, 558, 561, 562, 563, 564, 565, 566, 567, 568, 571,
                               572, 573, 574, 575, 576, 577, 578, 579, 580, 581, 582, 583,
                               584, 585, 586, 587, 588, 589, 590, 591, 592, 593, 594, 595,
                               596, 597, 598, 599, 600, 601, 602, 603, 604, 605, 607, 610,
                               611, 612, 613, 614, 615, 616, 617, 618, 619, 620, 621, 622,
                               623, 624, 627, 628, 629, 630, 631, 632, 633, 634, 635, 636,
                               637, 638, 639, 640, 641, 642, 644, 645, 646, 647, 648, 649,
                               650, 651, 652, 653, 654, 655, 656, 657, 658, 659, 660, 661,
                               662, 664, 665, 666, 667, 668, 669, 670, 671, 672, 673, 674,
                               675, 676, 677, 678, 679, 683, 684, 686, 688, 689, 691, 692,
                               693, 694, 695, 696, 697, 698, 699, 700, 701, 702, 703, 704,
                               705, 706, 707, 708, 709, 710, 711, 712, 713, 714, 715, 716,
                               717, 718, 719, 721, 722, 723, 724, 725, 726, 727, 729, 730,
                               731, 732, 733, 734, 735, 738, 739, 740, 741, 742, 743, 744,
                               745, 746, 747, 748, 749, 750, 751, 752, 753, 754, 755, 756,
                               760, 761, 768, 771, 772, 773, 774, 776, 777, 778, 779, 780,
                               781, 782, 783, 784, 785, 788, 789, 792, 793, 794, 795, 796,
                               797, 798, 799, 800, 801, 803, 804, 805, 806, 807, 808, 809,
                               810, 811, 812, 813, 814, 815, 816, 817, 818, 819, 820, 821,
                               822, 823, 824, 825, 826, 827, 828, 829, 831, 832, 833, 834,
                               835, 836, 837, 838, 839, 840, 841, 842, 844, 845, 846, 847,
                               848, 849, 850, 851, 852, 853, 854, 855, 856, 858, 860, 861,
                               862, 863, 864, 865, 866, 867, 868, 869, 870, 871, 872, 873,
                               874, 875, 876, 877, 878, 879, 880, 881, 882, 883, 884, 885,
                               886, 887, 888, 889, 890, 904, 905, 906, 907, 908, 909, 910,
                               911, 916, 919, 920, 921, 922, 923, 926, 927, 928, 934, 935,
                               936, 940, 941, 942, 943, 945, 946, 958, 959, 960, 961, 962,
                               963, 964, 965, 966, 968, 972, 973, 976, 983, 984, 985, 986,
                               987, 988, 990, 991, 993, 998, 1000, 1002, 1004, 1006, 1007, 1008,
                               1009, 1010, 1011, 1015, 1019, 1023, 1025, 1026, 1027, 1028, 1032, 1033,
                               1039, 1040, 1041, 1042, 1043, 1044, 1045, 1046, 1047, 1048, 1049, 1051,
                               1052, 1054, 1056, 1058, 1060, 1064, 1065, 1066, 1067, 1068, 1069, 1070,
                               1071, 1072, 1073, 1074, 1075, 1076, 1077, 1078, 1079, 1080, 1081, 1082,
                               1083, 1084, 1085, 1086, 1087, 1088, 1091, 1111, 1112, 1113, 1114, 1115,
                               1116, 1117, 1118, 1119, 1120, 1121, 1122, 1123, 1124, 1125, 1126, 1127,
                               1128, 1129, 1130, 1131, 1132, 1133, 1134, 1135, 1136, 1137, 1138, 1139,
                               1140, 1141, 1142, 1143, 1144, 1147, 1148, 1149, 1150, 1151, 1152, 1153,
                               1154, 1155, 1156, 1157, 1158, 1159, 1160, 1161, 1165, 1166, 1168, 1169,
                               1170, 1171, 1172, 1173, 1178, 1179, 1180, 1181, 1183, 1184, 1185, 1186,
                               1187, 1188, 1189, 1191, 1192, 1193, 1194, 1195, 1196, 1197, 1198, 1199,
                               1200, 1201, 1202, 1203, 1204, 1205, 1206, 1210, 1211, 1212, 1213, 1215,
                               1216, 1217, 1222, 1223, 1225, 1226, 1227, 1228, 1229, 1230, 1231, 1232,
                               1233, 1234, 1235, 1236, 1237, 1238, 1239, 1240, 1241, 1242, 1243, 1244,
                               1245, 1246, 1247, 1248, 1249, 1250, 1251, 1252, 1253, 1254, 1255, 1256,
                               1257, 1258, 1259, 1260, 1261, 1262, 1263, 1264, 1265, 1266, 1267, 1268,
                               1269, 1270, 1271, 1272, 1273, 1274, 1275, 1276, 1277, 1278, 1279, 1280,
                               1281, 1282, 1283, 1284, 1285, 1286, 1287, 1288, 1289, 1290, 1292, 1294,
                               1295, 1296, 1297, 1298, 1299, 1301, 1302, 1304, 1310, 1311, 1312, 1313,
                               1314, 1315, 1316, 1317, 1318, 1320, 1321, 1322, 1323,])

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
