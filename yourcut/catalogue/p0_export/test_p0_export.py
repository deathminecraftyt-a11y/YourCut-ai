"""Tests logique pure P0 pipeline export (aucune E/S, aucun FFmpeg)."""
import unittest

from yourcut.catalogue.p0_export.pipeline import (
    ROUTES, ffmpeg_installer_gate, plan_export, plan_hash, qa_gate,
    transition, verify_manifest,
)

SHA = "a" * 64
REQ = {"delivery_preset_id": "yourcut-shorts", "source_asset_id": "asset_1",
       "project_id": "proj_1", "revision": 3, "sequence_fps": 25,
       "output_name": "short.mp4"}


class Routes(unittest.TestCase):
    def test_seven_delivery_presets_closed(self):
        self.assertEqual(len(ROUTES), 7)
        self.assertTrue(all(k.startswith("yourcut-") for k in ROUTES))

    def test_no_route_claimed_ready_today(self):
        # Honnêteté P0 : fps moteur figé + presets manquants => rien n'est
        # "ready" tant que les zones export/engines/qa n'ont pas corrigé.
        self.assertTrue(all(r.status == "blocked" for r in ROUTES.values()))
        self.assertTrue(all(r.blockers for r in ROUTES.values()))

    def test_qa_spec_keeps_sequence_fps(self):
        spec = ROUTES["yourcut-shorts"].qa_spec()
        self.assertEqual(spec["expected"]["fps"], "sequence")
        self.assertEqual(spec["loudness"]["target_lufs"], -14.0)
        self.assertTrue(spec["sha256_required"])


class Plan(unittest.TestCase):
    def test_blocked_route_refused_by_default(self):
        with self.assertRaises(ValueError):
            plan_export(REQ)

    def test_plan_preview_of_blocked_route(self):
        plan = plan_export(REQ, allow_blocked=True)
        self.assertEqual(plan["mcp_tool"], "yourcut.render_create")
        self.assertEqual(plan["approval"], "enhanced")
        self.assertFalse(plan["applied"])
        self.assertEqual(plan["steps"][0], "preset_resolve")
        self.assertEqual(plan["steps"][-1], "publish_gate")
        self.assertEqual(plan["plan_hash"], plan_hash(plan))

    def test_forbidden_and_unknown_keys_refused(self):
        for bad in ({"path": "/etc/passwd"}, {"filter_complex": "x"},
                    {"surprise": 1}):
            with self.assertRaises(ValueError):
                plan_export({**REQ, **bad}, allow_blocked=True)

    def test_unknown_preset_and_bad_ids_refused(self):
        with self.assertRaises(ValueError):
            plan_export({**REQ, "delivery_preset_id": "libre"},
                        allow_blocked=True)
        with self.assertRaises(ValueError):
            plan_export({**REQ, "source_asset_id": "../x"},
                        allow_blocked=True)

    def test_output_name_container_enforced(self):
        with self.assertRaises(ValueError):
            plan_export({**REQ, "output_name": "short.mov"},
                        allow_blocked=True)
        with self.assertRaises(ValueError):
            plan_export({**REQ, "output_name": "a/short.mp4"},
                        allow_blocked=True)


class StatesQaManifest(unittest.TestCase):
    def test_done_requires_qa_pass(self):
        self.assertEqual(transition("queued", "rendering"), "rendering")
        self.assertEqual(transition("rendering", "qa"), "qa")
        with self.assertRaises(ValueError):
            transition("qa", "done")
        with self.assertRaises(ValueError):
            transition("qa", "done", qa_status="warn")
        self.assertEqual(transition("qa", "done", qa_status="pass"), "done")
        self.assertEqual(transition("qa", "done_with_warnings",
                                    qa_status="warn"), "done_with_warnings")
        with self.assertRaises(ValueError):
            transition("done", "rendering")

    def test_qa_gate(self):
        ok = {"status": "pass", "file_sha256": SHA, "unverified": ["réel"]}
        self.assertTrue(qa_gate(ok)["publishable"])
        self.assertFalse(qa_gate({**ok, "status": "fail"})["publishable"])
        warn = {**ok, "status": "warn"}
        self.assertFalse(qa_gate(warn)["publishable"])
        self.assertTrue(qa_gate(warn, warnings_acknowledged=True)
                        ["publishable"])
        with self.assertRaises(ValueError):
            qa_gate({"status": "pass", "file_sha256": SHA})  # unverified absent
        with self.assertRaises(ValueError):
            qa_gate({**ok, "file_sha256": "xyz"})

    def test_manifest(self):
        manifest = {"input_sha256": "b" * 64, "output_sha256": SHA,
                    "output_size_bytes": 1234, "delivery_preset_version": 1,
                    "engine_preset_version": 1, "qa_report_sha256": "c" * 64,
                    "ffmpeg_version": "7.1", "ffmpeg_build_sha256": "d" * 64}
        self.assertTrue(verify_manifest(
            manifest, actual_output_sha256=SHA,
            actual_output_size_bytes=1234)["ok"])
        self.assertFalse(verify_manifest(
            manifest, actual_output_sha256="e" * 64,
            actual_output_size_bytes=1234)["ok"])
        self.assertFalse(verify_manifest(
            manifest, actual_output_sha256=SHA,
            actual_output_size_bytes=999)["ok"])
        del manifest["qa_report_sha256"]
        self.assertFalse(verify_manifest(
            manifest, actual_output_sha256=SHA,
            actual_output_size_bytes=1234)["ok"])


class FfmpegInstaller(unittest.TestCase):
    BASE = {"version": "7.1", "platform": "linux-x86_64",
            "build_flags": ["--enable-gpl"], "encoders": ["libx264", "aac"],
            "binary_sha256": SHA, "source_archive_sha256": "b" * 64,
            "separate_process": True, "licence_files_included": True,
            "corresponding_source_offered": True,
            "notices_in_third_party": True}

    def test_gpl_build_embeddable_with_obligations(self):
        verdict = ffmpeg_installer_gate(self.BASE)
        self.assertTrue(verdict["embeddable"])
        self.assertEqual(verdict["licence"], "GPL-2.0-or-later")
        self.assertTrue(any("brevets" in o for o in verdict["obligations"]))

    def test_nonfree_never_embeddable(self):
        verdict = ffmpeg_installer_gate(
            {**self.BASE, "build_flags": ["--enable-nonfree"]})
        self.assertFalse(verdict["embeddable"])

    def test_unpinned_or_linked_refused(self):
        for patch in ({"binary_sha256": ""}, {"version": ""},
                      {"separate_process": False},
                      {"corresponding_source_offered": False},
                      {"platform": "amiga"}):
            self.assertFalse(
                ffmpeg_installer_gate({**self.BASE, **patch})["embeddable"],
                patch)

    def test_lgpl_without_gpl_encoders(self):
        verdict = ffmpeg_installer_gate(
            {**self.BASE, "build_flags": [], "encoders": ["aac"]})
        self.assertEqual(verdict["licence"], "LGPL-2.1-or-later")
        self.assertTrue(verdict["embeddable"])


if __name__ == "__main__":
    unittest.main()
