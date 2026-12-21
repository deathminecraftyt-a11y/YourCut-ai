import struct
import unittest

from yourcut.catalogue.agent_090.image_audio_formats import (
    FORMATS, check_declared, resolve_format, sniff,
    validate_export_request, validate_import_request,
)

PNG = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + b"\x00" * 17
APNG = (b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + b"\x00" * 17
        + struct.pack(">I", 8) + b"acTL" + b"\x00" * 12)
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16
GIF = b"GIF89a" + b"\x00" * 16
TIFF = b"II*\x00" + b"\x00" * 16
EXR = b"v/1\x01" + b"\x00" * 16
WAV = b"RIFF\x40\x00\x00\x00WAVEfmt " + b"\x00" * 16
ASSET = "asset_" + "a" * 32


class T(unittest.TestCase):
    def test_registry_covers_784_792_exr_dedup(self):
        self.assertEqual(sorted(FORMATS), list(range(784, 793)))
        self.assertEqual(FORMATS[790]["id"], FORMATS[791]["id"])  # EXR=OpenEXR

    def test_sniff_magic_only(self):
        for sample, want in [(PNG, "png"), (APNG, "apng"), (JPEG, "jpeg"),
                             (GIF, "gif"), (TIFF, "tiff"), (EXR, "exr"),
                             (WAV, "wav"), (b"MZ\x90\x00" + b"\x00" * 8, None)]:
            self.assertEqual(sniff(sample), want)

    def test_jpeg_is_still_not_mjpeg(self):
        # FilmCraft from_name("jpeg")=Mjpeg trap must not leak into IA layer.
        self.assertEqual(resolve_format("jpeg")["feature_id"], 789)
        self.assertEqual(resolve_format("motion-jpeg")["feature_id"], 784)
        with self.assertRaises(ValueError):
            resolve_format("../etc/passwd")
        with self.assertRaises(ValueError):
            resolve_format("webp")  # hors slice, catalogue ferme

    def test_declared_mismatch_rejected(self):
        self.assertEqual(check_declared(APNG, "png")["format"], "apng")
        with self.assertRaises(ValueError):
            check_declared(PNG, "apng")       # animation promisee, absente
        with self.assertRaises(ValueError):
            check_declared(JPEG, "gif")       # extension mensongere
        with self.assertRaises(ValueError):
            check_declared(b"GIF89a" + b"\x00" * 4, "wav")

    def test_export_bounds_and_apng_refused(self):
        ok = validate_export_request(format_name="exr", project_id="p1",
                                     width=1920, height=1080, alpha=True,
                                     idempotency_key="k1")
        self.assertTrue(ok["sequence"])
        with self.assertRaises(ValueError):   # decode-only, pas d'export
            validate_export_request(format_name="apng", project_id="p1",
                                    width=640, height=360, idempotency_key="k1")
        with self.assertRaises(ValueError):   # bombe pixels
            validate_export_request(format_name="png", project_id="p1",
                                    width=16384, height=16384,
                                    idempotency_key="k1")
        with self.assertRaises(ValueError):   # alpha impossible JPEG
            validate_export_request(format_name="jpg", project_id="p1",
                                    width=640, height=360, alpha=True,
                                    idempotency_key="k1")
        with self.assertRaises(ValueError):   # traversal project_id
            validate_export_request(format_name="wav", project_id="../x",
                                    width=16, height=16, idempotency_key="k1")

    def test_import_opaque_asset_only(self):
        r = validate_import_request(asset_id=ASSET, project_id="p1",
                                    declared="tiff", sample=TIFF)
        self.assertEqual(r["kind"], "image")
        with self.assertRaises(ValueError):
            validate_import_request(asset_id="/etc/passwd", project_id="p1",
                                    declared="tiff", sample=TIFF)


if __name__ == "__main__":
    unittest.main()
