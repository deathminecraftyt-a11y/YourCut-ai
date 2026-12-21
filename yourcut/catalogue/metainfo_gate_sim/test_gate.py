"""Tests purs de la garde metainfo + mesure lecture seule de la fiche
actuelle du dépôt (packaging/ jamais modifié par ces tests)."""

import hashlib
import json
import unittest
from pathlib import Path

from . import fixtures as fx
from .gate import evaluate_metainfo

REPO = Path(__file__).resolve().parents[3]


def evaluate(xml, **kwargs):
    kwargs.setdefault("present_licences", fx.PRESENT_LICENCES)
    kwargs.setdefault("identity_licence", fx.IDENTITY_LICENCE)
    return evaluate_metainfo(xml, **kwargs)


class AcceptedTest(unittest.TestCase):
    def test_reference_accepted_with_warnings_said(self):
        result = evaluate(fx.ACCEPTED)
        self.assertTrue(result.accepted, result.findings)
        # Expression résumée : MIT/OFL/MPL divulgués en description,
        # avertissements dits, pas masqués.
        self.assertEqual(
            {f.code for f in result.warnings},
            {"expression_resumee:MIT", "expression_resumee:OFL-1.1",
             "expression_resumee:MPL-2.0", "metadata_cc0",
             "gabarit_non_rendu"})

    def test_full_expression_rendered_accepted(self):
        result = evaluate(fx.ACCEPTED_FULL_EXPRESSION,
                          identity_licence=fx.FULL_IDENTITY_LICENCE,
                          rendered=True)
        self.assertTrue(result.accepted, result.findings)
        self.assertNotIn("expression_resumee:MPL-2.0", result.codes())
        self.assertNotIn("gabarit_non_rendu", result.codes())

    def test_open_source_qualified_base_only_accepted(self):
        result = evaluate(fx.ACCEPTED_QUALIFIED_BASE)
        self.assertTrue(result.accepted, result.findings)

    def test_proven_feature_promise_accepted(self):
        result = evaluate(
            fx.REJECTED_MONTAGE_IA_COMPLET,
            proven_features=frozenset({"montage_ia_complet"}))
        self.assertTrue(result.accepted, result.findings)

    def test_mpl_absent_from_facts_not_required(self):
        # « MPL-2.0 si présent » : sans fait MPL, la variante sans
        # mention MPL passe (la divulgation suit les faits mesurés).
        result = evaluate(
            fx.REJECTED_MPL_COMMENT_ONLY,
            present_licences=fx.PRESENT_LICENCES - {"MPL-2.0"})
        self.assertTrue(result.accepted, result.findings)


