"""Tests du prototype transport d'aperçu avant/après (logique pure).

Fixtures : PNG synthétiques décodables (demo.synthetic_png) ; en-têtes
JPEG/WebP minimaux construits ici pour le parseur seulement — ils ne
prouvent aucun décodage réel (limite documentée).
"""

import hashlib
import struct
import threading
import unittest
import zlib

from ..demo import synthetic_png
from ..transport import (
    CHUNK_BYTES,
    MAX_IMAGE_BYTES,
    PreviewManifest,
    PreviewTransportGate,
    TransportRefusal,
    build_manifest,
    chunk_plan,
    inspect_image,
    manifest_from_dict,
    manifest_to_dict,
    reassemble_image,
    split_image,
    verify_chunk,
)

PLAN = "sha256:" + hashlib.sha256(b"plan-test").hexdigest()
BEFORE = synthetic_png(320, 180, (40, 40, 90))
AFTER = synthetic_png(320, 180, (30, 80, 200))


def manifest(before=BEFORE, after=AFTER, created_at=1_000, ttl=300, **kw):
    args = dict(
        plan_hash=PLAN, timecode_ticks=48, fps=(25, 1),
        created_at=created_at, ttl_seconds=ttl,
    )
    args.update(kw)
    return build_manifest(before, after, **args)


def noisy_png(width=640, height=360):
    """PNG quasi incompressible (> 1 chunk) déterministe."""
    stream = b""
    counter = 0
    while len(stream) < width * height * 3:
        stream += hashlib.sha256(f"noise-{counter}".encode()).digest()
        counter += 1
    rows = b"".join(
        b"\x00" + stream[y * width * 3 : (y + 1) * width * 3]
        for y in range(height)
    )

    def chunk(kind, payload):
        crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(rows, level=0)) + chunk(b"IEND", b"")
    )


def jpeg_header(width=320, height=180):
    sof = struct.pack(">HBHHB", 8 + 3 * 3, 8, height, width, 3) + bytes(
        [1, 0x22, 0, 2, 0x11, 1, 3, 0x11, 1]
    )
    sos = struct.pack(">HB", 6 + 2 * 3, 3) + bytes(
        [1, 0x00, 2, 0x11, 3, 0x11, 0, 63, 0]
    )
    return b"\xff\xd8\xff\xc0" + sof + b"\xff\xda" + sos + b"\x00\xff\xd9"


def webp_vp8l(width=320, height=180):
    bits = (width - 1) | ((height - 1) << 14)
    payload = b"\x2f" + bits.to_bytes(4, "little")
    chunk = b"VP8L" + struct.pack("<I", len(payload)) + payload
    if len(payload) & 1:
        chunk += b"\x00"
    return b"RIFF" + struct.pack("<I", 4 + len(chunk)) + b"WEBP" + chunk


class RefusalCase(unittest.TestCase):
    def assertRefusal(self, code, fn, *args, **kwargs):
        with self.assertRaises(TransportRefusal) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)


