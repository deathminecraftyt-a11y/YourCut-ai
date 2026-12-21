"""Tests hostiles du prototype G1 v2 (logique pure, aucun processus).

Reprend les refus v1 (timeout NaN/inf/booléen/>3600, env allowlist,
plafonds entiers, drain borné) et prouve la fermeture des six écarts
QA ``qa-g1-processus.md`` §4 : parent TEMP/TMPDIR/TZ/COMSPEC validés,
``extra`` type strict, ``validate_cap`` non élargissable,
``watch_files`` sans ``../`` ni racine, TZ/LANG/PATH normalisés,
entiers géants sans ``OverflowError``.
"""
import unittest

from .validation import (
    MAX_CAP_BYTES, MAX_STREAM_BYTES, MAX_TIMEOUT_S, ProcessSpec,
    StreamCaps, ValidationError, build_child_env, check_input_size,
    check_output_size, make_deadline, remaining_s, validate_cap,
    validate_run_request, validate_timeout, validate_watch_files,
)

NAN = float("nan")
INF = float("inf")
HUGE = 10**400


class TimeoutTest(unittest.TestCase):
    def test_valid_bounds(self):
        self.assertEqual(validate_timeout(1), 1.0)
        self.assertEqual(validate_timeout(3600), MAX_TIMEOUT_S)

    def test_hostile_refused(self):
        for bad in (NAN, INF, -INF, True, False, None, "600", 0, -1,
                    3600.001, 10**9, HUGE):
            with self.assertRaises(ValidationError) as ctx:
                validate_timeout(bad)
            self.assertEqual(ctx.exception.code, "invalid_timeout")

    def test_caller_cannot_widen_ceiling(self):
        for bad_max in (7200, INF, NAN, True, "3600", 0, -5, HUGE):
            with self.assertRaises(ValidationError):
                validate_timeout(60, maximum=bad_max)
        self.assertEqual(validate_timeout(60, maximum=120), 60.0)

    def test_deadline_and_remaining_never_overflow(self):
        self.assertEqual(make_deadline(100.0, 60), 160.0)
        # now = float max : la somme s'arrondit à float max, finie,
        # jamais inf (borne non désactivée silencieusement).
        import math
        self.assertTrue(math.isfinite(
            make_deadline(1.7976931348623157e308, 3600)))
        for bad in (HUGE, NAN, INF, True):
            with self.assertRaises(ValidationError):
                make_deadline(bad, 60)
            with self.assertRaises(ValidationError):
                remaining_s(bad, 0)
            with self.assertRaises(ValidationError):
                remaining_s(0, bad)
        with self.assertRaises(ValidationError):  # différence -> inf
            remaining_s(1e308, -1e308)
        self.assertEqual(remaining_s(160.0, 200.0), 0.0)


