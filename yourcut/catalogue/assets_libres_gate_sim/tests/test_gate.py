"""Tests garde assets libres — fixtures sim-* uniquement, aucun asset réel."""
from __future__ import annotations

import hashlib
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta

from yourcut.catalogue.assets_libres_gate_sim import (
    AssetEntry,
    CommercialUse,
    ExplicitDecision,
    Intent,
    default_registry,
    entry_fingerprint,
    evaluate,
    evaluate_export,
    licence_flags,
)

TODAY = date(2026, 12, 21)
HASH_A = hashlib.sha256(b"sim-music-a").hexdigest()
HASH_B = hashlib.sha256(b"sim-broll-b").hexdigest()
HASH_C = hashlib.sha256(b"sim-music-c").hexdigest()


def sim_music(**overrides) -> AssetEntry:
    """Asset sim CC-BY complet et cohérent (source réservée example.invalid)."""
    base = AssetEntry(
        asset_id="sim-music-a",
        kind="music",
        title="Sim Track A",
        creator="Sim Creator",
        licence_id="CC-BY-4.0",
        licence_version="4.0",
        licence_verified=True,
        source_url="https://example.invalid/licences/sim-music-a",
        verified_on=date(2026, 12, 20),
        commercial_use=CommercialUse.ALLOWED,
        attribution_required=True,
        attribution_text="Sim Track A par Sim Creator",
        restrictions=(),
        sha256=HASH_A,
    )
    return replace(base, **overrides)


def sim_cc0(**overrides) -> AssetEntry:
    base = sim_music(
        asset_id="sim-broll-b",
        kind="broll",
        title="Sim B-roll B",
        licence_id="CC0-1.0",
        licence_version="1.0",
        source_url="https://example.invalid/licences/sim-broll-b",
        attribution_required=False,
        attribution_text=None,
        sha256=HASH_B,
    )
    return replace(base, **overrides)


def sim_nc(**overrides) -> AssetEntry:
    base = sim_music(
        asset_id="sim-music-nc",
        licence_id="CC-BY-NC-4.0",
        source_url="https://example.invalid/licences/sim-music-nc",
        commercial_use=CommercialUse.FORBIDDEN,
        sha256=HASH_C,
    )
    return replace(base, **overrides)


def decision_for(entry: AssetEntry, waivers=("nc",), **overrides) -> ExplicitDecision:
    base = ExplicitDecision(
        decision_id="decision-sim-0001",
        asset_id=entry.asset_id,
        sha256=entry.sha256,
        licence_id=entry.licence_id,
        waivers=waivers,
        decided_on=date(2026, 12, 21),
    )
    return replace(base, **overrides)


def ev(entry, **kwargs):
    kwargs.setdefault("simulation", True)
    kwargs.setdefault("today", TODAY)
    return evaluate(entry, **kwargs)


class TestPositif(unittest.TestCase):
    def test_cc_by_complet_autorise_avec_credit(self):
        d = ev(sim_music())
        self.assertTrue(d.allowed, d.reasons)
        self.assertEqual(
            d.credit_line,
            "Sim Track A par Sim Creator — CC-BY-4.0 — "
            "https://example.invalid/licences/sim-music-a",
        )

    def test_cc0_autorise_sans_credit(self):
        d = ev(sim_cc0())
        self.assertTrue(d.allowed, d.reasons)
        self.assertIsNone(d.credit_line)

    def test_cc0_texte_traînant_ne_cree_pas_de_credit(self):
        d = ev(sim_cc0(attribution_text="Texte non exigé"))
        self.assertTrue(d.allowed, d.reasons)
        self.assertIsNone(d.credit_line)

    def test_registre_par_defaut_vide(self):
        self.assertEqual(default_registry(), ())
        export = evaluate_export((), {}, simulation=True, today=TODAY)
        self.assertTrue(export.allowed)
        self.assertEqual(export.credits, ())

    def test_export_mixte_credit_seulement_si_exige(self):
        entries = (sim_cc0(), sim_music())  # ordre inverse volontaire
        export = evaluate_export(
            entries,
            {"sim-music-a": HASH_A, "sim-broll-b": HASH_B},
            simulation=True,
            today=TODAY,
        )
        self.assertTrue(export.allowed, export)
        self.assertEqual(len(export.credits), 1)
        self.assertIn("CC-BY-4.0", export.credits[0])
        self.assertNotIn("YourCut", export.credits[0])

    def test_licence_hors_profil_complete_autorisee(self):
        entry = sim_music(
            licence_id="SimStock-License",
            licence_version="2026-01",
        )
        self.assertTrue(ev(entry).allowed, ev(entry).reasons)

    def test_fingerprint_stable_et_sensible_au_hash(self):
        self.assertEqual(entry_fingerprint(sim_music()), entry_fingerprint(sim_music()))
        self.assertNotEqual(
            entry_fingerprint(sim_music()),
            entry_fingerprint(sim_music(sha256=HASH_B)),
        )

    def test_flags_licence(self):
        self.assertEqual(licence_flags("CC-BY-NC-ND-4.0"), (True, True, False))
        self.assertEqual(licence_flags("Custom-NonCommercial-1"), (True, False, False))
        self.assertEqual(licence_flags("Custom-NoDerivatives-1"), (False, True, False))
        self.assertEqual(licence_flags("CC0-1.0"), (False, False, False))


