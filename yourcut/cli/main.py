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

Codes de retour : 0 ok, 1 refus/erreur outil, 2 usage.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Optional

from yourcut.mcp import registry
from yourcut.mcp.guard import is_raw_dispatch_name
from yourcut.mcp.scopes import SCOPE_READ, ScopeError, validate_scopes

__all__ = ["main", "call_tool", "list_tools", "skill_markdown"]

#: Commandes CLI propres : un groupe d'outils du même nom ne peut pas
#: être exposé en ``yourcut <groupe> <action>`` (collision argparse).
COMMANDES_RESERVEES = frozenset({
    "tools", "call", "registry", "approve", "catalog", "skill",
    "repl", "community", "account", "import", "music"})


def _server(root: str, scopes: list[str]):
    from yourcut.mcp.server import McpServer

    server = McpServer(root, scopes)
    server.handle({
        "jsonrpc": "2.0", "id": 0, "method": "initialize",
        "params": {"protocolVersion": "2025-03-26",
                   "clientInfo": {"name": "yourcut-cli"}},
    })
    return server


def list_tools(root: str, scopes: list[str]) -> list[dict[str, Any]]:
    server = _server(root, scopes)
    try:
        resp = server.handle({"jsonrpc": "2.0", "id": 1,
                              "method": "tools/list", "params": {}})
        return resp["result"]["tools"]
    finally:
        server.close()


