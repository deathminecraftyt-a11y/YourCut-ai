"""Vague 2 agent 05 — FilmCraft timeline/clips/transitions.

Prouve, dans une zone disjointe (aucun fichier partagé touché) :
- transitions réellement appliquées au rendu local (xfade, frame au
  cut mélangée mesurée en pixels, durée préservée) + refus explicite
  dip_to_color au plan de rendu ;
- trim et vitesse via l'API existante (core.operations) : span
  source exact, split à vitesse ≠ 1, borne média ;
- les manques comblés par le nouveau module disjoint
  ``yourcut.mcp.filmcraft_timeline_ops`` : snapshot timeline avec
  transitions/textes/effets (timeline_get est aveugle), ripple et
  roll en opérations existantes, garde-fou descriptions périmées.

Lancer : python3 -m unittest \
    yourcut.mcp.tests.test_filmcraft_timeline_vague2 -v
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from yourcut.core.operations import AtomicHistory, BatchFailed, Operation
from yourcut.mcp.filmcraft_timeline_ops import (
    TRANSITION_TOOL_DESCRIPTION_FR, TimelineOpsError,
    find_stale_descriptions, ripple_trim_operations,
    roll_trim_operations, source_span_ms, timeline_snapshot)
from yourcut.mcp.jobs_render import RenderEngine

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
W, H = 320, 240


def history_base():
    """V1 : c1[0,2000) c2[2000,4000) c3[4000,6000) ; A1 : a1."""
    hist = AtomicHistory()
    hist.apply_batch("base", [
        Operation("clip.add", {"clip_id": "c1", "track_id": "V1",
                               "asset_id": "a1", "start_ms": 0,
                               "duration_ms": 2000,
                               "source_duration_ms": 10000}),
        Operation("clip.add", {"clip_id": "c2", "track_id": "V1",
                               "asset_id": "a2", "start_ms": 2000,
                               "duration_ms": 2000,
                               "source_in_ms": 1000,
                               "source_duration_ms": 10000}),
        Operation("clip.add", {"clip_id": "c3", "track_id": "V1",
                               "asset_id": "a3", "start_ms": 4000,
                               "duration_ms": 2000}),
        Operation("clip.add", {"clip_id": "m1", "track_id": "A1",
                               "asset_id": "mus", "start_ms": 0,
                               "duration_ms": 6000,
                               "audio_only": True}),
        Operation("transition.set", {
            "transition_id": "tr1", "from_clip_id": "c1",
            "to_clip_id": "c2", "transition_kind": "crossfade",
            "duration_ms": 500}),
    ])
    return hist


class DescriptionPerimeeTest(unittest.TestCase):
    def test_texte_corrige_veridique_et_sans_phrase_perimee(self):
        self.assertEqual(find_stale_descriptions(
            {"yourcut.transition_set":
             TRANSITION_TOOL_DESCRIPTION_FR}), {})
        for attendu in ("xfade", "centrée sur le cut",
                        "durée de timeline préservée",
                        "frames clonées", "dip_to_color",
                        "refus explicite"):
            self.assertIn(attendu, TRANSITION_TOOL_DESCRIPTION_FR)

    def test_garde_fou_detecte_les_phrases_perimees(self):
        # Formulations exactes encore présentes dans server.py:506 et
        # registry_tools.py:63 au HEAD 3564f4c (zones partagées,
        # correctif à poser par le coordinateur).
        found = find_stale_descriptions({
            "yourcut.transition_set":
                "le rendu local n'applique pas encore les transitions.",
            "text_update":
                "le rendu local n'incruste pas encore les titres",
            "autre": "description à jour"})
        self.assertEqual(sorted(found),
                         ["text_update", "yourcut.transition_set"])


class SnapshotTimelineTest(unittest.TestCase):
    def doc(self):
        return {
            "project_id": "yc_demo", "revision": 7,
            "timelines": [
                {"id": "tl_1", "clips": [
                    {"id": "clip_2", "track": "V1",
                     "start_ticks": 2 * TICKS,
                     "duration_ticks": 2 * TICKS},
                    {"id": "clip_1", "track": "V1", "start_ticks": 0,
                     "duration_ticks": 2 * TICKS}]},
                {"id": "tl_2", "clips": [
                    {"id": "clip_9", "track": "V1", "start_ticks": 0,
                     "duration_ticks": TICKS}]}],
            "transitions": [
                {"id": "tr_1", "from_clip": "clip_1",
                 "to_clip": "clip_2", "kind": "crossfade",
                 "duration_ticks": TICKS // 2},
                {"id": "tr_9", "from_clip": "clip_9",
                 "to_clip": "clip_9", "kind": "cut",
                 "duration_ticks": 0}],
            "effects": [
                {"id": "fx_1", "clip": "clip_1",
                 "effect_kind": "zoom", "intensity": 0.5,
                 "media_path": "/secret/chemin.mp4"},
                {"id": "fx_9", "clip": "clip_9",
                 "effect_kind": "zoom", "intensity": 0.5}],
            "texts": [{"id": "txt_1", "track": "T1",
                       "start_ticks": 0, "end_ticks": TICKS,
                       "text": "Nlox"}],
        }

    def test_transitions_textes_effets_visibles_filtres(self):
        snap = timeline_snapshot(self.doc())
        self.assertEqual([c["id"] for c in snap["clips"]],
                         ["clip_1", "clip_2"])  # triés
        self.assertEqual([t["id"] for t in snap["transitions"]],
                         ["tr_1"])  # tl_2 exclue
        self.assertEqual(snap["transitions"][0]["kind"], "crossfade")
        self.assertEqual([e["id"] for e in snap["effects"]], ["fx_1"])
        self.assertEqual([t["id"] for t in snap["texts"]], ["txt_1"])
        self.assertEqual(snap["counts"], {"clips": 2, "transitions": 1,
                                          "effects": 1, "texts": 1})
        self.assertEqual(snap["duration_s"], 4.0)
        # Aucun chemin disque ne fuit dans le snapshot.
        self.assertNotIn("media_path", snap["effects"][0])
        self.assertNotIn("/secret", json.dumps(snap))

    def test_timeline_inconnue_et_section_illisible_refusees(self):
        with self.assertRaises(TimelineOpsError):
            timeline_snapshot(self.doc(), "tl_absente")
        with self.assertRaises(TimelineOpsError):
            timeline_snapshot({"timelines": []})
        doc = self.doc()
        doc["transitions"] = "pas une liste"
        with self.assertRaises(TimelineOpsError):
            timeline_snapshot(doc)


class RippleRollTest(unittest.TestCase):
    def test_ripple_allonge_decale_suivants_meme_piste(self):
        hist = history_base()
        ops = ripple_trim_operations(hist.state, "c1", 2500)
        self.assertEqual([op.kind for op in ops],
                         ["clip.trim", "clip.move", "clip.move"])
        hist.apply_batch("ripple", ops)
        clips = hist.state["clips"]
        self.assertEqual(
            [(clips[c]["start_ms"], clips[c]["duration_ms"])
             for c in ("c1", "c2", "c3")],
            [(0, 2500), (2500, 2000), (4500, 2000)])
        # Autre piste intacte, transition toujours valide (adjacence).
        self.assertEqual(clips["m1"]["start_ms"], 0)
        self.assertEqual(
            hist.state["transitions"]["tr1"]["duration_ms"], 500)
        hist.undo()
        self.assertEqual(hist.state["clips"]["c2"]["start_ms"], 2000)

    def test_ripple_raccourcit_et_noop(self):
        hist = history_base()
        self.assertEqual(ripple_trim_operations(hist.state, "c1", 2000),
                         [])
        hist.apply_batch("ripple", ripple_trim_operations(
            hist.state, "c2", 1200))
        clips = hist.state["clips"]
        self.assertEqual((clips["c2"]["duration_ms"],
                          clips["c3"]["start_ms"]), (1200, 3200))

    def test_ripple_refus_explicites(self):
        hist = history_base()
        with self.assertRaises(TimelineOpsError):  # clip inconnu
            ripple_trim_operations(hist.state, "absent", 1000)
        with self.assertRaises(TimelineOpsError):  # durée invalide
            ripple_trim_operations(hist.state, "c1", 0)
        with self.assertRaises(TimelineOpsError):  # au-delà du média
            ripple_trim_operations(hist.state, "c1", 10001)
        with self.assertRaises(TimelineOpsError):
            # transition 500 ms > clip raccourci à 400 ms
            ripple_trim_operations(hist.state, "c1", 400)

    def test_roll_deplace_le_cut_duree_totale_preservee(self):
        hist = history_base()
        hist.apply_batch("roll", roll_trim_operations(
            hist.state, "c1", "c2", 500))
        clips = hist.state["clips"]
        self.assertEqual(
            [(clips[c]["start_ms"], clips[c]["duration_ms"],
              clips[c]["source_in_ms"]) for c in ("c1", "c2", "c3")],
            [(0, 2500, 0), (2500, 1500, 1500), (4000, 2000, 0)])

    def test_roll_offset_source_exact_a_vitesse(self):
        hist = history_base()
        hist.apply_batch("vitesse", [Operation("clip.set_speed", {
            "clip_id": "c2", "speed_num": 3, "speed_den": 2})])
        # delta 400 × vitesse 3/2 = 600 ms source, exact.
        hist.apply_batch("roll", roll_trim_operations(
            hist.state, "c1", "c2", 400))
        self.assertEqual(hist.state["clips"]["c2"]["source_in_ms"], 1600)
        # delta 333 × 3/2 non entier : refus, jamais d'arrondi.
        with self.assertRaises(TimelineOpsError):
            roll_trim_operations(hist.state, "c1", "c2", 333)

    def test_roll_refus_explicites(self):
        hist = history_base()
        with self.assertRaises(TimelineOpsError):  # non adjacents
            roll_trim_operations(hist.state, "c1", "c3", 100)
        with self.assertRaises(TimelineOpsError):  # piste différente
            roll_trim_operations(hist.state, "c1", "m1", 100)
        with self.assertRaises(TimelineOpsError):  # écrase c2
            roll_trim_operations(hist.state, "c1", "c2", 2000)
        with self.assertRaises(TimelineOpsError):  # delta nul
            roll_trim_operations(hist.state, "c1", "c2", 0)


class TrimVitesseApiExistanteTest(unittest.TestCase):
    def test_trim_vitesse_span_source_exact(self):
        hist = history_base()
        hist.apply_batch("trim+vitesse", [
            Operation("clip.trim", {"clip_id": "c1",
                                    "duration_ms": 1600,
                                    "source_in_ms": 200}),
            Operation("clip.set_speed", {"clip_id": "c1",
                                         "speed_num": 5,
                                         "speed_den": 4}),
            # c2/c3 reculent pour garder l'adjacence de tr1.
            Operation("clip.move", {"clip_id": "c2", "track_id": "V1",
                                    "start_ms": 1600}),
            Operation("clip.move", {"clip_id": "c3", "track_id": "V1",
                                    "start_ms": 3600}),
        ])
        clip = hist.state["clips"]["c1"]
        self.assertEqual(clip["speed"], {"num": 5, "den": 4})
        # 1600 ms timeline × 5/4 = 2000 ms source, exact.
        self.assertEqual(source_span_ms(clip), Fraction(2000))
        # Split à vitesse 5/4 : offset 800 × 5/4 = 1000, exact.
        # Split de c1 : retirer d'abord tr1 (c1->c2), sinon
        # l'adjacence exigée par la transition est rompue (refus réel).
        hist.apply_batch("split", [
            Operation("transition.remove", {"transition_id": "tr1"}),
            Operation("clip.split", {
                "clip_id": "c1", "new_clip_id": "c1b", "at_ms": 800})])
        self.assertEqual(hist.state["clips"]["c1b"]["source_in_ms"],
                         1200)

    def test_vitesse_au_dela_du_media_refusee_sans_mutation(self):
        hist = history_base()
        before = hist.state_hash
        with self.assertRaises(BatchFailed):
            # c2 : source_in 1000 + 2000 × 8 = 17000 > 10000.
            hist.apply_batch("trop vite", [Operation(
                "clip.set_speed", {"clip_id": "c2", "speed_num": 8,
                                   "speed_den": 1})])
        self.assertEqual(hist.state_hash, before)


class _Ctx:
    cancelled = False

    def __init__(self, job_id):
        self.job_id = job_id

    def progress(self, fraction, message):
        pass


def make_bundle(root, name, colors, transitions):
    bundle = root / f"{name}.yourcut"
    (bundle / "media").mkdir(parents=True)
    assets, clips = [], []
    for i, color in enumerate(colors):
        src = bundle / "media" / f"clip{i}.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             f"color=c={color}:size={W}x{H}:rate=30:duration=2",
             "-f", "lavfi", "-i",
             "sine=frequency=440:sample_rate=48000:duration=2",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
             "-shortest", str(src)], check=True, capture_output=True)
        assets.append({
            "id": f"asset_{i + 1}", "kind": "video",
            "sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
            "paths": [f"media/clip{i}.mp4"]})
        clips.append({
            "id": f"clip_{i + 1}", "track": "V1",
            "asset": f"asset_{i + 1}", "start_ticks": int(i * 2 * TICKS),
            "source_in_ticks": 0, "duration_ticks": int(2 * TICKS),
            "speed": 1, "effects": [], "gain_db": 0})
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": f"yc_{name}", "name": name, "revision": 1,
        "settings": {"width": W, "height": H,
                     "fps": {"num": 30, "den": 1}},
        "assets": assets,
        "timelines": [{"id": "tl_1", "clips": clips}],
        "effects": [], "captions": [], "transitions": transitions,
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle, doc


def mean_pixel(video, at_s):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(at_s), "-i", str(video),
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True).stdout
    assert len(raw) == W * H * 3, len(raw)
    totals = [0, 0, 0]
    for i in range(0, len(raw), 3):
        for c in range(3):
            totals[c] += raw[i + c]
    return tuple(round(t / (W * H)) for t in totals)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe requis")
class TransitionRenduReelTest(unittest.TestCase):
    """Preuve frames : la transition posée est rendue, pas déclarée."""

    def test_crossfade_rendu_snapshot_puis_pixels(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            transition = {"id": "tr_1", "from_clip": "clip_1",
                          "to_clip": "clip_2", "kind": "crossfade",
                          "duration_ticks": TICKS // 2}
            bundle, doc = make_bundle(
                root, "vague2", ["0xFF0000", "0x0000FF"], [transition])
            # Relisible avant rendu (manque timeline_get comblé).
            snap = timeline_snapshot(doc)
            self.assertEqual(snap["counts"]["transitions"], 1)
            self.assertEqual(snap["transitions"][0]["kind"],
                             "crossfade")
            result = RenderEngine(root).render(_Ctx("job_vague2"), {
                "project_id": "yc_vague2",
                "preset_id": "yourcut-shorts", "width": W, "height": H,
                "expected_revision": 1, "include_before_after": False})
            video = bundle / "exports" / \
                f"{result['artifact']['render_id']}.mp4"
            self.assertEqual(result["transitions"]["rendered"], 1)
            self.assertEqual(result["transitions"]["refused"], [])
            self.assertEqual(
                result["transitions"]["items"][0]["xfade"], "fade")
            before, middle, after = (mean_pixel(video, 1.0),
                                     mean_pixel(video, 2.0),
                                     mean_pixel(video, 3.0))
            self.assertGreater(before[0], 240)
            self.assertLess(before[2], 15)
            # Au cut : mélange ~50/50 rouge/bleu, ni l'un ni l'autre pur.
            self.assertAlmostEqual(middle[0], 127, delta=25)
            self.assertAlmostEqual(middle[2], 127, delta=25)
            self.assertLess(after[0], 15)
            self.assertGreater(after[2], 240)
            duration = float(subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries",
                 "format=duration", "-of", "csv=p=0", str(video)],
                check=True, capture_output=True, text=True).stdout)
            self.assertAlmostEqual(duration, 4.0, delta=0.05)

    def test_dip_to_color_refus_explicite_au_plan(self):
        warnings = []
        doc = {"transitions": [{
                   "id": "tr_1", "from_clip": "clip_1",
                   "to_clip": "clip_2", "kind": "dip_to_color",
                   "duration_ticks": TICKS // 2}],
               "timelines": [{"id": "tl_1", "clips": [
                   {"id": "clip_1"}, {"id": "clip_2"}]}]}
        boundaries, items = RenderEngine._plan_transitions(
            doc, [{"kind": "clip", "clip_id": "clip_1",
                   "duration_s": 2.0},
                  {"kind": "clip", "clip_id": "clip_2",
                   "duration_s": 2.0}], warnings)
        self.assertEqual(boundaries, [None])
        self.assertFalse(items[0]["rendered"])
        self.assertIn("couleur", items[0]["reason_fr"])
        self.assertTrue(any("non rendue" in w for w in warnings))


if __name__ == "__main__":
    unittest.main()
