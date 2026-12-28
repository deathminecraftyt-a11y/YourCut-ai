"""CLI ``yourcut library search`` (JSON, hors ligne).

La section privée exige ``--private`` explicite et le manifeste
privé sur l'appareil (``YOURCUT_PRIVATE_LIBRARY_MANIFEST``).
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from .catalogue import LibraryError, library_status, search_library

__all__ = ["main", "dispatch", "add_arguments"]


def dispatch(command: str, **kwargs: Any) -> tuple[int, dict]:
    try:
        if command == "search":
            return 0, search_library(
                kwargs.get("query") or "",
                kind=kwargs.get("kind"), category=kwargs.get("category"),
                licence=kwargs.get("licence"),
                usage_amv=kwargs.get("usage_amv"),
                orientation=kwargs.get("orientation"),
                max_duration_s=kwargs.get("max_duration_s"),
                private=bool(kwargs.get("private")),
                limit=int(kwargs.get("limit") or 20))
        if command == "status":
            return 0, library_status(private=bool(kwargs.get("private")))
    except LibraryError as exc:
        return 1, {"error": {"code": exc.code, "message": exc.message_fr}}
    return 2, {"error": {"code": "unknown_command",
                         "message": f"Commande inconnue : {command}"}}


def add_arguments(sub: argparse._SubParsersAction) -> None:
    s = sub.add_parser("search", help="Recherche bibliothèque unifiée")
    s.add_argument("query", nargs="?", default="")
    s.add_argument("--kind", default=None,
                   help="musique|sfx|sound_fx|fx|clip|voix")
    s.add_argument("--category", default=None)
    s.add_argument("--licence", default=None)
    s.add_argument("--usage-amv", default=None)
    s.add_argument("--orientation", default=None,
                   choices=["vertical", "horizontal"])
    s.add_argument("--max-duration-s", type=float, default=None)
    s.add_argument("--private", action="store_true",
                   help="Section privée nous seulement (exclue par défaut)")
    s.add_argument("--limit", type=int, default=20)
    st = sub.add_parser("status", help="État bibliothèque publique/privée")
    st.add_argument("--private", action="store_true")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="yourcut library")
    sub = parser.add_subparsers(dest="library_command", required=True)
    add_arguments(sub)
    args = parser.parse_args(argv)
    code, payload = dispatch(
        args.library_command,
        **{k: v for k, v in vars(args).items() if k != "library_command"})
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
