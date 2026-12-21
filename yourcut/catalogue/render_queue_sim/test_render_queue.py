"""Tests du prototype file de rendu prioritaire (positifs + négatifs).

Lancement : python3 -m unittest yourcut.catalogue.render_queue_sim.test_render_queue -v
"""

import math
import threading
import unittest

from yourcut.catalogue.render_queue_sim import QueueError, RenderQueueSim


def submit(q, job_id, *, priority=5, low=10.0, high=20.0, now=0.0, **kw):
    kw.setdefault("approved", True)
    kw.setdefault("approval_id", "appr-1")
    return q.submit(
        job_id, priority=priority, estimate_low_s=low, estimate_high_s=high, now=now, **kw
    )


class PriorityAndApprovalRefusals(unittest.TestCase):
    def test_infinite_nan_and_out_of_bounds_priorities_refused(self):
        q = RenderQueueSim()
        for bad in (math.inf, -math.inf, math.nan, 10, -1, 10**9):
            with self.subTest(priority=bad):
                with self.assertRaises(QueueError) as ctx:
                    submit(q, "j", priority=bad)
                self.assertEqual(ctx.exception.code, "invalid_priority")
        # Aucun refus n'a créé ni brûlé l'id.
        self.assertEqual(submit(q, "j", priority=9).state, "queued")

    def test_non_integer_priority_types_refused(self):
        q = RenderQueueSim()
        for bad in (True, False, 5.0, "9", None, [9]):
            with self.subTest(priority=bad):
                with self.assertRaises(QueueError) as ctx:
                    submit(q, "j", priority=bad)
                self.assertEqual(ctx.exception.code, "invalid_priority")

    def test_job_without_approval_refused_and_id_not_burned(self):
        q = RenderQueueSim()
        for approved in (False, None, 1, "yes"):
            with self.subTest(approved=approved):
                with self.assertRaises(QueueError) as ctx:
                    submit(q, "j", approved=approved)
                self.assertEqual(ctx.exception.code, "approval_required")
        for bad_id in ("", "  ", None, 42):
            with self.subTest(approval_id=bad_id):
                with self.assertRaises(QueueError):
                    submit(q, "j", approval_id=bad_id)
        self.assertEqual(submit(q, "j").state, "queued")

    def test_invalid_estimates_refused(self):
        q = RenderQueueSim()
        cases = [
            (0, 10), (-1, 10), (20, 10), (10, math.inf), (math.nan, 10),
            (True, 10), (10, 8 * 24 * 3600), ("10", 20),
        ]
        for low, high in cases:
            with self.subTest(low=low, high=high):
                with self.assertRaises(QueueError):
                    submit(q, "j", low=low, high=high)
        self.assertEqual(submit(q, "j", low=10, high=10).state, "queued")

    def test_duplicate_id_and_capacity_refused(self):
        q = RenderQueueSim(max_active=2)
        submit(q, "a")
        with self.assertRaises(QueueError) as ctx:
            submit(q, "a")
        self.assertEqual(ctx.exception.code, "duplicate_job")
        submit(q, "b")
        with self.assertRaises(QueueError) as ctx:
            submit(q, "c")
        self.assertEqual(ctx.exception.code, "queue_full")
        q.request_cancel("a", now=1.0)  # libère une place active
        self.assertEqual(submit(q, "c", now=1.0).state, "queued")

    def test_invalid_config_refused(self):
        for kw in (
            {"aging_interval_s": 0}, {"aging_interval_s": math.inf},
            {"max_active": 0}, {"max_active": True},
            {"max_attempts": 0}, {"max_attempts": 11},
        ):
            with self.subTest(kw=kw):
                with self.assertRaises(QueueError):
                    RenderQueueSim(**kw)


