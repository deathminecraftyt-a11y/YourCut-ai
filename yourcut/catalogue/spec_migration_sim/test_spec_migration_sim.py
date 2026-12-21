"""Tests du simulateur dry-run migration spec v1.

Fixtures synthétiques + arbres temporaires pour les refus ; un test
sur le dépôt réel (149 spec + reconstruction 045, lecture seule)
verrouille les compteurs mesurés le 2026-12-21 — à retirer/adapter
le jour où la migration réelle créera ``agent_045/spec.json``
(le simulateur refusera alors, c'est voulu).
"""

import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from .simulator import (
    AGENT_045_SPEC,
    ROOT_FIELDS,
    SimulationRefused,
    diff_stats,
    global_fingerprint,
    main,
    run_dry_run,
    serialize_spec,
    sha256_hex,
    simulate_snapshot,
    virtual_apply_and_rollback,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


def slice_45():
    return {
        "agent": 45, "skill": "video-sound-design",
        "skill2": "critic-loop",
        "features": [
            {"id": 388, "domain": "8. Titres", "name": "Génériques."},
            {"id": 389, "domain": "8. Titres", "name": "Crédits."},
        ],
    }


def report_45():
    return [
        {"id": 388, "domain": "8. Titres", "name": "Génériques.",
         "status": "codee_non_prouvee",
         "ai_tool": "yourcut.text.add_credits_roll"},
        {"id": 389, "domain": "8. Titres", "name": "Crédits.",
         "status": "a_creer", "ai_tool": "yourcut.text.add_credits"},
    ]


def spec_bytes(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


def synthetic_snapshot():
    return {
        "yourcut/catalogue/agent_001/spec.json": spec_bytes({
            "agent": 1, "skill": "critic-loop", "note": "Bonjour",
            "tools": [{"name": "yourcut.a", "params": {"x": 1}}],
            "zone": "test",
        }),
        "yourcut/catalogue/agent_002/spec.json": spec_bytes({
            "agent": 2, "skills": ["critic-loop"],
            "features": [10, {"id": 11, "ai_tool": "yourcut.b"}],
        }),
    }


def write_tree(root: Path, snapshot, slices=None, report=None):
    for rel, data in snapshot.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    slices_path = root / "docs/catalogue/slices-150.json"
    slices_path.parent.mkdir(parents=True, exist_ok=True)
    slices_path.write_bytes(spec_bytes(
        slices if slices is not None else [slice_45()]))
    report_path = root / "docs/catalogue/agents/agent-45.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_bytes(spec_bytes(
        report if report is not None else report_45()))


class TestPrimitives(unittest.TestCase):
    def test_serialize_plan_2_3(self):
        data = serialize_spec({"agent": 1, "domain": "Titres é"})
        self.assertTrue(data.endswith(b"\n"))
        self.assertIn("Titres é".encode("utf-8"), data)  # pas d'escape ASCII
        self.assertIn(b'\n  "agent": 1,', data)  # indent 2
        self.assertEqual(json.loads(data), {"agent": 1, "domain": "Titres é"})

    def test_fingerprint_definition_qa(self):
        hashes = {"b/spec.json": "bb", "a/spec.json": "aa"}
        expected = hashlib.sha256(
            b"aa  a/spec.json\nbb  b/spec.json\n").hexdigest()
        self.assertEqual(global_fingerprint(hashes), expected)
        # Ordre d'insertion indifférent, contenu significatif.
        self.assertEqual(
            global_fingerprint(dict(reversed(list(hashes.items())))),
            expected)
        self.assertNotEqual(
            global_fingerprint({"a/spec.json": "aa"}), expected)

    def test_diff_stats_exact(self):
        normalized = {f: None for f in ROOT_FIELDS}
        normalized.update({"agent": 1, "notes": ["Bonjour"],
                           "extra": {"zone": "test"}})
        diff = diff_stats(
            {"agent": 1, "note": "Bonjour", "zone": "test"}, normalized)
        self.assertEqual(diff["root_fields"]["agent"], "unchanged")
        self.assertEqual(diff["root_fields"]["notes"], "added")
        self.assertEqual(diff["root_fields"]["extra"], "added")
        self.assertEqual(diff["keys_removed"], ["note", "zone"])
        self.assertIn("schema_version", diff["keys_added"])
        self.assertTrue(diff["semantic_changed"])
        # Égalité stricte : 1 != True.
        strict = diff_stats({"agent": True}, {"agent": 1})
        self.assertEqual(strict["root_fields"]["agent"], "changed")
        # Création : tout added.
        created = diff_stats(None, normalized)
        self.assertTrue(all(
            s == "added" for s in created["root_fields"].values()))


