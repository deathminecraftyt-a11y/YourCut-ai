import io, unittest, wave
from .library import (AssetEntry, Library, procedural_params,
                     procedural_svg, synth_sfx_wav)

class TestLibrary(unittest.TestCase):
    def test_add_search_and_license_gate(self):
        lib = Library()
        lib.add(AssetEntry("bg-royal-1", "background", "Fond royal",
                           "procedural-yourcut", tags=("quantum",)))
        self.assertEqual(len(lib.search("background", "royal")), 1)
        with self.assertRaises(ValueError):
            lib.add(AssetEntry("x", "music", "Track", "proprietary"))
        with self.assertRaises(ValueError):  # CC-BY sans attribution
            lib.add(AssetEntry("y", "illustration", "Illu", "CC-BY-4.0"))
        with self.assertRaises(ValueError):  # chemin libre interdit
            lib.add(AssetEntry("../etc", "texture", "T", "CC0-1.0"))

    def test_svg_deterministic(self):
        for kind in ("illustration", "background", "frame", "mask"):
            a = procedural_svg(kind, 42)
            self.assertEqual(a, procedural_svg(kind, 42))
            self.assertTrue(a.startswith("<svg"))

    def test_params_deterministic(self):
        for kind in ("texture", "particle"):
            self.assertEqual(procedural_params(kind, 7),
                             procedural_params(kind, 7))

    def test_sfx_wav(self):
        for preset in ("whoosh", "pop", "click"):
            data = synth_sfx_wav(preset, 0.2)
            with wave.open(io.BytesIO(data)) as w:
                self.assertEqual(w.getnchannels(), 1)
                self.assertGreater(w.getnframes(), 0)
        with self.assertRaises(ValueError):
            synth_sfx_wav("explosion-geante")

if __name__ == "__main__":
    unittest.main()
