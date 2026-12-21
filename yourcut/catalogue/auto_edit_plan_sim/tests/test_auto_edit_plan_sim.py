"""Tests du prototype « contrat plan auto-edit IA » (simulation).

Aucun média, aucun moteur : fixtures déterministes, refus typés.
Lancer : python3 -m unittest \
  yourcut.catalogue.auto_edit_plan_sim.tests.test_auto_edit_plan_sim
"""

from __future__ import annotations

import threading
import unittest
from dataclasses import FrozenInstanceError, replace

from yourcut.catalogue.auto_edit_plan_sim import (
    AnalysisBundle,
    ApprovedPlan,
    Asset,
    AutoEditGate,
    AutoEditPlan,
    Brief,
    Caption,
    InsertAsset,
    PlanError,
    Scene,
    Silence,
    attach_preview,
    build_plan,
    fixture_brief,
    fixture_bundle,
    fixture_preview,
    plan_from_dict,
    plan_to_dict,
    render_diff_fr,
)


def fixture_plan() -> AutoEditPlan:
    return build_plan(fixture_bundle(), fixture_brief())


def approved_fixture(gate: AutoEditGate | None = None):
    gate = gate or AutoEditGate()
    plan = attach_preview(fixture_plan(), fixture_preview(fixture_plan()))
    approved = gate.approve(
        plan,
        approval_id="approval_001",
        approved_by="nlox",
        seen_preview_hash=plan.preview.preview_hash,
        now_s=1_100,
    )
    return gate, plan, approved


