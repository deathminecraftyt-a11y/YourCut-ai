"""CLI locale d'approbation humaine YourCut (hors MCP).

L'IA connectée au serveur MCP local dépose des demandes (plans et
actions) dans ``<root>/.yourcut-mcp/pending/`` ; **seul l'utilisateur
local** les approuve ou rejette, ici ou dans l'interface YourCut.
Aucun outil MCP n'expose cette approbation.

Usage :

.. code-block:: text

    python3 -m yourcut.mcp.approve --root <dossier des bundles> list
    python3 -m yourcut.mcp.approve --root <dossier> show <id>
    python3 -m yourcut.mcp.approve --root <dossier> approve <id> --hash sha256:<hash exact>
    python3 -m yourcut.mcp.approve --root <dossier> reject <id>

**Contenu exact d'abord, signature ensuite.** ``approve`` affiche
toujours le contenu figé complet de la demande (opérations/diff ou
paramètres d'action, cible, niveau, outil, acteur, expiration) et
son hash exact, puis exige la confirmation de **ce hash** :

- ``--hash sha256:...`` : doit égaler le hash de la demande relue
  au moment de signer (comparaison constante côté
  ``ApprovalInbox.approve``) ; différent = refus, rien n'est signé.
  C'est la seule voie non interactive.
- sans ``--hash`` : terminal interactif uniquement, l'humain tape
  le hash exact affiché. Hors terminal (pipe, script, agent) sans
  ``--hash`` : refus fail-closed, jamais d'approbation à l'aveugle
  par simple identifiant.

Le résumé fourni par l'IA est hors hash et étiqueté comme tel — seul
le contenu figé affiché est approuvé. L'identité de l'approbateur
est dérivée de la session locale (``user:<nom de session>``) : aucun
paramètre ne permet de la déclarer, aucun défaut prévisible ne la
remplace. Elle doit différer de l'acteur de la demande (pas
d'auto-approbation).

``approve`` signe une assertion Ed25519 liée au hash exact avec la
clé appareil hors-ligne (graine hors racine, ``0600``, créée au
premier geste ; seule l'épingle publique entre dans la racine).
Publication et clonage ne sont pas approuvables ici (fermés).
"""

from __future__ import annotations

import argparse
import hmac
import json
import os
import sys

from yourcut.core.terminal_text import sanitize_terminal_text as _s
from yourcut.mcp.agent_loop import AgentLoopError, ApprovalInbox


def _sj(value, indent=2) -> str:
    """JSON affiché : ESC déjà échappé par json.dumps, C1/bidi marqués."""
    return _s(json.dumps(value, ensure_ascii=False, indent=indent,
                         sort_keys=True), allow_newlines=True)


def _record_hash(record: dict):
    """Hash du contenu exact figé (plan ou action), ou None."""
    if record.get("kind") == "plan":
        return record.get("plan_hash")
    if record.get("kind") == "action":
        return record.get("action_hash")
    return None


def _summarize(record: dict) -> str:
    ident = record.get("plan_id") or record.get("approval_request_id")
    kind = record.get("kind")
    state = "approuvé" if record.get("approved") else \
        "rejeté" if record.get("rejected") else "en attente"
    if kind == "plan":
        diff = record.get("diff") or {}
        counts = (f"+{diff.get('added', 0)}/-{diff.get('removed', 0)}"
                  f"/~{diff.get('changed', 0)}"
                  + (" TRONQUÉ" if diff.get("truncated") else ""))
        return (f"{_s(ident)}  plan  "
                f"niveau={_s(record.get('approval_level'))}  "
                f"outil={_s(record.get('tool'))}  "
                f"cible={_s(record.get('target'))}  "
                f"révision {_s(record.get('base_revision'))}→"
                f"{_s(record.get('result_revision'))}  "
                f"diff {_s(counts)}  [{state}]\n"
                f"    hash exact : {_s(record.get('plan_hash'))}\n"
                f"    résumé IA (hors hash, non approuvé) : "
                f"{_s(record.get('summary_fr')) or '(sans résumé)'}")
    return (f"{_s(ident)}  action={_s(record.get('action'))}  "
            f"niveau={_s(record.get('approval_level'))}  "
            f"outil={_s(record.get('tool'))}  "
            f"cible={_s(record.get('target'))}  "
            f"projet={_s(record.get('project_id'))}  [{state}]\n"
            f"    hash exact : {_s(record.get('action_hash'))}")


