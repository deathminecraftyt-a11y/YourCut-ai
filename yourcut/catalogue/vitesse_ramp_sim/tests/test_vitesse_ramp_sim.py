"""Tests du prototype contrat vitesse/ramp (logique pure).

Positifs exacts (rationnels, jamais de float toléré) et négatifs
fail-closed : NaN/infini, vitesse ≤ 0 ou hors borne, keyframes non
monotones, durée incohérente (y compris erreurs qui se compensent),
pitch non déclaré, aperçu absent/incomplet/d'une autre courbe.
Aucun rendu, aucun moteur.
"""

from __future__ import annotations

import copy
import dataclasses
import math
import unittest
from decimal import Decimal
from fractions import Fraction

from yourcut.catalogue.vitesse_ramp_sim import (
    MAX_KEYFRAMES,
    AudioPitch,
    Keyframe,
    PreviewReceipt,
    RampContract,
    VitesseRampRefusal,
    authorize_apply,
    build_contract,
    contract_from_dict,
    parse_exact_rational,
    preview_receipt_from_dict,
)


def kf(t, s, v) -> Keyframe:
    return Keyframe(timeline_time=t, source_time=s, speed=v)


def ramp(**over) -> RampContract:
    """Rampe 1x → 3x sur 4 s timeline, source 0 → 8 s (trapèze)."""
    fields = dict(
        keyframes=[kf(0, 0, 1), kf(4, 8, 3)],
        audio_pitch="preserve_pitch",
    )
    fields.update(over)
    return build_contract(**fields)


class RefusalCase(unittest.TestCase):
    def assertRefusal(self, code, fn, *args, **kwargs):
        with self.assertRaises(VitesseRampRefusal) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code, ctx.exception.message)
        return ctx.exception


class TestExactCurve(RefusalCase):
    def test_constant_speed_duration_recalculated(self):
        c = build_contract([kf(0, 0, 2), kf(5, 10, 2)], "follow_speed")
        self.assertEqual(c.timeline_duration, Fraction(5))
        self.assertEqual(c.source_duration, Fraction(10))
        self.assertEqual(c.segment_table(),
                         ((Fraction(5), Fraction(10), Fraction(2)),))

    def test_linear_ramp_trapezoid_exact(self):
        c = ramp()
        self.assertEqual(c.timeline_duration, Fraction(4))
        self.assertEqual(c.source_duration, Fraction(8))
        self.assertEqual(c.speed_at(0), Fraction(1))
        self.assertEqual(c.speed_at(1), Fraction(3, 2))
        self.assertEqual(c.speed_at(4), Fraction(3))
        # Intégrale exacte : source(2) = 1×2 + 2×2²/(2×4) = 3.
        self.assertEqual(c.source_at(2), Fraction(3))
        self.assertEqual(c.source_at(0), Fraction(0))
        self.assertEqual(c.source_at(4), Fraction(8))

    def test_multi_segment_with_source_offset(self):
        c = build_contract(
            [kf(0, 10, "1/2"), kf(2, 11, "1/2"), kf(5, "59/4", 2)],
            "preserve_pitch")
        self.assertEqual(c.source_start, Fraction(10))
        self.assertEqual(c.source_end, Fraction(59, 4))
        self.assertEqual(c.source_duration, Fraction(19, 4))
        self.assertEqual(c.timeline_duration, Fraction(5))
        self.assertEqual(
            c.segment_table(),
            ((Fraction(2), Fraction(1), Fraction(1, 2)),
             (Fraction(3), Fraction(15, 4), Fraction(5, 4))))
        self.assertEqual(c.preview_sample_times,
                         (Fraction(0), Fraction(1), Fraction(2),
                          Fraction(7, 2), Fraction(5)))

    def test_thirds_stay_exact(self):
        c = build_contract([kf(0, 0, "1/3"), kf(3, 2, 1)], "mute_audio")
        self.assertEqual(c.speed_at(1), Fraction(5, 9))
        self.assertEqual(c.source_at("3/2"), Fraction(3, 4))
        self.assertIsInstance(c.source_at(1), Fraction)

    def test_source_at_strictly_monotonic_on_samples(self):
        c = ramp()
        samples = [c.source_at(Fraction(i, 8)) for i in range(33)]
        for a, b in zip(samples, samples[1:]):
            self.assertLess(a, b)

    def test_declared_durations_matching_accepted(self):
        c = ramp(declared_timeline_duration="4",
                 declared_source_duration="8.0")
        self.assertEqual(c.source_duration, Fraction(8))

    def test_keyframes_as_dicts_and_immutability(self):
        c = build_contract(
            [{"timeline_time": "0", "source_time": "0", "speed": "1"},
             {"timeline_time": "4", "source_time": "8", "speed": "3"}],
            {"mode": "preserve_pitch"})
        self.assertEqual(c.contract_hash, ramp().contract_hash)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            c.keyframes[0].speed = Fraction(2)  # type: ignore[misc]

    def test_hash_deterministic_and_pitch_bound(self):
        self.assertEqual(ramp().contract_hash, ramp().contract_hash)
        self.assertNotEqual(
            ramp().contract_hash,
            ramp(audio_pitch="follow_speed").contract_hash)

    def test_dict_roundtrip(self):
        c = ramp()
        data = c.to_dict()
        self.assertEqual(data["keyframes"][1]["speed"], "3/1")
        self.assertEqual(data["preview_sample_times"],
                         ["0/1", "2/1", "4/1"])
        self.assertEqual(contract_from_dict(copy.deepcopy(data)), c)

    def test_speed_bounds_boundaries_accepted(self):
        slow = build_contract([kf(0, 0, "1/100"), kf(100, 1, "1/100")],
                              "mute_audio")
        fast = build_contract([kf(0, 0, 100), kf(1, 100, 100)],
                              "mute_audio")
        self.assertEqual(slow.speed_min, Fraction(1, 100))
        self.assertEqual(fast.speed_max, Fraction(100))


