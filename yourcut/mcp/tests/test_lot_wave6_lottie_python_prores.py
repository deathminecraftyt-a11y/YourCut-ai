"""Lot wave6 LOTTIE-PYTHON-PRORES (2026-12-27) — IDs 1321, 1322,
1004, 775. Appels MCP réels (McpServer.handle + approbation).

- 1321/1322 : aller-retour Lottie complet mesuré par empreinte
  sémantique canonique : dotLottie avec image embarquée
  images/logo.png -> import local -> export dotLottie (image
  préservée) -> réimport de l'export -> empreinte identique ;
  export JSON -> document identique. Sans moteur EffectCraft
  (engine_used=false), limite écrite.
- 1004 : script Python réellement exécuté via MCP, confiné
  bubblewrap (aucun réseau, /work seul, pas d'accès bundle) :
  calcul sur input.json + output.json relu ; évasions refusées
  par la bulle (/etc/passwd absent, socket unreachable, /usr
  lecture seule) ; délai dur ; syntaxe invalide refusée avant
  approbation.
- 775 : ProRes RAW honnête — décodeur ffmpeg présent, aucun
  encodeur, aucun échantillon réel : decoded_frames=0,
  status decode_only_no_sample, NON promu. Faux échantillon
  (input_file non prores_raw) refusé typé.
"""
import hashlib
import io
import json
import shutil
import tempfile
import tracemalloc
import unittest
import zipfile
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.asset_import import deposit
from yourcut.mcp.server import McpServer
from yourcut.mcp.wave6_python_sandbox import (
    MAX_OUTPUT_BYTES, MAX_STDOUT, PythonSandboxError,
    run_python_script)

PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000a49444154789c6360000000020001e221bc330000"
    "000049454e44ae426082")
LOTTIE = {
    "v": "5.7.4", "fr": 24, "ip": 0, "op": 48, "w": 320, "h": 180,
    "nm": "wave6", "ddd": 0,
    "assets": [{"id": "logo", "w": 1, "h": 1, "u": "images/",
                "p": "logo.png", "e": 0}],
    "layers": [
        {"ddd": 0, "ind": 1, "ty": 2, "nm": "logo", "refId": "logo",
         "sr": 1, "ks": {"o": {"a": 1, "k": [
             {"t": 0, "s": [0], "e": [100]}, {"t": 48, "s": [100]}]},
             "r": {"a": 0, "k": 0},
             "p": {"a": 0, "k": [160, 90, 0]},
             "a": {"a": 0, "k": [0, 0, 0]},
             "s": {"a": 0, "k": [100, 100, 100]}},
         "ao": 0, "ip": 0, "op": 48, "st": 0, "bm": 0},
        {"ddd": 0, "ind": 2, "ty": 1, "nm": "fond", "sr": 1,
         "sc": "#101828", "sw": 320, "sh": 180,
         "ks": {"o": {"a": 0, "k": 100}, "r": {"a": 0, "k": 0},
                "p": {"a": 0, "k": [160, 90, 0]},
                "a": {"a": 0, "k": [0, 0, 0]},
                "s": {"a": 0, "k": [100, 100, 100]}},
         "ao": 0, "ip": 0, "op": 48, "st": 0, "bm": 0}]}


def dotlottie_bytes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("manifest.json", json.dumps(
            {"version": "1", "animations": [{"id": "wave6"}]}))
        archive.writestr("animations/wave6.json", json.dumps(LOTTIE))
        archive.writestr("images/logo.png", PNG_1PX)
    return buf.getvalue()