class TestSimulationSynthetique(unittest.TestCase):
    def test_simulation_complete(self):
        snapshot = synthetic_snapshot()
        report = simulate_snapshot(snapshot, slice_45(), report_45())
        self.assertTrue(report["dry_run"])
        self.assertEqual(report["counts"], {
            "specs_source": 2, "reconstructed": 1, "specs_simulated": 3,
            "changed_files": 2, "unchanged_files": 0, "created_files": 1})
        self.assertEqual(len(report["per_file"]), 3)
        self.assertEqual(report["idempotence"],
                         {"checked": 3, "failures": []})
        self.assertEqual(report["agent_045"]["feature_ids"], [388, 389])
        self.assertEqual(report["agent_045"]["tools"], 2)
        self.assertEqual(report["tools"]["total"], 4)
        self.assertEqual(report["tools"]["name_canonical"], 4)
        # Stats par champ : somme = 2 spec existants, par champ.
        for field in ROOT_FIELDS:
            stats = report["field_stats_existing"][field]
            self.assertEqual(sum(stats.values()), 2, field)
        self.assertEqual(
            report["field_stats_existing"]["schema_version"]["added"], 2)
        self.assertEqual(
            report["field_stats_existing"]["agent"]["unchanged"], 2)
        # Rollback virtuel vérifié, création 045 supprimée.
        rollback = report["rollback"]
        self.assertTrue(rollback["verified"])
        self.assertEqual(rollback["applied_virtual_files"], 3)
        self.assertEqual(rollback["restored_files"], 2)
        self.assertEqual(rollback["created_removed"], [AGENT_045_SPEC])
        self.assertEqual(
            rollback["fingerprint_after_rollback"],
            global_fingerprint(
                {p: sha256_hex(d) for p, d in snapshot.items()}))
        # Snapshot d'entrée non muté.
        self.assertEqual(snapshot, synthetic_snapshot())
        # Rapport JSON-sérialisable.
        json.dumps(report, ensure_ascii=False)

    def test_per_file_hashes(self):
        snapshot = synthetic_snapshot()
        report = simulate_snapshot(snapshot, slice_45(), report_45())
        by_path = {e["path"]: e for e in report["per_file"]}
        entry = by_path["yourcut/catalogue/agent_001/spec.json"]
        self.assertEqual(entry["action"], "modify")
        self.assertEqual(
            entry["sha256_before"],
            sha256_hex(snapshot["yourcut/catalogue/agent_001/spec.json"]))
        self.assertTrue(entry["bytes_changed"])
        self.assertTrue(entry["idempotent"])
        self.assertIn("note", entry["keys_removed"])
        created = by_path[AGENT_045_SPEC]
        self.assertEqual(created["action"], "create")
        self.assertIsNone(created["sha256_before"])
        self.assertIsNone(created["bytes_before"])

    def test_045_deja_present_refus(self):
        snapshot = synthetic_snapshot()
        snapshot[AGENT_045_SPEC] = spec_bytes({"agent": 45})
        with self.assertRaises(SimulationRefused):
            simulate_snapshot(snapshot, slice_45(), report_45())

    def test_spec_illisible_ou_invalide_refus(self):
        for bad in (b"{pas du json",
                    spec_bytes({"agent": 1, "tools": [{}]}),
                    spec_bytes([1, 2])):
            snapshot = {"yourcut/catalogue/agent_001/spec.json": bad}
            with self.assertRaises(SimulationRefused, msg=bad[:30]):
                simulate_snapshot(snapshot, slice_45(), report_45())

    def test_agent_incoherent_dossier_refus(self):
        snapshot = {"yourcut/catalogue/agent_007/spec.json":
                    spec_bytes({"agent": 8, "tools": []})}
        with self.assertRaises(SimulationRefused):
            simulate_snapshot(snapshot, slice_45(), report_45())

    def test_reconstruction_divergente_refus(self):
        report = report_45()
        report[0]["name"] = "Autre libellé."
        with self.assertRaises(SimulationRefused):
            simulate_snapshot(synthetic_snapshot(), slice_45(), report)

    def test_rollback_virtuel_direct(self):
        snapshot = {"a/spec.json": b"avant", "b/spec.json": b"stable"}
        simulated = {"a/spec.json": b"apres",
                     "c/spec.json": b"cree"}
        result = virtual_apply_and_rollback(snapshot, simulated)
        self.assertTrue(result["verified"])
        self.assertEqual(result["created_removed"], ["c/spec.json"])
        self.assertEqual(result["restored_files"], 2)
        self.assertEqual(
            result["fingerprint_after_rollback"],
            global_fingerprint(
                {p: sha256_hex(d) for p, d in snapshot.items()}))
        self.assertEqual(snapshot,
                         {"a/spec.json": b"avant", "b/spec.json": b"stable"})


