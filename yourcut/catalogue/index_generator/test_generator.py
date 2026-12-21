"""Fixture synthétique figée du générateur INDEX (aucun accès corpus réel
sauf le test dry-run sur dossier temporaire)."""

import hashlib
import tempfile
import unittest
from pathlib import Path

from yourcut.catalogue.index_generator.generator import (
    artefact_name,
    analyze,
    classify,
    dry_run,
    extract_h1s,
    h1_errors,
    jaccard,
    manifest,
    manifest_diff,
    parse_links,
    render_index,
    shingles,
    sort_key,
    theme_members,
)


def doc(title: str, body: str = "corps unique assez long pour les shingles ici") -> str:
    return f"# {title}\n\n{body}\n"


BASE = {
    "INDEX.md": "# Index\n\n## 8. Plans (1)\n\n| [plan-a.md](plan-a.md) | A | 3 |\n\n"
                "## Finale\n\nRenvoi [plan-a.md](plan-a.md) et [absent.md](absent.md).\n",
    "plan-a.md": doc("Plan A"),
    "qa-plan-b.md": doc("QA plan B"),
    "plan-x-prototype.md": doc("Plan proto"),
    "sauvegarde-y-prototype.md": doc("Sauvegarde proto"),
    "checkpoint-z-prototype.md": doc("Checkpoint proto"),
    "decisions-nlox.md": doc("Décisions"),
    "decisions-nlox-v2.md": doc("Décisions v2"),
    "synthese-integration.md": doc("Synthèse"),
    "synthese-integration-v2.md": doc("Synthèse v2"),
    "g1-processus-prototype.md": doc("G1"),
    "g1-processus-v2-prototype.md": doc("G1 v2"),
    "orphelin-prototype.md": doc("Orphelin"),
}


class TestClassify(unittest.TestCase):
    def test_precedence(self):
        self.assertEqual(classify("qa-plan-x.md"), 7)
        self.assertEqual(classify("plan-x-prototype.md"), 8)
        self.assertEqual(classify("sauvegarde-x-prototype.md"), 12)
        self.assertEqual(classify("checkpoint-x-prototype.md"), 2)
        self.assertEqual(classify("decisions-x-prototype.md"), 3)
        self.assertEqual(classify("integration-g-securite.md"), 6)
        self.assertEqual(classify("p1-licence.md"), 5)
        self.assertEqual(classify("manifest-diff-prototype.md"), 9)
        self.assertEqual(classify("g1-processus-prototype.md"), 9)

    def test_closed_and_unclassified(self):
        self.assertEqual(classify("MATRICE-1320.md"), 1)
        self.assertEqual(classify("validateur-matrice.md"), 9)
        self.assertEqual(classify("manifest-sauvegarde.md"), 12)
        self.assertIsNone(classify("g1-processus.md"))
        self.assertIsNone(classify("registre-outils.md"))
        self.assertIsNone(classify("notices-bundle.md"))

    def test_collation_v2_before_v1(self):
        names = ["decisions-nlox.md", "decisions-nlox-v2.md", "MATRICE-1320.md",
                 "catalogue-fonctionnalites-1320.md"]
        self.assertEqual(sorted(names, key=sort_key),
                         ["catalogue-fonctionnalites-1320.md",
                          "decisions-nlox-v2.md", "decisions-nlox.md",
                          "MATRICE-1320.md"])


class TestH1(unittest.TestCase):
    def test_frontmatter_fence_html(self):
        text = "---\ntitre: x\n---\n<!-- c -->\n```\n# faux\n```\n# Vrai `code`\n"
        self.assertEqual(extract_h1s(text), ["Vrai `code`"])

    def test_edge_cases_abort(self):
        self.assertTrue(h1_errors("a.md", "pas de titre\n"))
        self.assertTrue(h1_errors("a.md", "# Un\n# Deux\n"))
        self.assertTrue(h1_errors("a.md", "Titre setext\n===\n"))
        self.assertTrue(h1_errors("a.md", "# Titre `déséquilibré\n"))
        self.assertTrue(h1_errors("a.md", "# Titre \\| échappé\n"))
        self.assertTrue(h1_errors("a.md", "# [lien](x.md)\n"))
        self.assertEqual(h1_errors("a.md", "# Titre | pipe\n"), [])


class TestLinks(unittest.TestCase):
    def test_code_spans_ignored(self):
        text = "## 1. X (0)\n\n`[a](b.md)` et ``[c](d.md)``\n```\n[e](f.md)\n```\n"
        self.assertEqual(parse_links(text), [])

    def test_table_vs_renvoi_and_forbidden(self):
        text = ("## 1. X (1)\n\n| [a.md](a.md) | t | 1 |\n\n"
                "## Finale\n\n| [b.md](b.md) | renvoi en tableau |\n"
                "![img](i.png) [ext](https://x.example) [ancre](#s)\n"
                "[ref]: cible.md\n")
        links = parse_links(text)
        kinds = {(l.target, l.kind, l.forbidden) for l in links}
        self.assertIn(("a.md", "tableau", None), kinds)
        self.assertIn(("b.md", "renvoi", None), kinds)
        self.assertIn(("i.png", "renvoi", "image"), kinds)
        self.assertIn(("https://x.example", "renvoi", "externe"), kinds)
        self.assertIn(("#s", "renvoi", "ancre"), kinds)
        self.assertTrue(any(l.forbidden == "référence" for l in links))

    def test_angle_and_percent(self):
        links = parse_links("## 1. X\n\n[a](<mon%20fichier.md> \"titre\")\n")
        self.assertEqual(links[0].target, "mon fichier.md")


