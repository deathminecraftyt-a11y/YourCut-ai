import copy
import math
import unittest

from yourcut.catalogue.ocr_sim import (
    ModelDescriptor, OcrError, OcrParams, OcrRequest, TextBlock,
    freeze_plan, preview_ocr, validate_preview_dict, validate_request_dict,
)

ASSET = "asset_" + "a" * 32


def model(**kw):
    base = dict(name="ocr-libre-1", engine_kind="en_processus",
                code_licence="Apache-2.0", weights_licence="MIT",
                languages=("fr", "en"))
    base.update(kw)
    return ModelDescriptor(**base)


def request(**kw):
    base = dict(asset_id=ASSET, source_kind="image", width_px=1920,
                height_px=1080, params=OcrParams(language="fr"),
                model=model())
    base.update(kw)
    return OcrRequest(**base)


def block(**kw):
    base = dict(block_id="blk_1", text="Bonjour le monde", x_min=0.1,
                y_min=0.1, x_max=0.6, y_max=0.2, confidence=0.9,
                language="fr")
    base.update(kw)
    return TextBlock(**base)


class RefusMixin:
    def assertCode(self, code, fn):
        with self.assertRaises(OcrError) as cm:
            fn()
        self.assertEqual(cm.exception.code, code)


class TestLangueFermee(RefusMixin, unittest.TestCase):
    def test_langues_admises(self):
        for lang in ("fr", "en", "nl", "de", "es", "it", "pt"):
            OcrParams(language=lang)

    def test_langues_refusees(self):
        for lang in ("auto", "und", "FR", "fr-BE", "zh", "", None, 42):
            self.assertCode("langue_refusee",
                            lambda lang=lang: OcrParams(language=lang))

    def test_langue_bloc_refusee(self):
        self.assertCode("langue_refusee", lambda: block(language="ja"))

    def test_modele_ne_couvre_pas_langue(self):
        self.assertCode("langue_non_supportee_par_modele",
                        lambda: request(params=OcrParams(language="nl")))

    def test_modele_langues_invalides(self):
        for langs in ((), ("fr", "fr"), ("xx",), ["fr"], "fr"):
            self.assertCode("modele_langues_invalides",
                            lambda langs=langs: model(languages=langs))


class TestBlocsBornes(RefusMixin, unittest.TestCase):
    def test_bloc_valide(self):
        b = block()
        self.assertAlmostEqual(b.area, 0.05)

    def test_boite_hors_bornes(self):
        for kw in (dict(x_min=-0.1), dict(x_max=1.1), dict(y_min=math.nan),
                   dict(y_max=math.inf), dict(x_min=True), dict(x_min="0.1")):
            self.assertCode("boite_hors_bornes", lambda kw=kw: block(**kw))

    def test_boite_degeneree_ou_inversee(self):
        for kw in (dict(x_min=0.6, x_max=0.6), dict(x_min=0.7, x_max=0.6),
                   dict(y_min=0.2, y_max=0.1),
                   dict(x_min=0.1, x_max=0.1005)):
            self.assertCode("boite_degeneree", lambda kw=kw: block(**kw))

    def test_texte_borne(self):
        self.assertCode("bloc_texte_vide", lambda: block(text="   "))
        self.assertCode("bloc_texte_vide", lambda: block(text=None))
        self.assertCode("bloc_texte_trop_long", lambda: block(text="a" * 501))
        block(text="a" * 500)
        self.assertCode("bloc_texte_controle", lambda: block(text="a\x00b"))
        self.assertCode("bloc_texte_controle", lambda: block(text="a\tb"))
        self.assertCode("bloc_texte_controle", lambda: block(text="a\u202eb"))
        self.assertCode("bloc_texte_controle", lambda: block(text="a\ud800b"))
        block(text="ligne1\nligne2")

    def test_confiance_bornee(self):
        for v in (-0.1, 1.1, math.nan, True, "0.9"):
            self.assertCode("confiance_hors_bornes",
                            lambda v=v: block(confidence=v))
        block(confidence=0)
        block(confidence=1)

    def test_block_id(self):
        for v in ("../etc", "blk_", "1", "", None):
            self.assertCode("bloc_id_invalide", lambda v=v: block(block_id=v))


