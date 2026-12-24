"""L8 dip_to_color x masque 357 x couleur 356 : sonde combinée (pixel cut).

A porter tel quel dans yourcut/mcp/tests/ par l'integrateur.
Lancer : python3 -m unittest yourcut.mcp.tests.test_dip_masque_couleur_l8 -v

Prouve en un seul rendu : avant la fenetre, centre teinte / exterieur
noir (masque add actif, couleur keyframee) ; au cut, pixel #FFD400 pur
au centre ET hors du cercle du masque (source couleur du dip non
masquee/non teintee) ; progression monotone aux quarts de fenetre ;
duree preservee ; rendered=1, refused=[].
Second rendu : masque anime traversant le cut, comportement fige
(tpad clone de la frame de bord) fige en assertion.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.jobs_render import RenderEngine

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
W, H = 320, 240


class _Ctx:
    cancelled = False

    def __init__(self, job_id):
        self.job_id = job_id

    def progress(self, fraction, message):
        pass


def _mask(cx0, cx1):
    def frame(ticks, cx):
        return {"ticks": ticks, "mask_mode": "add",
                "interpolation": "linear",
                "mask_milli": {"cx": cx, "cy": 500, "radius": 300,
                               "feather": 0, "opacity": 1000,
                               "expansion": 0}}
    return {"keyframes": [frame(0, cx0), frame(2 * TICKS, cx1)]}


def _color(rgb0, rgb1):
    return {"keyframes": [
        {"ticks": 0, "color_rgb": rgb0, "interpolation": "linear"},
        {"ticks": 2 * TICKS, "color_rgb": rgb1,
         "interpolation": "linear"}]}


def make_bundle(root, name, fx1_params, fx2_params):
    bundle = root / f"{name}.yourcut"
    (bundle / "media").mkdir(parents=True)
    assets, clips = [], []
    for i in range(2):
        src = bundle / "media" / f"clip{i}.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             f"color=c=white:size={W}x{H}:rate=30:duration=2",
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
            "speed": 1, "effects": [f"fx_{i + 1}"], "gain_db": 0})
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": f"yc_{name}", "name": name, "revision": 1,
        "settings": {"width": W, "height": H,
                     "fps": {"num": 30, "den": 1}},
        "assets": assets,
        "timelines": [{"id": "tl_1", "clips": clips}],
        # zoom intensity 0 = porteur neutre des keyframes (scale 1).
        "effects": [
            {"id": "fx_1", "engine": "yourcut", "effect": "zoom",
             "effect_kind": "zoom", "clip": "clip_1", "intensity": 0,
             "params": {"intensity": 0, **fx1_params}},
            {"id": "fx_2", "engine": "yourcut", "effect": "zoom",
             "effect_kind": "zoom", "clip": "clip_2", "intensity": 0,
             "params": {"intensity": 0, **fx2_params}}],
        "captions": [],
        "transitions": [{
            "id": "tr_1", "from_clip": "clip_1", "to_clip": "clip_2",
            "kind": "dip_to_color",
            "duration_ticks": int(0.5 * TICKS), "color": "#FFD400"}],
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    result = RenderEngine(root).render(_Ctx(f"job_{name}"), {
        "project_id": f"yc_{name}", "preset_id": "yourcut-shorts",
        "width": W, "height": H, "expected_revision": 1,
        "include_before_after": False})
    video = bundle / "exports" / f"{result['artifact']['render_id']}.mp4"
    return result, video


def box_pixel(video, at_s, x0, y0, size=20):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(at_s), "-i", str(video),
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True).stdout
    assert len(raw) == W * H * 3, len(raw)
    totals, count = [0, 0, 0], 0
    for y in range(y0, y0 + size):
        for x in range(x0, x0 + size):
            i = (y * W + x) * 3
            for c in range(3):
                totals[c] += raw[i + c]
            count += 1
    return tuple(round(t / count) for t in totals)


def centre(video, at_s):
    return box_pixel(video, at_s, W // 2 - 10, H // 2 - 10)


def corner(video, at_s):
    return box_pixel(video, at_s, 0, 0)


def duration(video):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(video)],
        check=True, capture_output=True, text=True).stdout
    return float(out.strip())


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe requis")
class DipMasqueCouleurTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        # Clip 1 blanc : masque add centre (r=0,3*240=72 px) +
        # couleur blanc -> rouge franc sur 2 s. Clip 2 blanc :
        # couleur bleue keyframee constante. Dip #FFD400, 0,5 s.
        cls.main = make_bundle(
            root, "dipcombo",
            {"mask": _mask(500, 500),
             "color": _color([255, 255, 255], [255, 0, 0])},
            {"color": _color([0, 0, 255], [0, 0, 255])})
        # Masque anime cx 0,2 -> 0,8 traversant le cut, sans teinte.
        cls.frozen = make_bundle(
            root, "dipfrozen",
            {"mask": _mask(200, 800)},
            {"color": _color([0, 0, 255], [0, 0, 255])})

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_pixel_cut_pur_hors_masque(self):
        result, video = self.main
        self.assertEqual(result["transitions"]["rendered"], 1)
        self.assertEqual(result["transitions"]["refused"], [])
        item = result["transitions"]["items"][0]
        self.assertEqual((item["xfade"], item["color"]),
                         ("dip_to_color", "#FFD400"))
        # Avant fenetre (1,0 s) : centre teinte mi-chemin blanc->rouge,
        # coin noir hors masque.
        c_before, k_before = centre(video, 1.0), corner(video, 1.0)
        self.assertGreater(c_before[0], 240)
        self.assertTrue(90 < c_before[1] < 170, c_before)
        self.assertLess(max(k_before), 25, k_before)
        # Quart (1,875 s) : melange ~50/50 avec #FFD400 des deux cotes.
        c_q, k_q = centre(video, 1.875), corner(video, 1.875)
        self.assertTrue(60 < c_q[1] < 170, c_q)
        self.assertTrue(80 < k_q[0] < 180, k_q)
        self.assertTrue(60 < k_q[1] < 160, k_q)
        # Cut (2,0 s) : #FFD400 pur au centre ET hors masque.
        for label, px in [("centre", centre(video, 2.0)),
                          ("coin", corner(video, 2.0))]:
            self.assertAlmostEqual(px[0], 255, delta=20, msg=label)
            self.assertAlmostEqual(px[1], 212, delta=25, msg=label)
            self.assertLess(px[2], 40, (label, px))
        # Trois-quarts (2,125 s) : melange couleur -> bleu.
        c_tq = centre(video, 2.125)
        self.assertGreater(c_tq[2], 60)
        self.assertLess(c_tq[1], 212 - 30)
        # Apres (3,0 s) : bleu keyframe plein cadre, plus de masque.
        c_after, k_after = centre(video, 3.0), corner(video, 3.0)
        self.assertLess(c_after[0], 25)
        self.assertGreater(c_after[2], 230)
        self.assertGreater(k_after[2], 230)
        self.assertAlmostEqual(duration(video), 4.0, delta=0.05)

    def test_masque_anime_fige_pendant_demi_fenetre(self):
        # Au quart (1,875 s), x=300..319,y=110..129 : dans le cercle
        # fige de bord (cx=0,8, bord droit ~327) mais hors du cercle
        # si l'animation continuait (cx~0,76, bord droit ~315, boite
        # majoritairement dehors). Blanc fige melange 50/50 au jaune
        # => R haut ; noir continue => R ~127.
        result, video = self.frozen
        self.assertEqual(result["transitions"]["rendered"], 1)
        self.assertEqual(result["transitions"]["refused"], [])
        edge = box_pixel(video, 1.875, W - 20, H // 2 - 10)
        self.assertGreater(edge[0], 190, edge)
        self.assertGreater(edge[1], 170, edge)


if __name__ == "__main__":
    unittest.main()
