"""Démo : python3 -m yourcut.catalogue.safe_zone_qc_sim"""

import json

from .fixtures import marges_declarees, vertical_a_revoir, vertical_conforme
from .qc import evaluate_safe_zones

if __name__ == "__main__":
    for fixture in (vertical_conforme, vertical_a_revoir, marges_declarees):
        report = evaluate_safe_zones(fixture())
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