class TestRunDryRunArbreTemporaire(unittest.TestCase):
    def run_tree(self, root, **kwargs):
        kwargs.setdefault("expected_spec_count", 2)
        return run_dry_run(root, **kwargs)

    def test_run_ok_sources_inchangees(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_tree(root, synthetic_snapshot())
            before = {p.relative_to(root).as_posix(): p.read_bytes()
                      for p in sorted(root.rglob("*")) if p.is_file()}
            report = self.run_tree(root)
            after = {p.relative_to(root).as_posix(): p.read_bytes()
                     for p in sorted(root.rglob("*")) if p.is_file()}
            self.assertEqual(before, after)  # 0 écriture, 0 création
            self.assertFalse((root / AGENT_045_SPEC).exists())
            self.assertTrue(report["sources_unchanged"])
            self.assertEqual(report["fingerprint_before"],
                             report["fingerprint_after"])
            for entry in report["source_hashes"].values():
                self.assertEqual(entry["sha256_before"],
                                 entry["sha256_after"])

    def test_empreinte_attendue_refus(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_tree(root, synthetic_snapshot())
            with self.assertRaises(SimulationRefused):
                self.run_tree(root, expected_fingerprint="0" * 64)
            # La bonne empreinte passe.
            good = global_fingerprint({
                p: sha256_hex(d)
                for p, d in synthetic_snapshot().items()})
            report = self.run_tree(root, expected_fingerprint=good)
            self.assertEqual(report["fingerprint_before"], good)

    def test_empreinte_change_pendant_refus(self):
        # Modification concurrente d'un spec pendant la simulation.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_tree(root, synthetic_snapshot())
            target = root / "yourcut/catalogue/agent_001/spec.json"

            def hook():
                target.write_bytes(spec_bytes({"agent": 1, "tools": []}))

            with self.assertRaises(SimulationRefused) as ctx:
                self.run_tree(root, _after_snapshot_hook=hook)
            self.assertIn("empreinte globale modifiée", str(ctx.exception))

    def test_source_auxiliaire_change_pendant_refus(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_tree(root, synthetic_snapshot())
            target = root / "docs/catalogue/agents/agent-45.json"
            # Même contenu sémantique, octets différents = refus aussi.
            with self.assertRaises(SimulationRefused):
                self.run_tree(
                    root,
                    _after_snapshot_hook=lambda: target.write_bytes(
                        json.dumps(report_45(), indent=4).encode()))

    def test_045_apparu_pendant_refus(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_tree(root, synthetic_snapshot())

            def hook():
                path = root / AGENT_045_SPEC
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(spec_bytes({"agent": 45}))

            with self.assertRaises(SimulationRefused):
                self.run_tree(root, _after_snapshot_hook=hook)

    def test_compte_et_045_present_refus(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_tree(root, synthetic_snapshot())
            with self.assertRaises(SimulationRefused):
                run_dry_run(root)  # 149 attendus par défaut, 2 présents
            snapshot = synthetic_snapshot()
            snapshot[AGENT_045_SPEC] = spec_bytes({"agent": 45})
            write_tree(root, snapshot)
            with self.assertRaises(SimulationRefused):
                self.run_tree(root, expected_spec_count=3)

    def test_cli_refus_code_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_tree(root, synthetic_snapshot())
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = main(["--root", str(root),
                             "--expected-fingerprint", "0" * 64])
            self.assertEqual(code, 2)
            self.assertIn("REFUS", err.getvalue())


@unittest.skipUnless(
    (REPO_ROOT / "docs/catalogue/slices-150.json").is_file(),
    "dépôt réel absent")
class TestDepotReel(unittest.TestCase):
    """Balayage réel lecture seule : 149 spec + reconstruction 045."""

    def test_149_plus_045(self):
        report = run_dry_run(REPO_ROOT)
        self.assertEqual(report["counts"], {
            "specs_source": 149, "reconstructed": 1,
            "specs_simulated": 150, "changed_files": 149,
            "unchanged_files": 0, "created_files": 1})
        self.assertEqual(report["tools"], {
            "total": 1160, "name_canonical": 1158, "name_null": 2,
            "parameters_null": 105})
        self.assertEqual(report["idempotence"],
                         {"checked": 150, "failures": []})
        self.assertEqual(report["agent_045"]["feature_ids"],
                         list(range(388, 397)))
        self.assertEqual(report["agent_045"]["tools"], 9)
        self.assertTrue(report["rollback"]["verified"])
        self.assertEqual(report["rollback"]["applied_virtual_files"], 150)
        self.assertEqual(report["rollback"]["restored_files"], 149)
        self.assertEqual(report["rollback"]["created_removed"],
                         [AGENT_045_SPEC])
        self.assertEqual(report["fingerprint_before"],
                         report["fingerprint_after"])
        self.assertEqual(
            report["rollback"]["fingerprint_after_rollback"],
            report["fingerprint_before"])
        self.assertTrue(report["sources_unchanged"])
        self.assertEqual(len(report["per_file"]), 150)
        self.assertEqual(len(report["source_hashes"]), 149)
        for entry in report["source_hashes"].values():
            self.assertEqual(entry["sha256_before"],
                             entry["sha256_after"])
        for field in ROOT_FIELDS:
            self.assertEqual(
                sum(report["field_stats_existing"][field].values()), 149,
                field)
        # Aucun spec réel créé.
        self.assertFalse((REPO_ROOT / AGENT_045_SPEC).exists())


if __name__ == "__main__":
    unittest.main()
