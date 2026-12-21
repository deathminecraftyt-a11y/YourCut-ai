"""CLI : python3 -m yourcut.catalogue.queue_manager_wrapper --root <tmp> [--check]"""

from .enveloppe import main

if __name__ == "__main__":
    raise SystemExit(main())
