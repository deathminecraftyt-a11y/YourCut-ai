"""Tâche 5b plan concret : trous restants de la tâche 5.

Reproduits avant correctif : descendant setsid() survivant à
run_bounded (marqueur écrit après le retour), écriture de 50 Mio à
travers un symlink créé dans le job dir sans aucune erreur.
Correctifs : superviseur Linux subreaper (PR_SET_CHILD_SUBREAPER,
tracking /proc pid+starttime), confinement symlink/hardlink/spécial
dans les sorties surveillées, Job Object Windows KILL_ON_JOB_CLOSE
(mocké ici, pas de Windows sur cette machine), bornes restantes
(args/env/input, PNG produit de pixels, message OBS).
"""
import ast
import ctypes
import os
import struct
import sys
import tempfile
import time
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from yourcut.engines import _proc
from yourcut.engines._proc import (ProcConfinementError, ProcTimeout,
                                   run_bounded)
from yourcut.engines.blender.engine import BlenderError, _png_rgba_stats
from yourcut.engines.obs.protocol import parse_message
from yourcut.engines.obs.types import ObsProtocolError

PY = sys.executable
LINUX = sys.platform.startswith("linux")


def _spawn_code(child_code, **popen_kwargs):
    kwargs = ",".join(f"{k}={v!r}" for k, v in popen_kwargs.items())
    return ("import subprocess,sys;"
            f"subprocess.Popen([sys.executable,'-c',{child_code!r}],"
            "stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,"
            f"stdin=subprocess.DEVNULL{',' + kwargs if kwargs else ''})")


@unittest.skipUnless(LINUX, "superviseur subreaper: Linux uniquement")
class SetsidDescendantTests(unittest.TestCase):
    def test_setsid_grandchild_killed_on_clean_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "alive.txt"
            child = (f"import time;time.sleep(1);"
                     f"open({str(marker)!r},'w').write('x')")
            run_bounded([PY, "-c", _spawn_code(child,
                                               start_new_session=True)],
                        timeout_s=30)
            time.sleep(2)
            self.assertFalse(marker.exists())

    def test_double_fork_setsid_grandchild_killed(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "alive.txt"
            inner = (f"import os,time;os.setsid();time.sleep(1);"
                     f"open({str(marker)!r},'w').write('x')")
            mid = _spawn_code(inner) + ";import os;os._exit(0)"
            run_bounded([PY, "-c", _spawn_code(mid)], timeout_s=30)
            time.sleep(2)
            self.assertFalse(marker.exists())

    def test_setsid_descendant_killed_on_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "alive.txt"
            child = (f"import time;time.sleep(3);"
                     f"open({str(marker)!r},'w').write('x')")
            code = _spawn_code(child, start_new_session=True) \
                + ";import time;time.sleep(120)"
            start = time.monotonic()
            with self.assertRaises(ProcTimeout):
                run_bounded([PY, "-c", code], timeout_s=2)
            self.assertLess(time.monotonic() - start, 20)
            time.sleep(3)
            self.assertFalse(marker.exists())


    def test_job_does_not_inherit_control_fd(self):
        code = ("import os;print(sorted(int(x) for x in "
                "os.listdir('/proc/self/fd')))")
        result = run_bounded([PY, "-c", code], timeout_s=30)
        fds = ast.literal_eval(result.stdout.strip())
        # stdin/out/err plus the fd listdir itself used.
        self.assertLessEqual(len(fds), 4, fds)


class SymlinkConfinementTests(unittest.TestCase):
    def test_symlink_write_through_killed_during_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp) / "job"
            job.mkdir()
            outside = Path(tmp) / "outside.bin"
            code = (f"import os,time;"
                    f"os.symlink({str(outside)!r},{str(job / 'link')!r});"
                    f"f=open({str(job / 'link')!r},'wb');"
                    "exec(\"while True:\\n f.write(b'x'*1048576);"
                    "f.flush()\")")
            start = time.monotonic()
            with self.assertRaises(ProcConfinementError):
                run_bounded([PY, "-c", code], timeout_s=60,
                            watch_dirs=[(job, 100_000)])
            self.assertLess(time.monotonic() - start, 20)
            # Bounded in time (~one poll + kill), not byte-exact: the
            # outside file must stay far below an unbounded fill.
            if outside.exists():
                self.assertLess(outside.stat().st_size, 256 * 1024**2)

    def test_symlink_created_then_clean_exit_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp) / "job"
            job.mkdir()
            code = f"import os;os.symlink('/etc/passwd',{str(job / 'l')!r})"
            with self.assertRaises(ProcConfinementError):
                run_bounded([PY, "-c", code], timeout_s=30,
                            watch_dirs=[(job, 100_000)])

    def test_preexisting_symlink_refused_before_spawn(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp) / "job"
            job.mkdir()
            (job / "link").symlink_to("/etc/passwd")
            marker = Path(tmp) / "ran.txt"
            code = f"open({str(marker)!r},'w').write('x')"
            with self.assertRaises(ProcConfinementError):
                run_bounded([PY, "-c", code], timeout_s=30,
                            watch_dirs=[(job, 100_000)])
            self.assertFalse(marker.exists())

    def test_hardlink_and_fifo_in_watch_dir_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp) / "job"
            job.mkdir()
            outside = Path(tmp) / "outside.bin"
            outside.write_bytes(b"x")
            try:
                os.link(outside, job / "hard")
            except OSError:
                self.skipTest("hardlinks unavailable")
            with self.assertRaises(ProcConfinementError):
                run_bounded([PY, "-c", "pass"], timeout_s=30,
                            watch_dirs=[(job, 100_000)])
            (job / "hard").unlink()
            if hasattr(os, "mkfifo"):
                os.mkfifo(job / "fifo")
                with self.assertRaises(ProcConfinementError):
                    run_bounded([PY, "-c", "pass"], timeout_s=30,
                                watch_dirs=[(job, 100_000)])

    def test_watch_file_swapped_for_symlink_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "out.bin"
            outside = Path(tmp) / "outside.bin"
            outside.write_bytes(b"x" * 10)
            code = (f"import os,time;os.symlink({str(outside)!r},"
                    f"{str(target)!r});time.sleep(30)")
            start = time.monotonic()
            with self.assertRaises(ProcConfinementError):
                run_bounded([PY, "-c", code], timeout_s=60,
                            watch_files=[(target, 100_000)])
            self.assertLess(time.monotonic() - start, 20)

    def test_directory_entry_flood_capped(self):
        # Directories count toward the entry cap (inode flood).
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp) / "job"
            job.mkdir()
            for i in range(60):
                (job / f"d{i}").mkdir()
            with mock.patch.object(_proc, "_MAX_WATCHED_ENTRIES", 50):
                with self.assertRaises(_proc.ProcOutputTooLarge):
                    run_bounded([PY, "-c", "pass"], timeout_s=30,
                                watch_dirs=[(job, 10**9)])


