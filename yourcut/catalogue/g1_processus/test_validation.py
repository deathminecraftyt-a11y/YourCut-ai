"""Tests hostiles du prototype G1 (logique pure, aucun processus lancé).

Couvre les refus exigés par la baseline G0 §3/G1 : timeout
NaN/inf/booléen/>3600, env en allowlist (secrets/hooks refusés, HOME
non hérité, PATH piégé expurgé), plafonds de sortie entiers bornés
et drain en streaming à mémoire conservée ≤ plafond.
"""
import unittest

from .validation import (
    MAX_STREAM_BYTES, MAX_TIMEOUT_S, ProcessSpec, StreamCaps,
    ValidationError, build_child_env, check_input_size,
    check_output_size, make_deadline, remaining_s, validate_cap,
    validate_run_request, validate_timeout, validate_watch_files,
)

NAN = float("nan")
INF = float("inf")


class TimeoutTest(unittest.TestCase):
    def test_valid_bounds(self):
        self.assertEqual(validate_timeout(1), 1.0)
        self.assertEqual(validate_timeout(0.001), 0.001)
        self.assertEqual(validate_timeout(3600), MAX_TIMEOUT_S)
        self.assertEqual(validate_timeout(600), 600.0)

    def test_nan_inf_refused(self):
        for bad in (NAN, INF, -INF):
            with self.assertRaises(ValidationError) as ctx:
                validate_timeout(bad)
            self.assertEqual(ctx.exception.code, "invalid_timeout")

    def test_bool_and_types_refused(self):
        for bad in (True, False, None, "600", b"600", [600], (600,)):
            with self.assertRaises(ValidationError):
                validate_timeout(bad)

    def test_over_ceiling_refused(self):
        for bad in (3600.001, 3601, 10**9, 10**400):
            with self.assertRaises(ValidationError):
                validate_timeout(bad)

    def test_non_positive_refused(self):
        for bad in (0, 0.0, -1, -0.5):
            with self.assertRaises(ValidationError):
                validate_timeout(bad)

    def test_caller_cannot_widen_ceiling(self):
        for bad_max in (7200, INF, NAN, True, "3600", 0, -5):
            with self.assertRaises(ValidationError):
                validate_timeout(60, maximum=bad_max)
        self.assertEqual(validate_timeout(60, maximum=120), 60.0)
        with self.assertRaises(ValidationError):
            validate_timeout(121, maximum=120)

    def test_deadline_never_nan(self):
        self.assertEqual(make_deadline(100.0, 60), 160.0)
        for bad_now, bad_timeout in ((NAN, 60), (INF, 60), (True, 60),
                                     (100.0, NAN), (100.0, INF),
                                     (100.0, 10**9)):
            with self.assertRaises(ValidationError):
                make_deadline(bad_now, bad_timeout)
        self.assertEqual(remaining_s(160.0, 100.0), 60.0)
        self.assertEqual(remaining_s(160.0, 200.0), 0.0)
        with self.assertRaises(ValidationError):
            remaining_s(NAN, 100.0)


