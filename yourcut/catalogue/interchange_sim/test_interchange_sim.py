"""Tests du validateur interchange timeline — positifs et surtout négatifs.

Logique pure : aucun OTIO/EDL/FCPXML/AAF réel, aucun autre logiciel exercé.
Lancer : python3 -m unittest yourcut.catalogue.interchange_sim.test_interchange_sim
"""
import copy
import unittest
from fractions import Fraction

from .validator import (
    canonical_master, dumps_canonical, export_master, fixture_ntsc,
    fixture_simple, fixture_with_losses, import_interchange, roundtrip,
)


def mutated(fn, base=None):
    master = copy.deepcopy(base if base is not None else fixture_simple())
    fn(master)
    return master


class TestAllerRetour(unittest.TestCase):
    def assertRefused(self, master, fragment):
        result = roundtrip(master)
        self.assertFalse(result.ok, result)
        self.assertTrue(any(fragment in r for r in result.reasons),
                        result.reasons)
        return result

    def test_simple_sans_perte_identique(self):
        master = fixture_simple()
        result = roundtrip(master)
        self.assertTrue(result.ok, result.reasons)
        self.assertEqual(result.losses, ())
        # Identité exacte au document canonique près (déjà canonique ici).
        self.assertEqual(dumps_canonical(result.document),
                         dumps_canonical(master))

    def test_ids_stables_et_ordre_preserves(self):
        exported = export_master(fixture_simple())
        self.assertTrue(exported.ok, exported.reasons)
        self.assertEqual(exported.document["format"],
                         "yourcut-interchange-sim")
        self.assertEqual(exported.document["declared_losses"], [])
        ids = [c["id"] for t in exported.document["tracks"]
               for c in t["clips"]]
        self.assertEqual(ids, ["clip-001", "clip-002", "clip-003"])
        again = export_master(fixture_simple())
        self.assertEqual(dumps_canonical(exported.document),
                         dumps_canonical(again.document))  # déterministe

    def test_rationnels_canoniques(self):
        master = mutated(lambda m: (
            m.update(fps="50/2"),
            m["tracks"][0]["clips"][0].update(duration="8/2"),
            m["tracks"][0]["clips"][1].update(timeline_start=4),
        ))
        result = roundtrip(master)
        self.assertTrue(result.ok, result.reasons)
        self.assertEqual(result.document["fps"], "25/1")
        clip = result.document["tracks"][0]["clips"][0]
        self.assertEqual(clip["duration"], "4/1")

    def test_ntsc_exact_sans_flottant(self):
        result = roundtrip(fixture_ntsc())
        self.assertTrue(result.ok, result.reasons)
        self.assertEqual(result.document["fps"], "30000/1001")
        clips = result.document["tracks"][0]["clips"]
        start2 = Fraction(clips[1]["timeline_start"])
        self.assertEqual(start2, Fraction(1001, 30000) * 90)
        self.assertEqual(start2, Fraction(3003, 1000))  # réduit, exact
        total = sum(Fraction(c["duration"]) for c in clips)
        self.assertEqual(total, Fraction(1001, 30000) * 135)

    def test_timeline_vide_acceptee(self):
        master = {"format": "yourcut-master", "version": 1, "fps": "25/1",
                   "assets": [], "tracks": []}
        self.assertTrue(roundtrip(master).ok)

    def test_asset_inutilise_preserve(self):
        master = mutated(lambda m: m["assets"].append(
            {"id": "asset-libre", "kind": "video", "uri": "media/x.mov",
             "duration": "1/1"}))
        result = roundtrip(master)
        self.assertTrue(result.ok, result.reasons)
        self.assertIn("asset-libre",
                      [a["id"] for a in result.document["assets"]])


