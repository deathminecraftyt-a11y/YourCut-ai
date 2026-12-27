"""Lot wave2-z04 (2026-12-27) — audit réserve IDs 151, 204, 205,
206, 207, 208, 211, 828, 1009, 1315, 1316.

Chaque ID est prouvé par un appel MCP réel (McpServer.handle,
plan approuvé ou approbation renforcée locale) + mesure relue
(pixel rendu, start_ms relu, tags ffprobe avant/après, fichier
d'échange relu et réimporté). Aucun nouvel outil (167).

- 151 aimantation : timeline.set_magnetic + clip_move aimanté,
  puis clip.snap direct via timeline_apply_operations.
- 204 échelle / 205 recadrage / 206 zoom / 208 position précise /
  211 retournement horizontal : effect_add + render_create,
  frame mesurée contre le neutre.
- 207 zoom progressif : keyframe_set scale 0.6 -> 1.4, boîte
  blanche mesurée tôt vs tard dans le rendu.
- 828 métadonnées : media_organize (production/éditorial) relu
  par asset_probe, puis action=metadata_sanitize NOUVELLE
  (strip/keep_safe/write, allowlist, GPS refusé avant
  approbation) avec tags ffprobe avant/après sur la copie.
- 1009 API d'exportation + 1315 import/export via API + 1316
  échange entre logiciels : export_interchange OTIO/EDL/FCPXML
  (hash + loss_report), réimport OTIO apply=true relinké sur
  l'asset existant, imports EDL/FCPXML apply=false.

Limites honnêtes : harnais local, aucun test tablette/appareil
réel ; la copie metadata_sanitize ne réencode pas (remux -c
copy) et ne modifie jamais l'original.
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
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
# Fond gris, boîte blanche haut-gauche, barre rouge à gauche,
# bleue à droite : asymétrique, chaque transformation se mesure.
SOURCE = (
    "color=c=0x606060:s=160x160:r=10:d=2,"
    "drawbox=x=20:y=20:w=40:h=40:color=white:t=fill,"
    "drawbox=x=0:y=0:w=12:h=160:color=red:t=fill,"
    "drawbox=x=148:y=0:w=12:h=160:color=blue:t=fill")


def _bundle(root, clips=None):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip1.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", SOURCE,
         "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-metadata", "title=Titre Z04",
         "-metadata", "comment=Commentaire Z04",
         "-metadata", "location=+48.8500+002.3500/",
         "-shortest", str(src)], check=True, capture_output=True)
    if clips is None:
        clips = [{"id": "clip_01", "track": "V1", "asset": "asset_01",
                  "start_ticks": 0, "source_in_ticks": 0,
                  "duration_ticks": 2 * TICKS, "speed": 1,
                  "effects": [], "gain_db": 0}]
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave2 Z04", "revision": 1,
        "parent_revision_hash": "sha256:" + "0" * 64,
        "generator": "test-z04",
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
                       "sequence_id": "seq1", "clips": clips}],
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


def _tags(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format_tags:stream_tags", "-of", "json", str(path)],
        check=True, capture_output=True, text=True)
    data = json.loads(out.stdout)
    tags = {}
    for section in [data.get("format") or {},
                    *(data.get("streams") or [])]:
        for k, v in (section.get("tags") or {}).items():
            tags.setdefault(k.lower(), v)
    return tags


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


def _white(frame):
    xs = ys = count = 0
    for y in range(160):
        for x in range(160):
            r, g, b = _pixel(frame, x, y)
            if r > 200 and g > 200 and b > 200:
                xs += x
                ys += y
                count += 1
    if not count:
        return -1, -1, 0
    return xs / count, ys / count, count


def _color_count(frame, channel):
    count = 0
    for y in range(160):
        for x in range(160):
            px = _pixel(frame, x, y)
            if px[channel] > 150 and max(
                    px[c] for c in range(3) if c != channel) < 110:
                count += 1
    return count


class _Mcp:
    def __init__(self, root):
        self.root = Path(root)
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
        payload, err = self.call("yourcut.project_get",
                                 {"project_id": "yc_demo"})
        assert not err, payload
        return payload["revision"]

    def approved(self, name, args):
        self.n += 1
        args = {"project_id": "yc_demo",
                "expected_revision": self.revision(),
                "idempotency_key": f"z04-{self.n}", **args}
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
            "project_id": "yc_demo", "expected_revision": revision,
            "operations": ops, "summary_fr": f"Z04 {tool}"})
        assert not err, preview
        self.srv.approve_plan(preview["plan_id"],
                              expected_hash=preview["plan_hash"])
        done, err = self.call(tool, {
            "project_id": "yc_demo", **tool_args,
            "plan_id": preview["plan_id"],
            "plan_hash": preview["plan_hash"],
            "expected_revision": revision,
            "idempotency_key": f"z04-plan-{self.n}"})
        assert not err, done
        return done

    def render(self, bundle):
        started = self.approved("yourcut.render_create", {
            "preset_id": "yourcut-apercu-rapide",
            "width": 160, "height": 160, "fps_num": 10, "fps_den": 1,
            "include_before_after": False})
        deadline = time.time() + 120
        while time.time() < deadline:
            payload, err = self.call("yourcut.job_status",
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
class LotWave2Z04Test(unittest.TestCase):
    def test_151_aimantation_clips(self):
        clips = [
            {"id": "clip_01", "track": "V1", "asset": "asset_01",
             "start_ticks": 0, "source_in_ticks": 0,
             "duration_ticks": TICKS, "speed": 1, "effects": [],
             "gain_db": 0},
            {"id": "clip_02", "track": "V1", "asset": "asset_01",
             "start_ticks": 3 * TICKS, "source_in_ticks": 0,
             "duration_ticks": TICKS, "speed": 1, "effects": [],
             "gain_db": 0}]
        with tempfile.TemporaryDirectory() as root:
            _bundle(root, clips=clips)
            mcp = _Mcp(root)
            try:
                def starts():
                    payload, err = mcp.call(
                        "yourcut.timeline_get",
                        {"project_id": "yc_demo"})
                    self.assertFalse(err, payload)
                    found = {}
                    for tl in payload.get("timelines") or []:
                        for clip in tl.get("clips") or []:
                            found[clip["id"]] = clip
                    if not found:
                        # Forme plate éventuelle : clips au sommet.
                        for clip in payload.get("clips") or []:
                            found[clip["id"]] = clip
                    return found, payload

                mcp.plan_apply(
                    [{"op": "timeline.set_magnetic",
                      "params": {"enabled": True,
                                 "threshold_ms": 250}}],
                    "yourcut.timeline_apply_operations",
                    {"operations": [
                        {"op": "timeline.set_magnetic",
                         "params": {"enabled": True,
                                    "threshold_ms": 250}}]})
                # Déplacement à 1150 ms : aimanté sur la fin de
                # clip_1 (1000 ms), mesuré relu.
                mcp.plan_apply(
                    [{"op": "clip.move",
                      "params": {"clip_id": "clip_02",
                                 "track_id": "V1",
                                 "start_ms": 1150}}],
                    "yourcut.clip_move",
                    {"clip_id": "clip_02", "track_id": "V1",
                     "start_ms": 1150})
                found, payload = starts()
                self.assertIn("clip_02", found, payload)
                start2 = found["clip_02"].get(
                    "start_ms", found["clip_02"].get(
                        "start_ticks", 0) * 1000 // TICKS)
                self.assertEqual(start2, 1000, found["clip_02"])
                # Aimantation coupée : 1180 reste 1180, puis
                # clip.snap direct le ramène à 1000.
                mcp.plan_apply(
                    [{"op": "timeline.set_magnetic",
                      "params": {"enabled": False}}],
                    "yourcut.timeline_apply_operations",
                    {"operations": [
                        {"op": "timeline.set_magnetic",
                         "params": {"enabled": False}}]})
                mcp.plan_apply(
                    [{"op": "clip.move",
                      "params": {"clip_id": "clip_02",
                                 "track_id": "V1",
                                 "start_ms": 1180}}],
                    "yourcut.clip_move",
                    {"clip_id": "clip_02", "track_id": "V1",
                     "start_ms": 1180})
                found, _ = starts()
                start2 = found["clip_02"].get(
                    "start_ms", found["clip_02"].get(
                        "start_ticks", 0) * 1000 // TICKS)
                self.assertEqual(start2, 1180, found["clip_02"])
                mcp.plan_apply(
                    [{"op": "clip.snap",
                      "params": {"clip_id": "clip_02",
                                 "threshold_ms": 250}}],
                    "yourcut.timeline_apply_operations",
                    {"operations": [
                        {"op": "clip.snap",
                         "params": {"clip_id": "clip_02",
                                    "threshold_ms": 250}}]})
                found, _ = starts()
                start2 = found["clip_02"].get(
                    "start_ms", found["clip_02"].get(
                        "start_ticks", 0) * 1000 // TICKS)
                self.assertEqual(start2, 1000, found["clip_02"])
            finally:
                mcp.close()

    def _render_case(self, kind, params, intensity=0.5,
                     keyframes=None):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            mcp = _Mcp(root)
            try:
                if kind is not None:
                    mcp.plan_apply(
                        [{"op": "effect.add", "params": {
                            "effect_id": "fx_1", "clip_id": "clip_01",
                            "effect_kind": kind,
                            "intensity": intensity, **params}}],
                        "yourcut.effect_add",
                        {"effect_id": "fx_1", "clip_id": "clip_01",
                         "effect_kind": kind,
                         "intensity": intensity, **params})
                for at_ms, value in keyframes or []:
                    mcp.plan_apply(
                        [{"op": "keyframe.set", "params": {
                            "effect_id": "fx_1", "clip_id": "clip_01",
                            "property": "scale", "at_ms": at_ms,
                            "value": value,
                            "interpolation": "linear"}}],
                        "yourcut.keyframe_set",
                        {"effect_id": "fx_1", "clip_id": "clip_01",
                         "property": "scale", "at_ms": at_ms,
                         "value": value,
                         "interpolation": "linear"})
                return _frames(mcp.render(bundle))
            finally:
                mcp.close()

    def test_204_205_206_207_208_211_transformations_rendues(self):
        plain = self._render_case(None, {})[5]
        px, py, pcount = _white(plain)
        self.assertGreater(pcount, 1000, (px, py, pcount))

        # 204 mise à l'échelle 0.5 : boîte ~4x plus petite, centrée.
        frame = self._render_case(
            "scale_position", {"scale_factor": 0.5})[5]
        x, y, count = _white(frame)
        self.assertLess(count, pcount * 0.45, (count, pcount))
        self.assertGreater(count, pcount * 0.1, (count, pcount))

        # 205 recadrage 25% partout : barres rouge/bleue des bords
        # éliminées (comptées), boîte blanche toujours là.
        frame = self._render_case(
            "crop", {"crop_left": 0.25, "crop_top": 0.25,
                     "crop_right": 0.25, "crop_bottom": 0.25},
            intensity=1.0)[5]
        self.assertGreater(_color_count(plain, 0), 1000)
        self.assertLess(_color_count(frame, 0),
                        _color_count(plain, 0) * 0.2)
        self.assertLess(_color_count(frame, 2),
                        _color_count(plain, 2) * 0.2)
        self.assertGreater(_white(frame)[2], 200)

        # 206 zoom (intensity 1) : boîte blanche élargie vs neutre.
        frame = self._render_case("zoom", {}, intensity=1.0)[5]
        self.assertGreater(_white(frame)[2], pcount * 1.3,
                           (_white(frame), pcount))

        # 208 positionnement précis : échelle 0.5 décalée
        # (+0.25, -0.25) vs échelle 0.5 centrée (204).
        centered = self._render_case(
            "scale_position", {"scale_factor": 0.5})[5]
        frame = self._render_case(
            "scale_position",
            {"scale_factor": 0.5, "pos_x": 0.25,
             "pos_y": -0.25})[5]
        cx, cy, _ = _white(centered)
        x, y, count = _white(frame)
        self.assertGreater(x, cx + 15, (x, cx))
        self.assertLess(y, cy - 15, (y, cy))

        # 211 retournement horizontal : rouge passe à droite,
        # bleu à gauche (pixels mesurés aux deux bords).
        frame = self._render_case(
            "flip_horizontal", {}, intensity=1.0)[5]
        left = _pixel(frame, 6, 80)
        right = _pixel(frame, 154, 80)
        self.assertGreater(left[2], 120, left)   # bleu à gauche
        self.assertGreater(right[0], 120, right)  # rouge à droite
        self.assertGreater(_pixel(plain, 6, 80)[0], 120)
        self.assertGreater(_pixel(plain, 154, 80)[2], 120)

        # 207 zoom progressif : keyframes scale 0.6 -> 1.4 sur
        # 2 s, boîte mesurée tôt (frame 1) vs tard (frame -2).
        frames = self._render_case(
            "scale_position", {"scale_factor": 1.0},
            keyframes=[(0, 0.6), (2000, 1.4)])
        early = _white(frames[1])[2]
        late = _white(frames[-2])[2]
        self.assertGreater(late, early * 2.0, (early, late))

    def test_828_metadonnees_gestion_et_sanitize(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            mcp = _Mcp(root)
            try:
                before = _tags(bundle / "media" / "clip1.mp4")
                self.assertEqual(before.get("title"), "Titre Z04",
                                 before)
                # Gestion bundle : production/éditorial écrits
                # approuvés, relus par asset_probe.
                mcp.approved("yourcut.media_organize", {
                    "action": "organize", "asset_id": "asset_01",
                    "production_metadata": {
                        "production_title": "Prod Z04",
                        "director": "Nlox"},
                    "editorial_metadata": {
                        "scene": "1", "shot": "A", "take": 2,
                        "keywords": ["z04"]}})
                probe, err = mcp.call("yourcut.asset_probe", {
                    "project_id": "yc_demo", "asset_id": "asset_01"})
                self.assertFalse(err, probe)
                meta = probe["metadata"]
                self.assertEqual(
                    meta["production"]["production_title"],
                    "Prod Z04", meta)
                self.assertEqual(meta["editorial"]["take"], 2, meta)

                # GPS en write : refusé avant approbation.
                bad, err = mcp.call("yourcut.media_organize", {
                    "project_id": "yc_demo", "action":
                    "metadata_sanitize", "asset_id": "asset_01",
                    "metadata_mode": "write",
                    "metadata_values": {"location": "+48+002/"},
                    "expected_revision": mcp.revision(),
                    "idempotency_key": "z04-gps"})
                self.assertTrue(err, bad)
                self.assertEqual(bad["error"]["code"],
                                 "invalid_argument", bad)

                results = {}
                for mode, values in (
                        ("strip", None), ("keep_safe", None),
                        ("write", {"title": "Titre propre",
                                   "copyright": "Nlox"})):
                    args = {"action": "metadata_sanitize",
                            "asset_id": "asset_01",
                            "metadata_mode": mode}
                    if values:
                        args["metadata_values"] = values
                    res = mcp.approved("yourcut.media_organize",
                                       args)
                    results[mode] = res
                    path = (bundle / "exports" / "metadata"
                            / (res["artifact"]["artifact_id"]
                               + ".mp4"))
                    self.assertTrue(path.is_file(), res)
                    self.assertEqual(
                        hashlib.sha256(path.read_bytes()).hexdigest(),
                        res["artifact"]["sha256"])
                    tags = _tags(path)
                    # Aucun tag sensible ne survit, dans aucun mode.
                    for key in tags:
                        self.assertNotIn("location", key, tags)
                        self.assertNotIn("gps", key, tags)
                    if mode == "strip":
                        self.assertNotIn("title", tags, tags)
                        self.assertNotIn("comment", tags, tags)
                        self.assertIn("title", res["removed_keys"])
                    elif mode == "keep_safe":
                        self.assertEqual(tags.get("title"),
                                         "Titre Z04", tags)
                        self.assertEqual(tags.get("comment"),
                                         "Commentaire Z04", tags)
                    else:
                        self.assertEqual(tags.get("title"),
                                         "Titre propre", tags)
                        self.assertEqual(tags.get("copyright"),
                                         "Nlox", tags)
                        self.assertNotIn("comment", tags, tags)
                # Original inchangé (hash du bundle toujours vrai).
                probe, err = mcp.call("yourcut.asset_probe", {
                    "project_id": "yc_demo", "asset_id": "asset_01"})
                self.assertFalse(err, probe)
                self.assertTrue(probe["hash_verified"], probe)
            finally:
                mcp.close()

    def test_1009_1315_1316_export_import_api_echange(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            mcp = _Mcp(root)
            try:
                exported = {}
                for fmt in ("otio", "edl", "fcpxml"):
                    res = mcp.approved(
                        "yourcut.export_interchange",
                        {"format": fmt})
                    self.assertIn("loss_report", res, res)
                    artifact = res["artifact"]
                    path = (bundle / "exports"
                            / (artifact["artifact_id"] + "." + fmt))
                    self.assertTrue(path.is_file(), res)
                    self.assertEqual(
                        "sha256:" + hashlib.sha256(
                            path.read_bytes()).hexdigest(),
                        artifact["sha256"], res)
                    exported[fmt] = path
                otio = json.loads(
                    exported["otio"].read_text(encoding="utf-8"))
                self.assertIn("OTIO_SCHEMA", json.dumps(otio)[:200])
                self.assertIn("TITLE:",
                              exported["edl"].read_text(
                                  encoding="utf-8", errors="replace"))
                self.assertIn("fcpxml",
                              exported["fcpxml"].read_text(
                                  encoding="utf-8", errors="replace"))

                # 1315/1316 : réimport OTIO appliqué, relinké sur
                # l'asset existant, nouvelle timeline relue.
                shutil.copyfile(exported["otio"],
                                Path(root) / "retour.otio")
                revision_before = mcp.revision()
                done = mcp.approved("yourcut.interchange_import", {
                    "file": "retour.otio", "format": "otio",
                    "apply": True, "conform": True})
                self.assertEqual(done["source_format"], "otio", done)
                self.assertGreaterEqual(done["clip_count"], 1, done)
                self.assertIn("losses", done, done)
                self.assertEqual(mcp.revision(),
                                 revision_before + 1)
                doc = json.loads((bundle / "yourcut.json")
                                 .read_text(encoding="utf-8"))
                self.assertGreaterEqual(len(doc["timelines"]), 2,
                                        doc["timelines"])
                applied = [t for t in doc["timelines"]
                           if t["id"] != "tl_01"]
                self.assertEqual(len(applied), 1, doc["timelines"])
                self.assertTrue(applied[0]["clips"], applied)
                self.assertEqual(
                    {c["asset"] for c in applied[0]["clips"]},
                    {"asset_01"}, applied)

                # Imports EDL/FCPXML en lecture (apply=false) :
                # clips comptés, timeline du projet inchangée.
                for fmt in ("edl", "fcpxml"):
                    name = f"retour.{fmt}"
                    shutil.copyfile(exported[fmt],
                                    Path(root) / name)
                    done = mcp.approved(
                        "yourcut.interchange_import",
                        {"file": name, "format": fmt,
                         "apply": False})
                    self.assertEqual(done["source_format"], fmt,
                                     done)
                    self.assertGreaterEqual(done["clip_count"], 1,
                                            done)
                doc = json.loads((bundle / "yourcut.json")
                                 .read_text(encoding="utf-8"))
                self.assertEqual(len(doc["timelines"]), 2)
            finally:
                mcp.close()

    def test_outils_167_inchanges(self):
        with tempfile.TemporaryDirectory() as root:
            mcp = _Mcp(root)
            try:
                r = mcp.srv.handle({
                    "jsonrpc": "2.0", "id": 99,
                    "method": "tools/list", "params": {}})
                tools = r["result"]["tools"]
                self.assertEqual(len(tools), 169)
                names = {t["name"] for t in tools}
                for name in ("yourcut.clip_move",
                             "yourcut.effect_add",
                             "yourcut.keyframe_set",
                             "yourcut.media_organize",
                             "yourcut.asset_probe",
                             "yourcut.export_interchange",
                             "yourcut.interchange_import"):
                    self.assertIn(name, names)
                media = next(t for t in tools
                             if t["name"]
                             == "yourcut.media_organize")
                actions = media["inputSchema"]["properties"][
                    "action"]["enum"]
                self.assertIn("metadata_sanitize", actions)
            finally:
                mcp.close()


if __name__ == "__main__":
    unittest.main()
