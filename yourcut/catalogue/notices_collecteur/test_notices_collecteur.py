"""Tests du prototype collecteur notices — fixtures injectées seulement.

Aucun fichier réel n'est lu ni copié par ces tests : locks synthétiques
au format réel, mesures = métadonnées citées des fixtures
``notices_bundle``. La mesure réelle lecture seule (locks + cache) est
un contrôle séparé, rapporté dans
``docs/catalogue/notices-collecteur-prototype.md``.

    python3 -m unittest yourcut.catalogue.notices_collecteur.test_notices_collecteur
"""

import hashlib
import unittest

from yourcut.catalogue.notices_bundle.fixtures import (
    CRAFT_LIBS_ENTRIES,
    REVISIONS,
)
from yourcut.catalogue.notices_bundle.manifest import (
    HashMismatchError,
    ObservedContent,
)

from .collecteur import (
    DEFAULT_DOCUMENTS,
    DEFAULT_REPO_URL,
    AmbiguousCheckoutError,
    AmbiguousRevisionError,
    CheckoutNotFoundError,
    CollecteurError,
    LockParseError,
    MeasureError,
    RevisionDriftError,
    collect_and_verify,
    collect_entries,
    document_path,
    measure_content,
    parse_app_revisions,
    parse_cargo_lock,
    resolve_checkout,
)
from .fixtures import CHECKOUT_LISTING, LOCK_TEXTS, MEASURES, OCCURRENCES, lock_text

OTHER_REVISION = "f" * 40


def _lock_with_source(source):
    return ('[[package]]\nname = "craft-x"\nversion = "0.1.0"\n'
            f'source = "{source}"\n')


class ParseCargoLockTest(unittest.TestCase):
    def test_revisions_reelles_par_app(self):
        parsed = dict(parse_app_revisions(LOCK_TEXTS))
        self.assertEqual(
            {app: p.revision for app, p in parsed.items()}, REVISIONS)
        self.assertEqual(
            {app: p.occurrences for app, p in parsed.items()}, OCCURRENCES)

    def test_autres_sources_ignorees(self):
        # registre + autre dépôt git storytold présents dans la fixture
        pinned = parse_cargo_lock(LOCK_TEXTS["filmcraft"])
        self.assertEqual(pinned.revision, REVISIONS["filmcraft"])
        self.assertEqual(pinned.short, "52b9746")

    def test_source_absente_refusee(self):
        with self.assertRaises(LockParseError):
            parse_cargo_lock('[[package]]\nname = "serde"\n'
                             'source = "registry+https://example.invalid"')

    def test_lock_vide_ou_non_texte_refuse(self):
        for bad in ("", "  \n", None, b"bytes"):
            with self.assertRaises(LockParseError):
                parse_cargo_lock(bad)

    def test_deux_revisions_refusees(self):
        text = LOCK_TEXTS["filmcraft"] + "\n" + _lock_with_source(
            f"git+{DEFAULT_REPO_URL}?rev={OTHER_REVISION}#{OTHER_REVISION}")
        with self.assertRaises(AmbiguousRevisionError):
            parse_cargo_lock(text)

    def test_revision_courte_refusee(self):
        short = REVISIONS["filmcraft"][:7]
        with self.assertRaises(LockParseError):
            parse_cargo_lock(_lock_with_source(
                f"git+{DEFAULT_REPO_URL}?rev={short}#{short}"))

    def test_branch_au_lieu_de_rev_refuse(self):
        with self.assertRaises(LockParseError):
            parse_cargo_lock(_lock_with_source(
                f"git+{DEFAULT_REPO_URL}?branch=main#{REVISIONS['filmcraft']}"))

    def test_fragment_different_du_rev_refuse(self):
        with self.assertRaises(LockParseError):
            parse_cargo_lock(_lock_with_source(
                f"git+{DEFAULT_REPO_URL}?rev={REVISIONS['filmcraft']}"
                f"#{OTHER_REVISION}"))

    def test_sans_fragment_refuse(self):
        with self.assertRaises(LockParseError):
            parse_cargo_lock(_lock_with_source(
                f"git+{DEFAULT_REPO_URL}?rev={REVISIONS['filmcraft']}"))

    def test_app_invalide_ou_mapping_vide_refuses(self):
        with self.assertRaises(LockParseError):
            parse_app_revisions({})
        with self.assertRaises(LockParseError):
            parse_app_revisions({"FilmCraft": LOCK_TEXTS["filmcraft"]})

    def test_erreur_prefixee_par_app(self):
        with self.assertRaises(LockParseError) as ctx:
            parse_app_revisions({"filmcraft": "rien"})
        self.assertIn("filmcraft:", str(ctx.exception))


