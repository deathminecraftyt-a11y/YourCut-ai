"""Tests unittest du golden 96 ``ai_tool_calls`` (dry-run).

Preuves : comptes 100/146/93/11 recomptés depuis les rapports en
lecture seule, empreintes corpus F8/G7, schéma F3+G3 complet,
contrôles nominatifs G3c, aucun JSON source modifié (empreinte des
fichiers sources identique avant/après génération), golden JSON
versionné égal à la génération.
"""
import hashlib
import json
import unittest
from pathlib import Path

from yourcut.catalogue.ai_tool_golden96 import (
    ALIAS_INCOMPLET_IDS, CALL_FIELDS, CANONICAL_RE, EXPECTED_HASH_1320,
    EXPECTED_HASH_96, GOLDEN_PATH, INTERPRETED_IDS, build_golden,
    read_corpus, validate_golden,
)
from yourcut.catalogue.ai_tool_golden96.golden import DEFAULT_REPORTS_DIR


def _source_fingerprint() -> str:
    digest = hashlib.sha256()
    for path in sorted(Path(DEFAULT_REPORTS_DIR).glob("agent-*.json")):
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


class TestGolden96(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = _source_fingerprint()
        cls.golden = build_golden()
        cls.entries = cls.golden["entries"]
        cls.by_id = {e["id"]: e for e in cls.entries}

    def test_comptes_100_146_93_11(self):
        counts = self.golden["counts"]
        self.assertEqual(counts["entries"], 100)
        self.assertEqual(counts["calls"], 146)
        self.assertEqual(counts["distinct_names"], 93)
        self.assertEqual(counts["alias_incomplet"], 11)
        self.assertEqual(counts["categories"],
                         {"composite": 30, "slash": 11, "parametre": 23,
                          "annotation": 34, "numerique": 2})
        self.assertEqual(counts["explicit_param_pairs"], 35)
        self.assertEqual(counts["interpreted_lines"], 13)

    def test_empreintes_corpus(self):
        self.assertEqual(self.golden["corpus_hash_96"], EXPECTED_HASH_96)
        self.assertEqual(self.golden["corpus_hash_1320"],
                         EXPECTED_HASH_1320)

    def test_raw_verbatim_et_selection_regex(self):
        rows = {i: (a, f) for i, a, f in read_corpus()}
        self.assertEqual(len(rows), 1320)
        for entry in self.entries:
            raw, source_file = rows[entry["id"]]
            self.assertEqual(entry["ai_tool_raw"], raw)
            self.assertEqual(entry["source_file"], source_file)
            self.assertIsNone(CANONICAL_RE.match(raw))

    def test_schema_complet_et_noms_canoniques(self):
        for entry in self.entries:
            self.assertEqual(entry["ai_tool"],
                             entry["ai_tool_calls"][0]["name"])
            self.assertEqual(entry["ai_tools"],
                             [c["name"] for c in entry["ai_tool_calls"]])
            for call in entry["ai_tool_calls"]:
                self.assertEqual(tuple(call), CALL_FIELDS)
                self.assertRegex(call["name"], CANONICAL_RE)
                self.assertTrue(
                    set(call["interpreted_params"]) <= set(call["params"]))
                self.assertTrue(
                    set(call["required_params"] + call["free_params"])
                    <= set(call["param_names"]))
                self.assertFalse(
                    set(call["required_params"]) & set(call["free_params"]))

    def test_controles_nominatifs_g3(self):
        self.assertEqual(
            self.by_id[444]["ai_tool_calls"][0]["residual"], "hue/sat")
        self.assertEqual(
            self.by_id[445]["ai_tool_calls"][0]["residual"], "luma")
        self.assertEqual(
            self.by_id[825]["ai_tool_calls"][0]["outputs"], ["vfr/cfr"])
        self.assertEqual(
            self.by_id[1077]["ai_tool_calls"][0]["required_params"],
            ["expires_at"])
        self.assertEqual(
            self.by_id[824]["ai_tool_calls"][1]["free_params"],
            ["width", "height"])
        # Qualificateurs vides partout ailleurs (G3b).
        for entry in self.entries:
            for call in entry["ai_tool_calls"]:
                if entry["id"] != 1077:
                    self.assertEqual(call["required_params"], [])
                if entry["id"] != 824:
                    self.assertEqual(call["free_params"], [])
        # kind imposé registre en note, absent de params (G3a).
        for row_id, kind in ((1319, "kind=plugin"),
                             (1320, "kind=template")):
            for call in self.by_id[row_id]["ai_tool_calls"]:
                self.assertNotIn("kind", call["params"])
                self.assertIn(f"imposé registre : {kind} (étape 2)",
                              call["note"])

    def test_interpretes_exactement_13_lignes(self):
        got = tuple(e["id"] for e in self.entries
                    if any(c["interpreted_params"]
                           for c in e["ai_tool_calls"]))
        self.assertEqual(got, INTERPRETED_IDS)

    def test_alias_incomplet_11_questions_typees(self):
        got = tuple(e["id"] for e in self.entries if e["alias_incomplet"])
        self.assertEqual(got, ALIAS_INCOMPLET_IDS)
        # G4 : 34 double blocage, 28 hypothèse marquée, 553 deux
        # discriminants.
        self.assertIn("et verbes hors liste",
                      self.by_id[34]["alias_incomplet"]["nature"])
        self.assertIn("hypothèse",
                      self.by_id[28]["alias_incomplet"]["question"])
        question_553 = self.by_id[553]["alias_incomplet"]["question"]
        self.assertIn("phase=?", question_553)
        self.assertIn("target_type=?", question_553)

    def test_valeurs_verbatim_non_inventees(self):
        self.assertEqual(
            self.by_id[855]["ai_tool_calls"][0]["params"],
            {"bitrate_mode": "vbr1Pass"})
        call_856 = self.by_id[856]["ai_tool_calls"][0]
        self.assertEqual(call_856["params"],
                         {"bitrate_mode": "crf|cqp"})
        self.assertEqual(call_856["param_names"], ["crf"])
        # Aucune valeur inventée pour les param_names (id 108).
        self.assertEqual(self.by_id[108]["ai_tool_calls"][0]["params"], {})

    def test_aucun_json_source_modifie(self):
        build_golden()
        self.assertEqual(_source_fingerprint(), self.before)

    def test_golden_json_versionne_egal_generation(self):
        on_disk = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
        self.assertEqual(on_disk, self.golden)
        self.assertEqual(validate_golden(on_disk), self.golden["counts"])

    def test_validation_rejette_un_ecart(self):
        broken = json.loads(json.dumps(self.golden))
        broken["entries"][0]["ai_tool_calls"][0]["residual"] = "x"
        broken["entries"] = broken["entries"][:-1]
        with self.assertRaises(ValueError):
            validate_golden(broken)


if __name__ == "__main__":
    unittest.main()
