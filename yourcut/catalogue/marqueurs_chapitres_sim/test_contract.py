"""Tests du contrat marqueurs/chapitres : fixture, refus, publication."""

import copy
import json
import unicodedata
import unittest
from fractions import Fraction

from .contract import (
    APPROVED_PLAN_SCHEMA,
    SCHEMA,
    MarkerChapterContractError,
    build_collection,
    export_chapters,
    format_timestamp,
    parse_rational,
    publish_chapters,
)
from .fixtures import FIXTURE_EXPORT_TEXT, FIXTURE_REQUEST


def req(**over):
    base = copy.deepcopy(FIXTURE_REQUEST)
    base.update(over)
    return base


def marker(marker_id="m1", kind="marker", start=None, title="Titre",
           end=None, color=None, comment=None):
    return {"id": marker_id, "kind": kind,
            "start": {"num": 10, "den": 1} if start is None else start,
            "end": end, "title": title, "color": color,
            "comment": comment}


def chapter(cid, num, title, den=1, end=None):
    return marker(cid, "chapter", {"num": num, "den": den}, title,
                  end=end)


class FixtureCollection(unittest.TestCase):
    def test_fixture_exact(self):
        out = build_collection(req())
        self.assertEqual(out["counts"], {"chapter": 3, "marker": 2})
        self.assertFalse(out["published"])
        self.assertTrue(out["simulated"])
        # 260/4 ressort réduit en 65/1 ; fin effective = chapitre
        # suivant, dernier chapitre jusqu'à la durée.
        milieu = out["markers"][1]
        self.assertEqual(milieu["start"], {"num": 65, "den": 1})
        self.assertEqual(milieu["effective_end"], {"num": 130, "den": 1})
        self.assertEqual(out["markers"][3]["effective_end"],
                         {"num": 200, "den": 1})
        json.dumps(out)  # sérialisable tel quel pour une IA

    def test_deterministic(self):
        self.assertEqual(build_collection(req()), build_collection(req()))
        self.assertEqual(export_chapters(req()), export_chapters(req()))

    def test_export_text_exact_both_profiles(self):
        for profile in ("generic", "youtube"):
            out = export_chapters(req(), profile=profile)
            self.assertEqual(out["text"], FIXTURE_EXPORT_TEXT)
            self.assertFalse(out["published"])
            self.assertEqual(out["status"], "local_export_only")
            self.assertTrue(out["export_id"].startswith("exp_"))

    def test_chapter_and_marker_same_time_allowed(self):
        # Déjà dans la fixture (chapitre + marqueur à 65 s) ; ordre
        # inverse au même temps = non monotone.
        bad = req()
        bad["markers"][1], bad["markers"][2] = \
            bad["markers"][2], bad["markers"][1]
        with self.assertRaises(MarkerChapterContractError) as ctx:
            build_collection(bad)
        self.assertEqual(ctx.exception.code, "not_monotone")

    def test_empty_collection_valid_but_no_export(self):
        out = build_collection(req(markers=[]))
        self.assertEqual(out["counts"], {"chapter": 0, "marker": 0})
        with self.assertRaises(MarkerChapterContractError) as ctx:
            export_chapters(req(markers=[]))
        self.assertEqual(ctx.exception.code, "no_chapters")

    def test_adjacent_ranges_and_end_at_duration_allowed(self):
        out = build_collection(req(markers=[
            marker("a", start={"num": 0, "den": 1},
                   end={"num": 10, "den": 1}),
            marker("b", start={"num": 10, "den": 1},
                   end={"num": 200, "den": 1}),
        ]))
        self.assertEqual(out["counts"]["marker"], 2)

    def test_marker_range_overlapping_chapter_allowed(self):
        out = build_collection(req(markers=[
            chapter("c1", 0, "Intro"),
            marker("z", start={"num": 5, "den": 1},
                   end={"num": 50, "den": 1}),
        ]))
        self.assertEqual(out["counts"], {"chapter": 1, "marker": 1})

    def test_title_nfc_normalized_and_bound_exact(self):
        nfd = unicodedata.normalize("NFD", "Café")
        out = build_collection(req(markers=[
            chapter("c1", 0, nfd), chapter("c2", 20, "x" * 100)]))
        self.assertEqual(out["markers"][0]["title"], "Café")
        self.assertTrue(unicodedata.is_normalized(
            "NFC", out["markers"][0]["title"]))

    def test_zwj_title_allowed_bidi_refused(self):
        # Emoji composé avec ZWJ : légitime, ne pas le casser.
        out = build_collection(req(markers=[
            chapter("c1", 0, "Famille \U0001F468\u200d\U0001F469")]))
        self.assertIn("\u200d", out["markers"][0]["title"])

    def test_timestamp_floor_and_hours(self):
        self.assertEqual(format_timestamp(Fraction(0)), "00:00")
        self.assertEqual(format_timestamp(Fraction(131, 2)), "01:05")
        self.assertEqual(format_timestamp(Fraction(3725)), "1:02:05")
        self.assertEqual(
            parse_rational({"num": 1001 * 1001, "den": 30000}, "t"),
            Fraction(1002001, 30000))