class Wave6Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-w6-")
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
            "name": "Wave6", "expected_revision": 0}, project=False)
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
        args = {"idempotency_key": f"w6-{self.n}", **args}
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

    def test_1321_1322_aller_retour_empreinte(self):
        src = Path(self.tmp.name) / "anim.lottie"
        src.write_bytes(dotlottie_bytes())
        dep = deposit(self.root, self.project_id, src, kind="lottie")
        imported = self.write("yourcut.lottie_import", {
            "asset_id": dep["asset_id"], "sha256": dep["sha256"],
            "local": True})
        self.assertEqual(imported["embedded_files"],
                         ["images/logo.png"])
        self.assertEqual(imported["metadata"]["duration_s"], 2.0)
        fp = imported["fingerprint"]

        exported = self.write("yourcut.lottie_export", {
            "format": "lottie", "local": True,
            "bundle_asset_id": imported["bundle_asset_id"]})
        self.assertEqual(exported["fingerprint"], fp)
        self.assertEqual(exported["embedded_files"],
                         ["images/logo.png"])
        out = (self.bundle / "exports"
               / f"{exported['export_id']}.lottie")
        self.assertEqual(hashlib.sha256(out.read_bytes()).hexdigest(),
                         exported["sha256"])
        with zipfile.ZipFile(out) as archive:
            self.assertEqual(archive.read("images/logo.png"),
                             PNG_1PX)

        # Réimport de l'export : empreinte strictement identique.
        dep2 = deposit(self.root, self.project_id, out, kind="lottie")
        reimported = self.write("yourcut.lottie_import", {
            "asset_id": dep2["asset_id"], "sha256": dep2["sha256"],
            "local": True})
        self.assertEqual(reimported["fingerprint"], fp)

        # Export JSON : document complet identique à la source.
        exported_json = self.write("yourcut.lottie_export", {
            "format": "json", "local": True,
            "bundle_asset_id": imported["bundle_asset_id"]})
        out_json = (self.bundle / "exports"
                    / f"{exported_json['export_id']}.json")
        self.assertEqual(json.loads(out_json.read_text()), LOTTIE)
        print("wave6 lottie fingerprint", fp[:16])

    @unittest.skipUnless(shutil.which("bwrap"), "bwrap requis")
    def test_1004_python_sandboxe_execute(self):
        script = (
            "import json\n"
            "ctx = json.load(open('input.json'))\n"
            "total = sum(range(101))\n"
            "print('assets', len(ctx['assets']))\n"
            "json.dump({'total': total, 'project': "
            "ctx['project_id']}, open('output.json', 'w'))\n")
        done = self.write("yourcut.automation_workflow_validate", {
            "name": "calc", "kind": "python", "execute": True,
            "script_text": script, "timeout_s": 5})
        py = done["python"]
        self.assertTrue(py["executed"])
        self.assertEqual(py["exit_code"], 0, py)
        self.assertEqual(py["output"]["total"], 5050)
        self.assertEqual(py["output"]["project"], self.project_id)
        self.assertFalse(py["sandbox"]["network"])
        self.assertFalse(py["sandbox"]["bundle_access"])

        for name, evil in [
                ("etc", "print(open('/etc/passwd').read())"),
                ("net", "import socket; socket.create_connection("
                        "('1.1.1.1', 53), 2)"),
                ("usr", "open('/usr/pwn', 'w').write('x')"),
                ("home", "import os; print(os.listdir('/home'))")]:
            done = self.write(
                "yourcut.automation_workflow_validate", {
                    "name": f"evil-{name}", "kind": "python",
                    "execute": True, "script_text": evil,
                    "timeout_s": 3})
            self.assertNotEqual(done["python"]["exit_code"], 0,
                                (name, done["python"]))
            self.assertNotIn("root:", done["python"]["stdout"])

        done = self.write("yourcut.automation_workflow_validate", {
            "name": "boucle", "kind": "python", "execute": True,
            "script_text": "while True: pass", "timeout_s": 1})
        self.assertTrue(done["python"]["timed_out"])

        refused = self.call("yourcut.automation_workflow_validate", {
            "project_id": self.project_id,
            "expected_revision": self.revision(),
            "idempotency_key": "w6-bad-syntax", "name": "bad",
            "kind": "python", "execute": True,
            "script_text": "def broken(:"})
        self.assertIn("error", refused)
        self.assertNotEqual(refused["error"]["code"],
                            "approval_required")
        print("wave6 python ok", py["duration_ms"], "ms")

    def test_775_prores_raw_honnete(self):
        done = self.write("yourcut.clip_create", {
            "title": "w6-775", "source_mode": "vfx",
            "params": {"wave35": {"kind": "prores_raw",
                                  "width": 96, "height": 64}}},
            project=False)
        proof = done["wave35"]
        print("wave6 775", proof["status"], proof["metrics"])
        self.assertEqual(proof["matrice_id"], 775)
        if proof["metrics"].get("decoder_present"):
            self.assertEqual(proof["status"],
                             "decode_only_no_sample")
            self.assertEqual(proof["metrics"]["decoded_frames"], 0)
            self.assertFalse(proof["metrics"]["encoder_present"])

        # Faux échantillon (input_file non prores_raw) refusé typé.
        (self.root / "faux.mov").write_bytes(b"pas une video")
        args = {"title": "w6-775-faux", "source_mode": "vfx",
                "params": {"wave35": {"kind": "prores_raw",
                                      "width": 96, "height": 64,
                                      "input_file": "faux.mov"}},
                "idempotency_key": "w6-faux-prores"}
        first = self.call("yourcut.clip_create", args)
        req = first["error"]["approval_request_id"]
        loop = ApprovalInbox(self.root)
        loop.approve(req, expected_hash=loop.pending(req)[
            "action_hash"])
        done = self.call("yourcut.clip_create",
                         {**args, "approval_request_id": req})
        self.assertEqual(done["error"]["code"], "not_prores_raw")


