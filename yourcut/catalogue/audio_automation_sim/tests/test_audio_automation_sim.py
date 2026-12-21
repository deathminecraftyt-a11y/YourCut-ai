"""Tests du prototype pur automation volume/pan — valeurs analytiques d'abord."""

import copy
import unittest
from fractions import Fraction

from yourcut.catalogue.audio_automation_sim import (
    AutomationError, AutomationLane, AutomationPoint, MixAutomationPlan,
    balance_gains, evaluate_lane, plan_digest, preview_samples,
    validate_plan_dict, validate_preview_dict, verify_preview,
)


def lane(kind, points, interpolation="linear"):
    return AutomationLane(kind, interpolation,
                          tuple(AutomationPoint(t, v) for t, v in points))


def ref_plan(**kw):
    base = dict(
        track_id="voix-01", duration_s=2, channels=2,
        volume_lane=lane("volume", [(0, 0), (1, 1), (2, "1/2")]),
        pan_lane=lane("pan", [(0, -1), (2, 1)]))
    base.update(kw)
    return MixAutomationPlan(**base)


class TestReferenceAnalytique(unittest.TestCase):
    def test_rampe_volume_exacte_aux_echantillons(self):
        # 8 kHz, stride 2000 => t = 0, 1/4, 1/2, 3/4, 1 s ; gain = t.
        p = preview_samples(ref_plan(), 8000, start_sample=0, count=5,
                            stride=2000)
        self.assertEqual([s.volume_gain for s in p.samples],
                         [Fraction(0), Fraction(1, 4), Fraction(1, 2),
                          Fraction(3, 4), Fraction(1)])
        self.assertEqual([s.time_s for s in p.samples],
                         [Fraction(i, 4) for i in range(5)])
        self.assertFalse(p.processing_performed)

    def test_pan_balance_lineaire_exacte(self):
        self.assertEqual(balance_gains(Fraction(-1)), (Fraction(1), Fraction(0)))
        self.assertEqual(balance_gains(Fraction(-1, 2)),
                         (Fraction(1), Fraction(1, 2)))
        self.assertEqual(balance_gains(Fraction(0)), (Fraction(1), Fraction(1)))
        self.assertEqual(balance_gains(Fraction(1, 2)),
                         (Fraction(1, 2), Fraction(1)))
        self.assertEqual(balance_gains(Fraction(1)), (Fraction(0), Fraction(1)))

    def test_gains_gauche_droite_combines(self):
        # t=1/2 s : volume 1/2, pan -1/2 => L=1/2, R=1/4.
        # t=1 s : volume 1, pan 0 => L=R=1.
        # t=3/2 s : volume 3/4, pan 1/2 => L=3/8, R=3/4.
        p = preview_samples(ref_plan(), 8000, start_sample=4000, count=3,
                            stride=4000)
        got = [(s.left_gain, s.right_gain) for s in p.samples]
        self.assertEqual(got, [(Fraction(1, 2), Fraction(1, 4)),
                               (Fraction(1), Fraction(1)),
                               (Fraction(3, 8), Fraction(3, 4))])
        self.assertEqual(p.sampled_max_left_gain, Fraction(1))
        self.assertEqual(p.sampled_min_pan, Fraction(-1, 2))
        self.assertIn("balance_linear_pan_law_not_constant_power", p.warnings)
        self.assertIn("sampled_extrema_not_curve_extrema", p.warnings)

    def test_tiers_exact_sans_flottant(self):
        plan = ref_plan(volume_lane=lane("volume", [(0, "1/3"), (1, "2/3")]),
                        pan_lane=None)
        value, region = evaluate_lane(plan.volume_lane, Fraction(1, 2))
        self.assertEqual((value, region), (Fraction(1, 2), "within"))
        value, _ = evaluate_lane(plan.volume_lane, Fraction(1, 3))
        self.assertEqual(value, Fraction(4, 9))  # 1/3 + (1/3)(1/3)

    def test_decimal_exact_et_chaine_rationnelle(self):
        point = AutomationPoint("0.1", "0.1")
        self.assertEqual(point.time_s, Fraction(1, 10))
        self.assertEqual(point.value, Fraction(1, 10))
        self.assertEqual(AutomationPoint(0, "2/4").value, Fraction(1, 2))

    def test_hold_et_discontinuite_signalee(self):
        plan = ref_plan(
            volume_lane=lane("volume", [(0, 1), (1, "1/4")], "hold"),
            pan_lane=None)
        p = preview_samples(plan, 8000, start_sample=0, count=3, stride=4000)
        self.assertEqual([s.volume_gain for s in p.samples],
                         [Fraction(1), Fraction(1), Fraction(1, 4)])
        self.assertIn("hold_discontinuity_volume", p.warnings)

    def test_extremites_maintenues_sans_extrapolation(self):
        plan = ref_plan(
            volume_lane=lane("volume", [("1/2", "1/2"), (1, 1)]),
            pan_lane=None)
        p = preview_samples(plan, 8000, start_sample=0, count=5, stride=4000)
        # t = 0, 1/2, 1, 3/2, 2 : avant premier et après dernier maintenus.
        self.assertEqual([s.volume_gain for s in p.samples],
                         [Fraction(1, 2), Fraction(1, 2), Fraction(1),
                          Fraction(1), Fraction(1)])
        self.assertEqual([s.volume_region for s in p.samples],
                         ["before_first", "within", "within",
                          "after_last", "after_last"])
        self.assertEqual(p.endpoint_hold_count, 3)
        self.assertIn("endpoint_hold_before_first_point", p.warnings)
        self.assertIn("endpoint_hold_after_last_point", p.warnings)

    def test_extrema_echantillonnes_pas_ceux_de_la_courbe(self):
        # Pic de courbe 1 à t=1/3, échantillons aux quarts : max vu 3/4.
        plan = ref_plan(
            volume_lane=lane("volume", [(0, 0), ("1/3", 1), (1, 0)]),
            pan_lane=None, duration_s=1)
        p = preview_samples(plan, 8000, start_sample=0, count=5, stride=2000)
        self.assertEqual(p.sampled_max_volume_gain, Fraction(3, 4))
        self.assertLess(p.sampled_max_volume_gain, Fraction(1))

    def test_lane_absente_defauts_explicites(self):
        plan = ref_plan(volume_lane=None)
        p = preview_samples(plan, 8000, count=2, stride=8000)
        self.assertEqual([s.volume_gain for s in p.samples],
                         [Fraction(1), Fraction(1)])
        self.assertEqual([s.volume_region for s in p.samples],
                         ["absent", "absent"])
        self.assertIn("volume_lane_absent_unity_gain", p.warnings)

    def test_mono_volume_miroir_signale(self):
        plan = MixAutomationPlan(
            "mono-01", 1, 1,
            volume_lane=lane("volume", [(0, "1/2"), (1, 1)]))
        p = preview_samples(plan, 8000, count=2, stride=8000)
        self.assertEqual([(s.left_gain, s.right_gain) for s in p.samples],
                         [(Fraction(1, 2), Fraction(1, 2)),
                          (Fraction(1), Fraction(1))])
        self.assertIn("mono_left_right_mirror", p.warnings)
        self.assertIn("pan_lane_absent_center", p.warnings)

    def test_gain_superieur_unite_signale_sans_clipping_modele(self):
        plan = ref_plan(volume_lane=lane("volume", [(0, 4)]), pan_lane=None)
        p = preview_samples(plan, 8000, count=1)
        self.assertEqual(p.sampled_max_left_gain, Fraction(4))
        self.assertIn("sampled_gain_above_unity_clipping_not_modeled",
                      p.warnings)

    def test_grande_lane_et_grand_apercu(self):
        points = [(Fraction(i, 512), Fraction(i % 5, 4)) for i in range(1024)]
        plan = MixAutomationPlan("big-01", 2, 2,
                                 volume_lane=lane("volume", points))
        p = preview_samples(plan, 48000, count=10_000, stride=9)
        self.assertEqual(len(p.samples), 10_000)
        self.assertEqual(p.samples[-1].sample_index, 89_991)