class Refusals(unittest.TestCase):
    def assert_refused(self, code, request):
        with self.assertRaises(MarkerChapterContractError) as ctx:
            build_collection(request)
        self.assertEqual(ctx.exception.code, code)

    def test_schema_and_unknown_keys(self):
        self.assert_refused("schema_invalid", req(schema="autre/1"))
        self.assert_refused("unknown_keys", req(path="/tmp/x.mp4"))
        bad = req()
        bad["markers"][0]["url"] = "https://exemple.invalid"
        self.assert_refused("marker_invalid", bad)
        missing = req()
        del missing["markers"]
        self.assert_refused("request_invalid", missing)

    def test_asset_id_not_a_path(self):
        for bad_id in ("../secret", "/tmp/x", "https://x", "", "a b"):
            self.assert_refused("asset_id_invalid", req(asset_id=bad_id))

    def test_negative_and_invalid_times(self):
        self.assert_refused("time_negative", req(markers=[
            marker(start={"num": -1, "den": 1})]))
        self.assert_refused("time_negative", req(
            duration={"num": -200, "den": 1}))
        for bad_start, code in (
                ({"num": 1, "den": 0}, "time_invalid"),
                ({"num": 1, "den": -2}, "time_invalid"),
                ({"num": 1.0, "den": 1}, "time_invalid"),   # flottant
                ({"num": True, "den": 1}, "time_invalid"),  # booléen
                ({"num": "10", "den": 1}, "time_invalid"),
                (10, "time_invalid"),
                ({"num": 10}, "time_invalid"),
                ({"num": 1, "den": 1_000_001}, "time_out_of_bounds"),
                ({"num": 2 ** 64, "den": 1}, "time_invalid")):
            self.assert_refused(code, req(markers=[marker(start=bad_start)]))

    def test_duration_bounds(self):
        self.assert_refused("duration_invalid",
                            req(duration={"num": 0, "den": 1}))
        self.assert_refused("duration_invalid",
                            req(duration={"num": 43201, "den": 1}))
        out = build_collection(req(duration={"num": 43200, "den": 1},
                                   markers=[]))
        self.assertEqual(out["duration"], {"num": 43200, "den": 1})

    def test_start_and_end_out_of_bounds(self):
        self.assert_refused("time_out_of_bounds", req(markers=[
            marker(start={"num": 200, "den": 1})]))  # == durée
        self.assert_refused("time_out_of_bounds", req(markers=[
            marker(start={"num": 199, "den": 1},
                   end={"num": 201, "den": 1})]))
        self.assert_refused("range_invalid", req(markers=[
            marker(start={"num": 10, "den": 1},
                   end={"num": 10, "den": 1})]))
        self.assert_refused("range_invalid", req(markers=[
            marker(start={"num": 10, "den": 1},
                   end={"num": 5, "den": 1})]))

    def test_duplicates(self):
        self.assert_refused("duplicate_id", req(markers=[
            marker("m1", start={"num": 1, "den": 1}),
            marker("m1", start={"num": 2, "den": 1})]))
        # Doublon déguisé en fraction non réduite : 1/2 == 2/4.
        self.assert_refused("duplicate_time", req(markers=[
            chapter("c1", 1, "A", den=2),
            chapter("c2", 2, "B", den=4)]))
        self.assert_refused("duplicate_time", req(markers=[
            marker("a", start={"num": 10, "den": 1}),
            marker("b", start={"num": 10, "den": 1}, title="Autre")]))

    def test_not_monotone_never_resorted(self):
        self.assert_refused("not_monotone", req(markers=[
            chapter("c1", 65, "Milieu"), chapter("c2", 0, "Intro")]))

    def test_overlaps_same_kind(self):
        self.assert_refused("overlap", req(markers=[
            marker("a", start={"num": 0, "den": 1},
                   end={"num": 30, "den": 1}),
            marker("b", start={"num": 20, "den": 1},
                   end={"num": 40, "den": 1})]))
        # Chapitre à fin explicite débordant sur le chapitre suivant.
        self.assert_refused("overlap", req(markers=[
            chapter("c1", 0, "A", end={"num": 80, "den": 1}),
            chapter("c2", 65, "B")]))
        # Marqueur ponctuel à l'intérieur d'un marqueur intervalle.
        self.assert_refused("overlap", req(markers=[
            marker("a", start={"num": 0, "den": 1},
                   end={"num": 30, "den": 1}),
            marker("b", start={"num": 20, "den": 1})]))

    def test_title_rules(self):
        for bad_title, code in (
                ("", "title_invalid"),
                ("x" * 101, "title_too_long"),
                (" Intro", "title_invalid"),
                ("Intro\n00:01 Faux chapitre", "title_invalid"),
                ("Intro\rSuite", "title_invalid"),
                ("Intro\u202eSuite", "title_invalid"),  # bidi
                (42, "title_invalid")):
            self.assert_refused(code, req(markers=[
                chapter("c1", 0, bad_title)]))

    def test_kind_color_comment_id(self):
        self.assert_refused("kind_invalid", req(markers=[
            marker(kind="bookmark")]))
        self.assert_refused("color_invalid", req(markers=[
            marker(color="#ff0000")]))
        self.assert_refused("comment_invalid", req(markers=[
            marker(comment="x" * 501)]))
        self.assert_refused("comment_invalid", req(markers=[
            marker(comment="ligne1\nligne2")]))
        self.assert_refused("id_invalid", req(markers=[
            marker(marker_id="../x")]))

    def test_too_many_markers(self):
        many = [marker(f"m{i}", start={"num": i, "den": 10})
                for i in range(1001)]
        self.assert_refused("markers_invalid", req(markers=many))


