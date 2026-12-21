"""Hostile-input tests for the MLT engine (audit 2026-12-21).

All synthetic and local: a fake ``melt`` script records argv/cwd/env and
creates the target file; no network, no real media. Covers resource
confinement (protocols, absolute-outside-root, traversal, symlinks),
validation-before-write / overwrite-checked-first (intermediates are
never clobbered by a refusal), closed-world .mlt XML validation, and the
minimal melt child environment.
Run from repo root:
  python3 -m unittest discover -s yourcut/engines/mlt/tests -v
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from yourcut.engines.mlt import (  # noqa: E402
    Clip, Profile, Timeline, Track, render_mlt_file, render_timeline,
    synthetic_timeline, timeline_to_mlt_xml, validate_mlt_xml, write_mlt,
)
from yourcut.engines.mlt.__main__ import main as cli_main  # noqa: E402

FAKE_MELT = """#!/usr/bin/env python3
import json, os, sys
if "-version" in sys.argv:
    print("melt fake 0")
    raise SystemExit(0)
target = [a[7:] for a in sys.argv if a.startswith("target=")]
if target:
    with open(target[0] + ".probe.json", "w") as fh:
        json.dump({"argv": sys.argv, "cwd": os.getcwd(),
                   "env": dict(os.environ)}, fh)
    with open(target[0], "wb") as fh:
        fh.write(b"fake-render" * 4)