class CapTest(unittest.TestCase):
    def test_valid_caps(self):
        self.assertEqual(validate_cap(1, maximum=MAX_STREAM_BYTES), 1)
        self.assertEqual(validate_cap(MAX_CAP_BYTES,
                                      maximum=MAX_CAP_BYTES),
                         MAX_CAP_BYTES)

    def test_ceiling_not_widenable_by_caller(self):
        # Écart QA §4.3 : maximum hostile au-delà de 64 Gio refusé.
        for bad_max in (10**12, MAX_CAP_BYTES + 1, HUGE, NAN, INF,
                        True, 1024.0, "1024", 0, -1):
            with self.assertRaises(ValidationError) as ctx:
                validate_cap(1024, maximum=bad_max)
            self.assertEqual(ctx.exception.code, "invalid_output_cap")
        with self.assertRaises(ValidationError):
            validate_cap(10**12, maximum=10**12)

    def test_hostile_values_refused_without_overflow(self):
        for bad in (NAN, INF, True, 1024.0, "1024", None, 0, -1,
                    MAX_STREAM_BYTES + 1, HUGE):
            with self.assertRaises(ValidationError):
                validate_cap(bad, maximum=MAX_STREAM_BYTES)

    def test_spec_defaults_presets_and_hostile_fields(self):
        spec = ProcessSpec()
        self.assertEqual((spec.timeout_s, spec.max_stdout_bytes,
                          spec.max_stderr_bytes,
                          spec.max_output_file_bytes,
                          spec.max_input_bytes),
                         (600.0, 8 * 1024**2, 16 * 1024**2,
                          8 * 1024**3, 1024**2))
        self.assertEqual(ProcessSpec.probe().max_stdout_bytes, 64 * 1024)
        self.assertEqual(ProcessSpec.mlt_render().timeout_s, 600.0)
        self.assertEqual(ProcessSpec.craft().max_stdout_bytes,
                         16 * 1024**2)
        for kwargs in ({"timeout_s": NAN}, {"timeout_s": HUGE},
                       {"max_stdout_bytes": HUGE},
                       {"max_stderr_bytes": 65 * 1024**2},
                       {"max_output_file_bytes": 65 * 1024**3},
                       {"max_input_bytes": 17 * 1024**2}):
            with self.assertRaises(ValidationError):
                ProcessSpec(**kwargs)
        with self.assertRaises(ValidationError):
            ProcessSpec.craft(max_output_bytes=10**12)

    def test_input_and_output_size_huge(self):
        spec = ProcessSpec(max_input_bytes=4, max_output_file_bytes=10)
        self.assertEqual(check_input_size("éé", spec), 4)
        self.assertEqual(check_output_size(10, spec), 10)
        with self.assertRaises(ValidationError) as ctx:
            check_output_size(HUGE, spec)  # pas d'OverflowError
        self.assertEqual(ctx.exception.code, "output_too_large")
        for bad_spec in (None, {}, "spec"):
            with self.assertRaises(ValidationError):
                check_output_size(1, bad_spec)
            with self.assertRaises(ValidationError):
                check_input_size(b"x", bad_spec)
        with self.assertRaises(ValidationError):  # surrogate isolé
            check_input_size("\ud800", spec)


class WatchFilesTest(unittest.TestCase):
    def test_normalizes_absolute(self):
        spec = ProcessSpec()
        self.assertEqual(validate_watch_files(None, spec), ())
        self.assertEqual(
            validate_watch_files([("/job//out.mp4", 1024),
                                  (r"C:\job\out2.mp4", 1024)], spec),
            (("/job/out.mp4", 1024), (r"C:\job\out2.mp4", 1024)))

    def test_relative_parent_and_root_refused(self):
        # Écart QA §4.4 : ../, relatif et racine refusés.
        spec = ProcessSpec(max_output_file_bytes=100)
        for bad_path in ("../out.mp4", "..\\out.mp4", "out.mp4",
                         "./out.mp4", "/", "/.", "C:\\", "C:out.mp4",
                         "~/out.mp4", "//srv/out.mp4",
                         "/job/../etc/out.mp4", r"C:\job\..\out.mp4",
                         "/job/..\\out.mp4", "", " /job/out.mp4",
                         "/job/\x00out", 123, None):
            with self.assertRaises(ValidationError) as ctx:
                validate_watch_files([(bad_path, 10)], spec)
            self.assertEqual(ctx.exception.code, "invalid_watch_files")

    def test_hostile_entries_refused(self):
        spec = ProcessSpec(max_output_file_bytes=100)
        for bad in ("out.mp4", {}, [("/job/out.mp4",)],
                    [("/job/out.mp4", NAN)], [("/job/out.mp4", True)],
                    [("/job/out.mp4", 101)], [("/job/out.mp4", HUGE)],
                    # Doublon après normalisation.
                    [("/job//a", 10), ("/job/a", 10)]):
            with self.assertRaises(ValidationError):
                validate_watch_files(bad, spec)
        with self.assertRaises(ValidationError):
            validate_watch_files([], spec=None)


