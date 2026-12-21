"""Tests du contrat batch export — logique pure, aucun encodage réel."""
import copy
import unittest

from yourcut.catalogue.batch_export_sim import BoundedBatchQueue
from yourcut.catalogue.export_route_sim import reference_build


def route(codec="h264", container="mp4", ratio="16:9", audio="aac",
          width=1920, height=1080, duration=60):
    return {
        "video_codec": codec, "container": container, "ratio": ratio,
        "audio_codec": audio,
        "bitrate_mode": None if codec == "prores422hq" else "crf",
        "crf": None if codec == "prores422hq" else 23, "qp": None,
        "width": width, "height": height, "fps": 30,
        "duration_s": duration,
        "audio_bitrate_kbps": {"aac": 192, "opus": 128}.get(audio),
        "channels": None if audio == "none" else 2,
        "sample_rate": None if audio == "none" else 48000,
    }


def item(key, label, priority="normal", rt=None, project="projet-a",
         sequence="seq-1"):
    return {"idempotency_key": key, "project_id": project,
            "sequence_id": sequence, "output_label": label,
            "priority": priority, "route": rt or route()}


def multi_format_batch():
    """Même séquence, 3 formats : 16:9 mp4, 9:16 mp4, 1:1 webm."""
    return [
        item("batch-0001-169", "youtube-16x9"),
        item("batch-0001-916", "shorts-9x16",
             rt=route(ratio="9:16", width=1080, height=1920)),
        item("batch-0001-11", "carre-1x1",
             rt=route(codec="vp9", container="webm", ratio="1:1",
                      audio="opus", width=1080, height=1080)),
    ]


class TestSubmitAndPriorities(unittest.TestCase):
    def setUp(self):
        self.build = reference_build()
        self.q = BoundedBatchQueue(capacity=8)

    def test_multi_format_batch_accepted_atomically(self):
        result = self.q.submit_batch(multi_format_batch(), self.build)
        self.assertTrue(result.ok, result.reasons)
        self.assertEqual(len(result.receipts), 3)
        self.assertTrue(all(not r.duplicate for r in result.receipts))
        self.assertEqual(self.q.snapshot()["counts"]["queued"], 3)
        labels = {self.q.get(r.job_id).output_label for r in result.receipts}
        self.assertEqual(labels, {"youtube-16x9", "shorts-9x16", "carre-1x1"})

    def test_priority_order_then_fifo(self):
        batch = [item("key-low-0001", "a-low", "low"),
                 item("key-norm-001", "b-norm", "normal"),
                 item("key-urg-0001", "c-urg", "urgent"),
                 item("key-high-001", "d-high", "high"),
                 item("key-norm-002", "e-norm", "normal")]
        result = self.q.submit_batch(batch, self.build)
        self.assertTrue(result.ok, result.reasons)
        claimed = [self.q.claim_next().output_label for _ in range(5)]
        self.assertEqual(claimed,
                         ["c-urg", "d-high", "b-norm", "e-norm", "a-low"])
        self.assertIsNone(self.q.claim_next())

    def test_aging_prevents_starvation(self):
        q = BoundedBatchQueue(capacity=32, aging_claims=2)
        q.submit_batch([item("key-low-0001", "vieux-low", "low")], self.build)
        # 4 claims subis : low -> rang 0+2 = high, passe devant un normal neuf.
        for i in range(4):
            q.submit_batch([item(f"key-urg-000{i}", f"urg-{i}", "urgent")],
                           self.build)
            self.assertEqual(q.claim_next().output_label, f"urg-{i}")
        q.submit_batch([item("key-norm-001", "neuf-normal", "normal")],
                       self.build)
        self.assertEqual(q.claim_next().output_label, "vieux-low")

    def test_peek_order_does_not_mutate(self):
        self.q.submit_batch(multi_format_batch(), self.build)
        before = self.q.snapshot()
        self.assertEqual(self.q.peek_order(), self.q.peek_order())
        self.assertEqual(self.q.snapshot(), before)


