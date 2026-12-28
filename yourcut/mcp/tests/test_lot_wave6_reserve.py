"""Lot wave6-reserve (2026-12-28, base 9076156) — levée de
réserve NOT_WIRED IDs 73, 344, 352, 353, 354, 355.

Chaque ID est prouvé par un appel MCP réel (McpServer.handle,
plan approuvé ou approbation renforcée locale) + mesure relue
(kind/format détectés par le contenu, pixels rendus tôt vs tard,
état du bundle relu). Aucun nouvel outil (169 inchangés), parité
inchangée 1189/1323, réserve 11 -> 5, borne extrême 1178 -> 1184.

- 73 détection automatique des fichiers : dépôt local confiné
  SANS kind déclaré, extensions trompeuses (MP4 nommé .txt,
  WAV nommé .png, PNG nommé .wav, GIF nommé .mp4) ; le kind et
  le format détectés par le contenu sont relus via l'appel MCP
  yourcut.asset_deposit_list, puis yourcut.asset_import +
  yourcut.asset_probe confirment kind/format/probe mesuré.
  Un faux .mp4 (texte) est refusé typé unsupported_type.
  Limite honnête : le dépôt reste le geste utilisateur local
  confiné (jamais un chemin arbitraire donné à l'IA) ; la
  détection elle-même est par le contenu (ffprobe), pas par
  l'extension.
- 344 images clés : keyframe_set pose/upsert (même at_ms
  remplacé, relu dans le bundle), 4 propriétés combinées
  (x/scale/rotation/opacity) rendues ensemble, refus typés dès
  la pose (intensity/gain_db non rendus, valeurs hors bornes).
- 352 position : x 0 -> 0,25 et y 0 -> 0,125, centroïde de la
  boîte blanche déplacé mesuré au pixel.
- 353 rotation : 0 -> 90 degrés, marqueur haut-centre ->
  droite-centre mesuré au pixel.
- 354 échelle : scale 0,5 -> 1,5, aire blanche multipliée
  mesurée au pixel.
- 355 opacité : 0,2 -> 1,0 sur fond noir, canal rouge du plein
  cadre orange mesuré croissant.

Limites honnêtes : harnais local, aucun test tablette/appareil
réel ; rendu local ffmpeg 160x160, pas le moteur Craft/tablette ;
production MCP Quantum mirror non déployée par ce lot.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.asset_import import AssetImportError, deposit
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
BOX = ("color=c=0x606060:s=160x160:r=10:d=2,"
       "drawbox=x=20:y=60:w=40:h=40:color=white:t=fill")
TOP = ("color=c=black:s=160x160:r=10:d=2,"
       "drawbox=x=70:y=10:w=20:h=20:color=white:t=fill")
ORANGE = "color=c=0xFF8000:s=160x160:r=10:d=2"


def _bundle(root, source):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip1.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", source,
         "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(src)], check=True, capture_output=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave6 Reserve",
        "revision": 1,
        "parent_revision_hash": "sha256:" + "0" * 64,
        "generator": "test-wave6-reserve",
        "settings": {"width": 160, "height": 160,
                     "fps": {"num": 10, "den": 1},
                     "color": {"working": "rec709",
                               "output": "rec709"},
                     "language": "fr",
                     "export_preset": "default"},
        "documents": [],
        "assets": [{"id": "asset_01", "kind": "video",
                    "name": "intro",
                    "sha256": hashlib.sha256(
                        src.read_bytes()).hexdigest(),
                    "paths": ["media/clip1.mp4"]}],
        "timelines": [{"id": "tl_01", "name": "Principale",
                       "sequence_id": "seq1", "clips": [
                           {"id": "clip_01", "track": "V1",
                            "asset": "asset_01", "start_ticks": 0,
                            "source_in_ticks": 0,
                            "duration_ticks": 2 * TICKS, "speed": 1,
                            "effects": [], "gain_db": 0}]}],
        "effects": [], "captions": [], "ai_generations": [],
        "extensions": {},
        "history": {"head": None,
                    "journal_path": "history/journal.jsonl",
                    "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


def _frames(path):
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path),
         "-vf", "format=rgb24", "-f", "rawvideo", "-"],
        check=True, capture_output=True)
    size = 160 * 160 * 3
    return [proc.stdout[i * size:(i + 1) * size]
            for i in range(len(proc.stdout) // size)]


def _pixel(frame, x, y):
    i = (y * 160 + x) * 3
    return frame[i], frame[i + 1], frame[i + 2]


def _bright(frame, seuil=200):
    xs = ys = count = 0
    for y in range(160):
        for x in range(160):
            r, g, b = _pixel(frame, x, y)
            if r > seuil and g > seuil and b > seuil:
                xs += x
                ys += y
                count += 1
    if not count:
        return -1, -1, 0
    return xs / count, ys / count, count


class _Mcp:
    def __init__(self, root, project_id="yc_demo"):
        self.root = Path(root)
        self.project_id = project_id
        self.srv = McpServer(root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize", "params": {
                             "protocolVersion": "2025-06-18"}})
        self.mid = 0
        self.n = 0

    def call(self, name, args):
        self.mid += 1
        r = self.srv.handle({"jsonrpc": "2.0", "id": self.mid,
                             "method": "tools/call", "params": {
                                 "name": name, "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def revision(self):
        payload, err = self.call(
            "yourcut.project_get",
            {"project_id": self.project_id})
        assert not err, payload
        return payload["revision"]

    def approved(self, name, args, project=True):
        self.n += 1
        args = {"idempotency_key": f"w6reserve-{self.n}", **args}
        if project:
            args = {"project_id": self.project_id,
                    "expected_revision": self.revision(), **args}
        payload, err = self.call(name, args)
        assert err, payload
        assert payload["error"]["code"] == "approval_required", \
            payload
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(req)[
            "action_hash"])
        payload, err = self.call(
            name, {**args, "approval_request_id": req})
        assert not err, payload
        return payload

    def plan_apply(self, ops, tool, tool_args):
        self.n += 1
        revision = self.revision()
        preview, err = self.call("yourcut.plan_preview", {
            "project_id": self.project_id,
            "expected_revision": revision,
            "operations": ops,
            "summary_fr": f"Wave6 reserve {tool}"})
        assert not err, preview
        self.srv.approve_plan(preview["plan_id"],
                              expected_hash=preview["plan_hash"])
        done, err = self.call(tool, {
            "project_id": self.project_id, **tool_args,
            "plan_id": preview["plan_id"],
            "plan_hash": preview["plan_hash"],
            "expected_revision": revision,
            "idempotency_key": f"w6reserve-plan-{self.n}"})
        assert not err, done
        return done

    def effect(self, kind, params, intensity=0.5):
        self.plan_apply(
            [{"op": "effect.add", "params": {
                "effect_id": "fx_1", "clip_id": "clip_01",
                "effect_kind": kind, "intensity": intensity,
                **params}}],
            "yourcut.effect_add",
            {"effect_id": "fx_1", "clip_id": "clip_01",
             "effect_kind": kind, "intensity": intensity, **params})

    def keyframe(self, prop, at_ms, value,
                 interpolation="linear"):
        self.plan_apply(
            [{"op": "keyframe.set", "params": {
                "effect_id": "fx_1", "clip_id": "clip_01",
                "property": prop, "at_ms": at_ms, "value": value,
                "interpolation": interpolation}}],
            "yourcut.keyframe_set",
            {"effect_id": "fx_1", "clip_id": "clip_01",
             "property": prop, "at_ms": at_ms, "value": value,
             "interpolation": interpolation})

    def render(self, bundle):
        started = self.approved("yourcut.render_create", {
            "preset_id": "yourcut-apercu-rapide",
            "width": 160, "height": 160, "fps_num": 10, "fps_den": 1,
            "include_before_after": False})
        deadline = time.time() + 120
        while time.time() < deadline:
            payload, err = self.call(
                "yourcut.job_status",
                {"job_id": started["job_id"]})
            assert not err, payload
            if payload["status"] in ("succeeded", "failed",
                                     "cancelled"):
                break
            time.sleep(0.05)
        assert payload["status"] == "succeeded", payload
        result = payload["result"]
        return bundle / "exports" / (
            result["artifact"]["render_id"] + ".mp4")

    def close(self):
        self.srv.close()


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave6ReserveTest(unittest.TestCase):
    def _render_case(self, source, kind, params, keyframes,
                     intensity=0.5):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root, source)
            mcp = _Mcp(root)
            try:
                mcp.effect(kind, params, intensity=intensity)
                for prop, at_ms, value, interp in keyframes:
                    mcp.keyframe(prop, at_ms, value, interp)
                doc = json.loads(
                    (bundle / "yourcut.json").read_text(
                        encoding="utf-8"))
                return _frames(mcp.render(bundle)), doc
            finally:
                mcp.close()

    def test_73_detection_automatique_par_contenu(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            root.mkdir()
            mcp = _Mcp(root, project_id=None)
            try:
                created = mcp.approved(
                    "yourcut.project_create",
                    {"name": "Wave6 Reserve 73",
                     "expected_revision": 0}, project=False)
                mcp.project_id = created["project_id"]
                src = Path(tmp) / "src"
                src.mkdir()

                def ff(args):
                    subprocess.run(
                        ["ffmpeg", "-v", "error", "-y", *args],
                        check=True, capture_output=True)

                ff(["-f", "lavfi", "-i",
                    "testsrc=size=160x90:rate=10:duration=1",
                    "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=1",
                    "-shortest", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(src / "reel.mp4")])
                shutil.copy(src / "reel.mp4", src / "notes.txt")
                ff(["-f", "lavfi", "-i",
                    "sine=frequency=880:duration=1",
                    "-c:a", "pcm_s16le", str(src / "reel.wav")])
                shutil.copy(src / "reel.wav", src / "photo.png")
                ff(["-f", "lavfi", "-i",
                    "color=c=red:s=80x60:d=0.1", "-frames:v", "1",
                    str(src / "reel.png")])
                shutil.copy(src / "reel.png", src / "chanson.wav")
                ff(["-f", "lavfi", "-i",
                    "testsrc=size=80x60:rate=10:duration=1",
                    str(src / "reel.gif")])
                shutil.copy(src / "reel.gif", src / "film.mp4")
                (src / "faux.mp4").write_text(
                    "ceci n'est pas une video", encoding="utf-8")

                attendu = {
                    "notes.txt": ("video", "mp4"),
                    "photo.png": ("audio", "wav"),
                    "chanson.wav": ("image", "png"),
                    "film.mp4": ("image", "gif"),
                }
                # Dépôt SANS kind : détection par le contenu seul.
                for name in attendu:
                    dep = deposit(root, mcp.project_id, src / name)
                    self.assertEqual(
                        (dep["kind"], dep["format"]),
                        attendu[name], name)
                    self.assertEqual(
                        dep["probe"]["probe_status"], "measured",
                        dep)
                # Faux contenu : refus typé, jamais deviné.
                with self.assertRaises(AssetImportError) as ctx:
                    deposit(root, mcp.project_id, src / "faux.mp4")
                self.assertEqual(ctx.exception.code,
                                 "unsupported_type")

                # Relu par appel MCP réel : kind/format détectés
                # malgré les extensions trompeuses.
                liste, err = mcp.call(
                    "yourcut.asset_deposit_list",
                    {"project_id": mcp.project_id})
                self.assertFalse(err, liste)
                par_nom = {a["display_name"]: a
                           for a in liste["assets"]}
                self.assertEqual(set(par_nom), set(attendu), liste)
                for name, (kind, fmt) in attendu.items():
                    self.assertEqual(par_nom[name]["kind"], kind,
                                     name)
                    self.assertEqual(par_nom[name]["format"], fmt,
                                     name)

                # Import MCP approuvé du MP4 nommé .txt, puis
                # probe MCP relu : kind/format/probe mesuré.
                video = par_nom["notes.txt"]
                res = mcp.approved("yourcut.asset_import", {
                    "asset_id": video["asset_id"],
                    "kind": video["kind"],
                    "sha256": video["sha256"]})
                self.assertEqual(
                    (res["kind"], res["format"]), ("video", "mp4"),
                    res)
                probe, err = mcp.call("yourcut.asset_probe", {
                    "project_id": mcp.project_id,
                    "asset_id": res["asset_id"]})
                self.assertFalse(err, probe)
                self.assertEqual(probe["kind"], "video", probe)
                self.assertEqual(probe["probe"]["format"], "mp4",
                                 probe)
                self.assertEqual(probe["probe"]["width"], 160,
                                 probe)
                self.assertTrue(probe["hash_verified"], probe)
            finally:
                mcp.close()

    def test_344_images_cles_upsert_combinees_refus(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root, BOX)
            mcp = _Mcp(root)
            try:
                mcp.effect("scale_position", {"scale_factor": 1.0})
                # Upsert : même propriété + at_ms remplacé.
                mcp.keyframe("opacity", 0, 0.5)
                mcp.keyframe("opacity", 0, 0.4)
                doc = json.loads(
                    (bundle / "yourcut.json").read_text(
                        encoding="utf-8"))
                frames_op = doc["effects"][0]["params"][
                    "opacity"]["keyframes"]
                self.assertEqual(len(frames_op), 1, frames_op)
                self.assertEqual(frames_op[0]["value_milli"], 400,
                                 frames_op)
                # Refus typés dès la pose (plan_preview MCP).
                for prop, value in (("intensity", 0.5),
                                    ("gain_db", -3),
                                    ("opacity", 1.5),
                                    ("scale", 0),
                                    ("x", 3),
                                    ("rotation", 400)):
                    payload, err = mcp.call(
                        "yourcut.plan_preview", {
                            "project_id": "yc_demo",
                            "expected_revision": mcp.revision(),
                            "operations": [{
                                "op": "keyframe.set", "params": {
                                    "effect_id": "fx_1",
                                    "clip_id": "clip_01",
                                    "property": prop, "at_ms": 0,
                                    "value": value,
                                    "interpolation": "linear"}}],
                            "summary_fr": "refus reserve"})
                    self.assertTrue(err, (prop, payload))
                    self.assertEqual(
                        payload["error"]["code"],
                        "operation_validation_failed", payload)
                # 4 propriétés combinées rendues ensemble.
                mcp.keyframe("opacity", 2000, 1.0)
                mcp.keyframe("x", 0, 0)
                mcp.keyframe("x", 2000, 0.2)
                mcp.keyframe("scale", 0, 0.6, "ease_in_out")
                mcp.keyframe("scale", 2000, 1.2)
                mcp.keyframe("rotation", 0, 0)
                mcp.keyframe("rotation", 2000, 45)
                frames = _frames(mcp.render(bundle))
                early = _bright(frames[1], seuil=80)
                late = _bright(frames[-2])
                self.assertGreater(late[2], early[2], (early, late))
                self.assertGreater(
                    _pixel(frames[-2], 80, 80)[0], 180)
            finally:
                mcp.close()

    def test_352_animation_position(self):
        frames, doc = self._render_case(
            BOX, "scale_position", {"scale_factor": 1.0},
            [("x", 0, 0, "linear"), ("x", 2000, 0.25, "linear"),
             ("y", 0, 0, "linear"), ("y", 2000, 0.125, "linear")])
        ex, ey, ecount = _bright(frames[1])
        lx, ly, lcount = _bright(frames[-2])
        self.assertGreater(ecount, 1000, (ex, ey, ecount))
        self.assertGreater(lx, ex + 25, (ex, lx))
        self.assertGreater(ly, ey + 10, (ey, ly))
        params = doc["effects"][0]["params"]
        self.assertEqual(
            [k["value_milli"] for k in params["x"]["keyframes"]],
            [0, 250])
        self.assertEqual(
            [k["value_milli"] for k in params["y"]["keyframes"]],
            [0, 125])

    def test_353_animation_rotation(self):
        frames, _doc = self._render_case(
            TOP, "rotation", {},
            [("rotation", 0, 0, "linear"),
             ("rotation", 2000, 90, "linear")])
        self.assertGreater(_pixel(frames[0], 80, 20)[0], 200)
        self.assertLess(_pixel(frames[0], 140, 80)[0], 64)
        self.assertGreater(_pixel(frames[-1], 140, 80)[0], 200)
        self.assertLess(_pixel(frames[-1], 80, 20)[0], 64)
        ex, ey, _c = _bright(frames[0])
        lx, ly, _c = _bright(frames[-1])
        self.assertGreater(lx, ex + 40, (ex, lx))
        self.assertGreater(ly, ey + 40, (ey, ly))

    def test_354_animation_echelle(self):
        frames, _doc = self._render_case(
            BOX, "scale_position", {"scale_factor": 1.0},
            [("scale", 0, 0.5, "linear"),
             ("scale", 2000, 1.5, "linear")])
        early = _bright(frames[1])[2]
        middle = _bright(frames[10])[2]
        late = _bright(frames[-2])[2]
        self.assertGreater(middle, early * 2, (early, middle))
        self.assertGreater(late, middle * 1.4, (middle, late))

    def test_355_animation_opacite(self):
        frames, _doc = self._render_case(
            ORANGE, "zoom", {},
            [("opacity", 0, 0.2, "linear"),
             ("opacity", 2000, 1.0, "linear")], intensity=0)
        early = _pixel(frames[0], 80, 80)
        middle = _pixel(frames[10], 80, 80)
        late = _pixel(frames[-1], 80, 80)
        self.assertLess(early[0], 90, early)
        self.assertTrue(110 <= middle[0] <= 190, middle)
        self.assertGreater(late[0], 210, late)
        self.assertLess(early[0], middle[0])
        self.assertLess(middle[0], late[0])

    def test_outils_169_inchanges(self):
        with tempfile.TemporaryDirectory() as root:
            mcp = _Mcp(root)
            try:
                r = mcp.srv.handle({
                    "jsonrpc": "2.0", "id": 99,
                    "method": "tools/list", "params": {}})
                tools = r["result"]["tools"]
                self.assertEqual(len(tools), 169)
                names = {t["name"] for t in tools}
                for name in ("yourcut.asset_deposit_list",
                             "yourcut.asset_import",
                             "yourcut.asset_probe",
                             "yourcut.effect_add",
                             "yourcut.keyframe_set",
                             "yourcut.render_create"):
                    self.assertIn(name, names)
                kf = next(t for t in tools
                          if t["name"] == "yourcut.keyframe_set")
                props = kf["inputSchema"]["properties"][
                    "property"]["enum"]
                for prop in ("x", "y", "rotation", "scale",
                             "opacity"):
                    self.assertIn(prop, props)
            finally:
                mcp.close()


if __name__ == "__main__":
    unittest.main()