def call_tool(root: str, scopes: list[str], name: str,
              arguments: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Appelle un outil typé yourcut.* en processus. (code, payload)."""
    if is_raw_dispatch_name(name):
        return 1, {"error": {"code": "raw_dispatch_refused",
                             "message": "Exécution brute interdite : "
                                        "outils typés yourcut.* seulement."}}
    court = name.removeprefix("yourcut.")
    entree = next((e for e in registry.ENTREES if e.nom == court), None)
    if entree is None:
        return 1, {"error": {"code": "unknown_tool",
                             "message": f"Outil hors registre gelé : {name}"}}
    if not entree.registered:
        return 1, {"error": {"code": "not_registered_yet",
                             "message": f"{entree.nom_complet} est gelé "
                                        f"(cœur 72, vague {entree.vague}) "
                                        "mais pas encore branché."}}
    server = _server(root, scopes)
    try:
        resp = server.handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": entree.nom_complet,
                       "arguments": arguments},
        })
    finally:
        server.close()
    if "error" in resp:
        return 1, {"error": resp["error"]}
    result = resp["result"]
    payload = result.get("structuredContent") or {}
    return (1 if result.get("isError") else 0), payload


def skill_markdown(root: str = ".",
                   scopes: Optional[list[str]] = None) -> str:
    """SKILL.md généré depuis le registre gelé + specs réelles."""
    scopes = scopes or [SCOPE_READ, "quantum:yourcut:write"]
    try:
        specs = {s["name"]: s for s in list_tools(root, scopes)}
    except Exception:
        specs = {}
    lines = [
        "# YourCut CLI — skill agent",
        "",
        "CLI locale YourCut AI by Quantum. Même surface typée que les "
        "outils `yourcut.*` du MCP Quantum unique (déploiement en "
        "dernière étape). Jamais de commande brute Craft.",
        "",
        "```bash",
        "python3 -m yourcut.cli --root <bundles> tools list",
        "python3 -m yourcut.cli --root <bundles> --json call "
        "yourcut.project_list --args '{}'",
        "python3 -m yourcut.cli --root <bundles> approve list",
        "```",
        "",
        f"Cœur gelé : {registry.FORMULE_COEUR}. "
        f"Compteur : {json.dumps(registry.compteur(), ensure_ascii=False)}",
        "",
        "| Outil | Statut | Scope | Description |",
        "|---|---|---|---|",
    ]
    for e in registry.ENTREES:
        if not e.coeur and e.nom not in registry.BRANCHES_HORS_COEUR:
            continue
        desc = (specs.get(e.nom_complet, {}).get("description") or "")
        desc = desc.replace("|", "/")[:120]
        lines.append(f"| `{e.nom_complet}` | {e.statut} | "
                     f"`{e.scope}` | {desc} |")
    lines += ["", "Écriture : plan_preview → approbation humaine "
              "(`approve`, contenu exact + hash) → outil d'écriture "
              "avec plan_id/plan_hash/expected_revision/"
              "idempotency_key.", ""]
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
        print(payload)


def _repl(root: str, scopes: list[str], as_json: bool) -> int:
    """Session interactive : une erreur de saisie ne tue pas la session.

    ``call <outil> <json>`` : le JSON est le reste de la ligne tel
    quel (espaces et guillemets internes préservés, pas de découpage
    shell qui casserait ``{"a": 1}``). JSON invalide ou non-objet =
    erreur affichée, session poursuivie.
    """
    print("YourCut CLI — 'tools', 'call <outil> <json>', "
          "'registry', 'quit'")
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
                _emit([t["name"] for t in list_tools(root, scopes)],
                      as_json)
            elif head == "registry" and not rest:
                _emit(registry.compteur(), as_json)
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
                code, payload = call_tool(root, scopes, name, args)
                _emit(payload, as_json)
                if code:
                    print(f"(code {code})", file=sys.stderr)
            else:
                print("Commande inconnue.", file=sys.stderr)
        except ScopeError as exc:
            print(f"Scope refusé : {exc}", file=sys.stderr)
            return 2


def command_catalog() -> list[dict[str, Any]]:
    """Catalogue CLI par groupes, généré du registre (anti-dérive).

    Même forme que ``cli.catalog`` du MCP Quantum : projet, groupe,
    commande, outil cible, scope, statut. Aucune commande hors
    registre gelé, jamais de dispatch brut.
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
    (type sondé par contenu) ; la sortie donne asset_id/kind/sha256
    à transmettre à l'IA pour ``yourcut.asset_import`` (approbation
    renforcée signée). Aucun chemin n'est stocké ni renvoyé.
    """
    from yourcut.mcp.asset_import import (
        AssetImportError, deposit, list_deposited)

    try:
        if args.import_command == "deposit":
            payload = deposit(args.root, args.project_id, args.file,
                              kind=args.kind)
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


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="yourcut",
        description="CLI locale YourCut AI by Quantum — outils typés "
                    "yourcut.* (registre gelé, cœur 72), approbation "
                    "humaine sur contenu exact, aucun accès brut Craft.")
    parser.add_argument("--root", default=os.environ.get(
        "YOURCUT_ROOT", "."),
        help="Dossier des bundles *.yourcut")
    parser.add_argument("--scope", action="append", default=None,
                        help="Scope (répétable) ; défaut lecture seule")
    parser.add_argument("--json", action="store_true",
                        help="Sortie JSON stable pour les IA")
    sub = parser.add_subparsers(dest="command")

    tools = sub.add_parser("tools", help="Outils branchés visibles")
    tools_sub = tools.add_subparsers(dest="tools_command", required=True)
    tools_sub.add_parser("list")
    show = tools_sub.add_parser("show")
    show.add_argument("name")

    call = sub.add_parser("call", help="Appeler un outil typé yourcut.*")
    call.add_argument("name")
    call.add_argument("--args", default="{}",
                      help="Arguments JSON objet")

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
        "deposit", help="Déposer un fichier choisi par l'utilisateur")
    dep.add_argument("file", help="Fichier local à déposer")
    dep.add_argument("--project-id", required=True)
    dep.add_argument("--kind", default=None,
                     choices=["video", "audio", "image", "texte",
                              "lut", "police"],
                     help="Kind déclaré (requis si contenu ambigu)")
    lst = imp_sub.add_parser("list", help="Assets déposés du projet")
    lst.add_argument("--project-id", required=True)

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
    sub.add_parser("catalog", help="Catalogue CLI par groupes "
                                   "(parité cli.catalog MCP Quantum)")
    sub.add_parser("skill", help="SKILL.md généré depuis le registre")
    sub.add_parser("repl", help="Mode interactif")
    # Groupes générés du registre : yourcut <groupe> <action> --args {}
    groupes: dict[str, list[str]] = {}
    for entry in command_catalog():
        groupes.setdefault(entry["group"], []).append(entry["command"])
    for groupe, actions in sorted(groupes.items()):
        if groupe in COMMANDES_RESERVEES:
            continue
        grp = sub.add_parser(groupe, help=f"Outils {groupe}.*")
        grp.add_argument("action", choices=sorted(actions))
        grp.add_argument("--args", default="{}")
    args = parser.parse_args(argv)
    scopes = _parse_scopes(args.scope)
    try:
        validate_scopes(scopes)
    except ScopeError as exc:
        # Usage (code 2), jamais de traceback pour un scope fautif.
        print(f"--scope : {exc}", file=sys.stderr)
        return 2
    if not scopes:
        print("--scope : aucun scope (défaut lecture seule si omis).",
              file=sys.stderr)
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
                detail=args.detail, max_accents=args.max_accents)
        except MusicAnalyzeError as exc:
            _emit({"error": {"code": exc.code, "message": exc.message}},
                  args.json)
            return 1
        _emit(payload, True)
        return 0
    if args.command == "import":
        return _import_cmd(args)
    if args.command == "community":
        return _community(args)
    if args.command == "account":
        return _account_status(args)
    if args.command == "repl":
        return _repl(args.root, scopes, args.json)
    if args.command == "catalog":
        _emit(command_catalog(), args.json)
        return 0
    if args.command == "skill":
        print(skill_markdown(args.root, scopes))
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
    if args.command == "tools":
        specs = list_tools(args.root, scopes)
        if args.tools_command == "list":
            _emit(specs if args.json else
                  "\n".join(s["name"] for s in specs), args.json)
            return 0
        spec = next((s for s in specs
                     if s["name"] in (args.name,
                                      f"yourcut.{args.name}")), None)
        if spec is None:
            _emit({"error": {"code": "unknown_tool",
                             "message": args.name}}, args.json)
            return 1
        _emit(spec, args.json)
        return 0
    if args.command == "call":
        try:
            arguments = json.loads(args.args)
        except ValueError:
            print("--args : JSON invalide", file=sys.stderr)
            return 2
        if not isinstance(arguments, dict):
            print("--args : objet JSON attendu", file=sys.stderr)
            return 2
        code, payload = call_tool(args.root, scopes, args.name, arguments)
        _emit(payload, args.json)
        return code
    if args.command in groupes:
        try:
            arguments = json.loads(args.args)
        except ValueError:
            print("--args : JSON invalide", file=sys.stderr)
            return 2
        if not isinstance(arguments, dict):
            print("--args : objet JSON attendu", file=sys.stderr)
            return 2
        nom = _resolve_group_command(args.command, args.action)
        if nom is None:
            return 2
        code, payload = call_tool(args.root, scopes,
                                  f"yourcut.{nom}", arguments)
        _emit(payload, args.json)
        return code
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
