"""Tests core transitions / titres (textes) / keyframes.

Couvre : catalogue fermé et validations croisées, invariants d'état
final (adjacence, paire unique, durée bornée, keyframe dans le clip,
chevauchement de textes), cascades clip.remove, rollback de lot mixte,
undo/redo, compatibilité état legacy (sections absentes), et validation
bundle des sections transitions/texts + keyframes d'effets.
Lancer : python3 -m unittest \
    yourcut.core.tests.test_transitions_titres_keyframes -v
"""
import copy
import unittest

from yourcut.core import bundle as bundle_mod
from yourcut.core.operations import (
    AtomicHistory, BatchFailed, Operation, OperationValidationError,
)


def add(clip_id, start, duration=2000, track="V1"):
    return Operation("clip.add", {"clip_id": clip_id, "track_id": track,
                                  "asset_id": "a1", "start_ms": start,
                                  "duration_ms": duration})


def transition(tid="tr1", src="c1", dst="c2", kind="crossfade",
               duration=500, **extra):
    return Operation("transition.set", {
        "transition_id": tid, "from_clip_id": src, "to_clip_id": dst,
        "transition_kind": kind, "duration_ms": duration, **extra})


def text(tid="t1", track="T1", start=0, end=1500, **extra):
    return Operation("text.set", {
        "text_id": tid, "track_id": track, "start_ms": start,
        "end_ms": end, "text": "Titre", **extra})


def effect(eid="e1", clip="c1"):
    return Operation("effect.add", {"effect_id": eid, "clip_id": clip,
                                    "effect_kind": "zoom",
                                    "intensity": 0.5})


def keyframe(eid="e1", clip="c1", prop="scale", at=0, value=1.0, **extra):
    return Operation("keyframe.set", {
        "effect_id": eid, "clip_id": clip, "property": prop,
        "at_ms": at, "value": value, **extra})


def base_hist():
    hist = AtomicHistory()
    hist.apply_batch("base", [add("c1", 0), add("c2", 2000), effect()])
    return hist


class TypedValidation(unittest.TestCase):
    def test_bad_params_refused_at_construction(self):
        bad = [
            ("transition.set", {"transition_id": "tr1", "from_clip_id": "c1",
                                "to_clip_id": "c1",
                                "transition_kind": "crossfade",
                                "duration_ms": 100}),          # même clip
            ("transition.set", {"transition_id": "tr1", "from_clip_id": "c1",
                                "to_clip_id": "c2", "transition_kind": "cut",
                                "duration_ms": 100}),          # cut != 0
            ("transition.set", {"transition_id": "tr1", "from_clip_id": "c1",
                                "to_clip_id": "c2",
                                "transition_kind": "crossfade",
                                "duration_ms": 0}),            # fondu 0
            ("transition.set", {"transition_id": "tr1", "from_clip_id": "c1",
                                "to_clip_id": "c2", "transition_kind": "wipe",
                                "duration_ms": 100}),          # sans direction
            ("transition.set", {"transition_id": "tr1", "from_clip_id": "c1",
                                "to_clip_id": "c2", "transition_kind": "zoom",
                                "duration_ms": 100,
                                "direction": "left"}),         # direction interdite
            ("transition.set", {"transition_id": "tr1", "from_clip_id": "c1",
                                "to_clip_id": "c2",
                                "transition_kind": "plugin_libre",
                                "duration_ms": 100}),
            ("transition.set", {"transition_id": "tr1", "from_clip_id": "c1",
                                "to_clip_id": "c2",
                                "transition_kind": "dip_to_color",
                                "duration_ms": 100}),          # sans color
            ("transition.set", {"transition_id": "tr1", "from_clip_id": "c1",
                                "to_clip_id": "c2",
                                "transition_kind": "dip_to_color",
                                "duration_ms": 100,
                                "color": "rouge"}),            # color libre
            ("transition.set", {"transition_id": "tr1", "from_clip_id": "c1",
                                "to_clip_id": "c2",
                                "transition_kind": "dip_to_color",
                                "duration_ms": 100,
                                "color": "#FF00"}),            # trop courte
            ("transition.set", {"transition_id": "tr1", "from_clip_id": "c1",
                                "to_clip_id": "c2",
                                "transition_kind": "crossfade",
                                "duration_ms": 100,
                                "color": "#FF0000"}),          # color interdite
            ("text.set", {"text_id": "t1", "track_id": "T1", "start_ms": 100,
                          "end_ms": 100, "text": "x"}),
            ("text.set", {"text_id": "t1", "track_id": "T1", "start_ms": 0,
                          "end_ms": 100, "text": "x",
                          "template_id": "libre"}),
            ("text.set", {"text_id": "t1", "track_id": "T1", "start_ms": 0,
                          "end_ms": 100, "text": "x", "position": "coin",
                          "font": "Comic"}),                   # style libre
            ("keyframe.set", {"effect_id": "e1", "clip_id": "c1",
                              "property": "opacity", "at_ms": 0,
                              "value": 1.5}),                  # hors bornes
            ("keyframe.set", {"effect_id": "e1", "clip_id": "c1",
                              "property": "scale", "at_ms": 0,
                              "value": 0}),                    # scale < 0.01
            ("keyframe.set", {"effect_id": "e1", "clip_id": "c1",
                              "property": "x", "at_ms": 0,
                              "value": 0.1234}),               # > 3 décimales
            ("keyframe.set", {"effect_id": "e1", "clip_id": "c1",
                              "property": "libre", "at_ms": 0, "value": 1}),
            ("keyframe.set", {"effect_id": "e1", "clip_id": "c1",
                              "property": "x", "at_ms": 0, "value": 1,
                              "interpolation": "spring"}),
        ]
        for kind, params in bad:
            with self.subTest(kind=kind, params=params):
                with self.assertRaises(OperationValidationError):
                    Operation(kind, params)


