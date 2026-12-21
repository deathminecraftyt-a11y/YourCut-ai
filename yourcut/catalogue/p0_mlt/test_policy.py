"""Tests hostiles de la politique P0 MLT/processus (logique pure).

Aucun processus, aucun disque, aucun environnement réel : ``realpath``
et l'environnement parent sont injectés.

  python3 -m unittest yourcut.catalogue.p0_mlt.test_policy -v
"""
import math
import unittest

from yourcut.catalogue.p0_mlt import (
    PolicyError, ProcessLimits, StreamCap, check_output_size,
    confine_resource, is_expired, make_deadline, minimal_env,
    remaining_s, resolve_asset, validate_argv, validate_asset_id,
    validate_assets_root, validate_output_name, validate_registry,
    validate_resource_ref, validate_timeout,
)

ROOT = "/srv/yourcut/assets"


class AssetIdTest(unittest.TestCase):
    def test_valid_ids(self):
        for value in ("clip1", "A", "a-b_c9", "x" * 128):
            self.assertEqual(validate_asset_id(value), value)

    def test_hostile_ids_refused_without_echo(self):
        for value in ("", "../etc/passwd", "/etc/passwd", "a/b", "a\\b",
                      "a.mp4", "-x", "_x", "x" * 129, "a b", "a\x00b",
                      "http://evil/x", None, 42, b"clip1"):
            with self.assertRaises(PolicyError) as ctx:
                validate_asset_id(value)
            self.assertEqual(ctx.exception.code, "invalid_asset_id")
            if isinstance(value, str) and value:
                self.assertNotIn(value, str(ctx.exception))

    def test_output_name(self):
        self.assertEqual(validate_output_name("demo-1"), "demo-1")
        for value in ("", "../demo", "demo.mp4", "CON", "nul", "com1",
                      "a/b", "-demo"):
            with self.assertRaises(PolicyError):
                validate_output_name(value)


class RootTest(unittest.TestCase):
    def test_valid_roots_normalized(self):
        self.assertEqual(validate_assets_root(ROOT + "/"), ROOT)
        self.assertEqual(validate_assets_root("/srv/./yourcut/../assets"),
                         "/srv/assets")
        self.assertEqual(validate_assets_root("C:/yourcut/assets"),
                         "C:/yourcut/assets")

    def test_broad_or_relative_roots_refused(self):
        for value in ("/", "", "assets", "./assets", "../assets", "~",
                      "~/assets", "//server/share", "/srv/../..",
                      "http://evil", "/srv/assets ", "/srv/as\x00sets",
                      None):
            with self.assertRaises(PolicyError):
                validate_assets_root(value)


class ResourceRefTest(unittest.TestCase):
    def test_media_resources_accepted(self):
        for value in ("a.mp4", "sub/dir/clip.MOV", "/srv/assets/a.wav",
                      "C:/assets/a.png", "clip-1.webm"):
            self.assertEqual(validate_resource_ref(value), value)

    def test_every_protocol_refused(self):
        for scheme in ("http", "https", "ftp", "rtsp", "rtmp", "srt",
                       "tcp", "udp", "file", "concat", "pipe", "subfile",
                       "crypto", "data", "fd", "lavf", "hls", "invented"):
            with self.assertRaises(PolicyError) as ctx:
                validate_resource_ref(f"{scheme}://evil.example/a.mp4")
            self.assertEqual(ctx.exception.code, "protocol_refused", scheme)
        for value in ("concat:a.mp4|b.mp4", "pipe:0", "C:relative.mp4",
                      "a:b.mp4"):
            with self.assertRaises(PolicyError):
                validate_resource_ref(value)

    def test_unc_backslash_query_fragment_option_refused(self):
        for value in ("//server/share/a.mp4", "\\\\server\\a.mp4",
                      "sub\\a.mp4", "a.mp4?token=1", "a.mp4#frag",
                      "-i", "-", "~/a.mp4", "a.mp4 ", " a.mp4",
                      "a\nb.mp4", "a\x00.mp4", ""):
            with self.assertRaises(PolicyError):
                validate_resource_ref(value)

    def test_nested_and_non_media_extensions_refused(self):
        for value in ("list.m3u8", "proj.mlt", "proj.kdenlive",
                      "script.ffconcat", ".env", "secret.env", "key.pem",
                      "notes.txt", "data.json", "noext", "a.mp4.exe",
                      "archive.zip"):
            with self.assertRaises(PolicyError):
                validate_resource_ref(value)

    def test_host_may_widen_allowlist_not_caller_input(self):
        self.assertEqual(
            validate_resource_ref("a.xyz",
                                  allowed_extensions=frozenset({".xyz"})),
            "a.xyz")
        # Même élargie, une playlist imbriquée reste refusée.
        with self.assertRaises(PolicyError):
            validate_resource_ref("a.m3u8",
                                  allowed_extensions=frozenset({".m3u8"}))


