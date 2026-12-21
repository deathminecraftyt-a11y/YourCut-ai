"""Tests du prototype contrat d'aperçu avant/après IA (logique pure).

Positifs, négatifs fail-closed et concurrence simulée (threads) :
exactement un reçu sous approbations simultanées, plan remplacé
pendant la lecture = refus. Aucun rendu, aucun transport.
"""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import threading
import unittest

from yourcut.catalogue.preview_contract_sim import (
    MAX_IMAGE_BYTES,
    MAX_TTL_SECONDS,
    ImageRef,
    PreviewContract,
    PreviewGate,
    PreviewRefusal,
    build_contract,
    contract_from_dict,
)

NOW = 1_800_000_000
PLAN = "sha256:" + "a" * 64
OTHER_PLAN = "sha256:" + "b" * 64


def ref(seed: bytes, **over) -> ImageRef:
    digest = hashlib.sha256(seed).hexdigest()
    fields = dict(
        asset_id="pv_" + digest,
        sha256="sha256:" + digest,
        format="image/png",
        width=1280,
        height=720,
        size_bytes=200_000,
        timecode_ticks=750,
    )
    fields.update(over)
    return ImageRef(**fields)


def contract(**over) -> PreviewContract:
    fields = dict(
        plan_hash=PLAN,
        before=ref(b"avant"),
        after=ref(b"apres"),
        fps_num=25,
        fps_den=1,
        created_at=NOW,
        ttl_seconds=600,
    )
    fields.update(over)
    return build_contract(**fields)


def authorize(gate: PreviewGate, c, deliver=True, **over):
    fields = dict(
        expected_plan_hash=PLAN,
        seen_preview_hash=c.preview_hash if c is not None else None,
        approval_id="appr-1",
        session_id="session-1",
        now=NOW + 60,
    )
    fields.update(over)
    if deliver and c is not None:
        gate.record_delivery(c, session_id=fields["session_id"],
                             now=NOW + 30)
    return gate.authorize(c, **fields)


class RefusalCase(unittest.TestCase):
    def assertRefused(self, code, fn, *args, **kwargs):
        with self.assertRaises(PreviewRefusal) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception


