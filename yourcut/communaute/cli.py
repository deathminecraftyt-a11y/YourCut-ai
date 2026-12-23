#!/usr/bin/env python3
"""CLI communautaire YourCut.

    python3 -m yourcut.communaute seed
    python3 -m yourcut.communaute list [--kind lut]
    python3 -m yourcut.communaute search "bleu royal"
    python3 -m yourcut.communaute validate mon-pack.json
    python3 -m yourcut.communaute publish mon-pack.json
    python3 -m yourcut.communaute install <id>[@version]
    python3 -m yourcut.communaute uninstall <id> | installed
    python3 -m yourcut.communaute report <id> "raison"
    python3 -m yourcut.communaute moderate <id> hide|restore|remove [--reason ...]
    python3 -m yourcut.communaute catalogue > catalogue.json

Registre : $YOURCUT_COMMUNAUTE_DIR ou ~/.local/share/yourcut/communaute
(surchargeable par --root). Publication publique immédiate après
validation déclarative ; modération après coup (voir README.md).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .pack import PackError, validate_pack
from .registre import Registry, RegistryError

HERE = Path(__file__).resolve().parent


def default_root() -> Path:
    env = os.environ.get("YOURCUT_COMMUNAUTE_DIR")
    return Path(env) if env else Path.home() / ".local/share/yourcut/communaute"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="yourcut-communaute",
                                 description="Ajouts communautaires YourCut")
    ap.add_argument("--root", type=Path, default=None, help="dossier du registre")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed", help="publier les exemples fournis")
    p = sub.add_parser("list"); p.add_argument("--kind"); p.add_argument("--admin", action="store_true")
    p = sub.add_parser("search"); p.add_argument("query"); p.add_argument("--kind")
    p = sub.add_parser("validate"); p.add_argument("file")
    p = sub.add_parser("publish"); p.add_argument("file")
    p = sub.add_parser("install"); p.add_argument("ref", help="id ou id@version")
    p = sub.add_parser("uninstall"); p.add_argument("id")
    sub.add_parser("installed")
    p = sub.add_parser("report"); p.add_argument("id"); p.add_argument("reason")
    p.add_argument("--by", default="anonyme")
    p = sub.add_parser("moderate"); p.add_argument("id")
    p.add_argument("action", choices=["hide", "restore", "remove"])
    p.add_argument("--reason", default=""); p.add_argument("--by", default="admin")
    sub.add_parser("catalogue", help="catalogue public JSON sur stdout")
    args = ap.parse_args(argv)
    reg = Registry(args.root or default_root())

    try:
        if args.cmd == "seed":
            for f in sorted((HERE / "examples").glob("*.json")):
                e = reg.publish_file(f)
                print(f"publié {e['id']}@{e['version']} ({e['kind_fr']})")
        elif args.cmd == "validate":
            pack = validate_pack(json.loads(Path(args.file).read_text(encoding="utf-8")))
            print(f"valide : {pack['id']}@{pack['version']} ({pack['kind']})")
        elif args.cmd == "publish":
            e = reg.publish_file(args.file)
            print(f"publié publiquement : {e['id']}@{e['version']} sha256={e['hash']}")
        elif args.cmd in ("list", "search"):
            rows = (reg.list_packs(kind=args.kind, include_hidden=args.admin)
                    if args.cmd == "list" else reg.search(args.query, kind=args.kind))
            for e in rows:
                print(f"{e['id']}@{e['version']}\t{e['kind_fr']}\t{e['title']}"
                      f"\tpar {e['author']['name']}\t[{', '.join(e['tags'])}]")
            print(f"{len(rows)} pack(s)")
        elif args.cmd == "install":
            pack_id, _, version = args.ref.partition("@")
            r = reg.install(pack_id, version or None)
            print(f"installé {r['id']}@{r['version']} sha256={r['hash']}")
        elif args.cmd == "uninstall":
            print("désinstallé" if reg.uninstall(args.id) else "non installé")
        elif args.cmd == "installed":
            for r in reg.installed():
                print(f"{r['id']}@{r['version']}\t{r['title']}")
        elif args.cmd == "report":
            reg.report(args.id, args.reason, by=args.by)
            print("signalement enregistré (modération après coup)")
        elif args.cmd == "moderate":
            # Portée locale assumée : cette CLI modère le registre de
            # cette machine seulement, jamais un service public
            # (celui-ci exigera un whoami admin serveur).
            r = reg.moderate(args.id, args.action, reason=args.reason,
                             by=args.by, local_owner=True)
            print(f"{r['id']} : {r['status']} (modération locale, "
                  "registre de cette machine uniquement)")
        elif args.cmd == "catalogue":
            json.dump(reg.catalogue(), sys.stdout, ensure_ascii=False, indent=2)
            print()
    except (PackError, RegistryError, json.JSONDecodeError, OSError) as exc:
        print(f"erreur : {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