class TestPertesDeclarees(unittest.TestCase):
    def test_effets_non_representables_listes_jamais_silencieux(self):
        result = roundtrip(fixture_with_losses())
        self.assertTrue(result.ok, result.reasons)
        self.assertEqual(
            [(l["effect_id"], l["effect_type"], l["clip_id"])
             for l in result.losses],
            [("fx-flou", "gaussian_blur", "clip-001"),
             ("fx-lut", "color_lut", "clip-001"),
             ("fx-rampe", "speed_ramp", "clip-001")])
        # Le retour = original moins exactement les effets déclarés.
        expected = fixture_with_losses()
        expected["tracks"][0]["clips"][0]["effects"] = [
            e for e in expected["tracks"][0]["clips"][0]["effects"]
            if e["id"] == "fx-opacite"]
        self.assertEqual(dumps_canonical(result.document),
                         dumps_canonical(expected))

    def test_pertes_embarquees_dans_interchange_et_relues(self):
        exported = export_master(fixture_with_losses())
        self.assertTrue(exported.ok, exported.reasons)
        self.assertEqual(len(exported.document["declared_losses"]), 3)
        imported = import_interchange(exported.document)
        self.assertTrue(imported.ok, imported.reasons)
        self.assertEqual(imported.losses, exported.losses)
        self.assertNotIn("declared_losses", imported.document)

    def test_effet_inconnu_aussi_declare_pas_refuse(self):
        master = mutated(lambda m: m["tracks"][0]["clips"][0][
            "effects"].append({"id": "fx-futur", "type": "effet_du_futur",
                               "params": {"x": "1/1"}}))
        result = roundtrip(master)
        self.assertTrue(result.ok, result.reasons)
        self.assertEqual([l["effect_type"] for l in result.losses],
                         ["effet_du_futur"])

    def test_cle_inconnue_refusee_pas_perdue_en_silence(self):
        # Une transition non modélisée ne doit pas disparaître en silence.
        master = mutated(lambda m: m["tracks"][0]["clips"][0].update(
            transition={"type": "cross_dissolve"}))
        result = roundtrip(master)
        self.assertFalse(result.ok)
        self.assertTrue(any("unknown_key" in r for r in result.reasons))


