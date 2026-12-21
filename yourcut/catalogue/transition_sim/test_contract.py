"""Tests du contrat transitions IA — références calculées à la main."""

import copy
import json
import unittest
from fractions import Fraction

from .contract import (
    EASINGS,
    SCHEMA,
    TRANSITION_TYPES,
    TransitionError,
    describe_transition_types,
    preview_transition,
)


def r(num, den=1):
    return {"num": num, "den": den}


def base(**overrides):
    """Crossfade linéaire 2 s centré, poignées 5 s, aperçu complet."""
    request = {
        "schema": SCHEMA,
        "transition_type": "crossfade",
        "left_clip_id": "clip-a",
        "right_clip_id": "clip-b",
        "duration": r(2),
        "alignment": "center",
        "easing": "linear",
        "direction": "none",
        "softness": r(0),
        "left_handle": r(5),
        "right_handle": r(5),
        "sample_offsets": [r(0), r(1, 2), r(1), r(3, 2), r(2)],
    }
    request.update(overrides)
    return request


def frac(obj):
    return Fraction(obj["num"], obj["den"])


def weights(sample):
    return (frac(sample["left_weight"]), frac(sample["right_weight"]),
            frac(sample["matte_weight"]))


class PreviewReferenceTest(unittest.TestCase):
    def test_crossfade_lineaire_reference(self):
        out = preview_transition(base())
        self.assertEqual(out["matte"], "none")
        self.assertEqual(frac(out["required_left_handle"]), Fraction(1))
        self.assertEqual(frac(out["required_right_handle"]), Fraction(1))
        self.assertEqual(frac(out["remaining_left_handle"]), Fraction(4))
        self.assertEqual(frac(out["remaining_right_handle"]), Fraction(4))
        expected = [
            (Fraction(1), Fraction(0), Fraction(0)),
            (Fraction(3, 4), Fraction(1, 4), Fraction(0)),
            (Fraction(1, 2), Fraction(1, 2), Fraction(0)),
            (Fraction(1, 4), Fraction(3, 4), Fraction(0)),
            (Fraction(0), Fraction(1), Fraction(0)),
        ]
        self.assertEqual([weights(s) for s in out["samples"]], expected)

    def test_ease_in_out_cubic_au_quart(self):
        # u = 1/4 : u²(3−2u) = (1/16)(5/2) = 5/32.
        out = preview_transition(base(
            duration=r(4), easing="ease_in_out_cubic",
            sample_offsets=[r(0), r(1), r(4)]))
        self.assertEqual(frac(out["samples"][1]["progress_eased"]),
                         Fraction(5, 32))
        self.assertEqual(weights(out["samples"][1]),
                         (Fraction(27, 32), Fraction(5, 32), Fraction(0)))

    def test_easings_au_milieu(self):
        expected = {
            "linear": Fraction(1, 2),
            "ease_in_quad": Fraction(1, 4),
            "ease_out_quad": Fraction(3, 4),
            "ease_in_cubic": Fraction(1, 8),
            "ease_out_cubic": Fraction(7, 8),
            "ease_in_out_cubic": Fraction(1, 2),
        }
        self.assertEqual(set(expected), set(EASINGS))
        for easing, q in expected.items():
            with self.subTest(easing=easing):
                out = preview_transition(base(
                    easing=easing,
                    sample_offsets=[r(0), r(1), r(2)]))
                self.assertEqual(
                    frac(out["samples"][1]["right_weight"]), q)

    def test_fade_black_deux_phases(self):
        out = preview_transition(base(transition_type="fade_black"))
        self.assertEqual(out["matte"], "black")
        expected = [
            (Fraction(1), Fraction(0), Fraction(0)),
            (Fraction(1, 2), Fraction(0), Fraction(1, 2)),
            (Fraction(0), Fraction(0), Fraction(1)),
            (Fraction(0), Fraction(1, 2), Fraction(1, 2)),
            (Fraction(0), Fraction(1), Fraction(0)),
        ]
        self.assertEqual([weights(s) for s in out["samples"]], expected)

    def test_fade_white_cache_blanc_et_easing_sur_phases(self):
        # ease_in_quad à u=1/2 donne q=1/4 : encore en phase de
        # sortie, gauche 1−2q = 1/2, cache 2q = 1/2.
        out = preview_transition(base(
            transition_type="fade_white", easing="ease_in_quad",
            sample_offsets=[r(0), r(1), r(2)]))
        self.assertEqual(out["matte"], "white")
        self.assertEqual(weights(out["samples"][1]),
                         (Fraction(1, 2), Fraction(0), Fraction(1, 2)))

    def test_alignements_poignees_exactes(self):
        cases = {
            "center": (Fraction(3, 2), Fraction(3, 2)),
            "end_at_cut": (Fraction(3), Fraction(0)),
            "start_at_cut": (Fraction(0), Fraction(3)),
        }
        for alignment, (req_l, req_r) in cases.items():
            with self.subTest(alignment=alignment):
                out = preview_transition(base(
                    duration=r(3), alignment=alignment,
                    left_handle=r(req_l.numerator, req_l.denominator),
                    right_handle=r(req_r.numerator, req_r.denominator),
                    sample_offsets=[r(0), r(3)]))
                self.assertEqual(frac(out["required_left_handle"]), req_l)
                self.assertEqual(frac(out["required_right_handle"]),
                                 req_r)
                # Poignée exactement ajustée : reste 0, acceptée.
                self.assertEqual(frac(out["remaining_left_handle"]),
                                 Fraction(0))
                self.assertEqual(frac(out["remaining_right_handle"]),
                                 Fraction(0))

    def test_duree_une_frame_30000_1001(self):
        # Une frame à 30000/1001 fps dure exactement 1001/30000 s ;
        # centrée, chaque côté exige 1001/60000 s.
        out = preview_transition(base(
            duration=r(1001, 30000),
            left_handle=r(1001, 60000), right_handle=r(1001, 60000),
            sample_offsets=[r(0), r(1001, 60000), r(1001, 30000)]))
        self.assertEqual(frac(out["required_left_handle"]),
                         Fraction(1001, 60000))
        self.assertEqual(frac(out["samples"][1]["progress"]),
                         Fraction(1, 2))
        self.assertEqual(weights(out["samples"][1]),
                         (Fraction(1, 2), Fraction(1, 2), Fraction(0)))

    def test_wipe_slide_zoom_valides(self):
        out = preview_transition(base(
            transition_type="wipe", direction="left",
            softness=r(1, 4)))
        self.assertEqual(out["direction"], "left")
        self.assertEqual(frac(out["softness"]), Fraction(1, 4))
        for ttype, direction in (("slide", "up"), ("zoom", "none")):
            with self.subTest(ttype=ttype):
                out = preview_transition(base(
                    transition_type=ttype, direction=direction))
                self.assertEqual(out["transition_type"], ttype)

    def test_poids_somme_un_dense_tous_types_easings(self):
        offsets = [r(i, 16) for i in range(33)]  # 0..2 s
        for ttype, spec in TRANSITION_TYPES.items():
            for easing in EASINGS:
                with self.subTest(ttype=ttype, easing=easing):
                    out = preview_transition(base(
                        transition_type=ttype, easing=easing,
                        direction=("left" if spec["direction"]
                                   == "cardinal" else "none"),
                        sample_offsets=offsets))
                    seq = [weights(s) for s in out["samples"]]
                    self.assertEqual(seq[0],
                                     (Fraction(1), Fraction(0),
                                      Fraction(0)))
                    self.assertEqual(seq[-1],
                                     (Fraction(0), Fraction(1),
                                      Fraction(0)))
                    for left, right, matte in seq:
                        self.assertEqual(left + right + matte, 1)
                        for w in (left, right, matte):
                            self.assertTrue(Fraction(0) <= w <= 1)
                    rights = [w[1] for w in seq]
                    lefts = [w[0] for w in seq]
                    self.assertEqual(rights, sorted(rights))
                    self.assertEqual(lefts, sorted(lefts, reverse=True))

    def test_determinisme_non_mutation_json_payload_borne(self):
        request = base(
            duration=r(10), left_handle=r(10), right_handle=r(10),
            sample_offsets=[r(10 * i, 63) for i in range(64)])
        snapshot = copy.deepcopy(request)
        out1 = preview_transition(request)
        out2 = preview_transition(request)
        self.assertEqual(request, snapshot)  # demande non mutée
        self.assertEqual(out1, out2)  # déterministe
        payload = json.dumps(out1).encode("utf-8")
        self.assertLess(len(payload), 32_768)

    def test_catalogue_types_ferme(self):
        catalogue = describe_transition_types()
        self.assertEqual(
            set(catalogue),
            {"crossfade", "fade_black", "fade_white",
             "wipe", "slide", "zoom"})
        self.assertEqual(catalogue["wipe"],
                         {"direction": "cardinal", "matte": "none",
                          "softness": True})
        self.assertEqual(catalogue["fade_black"]["matte"], "black")


