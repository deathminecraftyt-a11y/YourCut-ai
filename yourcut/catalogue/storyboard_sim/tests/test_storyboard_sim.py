"""Tests du prototype storyboard script → plans IA (logique pure).

Positifs (découpage déterministe, proposition IA, aperçu, insertion
simulée), négatifs fail-closed (bornes, rationnels, assets par ID,
planche avant timeline) et concurrence simulée. Aucune génération.
"""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import threading
import unittest
from fractions import Fraction

from yourcut.catalogue.storyboard_sim import (
    AssetRef,
    Duration,
    PanelRef,
    PreviewBinding,
    Script,
    ScriptScene,
    Shot,
    StoryboardGate,
    StoryboardRefusal,
    attach_preview,
    build_storyboard,
    draft_from_script,
    storyboard_from_dict,
    storyboard_to_dict,
)

NOW = 1_800_000_000


def assets() -> tuple[AssetRef, ...]:
    return (
        AssetRef("perso_koba", "personnage", "Koba",
                 "propriete-utilisateur"),
        AssetRef("lieu_rue", "lieu", "Rue de nuit", "CC0-1.0"),
        AssetRef("style_neon", "style", "Néon doux", "CC-BY-4.0"),
        AssetRef("perso_invite", "personnage", "Invité",
                 "propriete-utilisateur"),
    )


def script() -> Script:
    # Scène 1 : 20 s (3 plans de 8 s max), scène 2 : 1/3 s à 24 fps
    # = 8 images exactes. Total rationnel 61/3 s.
    return Script(
        script_id="script_demo", title="Démo danse",
        scenes=(
            ScriptScene(
                scene_id="scene_rue", heading="EXT. RUE - NUIT",
                action="Koba danse sous un lampadaire.",
                target_duration=Duration(20, 1),
                asset_ids=("perso_koba", "lieu_rue", "style_neon"),
                dialogue="On y va !"),
            ScriptScene(
                scene_id="scene_flash", heading="INT. STUDIO - JOUR",
                action="Flash sur le sourire de l'invité.",
                target_duration=Duration(1, 3),
                asset_ids=("perso_invite",)),
        ))


def draft():
    return draft_from_script(script(), assets(), fps_num=24, fps_den=1)


def panel(shot_id: str) -> PanelRef:
    digest = hashlib.sha256(("panneau:" + shot_id).encode()).hexdigest()
    return PanelRef(shot_id=shot_id, panel_asset_id="pv_" + digest)


def with_preview(sb=None, **over):
    sb = sb if sb is not None else draft()
    fields = dict(
        preview_id="planche_1", storyboard_hash=sb.storyboard_hash,
        panels=tuple(panel(s.shot_id) for s in sb.shots),
        created_at_s=NOW, expires_at_s=NOW + 600)
    fields.update(over)
    return attach_preview(sb, PreviewBinding(**fields))


def approve(gate: StoryboardGate, sb, **over):
    fields = dict(approval_id="appro_1", approved_by="nlox",
                  seen_preview_hash=sb.preview.preview_hash, now_s=NOW + 10)
    fields.update(over)
    return gate.approve(sb, **fields)


class RefusalCase(unittest.TestCase):
    def assertRefused(self, code, fn, *args, **kwargs):
        with self.assertRaises(StoryboardRefusal) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code, ctx.exception.message)
        return ctx.exception


