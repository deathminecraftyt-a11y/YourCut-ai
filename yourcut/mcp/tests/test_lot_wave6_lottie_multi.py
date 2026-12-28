"""Wave6 amélioration bornée dotLottie (2026-12-28) — IDs 1321/1322
déjà promus, parité inchangée. Appels MCP réels (McpServer.handle +
approbation) :

- multi-animations : dotLottie à 3 animations (ordre du manifeste
  beta, alpha, gamma différent de l'ordre zip), entrées manifeste
  avec champs loop/autoplay/speed/themeColor et champ manifeste
  supplémentaire, fichiers embarqués images/ + fonts/ : import
  local -> export dotLottie -> réimport, documents, manifeste et
  embarqués strictement préservés, empreinte identique.
- export JSON d'un multi : document principal seul, avertissement
  honnête sur les animations/embarqués non portés par le JSON.
- plafond total fichiers embarqués décompressés (32 Mio) : dépôt
  accepté (ratio zip sain, < 20 Mio compressé) mais import refusé
  typé lottie_too_large AVANT approbation, bundle inchangé.
- unité : empreinte sensible à une animation secondaire, plafond
  total borné au byte près (constante patchée), animation
  secondaire invalide refusée.
"""
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from yourcut.mcp import lottie_tools
from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.asset_import import deposit
from yourcut.mcp.lottie_tools import (
    LottieToolError, lottie_package)
from yourcut.mcp.server import McpServer

PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000a49444154789c6360000000020001e221bc330000"
    "000049454e44ae426082")
FONT_BYTES = b"wOF2-yourcut-fake-font-bytes-for-roundtrip"


def anim(nm, op, layers=1):
    return {"v": "5.7.4", "fr": 24, "ip": 0, "op": op, "w": 320,
            "h": 180, "nm": nm, "ddd": 0, "assets": [],
            "layers": [{"ddd": 0, "ind": i + 1, "ty": 1,
                        "nm": f"{nm}-{i}", "sr": 1, "sc": "#101828",
                        "sw": 320, "sh": 180,
                        "ks": {"o": {"a": 0, "k": 100},
                               "r": {"a": 0, "k": 0},
                               "p": {"a": 0, "k": [160, 90, 0]},
                               "a": {"a": 0, "k": [0, 0, 0]},
                               "s": {"a": 0, "k": [100, 100, 100]}},
                        "ao": 0, "ip": 0, "op": op, "st": 0, "bm": 0}
                       for i in range(layers)]}


ALPHA = anim("Alpha", 24, layers=1)
BETA = anim("Beta", 48, layers=2)
GAMMA = anim("Gamma", 72, layers=3)
MANIFEST = {
    "version": "1", "generator": "test-multi", "author": "YourCut",
    "animations": [
        {"id": "beta", "loop": True, "autoplay": True, "speed": 1.5,
         "themeColor": "#7c3aed"},
        {"id": "alpha", "loop": False},
        {"id": "gamma", "direction": -1, "playMode": "bounce"}]}


def multi_dotlottie_bytes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        # Ordre zip volontairement différent de l'ordre manifeste.
        archive.writestr("animations/alpha.json", json.dumps(ALPHA))
        archive.writestr("animations/gamma.json", json.dumps(GAMMA))
        archive.writestr("animations/beta.json", json.dumps(BETA))
        archive.writestr("manifest.json", json.dumps(MANIFEST))
        archive.writestr("images/logo.png", PNG_1PX)
        archive.writestr("fonts/font.woff2", FONT_BYTES)
    return buf.getvalue()


def _payload(mib):
    """Données semi-compressibles (ratio zip sain, pas un zip-bomb
    refusé au dépôt) de mib Mio décompressés."""
    lines = []
    total = 0
    i = 0
    target = mib * 1024 * 1024
    while total < target:
        line = (f"{i:07d} yourcut lottie embedded payload "
                f"0123456789 abcdefghij klmnopqrst\n").encode()
        lines.append(line)
        total += len(line)
        i += 1
    return b"".join(lines)[:target]