class ParentEnvTest(unittest.TestCase):
    """Écart QA §4.1 : parent validé/normalisé, invalide abandonné."""

    def test_parent_temp_dirs_validated(self):
        env = build_child_env({
            "PATH": "/usr/bin", "TMPDIR": "relative/tmp",
            "TEMP": "../../tmp", "TMP": "/job/../etc"})
        for name in ("TMPDIR", "TEMP", "TMP"):
            self.assertNotIn(name, env)
        env = build_child_env({"PATH": "/usr/bin",
                               "TMPDIR": "/var//tmp/",
                               "TEMP": r"C:\Users\job\AppData\Local\Temp"})
        self.assertEqual(env["TMPDIR"], "/var/tmp")
        self.assertEqual(env["TEMP"],
                         r"C:\Users\job\AppData\Local\Temp")
        # Racine et UNC abandonnés aussi.
        env = build_child_env({"PATH": "/usr/bin", "TMPDIR": "/",
                               "TEMP": r"\\srv\tmp"})
        self.assertNotIn("TMPDIR", env)
        self.assertNotIn("TEMP", env)

    def test_parent_tz_lang_validated(self):
        env = build_child_env({"PATH": "/usr/bin", "TZ": ":/etc/shadow",
                               "LANG": "../../etc",
                               "LC_ALL": "..", "LC_CTYPE": "fr FR"})
        for name in ("TZ", "LANG", "LC_ALL", "LC_CTYPE"):
            self.assertNotIn(name, env)
        env = build_child_env({"PATH": "/usr/bin",
                               "TZ": "Europe/Brussels",
                               "LANG": "fr_FR.utf8"})
        self.assertEqual(env["TZ"], "Europe/Brussels")
        self.assertEqual(env["LANG"], "fr_FR.UTF-8")  # normalisé

    def test_parent_comspec_pathext_systemroot_validated(self):
        env = build_child_env({
            "PATH": r"C:\Windows\system32", "SystemRoot": r"C:\Windows",
            "COMSPEC": r"\\srv\evil.exe", "PATHEXT": ".EXE;.CMD"})
        self.assertNotIn("COMSPEC", env)  # UNC abandonné
        self.assertEqual(env["PATHEXT"], ".EXE;.CMD")
        self.assertEqual(env["SystemRoot"], r"C:\Windows")
        env = build_child_env({
            "PATH": r"C:\Windows\system32", "SystemRoot": "relative",
            "SYSTEMROOT": r"c:\Windows", "WINDIR": r"C:\Windows\..",
            "COMSPEC": r"c:\Windows\system32\cmd.exe",
            "PATHEXT": ".exe;evil;.cmd;.EXE;..\\x"})
        # SystemRoot invalide abandonné, SYSTEMROOT valide gardé.
        self.assertEqual(env["SystemRoot"], r"C:\Windows")
        self.assertNotIn("WINDIR", env)
        self.assertEqual(env["COMSPEC"], r"C:\Windows\system32\cmd.exe")
        self.assertEqual(env["PATHEXT"], ".EXE;.CMD")  # normalisé/dédup
        # COMSPEC vers autre chose que cmd.exe : abandonné.
        env = build_child_env({
            "PATH": r"C:\Windows", "SystemRoot": r"C:\Windows",
            "COMSPEC": r"C:\evil\evil.exe"})
        self.assertNotIn("COMSPEC", env)

    def test_parent_secrets_hooks_home_dropped(self):
        env = build_child_env({
            "PATH": "/usr/bin:/bin", "HOME": "/home/real",
            "OPENAI_API_KEY": "sentinelle", "LD_PRELOAD": "/tmp/evil.so",
            "MLT_REPOSITORY": "/tmp/evil", "LANG": "fr_FR.UTF-8"})
        self.assertEqual(env, {"PATH": "/usr/bin:/bin",
                               "LANG": "fr_FR.UTF-8"})

    def test_parent_surrogate_and_bad_types_dropped(self):
        env = build_child_env({"PATH": "/usr/bin", "TMPDIR": "/job/\ud800",
                               "LANG": 123, "TZ": None})
        self.assertEqual(env, {"PATH": "/usr/bin"})