class TestPitchDeclared(RefusalCase):
    def test_preserve_pitch_factor_one(self):
        c = ramp()
        self.assertEqual(c.pitch_factors, (Fraction(1), Fraction(1)))
        self.assertEqual(c.pitch_factor_range, (Fraction(1), Fraction(1)))
        self.assertEqual(c.warnings, ())

    def test_follow_speed_factor_equals_speed(self):
        c = ramp(audio_pitch="follow_speed")
        self.assertEqual(c.pitch_factors, (Fraction(1), Fraction(3)))
        self.assertEqual(c.pitch_factor_range, (Fraction(1), Fraction(3)))
        self.assertEqual(c.warnings,
                         ("pitch_shift_beyond_octave_declared",))

    def test_mute_audio_factor_none(self):
        c = ramp(audio_pitch=AudioPitch(mode="mute_audio"))
        self.assertEqual(c.pitch_factors, (None, None))
        self.assertIsNone(c.pitch_factor_range)

    def test_preserve_extreme_warns_not_blocks(self):
        c = build_contract([kf(0, 0, 8), kf(1, 8, 8)], "preserve_pitch")
        self.assertEqual(c.warnings,
                         ("preserve_pitch_extreme_unverified",))

    def test_pitch_absent_refused(self):
        self.assertRefusal("pitch_undeclared", build_contract,
                           [kf(0, 0, 1), kf(1, 1, 1)])
        self.assertRefusal("pitch_undeclared", ramp, audio_pitch=None)
        self.assertRefusal("pitch_undeclared", AudioPitch, mode=None)

    def test_pitch_unknown_and_contradictory_refused(self):
        self.assertRefusal("pitch_invalid", ramp, audio_pitch="auto")
        self.assertRefusal(
            "pitch_invalid", ramp,
            audio_pitch={"mode": "preserve_pitch", "pitch_factor": "2"})
        self.assertRefusal("pitch_invalid", ramp, audio_pitch=42)


class TestPreviewMandatory(RefusalCase):
    def receipt(self, contract=None, samples=None):
        c = contract or ramp()
        return PreviewReceipt(
            contract_hash=c.contract_hash,
            sample_times=(c.preview_sample_times
                          if samples is None else samples))

    def test_authorize_with_full_preview(self):
        c = ramp()
        receipt = authorize_apply(c, self.receipt(c))
        self.assertEqual(receipt.contract_hash, c.contract_hash)
        self.assertEqual(receipt.timeline_duration, Fraction(4))
        self.assertEqual(receipt.source_duration, Fraction(8))
        self.assertEqual(receipt.verified_sample_times,
                         (Fraction(0), Fraction(2), Fraction(4)))
        self.assertEqual(receipt.audio_pitch_mode, "preserve_pitch")

    def test_superset_and_duplicates_tolerated(self):
        c = ramp()
        samples = list(c.preview_sample_times) + [Fraction(1, 3),
                                                  Fraction(2)]
        authorize_apply(c, self.receipt(c, samples))

    def test_preview_absent_refused(self):
        self.assertRefusal("preview_absent", authorize_apply, ramp(), None)
        self.assertRefusal("preview_absent", preview_receipt_from_dict,
                           None)
        self.assertRefusal("preview_absent", authorize_apply, ramp(),
                           "vu, promis")

    def test_preview_incomplete_missing_midpoint_refused(self):
        c = ramp()
        # Keyframes vus mais pas le milieu de segment : refus.
        exc = self.assertRefusal(
            "preview_incomplete", authorize_apply, c,
            self.receipt(c, [Fraction(0), Fraction(4)]))
        self.assertIn("2/1", exc.message)

    def test_preview_of_other_curve_refused(self):
        other = ramp(audio_pitch="follow_speed")
        self.assertRefusal("preview_mismatch", authorize_apply, ramp(),
                           self.receipt(other))

    def test_receipt_dict_roundtrip_and_strict_keys(self):
        c = ramp()
        receipt = preview_receipt_from_dict({
            "contract_hash": c.contract_hash,
            "sample_times": ["0", "2", "4"]})
        authorize_apply(c, receipt)
        self.assertRefusal(
            "preview_mismatch", preview_receipt_from_dict,
            {"contract_hash": c.contract_hash, "sample_times": [],
             "seen_by": "moi"})

    def test_forged_contract_and_receipt_refused(self):
        forged = object.__new__(RampContract)
        object.__setattr__(forged, "keyframes",
                           (kf(0, 0, 1), kf(4, 8, 3)))
        object.__setattr__(forged, "audio_pitch",
                           AudioPitch(mode="preserve_pitch"))
        object.__setattr__(forged, "contract_hash", "sha256:" + "0" * 64)
        self.assertRefusal("contract_hash_mismatch", authorize_apply,
                           forged, self.receipt())
        c = ramp()
        bad_receipt = object.__new__(PreviewReceipt)
        object.__setattr__(bad_receipt, "contract_hash", c.contract_hash)
        object.__setattr__(bad_receipt, "sample_times",
                           (float("nan"),))
        self.assertRefusal("nan_or_infinite", authorize_apply, c,
                           bad_receipt)


