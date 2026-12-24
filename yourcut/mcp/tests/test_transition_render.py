"""Transitions du bundle rendues en xfade (preuve par frames).

Lancer : python3 -m unittest yourcut.mcp.tests.test_transition_render -v

Sémantique prouvée ici : fenêtre xfade centrée sur le cut, durée de
timeline préservée (titres/captions/audio restent synchrones),
handles = frames clonées. Frame au cut d'un crossfade rouge->bleu
0,5 s = mélange ~50/50 mesuré en pixels ; wipe = moitié/half ;
dip_to_color avec color #RRGGBB = deux demi-fondus vers la couleur
(pixel au cut = couleur mesurée) ; dip legacy sans couleur / kind
inconnu = refus explicite (warning + résultat), coupe franche,
jamais silencieux.
"""
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.jobs_render import RenderEngine

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
W, H = 320, 240


def seg(clip_id, duration_s=2.0):
    return {"kind": "clip", "clip_id": clip_id, "duration_s": duration_s}


def entry(tid, src, dst, kind, duration_s=0.5, **kw):
    return {"id": tid, "from_clip": src, "to_clip": dst, "kind": kind,
            "duration_ticks": int(duration_s * TICKS), **kw}


class PlanTransitionsTest(unittest.TestCase):
    def plan(self, transitions, segments=None):
        warnings = []
        doc = {"transitions": transitions,
               "timelines": [{"id": "tl_1", "clips": [
                   {"id": "clip_1"}, {"id": "clip_2"},
                   {"id": "clip_3"}]},
                   {"id": "tl_2", "clips": [{"id": "clip_9"},
                                            {"id": "clip_10"}]}]}
        boundaries, items = RenderEngine._plan_transitions(
            doc, segments or [seg("clip_1"), seg("clip_2"),
                              seg("clip_3")], warnings)
        return boundaries, items, warnings

    def test_mapping_xfade_tous_kinds(self):
        cases = [
            ("crossfade", {}, "fade"),
            ("fade_to_black", {}, "fadeblack"),
            ("fade_to_white", {}, "fadewhite"),
            ("zoom", {}, "zoomin"),
            ("wipe", {"direction": "left"}, "wipeleft"),
            ("wipe", {"direction": "down"}, "wipedown"),
            ("slide", {"direction": "right"}, "slideright"),
            ("slide", {"direction": "up"}, "slideup"),
        ]
        for kind, kw, xfade in cases:
            with self.subTest(kind=kind, kw=kw):
                boundaries, items, warnings = self.plan(
                    [entry("tr_1", "clip_1", "clip_2", kind, **kw)])
                self.assertEqual(boundaries[0]["xfade"], xfade)
                self.assertEqual(boundaries[0]["duration_s"], 0.5)
                self.assertTrue(items[0]["rendered"])
                self.assertEqual(warnings, [])

    def test_dip_to_color_avec_couleur_plan(self):
        boundaries, items, warnings = self.plan(
            [entry("tr_1", "clip_1", "clip_2", "dip_to_color",
                   color="#ffd400")])
        self.assertEqual(boundaries[0]["xfade"], "dip_to_color")
        self.assertEqual(boundaries[0]["color"], "#FFD400")
        self.assertEqual(items[0]["color"], "#FFD400")
        self.assertTrue(items[0]["rendered"])
        self.assertEqual(warnings, [])

    def test_cut_rendu_sans_warning(self):
        boundaries, items, warnings = self.plan(
            [entry("tr_1", "clip_1", "clip_2", "cut", 0)])
        self.assertIsNone(boundaries[0]["xfade"])
        self.assertTrue(items[0]["rendered"])
        self.assertEqual(warnings, [])

    def test_refus_explicites_jamais_silencieux(self):
        cases = [
            entry("tr_1", "clip_1", "clip_2", "dip_to_color"),
            entry("tr_1", "clip_1", "clip_2", "dip_to_color",
                  color="jaune"),
            entry("tr_1", "clip_1", "clip_2", "plugin_libre"),
            entry("tr_1", "clip_1", "clip_2", "wipe"),  # sans direction
            entry("tr_1", "clip_1", "clip_3", "crossfade"),  # non adjacent
            entry("tr_1", "clip_1", "clip_2", "crossfade", 2.5),  # trop long
            entry("tr_1", "clip_1", "clip_2", "crossfade", 0),  # durée nulle
            entry("tr_1", "clip_1", "clip_99", "crossfade"),  # clip absent
        ]
        for transition in cases:
            with self.subTest(transition=transition):
                boundaries, items, warnings = self.plan([transition])
                self.assertFalse(items[0]["rendered"])
                self.assertTrue(items[0]["reason_fr"])
                self.assertEqual(len(warnings), 1)
                self.assertIn("non rendue", warnings[0])
                self.assertIn("Coupe franche", warnings[0])
                self.assertTrue(all(b is None for b in boundaries))

    def test_doublon_et_autre_timeline(self):
        boundaries, items, warnings = self.plan([
            entry("tr_1", "clip_1", "clip_2", "crossfade"),
            entry("tr_2", "clip_1", "clip_2", "wipe",
                  direction="left"),
            entry("tr_3", "clip_9", "clip_10", "crossfade"),
        ])
        self.assertEqual(boundaries[0]["xfade"], "fade")
        self.assertEqual([i["rendered"] for i in items], [True, False])
        self.assertEqual(len(warnings), 1)  # autre timeline : pas un refus

    def test_section_absente_ou_invalide(self):
        boundaries, items = RenderEngine._plan_transitions(
            {}, [seg("clip_1"), seg("clip_2")], [])
        self.assertEqual((boundaries, items), ([None], []))
        with self.assertRaises(Exception):
            RenderEngine._plan_transitions(
                {"transitions": "pas une liste"},
                [seg("clip_1"), seg("clip_2")], [])