class RejectedTest(unittest.TestCase):
    def assertRejected(self, xml, code, **kwargs):
        result = evaluate(xml, **kwargs)
        self.assertFalse(result.accepted, result.findings)
        self.assertIn(code, result.codes())
        return result

    def test_mpl_comment_only_refused(self):
        self.assertRejected(fx.REJECTED_MPL_COMMENT_ONLY,
                            "licence_non_divulguee:MPL-2.0")

    def test_source_available_not_said_refused(self):
        self.assertRejected(fx.REJECTED_NO_SOURCE_AVAILABLE,
                            "source_available_non_dit")

    def test_open_source_summary_refused(self):
        self.assertRejected(fx.REJECTED_OPEN_SOURCE_YOURCUT,
                            "open_source_yourcut")

    def test_open_source_description_refused(self):
        self.assertRejected(fx.REJECTED_OPEN_SOURCE_DESCRIPTION,
                            "open_source_yourcut")

    def test_montage_ia_complet_unproven_refused(self):
        self.assertRejected(fx.REJECTED_MONTAGE_IA_COMPLET,
                            "promesse_non_prouvee:montage_ia_complet")

    def test_stable_unproven_refused(self):
        self.assertRejected(fx.REJECTED_STABLE,
                            "promesse_non_prouvee:stable")

    def test_sale_ban_not_said_refused(self):
        self.assertRejected(fx.REJECTED_SALE_NOT_SAID,
                            "vente_interdite_non_dite")

    def test_credit_missing_refused(self):
        self.assertRejected(fx.REJECTED_CREDIT_MISSING, "credit_absent")

    def test_http_url_refused(self):
        self.assertRejected(fx.REJECTED_HTTP_URL, "url_invalide")

    def test_placeholder_url_refused(self):
        self.assertRejected(fx.REJECTED_PLACEHOLDER_URL, "url_invalide")

    def test_capture_without_caption_refused(self):
        self.assertRejected(fx.REJECTED_CAPTURE_NO_CAPTION,
                            "capture_sans_legende")

    def test_capture_not_image_refused(self):
        self.assertRejected(fx.REJECTED_CAPTURE_NOT_IMAGE,
                            "capture_invalide")

    def test_licenceref_missing_refused(self):
        self.assertRejected(fx.REJECTED_LICENCEREF_MISSING,
                            "licence_yourcut_absente")

    def test_surdeclared_licence_refused(self):
        self.assertRejected(fx.REJECTED_SURDECLARED,
                            "licence_surdeclaree:BSD-3-Clause",
                            identity_licence="")

    def test_empty_content_rating_refused(self):
        self.assertRejected(fx.REJECTED_EMPTY_RATING,
                            "content_rating_vide")

    def test_rendered_placeholder_refused(self):
        self.assertRejected(fx.ACCEPTED, "placeholder_non_rendu",
                            rendered=True)

    def test_identity_mismatch_refused(self):
        self.assertRejected(fx.ACCEPTED,
                            "project_license_incoherent",
                            identity_licence="MIT")

    def test_unknown_facts_fail_closed(self):
        result = evaluate(fx.ACCEPTED,
                          present_licences=frozenset({"Licence-X"}),
                          proven_features=frozenset({"teleportation"}))
        self.assertFalse(result.accepted)
        self.assertIn("licence_presente_inconnue", result.codes())
        self.assertIn("fonction_prouvee_inconnue", result.codes())

    def test_negation_bypass_refused(self):
        # Critic-loop : un « pas » générique ne blanchit pas la promesse.
        xml = fx.ACCEPTED.replace(
            "Studio de montage alpha pensé pour les IA",
            "Pas de souci : montage IA complet, alpha")
        self.assertRejected(xml,
                            "promesse_non_prouvee:montage_ia_complet")

    def test_foss_refused(self):
        xml = fx.ACCEPTED.replace(
            "Studio de montage alpha pensé pour les IA",
            "Studio FOSS alpha")
        self.assertRejected(xml, "open_source_yourcut")

    def test_negated_licence_disclosure_refused(self):
        xml = fx.REJECTED_MPL_COMMENT_ONLY.replace(
            "dépendances listées",
            "dépendances pas sous MPL-2.0 listées")
        self.assertRejected(xml, "licence_non_divulguee:MPL-2.0")

    def test_broken_xml_refused(self):
        self.assertRejected("<component", "metainfo_illisible")

    def test_empty_xml_refused(self):
        result = evaluate("")
        self.assertFalse(result.accepted)
        self.assertIn("metainfo_illisible", result.codes())


class CurrentMetainfoMeasuredTest(unittest.TestCase):
    """Mesure de la fiche réelle, lecture seule : verdict attendu au
    2026-12-21 = refusée par la garde stricte (MPL-2.0 et
    source-available non dits en visible), malgré l'audit P1
    « 0 erreur » qui tolérait le commentaire XML. Si packaging/
    corrige la fiche, ce test doit être mis à jour avec la mesure."""

    def test_current_file_measured_read_only(self):
        files = sorted((REPO / "packaging" / "linux").glob(
            "*.metainfo.xml.in"))
        self.assertEqual(len(files), 1, files)
        raw = files[0].read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        identity = json.loads(
            (REPO / "packaging" / "identity.json").read_text(
                encoding="utf-8"))
        result = evaluate_metainfo(
            raw.decode("utf-8"),
            present_licences=fx.PRESENT_LICENCES,
            identity_licence=identity["license"])
        print(f"\n[mesure] {files[0].name} {len(raw)} o "
              f"sha256={digest}")
        for finding in result.findings:
            print(f"[mesure] {finding.level} {finding.code} : "
                  f"{finding.message}")
        self.assertFalse(result.accepted)
        self.assertEqual(
            {f.code for f in result.errors},
            {"licence_non_divulguee:MPL-2.0",
             "source_available_non_dit"})
        self.assertEqual(
            {f.code for f in result.warnings},
            {"expression_resumee:MIT", "expression_resumee:OFL-1.1",
             "metadata_cc0", "gabarit_non_rendu"})


if __name__ == "__main__":
    unittest.main()