class TestDuplicates(unittest.TestCase):
    def test_underscore_token(self):
        # disponible_prouvee_ia doit rester UN token (\w+), pas trois.
        # 6 tokens si underscore conservé -> 2 shingles ; 8 tokens sinon -> 4.
        self.assertEqual(len(shingles("a b c d disponible_prouvee_ia f")), 2)

    def test_jaccard_undefined_short(self):
        self.assertIsNone(jaccard(shingles("un deux"), shingles("un deux trois quatre cinq")))

    def test_exact_h1_near(self):
        same = doc("Même", " ".join(f"mot{i}" for i in range(40)))
        docs = dict(BASE)
        docs["plan-copie.md"] = same
        docs["plan-copie2.md"] = same
        report = analyze(docs)
        self.assertIn(["plan-copie.md", "plan-copie2.md"], report.exact_duplicates)
        self.assertIn(["plan-copie.md", "plan-copie2.md"], report.h1_duplicates)
        self.assertTrue(any(p["jaccard"] == 1.0 for p in report.near_duplicates))


class TestThemes(unittest.TestCase):
    def test_verif_effet_securite(self):
        names = ["plan-lot-a1-verificateur.md", "qa-plan-corrections-verifier.md",
                 "effet-flou-prototype.md", "g0-baseline.md",
                 "integration-g-securite.md", "plan-a.md"]
        appro = theme_members(names, "approbation")
        self.assertIn("plan-lot-a1-verificateur.md", appro)
        self.assertIn("qa-plan-corrections-verifier.md", appro)
        self.assertIn("effet-flou-prototype.md", theme_members(names, "effets/templates"))
        secu = theme_members(names, "sécurité")
        self.assertIn("g0-baseline.md", secu)  # inclusion explicite
        self.assertIn("integration-g-securite.md", secu)

    def test_h1_alert(self):
        docs = dict(BASE)
        docs["plan-a.md"] = doc("Plan approbation cachée")
        alerts = analyze(docs).h1_alerts
        self.assertIn({"theme": "approbation", "document": "plan-a.md"}, alerts)


class TestAnalyzeRender(unittest.TestCase):
    def test_orphans_broken(self):
        report = analyze(BASE)
        self.assertIn("orphelin-prototype.md", report.orphans)
        self.assertNotIn("plan-a.md", report.orphans)
        self.assertEqual([b["target"] for b in report.broken], ["absent.md"])
        self.assertEqual(report.links_table, 1)
        self.assertEqual(report.links_renvoi, 2)
        self.assertEqual(report.unclassified, [])

    def test_render_deterministic_and_complete(self):
        shuffled = dict(reversed(list(BASE.items())))
        r1 = render_index(BASE, "2026-12-21 16:30:00 CET")
        r2 = render_index(shuffled, "2026-12-21 16:30:00 CET")
        self.assertEqual(r1, r2)
        # Rendu relu : 0 orphelin, 0 cassé, marquages présents.
        docs = dict(BASE)
        docs["INDEX.md"] = r1
        report = analyze(docs)
        self.assertEqual(report.orphans, [])
        self.assertEqual(report.broken, [])
        self.assertEqual(report.duplicate_table_rows, [])
        self.assertIn("remplacé / historique", r1)
        self.assertIn("ex-§12 supprimée", r1)

    def test_render_fail_closed(self):
        docs = dict(BASE)
        docs["inconnu.md"] = doc("Inconnu")
        with self.assertRaises(ValueError):
            render_index(docs, "t")
        docs = dict(BASE)
        del docs["decisions-nlox-v2.md"]
        with self.assertRaises(ValueError):
            render_index(docs, "t")

    def test_manifest_and_artefact(self):
        m1 = manifest(BASE)
        self.assertFalse(any("INDEX.md" in line for line in m1))
        changed = dict(BASE)
        changed["plan-a.md"] = doc("Plan A modifié")
        self.assertEqual(len(manifest_diff(m1, manifest(changed))), 2)
        self.assertEqual(artefact_name("INDEX-avant-v3", "20261221-162027CET",
                                       "abcdef0123456789"),
                         "INDEX-avant-v3-20261221-162027CET-abcdef01.md")

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, text in BASE.items():
                (root / name).write_text(text, encoding="utf-8")
            (root / "sous-dossier").mkdir()
            (root / "sous-dossier" / "ignore.md").write_text("# Ignoré\n")
            before = hashlib.sha256((root / "INDEX.md").read_bytes()).hexdigest()
            result = dry_run(root, "2026-12-21 16:30:00 CET")
            after = hashlib.sha256((root / "INDEX.md").read_bytes()).hexdigest()
            self.assertEqual(before, after)
            self.assertTrue(result["index_unchanged"])
            self.assertEqual(result["report"]["total_files"], len(BASE))
            self.assertIsNotNone(result["rendered_sha256"])
            self.assertEqual(len(result["checklist_16"]), 16)


if __name__ == "__main__":
    unittest.main()
