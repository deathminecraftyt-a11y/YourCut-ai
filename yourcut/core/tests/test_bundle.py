"""Tests du bundle projet.yourcut / yourcut.json v1 (t13-a + t13-b).

Lancement depuis la racine du dépôt :
    python3 -m unittest yourcut.core.tests.test_bundle -v
"""
import copy
import hashlib
import json
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

from yourcut.core import bundle
from yourcut.core.bundle import (
    TICKS_PER_SECOND, BundleError, ConflictError, UnsupportedSchemaError,
    ValidationError, create_bundle, document_hash, find_orphans,
    frames_to_ticks, is_valid_id, load_bundle, new_id, new_project,
    register_document, save_bundle, seconds_to_ticks, ticks_to_seconds,
    validate_document, verify_documents,
)

HASH = "a" * 64


def full_document():
    """Exemple t13-a §4 : Shorts 1080×1920, 3 documents Craft, 1 asset,
    clip de 3 s, effet keyframé, captions FR mot à mot, voix Kokoro."""
    doc = new_project("Short démo", settings={
        "width": 1080, "height": 1920, "fps": {"num": 30, "den": 1},
        "language": "fr", "export_preset": "shorts-1080x1920-30"})
    doc["documents"] = [
        {"id": "doc_main", "engine": "filmcraft", "path": "documents/main.fcproj",
         "schema_version": 22, "sha256": HASH, "role": "montage"},
        {"id": "doc_titre", "engine": "effectcraft",
         "path": "documents/titre.ecproj", "schema_version": 3,
         "sha256": "b" * 64, "role": "titre"},
        {"id": "doc_mix", "engine": "soundcraft", "path": "documents/mix.scraft",
         "schema_version": 1, "sha256": "c" * 64, "role": "mixage"},
    ]
    doc["assets"] = [{
        "id": "asset_voix", "kind": "audio", "sha256": "d" * 64,
        "paths": ["media/voix.wav"],
        "probe": {"duration_ticks": 3 * TICKS_PER_SECOND, "audio_channels": 1},
        "rights": {"source": "kokoro-local", "license": "Apache-2.0",
                   "consent": True, "attribution": ""},
        "craft_refs": [{"document": "doc_mix", "item_id": 7,
                        "fingerprint": "e" * 64}],
    }]
    doc["timelines"] = [{
        "id": "tl_main", "document": "doc_main", "sequence_id": 1,
        "name": "Short", "clips": [{
            "id": "clip_01", "asset": "asset_voix", "track": "A1",
            "start_ticks": 0, "source_in_ticks": 0,
            "duration_ticks": 762_048_000_000,  # 3 s exactement
            "speed": {"num": 1, "den": 1}, "effects": ["fx_gain"],
        }],
    }]
    doc["effects"] = [{
        "id": "fx_gain", "engine": "soundcraft", "document": "doc_mix",
        "clip": "clip_01", "effect": "gain",
        "params": {"db": {"value": -3.0, "keyframes": [
            {"ticks": 0, "value": -12.0},
            {"ticks": TICKS_PER_SECOND, "value": -3.0}]},
            "param_futur_brut": {"quelque": "chose"}},
    }]
    doc["captions"] = [{
        "id": "cap_fr", "language": "fr", "document": "doc_main",
        "track_id": "C1", "cues": [{
            "id": "cue_01", "start_ticks": 0,
            "end_ticks": 2 * TICKS_PER_SECOND, "text": "Bonjour à tous",
            "words": [
                {"text": "Bonjour", "start_ticks": 0,
                 "end_ticks": TICKS_PER_SECOND // 2, "confidence": 0.98},
                {"text": "à", "start_ticks": TICKS_PER_SECOND // 2,
                 "end_ticks": TICKS_PER_SECOND, "confidence": 0.9},
                {"text": "tous", "start_ticks": TICKS_PER_SECOND,
                 "end_ticks": 2 * TICKS_PER_SECOND, "confidence": 0.97},
            ]}],
    }]
    doc["ai_generations"] = [{
        "id": "gen_voix", "kind": "tts", "provider": "kokoro-local",
        "model": "Kokoro-82M", "prompt_hash": "f" * 64, "seed": 42,
        "output_asset": "asset_voix", "approved_by": "Nlox",
        "created_at": "2026-12-21T01:36:00+01:00",
    }]
    return doc


class TestTicksEtIds(unittest.TestCase):
    def test_constante_craft(self):
        self.assertEqual(TICKS_PER_SECOND, 254_016_000_000)

    def test_conversions_exactes(self):
        self.assertEqual(seconds_to_ticks(3), 762_048_000_000)
        self.assertEqual(seconds_to_ticks("1.5"), TICKS_PER_SECOND * 3 // 2)
        self.assertEqual(seconds_to_ticks(Fraction(1, 30)),
                         TICKS_PER_SECOND // 30)
        self.assertEqual(frames_to_ticks(90, 30), 3 * TICKS_PER_SECOND)
        self.assertEqual(frames_to_ticks(30000 // 1001, 30000, 1001),
                         frames_to_ticks(29, 30000, 1001))
        self.assertEqual(ticks_to_seconds(762_048_000_000), Fraction(3))

    def test_float_et_bornes_refuses(self):
        with self.assertRaises(BundleError):
            seconds_to_ticks(1.5)  # jamais de secondes flottantes
        with self.assertRaises(BundleError):
            seconds_to_ticks(-1)
        with self.assertRaises(BundleError):
            ticks_to_seconds(bundle.MAX_TICKS + 1)
        with self.assertRaises(BundleError):
            frames_to_ticks(1, 0)

    def test_ids_ulid_opaques_uniques(self):
        ids = {new_id("clip") for _ in range(500)}
        self.assertEqual(len(ids), 500)
        for value in ids:
            self.assertTrue(is_valid_id(value, "clip"))
            self.assertEqual(len(value), len("clip_") + 26)
        self.assertTrue(is_valid_id("clip_01", "clip"))  # hérité accepté
        self.assertFalse(is_valid_id("clip_01", "asset"))
        self.assertFalse(is_valid_id("pas un id"))
        with self.assertRaises(BundleError):
            new_id("Clip!")


class TestValidation(unittest.TestCase):
    def assert_invalid(self, doc, fragment):
        with self.assertRaises(ValidationError) as ctx:
            validate_document(doc)
        self.assertIn(fragment, str(ctx.exception))

    def test_exemple_complet_valide(self):
        doc = full_document()
        validate_document(doc)  # ne lève pas
        self.assertEqual(find_orphans(doc), [])
        clip = doc["timelines"][0]["clips"][0]
        self.assertEqual(ticks_to_seconds(clip["duration_ticks"]), 3)

    def test_schema_plus_recent_refuse_proprement(self):
        doc = full_document()
        doc["schema_version"] = 99
        with self.assertRaises(UnsupportedSchemaError):
            validate_document(doc)

    def test_invariants(self):
        cases = []

        doc = full_document(); doc["format"] = "autre"
        cases.append((doc, "format"))
        doc = full_document(); doc["revision"] = 0
        cases.append((doc, "revision"))
        doc = full_document(); doc["parent_revision_hash"] = "sha256:xyz"
        cases.append((doc, "parent_revision_hash"))
        doc = full_document(); doc["settings"]["fps"] = {"num": 30, "den": 0}
        cases.append((doc, "settings.fps"))
        doc = full_document(); doc["documents"][0]["path"] = "../dehors.fcproj"
        cases.append((doc, "chemin relatif"))
        doc = full_document(); doc["documents"][2]["path"] = "documents/mix.scproj"
        cases.append((doc, ".scraft"))
        doc = full_document(); doc["assets"][0]["sha256"] = "pas-un-hash"
        cases.append((doc, "sha256"))
        doc = full_document(); doc["assets"][0]["kind"] = "executable"
        cases.append((doc, "kind"))
        doc = full_document()
        doc["timelines"][0]["clips"][0]["duration_ticks"] = 0
        cases.append((doc, "duration_ticks"))
        doc = full_document()
        doc["timelines"][0]["clips"][0]["start_ticks"] = 1.5
        cases.append((doc, "start_ticks"))
        doc = full_document()
        doc["timelines"][0]["clips"][0]["start_ticks"] = bundle.MAX_TICKS + 1
        cases.append((doc, "ticks"))
        doc = full_document(); doc["effects"][0]["params"]["db"]["keyframes"] = [
            {"ticks": 10, "value": 1}, {"ticks": 5, "value": 2}]
        cases.append((doc, "keyframes"))
        doc = full_document()
        doc["captions"][0]["cues"].append(
            {"id": "cue_02", "start_ticks": TICKS_PER_SECOND,
             "end_ticks": 3 * TICKS_PER_SECOND, "text": "chevauche"})
        cases.append((doc, "non chevauchantes"))
        doc = full_document()
        doc["captions"][0]["cues"][0]["end_ticks"] = 0
        cases.append((doc, "start_ticks < end_ticks"))
        doc = full_document()
        doc["captions"][0]["cues"][0]["words"][0]["confidence"] = 2
        cases.append((doc, "confidence"))
        doc = full_document()
        doc["ai_generations"][0]["api_key"] = "sk-interdit"
        cases.append((doc, "secret interdit"))
        doc = full_document(); doc["extensions"] = {"sansnamespace": {}}
        cases.append((doc, "namespacée"))
        doc = full_document(); doc["assets"][0]["id"] = "doc_main"
        cases.append((doc, "asset_"))
        for doc, fragment in cases:
            with self.subTest(fragment=fragment):
                self.assert_invalid(doc, fragment)

    def test_ids_dupliques_toutes_sections(self):
        doc = full_document()
        doc["effects"][0]["id"] = "clip_01"
        doc["timelines"][0]["clips"][0]["effects"] = ["clip_01"]
        self.assert_invalid(doc, "fx_")

    def test_orphelins_rapport_pas_refus_sec(self):
        doc = full_document()
        doc["timelines"][0]["clips"][0]["asset"] = "asset_disparu"
        self.assertTrue(any("asset_disparu" in o for o in find_orphans(doc)))
        with self.assertRaises(ValidationError):
            validate_document(doc)
        validate_document(doc, allow_orphans=True)  # mode dégradé t13-b §11

    def test_champs_inconnus_toleres(self):
        doc = full_document()
        doc["champ_futur"] = {"nouveau": [1, 2, 3]}
        doc["settings"]["champ_futur"] = True
        doc["extensions"] = {"quantum.style": {"translucidite": 0.8}}
        validate_document(doc)


class TestBundleDisque(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "mon-projet.yourcut"

    def tearDown(self):
        self.tmp.cleanup()

    def test_creation_structure_et_relecture(self):
        doc = create_bundle(self.root, "Démo")
        for dirname in ("documents", "media", "history", "previews"):
            self.assertTrue((self.root / dirname).is_dir())
        self.assertTrue((self.root / "history" / "journal.jsonl").is_file())
        self.assertEqual(doc["revision"], 1)
        self.assertEqual(doc["parent_revision_hash"], bundle.ZERO_HASH)
        self.assertEqual(load_bundle(self.root), doc)
        with self.assertRaises(BundleError):
            create_bundle(self.root, "Écrasement refusé")

    def test_chaine_revision_hash_parent(self):
        doc = create_bundle(self.root, "Démo")
        hash_v1 = document_hash(doc)
        doc["name"] = "Démo renommée"
        saved = save_bundle(self.root, doc, expected_hash=hash_v1)
        self.assertEqual(saved["revision"], 2)
        self.assertEqual(saved["parent_revision_hash"], hash_v1)
        self.assertEqual(load_bundle(self.root), saved)
        # hash canonique : insensible à l'ordre des clés, sensible au contenu
        reordered = dict(reversed(list(saved.items())))
        self.assertEqual(document_hash(reordered), document_hash(saved))
        self.assertNotEqual(document_hash(saved), hash_v1)

    def test_conflit_ecrivain_perime(self):
        create_bundle(self.root, "Démo")
        humain, ia = load_bundle(self.root), load_bundle(self.root)
        humain["name"] = "Modif humain"
        save_bundle(self.root, humain)
        ia["name"] = "Modif IA sur base périmée"
        with self.assertRaises(ConflictError):
            save_bundle(self.root, ia)
        self.assertEqual(load_bundle(self.root)["name"], "Modif humain")
        with self.assertRaises(ConflictError):
            save_bundle(self.root, load_bundle(self.root),
                        expected_hash=bundle.ZERO_HASH)

    def test_autre_projet_refuse(self):
        create_bundle(self.root, "Démo")
        intrus = new_project("Autre projet")
        with self.assertRaises(ConflictError):
            save_bundle(self.root, intrus)

    def test_champs_inconnus_preserves_aller_retour(self):
        doc = create_bundle(self.root, "Démo")
        doc["champ_futur"] = {"x": [1, {"y": "zé"}]}
        doc["extensions"] = {"quantum.style": {"fond": "bleu-royal"}}
        save_bundle(self.root, doc)
        relu = load_bundle(self.root)
        self.assertEqual(relu["champ_futur"], {"x": [1, {"y": "zé"}]})
        self.assertEqual(relu["extensions"]["quantum.style"]["fond"],
                         "bleu-royal")

    def test_ecriture_atomique_echec_sans_degats(self):
        doc = create_bundle(self.root, "Démo")
        avant = (self.root / "yourcut.json").read_bytes()
        doc["name"] = "Ne doit pas passer"
        with mock.patch("yourcut.core.bundle.os.replace",
                        side_effect=OSError("crash simulé")):
            with self.assertRaises(OSError):
                save_bundle(self.root, doc)
        self.assertEqual((self.root / "yourcut.json").read_bytes(), avant)
        restes = [p.name for p in self.root.iterdir()
                  if p.name.endswith(".tmp")]
        self.assertEqual(restes, [])

    def test_documents_craft_intacts_et_verifies(self):
        doc = create_bundle(self.root, "Démo")
        contenus = {
            "documents/main.fcproj": b'{"format":"filmcraft","project":{}}',
            "documents/titre.ecproj": b'{"format":"effectcraft"}',
            "documents/mix.scraft": b'{"format":"soundcraft"}',
        }
        for rel, data in contenus.items():
            (self.root / rel).write_bytes(data)
        for engine, rel, role in (
                ("filmcraft", "documents/main.fcproj", "montage"),
                ("effectcraft", "documents/titre.ecproj", "titre"),
                ("soundcraft", "documents/mix.scraft", "mixage")):
            doc = register_document(self.root, doc, engine=engine,
                                    path=rel, role=role, schema_version=1)
        saved = save_bundle(self.root, doc)
        # le maître référence, ne touche jamais aux documents Craft
        for rel, data in contenus.items():
            self.assertEqual((self.root / rel).read_bytes(), data)
        rapport = verify_documents(self.root, saved)
        self.assertEqual([r["status"] for r in rapport], ["ok"] * 3)
        for entry in saved["documents"]:
            self.assertEqual(
                entry["sha256"],
                hashlib.sha256(contenus[entry["path"]]).hexdigest())
        # modification hors YourCut détectée, pas réassignée en silence
        (self.root / "documents/main.fcproj").write_bytes(
            "modifié dehors".encode("utf-8"))
        rapport = verify_documents(self.root, saved)
        self.assertEqual(rapport[0]["status"], "hash_mismatch")
        (self.root / "documents/titre.ecproj").unlink()
        rapport = verify_documents(self.root, saved)
        self.assertEqual(rapport[1]["status"], "missing")

    def test_register_refus(self):
        doc = create_bundle(self.root, "Démo")
        (self.root / "documents" / "main.fcproj").write_bytes(b"{}")
        with self.assertRaises(BundleError):  # sortie du bundle
            register_document(self.root, doc, engine="filmcraft",
                              path="../main.fcproj", role="x")
        with self.assertRaises(BundleError):  # extension incohérente
            register_document(self.root, doc, engine="soundcraft",
                              path="documents/main.fcproj", role="x")
        with self.assertRaises(BundleError):  # absent
            register_document(self.root, doc, engine="filmcraft",
                              path="documents/absent.fcproj", role="x")
        doc = register_document(self.root, doc, engine="filmcraft",
                                path="documents/main.fcproj", role="montage")
        with self.assertRaises(BundleError):  # doublon de chemin
            register_document(self.root, doc, engine="filmcraft",
                              path="documents/main.fcproj", role="bis")
        # lien symbolique vers l'extérieur
        dehors = Path(self.tmp.name) / "dehors.fcproj"
        dehors.write_bytes(b"{}")
        lien = self.root / "documents" / "lien.fcproj"
        try:
            lien.symlink_to(dehors)
        except OSError:
            self.skipTest("liens symboliques non supportés ici")
        with self.assertRaises(BundleError):
            register_document(self.root, doc, engine="filmcraft",
                              path="documents/lien.fcproj", role="x")

    def test_exemple_complet_sur_disque(self):
        doc = full_document()
        self.root.mkdir(parents=True)
        saved = save_bundle(self.root, doc)
        relu = load_bundle(self.root)
        self.assertEqual(relu, saved)
        brut = json.loads((self.root / "yourcut.json").read_text("utf-8"))
        self.assertEqual(brut["timelines"][0]["clips"][0]["duration_ticks"],
                         762_048_000_000)

    def test_json_corrompu_message_clair(self):
        self.root.mkdir(parents=True)
        (self.root / "yourcut.json").write_text("{pas du json", "utf-8")
        with self.assertRaises(BundleError):
            load_bundle(self.root)
        doc = copy.deepcopy(full_document())
        doc["schema_version"] = 2
        (self.root / "yourcut.json").write_text(json.dumps(doc), "utf-8")
        with self.assertRaises(UnsupportedSchemaError):
            load_bundle(self.root)


if __name__ == "__main__":
    unittest.main()