class Transitions(unittest.TestCase):
    def test_set_upsert_remove_and_undo(self):
        hist = base_hist()
        self.assertNotIn("transitions", hist.state)  # forme legacy
        hist.apply_batch("tr", [transition(kind="wipe", direction="left")])
        self.assertEqual(hist.state["transitions"]["tr1"]["direction"],
                         "left")
        hist.apply_batch("tr2", [transition(kind="cut", duration=0)])
        self.assertEqual(
            hist.state["transitions"]["tr1"]["transition_kind"], "cut")
        self.assertNotIn("direction", hist.state["transitions"]["tr1"])
        hist.apply_batch("rm", [Operation(
            "transition.remove", {"transition_id": "tr1"})])
        self.assertEqual(hist.state["transitions"], {})
        hist.undo()
        self.assertIn("tr1", hist.state["transitions"])
        with self.assertRaises(BatchFailed):
            hist.apply_batch("rm absent", [Operation(
                "transition.remove", {"transition_id": "ghost"})])

    def test_dip_to_color_color_normalisee_et_upsert(self):
        hist = base_hist()
        hist.apply_batch("dip", [transition(kind="dip_to_color",
                                           color="#ffd400")])
        self.assertEqual(hist.state["transitions"]["tr1"]["color"],
                         "#FFD400")
        # Upsert vers un autre kind : la couleur ne survit pas.
        hist.apply_batch("dip2", [transition(kind="crossfade")])
        self.assertNotIn("color", hist.state["transitions"]["tr1"])

    def test_final_state_invariants_roll_back(self):
        cases = [
            [transition(duration=2001)],               # > min(durées)
            [transition(), transition(tid="tr2")],     # paire dupliquée
            [transition(dst="ghost")],                 # clip absent
            # Pose puis casse l'adjacence dans le même lot.
            [transition(), Operation("clip.move", {
                "clip_id": "c2", "track_id": "V1", "start_ms": 3000})],
            # Split du clip source sans reposer la transition.
            [transition(), Operation("clip.split", {
                "clip_id": "c1", "new_clip_id": "c9", "at_ms": 1000})],
        ]
        for ops in cases:
            hist = base_hist()
            before = (hist.state, hist.head_id, hist.revision)
            with self.subTest(ops=[o.kind for o in ops]):
                with self.assertRaises(BatchFailed):
                    hist.apply_batch("cassé", ops)
                self.assertEqual(
                    (hist.state, hist.head_id, hist.revision), before)

    def test_non_adjacent_and_other_track_refused(self):
        hist = AtomicHistory()
        hist.apply_batch("base", [add("c1", 0), add("c2", 2500),
                                  add("c3", 2000, track="V2")])
        for dst in ("c2", "c3"):  # trou de 500 ms / autre piste
            with self.subTest(dst=dst):
                with self.assertRaises(BatchFailed):
                    hist.apply_batch("tr", [transition(dst=dst)])

    def test_move_then_transition_same_batch_ok(self):
        # Invariants finaux seulement : ordre libre dans le lot.
        hist = AtomicHistory()
        hist.apply_batch("base", [add("c1", 0), add("c2", 5000)])
        hist.apply_batch("ok", [
            transition(),
            Operation("clip.move", {"clip_id": "c2", "track_id": "V1",
                                    "start_ms": 2000}),
        ])
        self.assertIn("tr1", hist.state["transitions"])

    def test_clip_remove_cascades_transitions_and_effects(self):
        hist = base_hist()
        hist.apply_batch("tr", [transition(), keyframe()])
        hist.apply_batch("rm", [Operation("clip.remove",
                                          {"clip_id": "c1"})])
        self.assertEqual(hist.state["transitions"], {})
        self.assertEqual(hist.state["effects"], {})  # keyframes inclus
        hist.undo()
        self.assertIn("tr1", hist.state["transitions"])


