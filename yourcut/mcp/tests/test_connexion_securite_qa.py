"""QA sécurité connexion YourCut <-> Quantum MCP (agent 3/3, 2026-12-21).

Tests locaux uniquement : aucun réseau, aucun vrai trousseau, aucun
secret réel. Ils verrouillent les invariants transverses de la
connexion (voir docs/connexion/securite-qa.md) plutôt que le détail de
chaque module, déjà couvert par ses propres tests :

- consentement scopes : jamais au-delà du demandé, scope != approbation ;
- aucun command_run brut, ni listé, ni appelable, ni imbriqué ;
- approbation non déclarable en paramètre (``approved=true`` refusé) ;
- plan_apply distant refusé sans approbation humaine locale ;
- jeton appareil : coffre système seul, jamais argv/fichier, fail-closed ;
- révocation locale honnête (la révocation serveur n'existe pas encore :
  le test verrouille le fait qu'on ne prétend pas l'avoir faite) ;
- confinement asset_id : IDOR autre projet et asset révoqué refusés.

Lancer : python3 -m unittest yourcut.mcp.tests.test_connexion_securite_qa -v
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from yourcut.core.assets import AssetError, AssetRegistry, ImportApproval
from yourcut.mcp.guard import is_raw_dispatch_name
from yourcut.mcp.relay import RelayError
from yourcut.mcp.relay_service import LocalExecutor, RelayService
from yourcut.mcp.scopes import (
    SCOPE_FULL,
    SCOPE_READ,
    SCOPE_WRITE,
    TOOL_SCOPES,
    ConsentChoice,
    InsufficientScope,
    authorize_tool,
    resolve_consent,
)
from yourcut.mcp.server import McpServer
from yourcut.mcp.system_vault import SystemVault, VaultError

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _server(scopes):
    tmp = tempfile.TemporaryDirectory()
    server = McpServer(tmp.name, scopes)
    server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                   "params": {"protocolVersion": "2025-06-18",
                              "clientInfo": {"name": "qa-securite"}}})
    return tmp, server


def _call(server, name, arguments=None):
    return server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                          "params": {"name": name,
                                     "arguments": arguments or {}}})


class ConsentementScopes(unittest.TestCase):
    def test_choisir_write_quand_read_demande_n_accorde_que_read(self):
        granted = resolve_consent(
            [SCOPE_READ], ConsentChoice("choose", {"yourcut": "write"}))
        self.assertEqual(granted, frozenset({SCOPE_READ}))

    def test_tout_refuser_n_accorde_rien(self):
        self.assertEqual(
            resolve_consent([SCOPE_WRITE], ConsentChoice("refuse")),
            frozenset())

    def test_full_demande_puis_choix_par_service_ne_donne_jamais_full(self):
        granted = resolve_consent(
            [SCOPE_FULL], ConsentChoice("choose", {"yourcut": "read"}))
        self.assertEqual(granted, frozenset({SCOPE_READ}))

    def test_read_ne_peut_pas_appeler_une_ecriture(self):
        with self.assertRaises(InsufficientScope):
            authorize_tool("yourcut.timeline_apply_operations", [SCOPE_READ])

    def test_scope_full_ne_vaut_jamais_approbation(self):
        decision = authorize_tool("yourcut.render_create", [SCOPE_FULL])
        self.assertTrue(decision.approval_required)
        self.assertFalse(decision.scope_grants_approval)


class AucunBrut(unittest.TestCase):
    def test_tools_list_full_sans_brut_et_alignee_sur_la_table(self):
        tmp, server = _server([SCOPE_FULL])
        self.addCleanup(tmp.cleanup)
        resp = server.handle({"jsonrpc": "2.0", "id": 2,
                              "method": "tools/list", "params": {}})
        names = [t["name"] for t in resp["result"]["tools"]]
        self.assertEqual(sorted(names), sorted(TOOL_SCOPES))
        self.assertEqual([n for n in names if is_raw_dispatch_name(n)], [])

    def test_appels_bruts_refuses_meme_full(self):
        tmp, server = _server([SCOPE_FULL])
        self.addCleanup(tmp.cleanup)
        for name in ("yourcut.command_run", "command_run", "shell",
                     "yourcut.ui_click", "yourcut.shell_run"):
            with self.subTest(name=name):
                self.assertIn("error", _call(server, name, {"id": "x"}))

    def test_argument_brut_imbrique_refuse(self):
        tmp, server = _server([SCOPE_FULL])
        self.addCleanup(tmp.cleanup)
        resp = _call(server, "yourcut.project_list",
                     {"filtre": {"shell": "id"}})
        self.assertTrue(resp["result"]["isError"])

    def test_approved_en_parametre_refuse(self):
        # L'approbation du plan exact ne se déclare pas : approved=true
        # (modèle du patch serveur préparé) est refusé côté local.
        tmp, server = _server([SCOPE_WRITE])
        self.addCleanup(tmp.cleanup)
        resp = _call(server, "yourcut.captions_update",
                     {"project_id": "p", "approved": True})
        self.assertTrue(resp["result"]["isError"])
        payload = resp["result"]["structuredContent"]
        self.assertEqual(payload["error"]["code"], "invalid_argument")


class EcritureDistante(unittest.TestCase):
    def test_plan_apply_distant_refuse_sans_approbation_locale(self):
        executor = LocalExecutor(server=None)  # refus avant tout serveur
        with self.assertRaises(RelayError) as ctx:
            executor("plan_apply", {"project_id": "p", "approved": True,
                                    "approval_hash": "sha256:" + "0" * 64})
        self.assertEqual(ctx.exception.code, "local_approval_required")

    def test_action_inconnue_refusee(self):
        executor = LocalExecutor(server=None)
        with self.assertRaises(RelayError) as ctx:
            executor("command_run", {})
        self.assertEqual(ctx.exception.code, "unsupported_action")


class _FakeVaultRunner:
    """Simule secret-tool : capture argv/stdin, aucun vrai trousseau."""

    def __init__(self):
        self.calls = []
        self.stored = {}

    def __call__(self, argv, stdin_text):
        self.calls.append((list(argv), stdin_text))
        if argv[1] == "store":
            self.stored[argv[-1]] = (stdin_text or "").strip()
            return 0, ""
        if argv[1] == "lookup":
            secret = self.stored.get(argv[-1])
            return (0, secret + "\n") if secret else (1, "")
        if argv[1] == "clear":
            return (0, "") if self.stored.pop(argv[-1], None) else (1, "")
        return 1, ""


def _fake_vault(runner):
    return SystemVault(platform="linux", runner=runner,
                       which=lambda _name: "/usr/bin/secret-tool")


class JetonCoffre(unittest.TestCase):
    def test_secret_jamais_dans_argv(self):
        runner = _FakeVaultRunner()
        vault = _fake_vault(runner)
        vault.store("device-token", "jeton-qa-factice")
        for argv, _stdin in runner.calls:
            self.assertNotIn("jeton-qa-factice", " ".join(argv))
        self.assertEqual(vault.load("device-token"), "jeton-qa-factice")

    def test_sans_coffre_fail_closed_pas_de_repli_fichier(self):
        vault = SystemVault(platform="linux", runner=_FakeVaultRunner(),
                            which=lambda _name: None)
        self.assertIsNone(vault.backend_name())
        with self.assertRaises(VaultError) as ctx:
            vault.store("device-token", "jeton-qa-factice")
        self.assertEqual(ctx.exception.code, "vault_unavailable")

    def test_pair_ne_renvoie_ni_jeton_ni_code_et_etat_sans_secret(self):
        runner = _FakeVaultRunner()
        with tempfile.TemporaryDirectory() as tmp:
            service = RelayService(
                tmp, vault=_fake_vault(runner),
                claim_fn=lambda code, device_name=None: {
                    "device_id": "yc_qa", "device_token": "jeton-qa-factice"})
            result = service.pair("CODE-QA-FACTICE")
            # Contrat L2 (relay_service.pair) : statut + device_id +
            # liaison sujet (booléen + empreinte courte ou None),
            # jamais le jeton ni le code.
            self.assertEqual(result, {"status": "paired",
                                      "device_id": "yc_qa",
                                      "subject_bound": False,
                                      "subject_fingerprint": None})
            state = Path(tmp, "quantum-connection.json").read_text()
            self.assertNotIn("jeton-qa-factice", state)
            self.assertNotIn("CODE-QA-FACTICE", state)
            self.assertNotIn("jeton-qa-factice",
                             json.dumps(service.status()))

    def test_unpair_local_honnete_revocation_serveur_non_faite(self):
        # Verrouille l'état réel au 2026-12-21 : unpair efface le coffre
        # local mais ne révoque PAS côté serveur (aucun outil
        # yourcut.device_revoke). Quand la révocation serveur existera,
        # ce test devra être mis à jour avec sa preuve.
        runner = _FakeVaultRunner()
        with tempfile.TemporaryDirectory() as tmp:
            service = RelayService(
                tmp, vault=_fake_vault(runner),
                claim_fn=lambda code, device_name=None: {
                    "device_id": "yc_qa", "device_token": "jeton-qa-factice"})
            service.pair("CODE-QA-FACTICE")
            result = service.unpair()
            self.assertTrue(result["vault_entry_removed"])
            self.assertEqual(result["server_revocation"],
                             "not_performed_local_only")
            self.assertFalse(service.status()["paired"])


class ConfinementAsset(unittest.TestCase):
    def test_idor_autre_projet_et_revoque_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "photo.png"
            src.write_bytes(PNG)
            registry = AssetRegistry(base / "projet.yourcut")
            asset = registry.import_asset(
                src, project_id="yc_projet1",
                approval=ImportApproval.by_user())
            with self.assertRaises(AssetError):
                registry.get(asset.asset_id, project_id="yc_autre_projet")
            registry.revoke(asset.asset_id, project_id="yc_projet1")
            with self.assertRaises(AssetError):
                registry.resolve_for_engine(asset.asset_id,
                                            project_id="yc_projet1")
            public = json.dumps(asset.to_public_dict())
            self.assertNotIn(str(base), public)


if __name__ == "__main__":
    unittest.main()