class _Ctx:
    cancelled = False

    def __init__(self, job_id):
        self.job_id = job_id

    def progress(self, fraction, message):
        pass


def make_bundle(root: Path, name: str, colors, transitions) -> Path:
    """Clips couleur unie 2 s chacun (rouge, bleu, vert…), adjacents."""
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
    (bundle / "yourcut.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return bundle


def render(root: Path, bundle: Path, name: str):
    result = RenderEngine(root).render(_Ctx(f"job_{name}"), {
        "project_id": f"yc_{name}", "preset_id": "yourcut-shorts",
        "width": W, "height": H, "expected_revision": 1,
        "include_before_after": False})
    video = bundle / "exports" / f"{result['artifact']['render_id']}.mp4"
    return result, video


def mean_pixel(video: Path, at_s: float, x0=0, x1=W):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(at_s), "-i", str(video),
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True).stdout
    assert len(raw) == W * H * 3, len(raw)
    totals, count = [0, 0, 0], 0
    for y in range(H):
        for x in range(x0, x1):
            i = (y * W + x) * 3
            for c in range(3):
                totals[c] += raw[i + c]
            count += 1
    return tuple(round(t / count) for t in totals)


def probe_duration(video: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(video)],
        check=True, capture_output=True, text=True).stdout
    return float(out.strip())


