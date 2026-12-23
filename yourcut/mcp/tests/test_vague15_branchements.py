"""Vague 15 — branchements prouvés par exécution mesurée.

Candidates matrice non prouvées faute d'outil branché : 433
vibrance, 436 tons foncés, 437 tons moyens, 438 tons clairs
(effet color timeline locale, pas Lumetri — verdict Nlox
inchangé), 50 import PSD (composite aplati, en-tête validé).
Chaque test exécute le chemin réel et mesure la sortie (pixels
signalstats, sniff, refus fermés).
"""
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def _psd_bytes(width=64, height=48, rgb=(200, 30, 30)):
    hdr = (b"8BPS" + struct.pack(">H", 1) + b"\x00" * 6
           + struct.pack(">HIIHH", 3, height, width, 8, 3))
    data = hdr + struct.pack(">III", 0, 0, 0) + struct.pack(">H", 0)
    for value in rgb:
        data += bytes([value]) * (width * height)
    return data


def _mean_yuv(png: Path):
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(png), "-vf",
         "signalstats,metadata=print", "-f", "null", "-"],
        capture_output=True, text=True, check=True)
    stats = {}
    for line in out.stderr.splitlines():
        for key in ("YAVG", "UAVG", "VAVG"):
            if f"signalstats.{key}=" in line:
                stats[key] = float(line.rsplit("=", 1)[1])
    return stats


class ColorParamsTest(unittest.TestCase):
    def test_specs_bornees_et_resolve_neutre(self):
        from yourcut.core.operations import (EFFECT_PARAM_SPECS,
                                              resolve_effect_params)
        for name in ("vibrance", "shadows", "midtones", "highlights"):
            self.assertEqual(EFFECT_PARAM_SPECS["color"][name],
                             (-1.0, 1.0))
        resolved = resolve_effect_params("color", 0.5, {"vibrance": 0.8})
        # Paramètre fin explicite : les autres restent neutres.
        self.assertEqual(resolved["vibrance"], 0.8)
        self.assertEqual(resolved["saturation_amount"], 1.0)
        self.assertEqual(resolved["shadows"], 0.0)
        legacy = resolve_effect_params("color", 0.5, {})
        self.assertEqual(legacy["saturation_amount"], 1.5)
        self.assertEqual(legacy["highlights"], 0.0)

    def test_hors_bornes_refuse(self):
        from yourcut.core.operations import validate_effect_params
        for name in ("vibrance", "shadows", "midtones", "highlights"):
            with self.assertRaises(Exception):
                validate_effect_params("color", {name: 1.5})

    def test_filtres_generes(self):
        from yourcut.mcp.effect_render import color_filters
        chain = color_filters({"vibrance": 0.8, "shadows": 1.0,
                               "midtones": 0.0, "highlights": -1.0})
        self.assertTrue(any(c.startswith("vibrance=intensity=0.8")
                            for c in chain), chain)
        curves = [c for c in chain if c.startswith("curves=")]
        self.assertEqual(len(curves), 1)
        self.assertIn("0.25/0.4500", curves[0])
        self.assertIn("0.5/0.5000", curves[0])
        self.assertIn("0.75/0.5500", curves[0])
        neutre = color_filters({})
        self.assertFalse(any("vibrance" in c or "curves" in c
                             for c in neutre), neutre)

    def test_schema_color_update(self):
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        specs = {s["name"]: s for s in WRITE_TOOL_SPECS}
        props = specs["yourcut.color_update"]["inputSchema"]["properties"]
        for name in ("vibrance", "shadows", "midtones", "highlights"):
            self.assertEqual(props[name]["minimum"], -1.0)
            self.assertEqual(props[name]["maximum"], 1.0)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class ColorRenderMesureTest(unittest.TestCase):
    def _render(self, color, params):
        from yourcut.mcp.effect_render import color_filters
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.png"
            chain = ",".join(color_filters(params))
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                 f"color=c={color}:size=64x64:duration=0.1",
                 "-vf", chain, "-frames:v", "1", str(out)],
                check=True, capture_output=True)
            return _mean_yuv(out)

    def test_tons_mesures(self):
        # Gris foncé 0x40 (64) : shadows +1 le relève franchement.
        base = self._render("0x404040", {})
        releve = self._render("0x404040", {"shadows": 1.0})
        self.assertGreater(releve["YAVG"], base["YAVG"] + 25)
        # Gris moyen 0x80 (128) : midtones +1 le relève.
        base = self._render("0x808080", {})
        releve = self._render("0x808080", {"midtones": 1.0})
        self.assertGreater(releve["YAVG"], base["YAVG"] + 25)
        # Gris clair 0xbf (191) : highlights -1 l'abaisse.
        base = self._render("0xbfbfbf", {})
        baisse = self._render("0xbfbfbf", {"highlights": -1.0})
        self.assertLess(baisse["YAVG"], base["YAVG"] - 25)

    def test_vibrance_mesuree(self):
        # Couleur peu saturée : vibrance +1 éloigne U/V du neutre 128.
        base = self._render("0x8a6a5a", {})
        vib = self._render("0x8a6a5a", {"vibrance": 1.0})
        ecart_base = abs(base["UAVG"] - 128) + abs(base["VAVG"] - 128)
        ecart_vib = abs(vib["UAVG"] - 128) + abs(vib["VAVG"] - 128)
        self.assertGreater(ecart_vib, ecart_base + 3)


class PsdSniffTest(unittest.TestCase):
    def test_psd_valide(self):
        from yourcut.core.assets import sniff_content
        sniffed = sniff_content(_psd_bytes())
        self.assertIsNotNone(sniffed)
        self.assertEqual(sniffed.format, "psd")
        self.assertEqual(sniffed.kinds, frozenset({"image"}))

    def test_psd_en_tete_invalide_refuse(self):
        from yourcut.core.assets import sniff_content
        self.assertIsNone(sniff_content(b"8BPS" + b"\xff" * 40))
        mauvais = bytearray(_psd_bytes())
        mauvais[5] = 2  # version 2 (PSB) non promise
        self.assertIsNone(sniff_content(bytes(mauvais)))

    @unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
    def test_psd_decodable_composite(self):
        with tempfile.TemporaryDirectory() as tmp:
            psd = Path(tmp) / "test.psd"
            psd.write_bytes(_psd_bytes())
            out = subprocess.run(
                ["ffprobe", "-v", "error", "-show_streams", "-of",
                 "csv", str(psd)], capture_output=True, text=True,
                check=True)
            self.assertIn(",psd,", out.stdout)
            self.assertIn(",64,48,", out.stdout)


if __name__ == "__main__":
    unittest.main()