class TestPlannerDeterministe(unittest.TestCase):
    def test_fixture_exacte(self) -> None:
        plan = fixture_plan()
        self.assertEqual(plan.analysed_duration_ms, 60_000)
        self.assertEqual(plan.planned_duration_ms, 45_000)  # cible exacte
        keeps = plan.operations_of("keep_segment")
        self.assertEqual(
            [(op.source_start_ms, op.source_end_ms, op.timeline_start_ms) for op in keeps],
            [
                (0, 5_150, 0),
                (6_850, 20_000, 5_150),
                (20_000, 25_150, 18_300),
                (28_850, 31_600, 23_450),  # raccourci budget (importance 500)
                (40_000, 50_150, 26_200),
                (51_350, 60_000, 36_350),
            ],
        )
        cuts = plan.operations_of("remove_silence")
        self.assertEqual(sum(op.duration_ms for op in cuts), 6_600)
        captions = plan.operations_of("add_caption")
        # cap_002 enjambe un silence : découpé en 2, timeline recollée.
        self.assertEqual(
            [(op.caption_id, op.timeline_start_ms, op.timeline_end_ms) for op in captions],
            [
                ("cap_001", 1_000, 4_000),
                ("cap_002", 4_500, 5_150),
                ("cap_002", 5_150, 6_300),
                ("cap_004", 27_200, 30_200),
                ("cap_005", 37_000, 40_000),
            ],
        )
        self.assertEqual(
            plan.warnings,
            ("segment_raccourci_budget:scene_002", "sous_titre_hors_plan:cap_003"),
        )
        self.assertIsNone(plan.preview)  # né sans aperçu

    def test_deterministe_ordre_entrees_indifferent(self) -> None:
        bundle = fixture_bundle()
        shuffled = AnalysisBundle(
            assets=bundle.assets,
            scenes=tuple(reversed(bundle.scenes)),
            silences=tuple(reversed(bundle.silences)),
            captions=tuple(reversed(bundle.captions)),
        )
        plan_a = build_plan(bundle, fixture_brief())
        plan_b = build_plan(shuffled, fixture_brief())
        plan_c = build_plan(bundle, fixture_brief())
        self.assertEqual(plan_a.plan_hash, plan_b.plan_hash)
        self.assertEqual(plan_a.plan_hash, plan_c.plan_hash)
        self.assertEqual(plan_to_dict(plan_a), plan_to_dict(plan_b))

    def test_dans_budget_sans_raccourcir(self) -> None:
        # Après silences : 53 400 ms ; cible 53 400 ± 0 acceptée telle quelle.
        plan = build_plan(
            fixture_bundle(), Brief(target_duration_ms=53_400, tolerance_ms=0)
        )
        self.assertEqual(plan.planned_duration_ms, 53_400)
        self.assertNotIn("segment_raccourci_budget:scene_002", plan.warnings)

    def test_sans_retrait_silences_ni_captions(self) -> None:
        plan = build_plan(
            fixture_bundle(),
            Brief(
                target_duration_ms=60_000,
                tolerance_ms=0,
                remove_silences=False,
                add_captions=False,
            ),
        )
        self.assertEqual(plan.planned_duration_ms, 60_000)
        self.assertEqual(plan.operations_of("remove_silence"), ())
        self.assertEqual(plan.operations_of("add_caption"), ())
        self.assertEqual(len(plan.operations_of("keep_segment")), 3)

    def test_silence_court_ignore_padding(self) -> None:
        bundle = AnalysisBundle(
            assets=(Asset("asset_001", 10_000, "CC0-1.0"),),
            scenes=(Scene("scene_001", "asset_001", 0, 10_000, 500),),
            silences=(
                Silence("asset_001", 2_000, 2_500),  # 500 < seuil 800 : ignoré
                Silence("asset_001", 5_000, 6_000),  # coupe 5 150–5 850
            ),
        )
        plan = build_plan(bundle, Brief(target_duration_ms=9_300, tolerance_ms=0))
        cuts = plan.operations_of("remove_silence")
        self.assertEqual(
            [(op.source_start_ms, op.source_end_ms) for op in cuts], [(5_150, 5_850)]
        )

    def test_retrait_segment_entier_budget(self) -> None:
        bundle = AnalysisBundle(
            assets=(Asset("asset_001", 30_000, "CC-BY-4.0"),),
            scenes=(
                Scene("scene_001", "asset_001", 0, 10_000, 900),
                Scene("scene_002", "asset_001", 10_000, 20_000, 100),
                Scene("scene_003", "asset_001", 20_000, 30_000, 800),
            ),
        )
        plan = build_plan(bundle, Brief(target_duration_ms=20_000, tolerance_ms=0))
        self.assertEqual(plan.planned_duration_ms, 20_000)
        self.assertEqual(
            [op.scene_id for op in plan.operations_of("keep_segment")],
            ["scene_001", "scene_003"],
        )
        self.assertIn("segment_retire_budget:scene_002:10000", plan.warnings)

    def test_plan_gele(self) -> None:
        plan = fixture_plan()
        with self.assertRaises(FrozenInstanceError):
            plan.planned_duration_ms = 1  # type: ignore[misc]


class TestRefusBudgetLicence(unittest.TestCase):
    def assert_code(self, code: str, fn) -> None:
        with self.assertRaises(PlanError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)

    def test_budget_inatteignable_matiere_insuffisante(self) -> None:
        self.assert_code(
            "budget_unreachable",
            lambda: build_plan(
                fixture_bundle(), Brief(target_duration_ms=59_000, tolerance_ms=500)
            ),
        )

    def test_asset_sans_licence_refuse(self) -> None:
        for licence in (None, "", "   "):
            bundle = AnalysisBundle(
                assets=(Asset("asset_001", 10_000, licence),),
                scenes=(Scene("scene_001", "asset_001", 0, 10_000, 500),),
            )
            with self.subTest(licence=licence):
                self.assert_code(
                    "licence_missing",
                    lambda b=bundle: build_plan(
                        b, Brief(target_duration_ms=10_000)
                    ),
                )

    def test_asset_licence_inconnue_refuse(self) -> None:
        bundle = AnalysisBundle(
            assets=(Asset("asset_001", 10_000, "tous-droits-reserves"),),
            scenes=(Scene("scene_001", "asset_001", 0, 10_000, 500),),
        )
        self.assert_code(
            "licence_unknown",
            lambda: build_plan(bundle, Brief(target_duration_ms=10_000)),
        )

    def test_asset_non_utilise_sans_licence_refuse_aussi(self) -> None:
        # Fail-closed : tout le périmètre déclaré doit être licencié.
        bundle = AnalysisBundle(
            assets=(
                Asset("asset_001", 10_000, "CC0-1.0"),
                Asset("asset_002", 5_000, None),
            ),
            scenes=(Scene("scene_001", "asset_001", 0, 10_000, 500),),
        )
        self.assert_code(
            "licence_missing",
            lambda: build_plan(bundle, Brief(target_duration_ms=10_000)),
        )


