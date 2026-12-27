"""Aide CLI par paramètre générée des schémas (L11, agent-08 cycle 2).

Anti-dérive : le hash de chaque inputSchema affiché par l'aide est
recalculé (même _hash_json que docs/mcp-quantum/generer_manifeste.py)
et comparé au manifeste déployé ; chaque paramètre des 129 specs (127 + 2 médias/timeline 2026-12-27) doit
apparaître dans l'aide de son outil, aucun oubli silencieux.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from yourcut.cli.aide import aide_outil, specs_toutes
from yourcut.cli.main import command_catalog, main, skill_markdown

RACINE = Path(__file__).resolve().parents[3]
MANIFESTE = RACINE / "docs" / "mcp-quantum" / "manifeste.json"


def _hash_json(obj) -> str:
    brut = json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(brut).hexdigest()


def _run_cli(*argv: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONPATH=str(RACINE))
    return subprocess.run(
        [sys.executable, "-m", "yourcut.cli", *argv],
        cwd=RACINE, env=env, capture_output=True, text=True,
        timeout=120)


class TestAideParParametre(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.specs = specs_toutes()

    def test_129_outils_1182_parametres(self):
        self.assertEqual(len(self.specs), 129)
        params = sum(len(s["inputSchema"].get("properties") or {})
                     for s in self.specs.values())
        requis = sum(len(s["inputSchema"].get("required") or [])
                     for s in self.specs.values())
        self.assertEqual((params, requis), (1182, 375))  # 1152/370 à 127 outils, +13 asset_list, +2 outils médias/timeline, +1 vignette_strength Lot A

    @unittest.skipUnless(MANIFESTE.exists(),
                         "manifeste absent du paquet installé")
    def test_parite_hash_manifeste(self):
        manifeste = json.loads(MANIFESTE.read_text(encoding="utf-8"))
        outils = {t["name"]: t for t in manifeste["tools"]}
        self.assertEqual(set(outils), set(self.specs))
        for nom, entree in outils.items():
            self.assertEqual(
                _hash_json(self.specs[nom]["inputSchema"]),
                entree["input_schema_sha256"], nom)

    def test_couverture_tous_parametres(self):
        for nom, spec in self.specs.items():
            code, texte = aide_outil(nom)
            self.assertEqual(code, 0, nom)
            for param in spec["inputSchema"].get("properties") or {}:
                self.assertRegex(
                    texte, rf"(?m)^  {re.escape(param)}:",
                    f"{nom}.{param} absent de l'aide")

    def test_filtre_wheel(self):
        code, texte = aide_outil("yourcut.color_update",
                                 filtre="wheel")
        self.assertEqual(code, 0)
        lignes = [l for l in texte.splitlines()
                  if l.startswith("  ") and ": " in l
                  and not l.startswith("  yourcut call")]
        self.assertTrue(lignes)
        self.assertTrue(all(l.strip().startswith("wheel_")
                            for l in lignes), lignes)
        self.assertIn("Squelette --args", texte)

    def test_plan_preview_operations_et_squelette(self):
        code, texte = aide_outil("plan_preview")
        self.assertEqual(code, 0)
        ops = self.specs["yourcut.plan_preview"]["inputSchema"][
            "properties"]["operations"]["items"]["oneOf"]
        self.assertIn(f"opérations: {len(ops)} op", texte)
        squelette = texte.rsplit("--args '", 1)[1].rstrip("'")
        self.assertEqual(
            set(json.loads(squelette)),
            {"project_id", "expected_revision", "operations"})

    def test_contrainte_top_level_music_analyze(self):
        code, texte = aide_outil("yourcut.music_analyze")
        self.assertEqual(code, 0)
        self.assertIn("Exactement une forme acceptée : "
                      "file OU project_id+asset_id", texte)

    def test_outil_inconnu_code_2_suggestions(self):
        code, texte = aide_outil("color_updat")
        self.assertEqual(code, 2)
        self.assertIn("yourcut.color_update", texte)
        self.assertIn("yourcut tools list", texte)

    def test_catalogue_enrichi_parite_129(self):
        catalog = command_catalog()
        self.assertEqual(len(catalog), 129)
        self.assertEqual({c["tool"] for c in catalog},
                         set(self.specs))
        for entree in catalog:
            sch = self.specs[entree["tool"]]["inputSchema"]
            self.assertEqual(entree["required_params"],
                             list(sch.get("required") or []))
            self.assertEqual(
                entree["optional_params"],
                len(sch.get("properties") or {})
                - len(entree["required_params"]))
            self.assertEqual(
                entree["help"],
                f"yourcut tools show {entree['tool']}")

    def test_skill_colonne_requis_et_renvoi(self):
        with tempfile.TemporaryDirectory() as root:
            md = skill_markdown(root)
        self.assertIn("| Outil | Statut | Scope | Requis |", md)
        self.assertIn("yourcut tools show <outil>", md)
        ligne = next(l for l in md.splitlines()
                     if "`yourcut.plan_preview`" in l)
        self.assertIn("project_id, expected_revision, operations",
                      ligne)


    def test_descriptions_parite_1182(self):
        from yourcut.cli.aide import description_param
        from yourcut.cli.descriptions_params import (
            DESCRIPTIONS_PAR_NOM, DESCRIPTIONS_PAR_OUTIL)
        noms, total = set(), 0
        for nom, spec in self.specs.items():
            for param, sch in (spec["inputSchema"].get("properties")
                               or {}).items():
                total += 1
                noms.add(param)
                self.assertTrue(
                    description_param(nom, param, sch),
                    f"{nom}.{param} sans glose")
        self.assertEqual(total, 1182)
        # Le glossaire historique couvre les noms des 92 premiers
        # outils ; les paramètres extra/modes portent leur
        # description FR dans le schéma (glose vérifiée ci-dessus).
        self.assertTrue(set(DESCRIPTIONS_PAR_NOM) <= noms)
        self.assertEqual(set(DESCRIPTIONS_PAR_OUTIL),
                         {("yourcut.audio_session_update",
                           "operations")})
        self.assertEqual(DESCRIPTIONS_PAR_NOM["limit"],
                         "Maximum number of results to return.")
        self.assertIn("never a filesystem path",
                      DESCRIPTIONS_PAR_NOM["project_id"])


class TestAideSurfacesCli(unittest.TestCase):
    """Surfaces réelles en sous-processus, scope lecture par défaut."""

    def test_tools_show_ecriture_visible_en_lecture(self):
        proc = _run_cli("tools", "show", "yourcut.color_update",
                        "--filter", "wheel")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("scope=quantum:yourcut:write", proc.stdout)
        self.assertIn("wheel_shadows_red", proc.stdout)
        self.assertNotIn("unknown_tool", proc.stdout)

    def test_tools_show_json_spec_brute(self):
        proc = _run_cli("--json", "tools", "show",
                        "yourcut.color_update")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        spec = json.loads(proc.stdout)
        self.assertEqual(spec["name"], "yourcut.color_update")
        self.assertIn("wheel_shadows_red",
                      spec["inputSchema"]["properties"])

    def test_call_help_et_groupe_help(self):
        for argv in (("call", "yourcut.plan_preview", "--help"),
                     ("color", "update", "--help", "--required-only"),
                     ("captions", "update", "--help",
                      "--required-only"),
                     ("keyframe", "set", "--help", "--required-only"),
                     ("help", "yourcut.plan_preview")):
            proc = _run_cli(*argv)
            self.assertEqual(proc.returncode, 0,
                             f"{argv}: {proc.stderr}")
            self.assertIn("REQUIS", proc.stdout, argv)
            self.assertIn("Squelette --args", proc.stdout, argv)

    def test_help_sans_outil_code_2(self):
        self.assertEqual(main(["help"]), 2)

    def test_args_invalide_renvoie_aide_code_2(self):
        proc = _run_cli("call", "yourcut.plan_preview",
                        "--args", "{pas json")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("voir : yourcut tools show "
                      "yourcut.plan_preview", proc.stderr)



if __name__ == "__main__":
    unittest.main()