class TestPositive(RefusalCase):
    def test_build_roundtrip_and_authorize(self):
        c = contract()
        self.assertEqual(contract_from_dict(c.to_dict()), c)
        self.assertEqual(c.timecode_ticks, 750)
        gate = PreviewGate()
        gate.expect_plan(PLAN)
        receipt = authorize(gate, c)
        self.assertEqual(receipt.plan_hash, PLAN)
        self.assertEqual(receipt.preview_hash, c.preview_hash)
        self.assertEqual(receipt.before_asset_id, c.before.asset_id)
        self.assertEqual(receipt.after_asset_id, c.after.asset_id)
        self.assertEqual(receipt.approved_at, NOW + 60)

    def test_no_path_url_or_bytes_in_descriptor(self):
        blob = repr(contract().to_dict()).lower()
        for banned in ("path", "url", "base64", "/tmp", "file:"):
            self.assertNotIn(banned, blob)

    def test_portrait_and_max_bounds_accepted(self):
        c = contract(
            before=ref(b"a", width=1080, height=1920,
                       size_bytes=MAX_IMAGE_BYTES),
            after=ref(b"b", width=1080, height=1920,
                      size_bytes=MAX_IMAGE_BYTES),
            ttl_seconds=MAX_TTL_SECONDS)
        self.assertEqual(c.expires_at - c.created_at, MAX_TTL_SECONDS)

    def test_contract_is_frozen(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            contract().plan_hash = OTHER_PLAN  # type: ignore[misc]


class TestFailClosedGate(RefusalCase):
    def test_absent_contract_refused(self):
        self.assertRefused("preview_absent", authorize,
                           PreviewGate(), None)

    def test_absent_seen_hash_refused_no_image_no_approval(self):
        self.assertRefused("preview_absent", authorize, PreviewGate(),
                           contract(), seen_preview_hash=None)

    def test_absent_expected_plan_refused(self):
        self.assertRefused("preview_absent", authorize, PreviewGate(),
                           contract(), expected_plan_hash=None)

    def test_seen_hash_divergent_refused(self):
        self.assertRefused("preview_hash_mismatch", authorize,
                           PreviewGate(), contract(),
                           seen_preview_hash="sha256:" + "c" * 64)

    def test_plan_divergent_refused(self):
        self.assertRefused("preview_hash_mismatch", authorize,
                           PreviewGate(), contract(),
                           expected_plan_hash=OTHER_PLAN)

    def test_expired_at_boundary_refused(self):
        c = contract()
        self.assertRefused("preview_expired", authorize, PreviewGate(),
                           c, now=c.expires_at)

    def test_not_yet_valid_refused(self):
        self.assertRefused("preview_not_yet_valid", authorize,
                           PreviewGate(), contract(), now=NOW - 3600)

    def test_superseded_plan_refused_even_unexpired(self):
        gate = PreviewGate()
        gate.expect_plan(PLAN)
        c = contract()
        gate.record_delivery(c, session_id="session-1", now=NOW + 30)
        gate.expect_plan(OTHER_PLAN)  # plan remplacé pendant la lecture
        self.assertRefused("stale_plan", authorize, gate, c,
                           deliver=False)
        # Et on n'émet plus l'aperçu périmé vers une autre session.
        self.assertRefused("stale_plan", gate.record_delivery, c,
                           session_id="session-2", now=NOW + 40)

    def test_no_delivery_no_approval_even_with_copied_hash(self):
        # Le preview_hash est lisible dans le descripteur texte : le
        # présenter sans livraison serveur d'image ne suffit pas.
        self.assertRefused("preview_absent", authorize, PreviewGate(),
                           contract(), deliver=False)

    def test_delivery_to_other_session_does_not_count(self):
        gate = PreviewGate()
        c = contract()
        gate.record_delivery(c, session_id="session-2", now=NOW + 30)
        self.assertRefused("preview_absent", authorize, gate, c,
                           deliver=False)

    def test_delivery_of_expired_or_forged_contract_refused(self):
        c = contract()
        self.assertRefused("preview_expired",
                           PreviewGate().record_delivery, c,
                           session_id="session-1", now=c.expires_at)
        self.assertRefused("preview_absent",
                           PreviewGate().record_delivery, None,
                           session_id="session-1", now=NOW)
        self.assertRefused("invalid_preview",
                           PreviewGate().record_delivery, c,
                           session_id="../session", now=NOW)

    def test_replay_same_approval_and_same_preview_refused(self):
        gate = PreviewGate()
        c = contract()
        authorize(gate, c)
        self.assertRefused("approval_replayed", authorize, gate, c)
        self.assertRefused("approval_replayed", authorize, gate, c,
                           approval_id="appr-2")

    def test_saturated_gate_fails_closed_without_eviction(self):
        gate = PreviewGate(max_consumed=1)
        authorize(gate, contract())
        other = contract(before=ref(b"x"), after=ref(b"y"))
        self.assertRefused("gate_saturated", authorize, gate, other,
                           approval_id="appr-2")

    def test_forged_object_bypassing_init_refused(self):
        forged = object.__new__(PreviewContract)
        for name, value in contract().__dict__.items():
            object.__setattr__(forged, name, value)
        object.__setattr__(forged, "plan_hash", OTHER_PLAN)
        self.assertRefused("preview_hash_mismatch", authorize,
                           PreviewGate(), forged,
                           expected_plan_hash=OTHER_PLAN)

    def test_invalid_approval_id_and_now_refused(self):
        for over in (dict(approval_id="../etc/passwd"),
                     dict(approval_id=""),
                     dict(now=True), dict(now=float(NOW))):
            with self.subTest(over=over):
                self.assertRefused("invalid_preview", authorize,
                                   PreviewGate(), contract(), **over)


class TestTamperingAndParsing(RefusalCase):
    def test_any_field_tamper_breaks_preview_hash(self):
        base = contract().to_dict()
        mutations = [
            ("plan_hash", OTHER_PLAN),
            ("expires_at", NOW + 9999),
            ("created_at", NOW - 10),
            ("fps_num", 30),
        ]
        for key, value in mutations:
            with self.subTest(key=key):
                d = copy.deepcopy(base)
                d[key] = value
                with self.assertRaises(PreviewRefusal):
                    contract_from_dict(d)
        for side in ("before", "after"):
            for key, value in (("width", 640), ("size_bytes", 1),
                               ("timecode_ticks", 751)):
                with self.subTest(side=side, key=key):
                    d = copy.deepcopy(base)
                    d[side][key] = value
                    with self.assertRaises(PreviewRefusal):
                        contract_from_dict(d)

    def test_substituted_asset_breaks_hash(self):
        d = contract().to_dict()
        d["after"] = ref(b"autre-plan").to_dict()
        self.assertRefused("preview_hash_mismatch",
                           contract_from_dict, d)

    def test_free_path_keys_refused_explicitly(self):
        for key in ("path", "url", "data", "base64", "filename"):
            with self.subTest(key=key):
                d = contract().to_dict()
                d["before"][key] = "/etc/passwd"
                self.assertRefused("free_path_forbidden",
                                   contract_from_dict, d)

    def test_unknown_and_missing_keys_refused(self):
        d = contract().to_dict()
        d["extra"] = 1
        self.assertRefused("invalid_preview", contract_from_dict, d)
        d = contract().to_dict()
        del d["after"]
        self.assertRefused("invalid_preview", contract_from_dict, d)
        self.assertRefused("preview_absent", contract_from_dict, None)
        self.assertRefused("invalid_preview", contract_from_dict, "x")

    def test_wrong_version_refused(self):
        d = contract().to_dict()
        d["version"] = "yourcut.preview-contract-sim/999"
        self.assertRefused("invalid_preview", contract_from_dict, d)


class TestImageRefBounds(RefusalCase):
    def test_asset_id_must_be_content_addressed(self):
        for bad in ("/tmp/avant.png", "../avant.png",
                    "https://exemple.test/a.png", "avant.png",
                    "pv_" + "A" * 64, "pv_court", ""):
            with self.subTest(asset_id=bad):
                self.assertRefused("free_path_forbidden", ref, b"a",
                                   asset_id=bad)

    def test_asset_id_sha_mismatch_refused(self):
        self.assertRefused("preview_hash_mismatch", ref, b"a",
                           sha256="sha256:" + "d" * 64)

    def test_format_closed_list(self):
        for bad in ("image/gif", "image/svg+xml", "PNG", "", None):
            with self.subTest(format=bad):
                self.assertRefused("invalid_preview", ref, b"a",
                                   format=bad)

    def test_size_bounds(self):
        for bad in (0, -1, MAX_IMAGE_BYTES + 1, True, 1.5, "200000"):
            with self.subTest(size_bytes=bad):
                self.assertRefused("invalid_preview", ref, b"a",
                                   size_bytes=bad)

    def test_dimension_bounds(self):
        for over in (dict(width=0), dict(width=1921), dict(height=-1),
                     dict(width=True), dict(height=720.0),
                     dict(width=1920, height=1920),   # pixels > plafond
                     dict(width=160, height=90)):      # trop petit
            with self.subTest(over=over):
                self.assertRefused("invalid_preview", ref, b"a", **over)

    def test_timecode_bounds(self):
        for bad in (-1, True, 7.5, "750"):
            with self.subTest(timecode_ticks=bad):
                self.assertRefused("invalid_preview", ref, b"a",
                                   timecode_ticks=bad)


class TestPairCoherence(RefusalCase):
    def test_timecode_mismatch_refused(self):
        self.assertRefused("preview_mismatch", contract,
                           after=ref(b"apres", timecode_ticks=751))

    def test_resolution_mismatch_refused(self):
        self.assertRefused("preview_mismatch", contract,
                           after=ref(b"apres", width=640, height=360))

    def test_format_mismatch_refused(self):
        self.assertRefused("preview_mismatch", contract,
                           after=ref(b"apres", format="image/jpeg"))

    def test_identical_pair_refused(self):
        self.assertRefused("preview_unchanged", contract,
                           after=ref(b"avant"))

    def test_missing_side_refused(self):
        self.assertRefused("preview_absent", contract, before=None)
        self.assertRefused("preview_absent", contract, after="/tmp/a.png")

    def test_fps_closed_list(self):
        for fps in ((0, 1), (25, 0), (23, 1), (25000, 1001), (True, 1)):
            with self.subTest(fps=fps):
                self.assertRefused("invalid_preview", contract,
                                   fps_num=fps[0], fps_den=fps[1])

    def test_ttl_bounds(self):
        for bad in (0, -60, MAX_TTL_SECONDS + 1, True):
            with self.subTest(ttl_seconds=bad):
                self.assertRefused("invalid_preview", contract,
                                   ttl_seconds=bad)

    def test_plan_hash_format(self):
        for bad in ("plan-42", "sha256:" + "A" * 64, None, ""):
            with self.subTest(plan_hash=bad):
                self.assertRefused("invalid_preview", contract,
                                   plan_hash=bad)


class TestConcurrency(RefusalCase):
    def test_32_simultaneous_approvals_exactly_one_receipt(self):
        gate = PreviewGate()
        gate.expect_plan(PLAN)
        c = contract()
        barrier = threading.Barrier(32)
        receipts, refusals = [], []
        lock = threading.Lock()

        def worker(i: int) -> None:
            barrier.wait(timeout=10)
            try:
                receipt = authorize(gate, c, approval_id=f"appr-{i}")
            except PreviewRefusal as exc:
                with lock:
                    refusals.append(exc.code)
            else:
                with lock:
                    receipts.append(receipt)

        threads = [threading.Thread(target=worker, args=(i,))
                   for i in range(32)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        self.assertFalse(any(t.is_alive() for t in threads))
        self.assertEqual(len(receipts), 1)
        self.assertEqual(refusals, ["approval_replayed"] * 31)

    def test_approve_vs_supersede_invariant(self):
        # Course approbation / remplacement de plan : au plus un reçu,
        # et s'il existe il porte sur l'ancien plan avant remplacement
        # effectif ; sinon refus stale_plan. Jamais d'autre issue.
        for _ in range(50):
            gate = PreviewGate()
            gate.expect_plan(PLAN)
            c = contract()
            gate.record_delivery(c, session_id="session-1", now=NOW + 30)
            barrier = threading.Barrier(2)
            outcome: list[str] = []

            def approve() -> None:
                barrier.wait(timeout=10)
                try:
                    authorize(gate, c, deliver=False)
                except PreviewRefusal as exc:
                    outcome.append(exc.code)
                else:
                    outcome.append("receipt")

            def supersede() -> None:
                barrier.wait(timeout=10)
                gate.expect_plan(OTHER_PLAN)

            threads = [threading.Thread(target=approve),
                       threading.Thread(target=supersede)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10)
            self.assertEqual(len(outcome), 1)
            self.assertIn(outcome[0], ("receipt", "stale_plan"))


if __name__ == "__main__":
    unittest.main()