class ConfineTest(unittest.TestCase):
    def test_relative_and_absolute_inside(self):
        self.assertEqual(confine_resource(ROOT, "sub/a.mp4"),
                         ROOT + "/sub/a.mp4")
        self.assertEqual(confine_resource(ROOT, ROOT + "/a.mp4"),
                         ROOT + "/a.mp4")
        self.assertEqual(confine_resource(ROOT, "sub/../a.mp4"),
                         ROOT + "/a.mp4")

    def test_escapes_refused(self):
        for value in ("../secret.mp4", "sub/../../secret.mp4",
                      "/etc/passwd.mp4", "/srv/yourcut/assets2/a.mp4",
                      "/srv/yourcut/a.mp4"):
            with self.assertRaises(PolicyError) as ctx:
                confine_resource(ROOT, value)
            self.assertEqual(ctx.exception.code, "resource_escapes_root")

    def test_root_itself_is_not_a_resource(self):
        with self.assertRaises(PolicyError):
            confine_resource(ROOT, ROOT + "/x/../a.mp4".replace(
                "x/../a.mp4", ".mp4"))  # ROOT/.mp4 : extension refusée
        with self.assertRaises(PolicyError):
            confine_resource(ROOT, "../assets")  # pas d'extension média

    def test_symlink_escape_refused_via_injected_realpath(self):
        def fake_realpath(path):
            return {ROOT: ROOT,
                    ROOT + "/link.mp4": "/etc/secret.mp4"}.get(path, path)
        with self.assertRaises(PolicyError) as ctx:
            confine_resource(ROOT, "link.mp4", realpath=fake_realpath)
        self.assertEqual(ctx.exception.code, "resource_escapes_root")

    def test_symlinked_root_and_target_inside_real_root(self):
        def fake_realpath(path):
            return path.replace(ROOT, "/mnt/real-assets", 1)
        self.assertEqual(
            confine_resource(ROOT, "a.mp4", realpath=fake_realpath),
            "/mnt/real-assets/a.mp4")

    def test_realpath_failure_is_fail_closed(self):
        def boom(path):
            raise OSError("nope")
        with self.assertRaises(PolicyError):
            confine_resource(ROOT, "a.mp4", realpath=boom)


class RegistryTest(unittest.TestCase):
    def test_resolve_asset_id_only(self):
        registry = {"clip1": "sub/a.mp4", "voice-2": "b.wav"}
        self.assertEqual(resolve_asset("clip1", registry, ROOT),
                         ROOT + "/sub/a.mp4")
        self.assertEqual(validate_registry(registry, ROOT),
                         {"clip1": ROOT + "/sub/a.mp4",
                          "voice-2": ROOT + "/b.wav"})

    def test_unknown_and_path_as_id_refused(self):
        registry = {"clip1": "a.mp4"}
        for asset_id in ("ghost", "../a.mp4", "/srv/yourcut/assets/a.mp4"):
            with self.assertRaises(PolicyError):
                resolve_asset(asset_id, registry, ROOT)

    def test_compromised_registry_entries_refused(self):
        for entry in ("/etc/secret.mp4", "../secret.mp4",
                      "http://evil/a.mp4", "file:///etc/a.mp4",
                      "//server/a.mp4", "~/a.mp4", "-a.mp4", "a.m3u8",
                      "", None, 42):
            with self.assertRaises(PolicyError, msg=repr(entry)):
                resolve_asset("clip1", {"clip1": entry}, ROOT)

    def test_registry_all_or_nothing_and_bounded(self):
        with self.assertRaises(PolicyError):
            validate_registry({"ok": "a.mp4", "bad": "../b.mp4"}, ROOT)
        with self.assertRaises(PolicyError):
            validate_registry({f"a{i}": "a.mp4" for i in range(3)}, ROOT,
                              max_entries=2)
        with self.assertRaises(PolicyError):
            validate_registry([("clip1", "a.mp4")], ROOT)