class TestInspect(RefusalCase):
    def test_png_dimensions_read_from_bytes(self):
        ref = inspect_image(BEFORE)
        self.assertEqual((ref.format, ref.width, ref.height), ("image/png", 320, 180))
        self.assertEqual(ref.asset_id, "pv_" + hashlib.sha256(BEFORE).hexdigest())
        self.assertEqual(ref.size_bytes, len(BEFORE))

    def test_jpeg_and_webp_headers(self):
        self.assertEqual(inspect_image(jpeg_header()).format, "image/jpeg")
        ref = inspect_image(webp_vp8l())
        self.assertEqual((ref.format, ref.width, ref.height), ("image/webp", 320, 180))

    def test_no_invented_image(self):
        for absent in (None, b"", "", "avant.png", 123, {"path": "x.png"}):
            self.assertRefusal("image_absent", inspect_image, absent)

    def test_unsupported_formats(self):
        self.assertRefusal("unsupported_format", inspect_image, b"GIF89a" + b"\x00" * 32)
        self.assertRefusal(
            "unsupported_format", inspect_image, b"<svg xmlns='x'></svg>" + b" " * 32
        )
        self.assertRefusal("unsupported_format", inspect_image, b"pas une image" * 4)

    def test_truncated_and_corrupt_png(self):
        self.assertRefusal("image_truncated", inspect_image, BEFORE[: len(BEFORE) // 2])
        corrupt = bytearray(BEFORE)
        corrupt[-20] ^= 0xFF  # dans l'IDAT : CRC ou structure cassés
        with self.assertRaises(TransportRefusal):
            inspect_image(bytes(corrupt))

    def test_jpeg_without_eoi_truncated(self):
        self.assertRefusal("image_truncated", inspect_image, jpeg_header()[:-2])

    def test_webp_vp8x_canvas_alone_is_not_an_image(self):
        payload = bytes(4) + (319).to_bytes(3, "little") + (179).to_bytes(3, "little")
        chunk = b"VP8X" + struct.pack("<I", len(payload)) + payload
        canvas_only = b"RIFF" + struct.pack("<I", 4 + len(chunk)) + b"WEBP" + chunk
        self.assertRefusal("image_malformed", inspect_image, canvas_only)
        # Canvas + vrai chunk image cohérent : accepté.
        vp8l = webp_vp8l()[12:]
        both = b"RIFF" + struct.pack("<I", 4 + len(chunk) + len(vp8l)) + b"WEBP" + chunk + vp8l
        self.assertEqual(inspect_image(both).format, "image/webp")

    def test_webp_riff_size_mismatch(self):
        bad = bytearray(webp_vp8l())
        bad[4] ^= 0xFF
        self.assertRefusal("image_malformed", inspect_image, bytes(bad))


class TestBounds(RefusalCase):
    def test_byte_bound_checked_first(self):
        self.assertRefusal("image_too_large", inspect_image, bytes(MAX_IMAGE_BYTES + 1))

    def test_too_small_to_judge(self):
        self.assertRefusal(
            "image_too_small_to_judge", inspect_image, synthetic_png(319, 180, (1, 2, 3))
        )

    def test_dimension_bound(self):
        self.assertRefusal(
            "dimension_out_of_bounds", inspect_image, synthetic_png(1921, 10, (1, 2, 3))
        )

    def test_pixel_bound(self):
        self.assertRefusal(
            "dimension_out_of_bounds", inspect_image, synthetic_png(1920, 1081, (1, 2, 3))
        )

    def test_max_bounds_accepted(self):
        ref = inspect_image(synthetic_png(1920, 1080, (9, 9, 9)))
        self.assertEqual((ref.width, ref.height), (1920, 1080))


class TestManifest(RefusalCase):
    def test_pair_and_hash_binding(self):
        m = manifest()
        self.assertNotEqual(m.before.asset_id, m.after.asset_id)
        self.assertEqual(m.expires_at, 1_300)
        other_plan = manifest(plan_hash="sha256:" + "0" * 64)
        self.assertNotEqual(m.manifest_hash, other_plan.manifest_hash)

    def test_unchanged_pair_refused(self):
        self.assertRefusal("preview_unchanged", manifest, BEFORE, BEFORE)

    def test_pair_mismatch_dimensions_and_format(self):
        self.assertRefusal(
            "preview_pair_mismatch", manifest, BEFORE, synthetic_png(640, 180, (1, 1, 1))
        )
        self.assertRefusal("preview_pair_mismatch", manifest, BEFORE, jpeg_header())

    def test_invalid_plan_fps_ttl_timecode(self):
        self.assertRefusal("invalid_manifest", manifest, plan_hash="plan-libre")
        self.assertRefusal("invalid_manifest", manifest, fps=(23, 1))
        self.assertRefusal("invalid_manifest", manifest, fps=(25.0, 1))
        self.assertRefusal("invalid_manifest", manifest, ttl=0)
        self.assertRefusal("invalid_manifest", manifest, ttl=901)
        self.assertRefusal("invalid_manifest", manifest, ttl=True)
        self.assertRefusal("invalid_manifest", manifest, timecode_ticks=-1)
        self.assertRefusal("invalid_manifest", manifest, created_at=-5)

    def test_missing_side_never_invented(self):
        self.assertRefusal("image_absent", manifest, BEFORE, None)
        self.assertRefusal("image_absent", manifest, None, AFTER)

    def test_dict_roundtrip_without_bytes_or_path(self):
        m = manifest()
        data = manifest_to_dict(m)
        text = repr(data)
        for forbidden in ("base64", "path", "url", "placeholder"):
            self.assertNotIn(forbidden, text)
        self.assertEqual(manifest_from_dict(data), m)

    def test_dict_strict_parsing(self):
        data = manifest_to_dict(manifest())
        for mutate, code in (
            (lambda d: d.update(path="/tmp/x.png"), "free_path_forbidden"),
            (lambda d: d["before"].update(base64="AAAA"), "free_path_forbidden"),
            (lambda d: d.update(extra=1), "invalid_manifest"),
            (lambda d: d.pop("after"), "invalid_manifest"),
            (lambda d: d.update(timecode_ticks=True), "invalid_manifest"),
            (lambda d: d.update(expires_at=d["expires_at"] + 60), "manifest_hash_mismatch"),
            (lambda d: d["before"].update(width=640), "preview_pair_mismatch"),
            (
                lambda d: d["before"].update(chunk_hashes=["0" * 64]),
                "manifest_hash_mismatch",
            ),
            (lambda d: d["before"].update(chunk_hashes="abc"), "invalid_manifest"),
            (lambda d: d.update(version="autre/9"), "invalid_manifest"),
        ):
            import copy

            broken = copy.deepcopy(data)
            mutate(broken)
            self.assertRefusal(code, manifest_from_dict, broken)

    def test_forged_manifest_revalidated_by_gate(self):
        m = manifest()
        forged = object.__new__(PreviewManifest)
        for field in (
            "version", "plan_hash", "timecode_ticks", "fps_num", "fps_den",
            "before", "after", "created_at", "manifest_hash",
        ):
            object.__setattr__(forged, field, getattr(m, field))
        object.__setattr__(forged, "expires_at", m.expires_at + 10_000)
        gate = PreviewTransportGate()
        self.assertRefusal(
            "invalid_manifest", gate.declare_delivery, "s1", forged,
            before_bytes=BEFORE, after_bytes=AFTER, now=1_010,
        )


class TestChunks(RefusalCase):
    def test_multi_chunk_plan_and_reassembly(self):
        raw = noisy_png()
        self.assertGreater(len(raw), CHUNK_BYTES)
        ref = inspect_image(raw)
        plan = chunk_plan(ref)
        self.assertGreater(len(plan), 1)
        self.assertEqual(sum(spec.length for spec in plan), len(raw))
        chunks = split_image(raw)
        self.assertEqual(reassemble_image(ref, dict(enumerate(chunks))), raw)

    def test_chunk_refusals(self):
        raw = noisy_png()
        ref = inspect_image(raw)
        chunks = dict(enumerate(split_image(raw)))
        missing = dict(chunks)
        missing.pop(0)
        self.assertRefusal("chunk_set_mismatch", reassemble_image, ref, missing)
        extra = dict(chunks)
        extra[len(chunks)] = b"x"
        self.assertRefusal("chunk_set_mismatch", reassemble_image, ref, extra)
        swapped = dict(chunks)
        swapped[0], swapped[1] = chunks[1], chunks[0]
        with self.assertRaises(TransportRefusal):
            reassemble_image(ref, swapped)
        self.assertRefusal("invalid_chunk", verify_chunk, ref, True, chunks[0])
        self.assertRefusal("invalid_chunk", verify_chunk, ref, 99, chunks[0])
        self.assertRefusal("chunk_size_mismatch", verify_chunk, ref, 0, chunks[0][:-1])


class TestGate(RefusalCase):
    def setUp(self):
        self.m = manifest()
        self.gate = PreviewTransportGate()

    def declare(self, gate=None, m=None, session="s1", now=1_010, **kw):
        args = dict(before_bytes=BEFORE, after_bytes=AFTER, now=now)
        args.update(kw)
        return (gate or self.gate).declare_delivery(session, m or self.m, **args)

    def approve(self, gate=None, m=None, session="s1", now=1_020, **kw):
        m = m or self.m
        args = dict(
            approval_id="appr-1", seen_manifest_hash=m.manifest_hash, now=now
        )
        args.update(kw)
        return (gate or self.gate).authorize_approval(session, m, **args)

    def test_approval_only_if_delivery_declared(self):
        # Hash exact copié depuis le manifeste : insuffisant sans livraison.
        # Horloge monotone : la tentative refusée précède la déclaration.
        self.assertRefusal("delivery_not_declared", self.approve, now=1_005)
        self.declare()
        receipt = self.approve()
        self.assertEqual(receipt.plan_hash, PLAN)
        self.assertEqual(receipt.before_asset_id, self.m.before.asset_id)

    def test_delivery_other_session_insufficient(self):
        self.declare(session="autre")
        self.assertRefusal("delivery_not_declared", self.approve, session="s1")

    def test_declaration_requires_exact_bytes_both_sides(self):
        self.assertRefusal("image_absent", self.declare, after_bytes=None)
        self.assertRefusal("image_absent", self.declare, before_bytes=b"")
        self.assertRefusal(
            "delivered_image_mismatch", self.declare,
            before_bytes=AFTER, after_bytes=BEFORE,
        )
        self.assertRefusal(
            "delivered_image_mismatch", self.declare,
            after_bytes=synthetic_png(320, 180, (1, 2, 3)),
        )
        # Aucune des déclarations refusées n'a ouvert le gate.
        self.assertRefusal("delivery_not_declared", self.approve)

    def test_seen_hash_must_match(self):
        self.declare()
        self.assertRefusal(
            "manifest_hash_mismatch", self.approve, seen_manifest_hash=None
        )
        self.assertRefusal(
            "manifest_hash_mismatch", self.approve,
            seen_manifest_hash="sha256:" + "0" * 64,
        )

    def test_expiration_boundary(self):
        self.declare(now=1_010)
        self.assertRefusal(
            "preview_expired", self.approve, now=self.m.expires_at
        )

    def test_declaration_expired_and_future_skew(self):
        self.assertRefusal(
            "preview_expired", self.declare, now=self.m.expires_at
        )
        gate = PreviewTransportGate()
        self.assertRefusal(
            "preview_not_yet_valid", self.declare, gate=gate, now=900
        )
        # Skew de 60 s toléré : created_at=1000, now=950 passe.
        self.declare(gate=PreviewTransportGate(), now=950)

    def test_replay_approval_and_manifest(self):
        self.declare()
        self.approve()
        self.assertRefusal(
            "approval_replayed", self.approve, approval_id="appr-2", now=1_030
        )
        # Même approval_id sur un autre aperçu livré : refus aussi.
        m2 = manifest(created_at=1_040)
        self.declare(m=m2, now=1_050)
        self.assertRefusal("approval_replayed", self.approve, m=m2, now=1_060)

    def test_double_declaration_refused(self):
        self.declare()
        self.assertRefusal("delivery_replayed", self.declare, now=1_015)

    def test_clock_regression_refused(self):
        self.declare(now=1_010)
        self.assertRefusal("clock_regression", self.approve, now=1_005)

    def test_invalid_session_and_approval_ids(self):
        self.assertRefusal("invalid_session", self.declare, session="../s1")
        self.assertRefusal("invalid_session", self.declare, session="")
        self.declare()
        self.assertRefusal(
            "invalid_approval", self.approve, approval_id="a b"
        )

    def test_saturation_fail_closed_and_prune_after_expiry(self):
        gate = PreviewTransportGate(max_tracked=1)
        self.declare(gate=gate)
        m2 = manifest(created_at=1_020)
        self.assertRefusal(
            "gate_saturated", self.declare, gate=gate, m=m2, now=1_030
        )
        # Après expiration du premier (horloge monotone), la purge rouvre
        # une place sans rouvrir de rejeu : l'ancien est expiré.
        m3 = manifest(created_at=1_300)
        self.declare(gate=gate, m=m3, now=1_300)

    def test_absent_manifest(self):
        self.assertRefusal(
            "preview_absent", self.gate.authorize_approval, "s1", None,
            approval_id="a1", seen_manifest_hash=None, now=1_010,
        )


class TestConcurrency(RefusalCase):
    def test_exactly_one_approval_wins(self):
        m = manifest()
        gate = PreviewTransportGate()
        gate.declare_delivery(
            "s1", m, before_bytes=BEFORE, after_bytes=AFTER, now=1_010
        )
        results = []
        lock = threading.Lock()

        def attempt(i):
            try:
                gate.authorize_approval(
                    "s1", m, approval_id=f"appr-{i}",
                    seen_manifest_hash=m.manifest_hash, now=1_020,
                )
                outcome = "ok"
            except TransportRefusal as exc:
                outcome = exc.code
            with lock:
                results.append(outcome)

        threads = [threading.Thread(target=attempt, args=(i,)) for i in range(32)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results.count("ok"), 1)
        self.assertEqual(results.count("approval_replayed"), 31)


if __name__ == "__main__":
    unittest.main()
