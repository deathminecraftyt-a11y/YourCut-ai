#!/usr/bin/env bash
# Validation packaging YourCut — même commande en local et en CI.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 packaging/validate.py
