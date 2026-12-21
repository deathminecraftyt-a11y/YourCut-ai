"""CLI : python3 -m yourcut.qa <fichier> [preset] ; exit 0 pass/warn, 2 fail."""
import json
import sys

from .analyze import analyze
from .runner import QaError


def main(argv):
    if len(argv) < 2:
        print("usage: python3 -m yourcut.qa <fichier> [preset]", file=sys.stderr)
        return 1
    try:
        report = analyze(argv[1], argv[2] if len(argv) > 2 else "shorts-1080x1920-30")
    except QaError as exc:
        print(f"erreur environnement: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "fail" else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