class TestSerialisationEtLiaison(unittest.TestCase):
    def test_aller_retour_plan_et_apercu(self):
        plan = ref_plan()
        self.assertEqual(validate_plan_dict(plan.to_dict()), plan)
        p = preview_samples(plan, 48000, start_sample=12000, count=4,
                            stride=12000)
        self.assertEqual(validate_preview_dict(p.to_dict()), p)
        self.assertEqual(p.plan_digest, plan_digest(plan))
        self.assertIs(verify_preview(plan, p), p)

    def test_digest_stable_et_sensible(self):
        self.assertEqual(plan_digest(ref_plan()), plan_digest(ref_plan()))
        autre = ref_plan(volume_lane=lane("volume", [(0, 0), (1, 1),
                                                     (2, "1/3")]))
        self.assertNotEqual(plan_digest(ref_plan()), plan_digest(autre))

    def test_apercu_autre_plan_refuse(self):
        p = preview_samples(ref_plan(), 8000, count=3, stride=8000)
        autre = ref_plan(pan_lane=lane("pan", [(0, 1), (2, -1)]))
        with self.assertRaises(AutomationError) as ctx:
            verify_preview(autre, p)
        self.assertEqual(ctx.exception.code, "apercu_non_conforme")

    def test_apercu_retouche_refuse_a_la_relecture(self):
        p = preview_samples(ref_plan(), 8000, count=3, stride=8000)
        d = copy.deepcopy(p.to_dict())
        d["sampled_max_volume_gain"] = "4"  # statistique forgée
        with self.assertRaises(AutomationError):
            validate_preview_dict(d)
        d = copy.deepcopy(p.to_dict())
        d["samples"][1]["left_gain"] = "1/3"  # incohérent avec balance
        with self.assertRaises(AutomationError):
            validate_preview_dict(d)
        d = copy.deepcopy(p.to_dict())
        d["processing_performed"] = True
        with self.assertRaises(AutomationError):
            validate_preview_dict(d)

    def test_plan_trafique_refuse(self):
        plan = ref_plan()
        for mutate in (
                lambda d: d.update(extra=1),
                lambda d: d.pop("channels"),
                lambda d: d["units"].update(time_s="ms"),
                lambda d: d["volume_lane"]["points"][1].update(value="2/2"),
                lambda d: d["volume_lane"]["points"][1].update(value=0.5),
                lambda d: d.update(channels=True),
                lambda d: d["pan_lane"].update(kind="volume")):
            d = copy.deepcopy(plan.to_dict())
            mutate(d)
            with self.assertRaises(AutomationError, msg=str(d)):
                validate_plan_dict(d)


