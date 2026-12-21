"""Tests du prototype manifeste notices bundle.

Fixtures = hashes/tailles réels cités dans
``docs/catalogue/attribution-craft-libs.md`` et
``docs/catalogue/plan-licence-suite.md`` §1 (voir ``fixtures.py``).
Aucun contenu de notice n'est lu ni copié par ces tests.

    python3 -m unittest yourcut.catalogue.notices_bundle.test_notices_bundle
"""

import hashlib
import unittest

from .fixtures import ATTRIBUTION_ENTRIES, CRAFT_LIBS_ENTRIES, REVISIONS
from .manifest import (
    DuplicateEntryError, HashMismatchError, InconsistentContentError,
    InconsistentRevisionError, InvalidEntryError, NoticeEntry,
    NoticesBundleError, ObservedContent, SizeMismatchError,
    build_manifest, entries_from_dicts, render_markdown,
    verify_content, verify_observed,
)


def _entry(app="filmcraft", document="ATTRIBUTION.md", sha256=None,
           size_bytes=54345, revision=None):
    return NoticeEntry(
        app=app, revision=revision or REVISIONS["filmcraft"],
        document=document,
        sha256=sha256 or (
            "07f8e3bf19f68eafdc0f993776ff22354ad7122a8fc80c720dc601681f2d"
            "cd33"),
        size_bytes=size_bytes)


class DedupReelleTest(unittest.TestCase):
    def test_attribution_3_entrees_2_contenus(self):
        manifest = build_manifest(ATTRIBUTION_ENTRIES)
        self.assertEqual(len(manifest.entries), 3)
        self.assertEqual(len(manifest.blobs), 2)
        self.assertEqual(manifest.bytes_naive, 161965)
        self.assertEqual(manifest.bytes_deduped, 108155)
        self.assertEqual(manifest.bytes_saved, 53810)

    def test_effectcraft_soundcraft_meme_blob(self):
        manifest = build_manifest(ATTRIBUTION_ENTRIES)
        shared = manifest.blob_for("effectcraft", "ATTRIBUTION.md")
        self.assertIs(shared,
                      manifest.blob_for("soundcraft", "ATTRIBUTION.md"))
        self.assertEqual(
            [e.app for e in shared.references],
            ["effectcraft", "soundcraft"])
        self.assertEqual(
            shared.sha256,
            "4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36"
            "f09c20e")
        film = manifest.blob_for("filmcraft", "ATTRIBUTION.md")
        self.assertEqual([e.app for e in film.references], ["filmcraft"])
        self.assertEqual(film.size_bytes, 54345)

    def test_noms_proposes_par_hash(self):
        manifest = build_manifest(ATTRIBUTION_ENTRIES)
        self.assertEqual(
            sorted(b.proposed_filename for b in manifest.blobs),
            ["craft-libs-ATTRIBUTION-07f8e3bf19f6.md",
             "craft-libs-ATTRIBUTION-4165837a07d4.md"])

    def test_bundle_complet_12_entrees_5_contenus(self):
        manifest = build_manifest(CRAFT_LIBS_ENTRIES)
        self.assertEqual(len(manifest.entries), 12)
        # ATTRIBUTION x2 + NOTICE + LICENSE-MIT + LICENSE-APACHE.
        self.assertEqual(len(manifest.blobs), 5)
        self.assertEqual(manifest.bytes_naive, 336172)
        self.assertEqual(manifest.bytes_deduped, 166224)
        self.assertEqual(manifest.bytes_saved, 169948)
        notice = manifest.blob_for("filmcraft", "NOTICE")
        self.assertEqual(len(notice.references), 3)
        self.assertEqual(notice.proposed_filename,
                         "craft-libs-NOTICE-03c6852f95c1")

    def test_ordre_deterministe(self):
        forward = build_manifest(CRAFT_LIBS_ENTRIES)
        backward = build_manifest(tuple(reversed(CRAFT_LIBS_ENTRIES)))
        self.assertEqual(forward.to_dict(), backward.to_dict())

    def test_roundtrip_dict(self):
        manifest = build_manifest(CRAFT_LIBS_ENTRIES)
        rows = manifest.to_dict()["entries"]
        self.assertEqual(build_manifest(entries_from_dicts(rows)).to_dict(),
                         manifest.to_dict())
        with self.assertRaises(InvalidEntryError):
            entries_from_dicts([dict(rows[0], chemin="/etc/passwd")])
        incomplete = dict(rows[0])
        del incomplete["sha256"]
        with self.assertRaises(InvalidEntryError):
            entries_from_dicts([incomplete])

    def test_markdown_correspondance(self):
        text = render_markdown(build_manifest(ATTRIBUTION_ENTRIES))
        self.assertIn("| effectcraft | `a754ce6` | ATTRIBUTION.md "
                      "| 53810 | `4165837a07d4…` "
                      "| `craft-libs-ATTRIBUTION-4165837a07d4.md` |",
                      text)
        self.assertIn("3 entrées, 2 contenus distincts, 108155 o "
                      "dédupliqués", text)