class Textes(unittest.TestCase):
    def test_set_defaults_template_remove(self):
        hist = base_hist()
        hist.apply_batch("titre", [text(template_id="title-royal-center",
                                        position="lower_third")])
        entry = hist.state["texts"]["t1"]
        self.assertEqual(entry["template_id"], "title-royal-center")
        self.assertEqual(entry["position"], "lower_third")
        hist.apply_batch("titre2", [text(tid="t2", start=1500, end=3000)])
        self.assertEqual(hist.state["texts"]["t2"]["position"], "center")
        self.assertNotIn("template_id", hist.state["texts"]["t2"])
        hist.apply_batch("rm", [Operation("text.remove",
                                          {"text_id": "t1"})])
        self.assertEqual(set(hist.state["texts"]), {"t2"})

    def test_overlap_same_track_refused_other_track_ok(self):
        hist = base_hist()
        hist.apply_batch("t", [text()])
        with self.assertRaises(BatchFailed):
            hist.apply_batch("chevauche", [text(tid="t2", start=1000,
                                                end=2000)])
        hist.apply_batch("autre piste", [text(tid="t2", track="T2",
                                              start=1000, end=2000)])
        self.assertIn("t2", hist.state["texts"])


class Keyframes(unittest.TestCase):
    def test_easing_modes_acceptes_et_stockes(self):
        # L10 : ease_in/ease_out/ease_in_out acceptés par le core et
        # stockés tels quels (bezier reste l'alias legacy) ; spring
        # reste refusé (voir la liste des refus ci-dessus).
        hist = base_hist()
        hist.apply_batch("kf easing", [
            keyframe(at=0, value=1, interpolation="ease_out"),
            keyframe(at=1000, value=1.25, interpolation="ease_in"),
            keyframe(at=2000, value=1.5,
                     interpolation="ease_in_out")])
        frames = hist.state["effects"]["e1"]["keyframes"]
        self.assertEqual(frames["scale@0"]["interpolation"], "ease_out")
        self.assertEqual(frames["scale@1000"]["interpolation"],
                         "ease_in")
        self.assertEqual(frames["scale@2000"]["interpolation"],
                         "ease_in_out")

    def test_upsert_remove_bounds_of_clip(self):
        hist = base_hist()
        hist.apply_batch("kf", [keyframe(at=0, value=1),
                                keyframe(at=2000, value=1.5,
                                         interpolation="bezier")])
        frames = hist.state["effects"]["e1"]["keyframes"]
        self.assertEqual(set(frames), {"scale@0", "scale@2000"})
        self.assertEqual(frames["scale@0"]["interpolation"], "linear")
        hist.apply_batch("kf upsert", [keyframe(at=0, value=2)])
        self.assertEqual(
            hist.state["effects"]["e1"]["keyframes"]["scale@0"]["value"],
            2.0)
        hist.apply_batch("kf rm", [Operation("keyframe.remove", {
            "effect_id": "e1", "clip_id": "c1", "property": "scale",
            "at_ms": 0})])
        self.assertEqual(
            set(hist.state["effects"]["e1"]["keyframes"]), {"scale@2000"})
        with self.assertRaises(BatchFailed):  # déjà retirée
            hist.apply_batch("kf rm2", [Operation("keyframe.remove", {
                "effect_id": "e1", "clip_id": "c1", "property": "scale",
                "at_ms": 0})])

    def test_wrong_clip_unknown_effect_and_out_of_clip(self):
        hist = base_hist()
        for ops in ([keyframe(clip="c2")],          # effet sur c1, pas c2
                    [keyframe(eid="ghost")],
                    [keyframe(at=2001)],            # après la fin du clip
                    # Trim qui rend la keyframe hors clip : lot refusé.
                    [keyframe(at=2000), Operation("clip.trim", {
                        "clip_id": "c1", "duration_ms": 1000})]):
            with self.subTest(ops=[o.kind for o in ops]):
                with self.assertRaises(BatchFailed):
                    hist.apply_batch("cassé", ops)
        self.assertNotIn("keyframes", hist.state["effects"]["e1"])

    def test_effect_remove_cascades_keyframes(self):
        hist = base_hist()
        hist.apply_batch("kf", [keyframe()])
        hist.apply_batch("rm", [Operation("effect.remove",
                                          {"effect_id": "e1"})])
        self.assertEqual(hist.state["effects"], {})


