"""Tests lot import : asset_import confiné branché (2026-12-21).

Dépôt utilisateur via la CLI locale (registre core, sniff par
contenu) puis enregistrement MCP en approbation renforcée signée.
Refus honnêtes avant toute demande : non déposé, kind/hash
divergents, exécutable déguisé. (Lot 29 id 61 : kind=police
branché pour les vraies polices, voir test_lot_wave29.)
"""

import base64
import contextlib
import hashlib
import io
import json
import os
import pathlib
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest import mock

from yourcut.cli.main import main as cli_main
from yourcut.mcp import asset_import as asset_import_mod
from yourcut.mcp.asset_import import (
    AssetImportError, deposit, list_deposited, validate_import)
from yourcut.mcp.server import McpServer

# PNG 1×1 réellement décodable (l'ancienne fixture avait un IDAT
# corrompu — CRC/zlib faux — que le gate L14 refuse à juste titre).
PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR4nGNg"
    "AAIAAAUAAXpeqz8AAAAASUVORK5CYII=")


def make_bundle(root):
    bundle = pathlib.Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo import", "revision": 3,
        "settings": {"width": 1080, "height": 1920},
        "documents": [], "assets": [], "timelines": [], "effects": [],
        "captions": [], "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


class AssetImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "root"
        self.bundle = make_bundle(self.root)
        self.source = pathlib.Path(self.tmp.name) / "photo.png"
        self.source.write_bytes(PNG_1PX)
        key_file = pathlib.Path(self.tmp.name) / "device" / "device.key"
        env = mock.patch.dict(
            os.environ,
            {"YOURCUT_APPROVAL_KEY_FILE": str(key_file)})
        env.start()
        self.addCleanup(env.stop)
        self.server = McpServer(self.root, ["quantum:yourcut:write"])
        self.addCleanup(self.server.close)
        self._mid = 0
        self.server.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "clientInfo": {"name": "test-import"}}})

    def call(self, name, args):
        self._mid += 1
        response = self.server.handle({
            "jsonrpc": "2.0", "id": self._mid, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        result = response["result"]
        return result["structuredContent"], result["isError"]

    def approved_import(self, args):
        from yourcut.mcp.agent_loop import ApprovalInbox
        before = (self.bundle / "yourcut.json").read_bytes()
        payload, is_error = self.call("yourcut.asset_import", args)
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        request_id = payload["error"]["approval_request_id"]
        # Rien enregistré avant approbation humaine.
        self.assertEqual(
            (self.bundle / "yourcut.json").read_bytes(), before)
        inbox = ApprovalInbox(self.root)
        inbox.approve(
            request_id,
            expected_hash=inbox.pending(request_id)["action_hash"])
        payload, is_error = self.call(
            "yourcut.asset_import",
            {**args, "approval_request_id": request_id})
        self.assertFalse(is_error, payload)
        return payload

    def base_args(self, deposited, key="import-1"):
        return {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": key,
                "asset_id": deposited["asset_id"],
                "kind": deposited["kind"],
                "sha256": deposited["sha256"]}

    # -- dépôt CLI / registre confiné ------------------------------------

    def test_deposit_cli_puis_list(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli_main(["--root", str(self.root), "--json",
                             "import", "deposit", str(self.source),
                             "--project-id", "yc_demo"])
        self.assertEqual(code, 0, out.getvalue())
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["asset_id"].startswith("asset_"))
        self.assertEqual(payload["kind"], "image")
        self.assertEqual(payload["format"], "png")
        self.assertEqual(
            payload["sha256"],
            hashlib.sha256(PNG_1PX).hexdigest())
        self.assertNotIn(str(self.source), out.getvalue())
        listed = list_deposited(self.root, "yc_demo")
        self.assertEqual([a["asset_id"] for a in listed],
                         [payload["asset_id"]])

    def test_deposit_refuse_executable_deguise(self):
        fake = pathlib.Path(self.tmp.name) / "piege.png"
        fake.write_bytes(b"MZ" + b"\x00" * 512)
        with self.assertRaises(AssetImportError):
            deposit(self.root, "yc_demo", fake)
        self.assertEqual(list_deposited(self.root, "yc_demo"), [])

    def test_deposit_lut_et_texte(self):
        cube = pathlib.Path(self.tmp.name) / "look.cube"
        cube.write_text(
            'TITLE "test"\nLUT_3D_SIZE 2\n'
            + "0 0 0\n" * 8, encoding="utf-8")
        payload = deposit(self.root, "yc_demo", cube)
        self.assertEqual((payload["kind"], payload["format"]),
                         ("lut", "cube"))
        srt = pathlib.Path(self.tmp.name) / "sous-titres.srt"
        srt.write_text(
            "1\n00:00:00,000 --> 00:00:01,000\nBonjour\n",
            encoding="utf-8")
        payload = deposit(self.root, "yc_demo", srt)
        self.assertEqual((payload["kind"], payload["format"]),
                         ("texte", "srt"))

    # -- refus avant demande d'approbation --------------------------------

    def test_non_depose_aucune_demande(self):
        payload, is_error = self.call("yourcut.asset_import", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "absent",
            "asset_id": "asset_" + "A" * 32, "kind": "image",
            "sha256": "0" * 64})
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"], "asset_not_found")
        self.assertFalse(
            (self.root / ".yourcut-mcp" / "pending").exists())

    def test_hash_et_kind_divergents_refuses(self):
        deposited = deposit(self.root, "yc_demo", self.source)
        for mutation, code in (
                ({"sha256": "0" * 64}, "asset_hash_mismatch"),
                ({"kind": "video"}, "asset_kind_mismatch"),
                ({"kind": "police"}, "asset_kind_mismatch"),  # lot 29 id 61 : police branchée, image déclarée police = mismatch
                ({"expected_revision": 99}, "revision_conflict")):
            args = {**self.base_args(deposited, key=f"bad-{code}"),
                    **mutation}
            payload, is_error = self.call("yourcut.asset_import", args)
            self.assertTrue(is_error, mutation)
            self.assertEqual(payload["error"]["code"], code, mutation)
        self.assertFalse(
            (self.root / ".yourcut-mcp" / "pending").exists())

    def test_scope_lecture_refuse(self):
        deposited = deposit(self.root, "yc_demo", self.source)
        reader = McpServer(self.root, ["quantum:yourcut:read"])
        self.addCleanup(reader.close)
        reader.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "clientInfo": {"name": "test-lecture"}}})
        response = reader.handle({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "yourcut.asset_import",
                       "arguments": self.base_args(deposited)}})
        error = response["result"]["structuredContent"]["error"]
        self.assertEqual(error["code"], "insufficient_scope")

    # -- enregistrement approuvé signé -------------------------------------

    def test_import_approuve_rejeu_et_lecture(self):
        deposited = deposit(self.root, "yc_demo", self.source)
        args = self.base_args(deposited)
        payload = self.approved_import(args)
        self.assertEqual(payload["asset_id"], deposited["asset_id"])
        self.assertEqual(payload["kind"], "image")
        self.assertFalse(payload["already_imported"])
        self.assertEqual(payload["revision"], 3)
        self.assertNotIn(str(self.root), json.dumps(payload))
        # Document + média content-addressed, hash vérifié.
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        self.assertEqual(doc["revision"], 3)
        self.assertEqual(len(doc["assets"]), 1)
        entry = doc["assets"][0]
        self.assertEqual(entry["id"], deposited["asset_id"])
        media = self.bundle / entry["paths"][0]
        self.assertEqual(media.read_bytes(), PNG_1PX)
        # Lecture réelle via les outils de base.
        listed, is_error = self.call(
            "yourcut.asset_list", {"project_id": "yc_demo"})
        self.assertFalse(is_error, listed)
        self.assertEqual([a["id"] for a in listed["assets"]],
                         [deposited["asset_id"]])
        self.assertTrue(listed["assets"][0]["online"])
        probe, is_error = self.call(
            "yourcut.asset_probe",
            {"project_id": "yc_demo",
             "asset_id": deposited["asset_id"]})
        self.assertFalse(is_error, probe)
        self.assertTrue(probe["online"])
        self.assertTrue(probe["hash_verified"])
        # Rejeu même clé : résultat stocké, aucun doublon.
        replay, is_error = self.call("yourcut.asset_import", args)
        self.assertFalse(is_error, replay)
        self.assertTrue(replay["replayed"])
        # Nouvelle clé, même asset : no-op honnête already_imported.
        again = self.approved_import(
            self.base_args(deposited, key="import-2"))
        self.assertTrue(again["already_imported"])
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        self.assertEqual(len(doc["assets"]), 1)

    def test_plan_preview_toujours_possible_apres_import(self):
        # La révision inchangée garde la synchro journal WritePath :
        # un plan de montage reste présentable après l'import.
        deposited = deposit(self.root, "yc_demo", self.source)
        self.approved_import(self.base_args(deposited))
        payload, is_error = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo", "expected_revision": 3,
            "operations": [{"op": "clip.add", "params": {
                "clip_id": "clip_1", "track_id": "V1",
                "asset_id": deposited["asset_id"],
                "start_ms": 0, "duration_ms": 1000}}]})
        self.assertFalse(is_error, payload)
        self.assertIn("plan_id", payload)