class TestRefus(unittest.TestCase):
    def assertRefused(self, master, fragment):
        result = roundtrip(master)
        self.assertFalse(result.ok, result)
        self.assertTrue(any(fragment in r for r in result.reasons),
                        result.reasons)
        return result

    def test_timecode_negatif(self):
        for field in ("timeline_start", "source_in", "duration"):
            master = mutated(lambda m, f=field: m["tracks"][0]["clips"][0]
                             .update({f: "-1/25"}))
            self.assertRefused(master, "negative_timecode")
        master = mutated(lambda m: m["assets"][0].update(duration="-1/1"))
        self.assertRefused(master, "negative_timecode")
        master = mutated(lambda m: m["tracks"][1]["clips"][0]["effects"][1]
                         ["params"].update(duration="-1/2"))
        self.assertRefused(master, "negative_timecode")

    def test_fps_incoherent(self):
        for bad_fps in ("0/1", "-25/1", "25/0", 25.0, True, "abc",
                        "1000/1", None, "25.0"):
            master = mutated(lambda m, v=bad_fps: m.update(fps=v))
            self.assertRefused(master, "incoherent_fps")
        # Frontière non alignée sur la grille 25 fps (1/30 s).
        master = mutated(lambda m: m["tracks"][0]["clips"][0]
                         .update(duration="1/30"))
        self.assertRefused(master, "fps_incoherent_not_frame_aligned")
        master = mutated(lambda m: m["tracks"][0]["clips"][1]
                         .update(timeline_start="121/30"))
        self.assertRefused(master, "fps_incoherent_not_frame_aligned")

    def test_reference_asset_absente(self):
        master = mutated(lambda m: m["tracks"][0]["clips"][0]
                         .update(asset_id="asset-fantome"))
        self.assertRefused(master, "missing_asset_reference")
        master = mutated(lambda m: m["tracks"][0]["clips"][0]
                         .update(asset_id=None))
        self.assertRefused(master, "missing_asset_reference")
        master = mutated(lambda m: m.update(assets=m["assets"][1:]))
        self.assertRefused(master, "missing_asset_reference")

    def test_ids_dupliques_ou_invalides(self):
        master = mutated(lambda m: m["tracks"][0]["clips"][1]
                         .update(id="clip-001"))
        self.assertRefused(master, "duplicate_id")
        master = mutated(lambda m: m["tracks"][1].update(id="track-v1"))
        self.assertRefused(master, "duplicate_id")
        for bad in ("", "avec espace", "-commence-mal", 42, None, "x" * 200):
            master = mutated(lambda m, v=bad: m["tracks"][0]["clips"][0]
                             .update(id=v))
            self.assertRefused(master, "invalid_id")

    def test_coherence_clips(self):
        # Chevauchement / désordre : refus, jamais réordonné en silence.
        master = mutated(lambda m: m["tracks"][0]["clips"][1]
                         .update(timeline_start="2/1"))
        self.assertRefused(master, "clips_overlap_or_out_of_order")
        # Source au-delà de la durée de l'asset.
        master = mutated(lambda m: m["tracks"][0]["clips"][0]
                         .update(source_in="18/1"))
        self.assertRefused(master, "source_range_beyond_asset")
        # Asset audio sur piste vidéo.
        master = mutated(lambda m: m["tracks"][0]["clips"][0]
                         .update(asset_id="asset-voix"))
        self.assertRefused(master, "asset_kind_mismatch")
        master = mutated(lambda m: m["tracks"][0]["clips"][0]
                         .update(duration="0/1"))
        self.assertRefused(master, "zero_duration")

    def test_effets_representables_incoherents(self):
        master = mutated(lambda m: m["tracks"][0]["clips"][0]["effects"][0]
                         ["params"].update(value="3/2"))  # opacité > 1
        self.assertRefused(master, "effect_param_out_of_bounds")
        master = mutated(lambda m: m["tracks"][1]["clips"][0]["effects"]
                         .append({"id": "fx-op-audio", "type": "opacity",
                                  "params": {"value": "1/2"}}))
        self.assertRefused(master, "effect_kind_mismatch")
        master = mutated(lambda m: m["tracks"][1]["clips"][0]["effects"][1]
                         ["params"].update(duration="7/1"))  # fade > clip
        self.assertRefused(master, "fade_longer_than_clip")
        master = mutated(lambda m: m["tracks"][0]["clips"][0]["effects"][0]
                         ["params"].update(extra="1/1"))
        self.assertRefused(master, "unknown_key")
        master = mutated(lambda m: m["tracks"][0]["clips"][0]["effects"][0]
                         .update(params={"value": 0.8}))  # flottant refusé
        self.assertRefused(master, "invalid_rational")

    def test_critique_fades_cumules_et_doublons(self):
        # Passe critique : chaque fade <= clip mais somme > clip.
        master = mutated(lambda m: (
            m["tracks"][1]["clips"][0]["effects"][1]["params"]
            .update(duration="1/1"),
            m["tracks"][1]["clips"][0]["effects"].append(
                {"id": "fx-fadein", "type": "fade_in",
                 "params": {"duration": "11/2"}})))
        self.assertRefused(master, "fades_longer_than_clip")
        master = mutated(lambda m: m["tracks"][0]["clips"][0]["effects"]
                         .append({"id": "fx-op2", "type": "opacity",
                                  "params": {"value": "1/2"}}))
        self.assertRefused(master, "duplicate_effect_type")

    def test_format_version_cles_types(self):
        self.assertRefused(mutated(lambda m: m.update(format="otio")),
                           "unknown_format")
        self.assertRefused(mutated(lambda m: m.update(version=2)),
                           "unsupported_version")
        self.assertRefused(mutated(lambda m: m.update(version=True)),
                           "unsupported_version")
        self.assertRefused(mutated(lambda m: m.update(version=1.0)),
                           "unsupported_version")
        self.assertRefused(mutated(lambda m: m.update(declared_losses=[])),
                           "unknown_key")
        self.assertRefused(mutated(lambda m: m.pop("fps")), "missing_key")
        self.assertRefused(mutated(lambda m: m.update(extra=1)),
                           "unknown_key")
        self.assertRefused("pas un dict", "not_a_mapping")
        self.assertRefused(None, "not_a_mapping")
        self.assertRefused(mutated(lambda m: m.update(tracks={})),
                           "not_a_list")
        self.assertRefused(mutated(lambda m: m["tracks"][0]["clips"][0]
                                   .update(duration=4.0)),
                           "invalid_rational")
        self.assertRefused(mutated(lambda m: m["tracks"][0]["clips"][0]
                                   .update(duration=True)),
                           "invalid_rational")
        self.assertRefused(mutated(lambda m: m["tracks"][0]["clips"][0]
                                   .update(duration="1/0")),
                           "invalid_rational")
        self.assertRefused(mutated(lambda m: m["tracks"][0]["clips"][0]
                                   .update(duration="9" * 40 + "/1")),
                           "invalid_rational")

    def test_entrees_hostiles_sans_crash(self):
        # Fail-closed = refus typé, jamais une exception (non hachables).
        cases = [
            mutated(lambda m: m["assets"][0].update(kind=[])),
            mutated(lambda m: m["tracks"][0].update(kind={})),
            mutated(lambda m: m["tracks"][0]["clips"][0]
                    .update(asset_id=[])),
            mutated(lambda m: m["tracks"][0]["clips"][0]["effects"][0]
                    .update(type=[])),
            mutated(lambda m: m.update({1: "x"})),
        ]
        for master in cases:
            result = roundtrip(master)
            self.assertFalse(result.ok, result)
            self.assertTrue(result.reasons)


