"""Tests catalogue sources libres + CLI locale (lecture seule)."""

from __future__ import annotations

import contextlib
import io
import json
import unittest

from yourcut.stock_sources import (
    MCP_TOOL_PROPOSAL, SOURCES, Status, check_usage, get_source,
    list_sources, validate_catalogue,
)
from yourcut.stock_sources.cli import dispatch, main as sources_main


class TestCatalogue(unittest.TestCase):
    def test_catalogue_coherent(self):
        self.assertEqual(validate_catalogue(), [])

    def test_trois_kinds_couverts(self):
        for kind in ("clip", "musique", "sfx"):
            payload = list_sources(kind=kind)
            self.assertGreater(payload["count"], 0, kind)
            for source in payload["sources"]:
                self.assertIn(kind, source["kinds"])

    def test_champs_types_complets(self):
        for source in list_sources()["sources"]:
            for key in ("id", "name", "kinds", "licence",
                        "licence_per_asset", "attribution",
                        "commercial", "free_limits", "paid_tier",
                        "platforms", "access", "status",
                        "usable_now", "warnings"):
                self.assertIn(key, source, source["id"])

    def test_pixabay_pause_decision_nlox(self):
        pixabay = get_source("pixabay")
        self.assertIsNotNone(pixabay)
        self.assertIs(pixabay.status, Status.PAUSED_USER_DECISION)
        self.assertFalse(pixabay.usable_now)
        self.assertTrue(any("2026-12-15" in w
                            for w in pixabay.warnings))
        usable = [s["id"] for s in
                  list_sources(usable_only=True)["sources"]]
        self.assertNotIn("pixabay", usable)
        verdict = check_usage("pixabay")
        self.assertEqual(verdict["verdict"], "refused")

    def test_pexels_cles_en_pause_manuel_ok(self):
        pexels = get_source("pexels")
        self.assertIs(pexels.status, Status.API_KEYS_PAUSED)
        self.assertTrue(pexels.usable_now)  # manuel, pas bloquant

    def test_filtre_plateforme(self):
        tiktok = [s["id"] for s in
                  list_sources(platform="tiktok")["sources"]]
        self.assertIn("tiktok_commercial_music", tiktok)
        self.assertNotIn("youtube_audio_library", tiktok)
        self.assertIn("openverse", tiktok)  # toutes plateformes

    def test_filtre_inconnu_explicite(self):
        with self.assertRaises(ValueError):
            list_sources(kind="photo")
        with self.assertRaises(ValueError):
            list_sources(status="ouvert")

    def test_mcp_non_enregistre_documente(self):
        # Registre gelé : proposition seulement, jamais exposée.
        self.assertFalse(MCP_TOOL_PROPOSAL["registered"])
        self.assertEqual(MCP_TOOL_PROPOSAL["name"],
                         "yourcut.stock_source_list")
        from yourcut.mcp import registry
        self.assertNotIn("stock_source_list",
                         {e.nom for e in registry.ENTREES})
        self.assertEqual(registry.valider_registre(), [])


class TestCheckUsage(unittest.TestCase):
    def test_nc_refuse_commercial(self):
        verdict = check_usage("openverse",
                              licence_label="CC BY-NC 4.0",
                              attribution_provided=True)
        self.assertEqual(verdict["verdict"], "refused")

    def test_nd_refuse_modifie(self):
        verdict = check_usage("wikimedia_commons",
                              licence_label="CC BY-ND 4.0",
                              attribution_provided=True,
                              commercial=False)
        self.assertEqual(verdict["verdict"], "refused")

    def test_sa_refuse_sans_accord(self):
        verdict = check_usage("wikimedia_commons",
                              licence_label="CC BY-SA 4.0",
                              attribution_provided=True)
        self.assertEqual(verdict["verdict"], "refused")
        ok = check_usage("wikimedia_commons",
                         licence_label="CC BY-SA 4.0",
                         attribution_provided=True,
                         allow_share_alike=True)
        self.assertNotEqual(ok["verdict"], "refused")

    def test_restricted_refuse(self):
        verdict = check_usage("mixkit",
                              licence_label="Restricted")
        self.assertEqual(verdict["verdict"], "refused")

    def test_credit_exact_obligatoire(self):
        for source_id in ("uppbeat", "ncs"):
            verdict = check_usage(source_id)
            self.assertEqual(verdict["verdict"], "refused",
                             source_id)
            ok = check_usage(source_id, attribution_provided=True)
            self.assertNotEqual(ok["verdict"], "refused",
                                source_id)

    def test_cc_by_sans_credit_refuse(self):
        verdict = check_usage("openverse",
                              licence_label="CC BY 4.0")
        self.assertEqual(verdict["verdict"], "refused")
        ok = check_usage("openverse", licence_label="CC BY 4.0",
                         attribution_provided=True)
        self.assertNotEqual(ok["verdict"], "refused")

    def test_cc0_ok_avec_preuve(self):
        verdict = check_usage("openverse", licence_label="CC0")
        self.assertIn(verdict["verdict"], ("ok", "warning"))
        self.assertIn("preuve", verdict["proof_reminder_fr"])

    def test_plateforme_non_couverte_refusee(self):
        verdict = check_usage("youtube_audio_library",
                              licence_label="CC0",
                              platform="tiktok")
        self.assertEqual(verdict["verdict"], "refused")

    def test_licence_manquante_warning(self):
        verdict = check_usage("auboutdufil")
        self.assertEqual(verdict["verdict"], "warning")

    def test_voicy_gratuit_risque(self):
        verdict = check_usage("voicy", licence_label="gratuit")
        self.assertEqual(verdict["verdict"], "warning")
        self.assertFalse(get_source("voicy").usable_now)

    def test_source_inconnue_refusee(self):
        verdict = check_usage("banque_inconnue")
        self.assertEqual(verdict["verdict"], "refused")

    def test_pas_de_faux_positif_nc(self):
        # « LICENCE » et « NCS » contiennent NC sans être NC.
        verdict = check_usage("ncs", licence_label="Licence NCS",
                              attribution_provided=True)
        self.assertNotEqual(verdict["verdict"], "refused")


class TestCli(unittest.TestCase):
    def test_dispatch_list_show_check(self):
        code, payload = dispatch("list", kind="clip")
        self.assertEqual(code, 0)
        self.assertGreater(payload["count"], 0)
        code, payload = dispatch("show", id="uppbeat")
        self.assertEqual(code, 0)
        self.assertEqual(payload["attribution"], "exact_credit")
        code, _ = dispatch("show", id="inconnue")
        self.assertEqual(code, 1)
        code, payload = dispatch("check", source="pixabay")
        self.assertEqual(code, 1)
        self.assertEqual(payload["verdict"], "refused")

    def test_module_main_json(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = sources_main(["list", "--kind", "sfx",
                                 "--usable-only"])
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(all(s["usable_now"]
                            for s in payload["sources"]))

    def test_cli_principale_sources(self):
        from yourcut.cli.main import main as cli_main
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli_main(["sources", "show", "pexels"])
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["status"], "api_keys_paused")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli_main(["sources", "check",
                             "--source", "pixabay"])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