# -- L14 : probe/décodage dès le dépôt (agent-19 §5) --------------------

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


def _ff(*argv):
    subprocess.run([FFMPEG, "-y", "-v", "error", *argv],
                   check=True, capture_output=True, timeout=120)


def _make_mp4(path, *, faststart=False, container_args=()):
    argv = ["-f", "lavfi", "-i",
            "testsrc2=size=320x180:rate=10:duration=2",
            "-f", "lavfi", "-i",
            "sine=frequency=440:sample_rate=48000:duration=2",
            "-ac", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac"]
    if faststart:
        argv += ["-movflags", "+faststart"]
    argv += [*container_args, "-shortest", str(path)]
    _ff(*argv)
    return path


def _psd_bytes(width=64, height=48):
    hdr = (b"8BPS" + struct.pack(">H", 1) + b"\x00" * 6
           + struct.pack(">HIIHH", 3, height, width, 8, 3))
    data = hdr + struct.pack(">III", 0, 0, 0) + struct.pack(">H", 0)
    for value in (200, 30, 30):
        data += bytes([value]) * (width * height)
    return data


@unittest.skipUnless(FFMPEG and FFPROBE, "ffmpeg/ffprobe requis")
class DepositProbeTest(unittest.TestCase):
    """Probe+waveform dès deposit, refus typé si non décodable."""

    setUp = AssetImportTest.setUp
    call = AssetImportTest.call
    approved_import = AssetImportTest.approved_import
    base_args = AssetImportTest.base_args

    def fixture(self, name):
        return pathlib.Path(self.tmp.name) / name

    def test_deposit_probe_mesure_avant_approbation(self):
        clip = _make_mp4(self.fixture("ok.mp4"))
        deposited = deposit(self.root, "yc_demo", clip)
        probe = deposited["probe"]
        self.assertEqual(probe["probe_status"], "measured")
        self.assertEqual(probe["probe_source"], "ffprobe_deposit")
        self.assertEqual((probe["width"], probe["height"]), (320, 180))
        self.assertAlmostEqual(probe["duration_s"], 2.0, delta=0.1)
        self.assertEqual(probe["decode_status"], "verified")
        self.assertEqual(probe["waveform_status"], "generated")
        self.assertGreater(deposited["waveform_peaks"], 0)
        self.assertEqual(len(deposited["waveform"]["peaks"]),
                         deposited["waveform_peaks"])
        listed = list_deposited(self.root, "yc_demo")
        self.assertEqual(listed[0]["probe"], probe)
        self.assertNotIn("waveform", listed[0])  # compte seul en liste
        # Aucun import encore : bundle inchangé.
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        self.assertEqual(doc["assets"], [])

    def test_deposit_refuse_jpeg_tronque(self):
        jpg = self.fixture("ok.jpg")
        _ff("-f", "lavfi", "-i", "color=c=red:s=64x48",
            "-frames:v", "1", str(jpg))
        trunc = self.fixture("trunc.jpg")
        trunc.write_bytes(jpg.read_bytes()[:80])
        with self.assertRaises(AssetImportError) as ctx:
            deposit(self.root, "yc_demo", trunc)
        self.assertEqual(ctx.exception.code, "asset_undecodable")
        self.assertEqual(list_deposited(self.root, "yc_demo"), [])

    def test_deposit_refuse_mp4_faststart_tronque(self):
        clip = _make_mp4(self.fixture("fast.mp4"), faststart=True)
        trunc = self.fixture("fast-trunc.mp4")
        data = clip.read_bytes()
        trunc.write_bytes(data[:len(data) // 2])
        with self.assertRaises(AssetImportError) as ctx:
            deposit(self.root, "yc_demo", trunc)
        self.assertEqual(ctx.exception.code, "asset_undecodable")
        self.assertEqual(list_deposited(self.root, "yc_demo"), [])

    def test_deposit_refuse_mp3_tronque(self):
        mp3 = self.fixture("ok.mp3")
        _ff("-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-c:a", "libmp3lame", str(mp3))
        trunc = self.fixture("trunc.mp3")
        data = mp3.read_bytes()
        trunc.write_bytes(data[:len(data) // 3])
        with self.assertRaises(AssetImportError) as ctx:
            deposit(self.root, "yc_demo", trunc)
        self.assertEqual(ctx.exception.code, "asset_undecodable")
        self.assertEqual(list_deposited(self.root, "yc_demo"), [])

    def test_deposit_ffprobe_absent_non_bloquant(self):
        clip = _make_mp4(self.fixture("ok.mp4"))
        with mock.patch.object(asset_import_mod.shutil, "which",
                               return_value=None):
            deposited = deposit(self.root, "yc_demo", clip)
            self.assertEqual(deposited["probe"]["probe_status"],
                             "unavailable")
            self.assertEqual(deposited["probe"]["probe_error"],
                             "ffprobe_absent")
            self.assertEqual(deposited["probe"]["decode_status"],
                             "unavailable")
            clean = validate_import(self.root, {
                "project_id": "yc_demo", "expected_revision": 3,
                "asset_id": deposited["asset_id"], "kind": "video",
                "sha256": deposited["sha256"]})
            self.assertEqual(clean["asset_id"], deposited["asset_id"])

    def test_validate_import_refuse_legacy_corrompu_sans_demande(self):
        clip = _make_mp4(self.fixture("fast.mp4"), faststart=True)
        trunc = self.fixture("fast-trunc.mp4")
        data = clip.read_bytes()
        trunc.write_bytes(data[:len(data) // 2])
        with mock.patch.object(asset_import_mod.shutil, "which",
                               return_value=None):
            deposited = deposit(self.root, "yc_demo", trunc)
        # Outils revenus : re-mesure lecture seule, refus avant demande.
        payload, is_error = self.call(
            "yourcut.asset_import",
            self.base_args(deposited, key="legacy-corrompu"))
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"], "asset_undecodable")
        self.assertFalse(
            (self.root / ".yourcut-mcp" / "pending").exists())

    def test_execute_reutilise_probe_depot(self):
        clip = _make_mp4(self.fixture("ok.mp4"))
        deposited = deposit(self.root, "yc_demo", clip)
        real_probe = asset_import_mod._probe_media
        with mock.patch.object(asset_import_mod, "_probe_media",
                               wraps=real_probe) as counting:
            payload = self.approved_import(self.base_args(deposited))
        self.assertEqual(counting.call_count, 0)
        self.assertEqual(payload["probe"], deposited["probe"])
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        entry = doc["assets"][0]
        for key, value in deposited["probe"].items():
            self.assertEqual(entry["probe"][key], value, key)
        self.assertEqual(entry["waveform"]["source"],
                         "generated_at_deposit")
        self.assertEqual(entry["waveform"]["peaks"],
                         deposited["waveform"]["peaks"])

    def test_deposit_svg_psd_non_regresses(self):
        svg = self.fixture("ok.svg")
        svg.write_bytes(
            b'<svg xmlns="http://www.w3.org/2000/svg" width="320" '
            b'height="180"><rect width="320" height="180" '
            b'fill="#1d4ed8"/></svg>')
        psd = self.fixture("ok.psd")
        psd.write_bytes(_psd_bytes())
        for source, fmt, dims in ((svg, "svg", (320, 180)),
                                  (psd, "psd", (64, 48))):
            deposited = deposit(self.root, "yc_demo", source)
            self.assertEqual(deposited["format"], fmt)
            self.assertEqual(deposited["probe"]["probe_status"],
                             "measured")
            self.assertEqual(
                (deposited["probe"]["width"],
                 deposited["probe"]["height"]), dims)
            # Décodeur présent : verified ; absent : signalé non
            # bloquant, jamais un faux refus.
            self.assertIn(deposited["probe"]["decode_status"],
                          ("verified", "unavailable"))

    def test_waveform_plus_1h_statut_explicite(self):
        from yourcut.engines._proc import (
            ProcOutputTooLarge, ProcResult)
        clip = _make_mp4(self.fixture("ok.mp4"))
        # 1er run_bounded = décodage (OK), 2e = waveform (plafond),
        # 3e = couleur dominante (id 91, frame 48x48 rouge).
        with mock.patch(
                "yourcut.engines._proc.run_bounded",
                side_effect=[ProcResult(0, "", ""),
                             ProcOutputTooLarge("stdout cap"),
                             ProcResult(0, bytes([255, 0, 0]) * 2304,
                                        "")]):
            deposited = deposit(self.root, "yc_demo", clip)
        self.assertEqual(deposited["probe"]["decode_status"],
                         "verified")
        self.assertEqual(deposited["probe"]["waveform_status"],
                         "truncated_1h")
        self.assertEqual(deposited["waveform_peaks"], 0)
        self.assertNotIn("waveform", deposited)

    def test_deposit_mkv_aac_sans_faux_refus(self):
        # MKV : nb_frames souvent N/A ; AAC sain : priming 94/95.
        mkv = _make_mp4(self.fixture("ok.mkv"))
        deposited = deposit(self.root, "yc_demo", mkv, kind="video")
        self.assertEqual(deposited["probe"]["probe_status"], "measured")
        self.assertEqual(deposited["probe"]["decode_status"],
                         "verified")


if __name__ == "__main__":
    unittest.main()
