"""Vague2 agent-13 — sondes disjointes relais/cloud (lecture seule).

Ne touche aucun fichier partagé. Lancer depuis la racine du dépôt :
    python3 -m unittest docs.catalogue.agents-20261223.test_vague2_agent13_relais_cloud
ou directement :
    python3 docs/catalogue/agents-20261223/test_vague2_agent13_relais_cloud.py

Les écarts connus sont en ``expectedFailure`` : le jour où ils sont
corrigés, le test devient « unexpected success » et force la mise à
jour du rapport vague2-agent-13-relais-cloud.md.
"""
import http.client
import pathlib
import re
import sys
import tempfile
import threading
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from yourcut.mcp import cloud_relay, relay  # noqa: E402
from yourcut.mcp.scopes import TOOL_SCOPES  # noqa: E402


class CapacitesAnnoncees(unittest.TestCase):
    def test_capacites_derivees_des_scopes_sans_doublon(self):
        attendu = [n.removeprefix("yourcut.") for n in TOOL_SCOPES]
        self.assertEqual(relay.CAPABILITIES, attendu)
        self.assertEqual(len(relay.CAPABILITIES), len(set(relay.CAPABILITIES)))

    def test_compte_actuel_83_38_lecture_45_ecriture(self):
        # Chiffre figé volontairement : tout changement doit être
        # répercuté dans les docs connexion (voir écart 74 ci-dessous).
        self.assertEqual(len(TOOL_SCOPES), 83)
        scopes = list(TOOL_SCOPES.values())
        self.assertEqual(scopes.count("quantum:yourcut:read"), 38)
        self.assertEqual(scopes.count("quantum:yourcut:write"), 45)

    def test_web_annonce_4_lectures_demo_et_limite_verrouille(self):
        app = (ROOT / "yourcut/web/app.js").read_text(encoding="utf-8")
        bloc = re.search(r"WEB_RELAY_CAPABILITIES = \[(.*?)\]", app, re.S)
        self.assertIsNotNone(bloc)
        caps = re.findall(r'"([a-z_]+)"', bloc.group(1))
        self.assertEqual(
            caps,
            ["project_list", "project_get", "timeline_get", "template_list"],
        )
        index = (ROOT / "yourcut/web/index.html").read_text(encoding="utf-8")
        self.assertIn("verrouillé peut être suspendu (hors ligne après ~90 s)",
                      index)


class SanteCloud(unittest.TestCase):
    def _config(self, tmp):
        return cloud_relay.CloudConfig(
            state_dir=pathlib.Path(tmp) / "state",
            root=pathlib.Path(tmp) / "projects",
        )

    def test_sans_appairage_waiting_pairing_aucun_faux_en_ligne(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = self._config(tmp)
            boot = cloud_relay.bootstrap(config)
            self.assertEqual(boot["status"], "waiting_pairing")
            sante = cloud_relay.health_payload(config, boot, lambda: False)
            self.assertEqual(sante["status"], "waiting_pairing")
            self.assertFalse(sante["paired"])
            self.assertFalse(sante["relay_alive"])
            self.assertIsNone(sante["device_id"])

    @unittest.expectedFailure
    def test_heartbeat_age_renseigne_quand_relais_vivant(self):
        # Écart connu : heartbeat.json n'est écrit qu'au retour de
        # poll_loop (erreur/max_cycles), jamais pendant la boucle
        # normale sans borne -> heartbeat_age_s reste null en ligne.
        with tempfile.TemporaryDirectory() as tmp:
            config = self._config(tmp)
            boot = {"status": "paired", "device_id": "dev-test",
                    "error": None}
            sante = cloud_relay.health_payload(config, boot, lambda: True)
            self.assertEqual(sante["status"], "online")
            self.assertIsNotNone(sante["heartbeat_age_s"])

    @unittest.expectedFailure
    def test_head_health_repond_comme_get(self):
        # Écart connu : le handler ne définit que do_GET, HEAD -> 501
        # (vérifié live sur Render le 2026-12-23). Certains pingers
        # de santé utilisent HEAD.
        with tempfile.TemporaryDirectory() as tmp:
            config = self._config(tmp)
            boot = {"status": "waiting_pairing", "device_id": None,
                    "error": None}
            handler = cloud_relay._handler(config, boot, lambda: False)
            from http.server import ThreadingHTTPServer
            serveur = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            fil = threading.Thread(target=serveur.serve_forever,
                                   daemon=True)
            fil.start()
            try:
                conn = http.client.HTTPConnection(
                    "127.0.0.1", serveur.server_address[1], timeout=5)
                conn.request("HEAD", "/health")
                reponse = conn.getresponse()
                reponse.read()
                self.assertEqual(reponse.status, 200)
            finally:
                serveur.shutdown()
                serveur.server_close()


class DocsConnexion(unittest.TestCase):
    @unittest.expectedFailure
    def test_docs_connexion_sans_chiffre_perime_74(self):
        # Écart connu (agent-10, toujours vrai en vague 2) : les deux
        # docs connexion annoncent 74 capacités, le réel est 83.
        for relatif in ("docs/connexion/relais-toujours-actif.md",
                        "docs/connexion/yourcut-cloud-sans-machine.md"):
            texte = (ROOT / relatif).read_text(encoding="utf-8")
            self.assertNotIn("74 capacités", texte, relatif)


if __name__ == "__main__":
    unittest.main(verbosity=2)
