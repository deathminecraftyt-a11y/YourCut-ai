"""Tests du gate pipeline export unique — positifs et surtout négatifs.

Logique pure : aucun encodage, aucun binaire FFmpeg exercé (présence
seulement déclarée).
Lancer : python3 -m unittest \
  yourcut.catalogue.export_pipeline_gate_sim.tests.test_export_pipeline_gate
"""
import copy
import unittest

from yourcut.catalogue.export_route_sim import reference_build

from ..demo import base_request, run_demo
from ..gate import STAGES, ExportPipelineGate, evaluate


def req(**over):
    r = base_request()
    r.update(over)
    return r


def route_req(**over):
    r = base_request()
    r["route"].update(over)
    return r


def ffmpeg_req(**over):
    r = base_request()
    r["ffmpeg"].update(over)
    return r


def build_with(flags):
    b = reference_build()
    b["build_flags"] = flags
    return b


def stage(report, name):
    return next(s for s in report.stages if s.name == name)


class TestEvaluation(unittest.TestCase):
    def test_eligible_mais_pas_pret_sans_job_apercu_approbation(self):
        r = evaluate(req())
        self.assertTrue(r.ok_to_create_job, r.reasons)
        self.assertFalse(r.ready)
        self.assertEqual(r.status, "eligible_for_job")
        self.assertEqual([s.name for s in r.stages], list(STAGES))
        for name in ("route", "ffmpeg_declared", "licences",
                     "quality_decision"):
            self.assertEqual(stage(r, name).status, "pass", name)
        for name in ("job", "preview", "approval"):
            self.assertEqual(stage(r, name).status, "pending", name)
        self.assertEqual(r.video_encoder, "libx264")
        self.assertEqual(r.encoder_licence, "GPL-2.0-or-later")
        self.assertEqual(r.binary_licence, "GPL-2.0-or-later")
        self.assertTrue(r.patent_review_required)
        self.assertIn("patent_review_required_not_covered_by_licence",
                      r.warnings)
        lo, hi = r.size_estimate_bytes
        self.assertTrue(0 < lo < hi)
        self.assertEqual(len(r.fingerprint), 64)

    def test_ffmpeg_declare_absent_bloque_sans_repli(self):
        r = evaluate(ffmpeg_req(declared_present=False,
                                declared_version=None, build=None))
        self.assertFalse(r.ok_to_create_job)
        self.assertIn("ffmpeg_declared_absent_no_fallback", r.reasons)
        self.assertIn("licences_unverifiable_no_build_descriptor",
                      r.reasons)
        self.assertEqual(stage(r, "ffmpeg_declared").status, "blocked")
        self.assertEqual(stage(r, "route").status, "pass")
        self.assertIsNone(r.fingerprint)
        self.assertIsNone(r.binary_licence)

    def test_ffmpeg_present_sans_version_ou_sans_build_bloque(self):
        for over, code in (
                ({"declared_version": None},
                 "ffmpeg_declared_version_invalid_or_missing"),
                ({"declared_version": "/usr/bin/ffmpeg; rm -rf"},
                 "ffmpeg_declared_version_invalid_or_missing"),
                ({"declared_version": "7"},
                 "ffmpeg_declared_version_invalid_or_missing"),
                ({"build": None},
                 "ffmpeg_build_descriptor_missing_declared_present"),
                ({"declared_present": 1},
                 "ffmpeg_declared_present_not_bool"),
                ({"declared_present": "yes"},
                 "ffmpeg_declared_present_not_bool")):
            r = evaluate(ffmpeg_req(**over))
            self.assertFalse(r.ok_to_create_job, over)
            self.assertIn(code, r.reasons, over)

    def test_absent_avec_version_incoherent(self):
        r = evaluate(ffmpeg_req(declared_present=False, build=None))
        self.assertIn("ffmpeg_version_declared_but_absent", r.reasons)
        self.assertIn("ffmpeg_declared_absent_no_fallback", r.reasons)

    def test_nonfree_toujours_refuse_toutes_variantes(self):
        for flag in ("--enable-nonfree", "--ENABLE-NONFREE",
                     "enable_nonfree", " --enable-nonfree=1 "):
            build = reference_build()
            build["build_flags"] = build["build_flags"] + [flag]
            r = evaluate(ffmpeg_req(build=build))
            self.assertFalse(r.ok_to_create_job, flag)
            self.assertIn("ffmpeg_nonfree_forbidden", r.reasons, flag)
            self.assertEqual(stage(r, "licences").status, "blocked")

    def test_nonfree_refuse_meme_ffmpeg_declare_absent(self):
        build = reference_build()
        build["build_flags"] = build["build_flags"] + ["--enable-nonfree"]
        r = evaluate(ffmpeg_req(declared_present=False,
                                declared_version=None, build=build))
        self.assertIn("ffmpeg_nonfree_forbidden", r.reasons)
        self.assertIn("ffmpeg_declared_absent_no_fallback", r.reasons)
        self.assertIn("licences_unverifiable_ffmpeg_absent", r.reasons)

    def test_licences_gpl_sans_sources_ou_notices_bloque(self):
        for over, code in (
                ({"corresponding_sources_offered": False},
                 "gpl_sources_not_offered"),
                ({"licence_notices_present": False},
                 "licence_notices_missing")):
            build = reference_build()
            build.update(over)
            r = evaluate(ffmpeg_req(build=build))
            self.assertFalse(r.ok_to_create_job, over)
            self.assertIn(code, r.reasons)
            self.assertEqual(stage(r, "licences").status, "blocked")
            self.assertEqual(stage(r, "route").status, "pass")

    def test_encodeur_absent_du_build_bloque(self):
        build = reference_build()
        build["encoders_available"] = ["aac"]
        r = evaluate(ffmpeg_req(build=build))
        self.assertIn("encoder_not_in_build:libx264", r.reasons)
        self.assertFalse(r.ok_to_create_job)

    def test_route_invalide_bloque_etape_route(self):
        r = evaluate(route_req(container="webm"))  # h264+aac en webm
        self.assertFalse(r.ok_to_create_job)
        self.assertEqual(stage(r, "route").status, "blocked")
        self.assertTrue(any(x.startswith("route:container_")
                            for x in r.reasons), r.reasons)

    def test_crf_cqp_decision_marquee_jamais_tranchee(self):
        for over, declared in (
                ({}, "caller_declared_crf"),
                ({"bitrate_mode": "cqp", "crf": None, "qp": 23},
                 "caller_declared_cqp")):
            r = evaluate(route_req(**over))
            self.assertTrue(r.ok_to_create_job, r.reasons)
            self.assertEqual(r.quality_decision["decision_id"], "856")
            self.assertEqual(r.quality_decision["declared"], declared)
            self.assertEqual(r.quality_decision["status"],
                             "product_decision_pending_id856")
            self.assertTrue(any(w.startswith(
                "quality_decision_id856_pending:") for w in r.warnings))

    def test_crf_cqp_non_declare_bloque_sans_defaut(self):
        for over in ({"bitrate_mode": None, "crf": None},
                     {"bitrate_mode": "cbr", "crf": None},
                     {"bitrate_mode": "crf", "qp": 23},
                     {"bitrate_mode": "cqp", "qp": None}):
            r = evaluate(route_req(**over))
            self.assertFalse(r.ok_to_create_job, over)
            self.assertEqual(stage(r, "quality_decision").status,
                             "blocked", over)
            self.assertEqual(r.quality_decision["status"],
                             "product_decision_pending_id856")

    def test_marqueur_qualite_valeur_invalide_pas_presentee_valide(self):
        for over in ({"crf": True}, {"crf": 99},
                     {"bitrate_mode": "cqp", "crf": None, "qp": "23"}):
            r = evaluate(route_req(**over))
            self.assertFalse(r.ok_to_create_job, over)
            self.assertTrue(r.quality_decision["declared"].endswith(
                "_invalid_value"), r.quality_decision)

    def test_prores_marque_non_applicable(self):
        r = evaluate(route_req(video_codec="prores422hq",
                               container="mov", audio_codec="pcm24",
                               audio_bitrate_kbps=None,
                               bitrate_mode=None, crf=None))
        self.assertTrue(r.ok_to_create_job, r.reasons)
        self.assertEqual(r.quality_decision["declared"],
                         "not_applicable_prores_profile_fixed")
        self.assertIsNone(r.quality_decision["mode"])

    def test_entrees_hostiles_refus_type_sans_exception(self):
        cases = [None, [], "x", 42,
                 req(output_path="/tmp/x.mp4"),
                 req(command="ffmpeg -i a b"),
                 req(project_id="../evil"),
                 req(project_id=""),
                 req(route=None),
                 req(route={"video_codec": []}),
                 req(ffmpeg=None),
                 req(ffmpeg={"declared_present": True,
                             "declared_version": "7.1",
                             "build": reference_build(),
                             "ffmpeg_path": "/usr/bin/ffmpeg"}),
                 {1: "x"}]
        for case in cases:
            r = evaluate(case)
            self.assertFalse(r.ok_to_create_job, case)
            self.assertFalse(r.ready)
            self.assertTrue(r.reasons, case)
            self.assertEqual(r.quality_decision["decision_id"], "856")

    def test_empreinte_stable_60_egal_60_0_et_sensible_au_contenu(self):
        a = evaluate(req())
        b = evaluate(route_req(duration_s=60.0))
        self.assertEqual(a.fingerprint, b.fingerprint)
        c = evaluate(route_req(crf=24))
        self.assertNotEqual(a.fingerprint, c.fingerprint)