class TestIdempotence(unittest.TestCase):
    def setUp(self):
        self.build = reference_build()
        self.q = BoundedBatchQueue(capacity=3)

    def test_exact_replay_no_new_job_even_when_full(self):
        batch = multi_format_batch()  # remplit la capacité 3
        first = self.q.submit_batch(batch, self.build)
        self.assertTrue(first.ok, first.reasons)
        replay = self.q.submit_batch(copy.deepcopy(batch), self.build)
        self.assertTrue(replay.ok, replay.reasons)
        self.assertTrue(all(r.duplicate for r in replay.receipts))
        self.assertEqual([r.job_id for r in replay.receipts],
                         [r.job_id for r in first.receipts])
        self.assertEqual(self.q.snapshot()["retained"], 3)

    def test_replay_after_completion_reports_terminal_status(self):
        first = self.q.submit_batch([item("key-00000001", "a")], self.build)
        job_id = first.receipts[0].job_id
        self.q.claim_next()
        self.assertEqual(self.q.complete(job_id, True), (True, ()))
        replay = self.q.submit_batch([item("key-00000001", "a")], self.build)
        self.assertTrue(replay.ok)
        self.assertTrue(replay.receipts[0].duplicate)
        self.assertEqual(replay.receipts[0].status, "done")

    def test_same_key_different_content_conflicts_atomically(self):
        self.q.submit_batch([item("key-00000001", "a")], self.build)
        changed = item("key-00000001", "a", priority="urgent")
        innocent = item("key-00000002", "b")
        result = self.q.submit_batch([innocent, changed], self.build)
        self.assertFalse(result.ok)
        self.assertTrue(any("idempotency_conflict" in r
                            for r in result.reasons))
        self.assertEqual(self.q.snapshot()["retained"], 1)  # rien ajouté

    def test_duplicate_inside_batch_collapses(self):
        one = item("key-00000001", "a")
        result = self.q.submit_batch([one, copy.deepcopy(one)], self.build)
        self.assertTrue(result.ok, result.reasons)
        self.assertEqual([r.duplicate for r in result.receipts],
                         [False, True])
        self.assertEqual(result.receipts[0].job_id, result.receipts[1].job_id)
        self.assertEqual(self.q.snapshot()["retained"], 1)

    def test_duration_int_float_same_fingerprint(self):
        self.q.submit_batch([item("key-00000001", "a",
                                  rt=route(duration=60))], self.build)
        replay = self.q.submit_batch(
            [item("key-00000001", "a", rt=route(duration=60.0))], self.build)
        self.assertTrue(replay.ok, replay.reasons)
        self.assertTrue(replay.receipts[0].duplicate)

    def test_job_id_deterministic_across_instances(self):
        other = BoundedBatchQueue(capacity=3)
        a = self.q.submit_batch([item("key-00000001", "a")], self.build)
        b = other.submit_batch([item("key-00000001", "a")], self.build)
        self.assertEqual(a.receipts[0].job_id, b.receipts[0].job_id)

    def test_history_eviction_bounds_idempotence_window(self):
        q = BoundedBatchQueue(capacity=1)
        for i in range(2):  # 2 terminaux, historique borné à 1
            r = q.submit_batch([item(f"key-0000000{i}", f"lab-{i}")],
                               self.build)
            q.claim_next()
            q.complete(r.receipts[0].job_id, True)
        self.assertEqual(q.snapshot()["retained"], 1)
        # La plus ancienne clé, évincée, est réutilisable comme neuve.
        again = q.submit_batch([item("key-00000000", "lab-0")], self.build)
        self.assertTrue(again.ok, again.reasons)
        self.assertFalse(again.receipts[0].duplicate)