class TestRefusFailClosed(unittest.TestCase):
    def assertRefus(self, code, fn):
        with self.assertRaises(AutomationError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)

    def test_types_inexacts_refuses(self):
        self.assertRefus("type_invalide", lambda: AutomationPoint(0, 0.5))
        self.assertRefus("type_invalide", lambda: AutomationPoint(0.0, 1))
        self.assertRefus("type_invalide", lambda: AutomationPoint(True, 1))
        self.assertRefus("type_invalide",
                         lambda: AutomationPoint(0, float("nan")))
        self.assertRefus("type_invalide",
                         lambda: AutomationPoint(0, float("inf")))

    def test_chaines_non_exactes_refusees(self):
        for bad in ("1e-1", " 1/2", "1/2 ", "+1/2", "1/0", "", "abc",
                    "1.5.2", "- 1", "1/2/3"):
            with self.assertRaises(AutomationError, msg=bad):
                AutomationPoint(0, bad)

    def test_rationnel_trop_complexe_refuse(self):
        self.assertRefus(
            "rationnel_trop_complexe",
            lambda: AutomationPoint(Fraction(1, 1_000_003), 1))
        self.assertRefus(
            "rationnel_trop_complexe",
            lambda: AutomationPoint(0, Fraction(1, 999_999_937)))

    def test_bornes_volume_pan_temps(self):
        self.assertRefus("hors_bornes",
                         lambda: lane("volume", [(0, "9/2")]))   # > 4
        self.assertRefus("hors_bornes",
                         lambda: lane("volume", [(0, "-1/2")]))  # < 0
        self.assertRefus("hors_bornes", lambda: lane("pan", [(0, "3/2")]))
        self.assertRefus("hors_bornes", lambda: lane("pan", [(0, "-3/2")]))
        self.assertRefus("hors_bornes", lambda: AutomationPoint(-1, 1))
        self.assertRefus("hors_bornes", lambda: AutomationPoint(86_401, 1))
        # Bornes incluses acceptées.
        lane("volume", [(0, 0), (1, 4)])
        lane("pan", [(0, -1), (1, 1)])

    def test_points_desordonnes_doublons_vides_trop_nombreux(self):
        self.assertRefus("points_non_croissants",
                         lambda: lane("volume", [(1, 1), (0, 1)]))
        self.assertRefus("points_non_croissants",
                         lambda: lane("volume", [(0, 1), (0, 1)]))
        self.assertRefus("nombre_points_invalide",
                         lambda: lane("volume", []))
        trop = [(Fraction(i, 1024), 1) for i in range(1025)]
        self.assertRefus("nombre_points_invalide",
                         lambda: lane("volume", trop))

    def test_lane_et_plan_invalides(self):
        self.assertRefus("lane_invalide", lambda: lane("mute", [(0, 1)]))
        self.assertRefus("interpolation_invalide",
                         lambda: lane("volume", [(0, 1)], "bezier"))
        self.assertRefus("aucune_automation",
                         lambda: MixAutomationPlan("t-01", 1, 2))
        self.assertRefus("pan_mono_refuse", lambda: MixAutomationPlan(
            "t-01", 1, 1, pan_lane=lane("pan", [(0, 0)])))
        self.assertRefus("lane_invalide", lambda: MixAutomationPlan(
            "t-01", 1, 2, volume_lane=lane("pan", [(0, 0)])))
        self.assertRefus("point_hors_duree", lambda: MixAutomationPlan(
            "t-01", 1, 2, volume_lane=lane("volume", [(0, 1), (2, 1)])))
        self.assertRefus("canaux_invalides", lambda: MixAutomationPlan(
            "t-01", 1, 3, volume_lane=lane("volume", [(0, 1)])))
        self.assertRefus("canaux_invalides", lambda: MixAutomationPlan(
            "t-01", 1, True, volume_lane=lane("volume", [(0, 1)])))
        self.assertRefus("hors_bornes", lambda: MixAutomationPlan(
            "t-01", 0, 2, volume_lane=lane("volume", [(0, 1)])))

    def test_track_id_chemin_refuse(self):
        for bad in ("../etc", "a/b", "a\\b", "", "-x", "a b", "a..b", 42):
            with self.assertRaises(AutomationError, msg=repr(bad)):
                MixAutomationPlan(bad, 1, 2,
                                  volume_lane=lane("volume", [(0, 1)]))

    def test_apercu_parametres_refuses(self):
        plan = ref_plan()
        self.assertRefus("hors_bornes",
                         lambda: preview_samples(plan, 7999))
        self.assertRefus("hors_bornes",
                         lambda: preview_samples(plan, 192_001))
        self.assertRefus("type_invalide",
                         lambda: preview_samples(plan, 48000.0))
        self.assertRefus("type_invalide",
                         lambda: preview_samples(plan, True))
        self.assertRefus("hors_bornes",
                         lambda: preview_samples(plan, 8000, start_sample=-1))
        self.assertRefus("hors_bornes",
                         lambda: preview_samples(plan, 8000, count=0))
        self.assertRefus("hors_bornes",
                         lambda: preview_samples(plan, 8000, count=10_001))
        self.assertRefus("hors_bornes",
                         lambda: preview_samples(plan, 8000, stride=0))
        self.assertRefus("type_invalide",
                         lambda: preview_samples(plan, 8000, count=2.0))

    def test_apercu_au_dela_duree_refuse_sans_clamp(self):
        plan = ref_plan()  # durée 2 s
        # Dernier échantillon exactement à 2 s : accepté.
        p = preview_samples(plan, 8000, start_sample=16000, count=1)
        self.assertEqual(p.samples[0].time_s, Fraction(2))
        self.assertRefus(
            "apercu_hors_duree",
            lambda: preview_samples(plan, 8000, start_sample=16001, count=1))
        self.assertRefus(
            "apercu_hors_duree",
            lambda: preview_samples(plan, 8000, count=3, stride=8001))


if __name__ == "__main__":
    unittest.main()
