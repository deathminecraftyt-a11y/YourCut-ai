"""Tests du prototype pur restauration image IA (aucune image réelle)."""

import dataclasses
import json
import unittest
from fractions import Fraction

from yourcut.catalogue.image_restore_sim import (
    DeclaredImage, ImageRestoreError, ModelDescriptor, RestoreParams,
    RestoreRequest, freeze_plan, preview_restore, tile_count,
    validate_preview_dict, validate_request_dict,
)


def model(**kw):
    base = dict(model_id="restore-test", licence_spdx="MIT",
                poids_licence_spdx="Apache-2.0")
    base.update(kw)
    return ModelDescriptor(**base)


def image(**kw):
    base = dict(asset_id="photo-1", width_px=2000, height_px=1000,
                channels=3, bit_depth=8, color_space="srgb",
                noise_level=0.5, blur_level=0.4, scratch_coverage=0.2,
                color_fade=None, jpeg_quality=80, face_count=2)
    base.update(kw)
    return DeclaredImage(**base)


def request(params=None, img=None, mdl=None, **kw):
    base = dict(
        source_asset_id="photo-1", output_asset_id="photo-1-restauree",
        model=mdl or model(),
        params=params or RestoreParams(
            operations=("debruitage", "suppression_rayures"), strength=0.5),
        image=img or image(), source_rights_confirmed=True)
    base.update(kw)
    return RestoreRequest(**base)


class TestPreview(unittest.TestCase):
    def test_reference_analytique(self):
        p = preview_restore(request())
        self.assertEqual((p.output_width_px, p.output_height_px), (2000, 1000))
        self.assertEqual((p.tiles_x, p.tiles_y), (5, 3))
        self.assertEqual(p.raw_output_bytes, 6_000_000)
        self.assertEqual(p.raw_tile_buffers_bytes, 1_572_864)
        self.assertEqual(p.cost_units, Fraction(50))  # 2 Mpx x (10+15)
        self.assertEqual(p.residual("noise_level"), (0.3, 0.4))
        lo, hi = p.residual("scratch_coverage")
        self.assertAlmostEqual(lo, 0.11)
        self.assertAlmostEqual(hi, 0.155)
        self.assertEqual(p.residual("blur_level"), (0.4, 0.4))  # non visée
        self.assertEqual(p.residual("jpeg_artifact_level"), (0.2, 0.2))
        self.assertIsNone(p.residual("color_fade"))  # inconnue, pas inventée
        self.assertEqual(p.invention_risk, "faible")
        self.assertFalse(p.processing_performed)
        self.assertFalse(p.model_executed)
        self.assertFalse(p.licence_declaration_verified)
        self.assertEqual(p.warnings, ())

    def test_ordre_operations_canonique_meme_preview_id(self):
        a = request(params=RestoreParams(
            operations=("suppression_rayures", "debruitage"), strength=0.5))
        b = request()
        self.assertEqual(a.params.operations, b.params.operations)
        self.assertEqual(preview_restore(a).preview_id,
                         preview_restore(b).preview_id)

    def test_tile_count_bords(self):
        self.assertEqual(tile_count(512, 512, 64), 1)
        self.assertEqual(tile_count(513, 512, 64), 2)
        self.assertEqual(tile_count(1024, 512, 64), 3)
        self.assertEqual(tile_count(16, 1024, 0), 1)

    def test_degradation_inconnue_ou_nulle_signalee(self):
        p = preview_restore(request(img=image(noise_level=None,
                                              scratch_coverage=0.0)))
        self.assertIsNone(p.residual("noise_level"))
        self.assertEqual(p.residual("scratch_coverage"), (0.0, 0.0))
        self.assertIn("degradation_inconnue_pour_debruitage", p.warnings)
        self.assertIn(
            "operation_sans_degradation_declaree_suppression_rayures",
            p.warnings)

    def test_jpeg_vise_et_qualite_inconnue(self):
        params = RestoreParams(operations=("reduction_artefacts_jpeg",),
                               strength=1.0)
        p = preview_restore(request(params=params))
        lo, hi = p.residual("jpeg_artifact_level")  # déclaré 0,2, cap 0,75
        self.assertAlmostEqual(lo, 0.05)
        self.assertAlmostEqual(hi, 0.125)
        p2 = preview_restore(request(params=params,
                                     img=image(jpeg_quality=None)))
        self.assertIsNone(p2.residual("jpeg_artifact_level"))
        self.assertIn("degradation_inconnue_pour_reduction_artefacts_jpeg",
                      p2.warnings)

    def test_visages_et_colorize_risque_invention(self):
        params = RestoreParams(operations=("amelioration_visages",),
                               strength=0.9, preserve_faces=False)
        p = preview_restore(request(params=params, face_consent=True))
        self.assertEqual(p.invention_risk, "eleve")  # 0,9 + 0,5
        self.assertIn("visages_modifies_identite_a_verifier", p.warnings)
        self.assertIn("force_elevee_risque_artefacts", p.warnings)

        gray = image(channels=1, color_space="grayscale", face_count=0)
        p2 = preview_restore(request(
            params=RestoreParams(operations=("debruitage",), strength=0.5,
                                 colorize=True), img=gray))
        self.assertIn("couleurs_inventees_non_historiques", p2.warnings)
        self.assertEqual(p2.invention_risk, "modere")  # 0,5 + 0,5
        self.assertEqual(p2.cost_units, Fraction(44))  # 2 Mpx x (10+12)

    def test_moteur_separe_copyleft(self):
        mdl = model(licence_spdx="GPL-3.0-only",
                    poids_licence_spdx="AGPL-3.0-only",
                    engine_kind="moteur_separe")
        p = preview_restore(request(mdl=mdl))
        self.assertTrue(p.separate_engine_required)
        self.assertIn("moteur_separe_requis", p.warnings)

    def test_warnings_divers(self):
        p = preview_restore(request(
            params=RestoreParams(operations=("debruitage",), strength=0.5,
                                 tile_size_px=1024, preserve_grain=True),
            img=image(width_px=800, height_px=600, channels=4,
                      color_space="inconnu")))
        for w in ("espace_couleur_inconnu",
                  "canal_alpha_a_preserver_non_modelise",
                  "grain_preserve_debruitage_partiel",
                  "tuile_plus_grande_que_image"):
            self.assertIn(w, p.warnings)

    def test_intervalles_ordonnes_grille(self):
        for strength in (0.1, 0.5, 1.0):
            for noise in (0.0, 0.3, 1.0):
                p = preview_restore(request(
                    params=RestoreParams(operations=("debruitage",),
                                         strength=strength),
                    img=image(noise_level=noise)))
                lo, hi = p.residual("noise_level")
                self.assertTrue(0.0 <= lo <= hi <= noise)

    def test_aller_retour_dict_json_et_plan_fige(self):
        req = request(budget_cost_units=50)
        self.assertEqual(validate_request_dict(
            json.loads(json.dumps(req.to_dict()))), req)
        p = preview_restore(req)
        self.assertEqual(validate_preview_dict(
            json.loads(json.dumps(p.to_dict()))), p)
        plan = freeze_plan(req, p)
        self.assertTrue(plan.original_preserved)
        self.assertFalse(plan.processing_performed)
        self.assertEqual(plan.preview_id, p.preview_id)

    def test_budget_depasse_aperçu_puis_refus_gel(self):
        req = request(budget_cost_units=49)  # coût exact 50
        p = preview_restore(req)
        self.assertIn("budget_cout_depasse", p.warnings)
        with self.assertRaises(ImageRestoreError) as cm:
            freeze_plan(req, p)
        self.assertEqual(cm.exception.code, "budget_depasse")

    def test_apercu_forge_refuse(self):
        req = request()
        p = preview_restore(req)
        forged = dataclasses.replace(p, invention_risk="eleve")
        with self.assertRaises(ImageRestoreError) as cm:
            freeze_plan(req, forged)
        self.assertEqual(cm.exception.code, "apercu_incoherent")
        d = p.to_dict()
        d["processing_performed"] = True
        with self.assertRaises(ImageRestoreError) as cm:
            validate_preview_dict(d)
        self.assertEqual(cm.exception.code, "apercu_incoherent")
        with self.assertRaises(ImageRestoreError) as cm:
            freeze_plan(req, None)
        self.assertEqual(cm.exception.code, "apercu_manquant")