class TestRefusLicence(unittest.TestCase):
    def assertRefused(self, entry, reason, **kwargs):
        d = ev(entry, **kwargs)
        self.assertFalse(d.allowed, d)
        self.assertIn(reason, d.reasons)
        self.assertIsNone(d.credit_line)

    def test_licence_inconnue_variantes(self):
        for bad in (None, "", "unknown", "inconnue", "royalty-free", "free",
                    "proprietary", "all-rights-reserved"):
            with self.subTest(licence=bad):
                self.assertRefused(sim_music(licence_id=bad), "licence_inconnue")

    def test_licence_non_verifiee(self):
        for bad in (False, 1, "yes", None):
            with self.subTest(verified=bad):
                self.assertRefused(
                    sim_music(licence_verified=bad), "licence_non_verifiee"
                )

    def test_version_flottante_ou_absente(self):
        for bad in (None, "", "latest", "*", ">=4.0", "4.x "):
            with self.subTest(version=bad):
                d = ev(sim_music(licence_version=bad))
                self.assertFalse(d.allowed, d)

    def test_version_incoherente_avec_id_cc(self):
        self.assertRefused(
            sim_music(licence_version="3.0"),
            "version_licence_incoherente_avec_id",
        )

    def test_source_absente_http_ou_avec_identifiants(self):
        for bad in (None, "", "http://example.invalid/x",
                    "https://user:pass@licenses.example.org/x",
                    "https://licenses.example.org/x#frag",
                    "pas-une-url"):
            with self.subTest(source=bad):
                self.assertRefused(
                    sim_music(source_url=bad),
                    "source_licence_absente_ou_non_https",
                )

    def test_source_reservee_refusee_hors_simulation(self):
        d = evaluate(sim_music(), simulation=False, today=TODAY)
        self.assertFalse(d.allowed)
        self.assertIn("source_licence_absente_ou_non_https", d.reasons)

    def test_source_reservee_refusee_si_asset_pas_sim(self):
        entry = sim_music(asset_id="music-a")
        self.assertRefused(entry, "source_licence_absente_ou_non_https")

    def test_date_absente_future_ou_datetime(self):
        for bad in (None, TODAY + timedelta(days=1),
                    datetime(2026, 12, 20, 12, 0), "2026-12-20"):
            with self.subTest(date=bad):
                self.assertRefused(
                    sim_music(verified_on=bad),
                    "date_verification_absente_invalide_ou_future",
                )

    def test_createur_ou_titre_placeholder(self):
        self.assertRefused(sim_music(creator="inconnu"),
                           "createur_manquant_ou_placeholder")
        self.assertRefused(sim_music(title=None),
                           "titre_manquant_ou_placeholder")
        self.assertRefused(sim_music(kind="font"), "type_asset_inconnu")
        self.assertRefused(sim_music(asset_id="Sim Music!"),
                           "asset_id_mal_forme")


