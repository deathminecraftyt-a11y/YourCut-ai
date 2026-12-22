"""CLI locale du catalogue de sources libres (lecture seule).

Surface IA comme ``music analyze`` / ``scenes analyze`` : JSON
stable, aucun réseau, aucune clé. Utilisée par ``yourcut sources``
(CLI principale) et ``python3 -m yourcut.stock_sources``.
Codes : 0 ok, 1 refus/inconnu, 2 usage.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Optional

from .catalogue import check_usage, get_source, list_sources

__all__ = ["main", "dispatch", "add_arguments"]


def dispatch(command: str, **kwargs: Any) -> tuple[int, dict]:
    """Exécute list/show/check, renvoie (code, payload JSON)."""
    if command == "list":
        try:
            return 0, list_sources(
                kind=kwargs.get("kind"), status=kwargs.get("status"),
                platform=kwargs.get("platform"),
                usable_only=bool(kwargs.get("usable_only")))
        except ValueError as exc:
            return 2, {"error": {"code": "invalid_filter",
                                 "message": str(exc)}}
    if command == "show":
        source = get_source(str(kwargs.get("id") or ""))
        if source is None:
            return 1, {"error": {
                "code": "unknown_source",
                "message": f"Source inconnue : {kwargs.get('id')!r} "
                           "(voir `yourcut sources list`)"}}
        return 0, source.to_dict()
    if command == "check":
        payload = check_usage(
            str(kwargs.get("source") or ""),
            licence_label=kwargs.get("licence"),
            attribution_provided=bool(kwargs.get("attribution")),
            commercial=bool(kwargs.get("commercial", True)),
            platform=kwargs.get("platform"),
            allow_share_alike=bool(kwargs.get("allow_share_alike")))
        return (1 if payload["verdict"] == "refused" else 0), payload
    return 2, {"error": {"code": "unknown_command",
                         "message": f"Commande inconnue : {command}"}}


def add_arguments(sub: argparse._SubParsersAction) -> None:
    """Sous-commandes list/show/check sur un parser ``sources``."""
    lst = sub.add_parser("list", help="Catalogue filtré (JSON)")
    lst.add_argument("--kind", choices=["clip", "musique", "sfx"],
                     default=None)
    lst.add_argument("--status", default=None,
                     help="active|manual_only|verify_per_asset|"
                          "paused_user_decision|api_keys_paused|"
                          "paid_protection|risky_free")
    lst.add_argument("--platform", default=None,
                     help="youtube|tiktok|instagram…")
    lst.add_argument("--usable-only", action="store_true",
                     help="Seulement utilisables sans achat/clé")
    show = sub.add_parser("show", help="Une source par id")
    show.add_argument("id")
    chk = sub.add_parser(
        "check", help="Garde-fou licence avant usage d'un asset")
    chk.add_argument("--source", required=True)
    chk.add_argument("--licence", default=None,
                     help="Licence exacte de l'asset, ex. 'CC BY 4.0'")
    chk.add_argument("--attribution", action="store_true",
                     help="Crédit requis fourni dans la description")
    chk.add_argument("--platform", default=None)
    chk.add_argument("--commercial", action=argparse.BooleanOptionalAction,
                     default=True,
                     help="Usage monétisé (défaut) / --no-commercial")
    chk.add_argument("--allow-share-alike", action="store_true",
                     help="Accord explicite Nlox pour CC BY-SA")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="yourcut sources",
        description="Catalogue typé des sources libres de droits "
                    "(lecture seule, aucun réseau/clé/achat).")
    sub = parser.add_subparsers(dest="sources_command", required=True)
    add_arguments(sub)
    args = parser.parse_args(argv)
    code, payload = dispatch(
        args.sources_command,
        **{k: v for k, v in vars(args).items()
           if k != "sources_command"})
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