class Wave6LottieMultiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-w6m-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.root.mkdir(parents=True)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.n = 0
        created = self.write("yourcut.project_create", {
            "name": "Wave6Multi", "expected_revision": 0},
            project=False)
        self.project_id = created["project_id"]
        self.bundle = next(p for p in self.root.iterdir()
                           if (p / "yourcut.json").is_file())

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def revision(self):
        return self.call("yourcut.project_get", {
            "project_id": self.project_id})["revision"]

    def write(self, name, args, project=True):
        self.n += 1
        args = {"idempotency_key": f"w6m-{self.n}", **args}
        if project:
            args = {"project_id": self.project_id,
                    "expected_revision": self.revision(), **args}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(self.root)
        loop.approve(req, expected_hash=loop.pending(req)[
            "action_hash"])
        done = self.call(name, {**args, "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        return done

    def test_multi_animations_aller_retour_mcp(self):
        src = Path(self.tmp.name) / "multi.lottie"
        src.write_bytes(multi_dotlottie_bytes())
        dep = deposit(self.root, self.project_id, src, kind="lottie")
        imported = self.write("yourcut.lottie_import", {
            "asset_id": dep["asset_id"], "sha256": dep["sha256"],
            "local": True})
        # Ordre du manifeste, principale = beta.
        self.assertEqual(imported["animations"],
                         ["beta", "alpha", "gamma"])
        self.assertEqual(imported["animation_count"], 3)
        self.assertEqual(imported["metadata"]["name"], "Beta")
        self.assertEqual(imported["metadata"]["layers"], 2)
        self.assertEqual(
            [a["id"] for a in imported["metadata"]["animations"]],
            ["beta", "alpha", "gamma"])
        self.assertEqual(imported["embedded_files"],
                         ["fonts/font.woff2", "images/logo.png"])
        fp = imported["fingerprint"]

        exported = self.write("yourcut.lottie_export", {
            "format": "lottie", "local": True,
            "bundle_asset_id": imported["bundle_asset_id"]})
        self.assertEqual(exported["fingerprint"], fp)
        self.assertEqual(exported["animations"],
                         ["beta", "alpha", "gamma"])
        out = (self.bundle / "exports"
               / f"{exported['export_id']}.lottie")
        self.assertEqual(hashlib.sha256(out.read_bytes()).hexdigest(),
                         exported["sha256"])
        with zipfile.ZipFile(out) as archive:
            self.assertEqual(json.loads(archive.read(
                "animations/beta.json")), BETA)
            self.assertEqual(json.loads(archive.read(
                "animations/alpha.json")), ALPHA)
            self.assertEqual(json.loads(archive.read(
                "animations/gamma.json")), GAMMA)
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["animations"],
                             MANIFEST["animations"])
            self.assertEqual(manifest["author"], "YourCut")
            self.assertEqual(archive.read("images/logo.png"),
                             PNG_1PX)
            self.assertEqual(archive.read("fonts/font.woff2"),
                             FONT_BYTES)

        dep2 = deposit(self.root, self.project_id, out,
                       kind="lottie")
        reimported = self.write("yourcut.lottie_import", {
            "asset_id": dep2["asset_id"], "sha256": dep2["sha256"],
            "local": True})
        self.assertEqual(reimported["fingerprint"], fp)
        self.assertEqual(reimported["animations"],
                         ["beta", "alpha", "gamma"])
        print("wave6 multi fingerprint", fp[:16])

        # JSON : principale seule + avertissement honnête.
        exported_json = self.write("yourcut.lottie_export", {
            "format": "json", "local": True,
            "bundle_asset_id": imported["bundle_asset_id"]})
        out_json = (self.bundle / "exports"
                    / f"{exported_json['export_id']}.json")
        self.assertEqual(json.loads(out_json.read_text()), BETA)
        self.assertTrue(exported_json["warnings"],
                        exported_json)
        self.assertNotEqual(exported_json["fingerprint"], fp)
        self.assertEqual(exported_json["source_fingerprint"], fp)

    def test_json_vers_dotlottie_et_hors_manifeste(self):
        # JSON source -> export dotLottie : même empreinte, réimport
        # identique (manifeste synthétisé normalisé).
        src = Path(self.tmp.name) / "beta.json"
        src.write_text(json.dumps(BETA))
        dep = deposit(self.root, self.project_id, src, kind="lottie")
        imported = self.write("yourcut.lottie_import", {
            "asset_id": dep["asset_id"], "sha256": dep["sha256"],
            "local": True})
        self.assertEqual(imported["animations"], ["Beta"])
        exported = self.write("yourcut.lottie_export", {
            "format": "lottie", "local": True,
            "bundle_asset_id": imported["bundle_asset_id"]})
        self.assertEqual(exported["fingerprint"],
                         imported["fingerprint"])
        out = (self.bundle / "exports"
               / f"{exported['export_id']}.lottie")
        dep2 = deposit(self.root, self.project_id, out,
                       kind="lottie")
        reimported = self.write("yourcut.lottie_import", {
            "asset_id": dep2["asset_id"], "sha256": dep2["sha256"],
            "local": True})
        self.assertEqual(reimported["fingerprint"],
                         imported["fingerprint"])

        # Animation présente mais hors manifeste : préservée,
        # entrée synthétisée à l'export, aller-retour stable.
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w",
                             zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(
                {"version": "1", "animations": [{"id": "beta"}]}))
            archive.writestr("animations/beta.json",
                             json.dumps(BETA))
            archive.writestr("animations/alpha.json",
                             json.dumps(ALPHA))
        src2 = Path(self.tmp.name) / "hors.lottie"
        src2.write_bytes(buf.getvalue())
        dep3 = deposit(self.root, self.project_id, src2,
                       kind="lottie")
        imported3 = self.write("yourcut.lottie_import", {
            "asset_id": dep3["asset_id"], "sha256": dep3["sha256"],
            "local": True})
        self.assertEqual(imported3["animations"], ["beta", "alpha"])
        exported3 = self.write("yourcut.lottie_export", {
            "format": "lottie", "local": True,
            "bundle_asset_id": imported3["bundle_asset_id"]})
        self.assertEqual(exported3["fingerprint"],
                         imported3["fingerprint"])
        out3 = (self.bundle / "exports"
                / f"{exported3['export_id']}.lottie")
        with zipfile.ZipFile(out3) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual([e["id"] for e in
                              manifest["animations"]],
                             ["beta", "alpha"])
            self.assertEqual(json.loads(archive.read(
                "animations/alpha.json")), ALPHA)

    def test_plafond_total_embarques_refus_avant_approbation(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w",
                             zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(
                {"version": "1", "animations": [{"id": "beta"}]}))
            archive.writestr("animations/beta.json",
                             json.dumps(BETA))
            for i in range(3):  # 3 x 11 Mio = 33 Mio > 32 Mio
                archive.writestr(f"images/big{i}.bin", _payload(11))
        data = buf.getvalue()
        self.assertLess(len(data), 20 * 1024 * 1024)
        src = Path(self.tmp.name) / "big.lottie"
        src.write_bytes(data)
        dep = deposit(self.root, self.project_id, src, kind="lottie")
        revision_before = self.revision()
        refused = self.call("yourcut.lottie_import", {
            "project_id": self.project_id,
            "expected_revision": revision_before,
            "idempotency_key": "w6m-too-big",
            "asset_id": dep["asset_id"], "sha256": dep["sha256"],
            "local": True})
        self.assertEqual(refused["error"]["code"],
                         "lottie_too_large", refused)
        self.assertEqual(self.revision(), revision_before)
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        self.assertFalse([a for a in doc.get("assets") or []
                          if a.get("kind") == "animation"])
        print("wave6 plafond embarques refuse, zip",
              len(data) // 1024, "Kio")


class LottiePackageUnitTest(unittest.TestCase):
    def test_empreinte_sensible_animation_secondaire(self):
        base = lottie_package(multi_dotlottie_bytes(), "dotlottie")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w",
                             zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(MANIFEST))
            archive.writestr("animations/beta.json",
                             json.dumps(BETA))
            archive.writestr("animations/alpha.json",
                             json.dumps(ALPHA))
            archive.writestr("animations/gamma.json",
                             json.dumps(anim("Delta", 72, layers=3)))
            archive.writestr("images/logo.png", PNG_1PX)
            archive.writestr("fonts/font.woff2", FONT_BYTES)
        other = lottie_package(buf.getvalue(), "dotlottie")
        self.assertNotEqual(
            lottie_tools.lottie_package_fingerprint(base),
            lottie_tools.lottie_package_fingerprint(other))

    def test_plafond_total_au_byte_pres(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("manifest.json", json.dumps(
                {"version": "1", "animations": [{"id": "beta"}]}))
            archive.writestr("animations/beta.json",
                             json.dumps(BETA))
            archive.writestr("images/a.bin", b"a" * 600)
            archive.writestr("images/b.bin", b"b" * 400)
        data = buf.getvalue()
        with mock.patch.object(
                lottie_tools, "_MAX_EMBEDDED_TOTAL_BYTES", 1000):
            package = lottie_package(data, "dotlottie")
            self.assertEqual(package["embedded_total_bytes"], 1000)
        with mock.patch.object(
                lottie_tools, "_MAX_EMBEDDED_TOTAL_BYTES", 999):
            with self.assertRaises(LottieToolError) as ctx:
                lottie_package(data, "dotlottie")
            self.assertEqual(ctx.exception.code, "lottie_too_large")

    def test_animation_secondaire_invalide_refusee(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("manifest.json", json.dumps(
                {"version": "1", "animations": [{"id": "beta"},
                                                {"id": "bad"}]}))
            archive.writestr("animations/beta.json",
                             json.dumps(BETA))
            archive.writestr("animations/bad.json",
                             json.dumps({"nm": "sans layers"}))
        with self.assertRaises(LottieToolError) as ctx:
            lottie_package(buf.getvalue(), "dotlottie")
        self.assertEqual(ctx.exception.code, "lottie_invalid")

    def test_manifeste_animation_absente_refusee(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("manifest.json", json.dumps(
                {"version": "1", "animations": [{"id": "beta"},
                                                {"id": "ghost"}]}))
            archive.writestr("animations/beta.json",
                             json.dumps(BETA))
        with self.assertRaises(LottieToolError) as ctx:
            lottie_package(buf.getvalue(), "dotlottie")
        self.assertEqual(ctx.exception.code, "lottie_invalid")


if __name__ == "__main__":
    unittest.main()
