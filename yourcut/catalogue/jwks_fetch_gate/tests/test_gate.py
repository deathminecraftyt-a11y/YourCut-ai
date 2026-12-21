"""Tests garde fetch JWKS — doubles en mémoire, aucun réseau réel.

Chaque borne du plan (timeout total, taille, redirections, HTTPS issuer
épinglé, cooldown, single-flight, profondeur/nb clés JSON) est une sonde
nommée, y compris source lente et source énorme.
"""
import json
import threading
import time
import unittest

from ..gate import (FETCH_MAX_BYTES, ISSUER_PINNED, FetchResponse,
                    JwksFetchError, JwksFetchGate, build_jwks_url,
                    parse_bounded_jwks)

JWKS = {"keys": [{"kty": "OKP", "crv": "Ed25519", "kid": "kid-1",
                  "x": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"}]}
BODY = json.dumps(JWKS).encode()
HEADERS = {"Content-Type": "application/jwk-set+json; charset=utf-8",
           "Content-Length": str(len(BODY))}


class FakeMono:
    def __init__(self, start=1000.0):
        self.t = start

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds


def ok_response(body=BODY, headers=None, **kw):
    return FetchResponse(status=200, headers=dict(HEADERS) if headers is None
                         else headers, body=body, **kw)


class Transport:
    """Double compté : rend/réagit selon un script par appel."""

    def __init__(self, script):
        self.script = script  # callable(request, call_number) -> response
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        return self.script(request, len(self.requests))


def gate(transport, mono=None, **kw):
    return JwksFetchGate(transport, monotonic_clock=mono or FakeMono(), **kw)


class GateTestCase(unittest.TestCase):
    def assertRefused(self, fn, code, reason=None):
        with self.assertRaises(JwksFetchError) as cm:
            fn()
        self.assertEqual(cm.exception.code, code)
        if reason is not None:
            self.assertEqual(cm.exception.reason, reason)
        return cm.exception


class TestPinnedIssuer(GateTestCase):
    def test_request_is_pinned_https_no_secret(self):
        transport = Transport(lambda req, n: ok_response())
        g = gate(transport)
        self.assertEqual(g.fetch(), JWKS)
        (request,) = transport.requests
        self.assertEqual(request.url,
                         ISSUER_PINNED + "/.well-known/jwks.json")
        self.assertTrue(request.url.startswith("https://"))
        self.assertEqual(request.method, "GET")
        self.assertFalse(request.follow_redirects)
        self.assertEqual(request.timeout_seconds, 3.0)
        self.assertEqual(request.max_bytes, FETCH_MAX_BYTES)
        names = {name.lower() for name, _ in request.headers}
        self.assertNotIn("authorization", names)
        self.assertNotIn("cookie", names)

    def test_other_issuer_refused_at_construction(self):
        transport = Transport(lambda req, n: ok_response())
        for issuer in ("http://quantum-mcp-nlox.vercel.app",
                       "https://evil.example",
                       "https://quantum-mcp-nlox.vercel.app.evil.example",
                       "https://user@quantum-mcp-nlox.vercel.app",
                       ISSUER_PINNED + "/path", ISSUER_PINNED + "?x=1",
                       ISSUER_PINNED + "/", "", None, 42):
            with self.subTest(issuer=issuer):
                with self.assertRaises(ValueError):
                    gate(transport, issuer=issuer)

    def test_issuer_constant_matches_verifier_v2(self):
        # Égalité prouvée en test seulement : aucun couplage d'import
        # production entre prototypes (constante source unique au câblage).
        from ...approval_verifier_v2.verifier import (
            ISSUER_PINNED as VERIFIER_ISSUER)
        self.assertEqual(ISSUER_PINNED, VERIFIER_ISSUER)

    def test_jwks_path_traversal_and_absolute_refused(self):
        transport = Transport(lambda req, n: ok_response())
        for path in ("https://evil.example/jwks.json", "//evil.example/x",
                      "/../secret", "/a/../b", "/jwks.json?x=1",
                      "/jwks.json#frag", "/jwks\\json", "jwks.json", "/",
                      "/a//b", "", None):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    gate(transport, jwks_path=path)
        self.assertEqual(build_jwks_url(jwks_path="/auth/jwks.json"),
                         ISSUER_PINNED + "/auth/jwks.json")

    def test_constructor_bounds(self):
        transport = Transport(lambda req, n: ok_response())
        for kw in ({"timeout_seconds": 0}, {"timeout_seconds": 3.1},
                   {"timeout_seconds": True}, {"timeout_seconds": float("inf")},
                   {"max_bytes": 512}, {"max_bytes": FETCH_MAX_BYTES + 1},
                   {"max_bytes": True}, {"cooldown_seconds": 59},
                   {"cooldown_seconds": float("nan")}):
            with self.subTest(kw=kw):
                with self.assertRaises(ValueError):
                    gate(transport, **kw)
        with self.assertRaises(ValueError):
            JwksFetchGate("pas-callable")
        with self.assertRaises(ValueError):
            JwksFetchGate(transport, monotonic_clock="pas-callable")


class TestRedirectsAndStatus(GateTestCase):
    def test_any_redirect_refused_even_same_origin_https(self):
        for status, location in (
                (301, ISSUER_PINNED + "/.well-known/jwks.json"),
                (302, "http://quantum-mcp-nlox.vercel.app/.well-known/jwks.json"),
                (307, "https://evil.example/jwks.json"),
                (308, "/ailleurs")):
            with self.subTest(status=status):
                transport = Transport(lambda req, n, s=status, loc=location:
                                      FetchResponse(s, {"Location": loc},
                                                    b"SECRET-BODY"))
                error = self.assertRefused(
                    gate(transport).fetch, "approval_jwks_unavailable",
                    "redirect_refused")
                self.assertNotIn("evil", str(error))
                self.assertNotIn("SECRET", str(error))

    def test_final_url_mismatch_refused(self):
        for final in ("http://quantum-mcp-nlox.vercel.app/.well-known/jwks.json",
                      "https://evil.example/.well-known/jwks.json",
                      ISSUER_PINNED + "/autre.json",
                      ISSUER_PINNED + "/.well-known/jwks.json?x=1"):
            with self.subTest(final=final):
                transport = Transport(lambda req, n, f=final:
                                      ok_response(final_url=f))
                self.assertRefused(gate(transport).fetch,
                                   "approval_jwks_unavailable",
                                   "final_url_not_pinned")
        transport = Transport(lambda req, n: ok_response(
            final_url=ISSUER_PINNED + "/.well-known/jwks.json"))
        self.assertEqual(gate(transport).fetch(), JWKS)

    def test_non_200_and_bad_status_type_refused(self):
        for status in (204, 400, 404, 500, "200", 200.0, True, None):
            with self.subTest(status=status):
                transport = Transport(lambda req, n, s=status:
                                      FetchResponse(s, dict(HEADERS), BODY))
                self.assertRefused(gate(transport).fetch,
                                   "approval_jwks_unavailable")


class TestSizeBounds(GateTestCase):
    def test_announced_too_large_refused_before_reading_body(self):
        consumed = []

        def chunks():
            consumed.append(True)
            yield BODY

        headers = {"Content-Type": "application/json",
                   "Content-Length": str(FETCH_MAX_BYTES + 1)}
        transport = Transport(lambda req, n: FetchResponse(
            200, headers, chunks()))
        self.assertRefused(gate(transport).fetch, "approval_jwks_invalid",
                           "body_too_large_announced")
        self.assertEqual(consumed, [])

    def test_streaming_too_large_aborts_without_consuming_rest(self):
        consumed = []

        def chunks():
            for i in range(100):
                consumed.append(i)
                yield b"x" * 4096

        headers = {"Content-Type": "application/json"}
        transport = Transport(lambda req, n: FetchResponse(
            200, headers, chunks()))
        self.assertRefused(gate(transport).fetch, "approval_jwks_invalid",
                           "body_too_large")
        # 17 chunks de 4 Kio dépassent 64 Kio ; le reste n'est pas lu.
        self.assertLessEqual(len(consumed), 17)

    def test_exactly_max_bytes_valid_and_one_more_refused(self):
        padded = BODY + b" " * (FETCH_MAX_BYTES - len(BODY))
        headers = {"Content-Type": "application/json",
                   "Content-Length": str(len(padded))}
        transport = Transport(lambda req, n: ok_response(padded, headers))
        self.assertEqual(gate(transport).fetch(), JWKS)
        transport = Transport(lambda req, n: ok_response(padded + b" ",
                                                         headers))
        self.assertRefused(gate(transport).fetch, "approval_jwks_invalid")

    def test_content_length_mismatch_and_malformed_refused(self):
        for declared in (str(len(BODY) + 1), "abc", "-1", "1.5", ""):
            with self.subTest(declared=declared):
                headers = {"Content-Type": "application/json",
                           "Content-Length": declared}
                transport = Transport(lambda req, n, h=headers:
                                      ok_response(headers=h))
                self.assertRefused(gate(transport).fetch,
                                   "approval_jwks_invalid")

    def test_chunk_types_and_empty_chunk_flood_refused(self):
        headers = {"Content-Type": "application/json"}
        transport = Transport(lambda req, n: FetchResponse(
            200, headers, [BODY[:10], "texte", BODY[10:]]))
        self.assertRefused(gate(transport).fetch, "approval_jwks_invalid",
                           "chunk_type")

        def empty_flood():
            while True:
                yield b""

        transport = Transport(lambda req, n: FetchResponse(
            200, headers, empty_flood()))
        self.assertRefused(gate(transport).fetch, "approval_jwks_invalid",
                           "too_many_chunks")
        transport = Transport(lambda req, n: ok_response(body="texte"))
        self.assertRefused(gate(transport).fetch, "approval_jwks_invalid",
                           "body_type")


class TestContentHeaders(GateTestCase):
    def test_content_type_and_encoding_strict(self):
        cases = [
            ({}, "content_type_missing"),
            ({"Content-Type": "text/html"}, "content_type_refused"),
            ({"Content-Type": "application/json; charset=latin-1"},
             "content_type_charset"),
            ({"Content-Type": "application/json; boundary=x"},
             "content_type_parameter"),
            ({"Content-Type": "application/json",
              "Content-Encoding": "gzip"}, "content_encoding_refused"),
        ]
        for headers, reason in cases:
            with self.subTest(headers=headers):
                transport = Transport(lambda req, n, h=headers:
                                      ok_response(headers=h))
                self.assertRefused(gate(transport).fetch,
                                   "approval_jwks_invalid", reason)
        for headers in ({"Content-Type": "application/json"},
                        {"Content-Type": "APPLICATION/JSON; CHARSET=UTF-8"},
                        {"content-type": "application/jwk-set+json",
                         "content-encoding": "identity"}):
            transport = Transport(lambda req, n, h=headers:
                                  ok_response(headers=h))
            self.assertEqual(gate(transport).fetch(), JWKS)

    def test_conflicting_duplicate_headers_refused(self):
        pairs = [("Content-Type", "application/json"),
                 ("content-length", str(len(BODY))),
                 ("Content-Length", str(len(BODY) + 1))]
        transport = Transport(lambda req, n: FetchResponse(200, pairs, BODY))
        self.assertRefused(gate(transport).fetch,
                           "approval_jwks_unavailable",
                           "headers_conflicting_duplicate")
        transport = Transport(lambda req, n: FetchResponse(
            200, [("Content-Type", "application/json\r\nX-Evil: 1")], BODY))
        self.assertRefused(gate(transport).fetch,
                           "approval_jwks_unavailable")


class TestTimeoutTotal(GateTestCase):
    def test_slow_transport_result_discarded_even_if_valid(self):
        mono = FakeMono()

        def slow(req, n):
            mono.advance(3.1)
            return ok_response()

        transport = Transport(slow)
        self.assertRefused(gate(transport, mono).fetch,
                           "approval_jwks_unavailable", "timeout_total")

    def test_slow_chunk_discarded(self):
        mono = FakeMono()

        def chunks():
            yield BODY[:10]
            mono.advance(10)
            yield BODY[10:]

        headers = {"Content-Type": "application/json"}
        transport = Transport(lambda req, n: FetchResponse(
            200, headers, chunks()))
        self.assertRefused(gate(transport, mono).fetch,
                           "approval_jwks_unavailable", "timeout_total")

    def test_within_budget_accepted(self):
        mono = FakeMono()

        def brisk(req, n):
            mono.advance(2.9)
            return ok_response()

        self.assertEqual(gate(Transport(brisk), mono).fetch(), JWKS)

    def test_transport_exceptions_rabattues_sans_fuite(self):
        for exc in (TimeoutError("socket SECRET"), OSError("dns SECRET"),
                    RuntimeError("boom SECRET")):
            def boom(req, n, e=exc):
                raise e

            error = self.assertRefused(gate(Transport(boom)).fetch,
                                       "approval_jwks_unavailable",
                                       "transport_failed")
            self.assertNotIn("SECRET", str(error))


class TestJsonBounds(GateTestCase):
    def test_parse_bounded_jwks_refusals(self):
        cases = [
            (b"\xef\xbb\xbf" + BODY, "body_bom"),
            (b'{"keys": [{"kid": "a", "kid": "b"}]}',
             "json_duplicate_key"),
            (b'{"keys": [NaN]}', "json_constant"),
            (b'{"keys": [Infinity]}', "json_constant"),
            (b'{"keys": []}', "jwks_keys_shape"),
            (b'{"keys": {}}', "jwks_keys_shape"),
            (b'[]', "jwks_not_object"),
            (b'pas du json', "json_malformed"),
            (b'{"keys": ["\xff"]}', "body_not_utf8"),
            (json.dumps({"keys": [{}] * 257}).encode(), "jwks_keys_shape"),
        ]
        for body, reason in cases:
            with self.subTest(body=body[:40]):
                self.assertRefused(lambda b=body: parse_bounded_jwks(b),
                                   "approval_jwks_invalid", reason)
        # 256 entrées : acceptées par la garde (filtrage au vérificateur),
        # y compris entrées non-mapping d'un JWKS mixte.
        mixed = json.dumps({"keys": [None, {"kty": "RSA"}] * 128}).encode()
        self.assertEqual(len(parse_bounded_jwks(mixed)["keys"]), 256)

    def test_deep_nesting_refused_by_scan_not_recursion(self):
        deep = b'{"keys": [' + b"[" * 20000 + b"]" * 20000 + b"]}"
        self.assertLess(len(deep), FETCH_MAX_BYTES)
        self.assertRefused(lambda: parse_bounded_jwks(deep),
                           "approval_jwks_invalid", "json_too_deep")
        # Crochets dans une chaîne : ne comptent pas.
        tricky = json.dumps({"keys": [{"kid": "[[[[[[[[[[[[[[[[[["}]})
        self.assertEqual(parse_bounded_jwks(tricky.encode())["keys"][0]["kid"],
                         "[[[[[[[[[[[[[[[[[[")


class TestCooldown(GateTestCase):
    def test_success_reserved_during_cooldown_then_refetch(self):
        mono = FakeMono()
        transport = Transport(lambda req, n: ok_response())
        g = gate(transport, mono)
        first = g.fetch()
        first["keys"].clear()  # mutation appelant : cache intact
        mono.advance(59)
        self.assertEqual(g.fetch(), JWKS)
        self.assertEqual(g.fetch_count, 1)
        mono.advance(1)  # +60 s : nouvel essai, pas de TTL de cache propre
        self.assertEqual(g.fetch(), JWKS)
        self.assertEqual(g.fetch_count, 2)

    def test_failure_cooldown_then_retry_no_stale(self):
        mono = FakeMono()
        state = {"fail": False}

        def script(req, n):
            if state["fail"]:
                raise OSError("down")
            return ok_response()

        g = gate(Transport(script), mono)
        self.assertEqual(g.fetch(), JWKS)
        mono.advance(60)
        state["fail"] = True
        self.assertRefused(g.fetch, "approval_jwks_unavailable",
                           "transport_failed")
        # Pendant le cooldown d'échec : refus, cache ancien NON servi.
        mono.advance(30)
        self.assertRefused(g.fetch, "approval_jwks_unavailable", "cooldown")
        self.assertEqual(g.fetch_count, 2)
        mono.advance(30)
        state["fail"] = False
        self.assertEqual(g.fetch(), JWKS)
        self.assertEqual(g.fetch_count, 3)

    def test_first_failure_cooldown(self):
        mono = FakeMono()
        transport = Transport(lambda req, n: (_ for _ in ()).throw(
            OSError("down")))
        g = gate(transport, mono)
        self.assertRefused(g.fetch, "approval_jwks_unavailable")
        self.assertRefused(g.fetch, "approval_jwks_unavailable", "cooldown")
        self.assertEqual(g.fetch_count, 1)
        mono.advance(60)
        self.assertRefused(g.fetch, "approval_jwks_unavailable",
                           "transport_failed")
        self.assertEqual(g.fetch_count, 2)

    def test_burst_calls_single_attempt(self):
        mono = FakeMono()
        transport = Transport(lambda req, n: ok_response())
        g = gate(transport, mono)
        for _ in range(50):
            self.assertEqual(g(), JWKS)  # forme source zéro-arg
        self.assertEqual(g.fetch_count, 1)


class TestSingleFlight(GateTestCase):
    def test_concurrent_calls_one_transport_attempt(self):
        entered = threading.Event()
        release = threading.Event()

        def slow(req, n):
            entered.set()
            release.wait(timeout=5)
            return ok_response()

        g = gate(Transport(slow))
        results, errors = [], []

        def worker():
            try:
                results.append(g.fetch())
            except JwksFetchError as exc:  # pragma: no cover - échec test
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        self.assertTrue(entered.wait(timeout=5))
        time.sleep(0.05)
        release.set()
        for thread in threads:
            thread.join(timeout=5)
        self.assertEqual(errors, [])
        self.assertEqual(results, [JWKS] * 8)
        self.assertEqual(g.fetch_count, 1)

    def test_concurrent_failure_one_attempt_all_refused(self):
        def slow_fail(req, n):
            time.sleep(0.05)
            raise OSError("down")

        g = gate(Transport(slow_fail))
        codes = []

        def worker():
            try:
                g.fetch()
                codes.append("ok")
            except JwksFetchError as exc:
                codes.append(exc.code)

        threads = [threading.Thread(target=worker) for _ in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)
        self.assertEqual(codes, ["approval_jwks_unavailable"] * 6)
        self.assertEqual(g.fetch_count, 1)

    def test_reentrant_transport_refused_not_deadlock(self):
        holder = {}
        inner_codes = []

        def reentrant(req, n):
            try:
                holder["gate"].fetch()
            except JwksFetchError as exc:
                inner_codes.append(exc.reason)
            return ok_response()

        holder["gate"] = gate(Transport(reentrant))
        self.assertEqual(holder["gate"].fetch(), JWKS)
        self.assertEqual(inner_codes, ["reentrant_fetch"])


class TestClock(GateTestCase):
    def test_clock_invalid_or_backwards_refused(self):
        transport = Transport(lambda req, n: ok_response())
        for clock in (lambda: float("nan"), lambda: "midi", lambda: True,
                      lambda: (_ for _ in ()).throw(RuntimeError("x"))):
            with self.subTest(clock=clock):
                self.assertRefused(
                    gate(transport, clock).fetch,
                    "approval_jwks_unavailable")
        mono = FakeMono()
        g = gate(transport, mono)
        self.assertEqual(g.fetch(), JWKS)
        mono.t -= 10  # horloge qui recule : refus, pas cooldown négatif
        self.assertRefused(g.fetch, "approval_jwks_unavailable",
                           "clock_not_monotonic")


if __name__ == "__main__":
    unittest.main()