class WindowsJobTests(unittest.TestCase):
    """Job Object wiring, mocked: no Windows on this machine, the
    real kill-on-close behaviour stays unverified (checkpoint 5b)."""

    def test_job_created_with_kill_on_close(self):
        captured = {}

        class FakeKernel32:
            def CreateJobObjectW(self, attrs, name):
                captured["create"] = (attrs, name)
                return 4242

            def SetInformationJobObject(self, handle, info_class,
                                        info, size):
                captured["handle"] = handle
                captured["class"] = info_class
                struct_type = _proc._windows_job_structs(ctypes)
                captured["flags"] = ctypes.cast(
                    info, ctypes.POINTER(struct_type)
                ).contents.BasicLimitInformation.LimitFlags
                captured["size"] = size
                return 1

            def CloseHandle(self, handle):
                captured["closed"] = handle
                return 1

        fake = FakeKernel32()
        handle = _proc._windows_job_create(kernel32=fake)
        self.assertEqual(handle, 4242)
        self.assertEqual(captured["class"], 9)
        self.assertEqual(captured["flags"],
                         _proc._JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE)
        _proc._windows_job_close(handle, kernel32=fake)
        self.assertEqual(captured["closed"], 4242)

    def test_job_assign_and_resume(self):
        calls = []

        class FakeKernel32:
            def AssignProcessToJobObject(self, handle, proc_handle):
                calls.append(("assign", handle, proc_handle))
                return 1

        class FakeNtdll:
            def NtResumeProcess(self, proc_handle):
                calls.append(("resume", proc_handle))
                return 0

        proc = SimpleNamespace(_handle=999)
        self.assertTrue(_proc._windows_job_assign(
            4242, proc, kernel32=FakeKernel32()))
        self.assertTrue(_proc._windows_resume(proc, ntdll=FakeNtdll()))
        self.assertEqual(calls, [("assign", 4242, 999), ("resume", 999)])

    def test_job_create_failure_falls_back_to_none(self):
        class BrokenKernel32:
            def CreateJobObjectW(self, attrs, name):
                return 0

        self.assertIsNone(_proc._windows_job_create(
            kernel32=BrokenKernel32()))


class RemainingBoundTests(unittest.TestCase):
    def test_args_env_input_bounds(self):
        with self.assertRaises(ValueError):
            run_bounded([PY] + ["x"] * 5000, timeout_s=5)
        with self.assertRaises(ValueError):
            run_bounded([PY, "-c", "pass"], timeout_s=5,
                        env_extra={f"K{i}": "v" for i in range(200)})
        with self.assertRaises(ValueError):
            run_bounded([PY, "-c", "pass"], timeout_s=5,
                        input_text=b"bytes-not-str")
        with self.assertRaises(ValueError):
            run_bounded("echo hi", timeout_s=5)

    def test_png_pixel_product_capped(self):
        def chunk(kind, data):
            return (struct.pack(">I", len(data)) + kind + data
                    + struct.pack(">I", zlib.crc32(kind + data)
                                  & 0xFFFFFFFF))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "huge.png"
            # Each side within the old 16384 cap, product = 268 Mpx.
            ihdr = struct.pack(">IIBBBBB", 16384, 16384, 8, 6, 0, 0, 0)
            idat = zlib.compress(b"\x00" * 1024)
            path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                             + chunk(b"IDAT", idat) + chunk(b"IEND", b""))
            with self.assertRaises(BlenderError):
                _png_rgba_stats(path)

    def test_obs_oversized_message_refused(self):
        with self.assertRaises(ObsProtocolError):
            parse_message("x" * (16 * 1024**2 + 1))
        with self.assertRaises(ObsProtocolError):
            parse_message(b'{"op": 0, "d": {}}')


if __name__ == "__main__":
    unittest.main()