class CapTest(unittest.TestCase):
    def test_valid_caps(self):
        self.assertEqual(validate_cap(1, maximum=MAX_STREAM_BYTES), 1)
        self.assertEqual(
            validate_cap(MAX_STREAM_BYTES, maximum=MAX_STREAM_BYTES),
            MAX_STREAM_BYTES)

    def test_hostile_caps_refused(self):
        for bad in (NAN, INF, -INF, True, False, 1024.0, "1024", None,
                    0, -1, MAX_STREAM_BYTES + 1, 10**30):
            with self.assertRaises(ValidationError) as ctx:
                validate_cap(bad, maximum=MAX_STREAM_BYTES)
            self.assertEqual(ctx.exception.code, "invalid_output_cap")

    def test_spec_defaults_match_oracle(self):
        spec = ProcessSpec()
        self.assertEqual(spec.timeout_s, 600.0)
        self.assertEqual(spec.max_stdout_bytes, 8 * 1024**2)
        self.assertEqual(spec.max_stderr_bytes, 16 * 1024**2)
        self.assertEqual(spec.max_output_file_bytes, 8 * 1024**3)
        self.assertEqual(spec.max_input_bytes, 1024**2)

    def test_spec_refuses_hostile_fields(self):
        for kwargs in ({"timeout_s": NAN}, {"timeout_s": INF},
                       {"timeout_s": True}, {"timeout_s": 3601},
                       {"max_stdout_bytes": NAN},
                       {"max_stdout_bytes": True},
                       {"max_stderr_bytes": 65 * 1024**2},
                       {"max_output_file_bytes": 65 * 1024**3},
                       {"max_input_bytes": 0},
                       {"max_input_bytes": 17 * 1024**2}):
            with self.assertRaises(ValidationError):
                ProcessSpec(**kwargs)

    def test_presets_match_current_callers(self):
        probe = ProcessSpec.probe()
        self.assertEqual((probe.timeout_s, probe.max_stdout_bytes),
                         (10.0, 64 * 1024))
        with self.assertRaises(ValidationError):
            ProcessSpec.probe(timeout_s=NAN)
        self.assertEqual(ProcessSpec.mlt_render().timeout_s, 600.0)
        with self.assertRaises(ValidationError):
            ProcessSpec.mlt_render(timeout_s=10**9)
        craft = ProcessSpec.craft()
        self.assertEqual((craft.timeout_s, craft.max_stdout_bytes,
                          craft.max_stderr_bytes),
                         (120.0, 16 * 1024**2, 16 * 1024**2))
        with self.assertRaises(ValidationError):
            ProcessSpec.craft(max_output_bytes=True)
        with self.assertRaises(ValidationError):
            ProcessSpec.craft(max_output_bytes=10**12)

    def test_input_and_output_size(self):
        spec = ProcessSpec(max_input_bytes=4, max_output_file_bytes=10)
        self.assertEqual(check_input_size(None, spec), 0)
        self.assertEqual(check_input_size("éé", spec), 4)
        self.assertEqual(check_input_size(b"1234", spec), 4)
        with self.assertRaises(ValidationError) as ctx:
            check_input_size("12345", spec)
        self.assertEqual(ctx.exception.code, "input_too_large")
        for bad in (123, True, ["x"]):
            with self.assertRaises(ValidationError):
                check_input_size(bad, spec)
        self.assertEqual(check_output_size(0, spec), 0)
        self.assertEqual(check_output_size(10, spec), 10)
        for bad in (11, -1, NAN, True, 1.0):
            with self.assertRaises(ValidationError):
                check_output_size(bad, spec)


class WatchFilesTest(unittest.TestCase):
    def test_normalizes(self):
        spec = ProcessSpec()
        self.assertEqual(validate_watch_files(None, spec), ())
        self.assertEqual(
            validate_watch_files([("/job/out.mp4", 1024)], spec),
            (("/job/out.mp4", 1024),))

    def test_hostile_watch_files_refused(self):
        spec = ProcessSpec(max_output_file_bytes=100)
        for bad in ("out.mp4", [("/job/out.mp4",)],
                    [("/job/out.mp4", NAN)], [("/job/out.mp4", True)],
                    [("/job/out.mp4", 101)], [("", 10)],
                    [("/job/\x00out", 10)], [(123, 10)],
                    [("/job/a", 10), ("/job/a", 10)]):
            with self.assertRaises(ValidationError):
                validate_watch_files(bad, spec)