class FairnessAntiStarvation(unittest.TestCase):
    def test_priority_then_fifo(self):
        q = RenderQueueSim(aging_interval_s=60)
        submit(q, "low", priority=0)
        submit(q, "high1", priority=9)
        submit(q, "high2", priority=9)
        submit(q, "mid", priority=5)
        self.assertEqual(q.order(now=0), ("high1", "high2", "mid", "low"))

    def test_aging_eventually_beats_fresh_max_priority(self):
        q = RenderQueueSim(aging_interval_s=10)
        submit(q, "old-low", priority=0, now=0)
        # Juste avant la borne (9 intervalles) : le frais prioritaire gagne.
        submit(q, "fresh-high", priority=9, now=89)
        self.assertEqual(q.order(now=89), ("fresh-high", "old-low"))
        # À la borne exacte : effectif 9 contre 9, FIFO => l'ancien passe.
        self.assertEqual(q.order(now=90), ("old-low", "fresh-high"))
        # Et aucun nouvel arrivant ne peut plus le dépasser.
        submit(q, "later-high", priority=9, now=100)
        self.assertEqual(q.order(now=100)[0], "old-low")

    def test_starvation_bound_formula_for_each_base(self):
        for base in range(10):
            with self.subTest(base=base):
                q = RenderQueueSim(aging_interval_s=10)
                submit(q, "old", priority=base, now=0)
                bound = (9 - base) * 10
                submit(q, "fresh", priority=9, now=bound)
                self.assertEqual(q.order(now=bound)[0], "old")

    def test_clock_regression_refused(self):
        q = RenderQueueSim()
        submit(q, "a", now=10)
        with self.assertRaises(QueueError) as ctx:
            q.order(now=9)
        self.assertEqual(ctx.exception.code, "clock_regression")
        with self.assertRaises(QueueError):
            submit(q, "b", now=math.inf)


class SingleExecutor(unittest.TestCase):
    def test_second_claim_gets_nothing_while_running(self):
        q = RenderQueueSim()
        submit(q, "a", priority=9)
        submit(q, "b", priority=9)
        lease = q.claim(now=0)
        self.assertEqual(lease.job_id, "a")
        self.assertIsNone(q.claim(now=0))  # 1 seul exécuteur
        q.complete("a", lease.token, now=5)
        lease2 = q.claim(now=5)
        self.assertEqual(lease2.job_id, "b")
        self.assertGreater(lease2.token, lease.token)  # jeton jamais réutilisé

    def test_claim_empty_queue_returns_none(self):
        self.assertIsNone(RenderQueueSim().claim(now=0))

    def test_stale_or_forged_token_refused_without_mutation(self):
        q = RenderQueueSim()
        submit(q, "a")
        submit(q, "b")
        lease = q.claim(now=0)
        for bad_token in (lease.token + 1, 0, True, "1", None):
            with self.subTest(token=bad_token):
                with self.assertRaises(QueueError):
                    q.complete("a", bad_token, now=1)
        self.assertEqual(q.snapshot("a").state, "running")
        # Le jeton d'un job ne termine pas un autre job.
        with self.assertRaises(QueueError):
            q.complete("b", lease.token, now=1)
        q.complete("a", lease.token, now=2)
        # Double complétion refusée.
        with self.assertRaises(QueueError):
            q.complete("a", lease.token, now=3)

    def test_concurrent_claims_exactly_one_winner(self):
        q = RenderQueueSim()
        for i in range(5):
            submit(q, f"j{i}")
        barrier = threading.Barrier(8)
        leases = []

        def worker():
            barrier.wait()
            lease = q.claim(now=0)
            if lease is not None:
                leases.append(lease)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(leases), 1)


