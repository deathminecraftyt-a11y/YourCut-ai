"""Point d'entrée ``python -m yourcut.stock``."""

import sys

from yourcut.stock.cli import main

if __name__ == "__main__":
    sys.exit(main())
