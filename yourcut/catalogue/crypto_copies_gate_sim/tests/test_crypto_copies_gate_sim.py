"""Tests garde copies crypto + quarantaine : fixtures synthétiques + arbre réel."""
import tempfile
import unittest
from pathlib import Path

from ..gate import (ED25519_COPY, ED25519_MINT, HMAC_MINT, PRODUIT, PROTOTYPE,
                    QUARANTAINE, Declared, scan)

COPY = "def _xrecover(y):\n    return y\ndef _scalarmult(p, e):\n    return p\n"
HMAC = "import hmac\ndef mac(k, m):\n    return hmac.new(k, m).digest()\n"


def make_tree(files: dict) -> Path:
    tmp = tempfile.mkdtemp(prefix="crypto-gate-")
    root = Path(tmp)
    for rel, src in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src, encoding="utf-8")
    return root


class FixtureTests(unittest.TestCase):
    def scan(self, files, registry=None):
        return scan(make_tree(files), registry or {})

    def test_declared_prototype_copy_ok_exact_render(self):
        reg = {"yourcut/catalogue/sim/verifier.py":
               Declared(PROTOTYPE, frozenset({ED25519_COPY}))}
        r = self.scan({"yourcut/catalogue/sim/verifier.py": COPY}, reg)
        self.assertTrue(r.ok, r.render())
        self.assertEqual(
            r.render(),
            "yourcut/catalogue/sim/verifier.py|prototype|ed25519-copy\n"
            "RESULT OK findings=1 violations=0\n")

    def test_undeclared_new_copy_fails(self):
        r = self.scan({"yourcut/catalogue/sim/verifier.py": COPY})
        self.assertFalse(r.ok)
        self.assertIn("undeclared yourcut/catalogue/sim/verifier.py ed25519-copy",
                      r.violations[0])

    def test_undeclared_hmac_mint_alias_and_from_import(self):
        for src in ("import hmac as _hmac\ndef f(k,m):\n"
                    "    return _hmac.new(k,m).digest()\n",
                    "from hmac import new\ndef f(k,m):\n"
                    "    return new(k,m).digest()\n",
                    "import hmac\ndef f(k,m):\n"
                    "    return getattr(hmac, 'new')(k,m).digest()\n"):
            r = self.scan({"yourcut/mcp/evil.py": src})
            self.assertFalse(r.ok, src)
            self.assertEqual(r.findings[0].capabilities, frozenset({HMAC_MINT}))

    def test_docstring_mention_and_compare_digest_not_flagged(self):
        src = ('"""ed25519_sign _scalarmult hmac.new mint"""\n'
               "import hmac\ndef f(a,b):\n    return hmac.compare_digest(a,b)\n")
        r = self.scan({"yourcut/mcp/ok.py": src})
        self.assertTrue(r.ok, r.render())
        self.assertEqual(r.findings, ())

    def test_renamed_copy_caught_by_curve_constant(self):
        src = ("_P = 2**255 - 19\n"
               "def _decode_point(data):\n    return data\n")
        r = self.scan({"yourcut/catalogue/sim/x.py": src})
        self.assertFalse(r.ok)
        self.assertEqual(r.findings[0].capabilities, frozenset({ED25519_COPY}))

    def test_mint_in_verify_only_prototype_fails_even_if_declared(self):
        src = COPY + "def ed25519_sign(seed, msg):\n    return b''\n"
        reg = {"yourcut/catalogue/sim/verifier.py":
               Declared(PROTOTYPE, frozenset({ED25519_COPY, ED25519_MINT}))}
        r = self.scan({"yourcut/catalogue/sim/verifier.py": src}, reg)
        self.assertFalse(r.ok)
        self.assertTrue(any(v.startswith("ed25519-mint-forbidden")
                            for v in r.violations), r.render())

    def test_mint_in_mcp_fails_even_if_declared_produit(self):
        src = "def sign_consent(seed):\n    return b''\n"
        reg = {"yourcut/mcp/signer.py":
               Declared(PRODUIT, frozenset({ED25519_MINT}))}
        # G3 : aucun signataire sur l'hôte MCP, même déclaré produit.
        r = self.scan({"yourcut/mcp/signer.py": src}, reg)
        self.assertFalse(r.ok, r.render())
        self.assertTrue(any(v.startswith("ed25519-mint-forbidden")
                            for v in r.violations), r.render())
        r2 = self.scan({"yourcut/mcp/signer.py": src})
        self.assertFalse(r2.ok)

    def test_mcp_mint_exception_exacte_declaree_seulement(self):
        src = COPY + "def ed25519_public_key(seed):\n    return b''\n"
        reg = {"yourcut/mcp/approval.py":
               Declared(PRODUIT, frozenset({ED25519_COPY, ED25519_MINT}))}
        r = self.scan({"yourcut/mcp/approval.py": src}, reg)
        self.assertTrue(r.ok, r.render())
        self.assertEqual(len(r.exceptions), 1, r.render())
        self.assertTrue(r.exceptions[0].startswith(
            "mcp-mint yourcut/mcp/approval.py"), r.render())
        # Même fichier non déclaré : l'exception ne blanchit rien.
        r2 = self.scan({"yourcut/mcp/approval.py": src})
        self.assertFalse(r2.ok, r2.render())
        self.assertTrue(any(v.startswith("ed25519-mint-forbidden")
                            for v in r2.violations), r2.render())
        # Capacités déclarées différentes : pas d'exception non plus.
        reg3 = {"yourcut/mcp/approval.py":
                Declared(PRODUIT, frozenset({ED25519_MINT}))}
        r3 = self.scan({"yourcut/mcp/approval.py": src}, reg3)
        self.assertFalse(r3.ok, r3.render())
        # Exception périmée (mint disparu, fichier présent) : échec.
        r4 = self.scan({"yourcut/mcp/approval.py": "x = 1\n"}, reg)
        self.assertFalse(r4.ok, r4.render())
        self.assertTrue(any(v.startswith("stale-exception")
                            for v in r4.violations), r4.render())

    def test_capability_gain_and_loss_both_drift(self):
        reg = {"yourcut/catalogue/sim/verifier.py":
               Declared(PROTOTYPE, frozenset({ED25519_COPY}))}
        gain = self.scan({"yourcut/catalogue/sim/verifier.py": COPY + HMAC}, reg)
        self.assertTrue(any(v.startswith("capability-drift")
                            for v in gain.violations), gain.render())
        loss = self.scan({"yourcut/catalogue/sim/verifier.py": "x = 1\n"}, reg)
        self.assertTrue(any(v.startswith("capability-drift")
                            for v in loss.violations), loss.render())

    def test_declared_missing_and_classification_lie(self):
        reg = {"yourcut/engines/voice/consent.py":
               Declared(PROTOTYPE, frozenset({ED25519_COPY}))}
        missing = self.scan({"yourcut/__init__.py": ""}, reg)
        self.assertTrue(any(v.startswith("declared-missing")
                            for v in missing.violations), missing.render())
        lie = self.scan({"yourcut/engines/voice/consent.py": COPY}, reg)
        self.assertTrue(any(v.startswith("classification")
                            for v in lie.violations), lie.render())

    def test_quarantine_import_by_product_and_new_prototype(self):
        for rel in ("yourcut/mcp/use.py", "yourcut/catalogue/new_sim/use.py"):
            r = self.scan({rel: "from yourcut.catalogue.approval_verifier "
                                "import ed25519_verify\n"})
            self.assertFalse(r.ok, rel)
            self.assertTrue(any(v.startswith("quarantine-import")
                                for v in r.violations), r.render())
        rel = "yourcut/catalogue/new_sim/use.py"
        r = self.scan({rel: "from ..p0_voix import creer_document\n"})
        self.assertFalse(r.ok, r.render())

    def test_quarantine_self_package_and_tests_import_ok(self):
        r = self.scan({
            "yourcut/catalogue/approval_verifier/__init__.py":
                "from .verifier import ed25519_verify\n",
            "yourcut/catalogue/sim/tests/test_x.py":
                "from yourcut.catalogue.approval_verifier import ed25519_verify\n",
        })
        self.assertTrue(r.ok, r.render())

    def test_mint_in_tests_inventoried_not_blocked(self):
        r = self.scan({
            "yourcut/catalogue/sim/tests/fixtures_test_only.py":
                "from ..core import _scalarmult, _B\n"
                "def _sign(seed, msg):\n    return b''\n",
            "yourcut/catalogue/sim/test_sim.py": HMAC,
        })
        self.assertTrue(r.ok, r.render())
        self.assertEqual([f.classification for f in r.findings],
                         ["test-only", "test-only"])

    def test_product_test_named_file_does_not_blanch_mint(self):
        r = self.scan({"yourcut/mcp/test_evil.py": HMAC})
        self.assertFalse(r.ok, r.render())
        self.assertEqual(r.findings[0].classification, PRODUIT)

    def test_unparseable_and_symlink_fail_closed(self):
        r = self.scan({"yourcut/mcp/broken.py": "def (:\n"})
        self.assertFalse(r.ok)
        self.assertTrue(r.violations[0].startswith("unparseable"), r.render())
        root = make_tree({"yourcut/mcp/real.py": HMAC})
        (root / "yourcut/mcp/link.py").symlink_to(root / "yourcut/mcp/real.py")
        r2 = scan(root, {})
        self.assertTrue(any(v.startswith("symlink") for v in r2.violations),
                        r2.render())

    def test_generic_sign_without_ed_context_not_flagged(self):
        r = self.scan({"yourcut/web/icons.py": "def _sign(scale=1.0):\n"
                                               "    return scale\n"})
        self.assertTrue(r.ok, r.render())

    def test_dynamic_import_evasions_caught(self):
        r = self.scan({"yourcut/mcp/use.py":
                       "import importlib\n"
                       "m = importlib.import_module("
                       "'yourcut.catalogue.approval_verifier.verifier')\n"})
        self.assertFalse(r.ok, r.render())
        r = self.scan({"yourcut/mcp/evil.py":
                       "_h = __import__('hmac')\n"
                       "def f(k, m):\n    return _h.new(k, m).digest()\n"})
        self.assertFalse(r.ok, r.render())
        r = self.scan({"yourcut/catalogue/sim/x.py":
                       "_xrecover = lambda y: y\n"
                       "_scalarmult = lambda p, e: p\n"})
        self.assertFalse(r.ok, r.render())

    def test_deterministic_render_and_json(self):
        files = {"yourcut/catalogue/b_sim/store.py": HMAC,
                 "yourcut/catalogue/a_sim/verifier.py": COPY}
        r1, r2 = self.scan(files), self.scan(files)
        self.assertEqual(r1.render(), r2.render())
        self.assertEqual(r1.render_json(), r2.render_json())
        self.assertLess(r1.render().index("a_sim"), r1.render().index("b_sim"))


