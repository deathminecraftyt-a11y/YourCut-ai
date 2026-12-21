"""Tests du validateur routes export — positifs et surtout négatifs.

Logique pure : aucun encodage, aucun binaire FFmpeg exercé.
Lancer : python3 -m unittest yourcut.catalogue.export_route_sim.test_export_route_sim
"""
import math
import unittest

from .validator import enumerate_matrix, reference_build, validate_route

BASE = {
    "video_codec": "h264", "container": "mp4", "ratio": "16:9",
    "audio_codec": "aac", "bitrate_mode": "crf", "crf": 23, "qp": None,
    "width": 1920, "height": 1080, "fps": 30, "duration_s": 60,
    "audio_bitrate_kbps": 192, "channels": 2, "sample_rate": 48000,
}


def req(**over):
    r = dict(BASE)
    r.update(over)
    return r


def build(**over):
    b = reference_build()
    b.update(over)
    return b


class TestRoutesValides(unittest.TestCase):
    def test_h264_mp4_crf(self):
        v = validate_route(req(), build())
        self.assertTrue(v.ok, v.reasons)
        self.assertEqual(v.video_encoder, "libx264")
        self.assertEqual(v.encoder_licence, "GPL-2.0-or-later")
        self.assertEqual(v.binary_licence, "GPL-2.0-or-later")
        self.assertTrue(v.patent_review_required)
        lo, hi = v.size_estimate_bytes
        self.assertTrue(0 < lo < hi)

    def test_cqp_aussi_accepte_id856_sans_trancher(self):
        # Les deux modes sont modélisés ; aucun n'est le défaut.
        v = validate_route(req(bitrate_mode="cqp", crf=None, qp=23), build())
        self.assertTrue(v.ok, v.reasons)

    def test_hevc_av1_vp9_prores(self):
        cases = [
            req(video_codec="hevc"),
            req(video_codec="av1"),
            req(video_codec="vp9", container="webm", audio_codec="opus",
                audio_bitrate_kbps=128),
            req(video_codec="prores422hq", container="mov",
                audio_codec="pcm24", audio_bitrate_kbps=None,
                bitrate_mode=None, crf=None),
            req(ratio="9:16", width=1080, height=1920),
            req(audio_codec="none", audio_bitrate_kbps=None,
                channels=None, sample_rate=None),
        ]
        for r in cases:
            v = validate_route(r, build())
            self.assertTrue(v.ok, (r, v.reasons))

    def test_licences_par_encodeur(self):
        v = validate_route(req(video_codec="av1"), build())
        self.assertEqual((v.video_encoder, v.encoder_licence),
                         ("libsvtav1", "BSD-3-Clause"))
        self.assertFalse(v.patent_review_required)
        v = validate_route(req(video_codec="prores422hq", container="mov",
                               audio_codec="pcm24", audio_bitrate_kbps=None,
                               bitrate_mode=None, crf=None), build())
        self.assertEqual(v.encoder_licence, "LGPL-2.1-or-later")

    def test_matrice_400_deterministe(self):
        m1, m2 = enumerate_matrix(), enumerate_matrix()
        self.assertEqual(m1, m2)
        self.assertEqual(m1["total"], 400)
        self.assertEqual(m1["valid"] + m1["invalid"], 400)
        self.assertGreater(m1["valid"], 0)
        self.assertGreater(m1["invalid"], 0)
        for combo in m1["valid_combinations"]:
            self.assertNotIn(("vp9", "mp4"), [combo[:2]])
            self.assertNotIn(("prores422hq", "webm"), [combo[:2]])