class EnvTest(unittest.TestCase):
    PARENT = {"PATH": "/usr/bin:/bin", "HOME": "/home/real",
              "OPENAI_API_KEY": "sentinelle", "LD_PRELOAD": "/tmp/evil.so",
              "MLT_REPOSITORY": "/tmp/evil", "LANG": "fr_FR.UTF-8",
              "PYTHONPATH": "/tmp/evil", "YOURCUT_TOKEN": "sentinelle"}

    def test_parent_secrets_and_hooks_dropped_home_not_inherited(self):
        env = build_child_env(dict(self.PARENT))
        self.assertEqual(env, {"PATH": "/usr/bin:/bin",
                               "LANG": "fr_FR.UTF-8"})

    def test_path_traps_sanitized_and_deduped(self):
        env = build_child_env(
            {"PATH": ".:/usr/bin::relative/bin:/usr/bin://srv/share:"
                     "/opt/bin"})
        self.assertEqual(env["PATH"], "/usr/bin:/opt/bin")

    def test_path_fallback_when_parent_path_unusable(self):
        self.assertEqual(build_child_env({"PATH": ".:relative"})["PATH"],
                         "/usr/bin:/bin")
        self.assertEqual(build_child_env({})["PATH"], "/usr/bin:/bin")
        with self.assertRaises(ValidationError):
            build_child_env({}, default_path=".:relative")

    def test_extra_allowlist_closed_values(self):
        env = build_child_env(dict(self.PARENT), extra={
            "HOME": "/job/home", "TMPDIR": "/job/tmp",
            "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy",
            "QT_QPA_PLATFORM": "offscreen", "LC_NUMERIC": "C",
            "PYTHONNOUSERSITE": "1",
            "BLENDER_USER_CONFIG": "/job/home/config",
            "BLENDER_USER_SCRIPTS": "/job/home/scripts"})
        self.assertEqual(env["HOME"], "/job/home")
        self.assertEqual(env["QT_QPA_PLATFORM"], "offscreen")
        self.assertEqual(build_child_env(
            {}, extra={"TZ": "Europe/Brussels"})["TZ"],
            "Europe/Brussels")
        with self.assertRaises(ValidationError):
            build_child_env({}, extra={"TZ": "../../etc/passwd"})
        for bad_extra in ({"SDL_VIDEODRIVER": "x11"},
                          {"QT_QPA_PLATFORM": "xcb"},
                          {"PYTHONNOUSERSITE": "0"},
                          {"LC_NUMERIC": "fr_FR.UTF-8"},
                          {"LANG": "fr FR; rm -rf"}):
            with self.assertRaises(ValidationError) as ctx:
                build_child_env({}, extra=bad_extra)
            self.assertEqual(ctx.exception.code, "env_extra_value_refused")

    def test_extra_hooks_and_secrets_refused_not_ignored(self):
        for name in ("LD_PRELOAD", "DYLD_INSERT_LIBRARIES",
                     "MLT_REPOSITORY", "FREI0R_PATH", "QT_PLUGIN_PATH",
                     "PYTHONPATH", "NODE_OPTIONS", "OPENAI_API_KEY",
                     "SOME_TOKEN", "MY_SECRET", "home", "Ld_Preload"):
            with self.assertRaises(ValidationError) as ctx:
                build_child_env({}, extra={name: "/tmp/evil"})
            self.assertIn(ctx.exception.code,
                          ("env_extra_forbidden",
                           "env_extra_not_allowlisted"))

    def test_extra_unknown_key_refused(self):
        with self.assertRaises(ValidationError) as ctx:
            build_child_env({}, extra={"A": "1"})
        self.assertEqual(ctx.exception.code, "env_extra_not_allowlisted")

    def test_job_dirs_must_be_absolute_non_root(self):
        for bad in ("relative/home", "~/home", "/", "/job/../etc",
                    "//srv/home", "/job/home "):
            with self.assertRaises(ValidationError):
                build_child_env({}, extra={"HOME": bad})
        self.assertEqual(
            build_child_env({}, extra={"HOME": "/job//home/"})["HOME"],
            "/job/home")

    def test_extra_path_sanitized(self):
        env = build_child_env({}, extra={"PATH": ".:/job/bin:/usr/bin"})
        self.assertEqual(env["PATH"], "/job/bin:/usr/bin")
        with self.assertRaises(ValidationError):
            build_child_env({}, extra={"PATH": ".:relative"})

    def test_invalid_parent_and_values(self):
        for bad_parent in (None, [], "PATH=/bin"):
            with self.assertRaises(ValidationError):
                build_child_env(bad_parent)
        for bad_extra in ({"HOME": 123}, {"HOME": ""},
                          {"HOME": "/job/\x00home"}, {"1BAD": "x"},
                          ["HOME=/job"]):
            with self.assertRaises(ValidationError):
                build_child_env({}, extra=bad_extra)

    def test_windows_parent(self):
        env = build_child_env({
            "PATH": r"C:\Windows\system32;.;relative;C:\Tools",
            "SYSTEMROOT": r"C:\Windows", "HOME": r"C:\Users\real",
            "SECRET": "sentinelle"})
        self.assertEqual(env["PATH"],
                         r"C:\Windows\system32;C:\Tools")
        self.assertEqual(env["SystemRoot"], r"C:\Windows")
        self.assertNotIn("HOME", env)
        self.assertNotIn("SECRET", env)