class ExportRefusals(unittest.TestCase):
    def assert_export_refused(self, code, request, profile="generic"):
        with self.assertRaises(MarkerChapterContractError) as ctx:
            export_chapters(request, profile=profile)
        self.assertEqual(ctx.exception.code, code)

    def test_unknown_profile(self):
        self.assert_export_refused("profile_invalid", req(),
                                   profile="tiktok")

    def test_same_exported_second_refused(self):
        # 65,2 s et 65,8 s : distincts en rationnel, même 01:05.
        self.assert_export_refused("export_duplicate_timestamp",
                                   req(markers=[
                                       chapter("c1", 326, "A", den=5),
                                       chapter("c2", 329, "B", den=5)]))

    def test_youtube_simulated_rules(self):
        self.assert_export_refused(
            "first_chapter_not_zero",
            req(markers=[chapter("c1", 5, "A"), chapter("c2", 65, "B"),
                         chapter("c3", 130, "C")]), profile="youtube")
        self.assert_export_refused(
            "too_few_chapters",
            req(markers=[chapter("c1", 0, "A"),
                         chapter("c2", 65, "B")]), profile="youtube")
        self.assert_export_refused(
            "chapter_too_short",
            req(markers=[chapter("c1", 0, "A"), chapter("c2", 5, "B"),
                         chapter("c3", 130, "C")]), profile="youtube")
        # Les mêmes collections passent en profil générique.
        out = export_chapters(
            req(markers=[chapter("c1", 5, "A"), chapter("c2", 65, "B")]))
        self.assertEqual(out["text"], "00:05 A\n01:05 B")


class PublicationGate(unittest.TestCase):
    def plan(self, export, **over):
        base = {"schema": APPROVED_PLAN_SCHEMA, "plan_id": "plan_001",
                "asset_id": export["asset_id"],
                "export_id": export["export_id"], "approved": True}
        base.update(over)
        return base

    def assert_publish_refused(self, code, export, plan=None):
        with self.assertRaises(MarkerChapterContractError) as ctx:
            publish_chapters(export, plan)
        self.assertEqual(ctx.exception.code, code)

    def test_never_automatic(self):
        export = export_chapters(req())
        self.assert_publish_refused("plan_not_approved", export)
        self.assert_publish_refused("plan_not_approved", export,
                                    self.plan(export, approved=False))
        self.assert_publish_refused(
            "plan_mismatch", export,
            self.plan(export, export_id="exp_autre"))
        self.assert_publish_refused(
            "plan_mismatch", export,
            self.plan(export, asset_id="asset_autre"))

    def test_approved_plan_still_simulated(self):
        export = export_chapters(req())
        out = publish_chapters(export, self.plan(export))
        self.assertFalse(out["published"])
        self.assertTrue(out["simulated"])
        self.assertEqual(out["operation"]["text"], FIXTURE_EXPORT_TEXT)

    def test_tampered_export_refused(self):
        export = export_chapters(req())
        forged = copy.deepcopy(export)
        forged["text"] += "\n03:00 Injecté"
        self.assert_publish_refused("export_tampered", forged,
                                    self.plan(export))

    def _recompute_id(self, forged):
        import hashlib
        payload = {k: forged[k] for k in
                   ("schema", "asset_id", "profile", "duration",
                    "chapters", "text")}
        forged["export_id"] = "exp_" + hashlib.sha256(json.dumps(
            payload, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True).encode()).hexdigest()[:32]
        return forged

    def test_forged_export_with_recomputed_id_refused(self):
        # Id recalculé cohérent, mais texte incohérent avec les
        # chapitres : la revalidation du contenu refuse quand même.
        export = export_chapters(req())
        forged = copy.deepcopy(export)
        forged["text"] = "00:00 Intro\n01:05 Milieu\n02:10 Fin\n" \
                         "03:00 Injecté"
        forged = self._recompute_id(forged)
        self.assert_publish_refused("export_invalid", forged,
                                    self.plan(forged))
        # Même forge, fin de chapitre au-delà de la durée.
        forged = copy.deepcopy(export)
        forged["chapters"][-1]["effective_end"] = {"num": 999,
                                                   "den": 1}
        forged = self._recompute_id(forged)
        self.assert_publish_refused("export_invalid", forged,
                                    self.plan(forged))


if __name__ == "__main__":
    unittest.main()