class TestFailClosed(unittest.TestCase):
    def assertRefused(self, request, b=None, fragment=None):
        v = validate_route(request, build() if b is None else b)
        self.assertFalse(v.ok, (request, v))
        self.assertTrue(v.reasons)
        self.assertIsNone(v.size_estimate_bytes)
        if fragment:
            self.assertTrue(any(fragment in r for r in v.reasons),
                            v.reasons)
        return v

    def test_combinaisons_invalides(self):
        self.assertRefused(req(video_codec="vp9"), fragment="incompatible")
        self.assertRefused(req(audio_codec="pcm24", audio_bitrate_kbps=None),
                           fragment="incompatible")  # mp4 + pcm
        self.assertRefused(req(container="webm"), fragment="incompatible")
        self.assertRefused(req(video_codec="prores422hq", container="mov",
                               ratio="9:16", width=1080, height=1920,
                               bitrate_mode=None, crf=None),
                           fragment="ratio_policy")
        self.assertRefused(req(video_codec="h265"), fragment="unknown")
        self.assertRefused(req(container="avi"), fragment="unknown")
        self.assertRefused(req(ratio="4:3"), fragment="unknown")
        self.assertRefused(req(audio_codec="flac"), fragment="unknown")
        self.assertRefused(req(video_codec="H264"), fragment="unknown")

    def test_id856_ambiguites_refusees(self):
        self.assertRefused(req(bitrate_mode=None, crf=None),
                           fragment="bitrate_mode")
        self.assertRefused(req(bitrate_mode="cbr"), fragment="bitrate_mode")
        self.assertRefused(req(qp=23), fragment="both_set")
        self.assertRefused(req(bitrate_mode="cqp", qp=23),
                           fragment="both_set")  # crf encore présent
        self.assertRefused(req(crf=None), fragment="out_of_bounds")
        self.assertRefused(req(crf=52), fragment="out_of_bounds")
        self.assertRefused(req(crf=-1), fragment="out_of_bounds")
        self.assertRefused(req(crf=23.0), fragment="out_of_bounds")
        self.assertRefused(req(crf=True), fragment="out_of_bounds")
        r = req()
        r["target_bitrate_kbps"] = 16000  # jamais débit cible + CRF
        self.assertRefused(r, fragment="forbidden_key")
        self.assertRefused(req(video_codec="prores422hq", container="mov"),
                           fragment="prores_quality")

    def test_cles_et_types(self):
        r = req()
        r["output_path"] = "/tmp/x.mp4"
        self.assertRefused(r, fragment="forbidden_key")
        r = req()
        r["ffmpeg_args"] = ["-vf", "scale=1:1"]
        self.assertRefused(r, fragment="forbidden_key")
        r = req()
        del r["fps"]
        self.assertRefused(r, fragment="missing_key")
        self.assertRefused("pas un dict", fragment="not_a_mapping")
        self.assertRefused(req(), b="pas un dict", fragment="build")
        self.assertRefused(req(width="1920"), fragment="dimensions")
        self.assertRefused(req(width=True), fragment="dimensions")
        self.assertRefused(req(duration_s=math.nan), fragment="duration")
        self.assertRefused(req(duration_s=math.inf), fragment="duration")
        self.assertRefused(req(duration_s=0), fragment="duration")
        self.assertRefused(req(duration_s=999999), fragment="duration")

    def test_geometrie(self):
        self.assertRefused(req(width=1919), fragment="ratio_mismatch")
        self.assertRefused(req(width=1280, height=720, ratio="9:16"),
                           fragment="ratio_mismatch")
        self.assertRefused(req(width=854, height=480, fps=29),
                           fragment="fps")
        self.assertRefused(req(width=1922, height=1081),
                           fragment="ratio_mismatch")
        # Dimensions impaires mais ratio exact : 3:2 n'existe pas dans la
        # matrice, donc 1002x1002 en 1:1 pair ; impair exact impossible
        # en 16:9 borné — on vérifie la règle via 1:1 1081x1081.
        self.assertRefused(req(ratio="1:1", width=1081, height=1081),
                           fragment="even")

    def test_entrees_hostiles_sans_crash(self):
        # Fail-closed = refus typé, jamais une exception.
        self.assertRefused(req(video_codec=[]), fragment="unknown")
        self.assertRefused(req(video_codec={"x": 1}), fragment="unknown")
        r = req(); r[1] = "x"; r["zzz"] = "y"
        self.assertRefused(r, fragment="unknown_key")
        self.assertRefused(req(fps=30.0), fragment="fps")
        self.assertRefused(req(), b={**build(), 2: "x"},
                           fragment="build_unknown_key")

    def test_audio_incoherent(self):
        self.assertRefused(req(audio_bitrate_kbps=999), fragment="audio")
        self.assertRefused(req(channels=6), fragment="channels")
        self.assertRefused(req(sample_rate=22050), fragment="sample_rate")
        self.assertRefused(req(audio_codec="none"), fragment="audio_none")
        self.assertRefused(req(container="mov", audio_codec="pcm24"),
                           fragment="pcm24_with_bitrate")