class RefusalTest(unittest.TestCase):
    def assertRefused(self, code, request):
        with self.assertRaises(TransitionError) as ctx:
            preview_transition(request)
        self.assertEqual(ctx.exception.code, code)

    def test_schema_et_cles_fermees(self):
        self.assertRefused("schema_invalid", base(schema="autre/9"))
        req = base()
        req["render"] = True  # aucun rendu réel dans ce contrat
        self.assertRefused("unknown_keys", req)
        req = base()
        req[42] = "clé non-texte"
        self.assertRefused("unknown_keys", req)
        req = base()
        del req["easing"]  # aucun défaut implicite
        self.assertRefused("missing_keys", req)
        self.assertRefused("request_invalid", ["pas", "un", "objet"])

    def test_type_ferme(self):
        self.assertRefused("missing_transition_type",
                           base(transition_type=None))
        self.assertRefused("missing_transition_type",
                           base(transition_type="  "))
        self.assertRefused("unknown_transition_type",
                           base(transition_type="glitch"))
        self.assertRefused("unknown_transition_type",
                           base(transition_type="Crossfade"))
        self.assertRefused("unknown_transition_type",
                           base(transition_type=["crossfade"]))

    def test_clips_identifies_et_distincts(self):
        self.assertRefused("same_clip", base(right_clip_id="clip-a"))
        for bad in ("", "a b", "../etc", "clip-a\n", "x" * 65, 42,
                    None):
            with self.subTest(bad=bad):
                self.assertRefused("clip_id_invalid",
                                   base(left_clip_id=bad))

    def test_duree_rationnelle_bornee(self):
        self.assertRefused("duration_out_of_range", base(duration=r(0)))
        self.assertRefused("duration_out_of_range",
                           base(duration=r(-1, 2)))
        self.assertRefused("duration_out_of_range",
                           base(duration=r(11),
                                sample_offsets=[r(0), r(11)]))
        # Exactement 10 s : accepté (borne incluse).
        preview_transition(base(
            duration=r(10), sample_offsets=[r(0), r(10)]))
        for bad in ({"num": 1.5, "den": 1}, {"num": True, "den": 1},
                    {"num": "2", "den": 1}, {"num": 1, "den": 0},
                    {"num": 1, "den": -2},
                    {"num": 1, "den": 1_000_001},
                    {"num": 10**12 + 1, "den": 1},
                    {"num": 1, "den": 1, "extra": 0}):
            with self.subTest(bad=bad):
                code = ("unknown_keys" if "extra" in bad
                        else "rational_invalid")
                self.assertRefused(code, base(duration=bad))

    def test_alignement_et_easing_sans_defaut(self):
        self.assertRefused("alignment_invalid", base(alignment="middle"))
        self.assertRefused("alignment_invalid", base(alignment=None))
        self.assertRefused("easing_unknown", base(easing="hold"))
        self.assertRefused("easing_unknown", base(easing="bezier_libre"))

    def test_direction_coherente_avec_type(self):
        self.assertRefused("direction_required",
                           base(transition_type="wipe",
                                direction="none"))
        self.assertRefused("direction_required",
                           base(transition_type="slide",
                                direction="none"))
        self.assertRefused("direction_forbidden",
                           base(direction="left"))
        self.assertRefused("direction_invalid",
                           base(transition_type="wipe",
                                direction="diagonal"))

    def test_softness_coherente_et_bornee(self):
        self.assertRefused("softness_forbidden", base(softness=r(1, 2)))
        self.assertRefused("softness_out_of_range",
                           base(transition_type="wipe", direction="left",
                                softness=r(3, 2)))
        self.assertRefused("softness_out_of_range",
                           base(transition_type="wipe", direction="left",
                                softness=r(-1, 2)))
        # Bornes incluses pour wipe : 0 et 1 acceptés.
        for ok in (r(0), r(1)):
            preview_transition(base(transition_type="wipe",
                                    direction="right", softness=ok))

    def test_poignees_insuffisantes_refusees_pas_raccourcies(self):
        # Centré 4 s : 2 s exigés à gauche, 1 s déclarée.
        self.assertRefused("insufficient_handle",
                           base(duration=r(4), left_handle=r(1),
                                sample_offsets=[r(0), r(4)]))
        self.assertRefused("insufficient_handle",
                           base(alignment="start_at_cut",
                                right_handle=r(1)))
        self.assertRefused("insufficient_handle",
                           base(alignment="end_at_cut",
                                left_handle=r(1)))
        self.assertRefused("handle_out_of_range",
                           base(left_handle=r(-1)))
        self.assertRefused("handle_out_of_range",
                           base(right_handle=r(86_401)))

    def test_apercu_obligatoire_et_complet(self):
        self.assertRefused("samples_invalid", base(sample_offsets=[]))
        self.assertRefused("samples_invalid", base(sample_offsets=None))
        self.assertRefused("too_many_samples",
                           base(sample_offsets=[r(i, 32)
                                                for i in range(65)]))
        self.assertRefused("samples_not_increasing",
                           base(sample_offsets=[r(0), r(1), r(1), r(2)]))
        self.assertRefused("samples_not_increasing",
                           base(sample_offsets=[r(0), r(2), r(1)]))
        self.assertRefused("sample_out_of_range",
                           base(sample_offsets=[r(0), r(3)]))
        self.assertRefused("sample_out_of_range",
                           base(sample_offsets=[r(-1), r(2)]))
        # Aperçu sans état initial ou sans état final : refusé.
        self.assertRefused("preview_endpoints_missing",
                           base(sample_offsets=[r(1, 2), r(2)]))
        self.assertRefused("preview_endpoints_missing",
                           base(sample_offsets=[r(0), r(3, 2)]))
        self.assertRefused("preview_endpoints_missing",
                           base(sample_offsets=[r(0)]))


if __name__ == "__main__":
    unittest.main()