class MinimalEnvTest(unittest.TestCase):
    PARENT = {
        "PATH": "/usr/bin:.:relative/bin:/bin:/usr/bin::",
        "HOME": "/home/user", "LANG": "fr_BE.UTF-8", "TZ": "Europe/Brussels",
        "OPENAI_API_KEY": "sk-secret", "AWS_SECRET_ACCESS_KEY": "x",
        "LD_PRELOAD": "/evil.so", "DYLD_INSERT_LIBRARIES": "/evil.dylib",
        "MLT_REPOSITORY": "/evil/mlt", "FREI0R_PATH": "/evil",
        "PYTHONPATH": "/evil", "QT_PLUGIN_PATH": "/evil",
        "YOURCUT_DEVICE_TOKEN": "secret", "http_proxy": "http://evil",
    }

    def test_secrets_hooks_and_home_not_inherited(self):
        env = minimal_env(dict(self.PARENT))
        self.assertEqual(env["PATH"], "/usr/bin:/bin")  # . et relatif jetés
        self.assertEqual(env["LANG"], "fr_BE.UTF-8")
        for name in ("HOME", "OPENAI_API_KEY", "AWS_SECRET_ACCESS_KEY",
                     "LD_PRELOAD", "DYLD_INSERT_LIBRARIES",
                     "MLT_REPOSITORY", "FREI0R_PATH", "PYTHONPATH",
                     "QT_PLUGIN_PATH", "YOURCUT_DEVICE_TOKEN", "http_proxy"):
            self.assertNotIn(name, env)

    def test_host_forced_job_home_and_headless_switches(self):
        env = minimal_env(dict(self.PARENT), extra={
            "HOME": "/srv/yourcut/job/home", "TMPDIR": "/srv/yourcut/job/tmp",
            "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy",
            "QT_QPA_PLATFORM": "offscreen", "LC_NUMERIC": "C",
            "PYTHONNOUSERSITE": "1",
            "BLENDER_USER_CONFIG": "/srv/yourcut/job/home/config",
        })
        self.assertEqual(env["HOME"], "/srv/yourcut/job/home")
        self.assertEqual(env["QT_QPA_PLATFORM"], "offscreen")

    def test_extra_hooks_secrets_and_unknown_keys_refused(self):
        for extra in ({"LD_PRELOAD": "/evil.so"},
                      {"MLT_REPOSITORY": "/evil"},
                      {"PYTHONPATH": "/evil"},
                      {"API_KEY": "x"}, {"DEVICE_TOKEN": "x"},
                      {"YOURCUT_ROOT": "/srv"}, {"RANDOM": "x"},
                      {"PATH": "/evil/bin"}):
            with self.assertRaises(PolicyError, msg=str(extra)):
                minimal_env(dict(self.PARENT), extra=extra)

    def test_extra_values_closed(self):
        for extra in ({"SDL_VIDEODRIVER": "x11"},
                      {"QT_QPA_PLATFORM": "xcb"},
                      {"PYTHONNOUSERSITE": "0"},
                      {"HOME": "relative/home"}, {"HOME": "/"},
                      {"LANG": "fr; rm -rf"}, {"HOME": "/srv/\x00"}):
            with self.assertRaises(PolicyError, msg=str(extra)):
                minimal_env(dict(self.PARENT), extra=extra)

    def test_dirty_parent_values_dropped_and_path_default(self):
        env = minimal_env({"PATH": ".:relative", "LANG": "fr\nEVIL=1",
                           "TZ": 42})
        self.assertEqual(env["PATH"], "/usr/bin:/bin")
        self.assertNotIn("LANG", env)
        self.assertNotIn("TZ", env)