class LotMixteEtCompat(unittest.TestCase):
    def test_mixed_batch_one_undo_redo(self):
        hist = base_hist()
        hist.apply_batch("mixte", [
            transition(), text(template_id="lower-third-royal-glass",
                               position="lower_third"),
            keyframe(at=1000, value=1.25)])
        self.assertIn("tr1", hist.state["transitions"])
        self.assertIn("t1", hist.state["texts"])
        hist.undo()
        self.assertNotIn("transitions", hist.state)
        self.assertNotIn("texts", hist.state)
        hist.redo()
        self.assertIn("scale@1000",
                      hist.state["effects"]["e1"]["keyframes"])

    def test_legacy_initial_state_and_unknown_section(self):
        legacy = {"clips": {}, "captions": {}, "effects": {}}
        hist = AtomicHistory(copy.deepcopy(legacy))
        self.assertEqual(hist.state, legacy)  # hash legacy inchangé
        with self.assertRaises(OperationValidationError):
            AtomicHistory({**legacy, "zoom": {}})
        with self.assertRaises(OperationValidationError):
            AtomicHistory({**legacy, "transitions": {"tr1": {
                "from_clip_id": "ghost", "to_clip_id": "ghost2",
                "transition_kind": "cut", "duration_ms": 0}}})


def bundle_doc():
    doc = bundle_mod.new_project("Test")
    doc["documents"] = [{
        "id": "doc_01", "engine": "filmcraft",
        "path": "documents/main.fcproj", "schema_version": 1,
        "sha256": "0" * 64, "role": "timeline"}]
    doc["timelines"] = [{
        "id": "tl_01", "name": "Main", "sequence_id": "seq1",
        "document": "doc_01",
        "clips": [
            {"id": "clip_01", "start_ticks": 0, "source_in_ticks": 0,
             "duration_ticks": 1000, "effects": ["fx_01"]},
            {"id": "clip_02", "start_ticks": 1000, "source_in_ticks": 0,
             "duration_ticks": 1000, "effects": []}]}]
    doc["effects"] = [{
        "id": "fx_01", "engine": "filmcraft", "effect": "zoom",
        "document": "doc_01", "clip": "clip_01",
        "params": {"scale": {"keyframes": [
            {"ticks": 0, "value_milli": 1000, "interpolation": "linear"},
            {"ticks": 500, "value_milli": 1500,
             "interpolation": "bezier"}]}}}]
    doc["transitions"] = [{
        "id": "tr_01", "from_clip": "clip_01", "to_clip": "clip_02",
        "kind": "wipe", "duration_ticks": 200, "direction": "left"}]
    doc["texts"] = [{
        "id": "txt_01", "track": "T1", "start_ticks": 0, "end_ticks": 800,
        "text": "Titre", "template": "title-royal-center",
        "position": "center"}]
    return doc


class BundleSections(unittest.TestCase):
    def test_valid_document_with_new_sections(self):
        bundle_mod.validate_document(bundle_doc())  # ne lève pas
        # Sans les sections : bundle legacy toujours valide.
        doc = bundle_doc()
        del doc["transitions"], doc["texts"]
        bundle_mod.validate_document(doc)

    def test_invalid_entries_refused(self):
        mutations = [
            lambda d: d["transitions"][0].update(kind="libre"),
            lambda d: d["transitions"][0].update(duration_ticks=0),
            lambda d: d["transitions"][0].pop("direction"),
            lambda d: d["transitions"][0].update(duration_ticks=1001),
            lambda d: d["transitions"].append(dict(d["transitions"][0],
                                                   id="tr_02")),
            lambda d: d["transitions"][0].update(to_clip="clip_99"),
            lambda d: d["texts"][0].update(template="libre"),
            lambda d: d["texts"][0].update(position="coin"),
            lambda d: d["texts"].append({**d["texts"][0], "id": "txt_02",
                                         "start_ticks": 400}),
            lambda d: d["effects"][0]["params"]["scale"]["keyframes"][0]
            .update(value_milli=5),                 # scale < 10 milli
            lambda d: d["effects"][0]["params"]["scale"]["keyframes"][0]
            .update(interpolation="spring"),
        ]
        for mutate in mutations:
            doc = bundle_doc()
            mutate(doc)
            with self.subTest(mutate=mutate):
                with self.assertRaises(bundle_mod.ValidationError):
                    bundle_mod.validate_document(doc)

    def test_orphan_transition_reported(self):
        doc = bundle_doc()
        doc["transitions"][0]["to_clip"] = "clip_99"
        orphans = bundle_mod.find_orphans(doc)
        self.assertTrue(any("transition tr_01" in o for o in orphans))


if __name__ == "__main__":
    unittest.main()