class TestBoundsAndRefusals(unittest.TestCase):
    def setUp(self):
        self.build = reference_build()
        self.q = BoundedBatchQueue(capacity=2, max_items_per_batch=4)

    def test_queue_full_refuses_whole_batch(self):
        batch = [item(f"key-0000000{i}", f"lab-{i}") for i in range(3)]
        result = self.q.submit_batch(batch, self.build)  # 3 > capacité 2
        self.assertFalse(result.ok)
        self.assertTrue(any(r.startswith("queue_full") for r in result.reasons))
        self.assertEqual(self.q.snapshot()["retained"], 0)

    def test_claimed_jobs_still_count_toward_capacity(self):
        self.q.submit_batch([item("key-00000001", "a"),
                             item("key-00000002", "b")], self.build)
        self.q.claim_next()
        result = self.q.submit_batch([item("key-00000003", "c")], self.build)
        self.assertFalse(result.ok)
        self.assertTrue(any(r.startswith("queue_full") for r in result.reasons))

    def test_batch_size_and_shape_bounds(self):
        too_many = [item(f"key-0000000{i}", f"lab-{i}") for i in range(5)]
        self.assertFalse(self.q.submit_batch(too_many, self.build).ok)
        for hostile in (None, "x", 42, [], [None], ["x"], [[]]):
            result = self.q.submit_batch(hostile, self.build)
            self.assertFalse(result.ok, hostile)
        self.assertEqual(self.q.snapshot()["retained"], 0)

    def test_estimate_budget_refuses_huge_batch(self):
        q = BoundedBatchQueue(capacity=8, estimate_budget_bytes=1_000_000)
        result = q.submit_batch([item("key-00000001", "a")], self.build)
        self.assertFalse(result.ok)
        self.assertTrue(any(r.startswith("estimate_budget_exceeded")
                            for r in result.reasons))
        self.assertEqual(q.snapshot()["retained"], 0)

    def test_invalid_route_refuses_whole_batch(self):
        bad = item("key-00000002", "b",
                   rt=route(codec="prores422hq", container="webm",
                            audio="opus"))  # webm = vp9/av1 seulement
        result = self.q.submit_batch([item("key-00000001", "a"), bad],
                                     self.build)
        self.assertFalse(result.ok)
        self.assertTrue(any("container_video_incompatible" in r
                            for r in result.reasons))
        self.assertEqual(self.q.snapshot()["retained"], 0)  # atomique

    def test_nonfree_build_always_refused(self):
        for flag in ("--enable-nonfree", "--ENABLE-NONFREE",
                     "enable_nonfree", " --enable-nonfree=1 "):
            build = reference_build()
            build["build_flags"] = build["build_flags"] + [flag]
            result = self.q.submit_batch([item("key-00000001", "a")], build)
            self.assertFalse(result.ok, flag)
            self.assertTrue(any("ffmpeg_nonfree_forbidden" in r
                                for r in result.reasons), flag)
        self.assertEqual(self.q.snapshot()["retained"], 0)

    def test_output_label_collision_refused(self):
        self.q.submit_batch([item("key-00000001", "meme-sortie")], self.build)
        other_key = item("key-00000002", "meme-sortie",
                         rt=route(codec="av1"))  # autre route, même sortie
        result = self.q.submit_batch([other_key], self.build)
        self.assertFalse(result.ok)
        self.assertTrue(any("output_label_collision" in r
                            for r in result.reasons))
        # Même label, autre séquence : autorisé.
        ok = self.q.submit_batch(
            [item("key-00000003", "meme-sortie", sequence="seq-2")],
            self.build)
        self.assertTrue(ok.ok, ok.reasons)

    def test_hostile_items_refused_without_crash(self):
        cases = []
        base = item("key-00000001", "a")
        for mutate in (
                lambda d: d.update(output_path="/tmp/x.mp4"),
                lambda d: d.update(command="ffmpeg -i x"),
                lambda d: d.pop("priority"),
                lambda d: d.update(priority=3),
                lambda d: d.update(priority=True),
                lambda d: d.update(idempotency_key="court"),
                lambda d: d.update(idempotency_key="avec espace dedans"),
                lambda d: d.update(project_id="../etc"),
                lambda d: d.update(output_label="a/b"),
                lambda d: d.update(route=None),
                lambda d: d.update(route=[]),
                lambda d: d["route"].update(video_codec=[]),
                lambda d: d.update({1: "clé entière"}),
        ):
            candidate = copy.deepcopy(base)
            mutate(candidate)
            cases.append(candidate)
        for candidate in cases:
            result = self.q.submit_batch([candidate], self.build)
            self.assertFalse(result.ok, candidate)
            self.assertEqual(result.receipts, ())
        self.assertEqual(self.q.snapshot()["retained"], 0)

    def test_constructor_bounds(self):
        for kwargs in ({"capacity": 0}, {"capacity": 257},
                       {"capacity": True}, {"max_items_per_batch": 33},
                       {"aging_claims": 0}, {"estimate_budget_bytes": 0},
                       {"estimate_budget_bytes": -5}):
            with self.assertRaises(ValueError, msg=str(kwargs)):
                BoundedBatchQueue(**kwargs)


