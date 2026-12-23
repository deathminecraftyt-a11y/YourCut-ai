"""YourCut cloud : relais toujours en ligne sans machine personnelle.

Même principe que Wiki-AI (backend hébergé, rien à garder allumé
chez soi), adapté à YourCut : le moteur de montage est un processus
Python (zéro dépendance) + ffmpeg, donc il tourne dans un petit
conteneur hébergé gratuit (Render Free, voir ``render.yaml`` et
``docs/connexion/yourcut-cloud-sans-machine.md``) au lieu de la
machine Muse / du téléphone.

Ce processus fait deux choses, rien d'autre :

1. **Santé HTTP** sur ``$PORT`` (``GET /health``) : l'hébergeur
   gratuit exige un port HTTP pour garder le service « web »
   vivant, et un ping externe régulier (< 15 min sur Render Free)
   empêche la mise en veille. La réponse ne contient aucun secret.
2. **Relais YourCut** : supervise ``relay_daemon supervise``
   (poll sortant vers le MCP Quantum unique, capacités réelles,
   approbations inchangées). Aucun port entrant pour les commandes.

Appairage sans jamais mettre de secret dans le dépôt/chat/logs —
l'une de ces deux voies, via les secrets de l'hébergeur :

- ``YOURCUT_PAIRING_CODE`` : code à usage unique émis par
  ``yourcut.pairing_start`` (10 min). Au premier démarrage le
  conteneur s'appaire tout seul ; ensuite **retirer** la variable
  et la remplacer par la voie ci-dessous, car le disque gratuit est
  éphémère (état perdu au redéploiement).
- ``YOURCUT_DEVICE_ID`` + ``YOURCUT_DEVICE_TOKEN`` : appareil déjà
  appairé, réinjecté à chaque démarrage (``adopt_device``). C'est
  la voie durable sur disque éphémère.

Sans appairage, le service reste honnêtement en
``waiting_pairing`` : santé HTTP OK, aucun faux « en ligne » côté
MCP, instructions dans les journaux (sans secret).

Limites honnêtes du gratuit (détaillées dans la doc) : CPU/RAM
faibles (lectures/plans OK, rendu vidéo lourd lent voire OOM),
disque éphémère (projets cloud perdus au redéploiement tant que la
synchro stockage n'est pas branchée), veille si plus aucun ping.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Mapping, Optional

from yourcut.core.terminal_text import sanitize_terminal_text
from yourcut.mcp.relay import RelayError
from yourcut.mcp.relay_daemon import FileVault
from yourcut.mcp.relay_service import RelayService

__all__ = ["CloudConfig", "bootstrap", "health_payload", "main"]


def _log(message: str) -> None:
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    print(f"{stamp} yourcut-cloud {sanitize_terminal_text(message)}",
          flush=True)


@dataclass(frozen=True)
class CloudConfig:
    port: int = 7860
    state_dir: Path = Path("/tmp/yourcut-cloud/state")
    root: Path = Path("/tmp/yourcut-cloud/projects")
    device_name: str = "YourCut (cloud)"
    device_id: Optional[str] = None
    device_token: Optional[str] = None
    pairing_code: Optional[str] = None
    relay_enabled: bool = True

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "CloudConfig":
        def clean(name: str) -> Optional[str]:
            value = (env.get(name) or "").strip()
            return value or None

        try:
            port = int(env.get("PORT") or "7860")
        except ValueError:
            port = 7860
        base = Path(env.get("YOURCUT_CLOUD_HOME") or "/tmp/yourcut-cloud")
        return cls(
            port=port,
            state_dir=Path(env.get("YOURCUT_CLOUD_STATE_DIR")
                           or base / "state"),
            root=Path(env.get("YOURCUT_CLOUD_ROOT") or base / "projects"),
            device_name=clean("YOURCUT_DEVICE_NAME") or "YourCut (cloud)",
            device_id=clean("YOURCUT_DEVICE_ID"),
            device_token=clean("YOURCUT_DEVICE_TOKEN"),
            pairing_code=clean("YOURCUT_PAIRING_CODE"),
            relay_enabled=(env.get("YOURCUT_CLOUD_RELAY") or "on")
            .strip().lower() not in ("off", "0", "false", "no"),
        )


def _service(config: CloudConfig) -> RelayService:
    config.state_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(config.state_dir, 0o700)
    return RelayService(config.state_dir,
                        vault=FileVault(config.state_dir))


def bootstrap(config: CloudConfig,
              service: Optional[RelayService] = None) -> dict:
    """Appaire/adopte l'appareil cloud si possible. Sans secret retourné.

    Retourne ``{"status": "paired"|"adopted"|"waiting_pairing"|
    "pairing_failed", "device_id": ...|None, "error": code|None}``.
    """
    service = service or _service(config)
    status = service.status()
    if status["paired"] and not (
            config.device_id
            and config.device_id != status["device_id"]):
        return {"status": "paired", "device_id": status["device_id"],
                "error": None}
    # Secrets pointant un autre appareil que l'état local :
    # adopt_device refusera honnêtement (already_paired).
    if config.device_id and config.device_token:
        try:
            result = service.adopt_device(config.device_id,
                                          config.device_token)
        except RelayError as exc:
            return {"status": "pairing_failed", "device_id": None,
                    "error": exc.code}
        return {"status": "adopted", "device_id": result["device_id"],
                "error": None}
    if config.pairing_code:
        try:
            result = service.pair(config.pairing_code,
                                  device_name=config.device_name)
        except RelayError as exc:
            # Code expiré/usage unique déjà consommé : honnête, on
            # attend un nouveau code (variable à mettre à jour).
            return {"status": "pairing_failed", "device_id": None,
                    "error": exc.code}
        return {"status": "paired", "device_id": result["device_id"],
                "error": None}
    return {"status": "waiting_pairing", "device_id": None,
            "error": None}


def health_payload(config: CloudConfig, boot: Mapping,
                   relay_alive: Callable[[], bool]) -> dict:
    """Santé publique sans secret (device_id est non secret)."""
    heartbeat_age = None
    heartbeat = config.state_dir / "heartbeat.json"
    try:
        # Vague 10 : l'horodatage `at` écrit par le relais fait foi
        # (le mtime peut être touché par une copie) ; repli mtime si
        # le contenu est illisible. Âge jamais négatif, jamais inventé :
        # fichier absent = None honnête.
        stamp = None
        try:
            data = json.loads(heartbeat.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(
                    data.get("at"), (int, float)):
                stamp = float(data["at"])
        except (OSError, ValueError):
            stamp = None
        if stamp is None:
            stamp = heartbeat.stat().st_mtime
        heartbeat_age = max(0, int(time.time() - stamp))
    except OSError:
        heartbeat_age = None
    paired = boot.get("status") in ("paired", "adopted")
    return {
        "service": "yourcut-cloud",
        "status": "online" if paired and relay_alive() else boot.get("status"),
        "paired": paired,
        "device_id": boot.get("device_id"),
        "relay_alive": bool(relay_alive()),
        "heartbeat_age_s": heartbeat_age,
        "error": boot.get("error"),
    }


def _handler(config: CloudConfig, boot: Mapping,
             relay_alive: Callable[[], bool]):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 (API http.server)
            if self.path.split("?", 1)[0] not in ("/", "/health"):
                self.send_response(404)
                self.end_headers()
                return
            body = json.dumps(
                health_payload(config, boot, relay_alive)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):  # pings fréquents : pas de spam
            pass

    return Handler


def _relay_command(config: CloudConfig) -> list[str]:
    return [sys.executable, "-m", "yourcut.mcp.relay_daemon",
            "--state-dir", str(config.state_dir),
            "--root", str(config.root), "--vault", "file",
            "supervise", "--init-if-empty"]


def main(argv: Optional[list[str]] = None) -> int:
    config = CloudConfig.from_env(os.environ)
    config.root.mkdir(parents=True, exist_ok=True)
    boot = bootstrap(config)
    if boot["status"] in ("paired", "adopted"):
        _log(f"appareil cloud prêt device_id={boot['device_id']} "
             f"({boot['status']})")
    elif boot["status"] == "pairing_failed":
        _log(f"appairage échoué code={boot['error']} : émettre un "
             "nouveau code via yourcut.pairing_start, mettre à jour "
             "le secret YOURCUT_PAIRING_CODE, redéployer")
    else:
        _log("en attente d'appairage : définir le secret "
             "YOURCUT_PAIRING_CODE (code yourcut.pairing_start, "
             "10 min) ou YOURCUT_DEVICE_ID + YOURCUT_DEVICE_TOKEN")

    child: dict[str, Optional[subprocess.Popen]] = {"proc": None}

    def relay_alive() -> bool:
        proc = child["proc"]
        return proc is not None and proc.poll() is None

    server = ThreadingHTTPServer(
        ("0.0.0.0", config.port), _handler(config, boot, relay_alive))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _log(f"santé HTTP sur le port {config.port} (/health)")

    stopping = {"flag": False}

    def _stop(signum, frame):
        stopping["flag"] = True
        _log(f"signal {signum} : arrêt")
        proc = child["proc"]
        if proc is not None and proc.poll() is None:
            proc.terminate()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    if not config.relay_enabled or boot["status"] not in ("paired",
                                                          "adopted"):
        # Santé seule : l'hébergeur voit le service, le MCP ne voit
        # aucun faux appareil en ligne.
        while not stopping["flag"]:
            time.sleep(1)
        server.shutdown()
        return 0

    env = dict(os.environ)
    package_parent = str(Path(__file__).resolve().parents[2])
    env["PYTHONPATH"] = package_parent + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    backoff = 2.0
    while not stopping["flag"]:
        child["proc"] = subprocess.Popen(_relay_command(config), env=env)
        started = time.time()
        rc = child["proc"].wait()
        if stopping["flag"]:
            break
        if time.time() - started > 120:
            backoff = 2.0
        _log(f"relais terminé code={rc} : relance dans {backoff:.0f}s")
        time.sleep(backoff)
        backoff = min(backoff * 2, 60.0)
    server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
