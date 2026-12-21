"""CLI de la garde release-notes : lit un fichier, ne publie rien.

Usage, depuis la racine du dépôt :
    python3 -m yourcut.catalogue.release_notes_gate <notes.md> [--json]

Code de sortie : 0 si la publication n'est pas refusée, 2 si elle
l'est, 1 si le fichier est illisible.
"""
import argparse
import json
import sys
from dataclasses import asdict

from .gate import evaluate_release_notes, format_report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("notes", help="fichier Markdown des notes à contrôler")
    parser.add_argument("--json", action="store_true",
                        help="rapport JSON au lieu du texte")
    args = parser.parse_args(argv)
    try:
        with open(args.notes, encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        print(f"ERREUR lecture {args.notes} : {exc}", file=sys.stderr)
        return 1
    result = evaluate_release_notes(text)
    if args.json:
        print(json.dumps({
            "source": args.notes,
            "ok": result.ok,
            "errors": [asdict(issue) for issue in result.errors],
            "warnings": [asdict(issue) for issue in result.warnings],
        }, ensure_ascii=False, indent=2))
    else:
        print(format_report(result, args.notes))
    return 0 if result.ok else 2


if __name__ == "__main__":
    sys.exit(main())