class StreamCapsTest(unittest.TestCase):
    def test_under_caps_keeps_everything(self):
        caps = StreamCaps(ProcessSpec(max_stdout_bytes=10,
                                      max_stderr_bytes=5))
        caps.feed("stdout", b"12345")
        caps.feed("stdout", bytearray(b"67890"))
        caps.feed("stderr", memoryview(b"err"))
        self.assertEqual(caps.kept("stdout"), b"1234567890")
        self.assertEqual(caps.total("stderr"), 3)
        self.assertIsNone(caps.overflow_stream)

    def test_overflow_signalled_at_faulty_chunk_memory_bounded(self):
        caps = StreamCaps(ProcessSpec(max_stdout_bytes=10))
        caps.feed("stdout", b"123456")
        with self.assertRaises(ValidationError) as ctx:
            caps.feed("stdout", b"78901")
        self.assertEqual(ctx.exception.code, "output_too_large")
        self.assertEqual(caps.overflow_stream, "stdout")
        self.assertEqual(len(caps.kept("stdout")), 10)
        self.assertEqual(caps.total("stdout"), 11)
        with self.assertRaises(ValidationError):  # état terminal
            caps.feed("stderr", b"x")

    def test_single_giant_chunk_kept_bounded(self):
        caps = StreamCaps(ProcessSpec(max_stderr_bytes=1024))
        with self.assertRaises(ValidationError):
            caps.feed("stderr", b"x" * (10 * 1024**2))
        self.assertEqual(len(caps.kept("stderr")), 1024)

    def test_invalid_stream_or_chunk(self):
        caps = StreamCaps(ProcessSpec())
        for stream, chunk in (("stdin", b"x"), ("stdout", "texte"),
                              ("stdout", 123), (None, b"x")):
            with self.assertRaises(ValidationError):
                caps.feed(stream, chunk)
        with self.assertRaises(ValidationError):
            StreamCaps(spec=None)


class RunRequestTest(unittest.TestCase):
    def test_full_preflight(self):
        run = validate_run_request(
            parent_env={"PATH": "/usr/bin:.", "API_KEY": "sentinelle"},
            spec=ProcessSpec.mlt_render(),
            env_extra={"HOME": "/job/home",
                       "SDL_VIDEODRIVER": "dummy"},
            input_payload="{}",
            watch_files=[("/job/out.mp4", 8 * 1024**3)])
        self.assertEqual(run.spec.timeout_s, 600.0)
        self.assertEqual(run.env["PATH"], "/usr/bin")
        self.assertNotIn("API_KEY", run.env)
        self.assertEqual(run.input_bytes, 2)
        self.assertEqual(run.watch_files,
                         (("/job/out.mp4", 8 * 1024**3),))

    def test_timeout_override_revalidated(self):
        run = validate_run_request(parent_env={}, timeout_s=30)
        self.assertEqual(run.spec.timeout_s, 30.0)
        for bad in (NAN, INF, True, 3601, 0):
            with self.assertRaises(ValidationError):
                validate_run_request(parent_env={}, timeout_s=bad)

    def test_no_attacker_value_echoed(self):
        sentinel = "SENTINELLE-NE-PAS-RECOPLIER"
        try:
            build_child_env({}, extra={"OPENAI_API_KEY": sentinel})
            self.fail("aurait dû refuser")
        except ValidationError as exc:
            self.assertNotIn(sentinel, str(exc))
            self.assertNotIn("OPENAI_API_KEY", str(exc))


if __name__ == "__main__":
    unittest.main()
