"""Tests du contrat QC conteneur/codecs — logique pure, aucun média."""

import copy
import json
import unittest

from yourcut.catalogue.container_qc_sim import (
    ContainerQcError,
    evaluate_container_qc,
    get_profile,
    list_profiles,
)
from yourcut.catalogue.container_qc_sim.contract import (
    HOST_SCHEMA,
    REQUEST_SCHEMA,
)


def r(num, den=1):
    return {"num": num, "den": den}


def host():
    return {
        "schema": HOST_SCHEMA,
        "export_id": "export-1",
        "container": "mp4",
        "duration_seconds": r(60),
        "file_size_bytes": 61_875_000,
        "average_total_bitrate_bps": 8_250_000,
        "tracks": [
            {"track_id": "v1", "kind": "video", "codec": "h264",
             "duration_seconds": r(60), "average_bitrate_bps": 8_000_000,
             "width": 1920, "height": 1080, "fps": r(30)},
            {"track_id": "a1", "kind": "audio", "codec": "aac",
             "duration_seconds": r(60), "average_bitrate_bps": 192_000,
             "sample_rate_hz": 48000, "channels": 2},
        ],
    }


def request():
    return {
        "schema": REQUEST_SCHEMA,
        "profile": "web_1080p30_mp4_h264_aac",
        "expected_duration_seconds": r(60),
        "duration_tolerance_seconds": r(1, 2),
        "max_size_deviation_ratio": r(1, 20),
        "correction_policy": "propose_review_only",
    }


def requirements_request():
    req = request()
    del req["profile"]
    req["requirements"] = {
        "container": "mp4",
        "expected_tracks": [
            {"kind": "video", "codec": "h264", "width": 1920,
             "height": 1080, "fps": r(60, 2)},
            {"kind": "audio", "codec": "aac", "sample_rate_hz": 48000,
             "channels": 2},
        ],
        "min_total_bitrate_bps": 2_000_000,
        "max_total_bitrate_bps": 20_000_000,
    }
    return req