class ExtraEnvTest(unittest.TestCase):
    def test_extra_type_strict(self):
        # Écart QA §4.2 : falsy non-dict refusé, pas ignoré.
        for bad in ([], "", 0, False, ["HOME=/job"], "HOME=/job", 123):
            with self.assertRaises(ValidationError) as ctx:
                build_child_env({}, extra=bad)
            self.assertEqual(ctx.exception.code, "invalid_environment")
        self.assertEqual(build_child_env({}, extra={})["PATH"],
                         "/usr/bin:/bin")
        self.assertEqual(build_child_env({}, extra=None)["PATH"],
                         "/usr/bin:/bin")
        with self.assertRaises(ValidationError):
            validate_run_request(parent_env={}, env_extra=[])

    def test_extra_allowlist_and_closed_values(self):
        env = build_child_env({}, extra={
            "HOME": "/job/home", "TMPDIR": "/job/tmp",
            "SDL_VIDEODRIVER": "dummy", "QT_QPA_PLATFORM": "offscreen",
            "LC_NUMERIC": "C", "PYTHONNOUSERSITE": "1"})
        self.assertEqual(env["HOME"], "/job/home")
        for bad_extra in ({"SDL_VIDEODRIVER": "x11"},
                          {"PYTHONNOUSERSITE": "0"},
                          {"LC_NUMERIC": "fr_FR.UTF-8"}):
            with self.assertRaises(ValidationError) as ctx:
                build_child_env({}, extra=bad_extra)
            self.assertEqual(ctx.exception.code,
                             "env_extra_value_refused")

    def test_extra_hooks_secrets_unknown_refused(self):
        for name in ("LD_PRELOAD", "MLT_REPOSITORY", "PYTHONPATH",
                     "OPENAI_API_KEY", "SOME_TOKEN", "home",
                     "Ld_Preload", "COMSPEC", "A"):
            with self.assertRaises(ValidationError) as ctx:
                build_child_env({}, extra={name: "/tmp/evil"})
            self.assertIn(ctx.exception.code,
                          ("env_extra_forbidden",
                           "env_extra_not_allowlisted"))

    def test_extra_group_drops_parent_siblings(self):
        env = build_child_env(
            {"PATH": "/usr/bin", "TEMP": "/var/tmp", "TMP": "/var/tmp",
             "LC_ALL": "fr_FR.UTF-8"},
            extra={"TMPDIR": "/job/tmp", "LANG": "C"})
        self.assertEqual(env["TMPDIR"], "/job/tmp")
        self.assertNotIn("TEMP", env)
        self.assertNotIn("TMP", env)
        self.assertEqual(env["LANG"], "C")
        self.assertNotIn("LC_ALL", env)

    def test_extra_job_dirs_absolute_non_root(self):
        for bad in ("relative/home", "~/home", "/", "/job/../etc",
                    "//srv/home", "/job/home ", "/job/\ud800"):
            with self.assertRaises(ValidationError):
                build_child_env({}, extra={"HOME": bad})
        self.assertEqual(
            build_child_env({}, extra={"HOME": "/job//home/"})["HOME"],
            "/job/home")