class TestImportInterchange(unittest.TestCase):
    def exported(self):
        result = export_master(fixture_with_losses())
        self.assertTrue(result.ok, result.reasons)
        return copy.deepcopy(result.document)

    def assertImportRefused(self, document, fragment):
        result = import_interchange(document)
        self.assertFalse(result.ok, result)
        self.assertTrue(any(fragment in r for r in result.reasons),
                        result.reasons)

    def test_effet_non_representable_cote_interchange_refuse(self):
        doc = self.exported()
        doc["tracks"][0]["clips"][0]["effects"].append(
            {"id": "fx-flou2", "type": "gaussian_blur", "params": {}})
        self.assertImportRefused(doc, "unrepresentable_effect_in_interchange")

    def test_declared_losses_incoherentes(self):
        doc = self.exported()
        doc["declared_losses"][0]["clip_id"] = "clip-fantome"
        self.assertImportRefused(doc, "declared_loss_unknown_clip")
        doc = self.exported()
        doc["declared_losses"][0]["effect_type"] = "opacity"
        self.assertImportRefused(doc, "declared_loss_but_representable")
        doc = self.exported()
        doc["declared_losses"][0]["effect_id"] = "fx-opacite"  # présent
        self.assertImportRefused(doc, "declared_loss_effect_also_present")
        doc = self.exported()
        doc["declared_losses"] = "pertes"
        self.assertImportRefused(doc, "not_a_list:declared_losses")
        doc = self.exported()
        doc["declared_losses"][0]["clip_id"] = []  # hostile, sans crash
        self.assertImportRefused(doc, "declared_loss_unknown_clip")

    def test_maitre_presente_comme_interchange_refuse(self):
        self.assertImportRefused(fixture_simple(), "missing_key")
        doc = self.exported()
        doc["format"] = "yourcut-master"
        self.assertImportRefused(doc, "unknown_format")

    def test_canonical_master_retire_les_pertes_en_les_listant(self):
        result = canonical_master(fixture_with_losses())
        self.assertTrue(result.ok, result.reasons)
        self.assertEqual(len(result.losses), 3)
        effect_ids = [e["id"] for e in
                      result.document["tracks"][0]["clips"][0]["effects"]]
        self.assertEqual(effect_ids, ["fx-opacite"])


if __name__ == "__main__":
    unittest.main()