class PythonSandboxB1Test(unittest.TestCase):
    """B1 (revue vague6) : confinement de la relecture output.json,
    mémoire bornée sur la sortie du processus, entrée jamais
    tronquée en JSON invalide."""

    @unittest.skipUnless(shutil.which("bwrap"), "bwrap requis")
    def test_b1_output_symlink_hors_bulle_refuse(self):
        # Le script crée un symlink output.json vers un fichier JSON
        # de l'hôte (invisible dans la bulle, cible absolue devinée) :
        # l'hôte ne doit pas le suivre ni renvoyer son contenu.
        with tempfile.TemporaryDirectory(prefix="yc-b1-") as tmp:
            secret = Path(tmp) / "secret.json"
            secret.write_text(json.dumps({"secret": "B1-SECRET"}),
                              encoding="utf-8")
            script = (f"import os\n"
                      f"os.symlink({str(secret)!r}, 'output.json')\n")
            done = run_python_script(script, {"project_id": "p"},
                                     timeout_s=5)
            self.assertEqual(done["exit_code"], 0, done)
            self.assertIsNone(done["output"], done)
            self.assertNotIn("B1-SECRET", repr(done))

    @unittest.skipUnless(shutil.which("bwrap"), "bwrap requis")
    def test_b1_sortie_processus_memoire_bornee(self):
        # 32 Mio sur stdout : le parent ne doit en garder que
        # MAX_STDOUT caractères, sans charger le reste en mémoire.
        script = ("import sys\n"
                  "chunk = b'x' * 65536\n"
                  "for _ in range(512):\n"
                  "    sys.stdout.buffer.write(chunk)\n"
                  "sys.stdout.buffer.flush()\n")
        tracemalloc.start()
        try:
            done = run_python_script(script, {}, timeout_s=10)
            _current, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(done["exit_code"], 0, done)
        self.assertEqual(len(done["stdout"]), MAX_STDOUT)
        self.assertLess(peak, 8 * 1024 * 1024,
                        f"pic mémoire parent {peak} octets")

    def test_b1_entree_trop_grande_erreur_typee(self):
        # Contexte dont le JSON dépasse la borne : refus typé avant
        # exécution, jamais un input.json tronqué donc invalide.
        context = {"blob": "x" * MAX_OUTPUT_BYTES}
        with self.assertRaises(PythonSandboxError) as ctx:
            run_python_script("print('ne doit pas tourner')",
                              context, timeout_s=5)
        self.assertEqual(ctx.exception.code, "invalid_argument")
        # Voisin : contexte non sérialisable, même refus typé.
        with self.assertRaises(PythonSandboxError) as ctx:
            run_python_script("print('ne doit pas tourner')",
                              {"blob": object()}, timeout_s=5)
        self.assertEqual(ctx.exception.code, "invalid_argument")

    @unittest.skipUnless(shutil.which("bwrap"), "bwrap requis")
    def test_b1_cas_legitime_voisin(self):
        # Entrée sous la borne, output.json régulier, sortie courte :
        # tout passe comme avant.
        context = {"blob": "x" * (MAX_OUTPUT_BYTES - 1024),
                   "valeurs": [1, 2, 3]}
        script = ("import json\n"
                  "ctx = json.load(open('input.json'))\n"
                  "print('total', sum(ctx['valeurs']))\n"
                  "json.dump({'n': len(ctx['blob'])},\n"
                  "          open('output.json', 'w'))\n")
        done = run_python_script(script, context, timeout_s=5)
        self.assertEqual(done["exit_code"], 0, done)
        self.assertEqual(done["stdout"], "total 6\n")
        self.assertEqual(done["output"],
                         {"n": MAX_OUTPUT_BYTES - 1024})


if __name__ == "__main__":
    unittest.main()
