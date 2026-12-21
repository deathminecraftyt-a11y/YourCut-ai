"""Tests du prototype d'extraction core Ed25519 (verify-only).

Couvre la porte G3 de ``plan-corrections-qa-a1.md`` : contrat de types
(``verify`` rend ``False`` sur toute entrée malformée, jamais
d'exception), vecteurs ``x=0, signe=1`` (``y=1`` et ``y=q-1``, pour A
et R), représentants d'ordre 2/4/8 (+ identité, ordre mixte), vecteurs
RFC 8032 §7.1. Aucun mint hors ``fixtures_test_only`` (TEST ONLY).
"""
import array
import unittest

from ..core import (
    Ed25519PublicKey, _L, _P, _decode_point, _decode_subgroup_point,
    _encode_point, _scalarmult, ed25519_validate_public_key, ed25519_verify)
from .fixtures_test_only import (
    ATTACKER_SEED, TEST_SEED, mixed_order_point, public_key_test_only,
    sign_test_only, torsion_point)

MSG = b"yourcut ed25519 core sim"
PUBLIC = public_key_test_only(TEST_SEED)
SIGNATURE = sign_test_only(TEST_SEED, MSG)
IDENTITY = bytes([1]) + bytes(31)


def enc_y_sign(y: int, sign: int) -> bytes:
    return (y | (sign << 255)).to_bytes(32, "little")


class Rfc8032VectorTests(unittest.TestCase):
    # RFC 8032 §7.1 TEST 1/2/3 : seed/pk/message/signature publiés.
    VECTORS = [
        ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031"
         "cae7f60",
         "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f"
         "707511a",
         "",
         "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e0652"
         "24901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655"
         "141438e7a100b"),
        ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4"
         "fb8a6fb",
         "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12"
         "af4660c",
         "72",
         "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223eb"
         "db69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d"
         "291612bb0c00"),
        ("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b"
         "4458f7",
         "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548"
         "908025",
         "af82",
         "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db"
         "5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027"
         "beceea1ec40a"),
    ]

    def test_rfc_vectors_verify_and_signer_reproduces(self):
        for seed_hex, pk_hex, msg_hex, sig_hex in self.VECTORS:
            seed, pk = bytes.fromhex(seed_hex), bytes.fromhex(pk_hex)
            msg, sig = bytes.fromhex(msg_hex), bytes.fromhex(sig_hex)
            with self.subTest(pk=pk_hex[:8]):
                # Le signataire TEST ONLY reproduit pk et signature RFC :
                # l'algorithme de la fixture est ancré, pas auto-cohérent.
                self.assertEqual(public_key_test_only(seed), pk)
                self.assertEqual(sign_test_only(seed, msg), sig)
                self.assertTrue(ed25519_verify(pk, msg, sig))
                self.assertTrue(ed25519_validate_public_key(pk))
                self.assertFalse(ed25519_verify(pk, msg + b"x", sig))

    def test_bit_flips_and_wrong_key_refused(self):
        self.assertTrue(ed25519_verify(PUBLIC, MSG, SIGNATURE))
        for i in (0, 31, 32, 63):  # R début/fin, S début/fin
            forged = bytearray(SIGNATURE)
            forged[i] ^= 1
            self.assertFalse(
                ed25519_verify(PUBLIC, MSG, bytes(forged)), f"octet {i}")
        other = public_key_test_only(ATTACKER_SEED)
        self.assertFalse(ed25519_verify(other, MSG, SIGNATURE))
        self.assertFalse(ed25519_verify(PUBLIC, b"", SIGNATURE))