class TestParamsEtRequete(RefusMixin, unittest.TestCase):
    def test_params_bornes(self):
        self.assertCode("confiance_hors_bornes",
                        lambda: OcrParams(language="fr", min_confidence=1.5))
        for v in (0, 501, 2.5, True):
            self.assertCode("max_blocks_hors_bornes",
                            lambda v=v: OcrParams(language="fr", max_blocks=v))
        self.assertCode("ordre_lecture_inconnu",
                        lambda: OcrParams(language="fr", reading_order="spirale"))
        self.assertCode("allow_mixed_languages_invalide",
                        lambda: OcrParams(language="fr", allow_mixed_languages=1))

    def test_asset_id_opaque(self):
        for v in ("/tmp/x.png", "asset_court", "", None):
            self.assertCode("asset_id_invalide", lambda v=v: request(asset_id=v))

    def test_dimensions(self):
        for kw in (dict(width_px=8), dict(height_px=20000),
                   dict(width_px=1920.0), dict(width_px=True)):
            self.assertCode("dimensions_hors_bornes",
                            lambda kw=kw: request(**kw))

    def test_frame_time_coherence(self):
        self.assertCode("frame_time_manquant",
                        lambda: request(source_kind="video_frame"))
        self.assertCode("frame_time_interdit",
                        lambda: request(frame_time_s=1.0))
        self.assertCode("frame_time_hors_bornes",
                        lambda: request(source_kind="video_frame",
                                        frame_time_s=-1))
        r = request(source_kind="video_frame", frame_time_s=12.5)
        self.assertEqual(r.frame_time_s, 12.5)
        self.assertCode("source_inconnue", lambda: request(source_kind="pdf"))

    def test_licences(self):
        self.assertCode("licence_refusee",
                        lambda: model(weights_licence="proprietaire"))
        self.assertCode("licence_refusee",
                        lambda: model(code_licence="CC-BY-NC-4.0"))
        self.assertCode("licence_inconnue", lambda: model(code_licence=""))
        self.assertCode("licence_copyleft_en_processus",
                        lambda: model(code_licence="GPL-3.0"))
        m = model(code_licence="GPL-3.0", engine_kind="moteur_separe")
        self.assertTrue(m.copyleft)
        self.assertCode("moteur_inconnu", lambda: model(engine_kind="cloud"))
        self.assertCode("modele_nom_invalide", lambda: model(name="../x"))