class TestPipeline(unittest.TestCase):
    def submit_ok(self, gate=None, request=None):
        gate = gate or ExportPipelineGate()
        report = gate.submit(request or req())
        self.assertEqual(report.status, "awaiting_preview", report.reasons)
        self.assertIsNotNone(report.job_id)
        return gate, report

    def preview_ok(self, gate, report, preview_id="apercu-1"):
        out = gate.record_preview(
            {"job_id": report.job_id, "preview_id": preview_id,
             "preview_kind": "proxy_clip",
             "fingerprint": report.fingerprint})
        self.assertEqual(out.status, "awaiting_approval", out.reasons)
        return out

    def test_chemin_complet_job_apercu_approbation(self):
        gate, submitted = self.submit_ok()
        self.assertFalse(submitted.ready)
        previewed = self.preview_ok(gate, submitted)
        self.assertFalse(previewed.ready)
        approved = gate.approve(
            {"job_id": submitted.job_id, "approver_id": "nlox",
             "preview_id": "apercu-1",
             "fingerprint": submitted.fingerprint})
        self.assertTrue(approved.ready)
        self.assertEqual(approved.status, "ready_simulated_not_encoded")
        self.assertTrue(all(s.status == "pass" for s in approved.stages))
        self.assertEqual(approved.reasons, ())

    def test_submit_bloque_ne_cree_aucun_job(self):
        gate = ExportPipelineGate()
        r = gate.submit(ffmpeg_req(declared_present=False,
                                   declared_version=None, build=None))
        self.assertEqual(r.status, "blocked")
        self.assertIsNone(r.job_id)
        snap = gate.snapshot()
        self.assertIsNone(snap.job_id)
        # Le pipeline reste libre pour une demande valide.
        self.submit_ok(gate)

    def test_pipeline_unique_un_seul_job_actif(self):
        gate, submitted = self.submit_ok()
        other = gate.submit(route_req(crf=24))
        self.assertIn("pipeline_busy_single_export", other.reasons)
        self.assertEqual(other.job_id, submitted.job_id)
        same = gate.submit(req())
        self.assertEqual(same.job_id, submitted.job_id)
        self.assertIn("duplicate_submit_ignored_same_job", same.warnings)

    def test_approbation_avant_apercu_refusee_etat_inchange(self):
        gate, submitted = self.submit_ok()
        r = gate.approve({"job_id": submitted.job_id,
                          "approver_id": "nlox",
                          "preview_id": "apercu-1",
                          "fingerprint": submitted.fingerprint})
        self.assertIn("approval_before_preview_refused", r.reasons)
        self.assertEqual(r.status, "awaiting_preview")
        self.assertFalse(r.ready)

    def test_apercu_empreinte_perimee_ou_type_refuse(self):
        gate, submitted = self.submit_ok()
        for payload, code in (
                ({"job_id": submitted.job_id, "preview_id": "a-1",
                  "preview_kind": "proxy_clip", "fingerprint": "0" * 64},
                 "preview_fingerprint_mismatch_stale"),
                ({"job_id": submitted.job_id, "preview_id": "a-1",
                  "preview_kind": "full_render",
                  "fingerprint": submitted.fingerprint},
                 "preview_kind_not_allowed:'full_render'"),
                ({"job_id": submitted.job_id, "preview_id": "../a",
                  "preview_kind": "proxy_clip",
                  "fingerprint": submitted.fingerprint},
                 "invalid_slug:preview_id"),
                ({"job_id": submitted.job_id, "preview_id": "a-1",
                  "preview_kind": "proxy_clip",
                  "fingerprint": submitted.fingerprint,
                  "output_path": "/tmp/a.mp4"},
                 "forbidden_key:output_path")):
            r = gate.record_preview(payload)
            self.assertIn(code, r.reasons, payload)
            self.assertEqual(r.status, "awaiting_preview")

    def test_approbation_mauvais_apercu_ou_empreinte_refusee(self):
        gate, submitted = self.submit_ok()
        self.preview_ok(gate, submitted)
        for payload, code in (
                ({"job_id": submitted.job_id, "approver_id": "nlox",
                  "preview_id": "autre",
                  "fingerprint": submitted.fingerprint},
                 "approval_preview_mismatch"),
                ({"job_id": submitted.job_id, "approver_id": "nlox",
                  "preview_id": "apercu-1", "fingerprint": "f" * 64},
                 "approval_fingerprint_mismatch_stale")):
            r = gate.approve(payload)
            self.assertIn(code, r.reasons)
            self.assertEqual(r.status, "awaiting_approval")
            self.assertFalse(r.ready)

    def test_nouvel_apercu_invalide_ancien_avant_approbation(self):
        gate, submitted = self.submit_ok()
        self.preview_ok(gate, submitted, "apercu-1")
        self.preview_ok(gate, submitted, "apercu-2")
        stale = gate.approve({"job_id": submitted.job_id,
                              "approver_id": "nlox",
                              "preview_id": "apercu-1",
                              "fingerprint": submitted.fingerprint})
        self.assertIn("approval_preview_mismatch", stale.reasons)
        ok = gate.approve({"job_id": submitted.job_id,
                           "approver_id": "nlox",
                           "preview_id": "apercu-2",
                           "fingerprint": submitted.fingerprint})
        self.assertTrue(ok.ready)

    def test_apercu_ou_approbation_apres_pret(self):
        gate, submitted = self.submit_ok()
        self.preview_ok(gate, submitted)
        payload = {"job_id": submitted.job_id, "approver_id": "nlox",
                   "preview_id": "apercu-1",
                   "fingerprint": submitted.fingerprint}
        self.assertTrue(gate.approve(payload).ready)
        dup = gate.approve(payload)
        self.assertTrue(dup.ready)
        self.assertIn("duplicate_approval_ignored", dup.warnings)
        other = gate.approve({**payload, "approver_id": "autre"})
        self.assertIn("approval_already_recorded", other.reasons)
        change = gate.record_preview(
            {"job_id": submitted.job_id, "preview_id": "apercu-2",
             "preview_kind": "poster_frame",
             "fingerprint": submitted.fingerprint})
        self.assertIn("preview_change_after_approval_refused",
                      change.reasons)
        self.assertTrue(change.ready)  # état prêt inchangé

    def test_cancel_et_close_liberent_le_pipeline(self):
        gate, submitted = self.submit_ok()
        cancelled = gate.cancel({"job_id": submitted.job_id})
        self.assertEqual(cancelled.status, "cancelled")
        stale = gate.record_preview(
            {"job_id": submitted.job_id, "preview_id": "a-1",
             "preview_kind": "proxy_clip",
             "fingerprint": submitted.fingerprint})
        self.assertIn("no_active_job", stale.reasons)
        gate2, submitted2 = self.submit_ok(gate)
        closed = gate.close({"job_id": submitted2.job_id})
        self.assertEqual(closed.status, "closed")
        self.assertFalse(closed.ready)
        self.submit_ok(gate)

    def test_ref_job_inconnu_ou_payload_hostile(self):
        gate, submitted = self.submit_ok()
        for payload in (None, [], {"job_id": "job-inexistant"},
                        {"job_id": []}):
            r = gate.cancel(payload)
            self.assertTrue(r.reasons, payload)
            self.assertEqual(r.job_id, submitted.job_id)

    def test_mutation_appelant_apres_submit_sans_effet(self):
        request = req()
        gate, submitted = self.submit_ok(request=request)
        request["route"]["crf"] = 51
        request["ffmpeg"]["build"]["build_flags"].append(
            "--enable-nonfree")
        snap = gate.snapshot()
        self.assertEqual(snap.fingerprint, submitted.fingerprint)
        self.preview_ok(gate, submitted)


class TestDemo(unittest.TestCase):
    def test_demo_deterministe_et_complete(self):
        lines = run_demo()
        self.assertEqual(lines, run_demo())
        self.assertEqual(len(lines), 8)
        joined = "\n".join(lines)
        for needle in ("ready_simulated_not_encoded",
                       "approval_before_preview_refused",
                       "ffmpeg_declared_absent_no_fallback",
                       "ffmpeg_nonfree_forbidden",
                       "product_decision_pending_id856",
                       "caller_declared_cqp"):
            self.assertIn(needle, joined)


if __name__ == "__main__":
    unittest.main()
