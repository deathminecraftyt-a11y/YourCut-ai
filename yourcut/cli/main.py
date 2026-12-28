"""CLI locale ``yourcut`` — harness agent-native façon CLI-Anything.

Méthode reprise de CLI-Anything (HKUDS, Apache-2.0) : analyser le
code source, exposer les opérations réelles en commandes structurées,
sortie ``--json`` stable pour les IA, REPL, ``SKILL.md`` généré depuis
le registre, tests. Aucun code CLI-Anything copié : harness écrit sur
le backend réel YourCut (``yourcut.mcp.server.McpServer`` en processus).

Contraintes YourCut (audit 2026-12-21) :
- jamais de ``command_run`` brut ni d'outils ``ui_*`` Craft ;
- mutations uniquement via les outils typés ``yourcut.*`` du registre
  gelé (cœur 72), plan → approbation humaine hors CLI d'appel →
  apply ; l'approbation affiche le contenu exact (délégué à
  ``yourcut.mcp.approve``) ;
- scopes au lancement, défaut lecture seule ;
- la CLI est un complément local, pas un deuxième serveur : à terme
  les mêmes outils vivent dans le MCP Quantum unique.

Session et plans (P1-6, 2026-12-22) : un plan déposé dans
``<root>/.yourcut-mcp/pending/`` survit au processus qui l'a créé —
``plan_preview`` one-shot → approbation humaine (``yourcut approve``,
hash exact) → outil d'écriture one-shot fonctionnent en trois
processus séparés, dans la fenêtre d'expiration du plan (10 min),
hash recalculé à la réhydratation (fichier altéré/symlink/rejeu
refusés). Les jobs, eux, vivent en mémoire du serveur local : un job
lancé en one-shot meurt avec le processus, sauf ``--wait
<secondes>`` qui attend sa fin ; la session persistante
(``yourcut session``, JSONL ; ``repl`` idem) reste la voie confort
pour enchaîner montage + suivi de jobs sur un seul serveur.

Codes de retour : 0 ok, 1 refus/erreur outil, 2 usage, 141 sortie
pipée fermée par le lecteur (``| head``) sans traceback.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any, Optional

from yourcut.core.terminal_text import sanitize_terminal_text
from yourcut.mcp import registry
from yourcut.mcp.guard import is_raw_dispatch_name
from yourcut.mcp.scopes import SCOPE_READ, ScopeError, validate_scopes

__all__ = ["main", "call_tool", "list_tools", "skill_markdown",
           "command_catalog", "CliSession", "VERSION"]

#: Version du paquet CLI (alignée sur ``pyproject.toml`` et sur
#: ``SERVER_VERSION`` du serveur MCP local).
VERSION = "0.2.0"

#: Commandes CLI propres : un groupe d'outils du même nom ne peut pas
#: être exposé en ``yourcut <groupe> <action>`` (collision argparse).
COMMANDES_RESERVEES = frozenset({
    "tools", "call", "registry", "approve", "catalog", "skill",
    "repl", "session", "community", "account", "import", "music",
    "scenes", "sources", "stock", "library", "help"})

_JOB_TERMINAL = frozenset({"succeeded", "failed", "cancelled"})

# anyOf source exactement une (music_analyze / asset_scene_list) :
# émis par le registre partagé (registry_tools) depuis
# l'intégration vague 2 — le shim CLI de l'agent 04 est retiré,
# tools list/show annoncent le schéma du serveur tel quel.


def _server(root: str, scopes: list[str]):
    from yourcut.mcp.server import McpServer

    server = McpServer(root, scopes)
    server.handle({
        "jsonrpc": "2.0", "id": 0, "method": "initialize",
        "params": {"protocolVersion": "2025-03-26",
                   "clientInfo": {"name": "yourcut-cli"}},
    })
    return server


class CliSession:
    """Un serveur local pour toute une session CLI.

    Les jobs vivent en mémoire du serveur : leur suivi exige le même
    serveur vivant, c'est le rôle de cette session (commandes
    ``session`` et ``repl``). Les plans, eux, sont persistés sur
    disque (``.yourcut-mcp/pending/``) et réhydratés par un autre
    processus : un appel one-shot crée une session éphémère d'un
    seul appel, plan_preview → approve → apply y fonctionne.
    """

    def __init__(self, root: str, scopes: list[str]):
        self.root = root
        self.scopes = list(scopes)
        self._server = _server(root, scopes)
        self._next_id = 1

    def close(self) -> None:
        self._server.close()

    def __enter__(self) -> "CliSession":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _handle(self, method: str,
                params: dict[str, Any]) -> dict[str, Any]:
        self._next_id += 1
        return self._server.handle({
            "jsonrpc": "2.0", "id": self._next_id, "method": method,
            "params": params})

    def list_tools(self) -> list[dict[str, Any]]:
        resp = self._handle("tools/list", {})
        return list(resp["result"]["tools"])

    def call(self, name: str, arguments: dict[str, Any],
             wait_s: float = 0.0) -> tuple[int, dict[str, Any]]:
        """Appelle un outil typé yourcut.*. (code, payload).

        ``wait_s`` > 0 : si l'outil lance un job (``job_id`` dans la
        réponse), attendre son état terminal dans cette session
        (poll ``yourcut.job_status``) et renvoyer le statut final
        (résultat inclus). Délai dépassé : code 1, ``wait_timeout``
        vrai, job toujours en cours dans cette session — il sera
        annulé/interrompu à la fermeture du processus.
        """
        if is_raw_dispatch_name(name):
            return 1, {"error": {
                "code": "raw_dispatch_refused",
                "message": "Exécution brute interdite : "
                           "outils typés yourcut.* seulement."}}
        court = name.removeprefix("yourcut.")
        entree = next((e for e in registry.ENTREES
                       if e.nom == court), None)
        if entree is None:
            return 1, {"error": {
                "code": "unknown_tool",
                "message": f"Outil hors registre gelé : {name}"}}
        if not entree.registered:
            return 1, {"error": {
                "code": "not_registered_yet",
                "message": f"{entree.nom_complet} est gelé "
                           f"(cœur 72, vague {entree.vague}) "
                           "mais pas encore branché."}}
        code, payload = self._call_registered(entree.nom_complet,
                                              arguments)
        if code or not wait_s:
            return code, payload
        job_id = payload.get("job_id")
        if not isinstance(job_id, str) or not job_id:
            return code, payload
        if payload.get("status") in _JOB_TERMINAL:
            return (0 if payload["status"] == "succeeded" else 1), \
                payload
        deadline = time.monotonic() + wait_s
        while True:
            code, status = self._call_registered(
                "yourcut.job_status", {"job_id": job_id})
            if code:
                return code, status
            if status.get("status") in _JOB_TERMINAL:
                return (0 if status["status"] == "succeeded"
                        else 1), status
            if time.monotonic() >= deadline:
                status = dict(status)
                status["wait_timeout"] = True
                status["wait_message_fr"] = (
                    f"Délai --wait {wait_s:g} s dépassé, job toujours "
                    "en cours dans cette session ; à la fermeture du "
                    "processus il sera annulé/interrompu.")
                return 1, status
            time.sleep(0.2)

    def _call_registered(self, name: str,
                         arguments: dict[str, Any]
                         ) -> tuple[int, dict[str, Any]]:
        resp = self._handle("tools/call", {"name": name,
                                           "arguments": arguments})
        if "error" in resp:
            return 1, {"error": resp["error"]}
        result = resp["result"]
        payload = result.get("structuredContent") or {}
        return (1 if result.get("isError") else 0), payload


def list_tools(root: str, scopes: list[str]) -> list[dict[str, Any]]:
    with CliSession(root, scopes) as session:
        return session.list_tools()


def call_tool(root: str, scopes: list[str], name: str,
              arguments: dict[str, Any],
              wait_s: float = 0.0) -> tuple[int, dict[str, Any]]:
    """Appel one-shot (session éphémère d'un seul appel).

    Un plan créé ici est persisté sur disque : approve puis apply
    dans d'autres processus one-shot fonctionnent (expiration
    10 min, hash exact). ``wait_s`` attend la fin d'un job lancé,
    sinon le job meurt avec le processus.
    """
    with CliSession(root, scopes) as session:
        return session.call(name, arguments, wait_s=wait_s)


def skill_markdown(root: str = ".",
                   scopes: Optional[list[str]] = None) -> str:
    """SKILL.md généré depuis le registre gelé + specs réelles."""
    scopes = scopes or [SCOPE_READ, "quantum:yourcut:write"]
    try:
        specs = {s["name"]: s for s in list_tools(root, scopes)}
    except Exception:
        specs = {}
    if not specs:
        # Repli aide (L11) : specs des sources du manifeste, sans
        # serveur — descriptions et requis restent réels.
        try:
            from yourcut.cli.aide import specs_toutes
            specs = specs_toutes()
        except Exception:
            specs = {}
    lines = [
        "# YourCut CLI — skill agent",
        "",
        "CLI locale YourCut AI by Quantum. Même surface typée que les "
        "outils `yourcut.*` du MCP Quantum unique (déploiement en "
        "dernière étape). Jamais de commande brute Craft.",
        "",
        "Installation : `pip install .` donne la commande `yourcut` "
        "(entry point console) ; sans installation, "
        "`python3 -m yourcut.cli` depuis le dépôt fait la même chose.",
        "",
        "```bash",
        "yourcut --root <bundles> tools list",
        "yourcut --root <bundles> --json call "
        "yourcut.project_list --args '{}'",
        "yourcut --root <bundles> approve list",
        "# Montage complet (session : jobs en mémoire du serveur) :",
        "# une session persistante, approbation en processus séparé.",
        "yourcut --root <bundles> --scope quantum:yourcut:read "
        "--scope quantum:yourcut:write session",
        "#   -> {\"tool\": \"yourcut.plan_preview\", \"args\": {...}}",
        "#   (l'humain approuve : yourcut --root <bundles> approve "
        "approve <plan_id> --hash sha256:<hash exact>)",
        "#   -> {\"tool\": \"yourcut.timeline_apply_operations\", "
        "\"args\": {...}}",
        "#   -> {\"tool\": \"yourcut.render_create\", \"args\": {...}, "
        "\"wait\": 600}",
        "# One-shot d'un job seulement : --wait attend la fin.",
        "yourcut --root <bundles> --scope quantum:yourcut:write "
        "--wait 600 --json call yourcut.render_create --args '{...}'",
        "```",
        "",
        "Plans persistants (P1-6) : `plan_preview` one-shot dépose le "
        "plan dans `<root>/.yourcut-mcp/pending/` ; approbation "
        "humaine (`approve`, hash exact) puis outil d'écriture "
        "one-shot dans un autre processus l'appliquent (expiration "
        "10 min, hash recalculé, rejeu/altération refusés). Les jobs "
        "vivent en mémoire du serveur : un job one-shot sans "
        "`--wait` meurt avec le processus ; `session` (ou `repl`) "
        "pour enchaîner montage + suivi de jobs. Scopes au "
        "lancement, défaut lecture seule ; codes de retour 0 ok, "
        "1 refus/erreur, 2 usage.",
        "",
        f"Cœur gelé : {registry.FORMULE_COEUR}. "
        f"Compteur : {json.dumps(registry.compteur(), ensure_ascii=False)}",
        "",
        "Aide par paramètre (générée des schémas réels, aucun "
        "serveur requis) : `yourcut tools show <outil> "
        "[--filter texte] [--required-only]`, idem "
        "`yourcut call <outil> --help`, "
        "`yourcut <groupe> <action> --help`, `yourcut help <outil>`.",
        "",
        "| Outil | Statut | Scope | Requis | Description |",
        "|---|---|---|---|---|",
    ]
    for e in registry.ENTREES:
        if not e.coeur and e.nom not in registry.BRANCHES_HORS_COEUR:
            continue
        spec = specs.get(e.nom_complet, {})
        desc = (spec.get("description") or "")
        desc = desc.replace("|", "/")[:120]
        requis = ", ".join(
            (spec.get("inputSchema") or {}).get("required") or [])
        lines.append(f"| `{e.nom_complet}` | {e.statut} | "
                     f"`{e.scope}` | {requis} | {desc} |")
    lines += ["", "Écriture : plan_preview → approbation humaine "
              "(`approve`, contenu exact + hash) → outil d'écriture "
              "avec plan_id/plan_hash/expected_revision/"
              "idempotency_key (même session ou one-shot, plan "
              "persisté 10 min). Actions à "
              "approbation renforcée (project_create, asset_import, "
              "render_create, export_interchange…) : premier appel = "
              "`approval_required` + demande déposée, approbation "
              "humaine, réappel avec `approval_request_id` et la "
              "même `idempotency_key`.",
              "",
              "Statuts du registre : `branche` = branché et "
              "appelable ; `declare_non_branche` = enregistré au "
              "serveur (statut en retard sur le réel : "
              "`render_create`/`export_interchange` sont prouvés "
              "par les tests jobs, `voice_generate` dépend du "
              "provisionnement de l'hôte) ; tout outil gelé mais "
              "non enregistré est refusé `not_registered_yet` "
              "(jamais simulé). Vérifier toujours `tools list` "
              "plutôt que le seul statut. Parité au moment de la "
              f"génération : catalogue CLI {len(_catalogue_base())} "
              "entrées (72 cœur + hors-cœur branchés), serveur "
              f"{len(specs)} outils visibles en lecture+écriture.", ""]
    return "\n".join(lines)


def _parse_scopes(values: Optional[list[str]]) -> list[str]:
    if values is None:
        env = os.environ.get("YOURCUT_MCP_SCOPES")
        values = [env] if env and env.strip() else [SCOPE_READ]
    scopes: list[str] = []
    for v in values:
        scopes.extend(p.strip() for p in v.split(",") if p.strip())
    return scopes


def _emit(payload: Any, as_json: bool) -> None:
    if as_json or not isinstance(payload, str):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(sanitize_terminal_text(payload, allow_newlines=True))


def _session_jsonl(root: str, scopes: list[str]) -> int:
    """Session agent JSONL : un serveur vivant pour toute la session.

    Entrée, une ligne JSON par demande :
    ``{"tool": "yourcut.x", "args": {...}, "wait": 600}`` ou
    ``{"command": "tools"|"registry"|"catalog"|"quit"}``.
    Sortie, une ligne JSON par réponse : ``{"code": 0|1|2,
    "payload": {...}}``, flushée immédiatement. Première ligne :
    ``session: ready`` + nombre d'outils visibles. Une ligne
    invalide répond code 2 sans tuer la session. C'est la voie
    montage complet : plan_preview ici, approbation humaine via
    ``yourcut approve`` en processus séparé, apply ici.
    """
    def emit(code: int, payload: Any) -> None:
        print(json.dumps({"code": code, "payload": payload},
                         ensure_ascii=False), flush=True)

    with CliSession(root, scopes) as session:
        emit(0, {"session": "ready", "version": VERSION,
                 "tools": len(session.list_tools()),
                 "scopes": scopes})
        for raw in sys.stdin:
            line = raw.strip()
            if not line:
                continue
            try:
                request = json.loads(line)
            except ValueError:
                emit(2, {"error": {"code": "invalid_json",
                                   "message": "Ligne JSON invalide, "
                                              "session poursuivie."}})
                continue
            if not isinstance(request, dict):
                emit(2, {"error": {"code": "invalid_request",
                                   "message": "Objet JSON attendu, "
                                              "session poursuivie."}})
                continue
            command = request.get("command")
            if command == "quit":
                emit(0, {"session": "closed"})
                return 0
            if command == "tools":
                emit(0, {"tools": [t["name"]
                                   for t in session.list_tools()]})
                continue
            if command == "registry":
                emit(0, {"compteur": registry.compteur()})
                continue
            if command == "catalog":
                emit(0, {"catalog": command_catalog()})
                continue
            tool = request.get("tool")
            args = request.get("args", {})
            wait = request.get("wait", 0)
            if not isinstance(tool, str) or not tool \
                    or not isinstance(args, dict) \
                    or isinstance(wait, bool) \
                    or not isinstance(wait, (int, float)) or wait < 0:
                emit(2, {"error": {
                    "code": "invalid_request",
                    "message": "Attendu {\"tool\": \"yourcut.x\", "
                               "\"args\": {...}, \"wait\": secondes} "
                               "ou {\"command\": ...}, session "
                               "poursuivie."}})
                continue
            code, payload = session.call(tool, args,
                                         wait_s=float(wait))
            emit(code, payload)
    return 0


def _repl(root: str, scopes: list[str], as_json: bool) -> int:
    """Session interactive : une erreur de saisie ne tue pas la session.

    Un seul serveur pour toute la session (plans et jobs survivent
    d'un ``call`` à l'autre ; approbation via ``yourcut approve``
    en processus séparé). ``call <outil> <json>`` : le JSON est le
    reste de la ligne tel quel (espaces et guillemets internes
    préservés, pas de découpage shell qui casserait ``{"a": 1}``).
    JSON invalide ou non-objet = erreur affichée, session poursuivie.
    """
    print("YourCut CLI — 'tools', 'call <outil> <json>', "
          "'registry', 'catalog', 'quit' (session persistante : "
          "plans/jobs vivent jusqu'à quit)")
    session = CliSession(root, scopes)
    try:
        return _repl_loop(session, as_json)
    finally:
        session.close()


def _repl_loop(session: CliSession, as_json: bool) -> int:
    while True:
        try:
            line = input("yourcut> ").strip()
        except EOFError:
            return 0
        if not line:
            continue
        if line in ("quit", "exit"):
            return 0
        head, _, rest = line.partition(" ")
        rest = rest.strip()
        try:
            if head == "tools" and not rest:
                _emit([t["name"] for t in session.list_tools()],
                      as_json)
            elif head == "registry" and not rest:
                _emit(registry.compteur(), as_json)
            elif head == "catalog" and not rest:
                _emit(command_catalog(), as_json)
            elif head == "call" and rest:
                name, _, raw_args = rest.partition(" ")
                raw_args = raw_args.strip()
                try:
                    args = json.loads(raw_args) if raw_args else {}
                except ValueError:
                    print("call : JSON invalide, session poursuivie.",
                          file=sys.stderr)
                    continue
                if not isinstance(args, dict):
                    print("call : objet JSON attendu, session "
                          "poursuivie.", file=sys.stderr)
                    continue
                code, payload = session.call(name, args)
                _emit(payload, as_json)
                if code:
                    print(f"(code {code})", file=sys.stderr)
            else:
                print("Commande inconnue.", file=sys.stderr)
        except ScopeError as exc:
            print(f"Scope refusé : {sanitize_terminal_text(str(exc))}",
                  file=sys.stderr)
            return 2


def _catalogue_base() -> list[dict[str, Any]]:
    """Catalogue du seul registre (léger : aucun import serveur).

    Voie interne pour construire les groupes argparse et compter :
    l'enrichissement par paramètre (``command_catalog``) importe les
    specs, inutile à chaque invocation CLI.
    """
    catalog = []
    for e in registry.ENTREES:
        if not e.coeur and e.nom not in registry.BRANCHES_HORS_COEUR:
            continue
        groupe, _, action = e.nom.partition("_")
        # Groupe réservé par une commande CLI propre (ex. ``music
        # analyze <fichier>`` = analyse locale, pas l'outil) : l'usage
        # annoncé doit être la voie réelle, ``call <outil>``.
        usage = (f"yourcut call {e.nom_complet} --args '{{}}'"
                 if groupe in COMMANDES_RESERVEES
                 else f"yourcut {groupe} {action} --args '{{}}'")
        catalog.append({
            "project": "yourcut", "group": groupe,
            "command": action, "tool": e.nom_complet,
            "scope": e.scope, "status": e.statut,
            "usage": usage,
        })
    return catalog


def command_catalog() -> list[dict[str, Any]]:
    """Catalogue CLI par groupes, généré du registre (anti-dérive).

    Même forme que ``cli.catalog`` du MCP Quantum : projet, groupe,
    commande, outil cible, scope, statut, usage — plus, depuis L11,
    ``required_params`` (noms), ``optional_params`` (compteur) et
    ``help`` (aide par paramètre générée des schémas, voir
    ``yourcut.cli.aide``). Aucune commande hors registre gelé,
    jamais de dispatch brut.
    """
    from yourcut.cli.aide import specs_toutes

    specs = specs_toutes()
    catalog = _catalogue_base()
    for entree in catalog:
        sch = (specs.get(entree["tool"]) or {}).get("inputSchema") \
            or {}
        requis = list(sch.get("required") or [])
        entree["required_params"] = requis
        entree["optional_params"] = (
            len(sch.get("properties") or {}) - len(requis))
        entree["help"] = f"yourcut tools show {entree['tool']}"
    return catalog


def _resolve_group_command(groupe: str, action: str) -> Optional[str]:
    nom = f"{groupe}_{action}"
    return nom if any(e.nom == nom for e in registry.ENTREES) else None


def _community(args) -> int:
    """Ajouts communautaires locaux (yourcut.community)."""
    from yourcut.community import Catalogue, Refus, apercu
    from yourcut.community.schema import AjoutInvalide

    cat = Catalogue(args.root)
    cmd = args.community_command
    try:
        if cmd in ("preview", "publish"):
            with open(args.file, encoding="utf-8") as f:
                item = json.load(f)
            payload = (apercu(item) if cmd == "preview"
                       else cat.publier(item, args.plan_hash))
        elif cmd == "list":
            payload = cat.parcourir(type_=args.type,
                                    recherche=args.query)
        elif cmd == "show":
            payload = cat.obtenir(args.id)
        elif cmd == "install":
            payload = cat.installer(args.id, args.plan_hash)
        elif cmd == "activate":
            payload = cat.activer(args.id)
        elif cmd == "deactivate":
            payload = cat.desactiver(args.id)
        elif cmd == "uninstall":
            payload = cat.desinstaller(args.id)
        elif cmd == "revoke":
            payload = cat.revoquer(args.id, args.author_id)
        elif cmd == "installed":
            payload = cat.installes()
        elif cmd == "counter":
            payload = cat.compteur()
        else:  # journal
            payload = cat.journal()
    except (Refus, AjoutInvalide) as exc:
        _emit({"error": {"code": getattr(exc, "code", "ajout_invalide"),
                         "message": str(exc)}}, args.json)
        return 1
    except (OSError, ValueError) as exc:
        _emit({"error": {"code": "fichier_invalide",
                         "message": str(exc)}}, args.json)
        return 1
    _emit(payload, args.json)
    return 0


def _import_cmd(args) -> int:
    """Dépôt local d'asset par l'utilisateur (geste sélecteur de fichier).

    Le fichier choisi est copié par hash dans le registre confiné
    (type sondé par contenu) ; probe/décodage sont vérifiés dès le
    dépôt (média non décodable refusé typé ``asset_undecodable``,
    ffprobe absent signalé non bloquant) ; la sortie donne
    asset_id/kind/sha256/probe à transmettre à l'IA pour
    ``yourcut.asset_import`` (approbation renforcée signée). Aucun
    chemin n'est stocké ni renvoyé.
    """
    from yourcut.mcp.asset_import import (
        AssetImportError, deposit, list_deposited, project_credits,
        project_proof)

    try:
        if args.import_command == "deposit":
            rights = None
            if args.source or args.source_url or args.licence:
                rights = {
                    "source": args.source, "source_url": args.source_url,
                    "author": args.author, "licence": args.licence,
                    "licence_url": args.licence_url,
                    "credit": args.credit,
                    "attribution_required": args.attribution_required,
                    "retrieved_at": args.retrieved_at}
                rights = {k: v for k, v in rights.items()
                          if v is not None}
            payload = deposit(args.root, args.project_id, args.file,
                              kind=args.kind,
                              audio_only=args.audio_only,
                              rights=rights)
        elif args.import_command == "credits":
            payload = project_credits(args.root, args.project_id)
            if not args.json:
                print(sanitize_terminal_text(
                          payload["credits_block"], allow_newlines=True)
                      or "(aucune attribution due)")
                return 0
        elif args.import_command == "proof":
            payload = project_proof(args.root, args.project_id,
                                    asset_id=args.asset_id)
            if not args.json:
                print(sanitize_terminal_text(payload["markdown"],
                                             allow_newlines=True),
                      end="")
                return 0
        else:  # list
            payload = {"project_id": args.project_id,
                       "assets": list_deposited(args.root,
                                                args.project_id)}
    except AssetImportError as exc:
        _emit({"error": {"code": exc.code, "message": exc.message_fr}},
              args.json)
        return 1
    _emit(payload, args.json)
    return 0


def _account_status(args) -> int:
    """État honnête de l'accueil compte Quantum.

    Sans client OAuth pré-enregistré (config locale), la connexion
    est « bientôt » : aucun bouton mort, aucun e-mail codé en dur
    (pré-remplissage = config locale seulement, sans privilège),
    rôle admin confirmé uniquement par le serveur après OAuth.
    Continuer sans compte en local reste toujours possible."""
    from yourcut.connexion.accueil import (ENV_OAUTH_CLIENT_ID,
                                           AccueilNatif)

    vue = AccueilNatif.premier_lancement().vue_accueil()
    configure = bool(os.environ.get(ENV_OAUTH_CLIENT_ID, "").strip())
    vue["connexion_disponible"] = configure
    if not configure:
        vue["actions"] = ["continuer_sans_compte"]
        vue["message"] = ("Connexion au compte Quantum bientôt "
                          "disponible (client OAuth pas encore "
                          "pré-enregistré). Continuer sans compte "
                          "en local fonctionne dès maintenant.")
    _emit(vue, args.json)
    return 0


def _help_delegation(
        argv: list[str]) -> Optional[tuple[str, str, list[str]]]:
    """``yourcut [--root X] approve|stock ... --help`` → aide réelle.

    argparse intercepterait ``--help`` avant le REMAINDER des
    sous-commandes approve/stock (``stock --help`` n'affichait que
    l'aide creuse du REMAINDER, jamais sources/search/import/
    credits/sfx) ; on repère la commande en sautant les options
    globales et on délègue le reste tel quel au parseur propriétaire.
    Renvoie (commande, root, reste) si délégation, sinon None.
    """
    i, root = _position_commande(argv)
    if i < len(argv) and argv[i] in ("approve", "stock"):
        rest = argv[i + 1:]
        if "-h" in rest or "--help" in rest:
            return argv[i], root, rest
    return None


def _position_commande(argv: list[str]) -> tuple[int, str]:
    """Indice de la commande après les options globales, et root."""
    root = os.environ.get("YOURCUT_ROOT", ".")
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--root" and i + 1 < len(argv):
            root = argv[i + 1]
            i += 2
        elif tok.startswith("--root="):
            root = tok.split("=", 1)[1]
            i += 1
        elif tok in ("--scope", "--wait") and i + 1 < len(argv):
            i += 2
        elif tok.startswith(("--scope=", "--wait=")) \
                or tok == "--json":
            i += 1
        else:
            break
    return i, root


def _options_aide(rest: list[str]) -> tuple[Optional[str], bool]:
    """--filter X / --required-only dans le reste d'une aide déléguée."""
    filtre: Optional[str] = None
    requis = False
    j = 0
    while j < len(rest):
        if rest[j] == "--filter" and j + 1 < len(rest):
            filtre = rest[j + 1]
            j += 2
        elif rest[j].startswith("--filter="):
            filtre = rest[j].split("=", 1)[1]
            j += 1
        elif rest[j] == "--required-only":
            requis = True
            j += 1
        else:
            j += 1
    return filtre, requis


