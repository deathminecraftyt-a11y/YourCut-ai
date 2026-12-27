"""339 « Animation de formes » — option B (G-339 B décidée
par Nlox le 2026-12-24 à 01:48 CET).

Sans nouvel outil, total 206 : kind ``shape_morph`` de l'outil
existant ``yourcut.effect_add``/``effect_update``, delta dispatch 0.
Morph réel entre deux paths choisis par le test, frame intermédiaire
mesurée en pixels, no-op constant, négatifs refusés, rendu local
overlay mesuré. Aucun comptage matrice, aucune promotion.

Lancer : python3 -m unittest \
    yourcut.mcp.tests.test_animation_formes_339 -v
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.core.operations import Operation, validate_effect_params
from yourcut.core.shape_animation import (
    morph_points, parse_path, polygon_area, rasterize,
    render_morph_frames, render_morph_overlay_frames)

A = "M 0.50 0.15 L 0.85 0.80 L 0.15 0.80 Z"
B = ("M 0.50 0.08 L 0.86 0.29 L 0.86 0.71 "
     "L 0.50 0.92 L 0.14 0.71 L 0.14 0.29 Z")
TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def _aire_px(img):
    px = img.load()
    return sum(1 for y in range(img.height) for x in range(img.width)
               if px[x, y][0] > 127)


class TestPathBorne339(unittest.TestCase):
    def test_parse_valide(self):
        self.assertEqual(len(parse_path(A)), 3)
        self.assertGreater(polygon_area(parse_path(B)),
                           polygon_area(parse_path(A)))

    def test_negatifs_refuses(self):
        for mauvais in (
                "bonjour", "M 0.1 0.1 C 0.5 0.9 0.9 0.5 0.9 0.9 Z",
                "M 0.1 0.1 L 1.4 0.5 L 0.1 0.9 Z",
                "M -0.1 0.1 L 0.9 0.5 L 0.1 0.9 Z",
                "M 0.1 0.1 L 0.9 0.5 L 0.1 0.9",
                "M 0.1 0.5 L 0.5 0.5 L 0.9 0.5 Z",
                "M 0.1 0.1 L 0.9 0.5 L 0.1 0.9 Z; rm -rf /", ""):
            with self.assertRaises(ValueError, msg=mauvais):
                parse_path(mauvais)
        with self.assertRaises(ValueError):
            morph_points(A, B, 1.5)
        with self.assertRaises(ValueError):
            morph_points(A, B, 0.5, easing="linear")

    def test_frame_intermediaire_entre_les_deux(self):
        aires = [_aire_px(rasterize(morph_points(A, B, t), 160, 160))
                 for t in (0.0, 0.5, 1.0)]
        self.assertLess(aires[0], aires[1])
        self.assertLess(aires[1], aires[2])

    def test_noop_parametre_constant(self):
        frames = render_morph_frames(A, A, 3, 160, 160)
        self.assertEqual([_aire_px(f) for f in frames],
                         [_aire_px(frames[0])] * 3)
        self.assertEqual(list(frames[0].getdata()),
                         list(frames[-1].getdata()))

    def test_overlay_transparent_aires(self):
        aires = [sum(1 for px in f.getdata() if px[3] > 0)
                 for f in render_morph_overlay_frames(
                     A, B, 3, 320, 320)]
        self.assertEqual(aires, [23485, 34809, 46231])


class TestOptionBSansNouvelOutil(unittest.TestCase):
    PARAMS = {"shape_path_from": A, "shape_path_to": B,
              "shape_fill": "#ffffff", "shape_easing": "ease_in_out",
              "shape_opacity": 0.9}

    def test_operation_effect_add_valide_et_refus(self):
        op = Operation("effect.add", {
            "effect_id": "fx_1", "clip_id": "clip_1",
            "effect_kind": "shape_morph", "intensity": 0.5,
            **self.PARAMS})
        self.assertEqual(op.params["shape_fill"], "#FFFFFF")
        for mauvais in (
                {**self.PARAMS, "shape_path_to": "M 0 0 C 1 1 1 1 Z"},
                {k: v for k, v in self.PARAMS.items()
                 if k != "shape_path_to"},
                {**self.PARAMS, "shape_easing": "linear"},
                {**self.PARAMS, "shape_fill": "red;drop"},
                {**self.PARAMS, "shape_opacity": 1.5}):
            with self.assertRaises(Exception, msg=str(mauvais)):
                Operation("effect.add", {
                    "effect_id": "fx_1", "clip_id": "clip_1",
                    "effect_kind": "shape_morph", "intensity": 0.5,
                    **mauvais})
        # Paramètre forme sur un autre kind : refus, pas ignoré.
        with self.assertRaises(ValueError):
            validate_effect_params("blur", {"shape_path_from": A})

    def test_schema_outil_existant_et_dispatch_zero(self):
        from yourcut.mcp import registry
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        noms = [s["name"] for s in WRITE_TOOL_SPECS]
        self.assertNotIn("yourcut.animation.shape", noms)
        self.assertNotIn("yourcut.animation_shape", noms)
        for name in ("yourcut.effect_add", "yourcut.effect_update"):
            spec = next(s for s in WRITE_TOOL_SPECS
                        if s["name"] == name)
            props = spec["inputSchema"]["properties"]
            self.assertIn("shape_morph",
                          props["effect_kind"]["enum"])
            for field in self.PARAMS:
                self.assertIn(field, props, (name, field))
        # Delta dispatch 0 : compteur registre (129 depuis media_organize/timeline_analyze 2026-12-27).
        self.assertEqual(registry.compteur()["branche_reel"], 129)

    def test_plan_canonique_milli_et_chaine(self):
        from yourcut.mcp.write_path import (
            encode_operations, project_state_for_plan)
        op = Operation("effect.add", {
            "effect_id": "fx_1", "clip_id": "clip_1",
            "effect_kind": "shape_morph", "intensity": 0.5,
            **self.PARAMS})
        encoded = encode_operations([op])[0]["params"]
        self.assertEqual(encoded["shape_opacity_milli"], 900)
        self.assertEqual(encoded["shape_path_from"], A)
        state = {"clips": {}, "captions": {}, "effects": {
            "fx_1": {"clip_id": "clip_1",
                     "effect_kind": "shape_morph", "intensity": 0.5,
                     "params": dict(self.PARAMS)}}}
        projected = project_state_for_plan(state)
        params = projected["effects"]["fx_1"]["params"]
        self.assertEqual(params["shape_opacity_milli"], 900)
        self.assertEqual(params["shape_path_to"], B)


class _Ctx:
    job_id = "job_339_test"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class TestRenduOverlay339(unittest.TestCase):
    def test_rendu_morph_aires_croissantes(self):
        from yourcut.mcp.jobs_render import RenderEngine
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        bundle = root / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        src = bundle / "media" / "clip1.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             "color=c=black:s=160x160:r=10:d=2",
             "-f", "lavfi", "-i",
             "sine=frequency=440:sample_rate=48000:duration=2",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
             "-shortest", str(src)], check=True, capture_output=True)
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Formes 339",
            "revision": 1,
            "settings": {"width": 160, "height": 160,
                         "fps": {"num": 10, "den": 1}},
            "documents": [],
            "assets": [{"id": "asset_1", "kind": "video",
                        "sha256": hashlib.sha256(
                            src.read_bytes()).hexdigest(),
                        "paths": ["media/clip1.mp4"]}],
            "timelines": [{"id": "tl_1", "name": "Principale",
                           "sequence_id": "seq1", "clips": [{
                               "id": "clip_1", "track": "V1",
                               "asset": "asset_1", "start_ticks": 0,
                               "source_in_ticks": 0,
                               "duration_ticks": 2 * TICKS,
                               "speed": 1, "effects": ["fx_1"],
                               "gain_db": 0}]}],
            "effects": [{
                "id": "fx_1", "effect_kind": "shape_morph",
                "intensity": 0.5,
                "params": {"shape_path_from": A,
                           "shape_path_to": B,
                           "shape_fill": "#FFFFFF",
                           "shape_easing": "ease_in_out",
                           "shape_opacity": 1.0}}],
            "captions": [],
            "history": {"head": None, "operations": []},
            "renders": [], "previews": [],
        }
        (bundle / "yourcut.json").write_text(json.dumps(doc),
                                             encoding="utf-8")
        result = RenderEngine(root).render(_Ctx(), {
            "project_id": "yc_demo",
            "preset_id": "yourcut-apercu-rapide",
            "width": 160, "height": 160, "fps_num": 10, "fps_den": 1,
            "include_before_after": False, "expected_revision": 1})
        path = bundle / "exports" / (
            result["artifact"]["render_id"] + ".mp4")
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path),
             "-vf", "format=gray", "-f", "rawvideo", "-"],
            check=True, capture_output=True)
        size = 160 * 160
        frames = [proc.stdout[i * size:(i + 1) * size]
                  for i in range(len(proc.stdout) // size)]
        self.assertGreaterEqual(len(frames), 10)
        aires = [sum(1 for px in frames[i] if px > 127)
                 for i in (0, len(frames) // 2, len(frames) - 1)]
        self.assertLess(aires[0], aires[1], aires)
        self.assertLess(aires[1], aires[2], aires)


if __name__ == "__main__":
    unittest.main()


# --- Sondes combinaisons shape_morph x dip redéposées en tests ---
# Sources : S1-S5 cycle19 agent-18, T1-T3 cycle20 agent-18,
# T4-T7 cycle21 agent-18 (bornes : jusqu'à six formes par clip,
# masque add/subtract feather/expansion, expansion négative
# -100 milli, feather animé 0->300 milli ; non exercés : plus
# de six, expansion animée, feather animé subtract, expansion
# négative add, bornes extrêmes feather 500 / expansion ±250).
from yourcut.mcp.jobs_render import RenderEngine as _SondeRenderEngine
_SONDE_TICKS = 254_016_000_000; _SONDE_W, _SONDE_H = 320, 240
_SONDE_TRI = "M 0.50 0.15 L 0.85 0.80 L 0.15 0.80 Z"
_SONDE_HEX = "M 0.50 0.08 L 0.86 0.29 L 0.86 0.71 L 0.50 0.92 L 0.14 0.71 L 0.14 0.29 Z"
_SONDE_SQ_S = "M 0.46 0.46 L 0.54 0.46 L 0.54 0.54 L 0.46 0.54 Z"
_SONDE_SQ_M = "M 0.40 0.40 L 0.60 0.40 L 0.60 0.60 L 0.40 0.60 Z"
_SONDE_SQ_L = "M 0.34 0.34 L 0.66 0.34 L 0.66 0.66 L 0.34 0.66 Z"
_SONDE_SQ_BIG = "M 0.10 0.10 L 0.90 0.10 L 0.90 0.90 L 0.10 0.90 Z"
_SONDE_SQ_C = "M 0.42 0.42 L 0.58 0.42 L 0.58 0.58 L 0.42 0.58 Z"
class _sonde_Ctx:
    cancelled = False
    def __init__(self, j): self.job_id = j
    def progress(self, f, m): pass
def _sonde_shape(fid, clip, frm, to, fill, opacity=1.0):
    return {"id": fid, "engine": "yourcut", "effect": "shape_morph",
      "effect_kind": "shape_morph", "clip": clip, "intensity": 0.5,
      "params": {"shape_path_from": frm, "shape_path_to": to,
        "shape_fill": fill, "shape_easing": "ease_in_out",
        "shape_opacity": opacity}}
def _sonde_render(root, name, bg, fx):
    bundle = root / f"{name}.yourcut"; (bundle / "media").mkdir(parents=True)
    assets, clips, effects = [], [], []
    for i in range(2):
        src = bundle / "media" / f"clip{i}.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
          f"color=c={bg[i]}:size={_SONDE_W}x{_SONDE_H}:rate=30:duration=2", "-f", "lavfi",
          "-i", "sine=frequency=440:sample_rate=48000:duration=2",
          "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
          "-shortest", str(src)], check=True, capture_output=True)
        assets.append({"id": f"asset_{i+1}", "kind": "video",
          "sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
          "paths": [f"media/clip{i}.mp4"]})
        clips.append({"id": f"clip_{i+1}", "track": "V1",
          "asset": f"asset_{i+1}", "start_ticks": int(i * 2 * _SONDE_TICKS),
          "source_in_ticks": 0, "duration_ticks": int(2 * _SONDE_TICKS),
          "speed": 1, "effects": [f["id"] for f in fx[i]], "gain_db": 0})
        effects.extend(fx[i])
    doc = {"format": "yourcut.project", "schema_version": 1,
      "project_id": f"yc_{name}", "name": name, "revision": 1,
      "settings": {"width": _SONDE_W, "height": _SONDE_H, "fps": {"num": 30, "den": 1}},
      "assets": assets, "timelines": [{"id": "tl_1", "clips": clips}],
      "effects": effects, "captions": [],
      "transitions": [{"id": "tr_1", "from_clip": "clip_1",
        "to_clip": "clip_2", "kind": "dip_to_color",
        "duration_ticks": int(0.5 * _SONDE_TICKS), "color": "#FFD400"}]}
    (bundle / "yourcut.json").write_text(json.dumps(doc), encoding="utf-8")
    r = _SondeRenderEngine(root).render(_sonde_Ctx(f"job_{name}"),
      {"project_id": f"yc_{name}", "preset_id": "yourcut-shorts",
       "width": _SONDE_W, "height": _SONDE_H, "expected_revision": 1,
       "include_before_after": False})
    video = bundle / "exports" / f"{r['artifact']['render_id']}.mp4"
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
      "format=duration", "-of", "csv=p=0", str(video)], check=True,
      capture_output=True, text=True).stdout.strip())
    tr = r["transitions"]
    print(f"[{name}] rendered={tr['rendered']} refused={tr['refused']} "
          f"duration={dur:.3f}")
    assert tr["rendered"] == 1 and tr["refused"] == [] and abs(dur - 4.0) < 0.05
    return video
def _sonde_frame(v, at):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(at), "-i",
      str(v), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
      check=True, capture_output=True).stdout
    assert len(raw) == _SONDE_W * _SONDE_H * 3; return raw
def _sonde_box(raw, x0, y0, size=20):
    t = [0, 0, 0]
    for y in range(y0, y0 + size):
        for x in range(x0, x0 + size):
            i = (y * _SONDE_W + x) * 3
            for c in range(3): t[c] += raw[i + c]
    return tuple(round(v / (size * size)) for v in t)
def _sonde_count(raw, p):
    return sum(1 for i in range(0, len(raw), 3)
               if p(raw[i], raw[i+1], raw[i+2]))
def _sonde_centre(raw): return _sonde_box(raw, _SONDE_W//2 - 10, _SONDE_H//2 - 10)
def _sonde_corner(raw): return _sonde_box(raw, 0, 0)
def _sonde_dip_pure(raw, label):
    y = _sonde_count(raw, lambda r, g, b: r > 200 and 170 < g < 245 and b < 80)
    print(f"  dip pur {label}: _sonde_centre={_sonde_centre(raw)} coin={_sonde_corner(raw)} jaune={y}")
    assert y > 0.95 * _SONDE_W * _SONDE_H, (label, y)
def _sonde_mask_carrier(fid, clip, frames):
    return {"id": fid, "engine": "yourcut", "effect": "zoom",
      "effect_kind": "zoom", "clip": clip, "intensity": 0,
      "params": {"intensity": 0, "mask": {"keyframes": frames}}}
def _sonde_mframe(t, mode, cx, cy, radius, feather=0, expansion=0):
    return {"ticks": t, "mask_mode": mode, "interpolation": "linear",
      "mask_milli": {"cx": cx, "cy": cy, "radius": radius,
        "feather": feather, "opacity": 1000, "expansion": expansion}}

class TestCombinaisonsShapeMorphDip339(unittest.TestCase):
    """Un test par sonde S1-S5/T1-T7, assertions pixel des sondes."""

    def test_sonde_s1(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # S1 trois formes: grande blanche 0.5, moyenne bleue, petite rouge dessus
            v=_sonde_render(root,"s1trois",["black","black"],[
              [_sonde_shape("fx_1a","clip_1",_SONDE_TRI,_SONDE_HEX,"#FFFFFF",0.5),
               _sonde_shape("fx_1b","clip_1",_SONDE_SQ_M,_SONDE_SQ_M,"#0000FF",1.0),
               _sonde_shape("fx_1c","clip_1",_SONDE_SQ_S,_SONDE_SQ_S,"#FF0000",1.0)],
              [_sonde_shape("fx_2","clip_2",_SONDE_TRI,_SONDE_HEX,"#FFFFFF",0.5)]])
            raw=_sonde_frame(v,1.0); c=_sonde_centre(raw); mid=_sonde_box(raw,100,110); k=_sonde_corner(raw)
            blue=_sonde_count(raw,lambda r,g,b:b>200 and r<80 and g<80)
            print(f"S1 t=1.0 _sonde_centre={c} interieur={mid} coin={k} bleu_px={blue}")
            assert c[0]>200 and c[1]<80 and c[2]<80,c          # 3e forme rouge dessus
            assert blue>500,blue                                # 2e forme visible autour
            assert all(90<ch<170 for ch in mid),mid             # 1re forme 0.5 grise
            assert max(k)<25,k
            _sonde_dip_pure(_sonde_frame(v,2.0),"S1 t=2.0")
            print("S1 OK trois shape_morph meme clip x dip")

    def test_sonde_s2(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # S2 shape_opacity 0
            v=_sonde_render(root,"s2zero",["black","white"],[
              [_sonde_shape("fx_1","clip_1",_SONDE_TRI,_SONDE_HEX,"#FFFFFF",0.0)],
              [_sonde_shape("fx_2","clip_2",_SONDE_TRI,_SONDE_HEX,"#FF0000",0.0)]])
            raw=_sonde_frame(v,1.0); c,k=_sonde_centre(raw),_sonde_corner(raw)
            white=_sonde_count(raw,lambda r,g,b:r>200 and g>200 and b>200)
            print(f"S2 t=1.0 _sonde_centre={c} coin={k} blanc_px={white}")
            assert max(c)<25 and max(k)<25 and white==0,(c,k,white)
            _sonde_dip_pure(_sonde_frame(v,2.0),"S2 t=2.0")
            raw=_sonde_frame(v,3.0); c,k=_sonde_centre(raw),_sonde_corner(raw)
            red=_sonde_count(raw,lambda r,g,b:r>200 and g<80 and b<80)
            print(f"S2 t=3.0 _sonde_centre={c} coin={k} rouge_px={red}")
            assert min(c)>230 and red==0,(c,red)                # fond blanc, forme invisible
            print("S2 OK shape_opacity 0 x dip (accepte, forme invisible)")

    def test_sonde_s3(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # S3 masque add + grande forme rouge debordant
            def mask_add():
                fr=lambda t:{"ticks":t,"mask_mode":"add","interpolation":"linear",
                  "mask_milli":{"cx":500,"cy":500,"radius":300,"feather":0,"opacity":1000,"expansion":0}}
                return {"keyframes":[fr(0),fr(2*_SONDE_TICKS)]}
            carrier={"id":"fx_1m","engine":"yourcut","effect":"zoom","effect_kind":"zoom",
              "clip":"clip_1","intensity":0,"params":{"intensity":0,"mask":mask_add()}}
            v=_sonde_render(root,"s3add",["white","white"],[
              [carrier,_sonde_shape("fx_1","clip_1",_SONDE_SQ_BIG,_SONDE_SQ_BIG,"#FF0000")],
              [_sonde_shape("fx_2","clip_2",_SONDE_SQ_C,_SONDE_SQ_C,"#FF0000")]])
            raw=_sonde_frame(v,1.0); c=_sonde_centre(raw); k=_sonde_corner(raw); bord=_sonde_box(raw,35,110,10)
            print(f"S3 t=1.0 _sonde_centre={c} bord_hors_masque={bord} coin={k}")
            assert c[0]>200 and c[1]<80,c
            assert bord[0]>200 and bord[1]<80,bord              # forme hors masque: non decoupee
            assert max(k)<40,k                                  # fond hors masque+forme: noir (add)
            _sonde_dip_pure(_sonde_frame(v,2.0),"S3 t=2.0")
            print("S3 OK masque add (forme non decoupee) x dip")

    def test_sonde_s4(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # S4 forme sur le seul clip suivant
            v=_sonde_render(root,"s4clip2",["black","black"],[
              [],[_sonde_shape("fx_2","clip_2",_SONDE_TRI,_SONDE_HEX,"#FFFFFF",1.0)]])
            raw=_sonde_frame(v,1.0); c,k=_sonde_centre(raw),_sonde_corner(raw)
            white=_sonde_count(raw,lambda r,g,b:r>200 and g>200 and b>200)
            print(f"S4 t=1.0 _sonde_centre={c} coin={k} blanc_px={white}")
            assert max(c)<25 and white==0,(c,white)
            _sonde_dip_pure(_sonde_frame(v,2.0),"S4 t=2.0")
            raw=_sonde_frame(v,3.0); c,k=_sonde_centre(raw),_sonde_corner(raw)
            print(f"S4 t=3.0 _sonde_centre={c} coin={k}")
            assert min(c)>230 and max(k)<25,(c,k)
            print("S4 OK forme sur le seul clip suivant x dip")

    def test_sonde_s5(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # S5 opacite keyframee 1000->250 + forme blanche, fond blanc
            def kf_opacity(fid,clip):
                return {"id":fid,"engine":"yourcut","effect":"zoom","effect_kind":"zoom",
                  "clip":clip,"intensity":0,"params":{"intensity":0,"opacity":{"keyframes":[
                    {"ticks":0,"value_milli":1000,"interpolation":"linear"},
                    {"ticks":2*_SONDE_TICKS,"value_milli":250,"interpolation":"linear"}]}}}
            v=_sonde_render(root,"s5kfop",["white","white"],[
              [kf_opacity("fx_1o","clip_1"),_sonde_shape("fx_1","clip_1",_SONDE_TRI,_SONDE_HEX,"#FFFFFF")],
              [kf_opacity("fx_2o","clip_2"),_sonde_shape("fx_2","clip_2",_SONDE_TRI,_SONDE_HEX,"#FFFFFF")]])
            raw=_sonde_frame(v,0.1); c,k=_sonde_centre(raw),_sonde_corner(raw)
            print(f"S5 t=0.1 _sonde_centre={c} coin={k}")
            assert min(k)>200,k                                 # debut: fond quasi plein
            raw=_sonde_frame(v,1.6); c,k=_sonde_centre(raw),_sonde_corner(raw)
            print(f"S5 t=1.6 _sonde_centre={c} coin={k}")
            assert min(c)>230,c                                 # forme NON attenuee
            assert all(60<ch<140 for ch in k),k                 # fond ~0.4*255=102
            _sonde_dip_pure(_sonde_frame(v,2.0),"S5 t=2.0")
            raw=_sonde_frame(v,3.6); c,k=_sonde_centre(raw),_sonde_corner(raw)
            print(f"S5 t=3.6 _sonde_centre={c} coin={k}")
            assert min(c)>230 and all(60<ch<140 for ch in k),(c,k)
            print("S5 OK opacite keyframee (fond attenue, forme pleine) x dip")

    def test_sonde_t1(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # T1 quatre formes: blanche 0.5, bleue, verte, petite rouge dessus
            v = _sonde_render(root, "t1quatre", ["black", "black"], [
              [_sonde_shape("fx_1a", "clip_1", _SONDE_TRI, _SONDE_HEX, "#FFFFFF", 0.5),
               _sonde_shape("fx_1b", "clip_1", _SONDE_SQ_L, _SONDE_SQ_L, "#0000FF"),
               _sonde_shape("fx_1c", "clip_1", _SONDE_SQ_M, _SONDE_SQ_M, "#00FF00"),
               _sonde_shape("fx_1d", "clip_1", _SONDE_SQ_S, _SONDE_SQ_S, "#FF0000")],
              [_sonde_shape("fx_2", "clip_2", _SONDE_TRI, _SONDE_HEX, "#FFFFFF", 0.5)]])
            raw = _sonde_frame(v, 1.0); c, k = _sonde_centre(raw), _sonde_corner(raw)
            blue = _sonde_count(raw, lambda r, g, b: b > 200 and r < 80 and g < 80)
            green = _sonde_count(raw, lambda r, g, b: g > 200 and r < 80 and b < 80)
            print(f"T1 t=1.0 _sonde_centre={c} coin={k} bleu_px={blue} vert_px={green}")
            assert c[0] > 200 and c[1] < 80 and c[2] < 80, c
            assert blue > 500 and green > 500, (blue, green)
            assert max(k) < 25, k
            _sonde_dip_pure(_sonde_frame(v, 2.0), "T1 t=2.0")
            print("T1 OK quatre shape_morph meme clip x dip")

    def test_sonde_t2(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # T2 masque subtract feather/expansion non nuls + grande forme rouge
            carrier = _sonde_mask_carrier("fx_1m", "clip_1", [
              _sonde_mframe(0, "subtract", 500, 500, 300, feather=200, expansion=100),
              _sonde_mframe(2 * _SONDE_TICKS, "subtract", 500, 500, 300, feather=200, expansion=100)])
            v = _sonde_render(root, "t2feather", ["white", "white"], [
              [carrier, _sonde_shape("fx_1", "clip_1", _SONDE_SQ_BIG, _SONDE_SQ_BIG, "#FF0000")],
              [_sonde_shape("fx_2", "clip_2", _SONDE_SQ_C, _SONDE_SQ_C, "#FF0000")]])
            raw = _sonde_frame(v, 1.0); c, k = _sonde_centre(raw), _sonde_corner(raw)
            print(f"T2 t=1.0 _sonde_centre={c} coin={k}")
            assert c[0] > 200 and c[1] < 80, c  # forme repeint le trou feather
            assert min(k) > 200, k              # fond blanc hors forme/masque
            _sonde_dip_pure(_sonde_frame(v, 2.0), "T2 t=2.0")
            print("T2 OK masque subtract feather+expansion (forme non decoupee) x dip")

    def test_sonde_t3(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # T3 masque anime cx/radius + grande forme rouge
            carrier = _sonde_mask_carrier("fx_1m", "clip_1", [
              _sonde_mframe(0, "add", 300, 500, 200),
              _sonde_mframe(2 * _SONDE_TICKS, "add", 700, 500, 400)])
            v = _sonde_render(root, "t3anime", ["white", "white"], [
              [carrier, _sonde_shape("fx_1", "clip_1", _SONDE_SQ_BIG, _SONDE_SQ_BIG, "#FF0000")],
              [_sonde_shape("fx_2", "clip_2", _SONDE_SQ_C, _SONDE_SQ_C, "#FF0000")]])
            for at in (0.2, 1.6):  # 1.6 < debut dip 1.75
                raw = _sonde_frame(v, at); c, k = _sonde_centre(raw), _sonde_corner(raw)
                bord = _sonde_box(raw, 35, 110, 10)
                print(f"T3 t={at} _sonde_centre={c} bord={bord} coin={k}")
                assert c[0] > 200 and c[1] < 80, c
                assert bord[0] > 200 and bord[1] < 80, bord  # hors masque anime
                assert max(k) < 40, k  # fond hors masque+forme noir (add)
            _sonde_dip_pure(_sonde_frame(v, 2.0), "T3 t=2.0")
            print("T3 OK masque anime cx/radius (forme non decoupee) x dip")

    def test_sonde_t4(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # T4 six formes meme clip: blanche .5, bleue, verte, jaune, cyan, petite rouge
            SQ_XL="M 0.28 0.28 L 0.72 0.28 L 0.72 0.72 L 0.28 0.72 Z"
            SQ_YS="M 0.38 0.38 L 0.62 0.38 L 0.62 0.62 L 0.38 0.62 Z"
            v = _sonde_render(root, "t4six", ["black","black"], [
              [_sonde_shape("fx_1a","clip_1",_SONDE_TRI,_SONDE_HEX,"#FFFFFF",0.5),
               _sonde_shape("fx_1b","clip_1",SQ_XL,SQ_XL,"#0000FF"),
               _sonde_shape("fx_1c","clip_1",_SONDE_SQ_L,_SONDE_SQ_L,"#00FF00"),
               _sonde_shape("fx_1d","clip_1",SQ_YS,SQ_YS,"#FFFF00"),
               _sonde_shape("fx_1e","clip_1",_SONDE_SQ_M,_SONDE_SQ_M,"#00FFFF"),
               _sonde_shape("fx_1f","clip_1",_SONDE_SQ_S,_SONDE_SQ_S,"#FF0000")],
              [_sonde_shape("fx_2","clip_2",_SONDE_TRI,_SONDE_HEX,"#FFFFFF",0.5)]])
            raw=_sonde_frame(v,1.0); c,k=_sonde_centre(raw),_sonde_corner(raw)
            blue=_sonde_count(raw,lambda r,g,b:b>200 and r<80 and g<80)
            green=_sonde_count(raw,lambda r,g,b:g>200 and r<80 and b<80)
            yellow=_sonde_count(raw,lambda r,g,b:r>200 and g>200 and b<80)
            cyan=_sonde_count(raw,lambda r,g,b:g>200 and b>200 and r<80)
            print(f"T4 t=1.0 _sonde_centre={c} coin={k} bleu={blue} vert={green} jaune={yellow} cyan={cyan}")
            assert c[0]>200 and c[1]<80 and c[2]<80,c
            assert blue>300 and green>300 and yellow>300 and cyan>300,(blue,green,yellow,cyan)
            assert max(k)<25,k
            _sonde_dip_pure(_sonde_frame(v,2.0),"T4 t=2.0"); print("T4 OK six shape_morph meme clip x dip")

    def test_sonde_t5(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # T5 masque add feather+expansion + grande forme rouge
            carrier=_sonde_mask_carrier("fx_1m","clip_1",[
              _sonde_mframe(0,"add",500,500,300,feather=200,expansion=100),
              _sonde_mframe(2*_SONDE_TICKS,"add",500,500,300,feather=200,expansion=100)])
            v=_sonde_render(root,"t5addfeather",["white","white"],[
              [carrier,_sonde_shape("fx_1","clip_1",_SONDE_SQ_BIG,_SONDE_SQ_BIG,"#FF0000")],
              [_sonde_shape("fx_2","clip_2",_SONDE_SQ_C,_SONDE_SQ_C,"#FF0000")]])
            raw=_sonde_frame(v,1.0); c,k=_sonde_centre(raw),_sonde_corner(raw); bord=_sonde_box(raw,35,110,10)
            print(f"T5 t=1.0 _sonde_centre={c} bord={bord} coin={k}")
            assert c[0]>200 and c[1]<80,c
            assert bord[0]>200 and bord[1]<80,bord  # hors masque add feather/expansion
            _sonde_dip_pure(_sonde_frame(v,2.0),"T5 t=2.0"); print("T5 OK masque add feather+expansion (forme non decoupee) x dip")

    def test_sonde_t6(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # T6 expansion negative subtract -100 + grande forme
            carrier=_sonde_mask_carrier("fx_1m","clip_1",[
              _sonde_mframe(0,"subtract",500,500,300,feather=0,expansion=-100),
              _sonde_mframe(2*_SONDE_TICKS,"subtract",500,500,300,feather=0,expansion=-100)])
            v=_sonde_render(root,"t6expneg",["white","white"],[
              [carrier,_sonde_shape("fx_1","clip_1",_SONDE_SQ_BIG,_SONDE_SQ_BIG,"#FF0000")],
              [_sonde_shape("fx_2","clip_2",_SONDE_SQ_C,_SONDE_SQ_C,"#FF0000")]])
            raw=_sonde_frame(v,1.0); c,k=_sonde_centre(raw),_sonde_corner(raw)
            print(f"T6 t=1.0 _sonde_centre={c} coin={k}")
            assert c[0]>200 and c[1]<80,c
            assert min(k)>200,k
            _sonde_dip_pure(_sonde_frame(v,2.0),"T6 t=2.0"); print("T6 OK masque subtract expansion=-100 (forme non decoupee) x dip")

    def test_sonde_t7(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # T7 feather anime 0->300 add + grande forme
            carrier=_sonde_mask_carrier("fx_1m","clip_1",[
              _sonde_mframe(0,"add",500,500,300,feather=0),
              _sonde_mframe(2*_SONDE_TICKS,"add",500,500,300,feather=300)])
            v=_sonde_render(root,"t7featheranime",["white","white"],[
              [carrier,_sonde_shape("fx_1","clip_1",_SONDE_SQ_BIG,_SONDE_SQ_BIG,"#FF0000")],
              [_sonde_shape("fx_2","clip_2",_SONDE_SQ_C,_SONDE_SQ_C,"#FF0000")]])
            for at in (0.2,1.6):
                raw=_sonde_frame(v,at); c,k=_sonde_centre(raw),_sonde_corner(raw); bord=_sonde_box(raw,35,110,10)
                print(f"T7 t={at} _sonde_centre={c} bord={bord} coin={k}")
                assert c[0]>200 and c[1]<80,c
                assert bord[0]>200 and bord[1]<80,bord
            _sonde_dip_pure(_sonde_frame(v,2.0),"T7 t=2.0"); print("T7 OK masque add feather anime 0->300 (forme non decoupee) x dip")