class RefusTest(unittest.TestCase):
    def test_doublon_identique_refuse(self):
        with self.assertRaises(DuplicateEntryError):
            build_manifest(ATTRIBUTION_ENTRIES + ATTRIBUTION_ENTRIES[:1])

    def test_doublon_autre_revision_refuse(self):
        # Même (app, document), révision/hash de l'autre contenu :
        # ce n'est pas une dédup, c'est un doublon contradictoire.
        impostor = _entry(
            revision=REVISIONS["effectcraft"],
            sha256=("4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e"
                    "763bd36f09c20e"),
            size_bytes=53810)
        with self.assertRaises(DuplicateEntryError):
            build_manifest(ATTRIBUTION_ENTRIES + (impostor,))

    def test_app_deux_revisions_refuse(self):
        notice_wrong_rev = NoticeEntry(
            app="filmcraft", revision=REVISIONS["soundcraft"],
            document="NOTICE",
            sha256=("03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676"
                    "efc950876258f54"),
            size_bytes=46793)
        with self.assertRaises(InconsistentRevisionError):
            build_manifest(ATTRIBUTION_ENTRIES + (notice_wrong_rev,))

    def test_meme_hash_tailles_differentes_refuse(self):
        other = _entry(app="effectcraft", size_bytes=54344)
        with self.assertRaises(InconsistentContentError):
            build_manifest((_entry(), other))

    def test_manifeste_vide_refuse(self):
        with self.assertRaises(InvalidEntryError):
            build_manifest(())

    def test_formats_invalides_refuses(self):
        bad = [
            dict(revision="52b9746"),                      # révision courte
            dict(revision=REVISIONS["filmcraft"].upper()),
            dict(sha256="07F8E3BF" + "0" * 56),            # hash majuscule
            dict(sha256="07f8e3bf"),                       # hash court
            dict(size_bytes=0),
            dict(size_bytes=True),
            dict(size_bytes="54345"),
            dict(document="../ATTRIBUTION.md"),            # chemin
            dict(document="craft/ATTRIBUTION.md"),
            dict(app="FilmCraft"),
        ]
        for kwargs in bad:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(InvalidEntryError):
                    _entry(**kwargs)


class VerificationTest(unittest.TestCase):
    def test_verify_content_ok_synthetique(self):
        content = b"notice synthetique de test\n"
        entry = _entry(sha256=hashlib.sha256(content).hexdigest(),
                       size_bytes=len(content))
        verify_content(entry, content)  # ne lève pas

    def test_hash_mismatch_meme_taille_refuse(self):
        # Taille réelle filmcraft, contenu différent : hash mismatch.
        film = next(e for e in ATTRIBUTION_ENTRIES
                    if e.app == "filmcraft")
        with self.assertRaises(HashMismatchError):
            verify_content(film, b"x" * film.size_bytes)

    def test_taille_mismatch_refuse(self):
        film = next(e for e in ATTRIBUTION_ENTRIES
                    if e.app == "filmcraft")
        with self.assertRaises(SizeMismatchError):
            verify_content(film, b"x" * (film.size_bytes - 1))

    def _observed(self, entries):
        return {e.key: ObservedContent(e.sha256, e.size_bytes)
                for e in entries}

    def test_verify_observed_ok(self):
        manifest = verify_observed(
            CRAFT_LIBS_ENTRIES, self._observed(CRAFT_LIBS_ENTRIES))
        self.assertEqual(len(manifest.blobs), 5)

    def test_verify_observed_hash_echange_refuse(self):
        # Le piège réel : servir le contenu effectcraft à filmcraft.
        observed = self._observed(ATTRIBUTION_ENTRIES)
        effect = observed[("effectcraft", "ATTRIBUTION.md")]
        observed[("filmcraft", "ATTRIBUTION.md")] = ObservedContent(
            effect.sha256, 54345)  # taille filmcraft, hash effectcraft
        with self.assertRaises(HashMismatchError):
            verify_observed(ATTRIBUTION_ENTRIES, observed)

    def test_verify_observed_taille_refuse(self):
        observed = self._observed(ATTRIBUTION_ENTRIES)
        film = observed[("filmcraft", "ATTRIBUTION.md")]
        observed[("filmcraft", "ATTRIBUTION.md")] = ObservedContent(
            film.sha256, film.size_bytes + 535)
        with self.assertRaises(SizeMismatchError):
            verify_observed(ATTRIBUTION_ENTRIES, observed)

    def test_verify_observed_manquant_et_surnumeraire_refuses(self):
        observed = self._observed(ATTRIBUTION_ENTRIES)
        del observed[("soundcraft", "ATTRIBUTION.md")]
        with self.assertRaises(NoticesBundleError):
            verify_observed(ATTRIBUTION_ENTRIES, observed)
        observed = self._observed(ATTRIBUTION_ENTRIES)
        observed[("filmcraft", "LICENSE-MIT")] = ObservedContent(
            "2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9a"
            "da86d26", 1102)
        with self.assertRaises(NoticesBundleError):
            verify_observed(ATTRIBUTION_ENTRIES, observed)


if __name__ == "__main__":
    unittest.main()