def _aide_delegation(
        argv: list[str]) -> Optional[tuple[str, Optional[str], bool]]:
    """Aide par paramètre (L11), avant argparse, sans serveur.

    ``help <outil>``, ``call <outil> --help`` et
    ``<groupe> <action> --help`` (groupe généré non réservé) renvoient
    (outil, filtre, requis_seulement) ; argparse n'afficherait sinon
    que ``--args ARGS`` sans aucun paramètre nommé. ``help`` sans
    outil retombe sur le parseur (guidance, code 2).
    """
    i, _root = _position_commande(argv)
    if i >= len(argv):
        return None
    commande, rest = argv[i], argv[i + 1:]
    if commande == "help":
        if rest and not rest[0].startswith("-"):
            filtre, requis = _options_aide(rest[1:])
            return rest[0], filtre, requis
        return None
    if commande == "call":
        if rest and not rest[0].startswith("-") \
                and ("-h" in rest[1:] or "--help" in rest[1:]):
            filtre, requis = _options_aide(rest[1:])
            return rest[0], filtre, requis
        return None
    if commande not in COMMANDES_RESERVEES and len(rest) >= 2 \
            and not rest[0].startswith("-") \
            and ("-h" in rest[1:] or "--help" in rest[1:]):
        nom = _resolve_group_command(commande, rest[0])
        if nom is not None:
            filtre, requis = _options_aide(rest[1:])
            return f"yourcut.{nom}", filtre, requis
    return None