class LimitsTest(unittest.TestCase):
    def test_defaults_aligned_with_proc(self):
        limits = ProcessLimits()
        self.assertEqual(limits.timeout_s, 600.0)
        self.assertEqual(limits.max_stdout_bytes, 8 * 1024**2)
        self.assertEqual(limits.max_stderr_bytes, 16 * 1024**2)

    def test_timeout_bounds_and_non_finite_refused(self):
        self.assertEqual(validate_timeout(1), 1.0)
        self.assertEqual(validate_timeout(3600), 3600.0)
        for value in (0, -1, 3600.1, 10**9, math.nan, math.inf,
                      -math.inf, True, "600", None):
            with self.assertRaises(PolicyError, msg=repr(value)):
                validate_timeout(value)
            with self.assertRaises(PolicyError, msg=repr(value)):
                ProcessLimits(timeout_s=value)

    def test_caps_bounds_and_types_refused(self):
        for kwargs in ({"max_stdout_bytes": 0},
                       {"max_stdout_bytes": -1},
                       {"max_stdout_bytes": 64 * 1024**2 + 1},
                       {"max_stderr_bytes": math.nan},
                       {"max_stderr_bytes": True},
                       {"max_stderr_bytes": 1.5},
                       {"max_output_file_bytes": 0},
                       {"max_input_bytes": 17 * 1024**2}):
            with self.assertRaises(PolicyError, msg=str(kwargs)):
                ProcessLimits(**kwargs)

    def test_stream_cap_streaming_boundary_and_memory_bound(self):
        cap = StreamCap(10)
        cap.feed(b"12345")
        cap.feed(bytearray(b"67890"))  # exactement au plafond : OK
        self.assertEqual(cap.kept, b"1234567890")
        self.assertFalse(cap.overflow)
        with self.assertRaises(PolicyError) as ctx:
            cap.feed(b"x")
        self.assertEqual(ctx.exception.code, "output_too_large")
        self.assertTrue(cap.overflow)
        self.assertLessEqual(len(cap.kept), 10)

    def test_stream_cap_huge_chunk_keeps_only_limit(self):
        cap = StreamCap(1024)
        with self.assertRaises(PolicyError):
            cap.feed(b"x" * (10 * 1024**2))
        self.assertEqual(len(cap.kept), 1024)
        self.assertEqual(cap.total, 10 * 1024**2)

    def test_deadline_math(self):
        deadline = make_deadline(100.0, 600)
        self.assertEqual(deadline, 700.0)
        self.assertEqual(remaining_s(deadline, 650.0), 50.0)
        self.assertFalse(is_expired(deadline, 699.9))
        self.assertTrue(is_expired(deadline, 700.0))
        self.assertEqual(remaining_s(deadline, 900.0), 0.0)
        for bad in (math.nan, math.inf, True, "now"):
            with self.assertRaises(PolicyError):
                make_deadline(bad, 10)
            with self.assertRaises(PolicyError):
                remaining_s(deadline, bad)

    def test_output_size_cap(self):
        limits = ProcessLimits(max_output_file_bytes=100)
        self.assertEqual(check_output_size(100, limits), 100)
        with self.assertRaises(PolicyError):
            check_output_size(101, limits)
        with self.assertRaises(PolicyError):
            check_output_size(-1, limits)


class ArgvTest(unittest.TestCase):
    ALLOWED = {"melt", "melt-7", "ffmpeg", "ffprobe"}

    def test_valid_argv(self):
        self.assertEqual(
            validate_argv(["melt", "/srv/job/demo.mlt", "-consumer",
                           "avformat", "target=/srv/job/demo.mp4"],
                          allowed_binaries=self.ALLOWED)[0], "melt")
        self.assertEqual(
            validate_argv(["/usr/bin/ffmpeg", "-nostdin"],
                          allowed_binaries=self.ALLOWED)[0],
            "/usr/bin/ffmpeg")

    def test_relative_or_unknown_binary_refused(self):
        for argv in (["./melt", "x.mlt"], ["bin/melt", "x.mlt"],
                     ["../melt", "x.mlt"], ["sh", "-c", "id"],
                     ["/usr/bin/sh", "-c", "id"], ["-melt"],
                     ["melt;id"], [""]):
            with self.assertRaises(PolicyError, msg=str(argv)):
                validate_argv(argv, allowed_binaries=self.ALLOWED)

    def test_argv_shape_and_sizes(self):
        for argv in ([], "melt x.mlt", ["melt", "a\x00b"],
                     ["melt"] * 257, ["melt", 42],
                     ["melt", "x" * (1024**2 + 1)]):
            with self.assertRaises(PolicyError, msg=str(argv)[:60]):
                validate_argv(argv, allowed_binaries=self.ALLOWED)


if __name__ == "__main__":
    unittest.main()