class CancelPauseResume(unittest.TestCase):
    def test_cancel_queued_immediate_and_resume_needs_approval(self):
        q = RenderQueueSim()
        submit(q, "a", priority=9)
        submit(q, "b", priority=9)
        self.assertEqual(q.request_cancel("a", now=1).state, "cancelled")
        self.assertEqual(q.order(now=1), ("b",))
        with self.assertRaises(QueueError) as ctx:
            q.resume("a", approved=False, approval_id="x", now=2)
        self.assertEqual(ctx.exception.code, "approval_required")
        self.assertEqual(q.snapshot("a").state, "cancelled")
        # Reprise : fin de file, vieillissement reparti de zéro.
        resumed = q.resume("a", approved=True, approval_id="appr-2", now=2)
        self.assertEqual(resumed.state, "queued")
        self.assertEqual(q.order(now=2), ("b", "a"))

    def test_cancel_running_is_cooperative(self):
        q = RenderQueueSim()
        submit(q, "a")
        submit(q, "b")
        lease = q.claim(now=0)
        snap = q.request_cancel("a", now=1)
        self.assertEqual((snap.state, snap.cancel_requested), ("running", True))
        self.assertIsNone(q.claim(now=1))  # place pas encore libérée
        self.assertEqual(q.ack_cancel("a", lease.token, now=2).state, "cancelled")
        self.assertEqual(q.claim(now=2).job_id, "b")

    def test_ack_without_request_refused(self):
        q = RenderQueueSim()
        submit(q, "a")
        lease = q.claim(now=0)
        with self.assertRaises(QueueError):
            q.ack_cancel("a", lease.token, now=1)
        with self.assertRaises(QueueError):
            q.ack_pause("a", lease.token, now=1, progress=0.5)
        self.assertEqual(q.snapshot("a").state, "running")

    def test_completed_render_wins_over_pending_cancel(self):
        q = RenderQueueSim()
        submit(q, "a")
        lease = q.claim(now=0)
        q.request_cancel("a", now=1)
        self.assertEqual(q.complete("a", lease.token, now=2).state, "succeeded")

    def test_pause_resume_continues_same_attempt_with_remaining_estimate(self):
        q = RenderQueueSim(max_attempts=1)
        submit(q, "a", low=100, high=200)
        submit(q, "b", low=10, high=10)
        lease = q.claim(now=0)
        q.request_pause("a", now=10)
        paused = q.ack_pause("a", lease.token, now=10, progress=0.5)
        self.assertEqual(paused.state, "paused")
        self.assertEqual((paused.estimate_low_s, paused.estimate_high_s), (50.0, 100.0))
        lease_b = q.claim(now=10)  # exécuteur libéré
        self.assertEqual(lease_b.job_id, "b")
        q.complete("b", lease_b.token, now=11)
        # Reprise malgré max_attempts=1 : continuation, pas nouvelle tentative.
        q.resume("a", approved=True, approval_id="appr-2", now=11)
        lease2 = q.claim(now=11)
        self.assertEqual((lease2.job_id, lease2.attempt), ("a", 1))

    def test_pause_progress_bounds_and_cancel_precedence(self):
        q = RenderQueueSim()
        submit(q, "a")
        lease = q.claim(now=0)
        q.request_pause("a", now=1)
        for bad in (-0.1, 1, 1.5, math.nan, math.inf, True):
            with self.subTest(progress=bad):
                with self.assertRaises(QueueError):
                    q.ack_pause("a", lease.token, now=1, progress=bad)
        q.request_cancel("a", now=2)  # annulation prime, efface la pause
        with self.assertRaises(QueueError):
            q.request_pause("a", now=2)
        with self.assertRaises(QueueError):
            q.ack_pause("a", lease.token, now=2, progress=0.5)

    def test_failed_resume_bounded_by_max_attempts(self):
        q = RenderQueueSim(max_attempts=2)
        submit(q, "a")
        for now in (0, 10):
            lease = q.claim(now=now)
            q.fail("a", lease.token, now=now + 1, error_code="render_crash")
            if now == 0:
                q.resume("a", approved=True, approval_id="appr-2", now=2)
        self.assertEqual(q.snapshot("a").attempts, 2)
        with self.assertRaises(QueueError) as ctx:
            q.resume("a", approved=True, approval_id="appr-3", now=20)
        self.assertEqual(ctx.exception.code, "attempts_exhausted")

    def test_invalid_transitions_refused(self):
        q = RenderQueueSim()
        submit(q, "a")
        with self.assertRaises(QueueError):
            q.resume("a", approved=True, approval_id="x", now=0)  # déjà en file
        with self.assertRaises(QueueError):
            q.request_pause("a", now=0)  # pas en cours
        lease = q.claim(now=0)
        with self.assertRaises(QueueError):
            q.resume("a", approved=True, approval_id="x", now=0)  # en cours
        q.complete("a", lease.token, now=1)
        with self.assertRaises(QueueError):
            q.request_cancel("a", now=2)  # terminal
        with self.assertRaises(QueueError):
            q.resume("a", approved=True, approval_id="x", now=2)
        with self.assertRaises(QueueError) as ctx:
            q.snapshot("inconnu")
        self.assertEqual(ctx.exception.code, "unknown_job")