class TestCommercialNcNd(unittest.TestCase):
    def test_commercial_inconnu_refuse_en_monetise(self):
        d = ev(sim_music(commercial_use=CommercialUse.UNKNOWN))
        self.assertFalse(d.allowed)
        self.assertIn("usage_commercial_inconnu", d.reasons)

    def test_commercial_interdit_refuse_en_monetise(self):
        entry = sim_music(
            licence_id="SimStock-License", licence_version="2026-01",
            commercial_use=CommercialUse.FORBIDDEN,
        )
        d = ev(entry)
        self.assertFalse(d.allowed)
        self.assertIn("usage_commercial_interdit", d.reasons)

    def test_nc_sans_decision_refuse_meme_non_monetise(self):
        for monetized in (True, False):
            with self.subTest(monetized=monetized):
                d = ev(sim_nc(), intent=Intent(monetized=monetized))
                self.assertFalse(d.allowed)
                self.assertIn("licence_nc_sans_decision", d.reasons)

    def test_nc_avec_decision_exacte_autorise_en_monetise(self):
        entry = sim_nc()
        d = ev(entry, decision=decision_for(entry))
        self.assertTrue(d.allowed, d.reasons)
        self.assertIsNotNone(d.credit_line)  # CC-BY-NC exige attribution

    def test_nd_sans_decision_refuse_meme_non_modifie(self):
        entry = sim_music(licence_id="CC-BY-ND-4.0")
        d = ev(entry, intent=Intent(monetized=True, modified=False))
        self.assertFalse(d.allowed)
        self.assertIn("licence_nd_sans_decision", d.reasons)
        d2 = ev(entry, decision=decision_for(entry, waivers=("nd",)))
        self.assertTrue(d2.allowed, d2.reasons)

    def test_nc_nd_decision_partielle_refusee(self):
        entry = sim_music(
            licence_id="CC-BY-NC-ND-4.0",
            commercial_use=CommercialUse.FORBIDDEN,
        )
        d = ev(entry, decision=decision_for(entry, waivers=("nc",)))
        self.assertFalse(d.allowed)
        self.assertIn("decision_clauses_ne_couvrent_pas_exactement", d.reasons)
        d2 = ev(entry, decision=decision_for(entry, waivers=("nd", "nc")))
        self.assertTrue(d2.allowed, d2.reasons)

    def test_decision_portee_inexacte_refusee(self):
        entry = sim_nc()
        cases = [
            ({"asset_id": "sim-autre"}, "decision_autre_asset"),
            ({"sha256": HASH_A}, "decision_hash_different"),
            ({"licence_id": "CC-BY-4.0"}, "decision_licence_differente"),
            ({"scope": "autre"}, "decision_portee_inconnue"),
            ({"decided_on": TODAY + timedelta(days=1)},
             "decision_date_invalide_ou_future"),
            ({"decision_id": "x"}, "decision_id_mal_forme"),
            ({"waivers": ("nc", "nc")}, "decision_clauses_mal_formees"),
            ({"waivers": ("nc", "sa")}, "decision_clauses_mal_formees"),
            ({"waivers": ()}, "decision_clauses_mal_formees"),
        ]
        for overrides, reason in cases:
            with self.subTest(overrides=overrides):
                d = ev(entry, decision=decision_for(entry, **overrides))
                self.assertFalse(d.allowed, d)
                self.assertIn(reason, d.reasons)

    def test_decision_ne_leve_pas_inconnu_ni_non_verifie(self):
        entry = sim_nc(licence_verified=False)
        d = ev(entry, decision=decision_for(entry))
        self.assertFalse(d.allowed)
        self.assertIn("licence_non_verifiee", d.reasons)

        entry2 = sim_nc(commercial_use=CommercialUse.UNKNOWN)
        d2 = ev(entry2, decision=decision_for(entry2))
        self.assertFalse(d2.allowed)
        self.assertIn("usage_commercial_inconnu", d2.reasons)

    def test_decision_inutile_sans_nc_nd_refusee(self):
        entry = sim_music()
        d = ev(entry, decision=decision_for(entry, waivers=("nc",)))
        self.assertFalse(d.allowed)
        self.assertIn("decision_inutile_sans_nc_nd", d.reasons)

    def test_declaration_commerciale_fausse_sur_nc_refusee_meme_avec_decision(self):
        entry = sim_nc(commercial_use=CommercialUse.ALLOWED)
        d = ev(entry, decision=decision_for(entry))
        self.assertFalse(d.allowed)
        self.assertIn("usage_commercial_incoherent_avec_licence", d.reasons)

    def test_attribution_incoherente_avec_profil(self):
        d = ev(sim_music(attribution_required=False, attribution_text=None))
        self.assertFalse(d.allowed)
        self.assertIn("attribution_incoherente_avec_licence", d.reasons)
        d2 = ev(sim_cc0(attribution_required=True, attribution_text="X"))
        self.assertFalse(d2.allowed)
        self.assertIn("attribution_incoherente_avec_licence", d2.reasons)