class TestDraftAndProposal(RefusalCase):
    def test_draft_deterministic_exact_rational_split(self):
        sb = draft()
        self.assertEqual(len(sb.shots), 4)  # 20 s / 8 s -> 3, + flash
        # 480 images / 3 = 160 chacune = 20/3 s ; flash 8 images = 1/3 s.
        self.assertEqual([s.duration.fraction for s in sb.shots],
                         [Fraction(20, 3)] * 3 + [Fraction(1, 3)])
        self.assertEqual(sb.total_duration, Fraction(61, 3))
        self.assertEqual(sb.total_duration, script().total_duration)
        self.assertEqual([s.camera for s in sb.shots],
                         ["plan_large", "plan_moyen", "plan_moyen",
                          "plan_large"])
        self.assertIsNone(sb.preview)
        self.assertEqual(draft().storyboard_hash, sb.storyboard_hash)

    def test_draft_remainder_frames_to_first_shots(self):
        sc = Script("script_reste", "Reste", (ScriptScene(
            "scene_a", "EXT. A", "Action.", Duration(25, 24),
            asset_ids=()),))
        sb = draft_from_script(sc, (), fps_num=24, fps_den=1,
                               max_shot_duration=Duration(1, 2))
        # 25 images, max 12/plan -> 3 plans : 9, 8, 8 images.
        self.assertEqual([s.duration.fraction for s in sb.shots],
                         [Fraction(9, 24), Fraction(8, 24),
                          Fraction(8, 24)])

    def test_ia_proposal_accepted_and_hash_bound(self):
        shots = (
            Shot("plan_a", "scene_rue", 0, "Koba entre dans la rue.",
                 "plan_large", "travelling_avant", Duration(12, 1),
                 ("perso_koba", "lieu_rue")),
            Shot("plan_b", "scene_rue", 1, "Gros plan sur les pas.",
                 "gros_plan", "fixe", Duration(8, 1), ("perso_koba",)),
            Shot("plan_c", "scene_flash", 2, "Sourire de l'invité.",
                 "tres_gros_plan", "fixe", Duration(1, 3),
                 ("perso_invite",)),
        )
        sb = build_storyboard(script(), assets(), shots,
                              fps_num=24, fps_den=1)
        self.assertEqual(sb.total_duration, Fraction(61, 3))
        altered = dataclasses.replace(
            shots[0], prompt="Koba entre ailleurs.")
        other = build_storyboard(
            script(), assets(), (altered,) + shots[1:],
            fps_num=24, fps_den=1)
        self.assertNotEqual(other.storyboard_hash, sb.storyboard_hash)

    def test_duration_normalised_and_frame_check(self):
        self.assertEqual(Duration(2, 4), Duration(1, 2))
        self.assertEqual(Duration(1, 3).frames_at(24, 1), 8)
        self.assertRefused("duration_not_frame_aligned",
                           Duration(1, 3).frames_at, 25, 1)

    def test_dict_roundtrip_and_no_media_fields(self):
        sb = with_preview()
        data = storyboard_to_dict(sb)
        self.assertEqual(storyboard_from_dict(copy.deepcopy(data))
                         .storyboard_hash, sb.storyboard_hash)
        flat = str(data)
        for forbidden in ("path", "url", "base64", "generated"):
            self.assertNotIn(forbidden, flat)

    def test_frozen(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            draft().fps_num = 25  # type: ignore[misc]


class TestBoundsAndRefusals(RefusalCase):
    def test_shot_duration_bounds(self):
        self.assertRefused("duration_out_of_bounds", Shot,
                           "plan_x", "scene_rue", 0, "Prompt.",
                           "plan_moyen", "fixe", Duration(1, 5))
        self.assertRefused("duration_out_of_bounds", Shot,
                           "plan_x", "scene_rue", 0, "Prompt.",
                           "plan_moyen", "fixe", Duration(31, 1))

    def test_rational_type_strictness(self):
        for num, den in ((True, 1), (1.0, 1), ("1", 1), (1, 0), (1, -2),
                         (-1, 2)):
            self.assertRefused("invalid_input", Duration, num, den)

    def test_non_frame_aligned_shot_refused_at_25fps(self):
        shots = (
            Shot("plan_a", "scene_rue", 0, "Rue.", "plan_large",
                 "fixe", Duration(20, 1)),
            Shot("plan_b", "scene_flash", 1, "Flash.", "gros_plan",
                 "fixe", Duration(1, 3)),
        )
        self.assertRefused("duration_not_frame_aligned", build_storyboard,
                           script(), assets(), shots,
                           fps_num=25, fps_den=1)

    def test_scene_sum_mismatch_refused(self):
        shots = (
            Shot("plan_a", "scene_rue", 0, "Rue.", "plan_large",
                 "fixe", Duration(19, 1)),
            Shot("plan_b", "scene_flash", 1, "Flash.", "gros_plan",
                 "fixe", Duration(1, 3)),
        )
        self.assertRefused("duration_mismatch", build_storyboard,
                           script(), assets(), shots,
                           fps_num=24, fps_den=1)

    def test_scene_uncovered_and_unknown_scene(self):
        only_rue = (Shot("plan_a", "scene_rue", 0, "Rue.",
                         "plan_large", "fixe", Duration(20, 1)),)
        self.assertRefused("scene_uncovered", build_storyboard,
                           script(), assets(), only_rue,
                           fps_num=24, fps_den=1)
        invented = (
            Shot("plan_a", "scene_rue", 0, "Rue.", "plan_large",
                 "fixe", Duration(20, 1)),
            Shot("plan_b", "scene_inventee", 1, "???", "gros_plan",
                 "fixe", Duration(1, 3)),
        )
        self.assertRefused("unknown_scene", build_storyboard,
                           script(), assets(), invented,
                           fps_num=24, fps_den=1)

    def test_interleaved_scenes_refused(self):
        sc = Script("script_ordre", "Ordre", (
            ScriptScene("scene_a", "A", "Action A.", Duration(2, 1)),
            ScriptScene("scene_b", "B", "Action B.", Duration(2, 1)),
        ))
        shots = (
            Shot("plan_1", "scene_a", 0, "A1.", "plan_moyen", "fixe",
                 Duration(1, 1)),
            Shot("plan_2", "scene_b", 1, "B1.", "plan_moyen", "fixe",
                 Duration(2, 1)),
            Shot("plan_3", "scene_a", 2, "A2.", "plan_moyen", "fixe",
                 Duration(1, 1)),
        )
        self.assertRefused("invalid_input", build_storyboard,
                           sc, (), shots, fps_num=24, fps_den=1)

    def test_index_gap_and_duplicate_shot_id(self):
        base = draft().shots
        gap = (base[0], dataclasses.replace(base[1], index=7)) + base[2:]
        self.assertRefused("invalid_input", build_storyboard,
                           script(), assets(), gap, fps_num=24, fps_den=1)
        dup = (base[0], dataclasses.replace(
            base[1], shot_id=base[0].shot_id)) + base[2:]
        self.assertRefused("invalid_input", build_storyboard,
                           script(), assets(), dup, fps_num=24, fps_den=1)

    def test_unknown_camera_movement_kind(self):
        self.assertRefused("invalid_input", Shot, "plan_x", "scene_rue",
                           0, "Prompt.", "drone_cinema", "fixe",
                           Duration(1, 1))
        self.assertRefused("invalid_input", Shot, "plan_x", "scene_rue",
                           0, "Prompt.", "plan_moyen", "teleportation",
                           Duration(1, 1))
        self.assertRefused("invalid_input", AssetRef, "asset_x",
                           "vehicule", "Voiture", "CC0-1.0")

    def test_asset_by_id_only_and_licence(self):
        for bad_id in ("/tmp/koba.png", "https://x.test/koba.png",
                       "../koba", "a b"):
            self.assertRefused("invalid_input", AssetRef, bad_id,
                               "personnage", "Koba", "CC0-1.0")
        no_licence = (AssetRef("perso_koba", "personnage", "Koba"),) \
            + assets()[1:]
        self.assertRefused("licence_missing", draft_from_script,
                           script(), no_licence, fps_num=24, fps_den=1)
        bad_licence = (dataclasses.replace(assets()[0],
                                           licence="vu-sur-internet"),) \
            + assets()[1:]
        self.assertRefused("licence_unknown", draft_from_script,
                           script(), bad_licence, fps_num=24, fps_den=1)

    def test_unknown_and_outside_scene_assets(self):
        shots = (
            Shot("plan_a", "scene_rue", 0, "Rue.", "plan_large",
                 "fixe", Duration(20, 1), ("perso_fantome",)),
            Shot("plan_b", "scene_flash", 1, "Flash.", "gros_plan",
                 "fixe", Duration(1, 3)),
        )
        self.assertRefused("unknown_asset", build_storyboard,
                           script(), assets(), shots,
                           fps_num=24, fps_den=1)
        outside = (
            Shot("plan_a", "scene_rue", 0, "Rue.", "plan_large",
                 "fixe", Duration(20, 1), ("perso_invite",)),
            Shot("plan_b", "scene_flash", 1, "Flash.", "gros_plan",
                 "fixe", Duration(1, 3)),
        )
        self.assertRefused("asset_outside_scene", build_storyboard,
                           script(), assets(), outside,
                           fps_num=24, fps_den=1)

    def test_text_bounds_and_controls(self):
        self.assertRefused("invalid_input", Shot, "plan_x", "scene_rue",
                           0, "x" * 501, "plan_moyen", "fixe",
                           Duration(1, 1))
        self.assertRefused("invalid_input", Shot, "plan_x", "scene_rue",
                           0, "Prompt\u202e inverse", "plan_moyen",
                           "fixe", Duration(1, 1))
        self.assertRefused("invalid_input", Script, "script_x", "Titre",
                           ())
        # Surrogate isolé : refus typé, pas un crash d'encodage du hash.
        self.assertRefused("invalid_input", Shot, "plan_x", "scene_rue",
                           0, "Prompt \ud800", "plan_moyen", "fixe",
                           Duration(1, 1))
        self.assertRefused("invalid_input", draft_from_script,
                           script(), assets(), fps_num=24.0, fps_den=1)

    def test_too_many_shots_per_scene_in_draft(self):
        sc = Script("script_long", "Long", (ScriptScene(
            "scene_a", "A", "Très longue action.", Duration(600, 1)),))
        self.assertRefused("too_many_shots", draft_from_script,
                           sc, (), fps_num=24, fps_den=1)

    def test_draft_scene_too_short(self):
        sc = Script("script_court", "Court", (ScriptScene(
            "scene_a", "A", "Éclair.", Duration(1, 24)),))
        self.assertRefused("duration_out_of_bounds", draft_from_script,
                           sc, (), fps_num=24, fps_den=1)

    def test_dict_forbidden_and_altered(self):
        data = storyboard_to_dict(with_preview())
        for key in ("path", "url", "generated_asset_id", "command"):
            bad = copy.deepcopy(data)
            bad["shots"][0][key] = "/tmp/plan.mp4"
            self.assertRefused("free_path_forbidden",
                               storyboard_from_dict, bad)
        # Prompt altéré : avec planche, c'est d'abord le lien aperçu
        # qui casse ; sans planche, le storyboard_hash re-dérivé.
        bad = copy.deepcopy(data)
        bad["shots"][0]["prompt"] = "Prompt altéré."
        self.assertRefused("preview_hash_mismatch",
                           storyboard_from_dict, bad)
        bad = storyboard_to_dict(draft())
        bad["shots"][0]["prompt"] = "Prompt altéré."
        self.assertRefused("storyboard_hash_mismatch",
                           storyboard_from_dict, bad)
        bad = copy.deepcopy(data)
        bad["version"] = "yourcut.storyboard-sim/99"
        self.assertRefused("invalid_input", storyboard_from_dict, bad)
        bad = copy.deepcopy(data)
        bad["surprise"] = True
        self.assertRefused("invalid_input", storyboard_from_dict, bad)
        self.assertRefused("storyboard_absent", storyboard_from_dict, None)


class TestPreviewGate(RefusalCase):
    def test_preview_must_cover_exactly_all_shots_in_order(self):
        sb = draft()
        panels = tuple(panel(s.shot_id) for s in sb.shots)
        self.assertRefused(
            "preview_incomplete", attach_preview, sb, PreviewBinding(
                "planche_x", sb.storyboard_hash, panels[:-1],
                NOW, NOW + 600))
        self.assertRefused(
            "preview_incomplete", attach_preview, sb, PreviewBinding(
                "planche_x", sb.storyboard_hash,
                tuple(reversed(panels)), NOW, NOW + 600))

    def test_preview_for_other_storyboard_and_duplicate_panel(self):
        sb = draft()
        panels = tuple(panel(s.shot_id) for s in sb.shots)
        self.assertRefused(
            "preview_hash_mismatch", attach_preview, sb, PreviewBinding(
                "planche_x", "0" * 64, panels, NOW, NOW + 600))
        same = (panels[0], dataclasses.replace(
            panels[1], panel_asset_id=panels[0].panel_asset_id)) \
            + panels[2:]
        self.assertRefused(
            "preview_unchanged", PreviewBinding, "planche_x",
            sb.storyboard_hash, same, NOW, NOW + 600)
        self.assertRefused(
            "free_path_forbidden", PanelRef, "plan_0001",
            "/tmp/panneau.png")

    def test_approve_without_preview_refused(self):
        gate = StoryboardGate()
        self.assertRefused(
            "preview_absent", gate.approve, draft(),
            approval_id="appro_1", approved_by="nlox",
            seen_preview_hash=None, now_s=NOW)

    def test_approve_seen_hash_expiry_and_future(self):
        sb = with_preview()
        gate = StoryboardGate()
        self.assertRefused("preview_hash_mismatch", approve, gate, sb,
                           seen_preview_hash="0" * 64)
        self.assertRefused("preview_expired", approve, gate, sb,
                           now_s=NOW + 600)  # borne expires_at incluse
        self.assertRefused("preview_not_yet_valid", approve, gate, sb,
                           now_s=NOW - 1)

    def test_approve_then_simulated_timeline_insert_exact(self):
        sb = with_preview()
        gate = StoryboardGate()
        gate.expect_storyboard(sb.storyboard_hash)
        approved = approve(gate, sb)
        result = gate.simulate_timeline_insert(approved)
        self.assertTrue(result.simulated)
        self.assertEqual(result.total_duration.fraction,
                         Fraction(61, 3))
        self.assertEqual(
            [op.timeline_start.fraction for op in result.operations],
            [Fraction(0), Fraction(20, 3), Fraction(40, 3),
             Fraction(20)])
        self.assertEqual([op.shot_id for op in result.operations],
                         [s.shot_id for s in sb.shots])
        self.assertEqual(result.operations[0].asset_ids,
                         ("perso_koba", "lieu_rue", "style_neon"))

    def test_timeline_insert_requires_approval_and_single_use(self):
        sb = with_preview()
        gate = StoryboardGate()
        self.assertRefused("approval_required",
                           gate.simulate_timeline_insert, sb)
        approved = approve(gate, sb)
        gate.simulate_timeline_insert(approved)
        self.assertRefused("approval_replayed",
                           gate.simulate_timeline_insert, approved)
        self.assertRefused("approval_replayed", approve, gate, sb,
                           approval_id="appro_2")

    def test_receipt_from_other_gate_refused(self):
        sb = with_preview()
        approved = approve(StoryboardGate(), sb)
        self.assertRefused("approval_unknown",
                           StoryboardGate().simulate_timeline_insert,
                           approved)

    def test_stale_storyboard_refused_at_approve_and_insert(self):
        sb = with_preview()
        gate = StoryboardGate()
        gate.expect_storyboard("f" * 64)
        self.assertRefused("stale_storyboard", approve, gate, sb)

        gate2 = StoryboardGate()
        gate2.expect_storyboard(sb.storyboard_hash)
        approved = approve(gate2, sb)
        gate2.expect_storyboard("f" * 64)  # remplacé après approbation
        self.assertRefused("stale_storyboard",
                           gate2.simulate_timeline_insert, approved)

    def test_gate_saturated_fail_closed(self):
        sb = with_preview()
        gate = StoryboardGate(max_registry=1)
        approve(gate, sb)
        other = with_preview(
            draft_from_script(
                Script("script_autre", "Autre", (ScriptScene(
                    "scene_a", "A", "Action.", Duration(2, 1)),)),
                (), fps_num=24, fps_den=1))
        self.assertRefused("gate_saturated", approve, gate, other,
                           approval_id="appro_2")

    def test_forged_storyboard_refused_by_gate(self):
        forged = object.__new__(type(draft()))
        gate = StoryboardGate()
        self.assertRefused(
            "invalid_input", gate.approve, forged,
            approval_id="appro_1", approved_by="nlox",
            seen_preview_hash="0" * 64, now_s=NOW)

    def test_concurrent_approvals_exactly_one_receipt(self):
        sb = with_preview()
        gate = StoryboardGate()
        results, refusals = [], []
        lock = threading.Lock()

        def attempt(i: int) -> None:
            try:
                approved = approve(gate, sb, approval_id=f"appro_{i}")
                with lock:
                    results.append(approved)
            except StoryboardRefusal as exc:
                with lock:
                    refusals.append(exc.code)

        threads = [threading.Thread(target=attempt, args=(i,))
                   for i in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(results), 1)
        self.assertEqual(refusals, ["approval_replayed"] * 15)


if __name__ == "__main__":
    unittest.main()
