"""Bornes processus externes (audit Notion 1709a71) : environnement
minimal, timeout + kill, plafonds stdout/stderr en streaming, taille de
fichier de sortie surveillée pendant l'exécution. Aucun média réel :
des scripts Python jetables jouent le rôle du processus hostile."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from yourcut.engines._proc import (ProcOutputTooLarge, ProcTimeout,
                                   minimal_env, run_bounded)

PY = sys.executable


def run_script(code, **kwargs):
    kwargs.setdefault("timeout_s", 90)
    return run_bounded([PY, "-c", code], **kwargs)


class EnvTests(unittest.TestCase):
    def test_secrets_and_loader_hooks_not_inherited(self):
        env = {"PATH": os.environ.get("PATH", ""), "OPENAI_API_KEY": "x",
               "LD_PRELOAD": "/tmp/evil.so", "PYTHONPATH": "/tmp/evil",
               "HTTPS_PROXY": "http://evil"}
        with mock.patch.dict(os.environ, env, clear=True):
            result = run_script(
                "import os,json;print(json.dumps(sorted(os.environ)))")
        seen = result.stdout
        self.assertIn('"PATH"', seen)
        for leaked in ("OPENAI_API_KEY", "LD_PRELOAD", "PYTHONPATH",
                       "HTTPS_PROXY"):
            self.assertNotIn(leaked, seen)

    def test_minimal_env_allowlist_only(self):
        with mock.patch.dict(os.environ, {"PATH": "/bin", "SECRET": "x"},
                             clear=True):
            self.assertEqual(minimal_env(), {"PATH": "/bin"})
            self.assertEqual(minimal_env({"A": "1"}), {"PATH": "/bin",
                                                       "A": "1"})


class CapTests(unittest.TestCase):
    def test_stdout_cap_kills_infinite_writer(self):
        start = time.monotonic()
        with self.assertRaises(ProcOutputTooLarge):
            run_script("import sys\nwhile True: sys.stdout.write('x'*65536)",
                       max_stdout_bytes=1024**2)
        self.assertLess(time.monotonic() - start, 60)

    def test_stderr_cap_kills_infinite_writer(self):
        with self.assertRaises(ProcOutputTooLarge):
            run_script("import sys\nwhile True: sys.stderr.write('x'*65536)",
                       max_stderr_bytes=1024**2)

    def test_under_caps_returns_output_and_code(self):
        result = run_script(
            "import sys;print('out');print('err',file=sys.stderr);"
            "sys.exit(3)")
        self.assertEqual((result.returncode, result.stdout.strip(),
                          result.stderr.strip()), (3, "out", "err"))

    def test_watched_file_cap_kills_during_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "out.bin"
            code = (f"import time;open({str(target)!r},'wb')"
                    ".write(b'x'*100000);time.sleep(120)")
            start = time.monotonic()
            with self.assertRaises(ProcOutputTooLarge):
                run_script(code, watch_files=[(target, 1000)])
            self.assertLess(time.monotonic() - start, 60)  # not after sleep


class TimeoutAndInputTests(unittest.TestCase):
    def test_timeout_kills_sleeper(self):
        start = time.monotonic()
        with self.assertRaises(ProcTimeout):
            run_script("import time;time.sleep(120)", timeout_s=2)
        self.assertLess(time.monotonic() - start, 60)

    def test_input_text_roundtrip(self):
        result = run_script("import sys;print(sys.stdin.read().upper())",
                            input_text="bonjour")
        self.assertEqual(result.stdout.strip(), "BONJOUR")

    def test_missing_binary_raises_oserror(self):
        with self.assertRaises(OSError):
            run_bounded(["yourcut-no-such-binary-xyz"], timeout_s=5)

    def test_env_extra_cannot_reintroduce_loader_hooks(self):
        for name in ("LD_PRELOAD", "DYLD_INSERT_LIBRARIES", "PYTHONPATH"):
            with self.assertRaises(ValueError):
                minimal_env({name: "/tmp/evil"})
        # Sandbox additions used by the Blender engine stay allowed.
        env = minimal_env({"HOME": "/tmp/job/home",
                           "BLENDER_USER_CONFIG": "/tmp/job/config",
                           "PYTHONNOUSERSITE": "1"})
        self.assertEqual(env["HOME"], "/tmp/job/home")

    def test_oversized_input_rejected_before_spawn(self):
        with self.assertRaises(ValueError):
            run_script("pass", input_text="x" * (1024**2 + 1))

    def test_binary_mode_preserves_raw_bytes(self):
        result = run_script(
            "import sys;sys.stdout.buffer.write(bytes(range(256))*4)",
            binary=True)
        self.assertEqual(result.stdout, bytes(range(256)) * 4)

    def test_nonfinite_timeout_and_caps_rejected(self):
        # inf/nan would silently disable the bound (nan comparisons).
        for bad in (float("inf"), float("nan"), 0, -1, True, "5"):
            with self.subTest(timeout_s=bad):
                with self.assertRaises(ValueError):
                    run_bounded([PY, "-c", "pass"], timeout_s=bad)
        for kwargs in ({"max_stdout_bytes": float("inf")},
                       {"max_stderr_bytes": float("nan")},
                       {"watch_files": [("/tmp/x", float("inf"))]}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    run_script("pass", **kwargs)

    def test_grandchild_holding_pipes_is_killed(self):
        # Parent exits at once; the grandchild inherits stdout and sleeps.
        # The bounded run must kill the group, not return leaving it alive
        # (and not block for the grandchild's whole sleep).
        code = ("import subprocess,sys;"
                "subprocess.Popen([sys.executable,'-c',"
                "'import time;time.sleep(120)'])")
        start = time.monotonic()
        run_script(code, timeout_s=30)
        self.assertLess(time.monotonic() - start, 30)

    def test_cwd_is_honoured(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_script("import os;print(os.getcwd())", cwd=tmp)
            self.assertEqual(os.path.realpath(result.stdout.strip()),
                             os.path.realpath(tmp))


if __name__ == "__main__":
    unittest.main()
