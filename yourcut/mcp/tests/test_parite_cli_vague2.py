"""Parité CLI locale / MCP local / manifeste / relais (vague 2, agent 09).

Lancer : python3 -m unittest yourcut.mcp.tests.test_parite_cli_vague2 -v

Diff prouvé par exécution, pas par lecture de doc : catalogue CLI
(``command_catalog()`` + sous-processus ``python3 -m yourcut.cli
--json catalog``), serveur MCP local via son vrai JSON-RPC
``tools/list`` en processus, manifeste
``docs/mcp-quantum/manifeste.json``, capacités relais et table des
scopes. Aucun réseau, aucun push, fichiers partagés CLI non touchés.

Compteurs au 2026-12-23 (rapport vague2-agent-09-parite-cli.md) :
72 cœur gelé + 57 branchés hors cœur = 129 dispatchables partout en
local (92 au 2026-12-23 + 25 audit MCP 2026-12-26 : collab, marketplace,
plugin, système, surfaces CLI communauté/stock/sources) ;
+ 7 méta du MCP Quantum = 124 ``yourcut.*`` après déploiement. Les compteurs 77/83 sont périmés : ils ne doivent
plus servir d'attendu nulle part.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from yourcut.cli.main import command_catalog
from yourcut.mcp import registry, relay, scopes
from yourcut.mcp.server import McpServer

REPO = Path(__file__).resolve().parents[3]
MANIFESTE = REPO / "docs" / "mcp-quantum" / "manifeste.json"

READ = "quantum:yourcut:read"
WRITE = "quantum:yourcut:write"

# Les 7 méta du MCP Quantum live (agent-07, guide v1.24.0) : présents
# côté Quantum (``quantum yourcut <kebab>`` via cli.run), absents de
# toutes les surfaces locales. C'est LE seul écart MCP -> CLI locale.
META_QUANTUM = {
    "yourcut.status": "status",
    "yourcut.capabilities": "capabilities",
    "yourcut.device_status": "device-status",
    "yourcut.pairing_start": "pairing-start",
    "yourcut.pairing_status": "pairing-status",
    "yourcut.device_revoke": "device-revoke",
    "yourcut.command_status": "command-status",
}

# Les 6 outils qui ont fait passer le compteur de 77 à 83.
AUDIO_HORS_COEUR = {
    "yourcut.audio_session_create", "yourcut.audio_session_get",
    "yourcut.audio_session_update", "yourcut.audio_plugin_list",
    "yourcut.audio_command_list", "yourcut.audio_bounce_create",
}


def _tools_list(scope):
    """Vrai tools/list JSON-RPC du serveur local, en processus."""
    with tempfile.TemporaryDirectory() as root:
        server = McpServer(root, scopes=(scope,))
        try:
            server.handle({
                "jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-06-18",
                           "capabilities": {},
                           "clientInfo": {"name": "test-parite",
                                          "version": "0"}}})
            server.handle({"jsonrpc": "2.0",
                           "method": "notifications/initialized"})
            reponse = server.handle({"jsonrpc": "2.0", "id": 2,
                                     "method": "tools/list"})
        finally:
            server.close()
    return reponse["result"]["tools"]


class PariteCliVague2Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = command_catalog()
        cls.cli = {e["tool"]: e for e in cls.catalog}
        cls.mcp_write = {t["name"]: t for t in _tools_list(WRITE)}
        cls.mcp_read = {t["name"]: t for t in _tools_list(READ)}
        cls.manifeste = json.loads(MANIFESTE.read_text(encoding="utf-8"))
        cls.man = {t["name"]: t for t in cls.manifeste["tools"]}
        cls.relais = {"yourcut." + c for c in relay.CAPABILITIES}
        cls.registre_branche = {
            e.nom_complet for e in registry.ENTREES if e.statut == "branche"}

    def test_compteurs_77_92_99(self):
        attendu = 72 + len(registry.BRANCHES_HORS_COEUR)
        # Instantané daté : si ce 129 bouge, mettre à jour le rapport
        # et régénérer le manifeste dans le même lot (médias/timeline 2026-12-27 : 127 -> 129).
        self.assertEqual(attendu, 169)
        self.assertEqual(len(self.cli), attendu)
        self.assertEqual(len(self.cli) - 77,
                         len(AUDIO_HORS_COEUR) + 2 + 3 + 2 + 2 + 25 + 10 + 2 + 38 + 2)
        # + text + proxy + multicam + Lottie + 25 audit + 10 modes + 2 médias/timeline + 38 vague50 2026-12-27
        self.assertTrue(AUDIO_HORS_COEUR <= set(self.cli))
        self.assertEqual(
            {e.nom_complet for e in registry.ENTREES
             if e.zone == "hors_audio"}, AUDIO_HORS_COEUR)
        # 176 = 169 dispatch + 7 méta Quantum, disjoints.
        self.assertEqual(len(META_QUANTUM), 7)
        self.assertEqual(len(self.cli) + len(META_QUANTUM), 176)
        self.assertFalse(set(META_QUANTUM) & set(self.cli))

    def test_ensembles_identiques_toutes_surfaces_locales(self):
        surfaces = {
            "cli": set(self.cli),
            "mcp_local_write": set(self.mcp_write),
            "manifeste": set(self.man),
            "relais": self.relais,
            "scopes": set(scopes.TOOL_SCOPES),
            "registre_branche": self.registre_branche,
        }
        reference = surfaces["cli"]
        for nom, ensemble in surfaces.items():
            with self.subTest(surface=nom):
                self.assertEqual(sorted(ensemble - reference), [])
                self.assertEqual(sorted(reference - ensemble), [])
        # Aucun doublon masqué par les dict/set ci-dessus.
        self.assertEqual(len(self.catalog), len(self.cli))
        self.assertEqual(len(self.manifeste["tools"]), len(self.man))
        self.assertEqual(len(relay.CAPABILITIES), len(self.relais))

    def test_scopes_identiques_par_outil(self):
        for nom, entree in self.cli.items():
            with self.subTest(outil=nom):
                self.assertEqual(entree["scope"], scopes.TOOL_SCOPES[nom])
                self.assertEqual(entree["scope"], self.man[nom]["scope"])
                self.assertEqual(
                    entree["scope"],
                    self.mcp_write[nom]["_meta"]["quantum/scope"])
                self.assertEqual(
                    entree["scope"] == READ,
                    self.mcp_write[nom]["annotations"]["readOnlyHint"])
                self.assertEqual(entree["status"], "branche")
                self.assertEqual(
                    entree["status"],
                    self.man[nom]["registry"]["statut"])
        self.assertEqual(Counter(e["scope"] for e in self.catalog),
                         Counter({READ: 69, WRITE: 100}))
        self.assertEqual(self.manifeste["counts"]["tools_exposed"], 169)
        self.assertEqual(self.manifeste["counts"]["by_scope"],
                         {READ: 69, WRITE: 100})

    def test_visibilite_par_scope_defaut(self):
        # Piège n°1 (agent-07) : sans scope write, on ne voit que les
        # 63 lecture — parité de surface, pas de visibilité par défaut.
        attendus_read = {n for n, e in self.cli.items()
                         if e["scope"] == READ}
        self.assertEqual(set(self.mcp_read), attendus_read)
        self.assertEqual(len(self.mcp_read), 69)

    def test_meta_quantum_absents_partout_en_local(self):
        for meta, kebab in META_QUANTUM.items():
            with self.subTest(meta=meta):
                self.assertEqual(
                    kebab, meta.removeprefix("yourcut.").replace("_", "-"))
                self.assertNotIn(meta, self.cli)
                self.assertNotIn(meta, self.mcp_write)
                self.assertNotIn(meta, self.man)
                self.assertNotIn(meta, self.relais)
                self.assertNotIn(meta, scopes.TOOL_SCOPES)

    def test_exclus_17_sans_cli_ni_mcp(self):
        exclus = {e["name"] for e in self.manifeste["excluded_not_exposed"]}
        candidats = {e.nom_complet for e in registry.ENTREES
                     if e.statut == "candidat_hors_coeur"}
        self.assertEqual(len(exclus), 0)  # audit 2026-12-26 : les 17 candidats sont branchés
        self.assertEqual(exclus, candidats)
        self.assertFalse(exclus & set(self.cli))
        self.assertFalse(exclus & set(self.mcp_write))

    def test_usage_cli_forme_reelle(self):
        # Exceptions de forme : groupes réservés par une commande CLI
        # propre (music, community, stock) passent par ``call``.
        forme_call = {e["tool"] for e in self.catalog
                      if e["usage"].startswith("yourcut call ")}
        self.assertEqual(forme_call, {
            "yourcut.music_analyze", "yourcut.community_item_list",
            "yourcut.community_item_get", "yourcut.stock_search",
            "yourcut.stock_import_create"})
        for entree in self.catalog:
            if entree["tool"] in forme_call:
                continue
            self.assertEqual(
                entree["usage"],
                f"yourcut {entree['group']} {entree['command']}"
                " --args '{}'")

    def test_cli_sous_processus_catalogue_json(self):
        proc = subprocess.run(
            [sys.executable, "-m", "yourcut.cli", "--json", "catalog"],
            capture_output=True, text=True, timeout=120, cwd=REPO)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        entrees = payload["catalog"] if isinstance(payload, dict) else payload
        self.assertEqual({e["tool"] for e in entrees}, set(self.cli))


if __name__ == "__main__":
    unittest.main()
