"""CLI locale stock : ``python -m yourcut.stock …`` (ressources §4).

Commandes : ``sources`` (catalogue typé), ``search`` (Openverse /
Wikimedia sans clé, filtres NC/ND/SA), ``import`` (revérification
licence + téléchargement + dépôt confiné avec preuve §2),
``credits`` (bloc crédits + preuve du projet). Sortie JSON stable
pour les IA ; erreurs typées sur stderr, code de sortie 1.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Optional

from yourcut.stock.clients import StockError
from yourcut.stock.service import import_stock, project_credits, search_stock
from yourcut.stock.sfx import import_sfx, search_sfx, sfx_catalogue
from yourcut.stock.sources import SOURCES


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="yourcut-stock",
        description="Assets libres sans clé (Openverse CC0 + "
                    "Wikimedia licence par fichier), preuve par "
                    "asset, filtres NC/ND/SA. Pixabay en pause.")
    parser.add_argument("--root", default=".",
                        help="Dossier des bundles *.yourcut")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("sources", help="Catalogue typé des sources (§4.1)")

    search = sub.add_parser("search", help="Rechercher (sans clé)")
    search.add_argument("query")
    search.add_argument("--kind", required=True,
                        choices=["video", "audio", "image"])
    search.add_argument("--n", type=int, default=10)
    search.add_argument("--allow-ccby", action="store_true",
                        help="Accepter CC BY (crédit obligatoire)")
    search.add_argument("--allow-sa", action="store_true",
                        help="Accepter CC BY-SA (accord explicite)")

    imp = sub.add_parser(
        "import", help="Importer avec revérification + preuve")
    imp.add_argument("--source", required=True,
                     choices=["openverse", "wikimedia"])
    imp.add_argument("--source-id", required=True,
                     help="Id Openverse ou titre File:… Wikimedia")
    imp.add_argument("--kind", required=True,
                     choices=["video", "audio", "image"])
    imp.add_argument("--project-id", required=True)
    imp.add_argument("--allow-ccby", action="store_true")
    imp.add_argument("--allow-sa", action="store_true")

    credits = sub.add_parser(
        "credits", help="Bloc crédits + preuve de licence du projet")
    credits.add_argument("--project-id", required=True)

    sfx = sub.add_parser(
        "sfx", help="Effets sonores : sources auditées seulement "
                    "(Freesound CC0 via Openverse, sans clé)")
    sfx_sub = sfx.add_subparsers(dest="sfx_command", required=True)
    sfx_sub.add_parser(
        "sources", help="Catalogue SFX + verdicts d'audit "
                        "2026-12-22 (connectable en direct : "
                        "Freesound CC0 seul)")
    sfx_search = sfx_sub.add_parser(
        "search", help="Rechercher un SFX (Freesound CC0 via Openverse)")
    sfx_search.add_argument("query")
    sfx_search.add_argument("--n", type=int, default=12)
    sfx_search.add_argument("--allow-ccby", action="store_true",
                            help="Accepter CC BY (crédit obligatoire)")
    sfx_import = sfx_sub.add_parser(
        "import", help="Importer un SFX avec revérification + preuve")
    sfx_import.add_argument("--source-id", required=True,
                            help="Id Openverse du son Freesound")
    sfx_import.add_argument("--project-id", required=True)
    sfx_import.add_argument("--allow-ccby", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.command == "sources":
            payload = {"sources": [s.to_dict() for s in SOURCES]}
        elif args.command == "search":
            payload = search_stock(
                args.query, args.kind, n=args.n,
                allow_ccby=args.allow_ccby, allow_sa=args.allow_sa)
        elif args.command == "import":
            payload = import_stock(
                args.root, args.project_id, source=args.source,
                source_id=args.source_id, kind=args.kind,
                allow_ccby=args.allow_ccby, allow_sa=args.allow_sa)
        elif args.command == "sfx":
            if args.sfx_command == "sources":
                payload = sfx_catalogue()
            elif args.sfx_command == "search":
                payload = search_sfx(args.query, n=args.n,
                                     allow_ccby=args.allow_ccby)
            else:
                payload = import_sfx(
                    args.root, args.project_id,
                    source_id=args.source_id,
                    allow_ccby=args.allow_ccby)
        else:
            payload = project_credits(args.root, args.project_id)
    except StockError as exc:
        print(json.dumps({"error": exc.code,
                          "message_fr": exc.message_fr},
                         ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