class ContainerQcTest(unittest.TestCase):
    def assert_code(self, code, h, req):
        with self.assertRaises(ContainerQcError) as ctx:
            evaluate_container_qc(h, req)
        self.assertEqual(ctx.exception.code, code)

    # --- chemins conformes -------------------------------------------
    def test_conforming_profile_exact_calculations(self):
        report = evaluate_container_qc(host(), request())
        self.assertEqual(report["verdict"], "conforming_declared")
        self.assertEqual(report["findings"], [])
        self.assertIsNone(report["candidate"])
        self.assertEqual(report["measurement_status"], "declared_unverified")
        self.assertFalse(report["applied"])
        self.assertFalse(report["auto_reencode"])
        self.assertFalse(report["published"])
        # 8 250 000 bps × 60 s / 8 = 61 875 000 octets exactement.
        self.assertEqual(report["calculations"]["estimated_size_bytes"],
                         {"num": 61_875_000, "den": 1})
        self.assertEqual(report["calculations"]["size_deviation_ratio"],
                         {"num": 0, "den": 1})
        self.assertEqual(report["declared"]["sum_track_bitrates_bps"],
                         8_192_000)
        self.assertEqual(report["declared"]["container_overhead_bitrate_bps"],
                         58_000)
        self.assertEqual(report["declared"]["container_overhead_ratio"],
                         {"num": 29, "den": 4096})
        video = report["tracks"][0]
        self.assertEqual(video["bitrate_share_of_track_sum"],
                         {"num": 125, "den": 128})
        json.dumps(report)  # sérialisable, aucun objet interne

    def test_conforming_requirements_and_unreduced_fps(self):
        # fps attendu 60/2 == 30/1 après normalisation rationnelle.
        report = evaluate_container_qc(host(), requirements_request())
        self.assertEqual(report["verdict"], "conforming_declared")
        self.assertEqual(report["target"]["kind"], "requirements")

    def test_every_profile_is_reachable_and_conforming(self):
        # Chaque profil fermé doit être atteignable : construire un
        # export décrit exactement conforme et l'exiger.
        for name in list_profiles():
            with self.subTest(profile=name):
                profile = get_profile(name)
                tracks = []
                total = 0
                for i, exp in enumerate(profile["expected_tracks"]):
                    track = {"track_id": f"t{i}", "duration_seconds": r(60)}
                    track.update(copy.deepcopy(exp))
                    bitrate = {"video": 8_000_000, "audio": 192_000,
                               "subtitle": 10_000}[exp["kind"]]
                    if name == "master_1080p25_mov_prores_pcm":
                        bitrate = 100_000_000 if exp["kind"] == "video" \
                            else 1_536_000
                    if name == "audio_wav_pcm_48000_stereo":
                        bitrate = 1_536_000
                    track["average_bitrate_bps"] = bitrate
                    total += bitrate
                    tracks.append(track)
                total_bitrate = total + total // 100
                h = {"schema": HOST_SCHEMA, "export_id": "exp-x",
                     "container": profile["container"],
                     "duration_seconds": r(60),
                     "file_size_bytes": total_bitrate * 60 // 8,
                     "average_total_bitrate_bps": total_bitrate,
                     "tracks": tracks}
                req = request()
                req["profile"] = name
                report = evaluate_container_qc(h, req)
                self.assertEqual(report["verdict"], "conforming_declared",
                                 report["findings"])

    def test_profile_copy_mutation_has_no_effect(self):
        profile = get_profile("web_1080p30_mp4_h264_aac")
        profile["container"] = "webm"
        profile["expected_tracks"][0]["codec"] = "vp9"
        report = evaluate_container_qc(host(), request())
        self.assertEqual(report["verdict"], "conforming_declared")

    def test_duplicate_signatures_allowed_as_multiset(self):
        # Deux pistes audio identiques (ids distincts) : multi-ensemble.
        h = host()
        twin = copy.deepcopy(h["tracks"][1])
        twin["track_id"] = "a2"
        h["tracks"].append(twin)
        h["average_total_bitrate_bps"] = 8_450_000
        h["file_size_bytes"] = 8_450_000 * 60 // 8
        req = requirements_request()
        req["requirements"]["expected_tracks"].append(
            {"kind": "audio", "codec": "aac", "sample_rate_hz": 48000,
             "channels": 2})
        report = evaluate_container_qc(h, req)
        self.assertEqual(report["verdict"], "conforming_declared")
        self.assertIsNone(report["calculations"]["primary_deltas"]["audio"])

    # --- constats QC (rapport, pas refus) ----------------------------
    def test_fps_30000_1001_is_not_30(self):
        h = host()
        h["tracks"][0]["fps"] = r(30000, 1001)
        report = evaluate_container_qc(h, request())
        self.assertEqual(report["verdict"], "nonconforming_declared")
        self.assertIn("missing_expected_track:video:h264:1920x1080:30/1",
                      report["findings"])
        self.assertIn(
            "unexpected_declared_track:video:h264:1920x1080:30000/1001",
            report["findings"])
        delta = report["calculations"]["primary_deltas"]["video"]
        self.assertEqual(delta["fps_delta"], {"num": -30, "den": 1001})

    def test_dimension_and_audio_deltas_exact(self):
        h = host()
        h["tracks"][0]["width"] = 1280
        h["tracks"][0]["height"] = 720
        h["tracks"][1]["sample_rate_hz"] = 44100
        h["tracks"][1]["channels"] = 1
        report = evaluate_container_qc(h, request())
        self.assertEqual(report["verdict"], "nonconforming_declared")
        deltas = report["calculations"]["primary_deltas"]
        self.assertEqual(deltas["video"]["width_delta"], -640)
        self.assertEqual(deltas["video"]["height_delta"], -360)
        self.assertEqual(deltas["audio"]["sample_rate_delta_hz"], -3900)
        self.assertEqual(deltas["audio"]["channels_delta"], -1)

    def test_incompatible_container_codec_is_finding_not_refusal(self):
        h = host()
        h["container"] = "webm"  # h264/aac hors matrice webm du contrat
        report = evaluate_container_qc(h, request())
        self.assertEqual(report["verdict"], "incompatible_declared")
        self.assertIn("container_codec_incompatible:v1:webm:video:h264",
                      report["findings"])
        self.assertIn("container_mismatch:webm!=mp4", report["findings"])
        self.assertFalse(report["tracks"][0]["container_compatible"])
        self.assertEqual(report["candidate"]["kind"], "review_only")
        self.assertIn("review_codec_compatibility",
                      report["candidate"]["review_actions"])
        self.assertFalse(report["candidate"]["applied"])

    def test_duration_bitrate_size_findings_and_boundaries(self):
        # Bornes incluses : écart durée == tolérance, débit == max,
        # écart taille == tolérance -> conforme.
        h = host()
        h["duration_seconds"] = r(121, 2)
        for track in h["tracks"]:
            track["duration_seconds"] = r(121, 2)
        h["average_total_bitrate_bps"] = 20_000_000
        h["tracks"][0]["average_bitrate_bps"] = 19_800_000
        estimated = 20_000_000 * 121 // 16  # 20M × 60,5 / 8
        h["file_size_bytes"] = estimated + estimated // 20
        report = evaluate_container_qc(h, request())
        self.assertEqual(report["verdict"], "conforming_declared",
                         report["findings"])
        self.assertIn("duration_delta_nonzero_within_tolerance",
                      report["warnings"])
        # Juste au-delà de chaque borne, variantes indépendantes
        # (muter durée/débit changerait aussi la taille estimée).
        variants = []
        v = copy.deepcopy(h); v["file_size_bytes"] += 1
        variants.append((v, "size_deviation_out_of_tolerance"))
        v = copy.deepcopy(h)
        v["average_total_bitrate_bps"] = 20_000_001
        v["file_size_bytes"] = 20_000_001 * 121 // 16
        variants.append((v, "total_bitrate_above_max"))
        v = copy.deepcopy(h); v["duration_seconds"] = r(61)
        v["file_size_bytes"] = 20_000_000 * 61 // 8
        variants.append((v, "duration_out_of_tolerance"))
        for variant, finding in variants:
            report = evaluate_container_qc(variant, request())
            self.assertEqual(report["verdict"], "nonconforming_declared")
            self.assertIn(finding, report["findings"])

    def test_track_duration_short_is_finding_with_delta(self):
        h = host()
        h["tracks"][1]["duration_seconds"] = r(55)
        report = evaluate_container_qc(h, request())
        self.assertIn("track_duration_out_of_tolerance:a1", report["findings"])
        audio = report["tracks"][1]
        self.assertEqual(audio["duration_delta_vs_container_seconds"],
                         {"num": -5, "den": 1})
        self.assertEqual(audio["duration_delta_vs_expected_seconds"],
                         {"num": -5, "den": 1})

    def test_estimated_size_fractional_exact(self):
        h = host()
        h["duration_seconds"] = r(1, 3)
        for track in h["tracks"]:
            track["duration_seconds"] = r(1, 3)
        h["average_total_bitrate_bps"] = 8_192_001
        # estimé = 8192001/24 = 2730667/8 (fraction réduite) ;
        # déclarée arrondie au plus proche, écart exact 5/8 d'octet.
        h["file_size_bytes"] = 341_334
        req = request()
        req["expected_duration_seconds"] = r(1, 3)
        req["duration_tolerance_seconds"] = r(0)
        req["max_size_deviation_ratio"] = r(1, 2)
        report = evaluate_container_qc(h, req)
        self.assertEqual(report["calculations"]["estimated_size_bytes"],
                         {"num": 2_730_667, "den": 8})
        self.assertEqual(report["calculations"]["size_deviation_bytes"],
                         {"num": 5, "den": 8})

    def test_reencode_plan_candidate_never_applied(self):
        h = host()
        h["tracks"][0]["width"] = 1280
        req = request()
        req["correction_policy"] = "propose_reencode_plan_only"
        report = evaluate_container_qc(h, req)
        self.assertEqual(report["candidate"]["kind"],
                         "reencode_plan_candidate")
        self.assertFalse(report["candidate"]["applied"])
        self.assertFalse(report["candidate"]["auto_reencode"])
        self.assertFalse(report["candidate"]["published"])
        self.assertEqual(report["candidate"]["requires"],
                         ["exact_plan", "preview", "human_approval"])
        req["correction_policy"] = "none"
        self.assertIsNone(evaluate_container_qc(h, req)["candidate"])

    def test_claimed_verdict_more_optimistic_refused(self):
        h = host()
        h["tracks"][0]["width"] = 1280
        req = request()
        req["claimed_verdict"] = "conforming_declared"
        self.assert_code("claimed_verdict_not_supported", h, req)
        # Revendiquer nonconforming quand incompatible : trop optimiste.
        h2 = host()
        h2["container"] = "webm"
        req["claimed_verdict"] = "nonconforming_declared"
        self.assert_code("claimed_verdict_not_supported", h2, req)
        # Revendiquer le verdict calculé ou plus pessimiste : accepté.
        req["claimed_verdict"] = "incompatible_declared"
        self.assertEqual(evaluate_container_qc(h2, req)["verdict"],
                         "incompatible_declared")

    # --- refus nommés : structure et ensembles fermés ----------------
    def test_unknown_keys_everywhere(self):
        h = host(); h["extra"] = 1
        self.assert_code("unknown_key", h, request())
        h = host(); h["tracks"][0]["sample_rate_hz"] = 48000
        self.assert_code("unknown_key", h, request())
        h = host(); h["tracks"][1]["width"] = 1920
        self.assert_code("unknown_key", h, request())
        h = host(); h["duration_seconds"]["extra"] = 1
        self.assert_code("unknown_key", h, request())
        req = requirements_request()
        req["requirements"]["expected_tracks"][0]["track_id"] = "v1"
        self.assert_code("unknown_key", host(), req)
        req = request(); req["extra"] = 1
        self.assert_code("unknown_key", host(), req)

    def test_missing_keys_and_schemas(self):
        h = host(); del h["tracks"]
        self.assert_code("missing_key", h, request())
        h = host(); h["schema"] = "autre/1"
        self.assert_code("unknown_schema", h, request())
        req = request(); req["schema"] = HOST_SCHEMA
        self.assert_code("unknown_schema", host(), req)

    def test_profile_xor_requirements(self):
        req = request()
        req["requirements"] = requirements_request()["requirements"]
        self.assert_code("profile_xor_requirements", host(), req)
        req = request(); del req["profile"]
        self.assert_code("profile_xor_requirements", host(), req)
        req = request(); req["profile"] = "profil_invente"
        self.assert_code("unknown_profile", host(), req)
        req = request(); req["profile"] = "WEB_1080P30_MP4_H264_AAC"
        self.assert_code("unknown_profile", host(), req)

    def test_closed_sets_no_normalization(self):
        h = host(); h["container"] = "MP4"
        self.assert_code("unknown_container", h, request())
        h = host(); h["container"] = "avi"
        self.assert_code("unknown_container", h, request())
        h = host(); h["tracks"][0]["codec"] = "H264"
        self.assert_code("unknown_codec", h, request())
        h = host(); h["tracks"][0]["codec"] = "aac"  # codec audio en vidéo
        self.assert_code("unknown_codec", h, request())
        h = host(); h["tracks"][0]["kind"] = "data"
        self.assert_code("unknown_track_kind", h, request())
        h = host(); h["tracks"][1]["sample_rate_hz"] = 47000
        self.assert_code("unknown_sample_rate", h, request())

    def test_bool_float_string_disguises_refused(self):
        for mutate in (
                lambda h: h["tracks"][0].update(width=True),
                lambda h: h["tracks"][0].update(width=1920.0),
                lambda h: h["tracks"][0].update(fps=29.97),
                lambda h: h["tracks"][0].update(fps={"num": 30.0, "den": 1}),
                lambda h: h["tracks"][0].update(fps={"num": True, "den": 1}),
                lambda h: h.update(file_size_bytes="61875000"),
                lambda h: h.update(average_total_bitrate_bps=False),
                lambda h: h["tracks"][1].update(channels=True),
                lambda h: h.update(duration_seconds=60),
        ):
            h = host(); mutate(h)
            with self.assertRaises(ContainerQcError):
                evaluate_container_qc(h, request())

    def test_rational_bounds(self):
        h = host(); h["tracks"][0]["fps"] = r(30, 0)
        self.assert_code("not_exact_rational", h, request())
        h = host(); h["tracks"][0]["fps"] = r(30, -1)
        self.assert_code("not_exact_rational", h, request())
        h = host(); h["tracks"][0]["fps"] = {"num": 10 ** 19, "den": 1}
        self.assert_code("rational_out_of_bounds", h, request())
        h = host(); h["tracks"][0]["fps"] = r(0)
        self.assert_code("fps_out_of_bounds", h, request())
        h = host(); h["tracks"][0]["fps"] = r(241)
        self.assert_code("fps_out_of_bounds", h, request())

    def test_paths_secrets_commands_auto_refused_named(self):
        h = host(); h["path"] = "/tmp/x.mp4"
        self.assert_code("path_field_forbidden", h, request())
        h = host(); h["tracks"][0]["url"] = "https://example.invalid/x"
        self.assert_code("path_field_forbidden", h, request())
        h = host(); h["export_id"] = "../export"
        self.assert_code("invalid_opaque_id", h, request())
        req = request(); req["api_key"] = "x"
        self.assert_code("secret_field_forbidden", host(), req)
        req = request(); req["ffmpeg_args"] = ["-c:v", "libx264"]
        self.assert_code("command_field_forbidden", host(), req)
        h = host(); h["auto_reencode"] = True
        self.assert_code("auto_action_forbidden", h, request())
        req = request(); req["publish"] = True
        self.assert_code("auto_action_forbidden", host(), req)
        for policy in ("auto_reencode", "reencode", "publish", "auto"):
            req = request(); req["correction_policy"] = policy
            self.assert_code("auto_action_forbidden", host(), req)
        req = request(); req["correction_policy"] = "demander_a_l_humain"
        self.assert_code("unknown_correction_policy", host(), req)

    def test_duplicates_and_counts(self):
        h = host(); h["tracks"][1]["track_id"] = "v1"
        self.assert_code("duplicate_track", h, request())
        h = host(); h["tracks"] = []
        self.assert_code("track_count_out_of_bounds", h, request())
        h = host()
        h["tracks"] = [{"track_id": "s1", "kind": "subtitle",
                        "codec": "mov_text", "duration_seconds": r(60),
                        "average_bitrate_bps": 10_000}]
        self.assert_code("no_av_track", h, request())
        h = host()
        h["tracks"] = [dict(h["tracks"][0], track_id=f"v{i}")
                       for i in range(5)]
        self.assert_code("track_count_out_of_bounds", h, request())

    def test_integer_bounds(self):
        for key, value in (("width", 15), ("width", 16385),
                           ("height", 0), ("average_bitrate_bps", 9_999)):
            h = host(); h["tracks"][0][key] = value
            self.assert_code("integer_out_of_bounds", h, request())
        h = host(); h["tracks"][1]["channels"] = 9
        self.assert_code("integer_out_of_bounds", h, request())
        h = host(); h["file_size_bytes"] = 0
        self.assert_code("integer_out_of_bounds", h, request())
        h = host(); h["duration_seconds"] = r(86401)
        self.assert_code("duration_out_of_bounds", h, request())

    # --- refus nommés : incohérences dures ---------------------------
    def test_hard_incoherences_refused(self):
        h = host(); h["average_total_bitrate_bps"] = 8_000_000  # < somme
        self.assert_code("total_bitrate_below_track_sum", h, request())
        h = host()
        h["average_total_bitrate_bps"] = 8_192_000 * 3 // 2 + 1
        h["file_size_bytes"] = h["average_total_bitrate_bps"] * 60 // 8
        self.assert_code("container_overhead_incoherent", h, request())
        h = host(); h["file_size_bytes"] = 61_875_000 * 2
        self.assert_code("size_duration_bitrate_incoherent", h, request())
        h = host(); h["tracks"][1]["duration_seconds"] = r(63)
        self.assert_code("track_duration_exceeds_container", h, request())
        # À la borne exacte (+2 s) : constat, pas refus.
        h = host(); h["tracks"][1]["duration_seconds"] = r(62)
        report = evaluate_container_qc(h, request())
        self.assertIn("track_duration_out_of_tolerance:a1", report["findings"])
        # Écart taille exactement 50 % : constat, pas refus dur.
        h = host(); h["file_size_bytes"] = 61_875_000 * 3 // 2
        report = evaluate_container_qc(h, request())
        self.assertIn("size_deviation_out_of_tolerance", report["findings"])

    def test_impossible_requirements_refused(self):
        req = requirements_request()
        req["requirements"]["container"] = "webm"  # h264/aac impossibles
        self.assert_code("requirements_incompatible", host(), req)
        req = requirements_request()
        req["requirements"]["min_total_bitrate_bps"] = 30_000_000
        self.assert_code("bitrate_bounds_incoherent", host(), req)
        req = requirements_request()
        req["requirements"]["expected_tracks"] = [
            {"kind": "subtitle", "codec": "mov_text"}]
        self.assert_code("no_av_track", host(), req)

    def test_tolerance_bounds(self):
        req = request(); req["duration_tolerance_seconds"] = r(60)
        self.assert_code("tolerance_out_of_bounds", host(), req)
        req = request(); req["duration_tolerance_seconds"] = r(-1, 2)
        self.assert_code("tolerance_out_of_bounds", host(), req)
        req = request(); req["max_size_deviation_ratio"] = r(3, 4)
        self.assert_code("tolerance_out_of_bounds", host(), req)
        req = request(); req["expected_duration_seconds"] = r(0)
        self.assert_code("duration_out_of_bounds", host(), req)

    def test_structure_guards(self):
        h = host(); h[1] = "x"
        self.assert_code("non_string_key", h, request())
        h = host()
        deep = current = {}
        for _ in range(12):
            current["x"] = {}
            current = current["x"]
        h["extra"] = deep
        self.assert_code("structure_too_deep", h, request())
        self.assert_code("not_an_object", [], request())
        h = host(); h["tracks"] = {"v1": {}}
        self.assert_code("not_a_list", h, request())

    # --- bornes, troncatures, pureté ---------------------------------
    def test_truncations_signaled_with_totals(self):
        # 16 pistes déclarées incompatibles et inattendues, durées
        # fausses : constats, pistes et signatures tronqués, signalés.
        tracks = []
        for i in range(4):
            tracks.append({"track_id": f"v{i}", "kind": "video",
                           "codec": "prores", "duration_seconds": r(30),
                           "average_bitrate_bps": 1_000_000,
                           "width": 1919, "height": 1079, "fps": r(24)})
        for i in range(8):
            tracks.append({"track_id": f"a{i}", "kind": "audio",
                           "codec": "flac", "duration_seconds": r(30),
                           "average_bitrate_bps": 100_000,
                           "sample_rate_hz": 44100, "channels": 1})
        for i in range(4):
            tracks.append({"track_id": f"s{i}", "kind": "subtitle",
                           "codec": "ass", "duration_seconds": r(30),
                           "average_bitrate_bps": 10_000})
        sum_bitrates = 4 * 1_000_000 + 8 * 100_000 + 4 * 10_000
        # Surcoût 10 % + écart durée non nul dans la tolérance :
        # 4 avertissements dimensions impaires + 2 autres > 4 affichés.
        total_bitrate = sum_bitrates * 11 // 10
        h = {"schema": HOST_SCHEMA, "export_id": "big", "container": "mp4",
             "duration_seconds": r(241, 4),
             "file_size_bytes": total_bitrate * 241 // 32,
             "average_total_bitrate_bps": total_bitrate, "tracks": tracks}
        report = evaluate_container_qc(h, request())
        self.assertEqual(report["verdict"], "incompatible_declared")
        self.assertTrue(report["findings_truncated"])
        self.assertGreater(report["findings_total"],
                           len(report["findings"]))
        self.assertEqual(len(report["findings"]), 16)
        self.assertTrue(report["tracks_truncated"])
        self.assertEqual(report["tracks_total"], 16)
        self.assertEqual(len(report["tracks"]), 8)
        self.assertTrue(report["unexpected_declared_tracks_truncated"])
        self.assertEqual(report["unexpected_declared_tracks_total"], 16)
        self.assertTrue(report["warnings_truncated"])
        self.assertGreater(report["warnings_total"], len(report["warnings"]))

    def test_purity_idempotence_no_floats(self):
        h, req = host(), request()
        h_before, req_before = copy.deepcopy(h), copy.deepcopy(req)
        first = evaluate_container_qc(h, req)
        second = evaluate_container_qc(h, req)
        self.assertEqual(first, second)
        self.assertEqual(h, h_before)
        self.assertEqual(req, req_before)

        def no_floats(obj):
            if isinstance(obj, float):
                return False
            if isinstance(obj, dict):
                return all(no_floats(v) for v in obj.values())
            if isinstance(obj, list):
                return all(no_floats(v) for v in obj)
            return True

        self.assertTrue(no_floats(first))

    def test_track_reorder_same_report_id_and_verdict(self):
        h = host()
        h["tracks"] = list(reversed(h["tracks"]))
        reordered = evaluate_container_qc(h, request())
        normal = evaluate_container_qc(host(), request())
        self.assertEqual(reordered["report_id"], normal["report_id"])
        self.assertEqual(reordered["verdict"], normal["verdict"])
        # Un fps différent change l'identité du rapport.
        h2 = host(); h2["tracks"][0]["fps"] = r(30000, 1001)
        self.assertNotEqual(
            evaluate_container_qc(h2, request())["report_id"],
            normal["report_id"])

    def test_critic_explicit_null_claimed_verdict_refused(self):
        req = request(); req["claimed_verdict"] = None
        self.assert_code("unknown_verdict", host(), req)
        req = request(); req["claimed_verdict"] = ["conforming_declared"]
        self.assert_code("unknown_verdict", host(), req)
        req = request(); req["profile"] = None
        self.assert_code("unknown_profile", host(), req)

    def test_critic_oversized_object_refused(self):
        h = host()
        h["extra"] = {f"k{i}": i for i in range(100)}
        self.assert_code("structure_too_large", h, request())

    def test_critic_duplicate_missing_signature_counted_in_list(self):
        # Constats = codes uniques ; la liste des manquantes, elle,
        # compte les occurrences du multi-ensemble.
        req = requirements_request()
        for _ in range(2):
            req["requirements"]["expected_tracks"].append(
                {"kind": "audio", "codec": "aac", "sample_rate_hz": 48000,
                 "channels": 2})
        report = evaluate_container_qc(host(), req)
        self.assertEqual(report["missing_expected_tracks_total"], 2)
        self.assertEqual(
            report["findings"].count(
                "missing_expected_track:audio:aac:48000hz:2ch"), 1)

    def test_odd_dimensions_warning_not_finding_by_itself(self):
        req = requirements_request()
        req["requirements"]["expected_tracks"][0]["width"] = 1919
        h = host(); h["tracks"][0]["width"] = 1919
        report = evaluate_container_qc(h, req)
        self.assertEqual(report["verdict"], "conforming_declared")
        self.assertIn("odd_video_dimensions:v1", report["warnings"])


if __name__ == "__main__":
    unittest.main()