class RealTreeTests(unittest.TestCase):
    def test_real_tree_exact_inventory(self):
        root = Path(__file__).resolve().parents[4]
        r = scan(root)
        self.assertTrue(r.ok, r.render())
        self.assertEqual(len(r.findings), 18, r.render())
        self.assertEqual(len(r.exceptions), 4, r.render())
        by_path = {f.path: f for f in r.findings}
        self.assertEqual(
            by_path["yourcut/catalogue/approval_verifier/verifier.py"]
            .classification, QUARANTAINE)
        self.assertEqual(
            by_path["yourcut/catalogue/p0_voix/consentement.py"].capabilities,
            frozenset({ED25519_COPY, ED25519_MINT, HMAC_MINT}))
        self.assertEqual(
            by_path["yourcut/engines/voice/consent.py"].classification, PRODUIT)
        self.assertEqual(
            by_path["yourcut/mcp/approval.py"].capabilities,
            frozenset({ED25519_COPY, ED25519_MINT}))
        self.assertTrue(any(e.startswith(
            "mcp-mint yourcut/mcp/approval.py") for e in r.exceptions),
            r.render())
        # La zone de la garde elle-même ne se signale pas.
        self.assertFalse(any("crypto_copies_gate_sim" in p
                             and "tests" not in p for p in by_path))


if __name__ == "__main__":
    unittest.main()