class TypeContractTests(unittest.TestCase):
    """G3 : False sur toute entrée malformée, types compris, sans lever."""

    BAD = [None, "texte", 123, True, 1.5, [1, 2, 3], (1, 2), {"a": 1},
           object(), array.array("B", bytes(32))]

    def test_bad_types_each_position(self):
        for bad in self.BAD:
            with self.subTest(type=type(bad).__name__):
                self.assertFalse(ed25519_verify(bad, MSG, SIGNATURE))
                self.assertFalse(ed25519_verify(PUBLIC, bad, SIGNATURE))
                self.assertFalse(ed25519_verify(PUBLIC, MSG, bad))
                self.assertFalse(ed25519_validate_public_key(bad))
                self.assertIsNone(Ed25519PublicKey.parse(bad))

    def test_bytes_like_accepted_each_position(self):
        class BytesSubclass(bytes):
            pass

        for wrap in (bytes, bytearray, memoryview, BytesSubclass):
            with self.subTest(wrap=wrap.__name__):
                self.assertTrue(ed25519_verify(
                    wrap(PUBLIC), wrap(MSG), wrap(SIGNATURE)))
        # memoryview en lecture seule et bytearray muté après coup :
        # snapshot à l'entrée, le résultat ne dépend pas de l'appelant.
        mutable = bytearray(PUBLIC)
        key = Ed25519PublicKey.parse(mutable)
        mutable[0] ^= 0xFF
        self.assertTrue(key.verify(MSG, SIGNATURE))
        self.assertEqual(key.raw, PUBLIC)

    def test_memoryview_non_byte_or_multidim_refused(self):
        ints = memoryview(array.array("I", [0] * 8))
        self.assertFalse(ed25519_verify(ints, MSG, SIGNATURE))
        grid = memoryview(PUBLIC).cast("B", [4, 8])
        self.assertFalse(ed25519_verify(grid, MSG, SIGNATURE))

    def test_wrong_lengths_refused(self):
        for n in (0, 1, 31, 33, 64):
            self.assertFalse(ed25519_verify(bytes(n), MSG, SIGNATURE))
        for n in (0, 32, 63, 65, 128):
            self.assertFalse(ed25519_verify(PUBLIC, MSG, bytes(n)))
        # Message vide = valide (vecteur RFC TEST 1) ; message long aussi.
        sig_empty = sign_test_only(TEST_SEED, b"")
        self.assertTrue(ed25519_verify(PUBLIC, b"", sig_empty))

    def test_object_with_bytes_dunder_refused(self):
        class PretendBytes:
            def __bytes__(self):
                return PUBLIC

            def __len__(self):
                return 32

        self.assertFalse(ed25519_verify(PretendBytes(), MSG, SIGNATURE))

    def test_validated_key_object_contract(self):
        key = Ed25519PublicKey.parse(PUBLIC)
        self.assertIsNotNone(key)
        self.assertTrue(ed25519_verify(key, MSG, SIGNATURE))
        self.assertTrue(ed25519_validate_public_key(key))
        self.assertEqual(key, Ed25519PublicKey.parse(bytearray(PUBLIC)))
        self.assertEqual(hash(key), hash(Ed25519PublicKey.parse(PUBLIC)))
        with self.assertRaises(TypeError):  # pas de construction directe
            Ed25519PublicKey(PUBLIC, None)
        with self.assertRaises(AttributeError):  # immuable
            key._raw = bytes(32)
        # verify() sur objet parsé : même contrat False-sans-lever.
        self.assertFalse(key.verify(None, SIGNATURE))
        self.assertFalse(key.verify(MSG, None))
        self.assertFalse(key.verify("texte", SIGNATURE))


class XZeroSignTests(unittest.TestCase):
    """G3 : x=0/signe=1 refusé par le décodeur lui-même, avant retournement.

    Preuve par distinction : ``y=1, signe=0`` décode (canonique) mais est
    refusé au sous-groupe (identité) ; ``y=1, signe=1`` ne décode même
    pas. Dans consent.py actuel les deux décodent (contrôle mort après
    ``x = Q - x``) et seul le small-order rattrape.
    """

    def test_decode_point_x_zero(self):
        for y in (1, _P - 1):  # x=0 dans les deux cas
            point = _decode_point(enc_y_sign(y, 0))  # canonique, décode
            self.assertEqual(_encode_point(point), enc_y_sign(y, 0))
            with self.assertRaises(ValueError):
                _decode_point(enc_y_sign(y, 1))  # signe interdit si x=0
            with self.assertRaises(ValueError):  # identité / ordre 2
                _decode_subgroup_point(enc_y_sign(y, 0))

    def test_x_zero_sign_one_refused_as_a_and_r(self):
        key = Ed25519PublicKey.parse(PUBLIC)
        for y in (1, _P - 1):
            bad = enc_y_sign(y, 1)
            self.assertFalse(ed25519_validate_public_key(bad))
            self.assertFalse(ed25519_verify(bad, MSG, SIGNATURE))
            self.assertFalse(key.verify(MSG, bad + SIGNATURE[32:]))