class ResolveCheckoutTest(unittest.TestCase):
    def test_resolution_reelle(self):
        self.assertEqual(
            resolve_checkout(REVISIONS["filmcraft"], CHECKOUT_LISTING),
            "craft-libs-d830b991a08c6c3d/52b9746")
        self.assertEqual(
            resolve_checkout(REVISIONS["soundcraft"], CHECKOUT_LISTING),
            "craft-libs-d830b991a08c6c3d/abe14c9")

    def test_checkout_absent_refuse(self):
        with self.assertRaises(CheckoutNotFoundError):
            resolve_checkout(OTHER_REVISION, CHECKOUT_LISTING)

    def test_checkout_ambigu_refuse(self):
        listing = CHECKOUT_LISTING + ("craft-libs-0123abcd/52b9746",)
        with self.assertRaises(AmbiguousCheckoutError):
            resolve_checkout(REVISIONS["filmcraft"], listing)

    def test_chemins_dangereux_refuses(self):
        for bad in ("/craft-libs-d830b991a08c6c3d/52b9746",
                    "../craft-libs-d830b991a08c6c3d/52b9746"):
            with self.assertRaises(CollecteurError):
                resolve_checkout(REVISIONS["filmcraft"], (bad,))

    def test_document_path(self):
        self.assertEqual(
            document_path("craft-libs-d830b991a08c6c3d/52b9746",
                          "ATTRIBUTION.md"),
            "craft-libs-d830b991a08c6c3d/52b9746/ATTRIBUTION.md")
        for bad in ("../ATTRIBUTION.md", "licenses/MIT", ""):
            with self.assertRaises(CollecteurError):
                document_path("craft-libs-x/52b9746", bad)


class CollectTest(unittest.TestCase):
    def test_collecte_complete_conforme_aux_fixtures(self):
        collection = collect_and_verify(LOCK_TEXTS, MEASURES,
                                        CRAFT_LIBS_ENTRIES)
        self.assertEqual(collection.entries,
                         tuple(sorted(CRAFT_LIBS_ENTRIES,
                                      key=lambda e: (e.app, e.document))))
        totals = collection.to_dict()["manifest"]["totals"]
        self.assertEqual(totals, {
            "entries": 12, "blobs": 5, "bytes_naive": 336172,
            "bytes_deduped": 166224, "bytes_saved": 169948})
        self.assertEqual(collection.revision_of("effectcraft"),
                         REVISIONS["effectcraft"])

    def test_mesures_en_tuples_acceptes(self):
        measures = {key: (m.sha256, m.size_bytes)
                    for key, m in MEASURES.items()}
        collection = collect_entries(LOCK_TEXTS, measures)
        self.assertEqual(len(collection.entries), 12)

    def test_sous_ensemble_documents(self):
        measures = {k: v for k, v in MEASURES.items()
                    if k[1] == "ATTRIBUTION.md"}
        collection = collect_entries(LOCK_TEXTS, measures,
                                     documents=("ATTRIBUTION.md",))
        self.assertEqual(len(collection.manifest.blobs), 2)
        self.assertEqual(collection.manifest.bytes_saved, 53810)

    def test_mesure_manquante_refusee(self):
        measures = dict(MEASURES)
        del measures[("filmcraft", "NOTICE")]
        with self.assertRaises(MeasureError):
            collect_entries(LOCK_TEXTS, measures)

    def test_mesure_surnumeraire_refusee(self):
        measures = dict(MEASURES)
        measures[("filmcraft", "CHANGELOG.md")] = ObservedContent(
            sha256="a" * 64, size_bytes=10)
        with self.assertRaises(MeasureError):
            collect_entries(LOCK_TEXTS, measures)

    def test_documents_invalides_refuses(self):
        for documents in ((), ("NOTICE", "NOTICE"), ("../NOTICE",)):
            with self.assertRaises(MeasureError):
                collect_entries(LOCK_TEXTS, MEASURES, documents=documents)

    def test_derive_de_revision_refusee(self):
        # Bump du lock filmcraft sans mise à jour des fixtures déclarées.
        locks = dict(LOCK_TEXTS)
        locks["filmcraft"] = lock_text("filmcraft",
                                       revision=OTHER_REVISION)
        with self.assertRaises(RevisionDriftError):
            collect_and_verify(locks, MEASURES, CRAFT_LIBS_ENTRIES)

    def test_hash_echange_entre_apps_refuse(self):
        # Le piège réel : servir l'ATTRIBUTION effectcraft à filmcraft.
        measures = dict(MEASURES)
        measures[("filmcraft", "ATTRIBUTION.md")] = \
            MEASURES[("effectcraft", "ATTRIBUTION.md")]
        # taille différente d'abord (54345 vs 53810) : refus quel qu'il soit
        with self.assertRaises(Exception) as ctx:
            collect_and_verify(LOCK_TEXTS, measures, CRAFT_LIBS_ENTRIES)
        self.assertIn("filmcraft/ATTRIBUTION.md", str(ctx.exception))

    def test_hash_divergent_meme_taille_refuse(self):
        measures = dict(MEASURES)
        declared = MEASURES[("filmcraft", "LICENSE-MIT")]
        measures[("filmcraft", "LICENSE-MIT")] = ObservedContent(
            sha256="b" * 64, size_bytes=declared.size_bytes)
        with self.assertRaises(HashMismatchError):
            collect_and_verify(LOCK_TEXTS, measures, CRAFT_LIBS_ENTRIES)

    def test_documents_par_defaut(self):
        self.assertEqual(DEFAULT_DOCUMENTS, (
            "ATTRIBUTION.md", "LICENSE-APACHE", "LICENSE-MIT", "NOTICE"))


class MeasureContentTest(unittest.TestCase):
    def test_mesure_octets_injectes(self):
        data = b"notice synthetique\n"
        measure = measure_content(data)
        self.assertEqual(measure.sha256,
                         hashlib.sha256(data).hexdigest())
        self.assertEqual(measure.size_bytes, len(data))

    def test_contenu_invalide_refuse(self):
        for bad in (b"", "texte", None):
            with self.assertRaises(MeasureError):
                measure_content(bad)


if __name__ == "__main__":
    unittest.main()