class TestRefusFailClosed(unittest.TestCase):
    def assert_code(self, code, fn):
        with self.assertRaises(ImageRestoreError) as cm:
            fn()
        self.assertEqual(cm.exception.code, code)

    def test_params_bornes_et_types(self):
        self.assert_code("hors_bornes", lambda: RestoreParams(strength=0.0))
        self.assert_code("hors_bornes", lambda: RestoreParams(strength=1.01))
        self.assert_code("hors_bornes", lambda: RestoreParams(wet_mix=0.0))
        self.assert_code("valeur_non_finie",
                         lambda: RestoreParams(strength=float("nan")))
        self.assert_code("valeur_non_finie",
                         lambda: RestoreParams(wet_mix=float("inf")))
        self.assert_code("type_invalide", lambda: RestoreParams(strength=True))
        self.assert_code("type_invalide",
                         lambda: RestoreParams(strength="0.5"))
        self.assert_code("hors_bornes",
                         lambda: RestoreParams(tile_size_px=384))
        self.assert_code("hors_bornes",
                         lambda: RestoreParams(tile_size_px=128, overlap_px=64))
        self.assert_code("hors_bornes", lambda: RestoreParams(seed=-1))
        self.assert_code("type_invalide",
                         lambda: RestoreParams(colorize="oui"))

    def test_operations(self):
        self.assert_code("operations_vides",
                         lambda: RestoreParams(operations=()))
        self.assert_code("operations_en_double", lambda: RestoreParams(
            operations=("debruitage", "debruitage")))
        self.assert_code("operation_inconnue", lambda: RestoreParams(
            operations=("upscale_x4",)))  # autre contrat, pas ici
        self.assert_code("type_invalide",
                         lambda: RestoreParams(operations="debruitage"))
        self.assert_code("parametres_contradictoires", lambda: RestoreParams(
            operations=("restauration_couleur",), colorize=True))
        self.assert_code("parametres_contradictoires", lambda: RestoreParams(
            operations=("amelioration_visages",)))  # preserve_faces défaut

    def test_licences_code_et_poids(self):
        self.assert_code("licence_modele_inconnue",
                         lambda: model(licence_spdx="CC-BY-NC-4.0"))
        self.assert_code("licence_modele_inconnue",
                         lambda: model(poids_licence_spdx="proprietaire"))
        self.assert_code("licence_modele_inconnue",
                         lambda: model(poids_licence_spdx=""))
        self.assert_code("licence_moteur_separe_requis",
                         lambda: model(licence_spdx="GPL-3.0-only"))
        self.assert_code("licence_moteur_separe_requis",
                         lambda: model(poids_licence_spdx="AGPL-3.0-only"))
        # CC-BY-4.0 admis pour des poids, déclaration non vérifiée.
        self.assertFalse(model(poids_licence_spdx="CC-BY-4.0")
                         .to_dict()["licence_declaration_verified"])

    def test_image_bornes_et_coherences(self):
        self.assert_code("hors_bornes", lambda: image(width_px=15))
        self.assert_code("type_invalide", lambda: image(width_px=True))
        self.assert_code("hors_bornes",
                         lambda: image(width_px=16384, height_px=16384))
        self.assert_code("hors_bornes", lambda: image(channels=2))
        self.assert_code("hors_bornes", lambda: image(bit_depth=12))
        self.assert_code("mesures_incoherentes",
                         lambda: image(color_space="grayscale"))  # 3 canaux
        self.assert_code("mesures_incoherentes",
                         lambda: image(channels=1))  # srgb 1 canal
        self.assert_code("hors_bornes", lambda: image(noise_level=1.5))
        self.assert_code("valeur_non_finie",
                         lambda: image(blur_level=float("nan")))
        self.assert_code("hors_bornes", lambda: image(jpeg_quality=0))
        self.assert_code("hors_bornes", lambda: image(face_count=101))
        self.assert_code("asset_id_invalide",
                         lambda: image(asset_id="../photo.png"))
        self.assert_code("asset_id_invalide",
                         lambda: image(asset_id="https://x/photo"))
        # Non-régression passe critique : "$" regex, flottant, non-hashable.
        self.assert_code("asset_id_invalide",
                         lambda: image(asset_id="photo-1\n"))
        self.assert_code("hors_bornes", lambda: image(channels=3.0))
        self.assert_code("hors_bornes", lambda: image(bit_depth=8.0))
        self.assert_code("type_invalide", lambda: image(color_space=[]))
        self.assert_code("type_invalide", lambda: model(engine_kind=[]))

    def test_request_portes(self):
        self.assert_code("ecrasement_original_refuse",
                         lambda: request(output_asset_id="photo-1"))
        self.assert_code("droits_source_non_confirmes",
                         lambda: request(source_rights_confirmed=False))
        self.assert_code("mesures_incoherentes",
                         lambda: request(img=image(asset_id="autre")))
        face = RestoreParams(operations=("amelioration_visages",),
                             preserve_faces=False)
        self.assert_code("consentement_visages_manquant",
                         lambda: request(params=face))
        self.assert_code("mesures_incoherentes", lambda: request(
            params=face, img=image(face_count=0), face_consent=True))
        self.assert_code("mesures_incoherentes", lambda: request(
            params=RestoreParams(operations=("debruitage",), colorize=True)))
        self.assert_code("hors_bornes",
                         lambda: request(budget_cost_units=0))
        self.assert_code("type_invalide", lambda: request(params="params"))

    def test_dicts_trafiques(self):
        d = request().to_dict()
        d["chemin"] = "/tmp/photo.png"
        self.assert_code("champs_invalides", lambda: validate_request_dict(d))

        d = request().to_dict()
        d["model"]["licence_declaration_verified"] = True
        self.assert_code("champs_invalides", lambda: validate_request_dict(d))

        d = request().to_dict()
        d["params"]["units"] = {"strength": "pourcent"}
        self.assert_code("champs_invalides", lambda: validate_request_dict(d))

        d = request().to_dict()
        del d["image"]["noise_level"]
        self.assert_code("champs_invalides", lambda: validate_request_dict(d))

        d = request().to_dict()
        d["params"]["operations"] = ["debruitage", "debruitage"]
        self.assert_code("operations_en_double",
                         lambda: validate_request_dict(d))


if __name__ == "__main__":
    unittest.main()