class TestAttributionRestrictionsHash(unittest.TestCase):
    def test_attribution_inconnue_refuse(self):
        for bad in (None, 1, "yes"):
            with self.subTest(attribution=bad):
                d = ev(sim_music(attribution_required=bad))
                self.assertFalse(d.allowed)
                self.assertIn("attribution_requise_inconnue", d.reasons)

    def test_texte_attribution_manquant_ou_multiligne(self):
        for bad in (None, "", "inconnu", "Ligne1\nLigne2 forgée"):
            with self.subTest(texte=bad):
                d = ev(sim_music(attribution_text=bad))
                self.assertFalse(d.allowed)
                self.assertIn("texte_attribution_manquant_ou_invalide", d.reasons)

    def test_restrictions_inconnues_ou_non_accusees(self):
        d = ev(sim_music(restrictions=None))
        self.assertIn("restrictions_inconnues", d.reasons)
        entry = sim_music(restrictions=("pas d'usage politique",))
        d2 = ev(entry)
        self.assertIn("restrictions_non_accusees", d2.reasons)
        d3 = ev(entry, intent=Intent(
            acknowledged_restrictions=frozenset({"pas d'usage politique"})))
        self.assertTrue(d3.allowed, d3.reasons)

    def test_sa_sans_restriction_declaree_refuse(self):
        entry = sim_music(licence_id="CC-BY-SA-4.0", restrictions=())
        d = ev(entry)
        self.assertFalse(d.allowed)
        self.assertIn("partage_a_l_identique_non_declare_en_restriction", d.reasons)

    def test_hash_non_epingle_ou_mal_forme(self):
        for bad in (None, "", HASH_A.upper(), HASH_A[:63], "0" * 64,
                    "a" * 64, "zz" + HASH_A[2:]):
            with self.subTest(hash=bad):
                d = ev(sim_music(sha256=bad))
                self.assertFalse(d.allowed)
                self.assertIn("hash_non_epingle_ou_mal_forme", d.reasons)

    def test_hash_presente_different_refuse(self):
        d = ev(sim_music(), presented_sha256=HASH_B)
        self.assertFalse(d.allowed)
        self.assertIn("hash_presente_different_du_hash_epingle", d.reasons)
        d2 = ev(sim_music(), presented_sha256="pas-un-hash")
        self.assertIn("hash_presente_mal_forme", d2.reasons)
        d3 = ev(sim_music(), presented_sha256=HASH_A)
        self.assertTrue(d3.allowed, d3.reasons)