def main(argv: Optional[list[str]] = None) -> int:
    """Point d'entrée CLI (console ``yourcut`` et ``-m yourcut.cli``).

    Sortie pipée fermée par le lecteur (``yourcut catalog --json |
    head``) : ``BrokenPipeError`` intercepté, stdout redirigé vers
    /dev/null pour que le flush de fin d'interpréteur ne réémette pas
    « Exception ignored … Broken pipe », code 141 (128 + SIGPIPE),
    aucun traceback. Vaut aussi pour les mains déléguées
    (approve/stock) et les sessions.
    """
    try:
        code = _main(argv)
        sys.stdout.flush()
        return code
    except BrokenPipeError:
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
        except (OSError, ValueError, AttributeError):
            pass
        return 141


def _main(argv: Optional[list[str]] = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    delegation = _help_delegation(list(argv))
    if delegation is not None:
        commande, root, rest = delegation
        if commande == "stock":
            from yourcut.stock.cli import main as stock_main
            return stock_main(["--root", root] + rest)
        from yourcut.mcp.approve import main as approve_main
        return approve_main(["--root", root] + rest)
    aide = _aide_delegation(list(argv))
    if aide is not None:
        from yourcut.cli.aide import aide_outil
        code, texte = aide_outil(aide[0], aide[1], aide[2])
        print(texte, file=sys.stdout if code == 0 else sys.stderr)
        return code
    parser = argparse.ArgumentParser(
        prog="yourcut",
        description="CLI locale YourCut AI by Quantum — outils typés "
                    "yourcut.* (registre gelé, cœur 72), approbation "
                    "humaine sur contenu exact, aucun accès brut Craft. "
                    "Plans persistants inter-processus (one-shot "
                    "preview/approve/apply) ; session pour les jobs.")
    parser.add_argument("--version", action="version",
                        version=f"yourcut {VERSION}")
    parser.add_argument("--root", default=os.environ.get(
        "YOURCUT_ROOT", "."),
        help="Dossier des bundles *.yourcut")
    parser.add_argument("--scope", action="append", default=None,
                        help="Scope (répétable) ; défaut lecture seule")
    parser.add_argument("--json", action="store_true",
                        help="Sortie JSON stable pour les IA")
    parser.add_argument("--wait", type=float, default=0.0,
                        metavar="SECONDES",
                        help="call/groupe : si l'outil lance un job, "
                             "attendre son état terminal (max "
                             "SECONDES) avant de sortir")
    sub = parser.add_subparsers(dest="command")

    tools = sub.add_parser("tools", help="Outils branchés visibles")
    tools_sub = tools.add_subparsers(dest="tools_command", required=True)
    tools_sub.add_parser("list")
    show = tools_sub.add_parser(
        "show", help="Aide par paramètre d'un outil (générée des "
                     "schémas ; --json = schéma brut)")
    show.add_argument("name")
    show.add_argument("--filter", default=None,
                      help="Ne montrer que les paramètres contenant "
                           "ce texte")
    show.add_argument("--required-only", action="store_true",
                      help="Paramètres requis seulement")

    call = sub.add_parser("call", help="Appeler un outil typé yourcut.*")
    call.add_argument("name")
    call.add_argument("--args", default="{}",
                      help="Arguments JSON objet (voir : yourcut "
                           "tools show <outil>)")
    aide_cmd = sub.add_parser(
        "help", help="Aide par paramètre d'un outil "
                     "(yourcut help <outil>)")
    aide_cmd.add_argument("name", nargs="?", default=None)
    aide_cmd.add_argument("--filter", default=None,
                          help="Ne montrer que les paramètres "
                               "contenant ce texte")
    aide_cmd.add_argument("--required-only", action="store_true",
                          help="Paramètres requis seulement")

    reg = sub.add_parser("registry", help="Registre gelé cœur 72")
    reg.add_argument("--check", action="store_true",
                     help="Valider registre + serveur réel")

    approve = sub.add_parser(
        "approve", help="Approbation humaine (contenu exact + hash)")
    approve.add_argument("rest", nargs=argparse.REMAINDER)

    comm = sub.add_parser(
        "community", help="Ajouts communautaires (local ; publication "
                          "publique via compte Quantum/MCP unique en "
                          "dernière étape)")
    comm_sub = comm.add_subparsers(dest="community_command",
                                   required=True)
    for nom in ("list", "journal", "installed", "counter"):
        p = comm_sub.add_parser(nom)
        if nom == "list":
            p.add_argument("--type", default=None)
            p.add_argument("--query", default=None)
    for nom in ("preview", "publish"):
        p = comm_sub.add_parser(nom)
        p.add_argument("--file", required=True,
                       help="Fichier JSON de l'ajout")
        if nom == "publish":
            p.add_argument("--plan-hash", required=True,
                           help="Hash exact vu en preview")
    for nom in ("show", "activate", "deactivate", "uninstall"):
        comm_sub.add_parser(nom).add_argument("id")
    inst = comm_sub.add_parser("install")
    inst.add_argument("id")
    inst.add_argument("--plan-hash", required=True)
    rev = comm_sub.add_parser("revoke")
    rev.add_argument("id")
    rev.add_argument("--author-id", required=True,
                     help="compte_id de l'auteur (révocation auteur ; "
                          "suppression admin = serveur seulement)")

    acct = sub.add_parser(
        "account", help="Compte Quantum : état honnête de l'accueil")
    acct.add_subparsers(dest="account_command",
                        required=True).add_parser("status")

    imp = sub.add_parser(
        "import", help="Dépôt local d'asset par l'utilisateur "
                       "(registre confiné ; l'IA enregistre ensuite "
                       "via yourcut.asset_import approuvé)")
    imp_sub = imp.add_subparsers(dest="import_command", required=True)
    dep = imp_sub.add_parser(
        "deposit", help="Déposer un fichier choisi par l'utilisateur "
                        "(probe/décodage vérifiés dès le dépôt ; "
                        "non décodable refusé asset_undecodable)")
    dep.add_argument("file", help="Fichier local à déposer")
    dep.add_argument("--project-id", required=True)
    dep.add_argument("--kind", default=None,
                     choices=["video", "audio", "image", "texte",
                              "lut", "police", "lottie",
                              "transition", "modele", "plugin"],
                     help="Kind déclaré (requis si contenu ambigu)")
    dep.add_argument("--audio-only", action="store_true",
                     help="Son seul, image interdite : import "
                          "audio depuis un conteneur mp4, placement "
                          "verrouillé sur piste audio A1/A2…")
    dep.add_argument("--source", default=None,
                     help="Preuve licence : plateforme source (ex. Uppbeat)")
    dep.add_argument("--source-url", default=None,
                     help="Preuve licence : URL https de la page source")
    dep.add_argument("--author", default=None,
                     help="Preuve licence : auteur de l'asset")
    dep.add_argument("--licence", default=None,
                     help="Preuve licence : licence exacte")
    dep.add_argument("--licence-url", default=None,
                     help="Preuve licence : URL https du texte de licence")
    dep.add_argument("--credit", default=None,
                     help="Crédit exact à publier dans la description")
    dep.add_argument("--attribution-required", action="store_true",
                     help="La licence impose le crédit (Uppbeat/NCS/CC BY)")
    dep.add_argument("--retrieved-at", default=None,
                     help="Date d'obtention ISO (défaut : aujourd'hui)")
    lst = imp_sub.add_parser("list", help="Assets déposés du projet")
    lst.add_argument("--project-id", required=True)
    cred = imp_sub.add_parser(
        "credits", help="Bloc crédits de description du projet (§2)")
    cred.add_argument("--project-id", required=True)
    prf = imp_sub.add_parser(
        "proof", help="Dossier de preuve licence / Content ID (§2)")
    prf.add_argument("--project-id", required=True)
    prf.add_argument("--asset-id", default=None)

    music = sub.add_parser(
        "music", help="Analyse musique pour IA (JSON compact)")
    music_sub = music.add_subparsers(dest="music_command", required=True)
    ma = music_sub.add_parser(
        "analyze", help="BPM/beats/drop/accents/sections/recos")
    ma.add_argument("file", help="Fichier audio/vidéo local")
    ma.add_argument("--start", type=float, default=0.0)
    ma.add_argument("--duration", type=float, default=None)
    ma.add_argument("--fps", type=float, default=30.0)
    ma.add_argument("--detail", choices=["compact", "full"],
                    default="compact")
    ma.add_argument("--max-accents", type=int, default=80)
    ma.add_argument("--no-sfx", action="store_true",
                    help="Couper la détection SFX large bande")
    ma.add_argument("--max-sfx", type=int, default=24)
    ma.add_argument("--max-shakes", type=int, default=None,
                    help="Shakes max (défaut auto, ~10 par Short)")
    scenes = sub.add_parser(
        "scenes", help="Scènes/meilleurs segments pour IA (JSON compact)")
    scenes_sub = scenes.add_subparsers(dest="scenes_command",
                                       required=True)
    sa = scenes_sub.add_parser(
        "analyze",
        help="Cuts/durée/mouvement/freeze/texte-UI/popup exclu + "
             "meilleurs segments (asset_scene_list MCP)")
    sa.add_argument("file", help="Fichier vidéo local")
    sa.add_argument("--start", type=float, default=0.0)
    sa.add_argument("--duration", type=float, default=None)
    sa.add_argument("--sample-fps", type=float, default=10.0)
    sa.add_argument("--threshold", type=float, default=0.35)
    sa.add_argument("--min-scene-len", type=float, default=0.5)
    sa.add_argument("--min-usable", type=float, default=0.5)
    sa.add_argument("--target-segment", type=float, default=1.5)
    sa.add_argument("--ui-safety", type=float, default=0.3)
    sa.add_argument("--include-ui-truncated", action="store_true",
                    help="Réintégrer la scène tronquée par un popup")
    sa.add_argument("--max-segments", type=int, default=60)
    sources = sub.add_parser(
        "sources", help="Sources libres de droits clips/musique/SFX "
                        "(catalogue typé lecture seule, JSON ; "
                        "Pixabay en pause, clés Pexels en pause)")
    from yourcut.stock_sources.cli import add_arguments as _src_args
    _src_args(sources.add_subparsers(dest="sources_command",
                                     required=True))
    library = sub.add_parser(
        "library", help="Bibliothèque unifiée musique/SFX/FX/clips "
                        "(publique ; --private = section privée nous "
                        "seulement, exclue par défaut)")
    from yourcut.library.cli import add_arguments as _lib_args
    _lib_args(library.add_subparsers(dest="library_command",
                                     required=True))
    stock = sub.add_parser(
        "stock", help="Stock libre sans clé Openverse/Wikimedia "
                      "(search/import/credits ; Pixabay en pause)")
    stock.add_argument("stock_args", nargs=argparse.REMAINDER,
                       help="Sous-commande stock (voir stock --help)")
    sub.add_parser("catalog", help="Catalogue CLI par groupes "
                                   "(parité cli.catalog MCP Quantum)")
    sub.add_parser("skill", help="SKILL.md généré depuis le registre")
    sub.add_parser("repl", help="Mode interactif (session persistante)")
    sub.add_parser("session", help="Session agent JSONL persistante "
                                   "(montage complet : plans/jobs "
                                   "sur un seul serveur)")
    # Groupes générés du registre : yourcut <groupe> <action> --args {}
    groupes: dict[str, list[str]] = {}
    for entry in _catalogue_base():
        groupes.setdefault(entry["group"], []).append(entry["command"])
    for groupe, actions in sorted(groupes.items()):
        if groupe in COMMANDES_RESERVEES:
            continue
        grp = sub.add_parser(
            groupe, help=f"Outils {groupe}.* (aide par paramètre : "
                         f"yourcut {groupe} <action> --help)")
        grp.add_argument("action", choices=sorted(actions))
        grp.add_argument("--args", default="{}",
                         help="Arguments JSON objet (voir : yourcut "
                              f"{groupe} <action> --help)")
    args = parser.parse_args(argv)
    scopes = _parse_scopes(args.scope)
    try:
        validate_scopes(scopes)
    except ScopeError as exc:
        # Usage (code 2), jamais de traceback pour un scope fautif.
        print(f"--scope : {sanitize_terminal_text(str(exc))}",
              file=sys.stderr)
        return 2
    if not scopes:
        print("--scope : aucun scope (défaut lecture seule si omis).",
              file=sys.stderr)
        return 2
    if args.wait < 0:
        print("--wait : secondes >= 0 attendues.", file=sys.stderr)
        return 2

    if args.command is None:
        if sys.stdin.isatty():
            return _repl(args.root, scopes, args.json)
        parser.print_help()
        return 2
    if args.command == "music":
        from yourcut.engines.music import (MusicAnalyzeError,
                                           analyze_music)
        try:
            payload = analyze_music(
                args.file, start_s=args.start,
                duration_s=args.duration, fps=args.fps,
                detail=args.detail, max_accents=args.max_accents,
                sfx=not args.no_sfx, max_sfx=args.max_sfx,
                max_shakes=args.max_shakes)
        except MusicAnalyzeError as exc:
            _emit({"error": {"code": exc.code, "message": exc.message}},
                  args.json)
            return 1
        _emit(payload, True)
        return 0
    if args.command == "scenes":
        from yourcut.engines.scenes.analyze import (
            ScenesAnalyzeError, analyze_scenes)
        try:
            payload = analyze_scenes(
                args.file, start_s=args.start,
                duration_s=args.duration, sample_fps=args.sample_fps,
                threshold=args.threshold,
                min_scene_len_s=args.min_scene_len,
                min_usable_s=args.min_usable,
                target_segment_s=args.target_segment,
                ui_safety_s=args.ui_safety,
                include_ui_truncated=args.include_ui_truncated,
                max_segments=args.max_segments)
        except ScenesAnalyzeError as exc:
            _emit({"error": {"code": exc.code, "message": exc.message}},
                  args.json)
            return 1
        _emit(payload, True)
        return 0
    if args.command == "sources":
        # Catalogue local lecture seule, pas un outil yourcut.*
        # (registre gelé, budget hors-cœur I plein : voir
        # yourcut/stock_sources/README.md).
        from yourcut.stock_sources.cli import dispatch as _src_dispatch
        code, payload = _src_dispatch(
            args.sources_command,
            **{k: v for k, v in vars(args).items()
               if k not in ("command", "sources_command", "root",
                            "scope", "json", "wait")})
        _emit(payload, True)
        return code
    if args.command == "library":
        from yourcut.library.cli import dispatch as _lib_dispatch
        code, payload = _lib_dispatch(
            args.library_command,
            **{k: v for k, v in vars(args).items()
               if k not in ("command", "library_command", "root",
                            "scope", "json", "wait")})
        _emit(payload, True)
        return code
    if args.command == "stock":
        # CLI locale seulement : aucun outil MCP stock_* (registre
        # gelé, budget hors-cœur I plein 5/5).
        from yourcut.stock.cli import main as _stock_main
        return _stock_main(["--root", args.root]
                           + list(args.stock_args))
    if args.command == "import":
        return _import_cmd(args)
    if args.command == "community":
        return _community(args)
    if args.command == "account":
        return _account_status(args)
    if args.command == "repl":
        return _repl(args.root, scopes, args.json)
    if args.command == "session":
        return _session_jsonl(args.root, scopes)
    if args.command == "catalog":
        _emit(command_catalog(), args.json)
        return 0
    if args.command == "skill":
        # Documentation générée : toujours la surface complète
        # lecture+écriture, sinon les descriptions des outils
        # d'écriture sortent vides sous le scope lecture par défaut.
        print(sanitize_terminal_text(skill_markdown(
            args.root, [SCOPE_READ, "quantum:yourcut:write"]),
            allow_newlines=True))
        return 0
    if args.command == "approve":
        from yourcut.mcp.approve import main as approve_main
        return approve_main(["--root", args.root] + list(args.rest))
    if args.command == "registry":
        payload: dict[str, Any] = {"compteur": registry.compteur(),
                                   "entrees": [
                                       {"nom": e.nom_complet,
                                        "zone": e.zone,
                                        "statut": e.statut,
                                        "scope": e.scope,
                                        "coeur": e.coeur}
                                       for e in registry.ENTREES]}
        if args.check:
            erreurs = (registry.valider_registre()
                       + registry.valider_serveur_reel())
            payload["erreurs"] = erreurs
            _emit(payload, args.json)
            return 0 if not erreurs else 1
        _emit(payload, args.json)
        return 0
    if args.command == "help":
        # ``help <outil>`` est délégué avant argparse ; ici, help
        # sans outil (ou avec options globales après) = guidance.
        if not args.name:
            print("Usage : yourcut help <outil> [--filter texte] "
                  "[--required-only] (voir : yourcut tools list)",
                  file=sys.stderr)
            return 2
        from yourcut.cli.aide import aide_outil
        code, texte = aide_outil(args.name, args.filter,
                                 args.required_only)
        print(texte, file=sys.stdout if code == 0 else sys.stderr)
        return code
    if args.command == "tools":
        if args.tools_command == "list":
            specs = list_tools(args.root, scopes)
            _emit(specs if args.json else
                  "\n".join(s["name"] for s in specs), args.json)
            return 0
        # show (L11) : aide générée des sources du manifeste, sans
        # serveur ni filtrage par scope — un outil d'écriture est
        # visible en lecture (scope requis annoncé), plus de faux
        # unknown_tool. --json = spec brute, forme inchangée.
        from yourcut.cli.aide import aide_outil, specs_toutes
        toutes = specs_toutes()
        spec = toutes.get(args.name) \
            or toutes.get(f"yourcut.{args.name}")
        if spec is None:
            if args.json:
                _emit({"error": {"code": "unknown_tool",
                                 "message": args.name}}, True)
                return 1
            code, texte = aide_outil(args.name)
            print(texte, file=sys.stderr)
            return code
        if args.json:
            _emit(spec, True)
            return 0
        code, texte = aide_outil(args.name, args.filter,
                                 args.required_only)
        print(texte)
        return code
    if args.command == "call":
        try:
            arguments = json.loads(args.args)
        except ValueError:
            print("--args : JSON invalide (voir : yourcut tools "
                  f"show {args.name})", file=sys.stderr)
            return 2
        if not isinstance(arguments, dict):
            print("--args : objet JSON attendu (voir : yourcut "
                  f"tools show {args.name})", file=sys.stderr)
            return 2
        code, payload = call_tool(args.root, scopes, args.name,
                                  arguments, wait_s=args.wait)
        _emit(payload, args.json)
        return code
    if args.command in groupes:
        nom = _resolve_group_command(args.command, args.action)
        try:
            arguments = json.loads(args.args)
        except ValueError:
            print("--args : JSON invalide (voir : yourcut tools "
                  f"show yourcut.{nom})", file=sys.stderr)
            return 2
        if not isinstance(arguments, dict):
            print("--args : objet JSON attendu (voir : yourcut "
                  f"tools show yourcut.{nom})", file=sys.stderr)
            return 2
        if nom is None:
            return 2
        code, payload = call_tool(args.root, scopes,
                                  f"yourcut.{nom}", arguments,
                                  wait_s=args.wait)
        _emit(payload, args.json)
        return code
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