class IntervalEstimates(unittest.TestCase):
    def test_wait_and_finish_intervals_sum_ahead_jobs(self):
        q = RenderQueueSim()
        submit(q, "a", priority=9, low=10, high=20)
        submit(q, "b", priority=5, low=30, high=40)
        submit(q, "c", priority=0, low=5, high=7)
        est = q.estimate("c", now=0)
        self.assertEqual(est.position, 2)
        self.assertEqual(est.ahead_job_ids, ("a", "b"))
        self.assertEqual((est.wait_low_s, est.wait_high_s), (40.0, 60.0))
        self.assertEqual((est.finish_low_s, est.finish_high_s), (45.0, 67.0))
        self.assertFalse(est.running_overdue)

    def test_estimate_accounts_running_elapsed(self):
        q = RenderQueueSim()
        submit(q, "a", priority=9, low=10, high=20)
        submit(q, "b", priority=0, low=5, high=5)
        q.claim(now=0)
        est = q.estimate("b", now=15)  # reste de a : [0, 5]
        self.assertEqual(est.position, 1)
        self.assertEqual((est.wait_low_s, est.wait_high_s), (0.0, 5.0))
        self.assertEqual((est.finish_low_s, est.finish_high_s), (5.0, 10.0))

    def test_overdue_running_makes_high_bound_unknown_not_invented(self):
        q = RenderQueueSim()
        submit(q, "a", priority=9, low=10, high=20)
        submit(q, "b", priority=0, low=5, high=5)
        q.claim(now=0)
        est = q.estimate("b", now=25)  # a dépasse son estimation haute
        self.assertTrue(est.running_overdue)
        self.assertIsNone(est.wait_high_s)
        self.assertIsNone(est.finish_high_s)
        self.assertEqual(est.wait_low_s, 0.0)
        own = q.estimate("a", now=25)
        self.assertEqual((own.wait_low_s, own.wait_high_s), (0.0, 0.0))
        self.assertIsNone(own.finish_high_s)

    def test_estimate_refused_for_paused_or_terminal(self):
        q = RenderQueueSim()
        submit(q, "a")
        q.request_cancel("a", now=0)
        with self.assertRaises(QueueError):
            q.estimate("a", now=0)


class CriticRegressions(unittest.TestCase):
    def test_refused_or_readonly_future_call_does_not_poison_clock(self):
        q = RenderQueueSim()
        submit(q, "a", now=10)
        with self.assertRaises(QueueError):
            submit(q, "b", priority=math.inf, now=1000)  # refus daté futur
        self.assertEqual(q.order(now=1000), ("a",))  # lecture future
        # L'horloge engagée reste 10 : un appel à 11 passe toujours.
        self.assertEqual(submit(q, "b", now=11).state, "queued")
        with self.assertRaises(QueueError):
            q.order(now=10)  # régression vs dernier succès mutant (11)

    def test_tiny_aging_interval_no_overflow(self):
        q = RenderQueueSim(aging_interval_s=0.001)
        submit(q, "a", priority=0, now=0)
        submit(q, "b", priority=9, now=1e9)
        self.assertEqual(q.order(now=1e9)[0], "a")

    def test_repeated_pause_estimate_never_reaches_zero(self):
        q = RenderQueueSim()
        submit(q, "a", low=1, high=1)
        now = 0.0
        for _ in range(5):
            lease = q.claim(now=now)
            q.request_pause("a", now=now)
            paused = q.ack_pause("a", lease.token, now=now, progress=0.999999)
            self.assertGreater(paused.estimate_low_s, 0)
            self.assertLessEqual(paused.estimate_low_s, paused.estimate_high_s)
            q.resume("a", approved=True, approval_id="appr-x", now=now)
            now += 1


if __name__ == "__main__":
    unittest.main()
