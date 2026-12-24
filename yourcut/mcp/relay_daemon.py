"""Relais YourCut toujours actif (machine toujours allumée).

Pourquoi ce module : une PWA navigateur ne garantit pas le fond
écran verrouillé (iOS surtout, Android tue les onglets). La voie
fiable pour que Claude / le MCP Quantum unique voie un appareil
YourCut **en ligne** avec ses capacités annoncées et que
``yourcut.project_list`` réponde, c'est ce processus sur une machine
toujours allumée (machine Muse, serveur maison…) : il s'appaire une
fois au compte Quantum, puis poll le relais sortant toutes les
quelques secondes (heartbeat = poll, en ligne serveur < 90 s),
annonce les capacités réelles du moteur local
(``relay.CAPABILITIES``, dérivées de la table des scopes) et exécute
les commandes via ``LocalExecutor`` / ``McpServer`` local, qui reste
seul juge des scopes et des approbations plan/enhanced. Aucun port
entrant, aucun deuxième MCP à connecter : l'utilisateur connecte
seulement https://quantum-mcp-nlox.vercel.app/mcp.

Usage :

    yourcut-relay pair --device-name "YourCut (machine Muse)"
        # code d'appairage lu sur stdin (jamais en argv, jamais journalisé)
    yourcut-relay run --root ~/workspace/yourcut-projects
    yourcut-relay supervise --root ~/workspace/yourcut-projects
        # relance run en boucle avec backoff (pas de systemd requis)
    yourcut-relay status

Jeton d'appareil : coffre système si disponible (``system_vault``),
sinon fichier 0600 dans le dossier d'état 0700 (machine headless
sans Secret Service, ex. VM Muse) — jamais dans le dépôt, le chat,
argv ou les journaux. Le choix du coffre est explicite dans
``status`` (``vault_backend``), jamais silencieux.

Écritures : scope ``quantum:yourcut:write`` par défaut pour la
session locale du relais, car les approbations plan/enhanced sont
enforced par le serveur local (premier appel = demande déposée,
exécution seulement après approbation locale exacte) ;
``--read-only`` restreint aux lectures (les écritures dispatchées
refuseront honnêtement ``missing_scope``).
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from yourcut.core.terminal_text import sanitize_terminal_text
from yourcut.mcp.relay import RelayError, sanitized_relay_warnings
from yourcut.mcp.relay_service import LocalExecutor, RelayService
from yourcut.mcp.scopes import SCOPE_READ, SCOPE_WRITE
from yourcut.mcp.system_vault import VaultError, default_vault

__all__ = ["FileVault", "choose_vault", "ensure_root", "main"]


def _heartbeat_payload(stats: dict, cycles: int, device_id, now: float) -> dict:
    """Payload heartbeat.json : compteurs + motif allowlisté (F3).

    Le motif est re-assaini ici aussi : heartbeat.json est lu par le
    statut/health, un motif inventé ne doit jamais y entrer. Clés
    warning absentes quand aucun motif — les lecteurs existants ne
    voient aucun changement dans le cas nominal.
    """
    payload = {
        "at": int(now),
        "cycles": cycles + int(stats.get("cycles", 0)),
        "done": stats.get("done", 0),
        "failed": stats.get("failed", 0),
        "errors": stats.get("errors", 0),
        "last_status": stats.get("last_status", "starting"),
        "device_id": device_id,
    }
    warnings = sanitized_relay_warnings(stats)
    if warnings:
        payload["relay_warning"] = warnings[0]
        payload["relay_warnings"] = warnings
    return payload


_DEFAULT_STATE_DIR = Path.home() / ".local" / "state" / "yourcut-relay"
_DEFAULT_ROOT = Path.home() / "workspace" / "yourcut-projects"


def _log(message: str) -> None:
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    print(f"{stamp} yourcut-relay {sanitize_terminal_text(message)}",
          flush=True)


class FileVault:
    """Coffre fichier headless : jeton dans un fichier 0600, dossier 0700.

    Repli explicite quand aucun coffre système n'existe (VM sans
    Secret Service). Même interface que ``SystemVault``. Le secret
    n'apparaît ni dans les erreurs ni dans ``repr``.
    """

    def __init__(self, state_dir: str | Path):
        self._dir = Path(state_dir)

    def backend_name(self) -> str:
        return "file-0600"

    @property
    def _path(self) -> Path:
        return self._dir / "device-token"

    def store(self, account: str, secret: str) -> None:
        if not secret or any(ord(ch) < 0x20 for ch in secret):
            raise VaultError("invalid_secret")
        self._dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self._dir, 0o700)
        tmp = self._path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, secret.encode())
        finally:
            os.close(fd)
        os.replace(tmp, self._path)
        os.chmod(self._path, 0o600)

    def load(self, account: str) -> Optional[str]:
        try:
            value = self._path.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        return value or None

    def delete(self, account: str) -> bool:
        try:
            self._path.unlink()
            return True
        except OSError:
            return False


def choose_vault(state_dir: str | Path, mode: str = "auto"):
    """``auto`` : coffre système si présent, sinon fichier 0600."""
    if mode == "file":
        return FileVault(state_dir)
    system = default_vault()
    if mode == "system":
        return system
    return system if system.backend_name() is not None else FileVault(state_dir)


def ensure_root(root: str | Path, *, init_if_empty: bool = False) -> Path:
    """Racine de bundles ; ``init_if_empty`` crée un vrai projet vide.

    Sans bundle, ``project_list`` répond liste vide (vague 2) :
    pour un relais neuf on crée quand même un bundle réel
    (``create_bundle``) pour que l'IA ait un projet de travail
    dès l'appairage, pas seulement une liste vide.
    """
    root = Path(root).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    has_bundle = (root / "yourcut.json").is_file() or any(
        child.is_dir() and (child / "yourcut.json").is_file()
        for child in root.iterdir())
    if not has_bundle and init_if_empty:
        from yourcut.core.bundle import create_bundle
        create_bundle(root / "relais-claude.yourcut",
                      "YourCut — relais machine Muse")
        _log(f"projet initial créé dans {root}")
    return root


def _service(args) -> RelayService:
    state_dir = Path(args.state_dir).expanduser()
    state_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(state_dir, 0o700)
    return RelayService(state_dir, vault=choose_vault(state_dir, args.vault))


def _cmd_status(args) -> int:
    status = _service(args).status()
    status["state_dir"] = str(Path(args.state_dir).expanduser())
    status["root"] = str(Path(args.root).expanduser())
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0


def _cmd_pair(args) -> int:
    # Code sur stdin uniquement : argv est visible dans ps, le chat
    # et les journaux ne doivent jamais le voir.
    code = sys.stdin.readline().strip()
    if not code:
        print("code d'appairage vide (stdin)", file=sys.stderr)
        return 2
    try:
        result = _service(args).pair(code, device_name=args.device_name)
    except RelayError as exc:
        print(json.dumps({"status": "failed", "code": exc.code}))
        return 1
    print(json.dumps(result))
    return 0


def _cmd_pause_resume(args, action: str) -> int:
    service = _service(args)
    print(json.dumps(getattr(service, action)()))
    return 0


def _cmd_revoke(args) -> int:
    print(json.dumps(_service(args).revoke(force_local=args.force_local)))
    return 0


def _acquire_lock(state_dir: Path):
    """Un seul relais par dossier d'état (flock, libéré à la mort)."""
    handle = open(state_dir / "relay.lock", "a+")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def _cmd_run(args) -> int:
    state_dir = Path(args.state_dir).expanduser()
    state_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(state_dir, 0o700)
    lock = _acquire_lock(state_dir)
    if lock is None:
        _log("déjà en cours (verrou détenu) : sortie")
        return 3
    root = ensure_root(args.root, init_if_empty=args.init_if_empty)
    service = _service(args)
    status = service.status()
    if not status["paired"]:
        _log("non appairé : lancer d'abord `yourcut-relay pair` "
             "(code via yourcut.pairing_start dans le MCP Quantum)")
        lock.close()
        return 2
    if status["paused"]:
        _log("en pause locale : `yourcut-relay resume` pour reprendre")
        lock.close()
        return 2

    from yourcut.mcp.server import McpServer
    scopes = [SCOPE_READ] if args.read_only else [SCOPE_WRITE]
    executor = LocalExecutor(McpServer(root, scopes))
    # Liaison L2 dans la ligne de démarrage (empreinte 12 hex au plus,
    # jamais le hash complet) : non lié = commandes refusées
    # subject_unbound jusqu'au premier refresh, lectures comprises.
    sujet = (f"lié ({status['subject_fingerprint']})"
             if status.get("subject_bound")
             else "non-lié (commandes refusées)")
    _log(f"démarrage device_id={status['device_id']} "
         f"capacités={status['capabilities_count']} "
         f"coffre={status['vault_backend']} root={root} "
         f"poll={args.idle_delay}s sujet={sujet}")

    stopping = {"flag": False}

    def _stop(signum, frame):  # arrêt propre, jamais de faux en-ligne
        stopping["flag"] = True
        _log(f"signal {signum} : arrêt")
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    heartbeat = state_dir / "heartbeat.json"
    cycles = 0
    # Vague 10 : heartbeat honnête pendant le régime normal. Avant,
    # le fichier n'était écrit qu'au retour de poll_loop (jamais en
    # ligne) : heartbeat_age_s côté statut/health restait nul ou
    # périmé alors que l'appareil pollait. Écriture atomique
    # (tmp + replace), throttlée à 5 s, dès le démarrage.
    hb_state = {"last_write": 0.0}

    def _write_heartbeat(stats: dict, *, force: bool = False) -> None:
        now = time.time()
        if not force and now - hb_state["last_write"] < 5.0:
            return
        hb_state["last_write"] = now
        tmp = heartbeat.with_suffix(".json.tmp")
        try:
            tmp.write_text(json.dumps(_heartbeat_payload(
                stats, cycles, status["device_id"], now)),
                encoding="utf-8")
            os.replace(tmp, heartbeat)
        except OSError:
            pass  # best-effort : ne jamais tuer le relais pour ça

    _write_heartbeat({}, force=True)
    while not stopping["flag"]:
        try:
            result = service.poll_loop(
                executor, max_cycles=args.max_cycles,
                idle_delay_s=args.idle_delay, max_backoff_s=60.0,
                on_cycle=_write_heartbeat)
        except KeyboardInterrupt:
            break
        except RelayError as exc:
            _log(f"arrêt typé code={exc.code}")
            return 1 if exc.code not in ("relay_paused",) else 2
        _write_heartbeat(result, force=True)
        cycles += result["cycles"]
        if args.max_cycles is not None:
            _log(f"cycles={result['cycles']} done={result['done']} "
                 f"failed={result['failed']} errors={result['errors']}")
            return 0
        # poll_loop sans borne ne revient que sur erreur typée :
        # boucle de reprise avec petite pause anti-boucle-sèche.
        time.sleep(2)
    return 0


