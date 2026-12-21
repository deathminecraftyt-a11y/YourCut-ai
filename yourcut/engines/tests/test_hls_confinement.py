"""Confinement HLS/manifests : un playlist DANS assets_root ne doit pas
faire ouvrir par ffmpeg/PyAV/PySceneDetect des segments HORS du root
(../, absolus ou distants). Refus par suffixe et par contenu déguisé,
dans les moteurs ffmpeg, scenes, silences et captions."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from yourcut.engines.captions.engine import CaptionsEngine, CaptionsError
from yourcut.engines.ffmpeg.engine import FfmpegEngine, FfmpegError
from yourcut.engines.scenes.engine import ScenesEngine, ScenesError
from yourcut.engines.silences.engine import SilencesEngine, SilencesError

HLS = ("#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:1\n"
       "#EXTINF:1.0,\n../outside/seg.ts\n#EXT-X-ENDLIST\n")
MPD = ('<?xml version="1.0"?><MPD xmlns="urn:mpeg:dash:schema:mpd:2011">'
       '<BaseURL>../outside/</BaseURL></MPD>')


class HlsConfinementTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.assets = base / "assets"
        self.jobs = base / "jobs"
        self.assets.mkdir()
        self.jobs.mkdir()
        (base / "outside").mkdir()
        (base / "outside" / "seg.ts").write_bytes(b"secret-segment")
        files = {
            "ok": ("clip.mp4", b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32),
            "hls": ("evil.m3u8", HLS.encode()),
            "hls_upper": ("evil.M3U8", HLS.encode()),
            "hls_disguised": ("evil.mp4", HLS.encode()),
            "dash": ("evil.mpd", MPD.encode()),
            "dash_disguised": ("evil2.mp4", MPD.encode()),
            "concat": ("list.mp4", b"ffconcat version 1.0\nfile '../x'\n"),
            "escape": ("escape.mp4", None),  # symlink, created below
        }
        self.registry = {}
        for asset_id, (name, content) in files.items():
            if content is not None:
                (self.assets / name).write_bytes(content)
            self.registry[asset_id] = name
        (self.assets / "escape.mp4").symlink_to(base / "outside" / "seg.ts")

    def engines(self):
        return [
            (FfmpegEngine(self.assets, self.jobs, self.registry),
             "_resolve_asset", FfmpegError),
            (ScenesEngine(self.assets, self.jobs, self.registry),
             "_resolve_asset", ScenesError),
            (SilencesEngine(self.assets, self.registry),
             "_resolve_asset", SilencesError),
            (CaptionsEngine(self.assets, self.jobs, self.registry),
             "_resolve", CaptionsError),
        ]

    def test_manifests_refused_in_every_engine(self):
        for engine, method, error in self.engines():
            resolve = getattr(engine, method)
            self.assertTrue(resolve("ok").is_file())
            for asset_id in ("hls", "hls_upper", "hls_disguised", "dash",
                             "dash_disguised", "concat", "escape"):
                with self.subTest(engine=type(engine).__name__,
                                  asset=asset_id):
                    with self.assertRaises(error):
                        resolve(asset_id)


if __name__ == "__main__":
    unittest.main()