class TestRefusals(RefusalCase):
    def test_nan_and_infinite_everywhere(self):
        for bad in (float("nan"), float("inf"), float("-inf"),
                    "nan", "inf", "-Infinity", Decimal("NaN"),
                    Decimal("Infinity")):
            with self.subTest(bad=repr(bad)):
                self.assertRefusal("nan_or_infinite", kf, 0, 0, bad)
                self.assertRefusal("nan_or_infinite",
                                   parse_exact_rational, bad, "x")
        self.assertRefusal("nan_or_infinite", ramp().speed_at,
                           float("nan"))

    def test_float_and_other_non_exact_refused(self):
        for bad in (1.5, 2.0, True, None, [1], Decimal("1.5"),
                    "1e3", "1_0", " 1", "", "1/0", "1/2/3", "abc"):
            with self.subTest(bad=repr(bad)):
                self.assertRefusal("non_exact_number",
                                   parse_exact_rational, bad, "x")

    def test_exact_forms_accepted(self):
        self.assertEqual(parse_exact_rational("1.5", "x"), Fraction(3, 2))
        self.assertEqual(parse_exact_rational(".5", "x"), Fraction(1, 2))
        self.assertEqual(parse_exact_rational("6/4", "x"), Fraction(3, 2))
        self.assertEqual(parse_exact_rational(-2, "x"), Fraction(-2))

    def test_rational_out_of_bounds(self):
        self.assertRefusal("rational_out_of_bounds",
                           parse_exact_rational, "1/10000000000000", "x")
        self.assertRefusal("non_exact_number", parse_exact_rational,
                           "1" * 60, "x")

    def test_speed_non_positive_refused(self):
        for bad in (0, -1, "-1/2"):
            with self.subTest(bad=bad):
                self.assertRefusal("speed_non_positive", kf, 0, 0, bad)

    def test_speed_out_of_bounds_refused(self):
        self.assertRefusal("speed_out_of_bounds", kf, 0, 0, "1/101")
        self.assertRefusal("speed_out_of_bounds", kf, 0, 0, 101)

    def test_keyframes_not_monotonic_refused(self):
        # Timeline égale puis décroissante.
        self.assertRefusal(
            "keyframes_not_monotonic", build_contract,
            [kf(0, 0, 1), kf(2, 2, 1), kf(2, 3, 1)], "mute_audio")
        self.assertRefusal(
            "keyframes_not_monotonic", build_contract,
            [kf(0, 0, 1), kf(2, 2, 1), kf(1, 3, 1)], "mute_audio")
        # Source égale puis décroissante (vitesse positive l'interdit).
        self.assertRefusal(
            "keyframes_not_monotonic", build_contract,
            [kf(0, 5, 1), kf(2, 5, 1)], "mute_audio")
        self.assertRefusal(
            "keyframes_not_monotonic", build_contract,
            [kf(0, 5, 1), kf(2, 4, 1)], "mute_audio")

    def test_timeline_start_nonzero_and_too_few(self):
        self.assertRefusal(
            "timeline_start_nonzero", build_contract,
            [kf(1, 0, 1), kf(2, 1, 1)], "mute_audio")
        self.assertRefusal("invalid_contract", build_contract,
                           [kf(0, 0, 1)], "mute_audio")
        self.assertRefusal("invalid_contract", build_contract, [],
                           "mute_audio")
        self.assertRefusal("invalid_contract", build_contract,
                           "pas une liste", "mute_audio")
        self.assertRefusal(
            "invalid_contract", build_contract,
            [(0, 0, 1), (1, 1, 1)], "mute_audio")

    def test_too_many_keyframes_refused(self):
        self.assertRefusal(
            "too_many_keyframes", build_contract,
            [kf(0, 0, 1)] * (MAX_KEYFRAMES + 1), "mute_audio")

    def test_duration_incoherent_segment(self):
        # Déclaré 9 s source, trapèze 8 s : refus, pas d'arrondi.
        self.assertRefusal(
            "duration_incoherent", build_contract,
            [kf(0, 0, 1), kf(4, 9, 3)], "preserve_pitch")

    def test_duration_incoherent_cancelling_errors(self):
        # Total déclaré 4 = total recalculé 4, mais +1 puis −1 par
        # segment : le contrôle par segment doit refuser.
        exc = self.assertRefusal(
            "duration_incoherent", build_contract,
            [kf(0, 0, 1), kf(2, 3, 1), kf(4, 4, 1)], "preserve_pitch")
        self.assertIn("segment 0", exc.message)

    def test_declared_durations_incoherent(self):
        self.assertRefusal("duration_incoherent", ramp,
                           declared_timeline_duration="5")
        self.assertRefusal("duration_incoherent", ramp,
                           declared_source_duration="7.999")
        self.assertRefusal("nan_or_infinite", ramp,
                           declared_source_duration=float("nan"))

    def test_negative_and_oversize_times_refused(self):
        self.assertRefusal("invalid_contract", kf, -1, 0, 1)
        self.assertRefusal("invalid_contract", kf, 0, -1, 1)
        self.assertRefusal("invalid_contract", kf, 0, 86_401, 1)

    def test_evaluation_out_of_range_refused(self):
        c = ramp()
        self.assertRefusal("out_of_range", c.speed_at, -1)
        self.assertRefusal("out_of_range", c.source_at, "4.001")
        self.assertRefusal("non_exact_number", c.speed_at, 1.5)

    def test_from_dict_tampering_refused(self):
        data = ramp().to_dict()

        tampered = copy.deepcopy(data)
        tampered["audio_pitch"]["mode"] = "mute_audio"
        self.assertRefusal("contract_hash_mismatch",
                           contract_from_dict, tampered)

        tampered = copy.deepcopy(data)
        tampered["preview_sample_times"] = ["0/1", "4/1"]
        self.assertRefusal("preview_mismatch", contract_from_dict,
                           tampered)

        tampered = copy.deepcopy(data)
        tampered["source_duration"] = "9/1"
        self.assertRefusal("duration_incoherent", contract_from_dict,
                           tampered)

        tampered = copy.deepcopy(data)
        tampered["keyframes"][1]["speed"] = "nan"
        self.assertRefusal("nan_or_infinite", contract_from_dict,
                           tampered)

        tampered = copy.deepcopy(data)
        tampered["extra"] = True
        self.assertRefusal("invalid_contract", contract_from_dict,
                           tampered)

        tampered = copy.deepcopy(data)
        tampered["version"] = "yourcut.vitesse-ramp-sim/999"
        self.assertRefusal("invalid_contract", contract_from_dict,
                           tampered)

        self.assertRefusal("invalid_contract", contract_from_dict, None)

    def test_unbounded_iterables_refused_without_consuming(self):
        # Générateurs infinis : refus au plafond, pas de boucle sans fin.
        def infinite_keyframes():
            while True:
                yield kf(0, 0, 1)

        self.assertRefusal("too_many_keyframes", build_contract,
                           infinite_keyframes(), "mute_audio")

        def infinite_samples():
            while True:
                yield Fraction(0)

        self.assertRefusal(
            "preview_incomplete", PreviewReceipt,
            contract_hash=ramp().contract_hash,
            sample_times=infinite_samples())
        # Un générateur fini honnête reste accepté.
        c = build_contract(iter([kf(0, 0, 1), kf(1, 1, 1)]),
                           "mute_audio")
        self.assertEqual(c.timeline_duration, Fraction(1))

    def test_math_is_not_float(self):
        # Garde anti-régression : aucun résultat public n'est un float.
        c = ramp(audio_pitch="follow_speed")
        values = [c.timeline_duration, c.source_duration, c.speed_at(1),
                  c.source_at(1), c.speed_min, c.speed_max,
                  *c.pitch_factors, *c.preview_sample_times]
        for value in values:
            self.assertIsInstance(value, Fraction)
            self.assertNotIsInstance(value, float)
        self.assertFalse(math.isnan(float(c.source_duration)))


if __name__ == "__main__":
    unittest.main()