class TzLangPathNormalizationTest(unittest.TestCase):
    """Écart QA §4.5/§4.6 : formes fermées et normalisation."""

    def test_tz_closed_forms(self):
        for good in ("UTC", "GMT", "Etc/UTC", "Etc/GMT+2", "Etc/GMT-14",
                     "Europe/Brussels", "America/Port-au-Prince",
                     "America/North_Dakota/New_Salem"):
            self.assertEqual(
                build_child_env({}, extra={"TZ": good})["TZ"], good)
        for bad in ("/etc/shadow", ":/etc/shadow", "../../etc",
                    "europe/brussels", "Brussels", "CET-1CEST,M3.5.0",
                    "Europe/Brussels/Extra/Deep", "UTC+01:00", "..",
                    "Etc/GMT+13", "Etc/GMT-15", "Etc/NimporteQuoi"):
            with self.assertRaises(ValidationError) as ctx:
                build_child_env({}, extra={"TZ": bad})
            self.assertEqual(ctx.exception.code,
                             "env_extra_value_refused")

    def test_lang_closed_forms_normalized(self):
        cases = {"C": "C", "POSIX": "POSIX", "C.utf8": "C.UTF-8",
                 "fr_FR.UTF-8": "fr_FR.UTF-8",
                 "fr_FR.utf8": "fr_FR.UTF-8",
                 "en_US.UTF-8@euro": "en_US.UTF-8@euro",
                 "fr": "fr", "de_DE.ISO-8859-1": "de_DE.ISO-8859-1"}
        for raw, expected in cases.items():
            self.assertEqual(
                build_child_env({}, extra={"LANG": raw})["LANG"], expected)
        for bad in ("..", "../../etc", "fr FR; rm -rf", "fr_fr.UTF-8",
                    "FR_FR.UTF-8", "fr_FR..UTF-8", "fr_FR.UTF-8@"):
            with self.assertRaises(ValidationError):
                build_child_env({}, extra={"LANG": bad})

    def test_path_dotdot_root_and_slashes_normalized(self):
        env = build_child_env({"PATH": "/usr/bin/../evil:/bin:/:"
                                       "/opt//bin/:/bin:.:relative:"
                                       "//srv/share:~/bin"})
        # Entrée .. retirée (pas résolue en /usr/evil), racine retirée,
        # // et slash final repliés, doublons retirés.
        self.assertEqual(env["PATH"], "/bin:/opt/bin")
        env = build_child_env({}, extra={"PATH": "/job/../evil:/job/bin"})
        self.assertEqual(env["PATH"], "/job/bin")
        with self.assertRaises(ValidationError):
            build_child_env({}, extra={"PATH": "/usr/bin/../evil"})

    def test_path_windows_dedupe_case_insensitive(self):
        env = build_child_env({
            "PATH": r"C:\Windows\system32;c:\windows\SYSTEM32;C:\Tools\..;"
                    r"C:\Tools", "SystemRoot": r"C:\Windows"})
        self.assertEqual(env["PATH"], r"C:\Windows\system32;C:\Tools")

    def test_default_path_validated_even_if_unused(self):
        with self.assertRaises(ValidationError):
            build_child_env({"PATH": "/usr/bin"},
                            default_path=".:relative")
        self.assertEqual(build_child_env({"PATH": ".:relative"})["PATH"],
                         "/usr/bin:/bin")


class StreamCapsTest(unittest.TestCase):
    def test_bounded_terminal_and_giant_chunk(self):
        caps = StreamCaps(ProcessSpec(max_stdout_bytes=10))
        caps.feed("stdout", b"123456")
        with self.assertRaises(ValidationError) as ctx:
            caps.feed("stdout", b"78901")
        self.assertEqual(ctx.exception.code, "output_too_large")
        self.assertEqual(len(caps.kept("stdout")), 10)
        with self.assertRaises(ValidationError):
            caps.feed("stderr", b"x")
        caps = StreamCaps(ProcessSpec(max_stderr_bytes=1024))
        with self.assertRaises(ValidationError):
            caps.feed("stderr", b"x" * (10 * 1024**2))
        self.assertEqual(len(caps.kept("stderr")), 1024)

    def test_invalid_stream_or_chunk(self):
        caps = StreamCaps(ProcessSpec())
        for stream, chunk in (("stdin", b"x"), ("stdout", "texte"),
                              (None, b"x"), (["stdout"], b"x")):
            with self.assertRaises(ValidationError):
                caps.feed(stream, chunk)
        with self.assertRaises(ValidationError):
            StreamCaps(spec=None)


class RunRequestTest(unittest.TestCase):
    def test_full_preflight(self):
        run = validate_run_request(
            parent_env={"PATH": "/usr/bin:.", "API_KEY": "sentinelle",
                        "TMPDIR": "relative/tmp", "TZ": ":/etc/shadow"},
            spec=ProcessSpec.mlt_render(),
            env_extra={"HOME": "/job/home", "TMPDIR": "/job/tmp",
                       "SDL_VIDEODRIVER": "dummy"},
            input_payload="{}",
            watch_files=[("/job/out.mp4", 8 * 1024**3)])
        self.assertEqual(run.spec.timeout_s, 600.0)
        self.assertEqual(run.env["PATH"], "/usr/bin")
        self.assertEqual(run.env["TMPDIR"], "/job/tmp")
        self.assertNotIn("API_KEY", run.env)
        self.assertNotIn("TZ", run.env)
        self.assertEqual(run.watch_files,
                         (("/job/out.mp4", 8 * 1024**3),))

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