class TestApercu(RefusMixin, unittest.TestCase):
    def blocks(self):
        return [
            block(block_id="blk_bas", text="Deuxième ligne", y_min=0.5,
                  y_max=0.6, confidence=0.8),
            block(block_id="blk_haut", text="Première ligne", confidence=0.95),
            block(block_id="blk_faible", text="illisible", y_min=0.7,
                  y_max=0.8, confidence=0.2),
        ]

    def test_apercu_nominal(self):
        p = preview_ocr(request(), self.blocks())
        self.assertEqual(p["kept_block_ids"], ["blk_haut", "blk_bas"])
        self.assertEqual(p["blocks_rejected_low_confidence"], 1)
        self.assertEqual(p["preview_text"], "Première ligne\nDeuxième ligne")
        self.assertAlmostEqual(p["mean_confidence"], 0.875)
        self.assertEqual(p["min_confidence_kept"], 0.8)
        self.assertIn("blocs_sous_seuil_confiance", p["warnings"])
        self.assertFalse(p["processing_performed"])
        self.assertFalse(p["preview_text_truncated"])

    def test_ordre_gauche_droite(self):
        r = request(params=OcrParams(
            language="fr", reading_order="gauche_droite_haut_bas"))
        bs = [block(block_id="blk_droite", text="D", x_min=0.7, x_max=0.9),
              block(block_id="blk_gauche", text="G", x_min=0.05, x_max=0.3,
                    y_min=0.5, y_max=0.6)]
        self.assertEqual(preview_ocr(r, bs)["kept_block_ids"],
                         ["blk_gauche", "blk_droite"])

    def test_aucun_bloc_retenu_confiance_none(self):
        p = preview_ocr(request(), [block(confidence=0.1)])
        self.assertIsNone(p["mean_confidence"])
        self.assertIsNone(p["min_confidence_kept"])
        self.assertEqual(p["preview_text"], "")
        self.assertIn("aucun_bloc_retenu", p["warnings"])

    def test_chevauchement_fort(self):
        bs = [block(block_id="blk_a"), block(block_id="blk_b", text="copie")]
        p = preview_ocr(request(), bs)
        self.assertEqual(p["overlap_pairs_strong"], 1)
        self.assertIn("chevauchements_forts", p["warnings"])

    def test_apercu_texte_tronque(self):
        bs = [block(block_id=f"blk_{i}", text="a" * 500,
                    y_min=i * 0.1, y_max=i * 0.1 + 0.05) for i in range(3)]
        p = preview_ocr(request(), bs)
        self.assertTrue(p["preview_text_truncated"])
        self.assertEqual(len(p["preview_text"]), 1000)
        self.assertEqual(p["total_chars"], 1500)

    def test_refus_apercu(self):
        r = request(params=OcrParams(language="fr", max_blocks=1))
        self.assertCode("trop_de_blocs",
                        lambda: preview_ocr(r, [block(), block(block_id="blk_2")]))
        self.assertCode("bloc_id_duplique",
                        lambda: preview_ocr(request(), [block(), block()]))
        self.assertCode("bloc_invalide",
                        lambda: preview_ocr(request(), [{"text": "x"}]))
        self.assertCode("blocs_invalides",
                        lambda: preview_ocr(request(), "pas une liste"))

    def test_langue_mixte(self):
        bs = [block(language="en")]
        self.assertCode("langue_bloc_differente",
                        lambda: preview_ocr(request(), bs))
        r = request(params=OcrParams(language="fr", allow_mixed_languages=True))
        p = preview_ocr(r, bs)
        self.assertIn("langues_mixtes", p["warnings"])

    def test_warning_copyleft(self):
        r = request(model=model(code_licence="AGPL-3.0",
                                engine_kind="moteur_separe"))
        p = preview_ocr(r, [block()])
        self.assertIn("modele_copyleft_moteur_separe", p["warnings"])


class TestSerialisation(RefusMixin, unittest.TestCase):
    def test_roundtrip_requete(self):
        r = request(source_kind="video_frame", frame_time_s=3.0)
        self.assertEqual(validate_request_dict(r.to_dict()), r)

    def test_champs_stricts(self):
        d = request().to_dict()
        extra = copy.deepcopy(d); extra["chemin"] = "/etc/passwd"
        self.assertCode("requete_champs_invalides",
                        lambda: validate_request_dict(extra))
        missing = copy.deepcopy(d); del missing["width_px"]
        self.assertCode("requete_champs_invalides",
                        lambda: validate_request_dict(missing))
        bad_lang = copy.deepcopy(d); bad_lang["params"]["language"] = "auto"
        self.assertCode("langue_refusee", lambda: validate_request_dict(bad_lang))
        bad_langs = copy.deepcopy(d); bad_langs["model"]["languages"] = "fr"
        self.assertCode("modele_langues_invalides",
                        lambda: validate_request_dict(bad_langs))

    def test_apercu_forge_refuse(self):
        r, bs = request(), [block()]
        dicts = [b.to_dict() for b in bs]
        good = preview_ocr(r, bs)
        self.assertEqual(validate_preview_dict(r, dicts, good), good)
        forged = dict(good, preview_text="texte inventé")
        self.assertCode("apercu_non_conforme",
                        lambda: validate_preview_dict(r, dicts, forged))
        forged2 = dict(good, processing_performed=True)
        self.assertCode("apercu_non_conforme",
                        lambda: validate_preview_dict(r, dicts, forged2))

    def test_freeze_plan_n_execute_rien(self):
        plan = freeze_plan(request(), [block()])
        self.assertEqual(plan["kind"], "ocr_plan")
        self.assertTrue(plan["approval_required"])
        self.assertFalse(plan["processing_performed"])
        self.assertFalse(plan["preview"]["processing_performed"])


if __name__ == "__main__":
    unittest.main()