def _cmd_supervise(args) -> int:
    """Relance ``run`` en boucle (backoff 2→60 s), logs hérités.

    Pour les machines sans systemd utilisateur ni cron (VM Muse).
    Sortie propre sur SIGTERM/SIGINT ; un code 2/3 de ``run``
    (non appairé, pause, déjà en cours) arrête le superviseur au
    lieu de boucler pour rien.
    """
    backoff = 2.0
    child: Optional[subprocess.Popen] = None

    def _stop(signum, frame):
        _log(f"superviseur signal {signum} : arrêt")
        if child is not None and child.poll() is None:
            child.terminate()
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    while True:
        cmd = [sys.executable, "-m", "yourcut.mcp.relay_daemon",
               "--state-dir", args.state_dir, "--root", args.root,
               "--vault", args.vault, "run",
               "--idle-delay", str(args.idle_delay)]
        if args.read_only:
            cmd.append("--read-only")
        if args.init_if_empty:
            cmd.append("--init-if-empty")
        started = time.time()
        # L'enfant doit trouver le paquet quel que soit le cwd du
        # superviseur (relance après redémarrage, cron, systemd).
        env = dict(os.environ)
        package_parent = str(Path(__file__).resolve().parents[2])
        env["PYTHONPATH"] = package_parent + (
            os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        child = subprocess.Popen(cmd, env=env)
        try:
            rc = child.wait()
        except KeyboardInterrupt:
            return 0
        if rc in (2, 3):
            _log(f"run code={rc} (non appairé/pause/déjà actif) : "
                 "superviseur arrêté, corriger puis relancer")
            return rc
        if time.time() - started > 120:
            backoff = 2.0
        _log(f"run terminé code={rc} : relance dans {backoff:.0f}s")
        try:
            time.sleep(backoff)
        except KeyboardInterrupt:
            return 0
        backoff = min(backoff * 2, 60.0)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="yourcut-relay",
        description="Relais YourCut toujours actif vers le MCP "
                    "Quantum unique (poll sortant, capacités réelles).")
    parser.add_argument("--state-dir", default=str(_DEFAULT_STATE_DIR),
                        help="État + jeton (défaut ~/.local/state/yourcut-relay)")
    parser.add_argument("--root", default=str(_DEFAULT_ROOT),
                        help="Racine des bundles *.yourcut")
    parser.add_argument("--vault", choices=("auto", "system", "file"),
                        default="auto",
                        help="Coffre du jeton : système si dispo, "
                             "sinon fichier 0600 (auto)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_pair = sub.add_parser("pair", help="Appairer (code lu sur stdin)")
    p_pair.add_argument("--device-name",
                        default="YourCut (machine toujours allumée)")
    sub.add_parser("status", help="État sans secret")
    sub.add_parser("pause", help="Pause locale (plus aucun poll)")
    sub.add_parser("resume", help="Reprendre après pause")
    p_revoke = sub.add_parser("revoke", help="Révoquer côté serveur")
    p_revoke.add_argument("--force-local", action="store_true",
                          help="Effacer localement même sans réponse serveur")
    for name, help_text in (("run", "Poller en continu"),
                            ("supervise", "run + relance auto")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--idle-delay", type=float, default=3.0,
                       help="Secondes entre polls à vide (défaut 3, "
                            "en ligne serveur < 90 s)")
        p.add_argument("--read-only", action="store_true",
                       help="Session locale lecture seule")
        p.add_argument("--init-if-empty", action="store_true",
                       help="Créer un projet réel si la racine est vide")
        if name == "run":
            p.add_argument("--max-cycles", type=int, default=None,
                           help="Borne de cycles (tests/preuve)")

    args = parser.parse_args(argv)
    # Les options globales sont aussi acceptées après la sous-commande
    # par les appels supervise -> run : argparse les a déjà lues avant.
    if args.command == "pair":
        return _cmd_pair(args)
    if args.command == "status":
        return _cmd_status(args)
    if args.command in ("pause", "resume"):
        return _cmd_pause_resume(args, args.command)
    if args.command == "revoke":
        return _cmd_revoke(args)
    if args.command == "run":
        return _cmd_run(args)
    return _cmd_supervise(args)


if __name__ == "__main__":
    raise SystemExit(main())