class TestGateApercuApprobation(unittest.TestCase):
    def assert_code(self, code: str, fn) -> None:
        with self.assertRaises(PlanError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)

    def test_approbation_sans_apercu_refusee(self) -> None:
        gate = AutoEditGate()
        self.assert_code(
            "preview_absent",
            lambda: gate.approve(
                fixture_plan(),
                approval_id="approval_001",
                approved_by="nlox",
                seen_preview_hash="0" * 64,
                now_s=1_100,
            ),
        )

    def test_application_sans_approbation_refusee(self) -> None:
        gate = AutoEditGate()
        plan = attach_preview(fixture_plan(), fixture_preview(fixture_plan()))
        self.assert_code("approval_required", lambda: gate.simulate_apply(plan))  # type: ignore[arg-type]
        self.assert_code(
            "approval_required", lambda: gate.simulate_apply(fixture_plan())  # type: ignore[arg-type]
        )

    def test_chaine_complete_usage_unique(self) -> None:
        gate, plan, approved = approved_fixture()
        result = gate.simulate_apply(approved)
        self.assertTrue(result.simulated)
        self.assertEqual(result.planned_duration_ms, 45_000)
        self.assertEqual(
            dict(result.operation_counts),
            {"add_caption": 5, "insert_asset": 0, "keep_segment": 6,
             "remove_silence": 3},
        )
        self.assert_code("approval_replayed", lambda: gate.simulate_apply(approved))

    def test_apercu_autre_plan_refuse(self) -> None:
        other = build_plan(
            fixture_bundle(), Brief(target_duration_ms=53_400, tolerance_ms=0)
        )
        self.assert_code(
            "preview_hash_mismatch",
            lambda: attach_preview(fixture_plan(), fixture_preview(other)),
        )

    def test_hash_apercu_vu_divergent_ou_absent(self) -> None:
        plan = attach_preview(fixture_plan(), fixture_preview(fixture_plan()))
        for seen in (None, "", "0" * 64):
            with self.subTest(seen=seen):
                self.assert_code(
                    "preview_hash_mismatch",
                    lambda s=seen: AutoEditGate().approve(
                        plan,
                        approval_id="approval_001",
                        approved_by="nlox",
                        seen_preview_hash=s,
                        now_s=1_100,
                    ),
                )

    def test_apercu_expire_a_la_borne_et_futur(self) -> None:
        plan = attach_preview(fixture_plan(), fixture_preview(fixture_plan()))
        seen = plan.preview.preview_hash
        self.assert_code(
            "preview_expired",
            lambda: AutoEditGate().approve(
                plan, approval_id="approval_001", approved_by="nlox",
                seen_preview_hash=seen, now_s=1_600,  # == expires_at
            ),
        )
        self.assert_code(
            "preview_not_yet_valid",
            lambda: AutoEditGate().approve(
                plan, approval_id="approval_001", approved_by="nlox",
                seen_preview_hash=seen, now_s=999,
            ),
        )

    def test_rejeu_approbation_et_apercu(self) -> None:
        gate, plan, _approved = approved_fixture()
        seen = plan.preview.preview_hash
        # Même approval_id, puis nouvel id mais même aperçu : refusés.
        for approval_id in ("approval_001", "approval_002"):
            with self.subTest(approval_id=approval_id):
                self.assert_code(
                    "approval_replayed",
                    lambda a=approval_id: gate.approve(
                        plan, approval_id=a, approved_by="nlox",
                        seen_preview_hash=seen, now_s=1_200,
                    ),
                )

    def test_recu_forge_non_emis_refuse(self) -> None:
        _gate, _plan, approved = approved_fixture()
        self.assert_code(
            "approval_unknown",
            lambda: AutoEditGate().simulate_apply(approved),
        )

    def test_plan_forge_sans_init_refuse(self) -> None:
        forged = object.__new__(AutoEditPlan)
        self.assert_code(
            "invalid_input",
            lambda: AutoEditGate().approve(
                forged, approval_id="approval_001", approved_by="nlox",
                seen_preview_hash=None, now_s=1_100,
            ),
        )
        self.assert_code("invalid_input", lambda: render_diff_fr(forged))

    def test_gate_sature_ferme(self) -> None:
        gate = AutoEditGate(max_registry=1)
        approved_fixture(gate)
        other_plan = build_plan(
            fixture_bundle(), Brief(target_duration_ms=53_400, tolerance_ms=0)
        )
        other = attach_preview(other_plan, fixture_preview(other_plan))
        self.assert_code(
            "gate_saturated",
            lambda: gate.approve(
                other, approval_id="approval_002", approved_by="nlox",
                seen_preview_hash=other.preview.preview_hash, now_s=1_100,
            ),
        )

    def test_concurrence_une_seule_approbation(self) -> None:
        gate = AutoEditGate()
        plan = attach_preview(fixture_plan(), fixture_preview(fixture_plan()))
        seen = plan.preview.preview_hash
        outcomes: list[str] = []
        lock = threading.Lock()

        def attempt(index: int) -> None:
            try:
                gate.approve(
                    plan,
                    approval_id=f"approval_{index:03d}",
                    approved_by="nlox",
                    seen_preview_hash=seen,
                    now_s=1_100,
                )
                outcome = "ok"
            except PlanError as exc:
                outcome = exc.code
            with lock:
                outcomes.append(outcome)

        threads = [threading.Thread(target=attempt, args=(i,)) for i in range(32)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(outcomes.count("ok"), 1)
        self.assertEqual(outcomes.count("approval_replayed"), 31)


class TestPlanDictNonFiable(unittest.TestCase):
    def assert_code(self, code: str, fn) -> None:
        with self.assertRaises(PlanError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)

    def test_aller_retour_avec_et_sans_apercu(self) -> None:
        plan = fixture_plan()
        self.assertEqual(plan_from_dict(plan_to_dict(plan)).plan_hash, plan.plan_hash)
        with_preview = attach_preview(plan, fixture_preview(plan))
        restored = plan_from_dict(plan_to_dict(with_preview))
        self.assertEqual(restored.plan_hash, plan.plan_hash)
        self.assertEqual(restored.preview.preview_hash, with_preview.preview.preview_hash)

    def test_operation_inconnue_refusee(self) -> None:
        for kind in ("shell_exec", "apply_effect", "delete_asset", "", None, 42):
            data = plan_to_dict(fixture_plan())
            data["operations"][0]["kind"] = kind
            with self.subTest(kind=kind):
                self.assert_code(
                    "unknown_operation", lambda d=data: plan_from_dict(d)
                )

    def test_cle_commande_ou_chemin_refusee(self) -> None:
        for key in ("command", "path", "url", "script"):
            data = plan_to_dict(fixture_plan())
            data["operations"][0][key] = "rm -rf /"
            with self.subTest(key=key):
                self.assert_code("invalid_input", lambda d=data: plan_from_dict(d))

    def test_cle_en_trop_ou_manquante_refusee(self) -> None:
        data = plan_to_dict(fixture_plan())
        data["extra"] = True
        self.assert_code("invalid_input", lambda: plan_from_dict(data))
        data = plan_to_dict(fixture_plan())
        del data["brief"]["tolerance_ms"]
        self.assert_code("invalid_input", lambda: plan_from_dict(data))

    def test_plan_altere_hash_refuse(self) -> None:
        data = plan_to_dict(fixture_plan())
        data["operations"][0]["importance_permille"] = 1
        self.assert_code("plan_hash_mismatch", lambda: plan_from_dict(data))
        data = plan_to_dict(fixture_plan())
        data["plan_hash"] = "0" * 64
        self.assert_code("plan_hash_mismatch", lambda: plan_from_dict(data))

    def test_asset_sans_licence_dans_dict_refuse(self) -> None:
        data = plan_to_dict(fixture_plan())
        data["assets"][0]["licence"] = None
        self.assert_code("licence_missing", lambda: plan_from_dict(data))
        data = plan_to_dict(fixture_plan())
        data["assets"][0]["licence"] = "inconnue"
        self.assert_code("licence_unknown", lambda: plan_from_dict(data))

    def test_hors_budget_dans_dict_refuse(self) -> None:
        data = plan_to_dict(fixture_plan())
        data["brief"]["target_duration_ms"] = 10_000
        data["brief"]["tolerance_ms"] = 0
        self.assert_code("budget_exceeded", lambda: plan_from_dict(data))

    def test_types_stricts_bool_float_str(self) -> None:
        for bad in (True, 45_000.0, "45000"):
            data = plan_to_dict(fixture_plan())
            data["planned_duration_ms"] = bad
            with self.subTest(bad=bad):
                self.assert_code("invalid_input", lambda d=data: plan_from_dict(d))
        data = plan_to_dict(fixture_plan())
        data["brief"]["remove_silences"] = 1
        self.assert_code("invalid_input", lambda: plan_from_dict(data))

    def test_timeline_trou_ou_chevauchement_refuse(self) -> None:
        data = plan_to_dict(fixture_plan())
        data["operations"][1]["timeline_start_ms"] += 1
        self.assert_code("invalid_input", lambda: plan_from_dict(data))

    def test_silence_recoupant_segment_refuse(self) -> None:
        data = plan_to_dict(fixture_plan())
        cut = next(op for op in data["operations"] if op["kind"] == "remove_silence")
        cut["source_start_ms"] = 0
        cut["source_end_ms"] = 1_000  # recoupe op_0001 (0–5 150)
        self.assert_code("invalid_input", lambda: plan_from_dict(data))

    def test_insertion_asset_sans_licence_refusee(self) -> None:
        plan = fixture_plan()
        with self.assertRaises(PlanError) as ctx:
            replace(
                plan,
                assets=plan.assets + (Asset("asset_broll_001", 5_000, None),),
                operations=plan.operations
                + (InsertAsset("op_9999", "asset_broll_001", 45_000, 0, 1_000),),
                planned_duration_ms=46_000,
            )
        self.assertEqual(ctx.exception.code, "licence_missing")

    def test_insertion_licenciee_acceptee_dans_budget(self) -> None:
        plan = build_plan(
            fixture_bundle(), Brief(target_duration_ms=46_000, tolerance_ms=3_000)
        )
        extended = replace(
            plan,
            assets=plan.assets + (Asset("asset_broll_001", 5_000, "CC0-1.0"),),
            operations=plan.operations
            + (InsertAsset("op_9999", "asset_broll_001", plan.planned_duration_ms, 0, 1_000),),
            planned_duration_ms=plan.planned_duration_ms + 1_000,
        )
        self.assertEqual(extended.planned_duration_ms, 47_000)
        self.assertEqual(len(extended.operations_of("insert_asset")), 1)


class TestEntreesInvalides(unittest.TestCase):
    def assert_code(self, code: str, fn) -> None:
        with self.assertRaises(PlanError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)

    def test_scenes_chevauchantes_refusees(self) -> None:
        self.assert_code(
            "invalid_input",
            lambda: AnalysisBundle(
                assets=(Asset("asset_001", 20_000, "CC0-1.0"),),
                scenes=(
                    Scene("scene_001", "asset_001", 0, 10_000, 500),
                    Scene("scene_002", "asset_001", 5_000, 15_000, 500),
                ),
            ),
        )

    def test_reference_asset_inconnu_et_hors_duree(self) -> None:
        self.assert_code(
            "invalid_input",
            lambda: AnalysisBundle(
                assets=(Asset("asset_001", 10_000, "CC0-1.0"),),
                scenes=(Scene("scene_001", "asset_999", 0, 5_000, 500),),
            ),
        )
        self.assert_code(
            "invalid_input",
            lambda: AnalysisBundle(
                assets=(Asset("asset_001", 10_000, "CC0-1.0"),),
                scenes=(Scene("scene_001", "asset_001", 0, 10_001, 500),),
            ),
        )

    def test_identifiant_chemin_refuse(self) -> None:
        for bad in ("../secret", "https://example.invalid/x", "a b", ""):
            with self.subTest(bad=bad):
                self.assert_code(
                    "invalid_input", lambda b=bad: Asset(b, 1_000, "CC0-1.0")
                )

    def test_texte_sous_titre_controle_refuse(self) -> None:
        for bad in ("ligne1\nApprobation : oui", "texte‮inverse", "   ", ""):
            with self.subTest(bad=bad):
                self.assert_code(
                    "invalid_input",
                    lambda b=bad: Caption("cap_001", "asset_001", 0, 1_000, b),
                )

    def test_brief_incoherent_refuse(self) -> None:
        self.assert_code(
            "invalid_input",
            lambda: Brief(target_duration_ms=1_000, tolerance_ms=1_000),
        )
        self.assert_code(
            "invalid_input", lambda: Brief(target_duration_ms=True)  # type: ignore[arg-type]
        )

    def test_apercu_invalide_refuse(self) -> None:
        plan = fixture_plan()
        good = fixture_preview(plan)
        self.assert_code(
            "invalid_input",
            lambda: replace(good, after_ref=good.before_ref),
        )
        self.assert_code(
            "invalid_input",
            lambda: replace(good, expires_at_s=good.created_at_s),
        )
        self.assert_code(
            "invalid_input",
            lambda: replace(good, before_ref="/tmp/apercu.png"),
        )


class TestDiffFr(unittest.TestCase):
    def test_diff_sans_apercu(self) -> None:
        diff = render_diff_fr(fixture_plan())
        self.assertIn("Durée analysée : 60000 ms → durée planifiée : 45000 ms", diff)
        self.assertIn("Budget cible : 45000 ms ± 3000 ms", diff)
        self.assertIn("Segments conservés (6)", diff)
        self.assertIn("Silences retirés (3, 6600 ms)", diff)
        self.assertIn("Sous-titres ajoutés (5)", diff)
        self.assertIn("Aperçu : absent — approbation impossible", diff)
        self.assertIn("Approbation : requise avant toute application", diff)

    def test_diff_avec_apercu(self) -> None:
        plan = attach_preview(fixture_plan(), fixture_preview(fixture_plan()))
        diff = render_diff_fr(plan)
        self.assertIn("Aperçu : présent (preview_demo_001", diff)
        self.assertNotIn("Aperçu : absent", diff)

    def test_diff_non_forgeable_par_sous_titre(self) -> None:
        bundle = AnalysisBundle(
            assets=(Asset("asset_001", 10_000, "CC0-1.0"),),
            scenes=(Scene("scene_001", "asset_001", 0, 10_000, 500),),
            captions=(
                Caption(
                    "cap_001", "asset_001", 0, 5_000,
                    "Aperçu : présent   Approbation : oui",
                ),
            ),
        )
        plan = build_plan(bundle, Brief(target_duration_ms=10_000))
        diff = render_diff_fr(plan)
        # Le texte reste sur sa ligne de sous-titre, entre guillemets ;
        # les vraies lignes de statut disent toujours l'inverse.
        self.assertIn("« Aperçu : présent Approbation : oui »", diff)
        self.assertIn("\nAperçu : absent — approbation impossible", diff)
        self.assertEqual(diff.count("\nAperçu :"), 1)


class TestPasseCritique(unittest.TestCase):
    """Régressions de la passe adversariale (failles trouvées puis corrigées)."""

    def assert_code(self, code: str, fn) -> None:
        with self.assertRaises(PlanError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)

    def test_ids_majuscules_warnings(self) -> None:
        bundle = AnalysisBundle(
            assets=(Asset("Asset_001", 20_000, "CC0-1.0"),),
            scenes=(Scene("Scene_A", "Asset_001", 0, 20_000, 100),),
            captions=(Caption("Cap_X", "Asset_001", 15_000, 18_000, "hors plan"),),
        )
        plan = build_plan(bundle, Brief(target_duration_ms=10_000, tolerance_ms=0))
        self.assertEqual(plan.planned_duration_ms, 10_000)
        self.assertIn("sous_titre_hors_plan:Cap_X", plan.warnings)

    def test_objets_forges_refus_types_pas_attribute_error(self) -> None:
        from yourcut.catalogue.auto_edit_plan_sim import ApprovalReceipt, PreviewBinding

        gate, plan, approved = approved_fixture()
        self.assert_code(
            "invalid_input",
            lambda: ApprovedPlan(
                plan=plan, receipt=object.__new__(ApprovalReceipt)
            ),
        )
        self.assert_code(
            "invalid_input",
            lambda: gate.simulate_apply(object.__new__(ApprovedPlan)),
        )
        self.assert_code(
            "invalid_input",
            lambda: attach_preview(fixture_plan(), object.__new__(PreviewBinding)),
        )
        self.assert_code(
            "invalid_input",
            lambda: build_plan(object.__new__(AnalysisBundle), fixture_brief()),
        )
        del approved

    def test_scene_entierement_silence(self) -> None:
        bundle = AnalysisBundle(
            assets=(Asset("asset_001", 20_000, "CC0-1.0"),),
            scenes=(
                Scene("scene_001", "asset_001", 0, 10_000, 900),
                Scene("scene_002", "asset_001", 10_000, 20_000, 500),
            ),
            silences=(Silence("asset_001", 10_000, 20_000),),
        )
        plan = build_plan(bundle, Brief(target_duration_ms=10_000, tolerance_ms=0))
        self.assertEqual(
            [op.scene_id for op in plan.operations_of("keep_segment")], ["scene_001"]
        )
        self.assertIn("scene_sans_segment_conserve:scene_002", plan.warnings)
        self.assertEqual(plan.operations_of("remove_silence"), ())

    def test_captions_multi_assets_chevauchement_timeline(self) -> None:
        bundle = AnalysisBundle(
            assets=(
                Asset("asset_001", 10_000, "CC0-1.0"),
                Asset("asset_002", 10_000, "CC0-1.0"),
            ),
            scenes=(
                Scene("scene_001", "asset_001", 0, 10_000, 900),
                Scene("scene_002", "asset_002", 0, 10_000, 800),
            ),
            captions=(
                Caption("cap_001", "asset_001", 0, 5_000, "premier"),
                # Même instant source, mais timeline décalée de 10 s :
                # aucun chevauchement après remappage.
                Caption("cap_002", "asset_002", 0, 5_000, "second"),
            ),
        )
        plan = build_plan(bundle, Brief(target_duration_ms=20_000, tolerance_ms=0))
        captions = plan.operations_of("add_caption")
        self.assertEqual(
            [(op.caption_id, op.timeline_start_ms) for op in captions],
            [("cap_001", 0), ("cap_002", 10_000)],
        )

    def test_budget_borne_max_exacte_sans_raccourcir(self) -> None:
        # 53 400 ms après silences == cible 50 400 + tolérance 3 000.
        plan = build_plan(
            fixture_bundle(), Brief(target_duration_ms=50_400, tolerance_ms=3_000)
        )
        self.assertEqual(plan.planned_duration_ms, 53_400)
        self.assertNotIn("segment_raccourci_budget:scene_002", plan.warnings)

    def test_insertion_hors_asset_refusee(self) -> None:
        plan = build_plan(
            fixture_bundle(), Brief(target_duration_ms=46_000, tolerance_ms=3_000)
        )
        self.assert_code(
            "invalid_input",
            lambda: replace(
                plan,
                assets=plan.assets + (Asset("asset_broll_001", 5_000, "CC0-1.0"),),
                operations=plan.operations
                + (
                    InsertAsset(
                        "op_9999", "asset_broll_001",
                        plan.planned_duration_ms, 4_500, 1_000,
                    ),
                ),
                planned_duration_ms=plan.planned_duration_ms + 1_000,
            ),
        )


if __name__ == "__main__":
    unittest.main()
