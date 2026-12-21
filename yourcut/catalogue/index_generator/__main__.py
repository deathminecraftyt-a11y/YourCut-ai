"""CLI dry-run seulement : rapport JSON, aucune écriture possible."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .generator import dry_run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", default="docs/catalogue")
    parser.add_argument("--write", action="store_true",
                        help="refusé : prototype dry-run seulement")
    args = parser.parse_args(argv)
    if args.write:
        print("refusé : dry-run seulement, INDEX.md jamais écrit ici",
              file=sys.stderr)
        return 2
    timestamp = datetime.now(ZoneInfo("Europe/Brussels")).strftime(
        "%Y-%m-%d %H:%M:%S %Z")
    result = dry_run(Path(args.directory), timestamp)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result["index_unchanged"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