def _exact_content(record: dict) -> str:
    """Contenu figé complet que l'humain approuve, rien d'autre."""
    lines = [
        "=== Contenu exact à approuver (figé, lié au hash) ===",
        f"demande      : {_s(record.get('plan_id') or record.get('approval_request_id'))}",
        f"type         : {_s(record.get('kind'))}",
        f"hash exact   : {_s(_record_hash(record))}",
        f"niveau       : {_s(record.get('approval_level'))}",
        f"outil        : {_s(record.get('tool'))}",
        f"acteur (IA)  : {_s(record.get('actor_id'))}",
        f"projet       : {_s(record.get('project_id'))}",
        f"cible        : {_sj(record.get('target'), indent=None)}",
        f"expiration   : {_s(record.get('expires_at'))}",
    ]
    if record.get("kind") == "plan":
        lines += [
            f"révisions    : {_s(record.get('base_revision'))}→"
            f"{_s(record.get('result_revision'))}",
            "opérations exactes :",
            _sj(record.get("operations")),
            "diff exact :",
            _sj(record.get("diff")),
            "résumé IA (HORS hash, NON approuvé, ne pas s'y fier) : "
            f"{_s(record.get('summary_fr')) or '(sans résumé)'}",
        ]
    elif record.get("kind") == "action":
        lines += [
            f"action       : {_s(record.get('action'))}",
            "paramètres exacts :",
            _sj(record.get("params")),
        ]
    else:
        lines.append(_sj(record))
    return "\n".join(lines)


def _confirm_exact_hash(record: dict, provided) -> str:
    """Hash confirmé par l'humain, ou AgentLoopError (rien signé)."""
    expected = _record_hash(record)
    if not isinstance(expected, str) or not expected:
        raise AgentLoopError(
            "plan_hash_mismatch",
            "Demande sans hash de contenu exact : approbation refusée.")
    if provided is not None:
        candidate = provided.strip()
    elif sys.stdin.isatty():
        try:
            candidate = input(
                "Tapez le hash exact affiché ci-dessus pour "
                "approuver ce contenu (vide = annuler) : ").strip()
        except EOFError:
            candidate = ""
    else:
        raise AgentLoopError(
            "approval_refused",
            "Approbation non interactive sans --hash : refusée. "
            "Lire le contenu exact (show <id>) puis relancer avec "
            f"--hash {expected} si c'est bien ce contenu.")
    if not candidate or not hmac.compare_digest(candidate, expected):
        raise AgentLoopError(
            "plan_hash_mismatch",
            "Hash confirmé différent du contenu exact affiché : "
            "rien signé, rien approuvé.")
    return expected


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="yourcut-approve",
        description="Approbation humaine locale des demandes IA YourCut "
                    "(hors MCP), sur le contenu exact et son hash.")
    parser.add_argument(
        "--root", default=os.environ.get("YOURCUT_ROOT", "."),
        help="Dossier des bundles *.yourcut (défaut : $YOURCUT_ROOT ou .)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="Lister les demandes en attente")
    for name in ("show", "approve", "reject"):
        cmd = sub.add_parser(name)
        cmd.add_argument("id", help="plan_id ou approval_request_id")
        if name == "approve":
            cmd.add_argument(
                "--hash", dest="hash", default=None,
                help="Hash exact du contenu affiché par show "
                     "(sha256:...) ; requis hors terminal interactif")
    args = parser.parse_args(argv)
    inbox = ApprovalInbox(args.root)
    try:
        if args.command == "list":
            records = inbox.list_pending()
            if not records:
                print("Aucune demande en attente.")
            for record in records:
                print(_summarize(record))
            return 0
        if args.command == "show":
            record = inbox.pending(args.id)
            if record is None:
                print("Demande inconnue ou déjà consommée.",
                      file=sys.stderr)
                return 1
            print(_exact_content(record))
            print("\n--- demande brute complète ---")
            print(_sj(record))
            return 0
        if args.command == "approve":
            record = inbox.pending(args.id)
            if record is None:
                print("Refusé (plan_not_found) : demande inconnue ou "
                      "déjà consommée.", file=sys.stderr)
                return 1
            # Contenu exact affiché avant toute signature, puis
            # confirmation du hash exact (fail-closed).
            print(_exact_content(record))
            confirmed = _confirm_exact_hash(record, args.hash)
            approval = inbox.approve(args.id, expected_hash=confirmed)
            print(f"Approuvé et signé : {_s(approval['id'])} "
                  f"(hash {_s(confirmed)}, "
                  f"par {_s(approval['approver_id'])}, "
                  f"clé {_s(approval.get('kid'))}, "
                  f"jti {_s(approval.get('jti'))}). "
                  "L'IA peut réappeler l'outil d'écriture.")
            return 0
        rejection = inbox.reject(args.id)
        print(f"Rejeté : {_s(rejection['id'])} "
              f"(par {_s(rejection['approver_id'])}). "
              "Rien ne sera modifié.")
        return 0
    except AgentLoopError as exc:
        print(f"Refusé ({_s(exc.code)}) : {_s(exc.message)}",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