class TestExport(unittest.TestCase):
    def test_export_hash_presente_obligatoire(self):
        export = evaluate_export(
            (sim_music(),), {}, simulation=True, today=TODAY)
        self.assertFalse(export.allowed)
        self.assertIn("hash_presente_absent_a_l_export",
                      export.per_asset[0].reasons)
        self.assertEqual(export.credits, ())

    def test_export_un_refus_refuse_tout_sans_credit(self):
        export = evaluate_export(
            (sim_music(), sim_nc()),
            {"sim-music-a": HASH_A, "sim-music-nc": HASH_C},
            simulation=True, today=TODAY,
        )
        self.assertFalse(export.allowed)
        self.assertEqual(export.credits, ())

    def test_export_doublons_et_inconnus(self):
        dup_id = evaluate_export(
            (sim_music(), sim_music(sha256=HASH_B)),
            {"sim-music-a": HASH_A}, simulation=True, today=TODAY)
        self.assertIn("asset_id_en_double", dup_id.bundle_reasons)

        dup_hash = evaluate_export(
            (sim_music(), sim_cc0(sha256=HASH_A)),
            {"sim-music-a": HASH_A, "sim-broll-b": HASH_A},
            simulation=True, today=TODAY)
        self.assertIn("hash_en_double_entre_assets", dup_hash.bundle_reasons)

        unknown = evaluate_export(
            (sim_music(),),
            {"sim-music-a": HASH_A, "sim-fantome": HASH_B},
            simulation=True, today=TODAY)
        self.assertIn("hash_presente_pour_asset_inconnu", unknown.bundle_reasons)
        self.assertFalse(unknown.allowed)

    def test_export_nc_avec_decision(self):
        entry = sim_nc()
        export = evaluate_export(
            (entry,), {"sim-music-nc": HASH_C},
            decisions={"sim-music-nc": decision_for(entry)},
            simulation=True, today=TODAY,
        )
        self.assertTrue(export.allowed, export)
        self.assertEqual(len(export.credits), 1)

    def test_credits_dedupliques_a_ligne_exacte(self):
        a = sim_music()
        b = sim_music(asset_id="sim-music-b", sha256=HASH_B,
                      source_url="https://example.invalid/licences/sim-music-a")
        export = evaluate_export(
            (a, b), {"sim-music-a": HASH_A, "sim-music-b": HASH_B},
            simulation=True, today=TODAY)
        self.assertTrue(export.allowed, export)
        self.assertEqual(len(export.credits), 1)



class TestCriticLoop(unittest.TestCase):
    """Contournements cherchés en passe adversariale, tous refusés."""

    def test_intention_non_booleenne_refusee(self):
        for bad in (Intent(monetized=0), Intent(monetized="non"),
                    Intent(modified=None)):
            with self.subTest(intent=bad):
                d = ev(sim_music(), intent=bad)
                self.assertFalse(d.allowed)
                self.assertIn("intention_mal_formee", d.reasons)

    def test_accuse_restrictions_en_chaine_ne_contourne_pas(self):
        entry = sim_music(restrictions=("pas d'usage politique",))
        d = ev(entry, intent=Intent(
            acknowledged_restrictions="pas d'usage politique et plus"))
        self.assertFalse(d.allowed)
        self.assertIn("intention_mal_formee", d.reasons)

    def test_licence_cc_minuscules_ne_contourne_pas_profil(self):
        entry = sim_nc(licence_id="cc-by-nc-4.0",
                       commercial_use=CommercialUse.ALLOWED)
        d = ev(entry, decision=decision_for(entry))
        self.assertFalse(d.allowed)
        self.assertIn("usage_commercial_incoherent_avec_licence", d.reasons)

    def test_source_avec_espace_refusee(self):
        d = ev(sim_music(source_url="https://example.invalid/a b"))
        self.assertFalse(d.allowed)
        self.assertIn("source_licence_absente_ou_non_https", d.reasons)

    def test_types_mal_formes_refuses_sans_crash(self):
        self.assertFalse(ev(None).allowed)
        self.assertFalse(ev(sim_nc(), decision="oui").allowed)
        export = evaluate_export((sim_music(),), "pas-un-dict",
                                 simulation=True, today=TODAY)
        self.assertFalse(export.allowed)
        self.assertIn("export_mal_forme", export.bundle_reasons)

    def test_export_accepte_generateur_sans_l_epuiser(self):
        export = evaluate_export(
            (e for e in (sim_music(),)), {"sim-music-a": HASH_A},
            simulation=True, today=TODAY)
        self.assertTrue(export.allowed, export)
        self.assertEqual(len(export.credits), 1)

    def test_texte_attribution_trop_long_refuse(self):
        d = ev(sim_music(attribution_text="x" * 501))
        self.assertFalse(d.allowed)
        self.assertIn("texte_attribution_manquant_ou_invalide", d.reasons)


if __name__ == "__main__":
    unittest.main()