def mean_volume_db(video: Path, start_s: float, duration_s: float) -> float:
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-ss", str(start_s), "-t",
         str(duration_s), "-i", str(video), "-vn", "-af", "volumedetect",
         "-f", "null", "-"], capture_output=True, text=True)
    match = re.search(r"mean_volume:\s*(-?[\d.]+) dB", proc.stderr)
    assert match, proc.stderr[-500:]
    return float(match.group(1))


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe requis")
class RenderTransitionsFramesTest(unittest.TestCase):
    """Preuve frames : mélange mesuré, durée exacte, refus honnêtes."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.cases = {}
        specs = {
            "crossfade": (["0xFF0000", "0x0000FF"],
                          [entry("tr_1", "clip_1", "clip_2",
                                 "crossfade")]),
            "wipe": (["0xFF0000", "0x0000FF"],
                     [entry("tr_1", "clip_1", "clip_2", "wipe",
                            direction="left")]),
            "refuse": (["0xFF0000", "0x0000FF"],
                       [entry("tr_1", "clip_1", "clip_2",
                              "dip_to_color")]),
            "dip": (["0xFF0000", "0x0000FF"],
                    [entry("tr_1", "clip_1", "clip_2", "dip_to_color",
                           color="#FFD400")]),
            "double": (["0xFF0000", "0x0000FF", "0x00FF00"],
                       [entry("tr_1", "clip_1", "clip_2", "crossfade"),
                        entry("tr_2", "clip_2", "clip_3", "slide",
                              direction="right")]),
        }
        for name, (colors, transitions) in specs.items():
            bundle = make_bundle(root, name, colors, transitions)
            cls.cases[name] = render(root, bundle, name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_crossfade_frame_milieu_melange(self):
        result, video = self.cases["crossfade"]
        self.assertEqual(result["transitions"]["rendered"], 1)
        self.assertEqual(result["transitions"]["refused"], [])
        self.assertEqual(result["transitions"]["items"][0]["xfade"],
                         "fade")
        self.assertFalse(any("transition" in w.lower()
                             for w in result["warnings"]))
        before = mean_pixel(video, 1.0)
        middle = mean_pixel(video, 2.0)   # cut, centre de la fenêtre
        early = mean_pixel(video, 1.9)    # fenêtre [1.75, 2.25]
        after = mean_pixel(video, 3.0)
        self.assertGreater(before[0], 240)
        self.assertLess(before[2], 15)
        # Mélange ~50/50 rouge/bleu au cut : ni rouge ni bleu pur.
        self.assertAlmostEqual(middle[0], 127, delta=25)
        self.assertAlmostEqual(middle[2], 127, delta=25)
        self.assertLess(middle[1], 15)
        self.assertGreater(early[0], middle[0])   # progression réelle
        self.assertLess(early[2], middle[2])
        self.assertLess(after[0], 15)
        self.assertGreater(after[2], 240)

    def test_crossfade_duree_timeline_preservee(self):
        _, video = self.cases["crossfade"]
        self.assertAlmostEqual(probe_duration(video), 4.0, delta=0.05)

    def test_crossfade_fondu_audio_symetrique(self):
        _, video = self.cases["crossfade"]
        plein = mean_volume_db(video, 1.0, 0.2)
        pres_du_cut = mean_volume_db(video, 1.9, 0.1)
        self.assertLess(pres_du_cut, plein - 3)

    def test_wipe_moitie_moitie_au_cut(self):
        result, video = self.cases["wipe"]
        self.assertEqual(result["transitions"]["items"][0]["xfade"],
                         "wipeleft")
        left = mean_pixel(video, 2.0, 0, W // 4)
        right = mean_pixel(video, 2.0, 3 * W // 4, W)
        self.assertGreater(left[0], 240)    # encore rouge à gauche
        self.assertLess(left[2], 15)
        self.assertLess(right[0], 15)       # déjà bleu à droite
        self.assertGreater(right[2], 240)
        self.assertAlmostEqual(probe_duration(video), 4.0, delta=0.05)

    def test_dip_to_color_refus_explicite_coupe_franche(self):
        result, video = self.cases["refuse"]
        self.assertEqual(result["transitions"]["rendered"], 0)
        refused = result["transitions"]["refused"]
        self.assertEqual(len(refused), 1)
        self.assertEqual(refused[0]["kind"], "dip_to_color")
        self.assertIn("couleur", refused[0]["reason_fr"])
        self.assertTrue(any("dip_to_color" in w and "non rendue" in w
                            for w in result["warnings"]))
        # Coupe franche prouvée : pur de chaque côté du cut.
        self.assertGreater(mean_pixel(video, 1.9)[0], 240)
        self.assertGreater(mean_pixel(video, 2.1)[2], 240)
        self.assertAlmostEqual(probe_duration(video), 4.0, delta=0.05)

    def test_dip_to_color_pixel_couleur_au_cut(self):
        # Rouge -> dip #FFD400 (255,212,0) -> bleu, fenêtre 0,5 s
        # centrée sur le cut à 2,0 s.
        result, video = self.cases["dip"]
        self.assertEqual(result["transitions"]["rendered"], 1)
        self.assertEqual(result["transitions"]["refused"], [])
        item = result["transitions"]["items"][0]
        self.assertEqual((item["xfade"], item["color"]),
                         ("dip_to_color", "#FFD400"))
        self.assertFalse(any("transition" in w.lower()
                             for w in result["warnings"]))
        before = mean_pixel(video, 1.0)
        quarter = mean_pixel(video, 1.875)  # mi-chemin rouge->couleur
        middle = mean_pixel(video, 2.0)     # cut : couleur pure
        three_quarter = mean_pixel(video, 2.125)  # couleur->bleu
        after = mean_pixel(video, 3.0)
        self.assertGreater(before[0], 240)
        self.assertLess(before[1], 15)
        # Au cut : jaune #FFD400 mesuré (tolérance YUV/encodage).
        self.assertAlmostEqual(middle[0], 255, delta=20)
        self.assertAlmostEqual(middle[1], 212, delta=25)
        self.assertLess(middle[2], 40)
        # Progression réelle des deux côtés, pas un saut.
        self.assertGreater(quarter[1], 60)
        self.assertLess(quarter[1], middle[1] - 30)
        self.assertGreater(three_quarter[2], 60)
        self.assertLess(three_quarter[1], middle[1] - 30)
        self.assertLess(after[0], 15)
        self.assertGreater(after[2], 240)
        self.assertAlmostEqual(probe_duration(video), 4.0, delta=0.05)

    def test_deux_transitions_trois_clips(self):
        result, video = self.cases["double"]
        self.assertEqual(result["transitions"]["rendered"], 2)
        middle1 = mean_pixel(video, 2.0)
        self.assertAlmostEqual(middle1[0], 127, delta=25)
        self.assertAlmostEqual(middle1[2], 127, delta=25)
        # Slide au second cut : bleu et vert présents dans la frame.
        middle2 = mean_pixel(video, 4.0)
        self.assertGreater(middle2[1], 40)   # vert entrant
        self.assertGreater(middle2[2], 40)   # bleu sortant
        self.assertAlmostEqual(probe_duration(video), 6.0, delta=0.05)


if __name__ == "__main__":
    unittest.main()