class TestCriticLoop(unittest.TestCase):
    """Cas trouvés en passe adversariale (critic-loop)."""

    def setUp(self):
        self.build = reference_build()

    def test_mixed_replay_plus_new_counts_only_new_for_capacity(self):
        q = BoundedBatchQueue(capacity=2)
        q.submit_batch([item("key-00000001", "a")], self.build)
        mixed = q.submit_batch([item("key-00000001", "a"),
                                item("key-00000002", "b")], self.build)
        self.assertTrue(mixed.ok, mixed.reasons)
        self.assertEqual([r.duplicate for r in mixed.receipts], [True, False])
        # File pleine (2 actifs) : un lot rejeu+nouveau est refusé en bloc.
        refused = q.submit_batch([item("key-00000001", "a"),
                                  item("key-00000003", "c")], self.build)
        self.assertFalse(refused.ok)
        self.assertEqual(q.snapshot()["retained"], 2)

    def test_label_collision_inside_batch_refused_atomically(self):
        q = BoundedBatchQueue(capacity=4)
        result = q.submit_batch(
            [item("key-00000001", "meme"), item("key-00000002", "meme")],
            self.build)
        self.assertFalse(result.ok)
        self.assertEqual(q.snapshot()["retained"], 0)

    def test_hostile_build_refused_without_crash(self):
        q = BoundedBatchQueue(capacity=4)
        for build in (None, "x", [], {}, {"build_flags": "--enable-nonfree"}):
            result = q.submit_batch([item("key-00000001", "a")], build)
            self.assertFalse(result.ok, build)
        self.assertEqual(q.snapshot()["retained"], 0)


class TestLifecycle(unittest.TestCase):
    def setUp(self):
        self.build = reference_build()
        self.q = BoundedBatchQueue(capacity=4)
        result = self.q.submit_batch(
            [item("key-00000001", "a", "low"),
             item("key-00000002", "b", "high")], self.build)
        self.ids = {r.idempotency_key: r.job_id for r in result.receipts}

    def test_claim_complete_failed_and_done(self):
        view = self.q.claim_next()
        self.assertEqual(view.output_label, "b")  # high d'abord
        self.assertEqual(view.status, "claimed")
        self.assertEqual(self.q.complete(view.job_id, False), (True, ()))
        self.assertEqual(self.q.get(view.job_id).status, "failed")
        # Terminal : plus aucune transition.
        self.assertFalse(self.q.complete(view.job_id, True)[0])
        self.assertFalse(self.q.cancel(view.job_id)[0])
        self.assertFalse(self.q.release(view.job_id)[0])

    def test_cancel_only_queued_release_restores_place(self):
        view = self.q.claim_next()  # b claimed
        self.assertFalse(self.q.cancel(view.job_id)[0])  # claimed : refus
        self.assertEqual(self.q.release(view.job_id), (True, ()))
        self.assertEqual(self.q.peek_order()[0], view.job_id)  # place gardée
        self.assertEqual(self.q.cancel(view.job_id), (True, ()))
        self.assertEqual(self.q.get(view.job_id).status, "cancelled")
        self.assertEqual(self.q.claim_next().output_label, "a")

    def test_complete_requires_strict_bool_and_known_job(self):
        view = self.q.claim_next()
        for bad in (1, "oui", None):
            ok, reasons = self.q.complete(view.job_id, bad)
            self.assertFalse(ok)
            self.assertTrue(reasons[0].startswith("success_not_bool"))
        self.assertEqual(self.q.get(view.job_id).status, "claimed")
        for bad_id in ("job-inconnu", None, 42, []):
            self.assertFalse(self.q.cancel(bad_id)[0])
            self.assertIsNone(self.q.get(bad_id))

    def test_route_copy_is_defensive(self):
        view = self.q.claim_next()
        view.route["video_codec"] = "vp9"
        self.assertEqual(self.q.get(view.job_id).route["video_codec"], "h264")
        low, high = view.size_estimate_bytes
        self.assertLess(low, high)  # intervalle, jamais un point


if __name__ == "__main__":
    unittest.main()