class TestLicenceBuild(unittest.TestCase):
    def assertRefused(self, request, b, fragment):
        v = validate_route(request, b)
        self.assertFalse(v.ok, v)
        self.assertTrue(any(fragment in r for r in v.reasons), v.reasons)

    def test_nonfree_toujours_refuse(self):
        for flag in ("--enable-nonfree", "--ENABLE-NONFREE",
                     " --enable-nonfree ", "enable-nonfree",
                     "--enable_nonfree"):
            b = build(build_flags=reference_build()["build_flags"] + [flag])
            self.assertRefused(req(), b, "nonfree")

    def test_flag_inconnu_refuse(self):
        b = build(build_flags=["--enable-gpl", "--enable-libfdk-aac"])
        self.assertRefused(req(), b, "not_allowed")
        b = build(build_flags=["--enable-gpl; rm -rf /"])
        self.assertRefused(req(), b, "not_allowed")

    def test_gpl_sans_sources_ou_notices_bloque(self):
        self.assertRefused(req(), build(corresponding_sources_offered=False),
                           "sources")
        self.assertRefused(req(), build(licence_notices_present=False),
                           "notices")
        self.assertRefused(req(), build(licence_notices_present="oui"),
                           "not_bool")

    def test_encodeur_absent_du_build(self):
        enc = [e for e in reference_build()["encoders_available"]
               if e != "libx264"]
        self.assertRefused(req(), build(encoders_available=enc),
                           "encoder_not_in_build")

    def test_libx264_sans_enable_gpl(self):
        flags = [f for f in reference_build()["build_flags"]
                 if f != "--enable-gpl"]
        self.assertRefused(req(), build(build_flags=flags),
                           "without_enable_gpl")

    def test_encodeur_sans_son_flag_enable(self):
        flags = [f for f in reference_build()["build_flags"]
                 if f != "--enable-libx264"]
        self.assertRefused(req(), build(build_flags=flags),
                           "encoder_flag_missing")

    def test_version3_bascule_gpl3(self):
        flags = reference_build()["build_flags"] + ["--enable-version3"]
        v = validate_route(req(), build(build_flags=flags))
        self.assertTrue(v.ok, v.reasons)
        self.assertEqual(v.binary_licence, "GPL-3.0-or-later")
        self.assertRefused(req(), build(build_flags=["--enable-version3"]),
                           "version3")


class TestEstimationBornee(unittest.TestCase):
    def test_intervalle_jamais_un_point(self):
        for mode, over in (("crf", {}),
                           ("cqp", {"bitrate_mode": "cqp", "crf": None,
                                    "qp": 23})):
            v = validate_route(req(**over), build())
            lo, hi = v.size_estimate_bytes
            self.assertLess(lo, hi, mode)

    def test_cqp_intervalle_plus_large_que_crf(self):
        crf = validate_route(req(), build()).size_estimate_bytes
        cqp = validate_route(req(bitrate_mode="cqp", crf=None, qp=23),
                             build()).size_estimate_bytes
        self.assertGreater(cqp[1] / cqp[0], crf[1] / crf[0])

    def test_qualite_et_duree_monotones(self):
        sizes = [validate_route(req(crf=q), build()).size_estimate_bytes
                 for q in (18, 23, 28)]
        self.assertGreater(sizes[0][1], sizes[1][1])
        self.assertGreater(sizes[1][1], sizes[2][1])
        court = validate_route(req(duration_s=30), build())
        long = validate_route(req(duration_s=120), build())
        self.assertGreater(long.size_estimate_bytes[0],
                           court.size_estimate_bytes[1])

    def test_av1_plus_petit_que_h264_a_qualite_egale(self):
        h = validate_route(req(), build()).size_estimate_bytes
        a = validate_route(req(video_codec="av1"), build())
        self.assertLess(a.size_estimate_bytes[1], h[1])


if __name__ == "__main__":
    unittest.main()
