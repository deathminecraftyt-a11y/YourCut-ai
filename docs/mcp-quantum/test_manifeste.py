#!/usr/bin/env python3
"""Tests du manifeste MCP Quantum YourCut (préparation, aucun déploiement).

Lancer : python3 -m pytest docs/mcp-quantum/test_manifeste.py -q
     ou : python3 docs/mcp-quantum/test_manifeste.py
"""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parents[1]))
sys.path.insert(0, str(ICI))

import generer_manifeste  # noqa: E402
from yourcut.mcp import scopes  # noqa: E402


class TestManifeste(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = json.loads((ICI / "manifeste.json").read_text("utf-8"))
        cls.outils = {o["name"]: o for o in cls.m["tools"]}

    def test_manifeste_a_jour_sans_derive(self):
        self.assertEqual(generer_manifeste.construire(), self.m)

    def test_deploye_mcp_unique(self):
        d = self.m["deployment"]
        self.assertEqual(d["status"], "deployed")
        self.assertIs(d["feature_flag_default"], True)
        self.assertIs(d["second_mcp_forbidden"], True)
        self.assertEqual(d["endpoint_unique"],
                         "https://quantum-mcp-nlox.vercel.app/mcp")

    def test_comptes_coherents(self):
        c = self.m["counts"]
        self.assertEqual(c["tools_exposed"], len(self.m["tools"]))
        self.assertEqual(sum(c["by_scope"].values()), len(self.m["tools"]))
        self.assertEqual(sum(c["by_approval"].values()), len(self.m["tools"]))

    def test_scope_egale_approbation(self):
        # Lecture => aucune approbation ; écriture => approbation, sauf
        # plan_preview (dry-run, scope write, zéro mutation).
        for nom, o in self.outils.items():
            if o["scope"] == scopes.SCOPE_READ:
                self.assertEqual(o["approval"], "none", nom)
                self.assertTrue(o["annotations"]["readOnlyHint"], nom)
            elif nom in self.m["approval_exceptions"]:
                # Exceptions documentées uniquement (plan_preview dry-run,
                # job_start gardé en aval, job_cancel) — toute nouvelle
                # exception doit être ajoutée au manifeste, pas ici.
                self.assertEqual(o["approval"], "none", nom)
            else:
                self.assertIn(o["approval"], ("plan", "enhanced"), nom)

    def test_exceptions_approbation_exactes(self):
        reelles = {n for n, o in self.outils.items()
                   if o["scope"] == scopes.SCOPE_WRITE
                   and o["approval"] == "none"}
        self.assertEqual(reelles, set(self.m["approval_exceptions"]))

    def test_exclus_jamais_exposes(self):
        for e in self.m["excluded_not_exposed"]:
            self.assertNotIn(e["name"], self.outils)
        # Les 4 canoniques publish_* sont branchés (34/34,
        # 2026-12-22) : paquet local + refus sans connecteur.
        for nom in ("yourcut.publish_create",
                    "yourcut.publish_metric_get", "yourcut.publish_update",
                    "yourcut.publish_cancel"):
            self.assertIn(nom, self.outils)
        self.assertEqual(len(self.outils), 169)  # +2 interpolation 649/650 wave5  # 117 + 10 modes unifiés 2026-12-26  # L15 + L16 + L18 Lottie : 85 -> 88 -> 90 -> 92
        self.assertEqual(len(self.m["excluded_not_exposed"]), 0)  # plus aucun exclu

    def test_noms_geles_et_hashes(self):
        for nom, o in self.outils.items():
            self.assertRegex(nom, r"^yourcut\.[a-z][a-z0-9_]*$")
            for champ in ("input_schema_sha256", "output_schema_sha256"):
                self.assertRegex(o[champ], r"^sha256:[0-9a-f]{64}$")

    def test_aucun_secret_ni_chemin_local(self):
        texte = (ICI / "manifeste.json").read_text("utf-8")
        for motif in (r"sk-[A-Za-z0-9]", r"ghp_[A-Za-z0-9]",
                      r"Bearer\s+[A-Za-z0-9]", r"/home/", r"C:\\\\"):
            self.assertIsNone(re.search(motif, texte), motif)


if __name__ == "__main__":
    unittest.main(verbosity=2)