class SmallAndMixedOrderTests(unittest.TestCase):
    """Ordres 1/2/4/8 et ordre mixte refusés comme A et comme R."""

    def test_torsion_representatives_have_exact_order(self):
        for order in (1, 2, 4, 8):
            enc = torsion_point(order)
            point = _decode_point(enc)  # canonique : décode sans erreur
            self.assertEqual(
                _encode_point(_scalarmult(point, order)), IDENTITY,
                f"ordre {order}")
            if order > 1:  # pas un ordre strictement inférieur
                self.assertNotEqual(
                    _encode_point(_scalarmult(point, order // 2)), IDENTITY,
                    f"ordre exact {order}")

    def test_small_order_refused_as_a_and_r(self):
        key = Ed25519PublicKey.parse(PUBLIC)
        for order in (1, 2, 4, 8):
            enc = torsion_point(order)
            with self.subTest(order=order):
                self.assertFalse(ed25519_validate_public_key(enc))
                self.assertIsNone(Ed25519PublicKey.parse(enc))
                self.assertFalse(ed25519_verify(enc, MSG, SIGNATURE))
                self.assertFalse(key.verify(MSG, enc + SIGNATURE[32:]))

    def test_identity_forgery_equation_holds_but_refused(self):
        # Sonde QA exacte : A=identité, R=identité, S=0 satisfait
        # l'équation cofactorless ([0]B = identité + [k]identité) ;
        # seul le refus sous-groupe la bloque.
        self.assertFalse(ed25519_verify(IDENTITY, MSG, IDENTITY + bytes(32)))

    def test_mixed_order_refused_as_a_and_r(self):
        # [8]P != identité pour l'ordre mixte : le test small-order de
        # consent.py le laisserait passer, [L]P le refuse.
        for order in (2, 4, 8):
            mixed = mixed_order_point(PUBLIC, order)
            point = _decode_point(mixed)
            self.assertNotEqual(
                _encode_point(_scalarmult(point, 8)), IDENTITY)
            self.assertFalse(ed25519_validate_public_key(mixed))
            self.assertFalse(ed25519_verify(mixed, MSG, SIGNATURE))
        key = Ed25519PublicKey.parse(PUBLIC)
        mixed_r = mixed_order_point(SIGNATURE[:32], 8)
        self.assertFalse(key.verify(MSG, mixed_r + SIGNATURE[32:]))


class CanonicalEncodingTests(unittest.TestCase):
    def test_noncanonical_y_refused(self):
        key = Ed25519PublicKey.parse(PUBLIC)
        for y in (_P, _P + 1, 2 ** 255 - 1):
            bad = enc_y_sign(y, 0)
            self.assertFalse(ed25519_validate_public_key(bad))
            self.assertFalse(key.verify(MSG, bad + SIGNATURE[32:]))

    def test_point_not_on_curve_refused(self):
        # Premier y déterministe sans racine x (prouvé par le décodeur).
        bad = None
        for y in range(2, 64):
            candidate = enc_y_sign(y, 0)
            try:
                _decode_point(candidate)
            except ValueError:
                bad = candidate
                break
        self.assertIsNotNone(bad)
        self.assertFalse(ed25519_validate_public_key(bad))

    def test_s_at_or_above_l_refused(self):
        key = Ed25519PublicKey.parse(PUBLIC)
        s = int.from_bytes(SIGNATURE[32:], "little")
        for bad_s in (_L, _L + 1, s + _L, 2 ** 255 - 1):
            forged = SIGNATURE[:32] + bad_s.to_bytes(32, "little")
            self.assertFalse(key.verify(MSG, forged), f"S={bad_s:#x}")


class SignerContractSimTests(unittest.TestCase):
    """G3 simulé hors core : sign/public_key lèvent sur seed invalide."""

    def test_invalid_seed_raises(self):
        for bad in (None, "a" * 32, 123, list(range(32)), object()):
            with self.assertRaises(TypeError):
                public_key_test_only(bad)
            with self.assertRaises(TypeError):
                sign_test_only(bad, MSG)
        for bad_len in (bytes(0), bytes(31), bytes(33)):
            with self.assertRaises(ValueError):
                public_key_test_only(bad_len)
            with self.assertRaises(ValueError):
                sign_test_only(bad_len, MSG)

    def test_invalid_message_raises_and_bytes_like_seed_ok(self):
        for bad in (None, "texte", 123, [1]):
            with self.assertRaises(TypeError):
                sign_test_only(TEST_SEED, bad)
        self.assertEqual(
            public_key_test_only(bytearray(TEST_SEED)), PUBLIC)
        self.assertEqual(
            sign_test_only(memoryview(TEST_SEED), bytearray(MSG)), SIGNATURE)


class DifferentialTests(unittest.TestCase):
    """Équivalence avec approval_verifier_v2, divergences nommées."""

    def test_matches_verifier_v2_except_memoryview_signature(self):
        from ...approval_verifier_v2 import ed25519_verify as v2_verify

        key = Ed25519PublicKey.parse(PUBLIC)
        cases = [
            (PUBLIC, MSG, SIGNATURE),
            (PUBLIC, b"autre", SIGNATURE),
            (IDENTITY, MSG, IDENTITY + bytes(32)),
            (torsion_point(8), MSG, SIGNATURE),
            (mixed_order_point(PUBLIC, 8), MSG, SIGNATURE),
            (enc_y_sign(1, 1), MSG, SIGNATURE),
            (PUBLIC, MSG, torsion_point(4) + SIGNATURE[32:]),
            (PUBLIC, MSG, SIGNATURE[:32] + _L.to_bytes(32, "little")),
            (None, MSG, SIGNATURE),
            (PUBLIC, None, SIGNATURE),
            (PUBLIC, MSG, None),
            ("texte", MSG, SIGNATURE),
        ]
        for pub, msg, sig in cases:
            self.assertEqual(
                ed25519_verify(pub, msg, sig), v2_verify(pub, msg, sig),
                f"cas {type(pub).__name__}/{type(msg).__name__}")
        self.assertTrue(key.verify(MSG, SIGNATURE))
        # Divergence assumée et documentée : le sim accepte memoryview
        # partout (consent l'acceptait pour clé/message) ; v2 le refuse.
        self.assertTrue(ed25519_verify(
            memoryview(PUBLIC), memoryview(MSG), memoryview(SIGNATURE)))
        self.assertFalse(v2_verify(
            memoryview(PUBLIC), memoryview(MSG), memoryview(SIGNATURE)))

    def test_consent_current_defects_still_present_tripwire(self):
        # Tripwire d'extraction : ces défauts produit (reproduits le
        # 2026-12-21) doivent disparaître quand A1.1 branchera le core ;
        # ce test échouera alors et signalera de retirer le sim.
        from ....engines.voice.consent import _decode_point as consent_decode
        from ....engines.voice.consent import _ed25519_verify as consent_v

        with self.assertRaises(TypeError):
            consent_v(None, MSG, SIGNATURE)
        # x=0/signe=1 décode chez consent (contrôle mort), pas ici.
        consent_decode(enc_y_sign(1, 1))
        with self.assertRaises(ValueError):
            _decode_point(enc_y_sign(1, 1))


if __name__ == "__main__":
    unittest.main()