"""


def file_timeline(path):
    return {"version": 1, "title": "t",
            "profile": {"width": 320, "height": 180,
                        "fps_num": 30, "fps_den": 1},
            "tracks": [{"id": "V1", "kind": "video", "clips": [
                {"id": "c1", "start_frame": 0, "in_frame": 0, "out_frame": 29,
                 "source": {"kind": "file", "path": path}}]}]}


class MltSecurityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.assets = self.base / "assets"
        (self.assets / "sub").mkdir(parents=True)
        (self.assets / "a.mp4").write_bytes(b"a")
        (self.assets / "sub" / "b.mp4").write_bytes(b"b")
        self.outside = self.base / "outside.mp4"
        self.outside.write_bytes(b"secret")
        self.fake_melt = self.base / "melt"
        self.fake_melt.write_text(FAKE_MELT, encoding="utf-8")
        self.fake_melt.chmod(0o755)

    # ---------------------------------------------------------- protocols
    def test_protocols_always_refused_even_without_root(self):
        hostile = [
            "http://169.254.169.254/latest/meta-data/", "https://x/y.mp4",
            "HTTP://x/y.mp4", "ftp://x/y", "rtsp://x/y", "rtmp://x/y",
            "file:///etc/passwd", "concat:/etc/passwd|/etc/shadow",
            "pipe:cat /etc/passwd", "data:video/mp4;base64,AAAA",
            "lavfi:testsrc", "tcp://x:1", "udp://x:1", "srt://x:1",
            "subfile,,start,0,end,9,,:/etc/passwd", "//host/share/x.mp4",
            "\\\\host\\share\\x.mp4", "C:\\Windows\\win.ini", "C:/x.mp4",
            " http://x/y.mp4", "a.mp4?protocol_whitelist=file",
            "sub\\..\\..\\outside.mp4", "a\nb.mp4", "a\x00b.mp4",
        ]
        for path in hostile:
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    timeline_to_mlt_xml(file_timeline(path))
                with self.assertRaises(ValueError):
                    timeline_to_mlt_xml(file_timeline(path),
                                        assets_root=self.assets)

    # --------------------------------------------------------- confinement
    def test_confinement_inside_outside_traversal_symlink(self):
        xml, _ = timeline_to_mlt_xml(file_timeline("sub/b.mp4"),
                                     assets_root=self.assets)
        self.assertIn(str((self.assets / "sub" / "b.mp4").resolve()), xml)
        xml, _ = timeline_to_mlt_xml(
            file_timeline(str(self.assets / "a.mp4")),
            assets_root=self.assets)
        self.assertIn(str((self.assets / "a.mp4").resolve()), xml)
        for path in ("../outside.mp4", "sub/../../outside.mp4",
                      str(self.outside), "/etc/passwd", ".", "sub"):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    timeline_to_mlt_xml(file_timeline(path),
                                        assets_root=self.assets)
        escape = self.assets / "escape.mp4"
        escape.symlink_to(self.outside)
        with self.assertRaisesRegex(ValueError, "escapes assets_root"):
            timeline_to_mlt_xml(file_timeline("escape.mp4"),
                                assets_root=self.assets)
        inside_link = self.assets / "link.mp4"
        inside_link.symlink_to(self.assets / "a.mp4")
        xml, _ = timeline_to_mlt_xml(file_timeline("link.mp4"),
                                     assets_root=self.assets)
        # Emitted resource is the resolved target: validated == opened.
        self.assertIn(str((self.assets / "a.mp4").resolve()), xml)
        with self.assertRaises(ValueError):  # root must be a real directory
            timeline_to_mlt_xml(file_timeline("a.mp4"),
                                assets_root=self.base / "nope")

    def test_render_requires_assets_root_for_files_before_any_write(self):
        out = self.base / "job"
        with self.assertRaisesRegex(ValueError, "assets_root"):
            render_timeline(file_timeline("a.mp4"), out, "demo",
                            melt_path=str(self.fake_melt))
        self.assertFalse(out.exists())  # not even the directory was made
        result = render_timeline(file_timeline("a.mp4"), out, "demo",
                                 melt_path=str(self.fake_melt),
                                 assets_root=self.assets)
        self.assertTrue(Path(result.output_path).is_file())
        self.assertIn(str((self.assets / "a.mp4").resolve()),
                      (out / "demo.mlt").read_text(encoding="utf-8"))

    def test_timeline_object_cannot_bypass_validation(self):
        clip = Clip(id="c1", name="c1", source_kind="file",
                    resource="http://x/y.mp4", start_frame=0, in_frame=0,
                    out_frame=29)
        timeline = Timeline(title="t", profile=Profile(320, 180, 30, 1),
                            tracks=(Track(id="V1", kind="video", name="V1",
                                          clips=(clip,)),))
        with self.assertRaises(ValueError):
            timeline_to_mlt_xml(timeline)

    # ------------------------------------------- overwrite checked first
    def test_refusal_never_clobbers_intermediates(self):
        out = self.base / "job"
        out.mkdir()
        sentinels = {"demo.mp4": "S-MP4", "demo.mlt": "S-MLT",
                     "demo.loss.json": "S-LOSS"}
        for name, text in sentinels.items():
            (out / name).write_text(text, encoding="utf-8")
        with self.assertRaises(ValueError):
            render_timeline(synthetic_timeline(), out, "demo",
                            melt_path=str(self.fake_melt), overwrite=False)
        for name, text in sentinels.items():
            self.assertEqual((out / name).read_text(encoding="utf-8"), text)
        self.assertFalse((out / "demo.mp4.probe.json").exists())

    def test_invalid_requests_write_nothing(self):
        out = self.base / "job"
        for kwargs in ({"preset_id": "evil"}, {"timeout_s": -1},
                       {"timeout_s": float("inf")}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    render_timeline(synthetic_timeline(), out, "demo",
                                    melt_path=str(self.fake_melt), **kwargs)
                self.assertFalse(out.exists())
        with self.assertRaises(ValueError):  # Windows reserved name
            render_timeline(synthetic_timeline(), out, "CON",
                            melt_path=str(self.fake_melt))
        self.assertFalse(out.exists())

    def test_intermediate_symlink_refused_even_with_overwrite(self):
        out = self.base / "job"
        out.mkdir()
        victim = self.base / "victim.txt"
        victim.write_text("VICTIM", encoding="utf-8")
        (out / "demo.mlt").symlink_to(victim)
        with self.assertRaisesRegex(ValueError, "symlink"):
            render_timeline(synthetic_timeline(), out, "demo",
                            melt_path=str(self.fake_melt), overwrite=True)
        self.assertEqual(victim.read_text(encoding="utf-8"), "VICTIM")

    def test_write_mlt_checks_both_targets_before_writing(self):
        mlt, loss = self.base / "x.mlt", self.base / "x.loss.json"
        loss.write_text("S-LOSS", encoding="utf-8")
        with self.assertRaises(ValueError):
            write_mlt(synthetic_timeline(), mlt, loss_path=loss)
        self.assertFalse(mlt.exists())
        self.assertEqual(loss.read_text(encoding="utf-8"), "S-LOSS")

    # ------------------------------------------------- hostile .mlt XML
    def _xml_with(self, resource, service="avformat-novalidate", extra=""):
        xml, _ = timeline_to_mlt_xml(file_timeline(str(self.assets / "a.mp4")),
                                     assets_root=self.assets)
        xml = xml.replace(str((self.assets / "a.mp4").resolve()), resource)
        xml = xml.replace("avformat-novalidate", service)
        return xml.replace("</mlt>", extra + "</mlt>")

    def test_render_mlt_file_refuses_hostile_xml_before_melt(self):
        cases = {
            "http resource": self._xml_with("http://x/y.mp4"),
            "absolute outside": self._xml_with(str(self.outside)),
            "traversal": self._xml_with("../outside.mp4"),
            "unknown service": self._xml_with("a.mp4", service="xml"),
            "consumer element": self._xml_with(
                "a.mp4", extra='<consumer mlt_service="avformat"/>'),
            "root attribute": self._xml_with("a.mp4").replace(
                "<mlt ", '<mlt root="/etc" ', 1),
            "doctype": "<!DOCTYPE mlt [<!ENTITY x 'y'>]>\n"
                       + self._xml_with("a.mp4"),
            "path property": self._xml_with("a.mp4").replace(
                "</producer>",
                '<property name="filename">/etc/passwd</property>'
                "</producer>", 1),
            "tractor property": self._xml_with("a.mp4").replace(
                "</tractor>",
                '<property name="filename">/etc/passwd</property>'
                "</tractor>", 1),
            "nested playlist": self._xml_with("a.m3u8"),
            "nul byte": self._xml_with("a.mp4") + "\x00",
        }
        for label, xml in cases.items():
            with self.subTest(label=label):
                mlt = self.assets / "evil.mlt"
                mlt.write_text(xml, encoding="utf-8")
                out = self.base / "job"
                with self.assertRaises(ValueError):
                    render_mlt_file(mlt, out, "demo",
                                    melt_path=str(self.fake_melt),
                                    assets_root=self.assets)
                self.assertFalse((out / "demo.mp4").exists())
        # File producers without an assets root are refused outright.
        mlt = self.assets / "ok.mlt"
        mlt.write_text(self._xml_with("a.mp4"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "assets_root"):
            render_mlt_file(mlt, self.base / "job", "demo",
                            melt_path=str(self.fake_melt))

    def test_render_mlt_file_relative_resource_and_minimal_env(self):
        mlt = self.assets / "ok.mlt"
        mlt.write_text(self._xml_with("a.mp4"), encoding="utf-8")
        out = self.base / "job"
        poisoned = {"SECRET_SENTINEL": "leak-me", "LD_PRELOAD": "/tmp/evil.so",
                    "MLT_REPOSITORY": "/tmp/evil-modules",
                    "OPENAI_API_KEY": "sk-nope"}
        with mock.patch.dict(os.environ, poisoned):
            result = render_mlt_file(mlt, out, "demo",
                                     melt_path=str(self.fake_melt),
                                     assets_root=self.assets)
        probe = json.loads(Path(result.output_path + ".probe.json")
                           .read_text(encoding="utf-8"))
        for key in poisoned:
            self.assertNotIn(key, probe["env"])
        self.assertEqual(probe["env"]["SDL_VIDEODRIVER"], "dummy")
        self.assertEqual(probe["env"]["QT_QPA_PLATFORM"], "offscreen")
        self.assertEqual(probe["env"]["LC_NUMERIC"], "C")
        self.assertIn("PATH", probe["env"])
        # Relative resources were validated against the .mlt directory,
        # so melt must run there for validated == opened.
        self.assertEqual(Path(probe["cwd"]), self.assets.resolve())

    def test_validate_xml_size_and_bad_ints_are_value_errors(self):
        with self.assertRaises(ValueError):
            validate_mlt_xml("<mlt>" + "x" * 10_000_001 + "</mlt>")
        xml, _ = timeline_to_mlt_xml(synthetic_timeline())
        with self.assertRaises(ValueError):
            validate_mlt_xml(xml.replace('out="29"', 'out="soon"', 1))

    # ------------------------------------------- HLS/manifest confinement
    def test_manifest_resources_refused_by_suffix_and_content(self):
        for name in ("a.mpd", "a.ismc", "a.f4m", "a.M3U8"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    timeline_to_mlt_xml(file_timeline(name),
                                        assets_root=self.assets)
        # Playlist content disguised as .mp4 inside the root: its segment
        # references would escape assets_root when melt opens it.
        (self.assets / "evil.mp4").write_text(
            "#EXTM3U\n#EXTINF:1.0,\n../outside.mp4\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "manifest"):
            timeline_to_mlt_xml(file_timeline("evil.mp4"),
                                assets_root=self.assets)
        xml = self._xml_with("evil.mp4")
        mlt = self.assets / "evil.mlt"
        mlt.write_text(xml, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "manifest"):
            render_mlt_file(mlt, self.base / "job", "demo",
                            melt_path=str(self.fake_melt),
                            assets_root=self.assets)

    def test_producer_properties_are_a_closed_list(self):
        # format=hls would force the HLS demuxer on a disguised playlist;
        # arbitrary avformat options must not reach melt.
        for prop in ('<property name="format">hls</property>',
                     '<property name="protocol_whitelist">http</property>'):
            xml = self._xml_with("a.mp4").replace(
                "</producer>", prop + "</producer>", 1)
            with self.subTest(prop=prop):
                with self.assertRaisesRegex(ValueError, "refused properties"):
                    validate_mlt_xml(xml, assets_root=self.assets)

    def test_profile_and_frame_caps(self):
        xml, _ = timeline_to_mlt_xml(synthetic_timeline())
        with self.assertRaises(ValueError):
            validate_mlt_xml(xml.replace('width="320"', 'width="99999"'))
        with self.assertRaises(ValueError):
            validate_mlt_xml(xml.replace('frame_rate_num="30"',
                                         'frame_rate_num="9999"'))

    # ------------------------------------------- bounded melt process
    def _fake_melt_variant(self, body):
        script = self.base / "melt-variant"
        script.write_text("#!/usr/bin/env python3\nimport sys\n"
                          "if '-version' in sys.argv:\n"
                          "    print('melt fake 0'); raise SystemExit(0)\n"
                          + body, encoding="utf-8")
        script.chmod(0o755)
        return str(script)

    def test_melt_stderr_flood_is_capped_and_killed(self):
        melt = self._fake_melt_variant(
            "while True: sys.stderr.write('x' * 65536)\n")
        out = self.base / "job"
        with self.assertRaisesRegex(Exception, "melt failed"):
            render_timeline(synthetic_timeline(), out, "demo",
                            melt_path=melt, timeout_s=60)
        self.assertFalse((out / "demo.mp4").exists())

    def test_melt_output_cap_kills_during_render(self):
        melt = self._fake_melt_variant(
            "import time\n"
            "target = [a[7:] for a in sys.argv if a.startswith('target=')][0]\n"
            "open(target, 'wb').write(b'x' * 100000)\n"
            "time.sleep(120)\n")
        out = self.base / "job"
        with self.assertRaisesRegex(Exception, "melt failed"):
            render_timeline(synthetic_timeline(), out, "demo",
                            melt_path=melt, timeout_s=60,
                            max_output_bytes=1000)
        self.assertFalse((out / "demo.mp4").exists())

    def test_melt_timeout_kills_and_removes_partial(self):
        melt = self._fake_melt_variant(
            "import time\n"
            "target = [a[7:] for a in sys.argv if a.startswith('target=')][0]\n"
            "open(target, 'wb').write(b'partial')\n"
            "time.sleep(120)\n")
        out = self.base / "job"
        with self.assertRaisesRegex(Exception, "timed out"):
            render_timeline(synthetic_timeline(), out, "demo",
                            melt_path=melt, timeout_s=2)
        self.assertFalse((out / "demo.mp4").exists())

    # ---------------------------------------------------------------- CLI
    def test_cli_convert_overwrite_and_confinement(self):
        src = self.base / "timeline.json"
        src.write_text(json.dumps(file_timeline("../outside.mp4")),
                       encoding="utf-8")
        out, loss = self.base / "out.mlt", self.base / "loss.json"
        rc = cli_main(["convert", str(src), "-o", str(out),
                       "--loss", str(loss),
                       "--assets-root", str(self.assets)])
        self.assertEqual(rc, 2)
        self.assertFalse(out.exists())
        self.assertFalse(loss.exists())

        src.write_text(json.dumps(synthetic_timeline()), encoding="utf-8")
        out.write_text("SENTINEL", encoding="utf-8")
        rc = cli_main(["convert", str(src), "-o", str(out),
                       "--loss", str(loss)])
        self.assertEqual(rc, 2)  # no --overwrite: nothing touched
        self.assertEqual(out.read_text(encoding="utf-8"), "SENTINEL")
        self.assertFalse(loss.exists())
        rc = cli_main(["convert", str(src), "-o", str(out),
                       "--loss", str(loss), "--overwrite"])
        self.assertEqual(rc, 0)
        self.assertTrue(loss.exists())


if __name__ == "__main__":
    unittest.main()
