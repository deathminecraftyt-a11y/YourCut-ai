"""Démo : verdicts des deux fixtures, en JSON (proposition de revue)."""
from __future__ import annotations

import json

from .fixtures import broken_voiceover, clean_voiceover
from .qc import evaluate_voiceover_timing


def main() -> None:
    for name, payload in (("clean", clean_voiceover()),
                          ("broken", broken_voiceover())):
        report = evaluate_voiceover_timing(payload)
        print(json.dumps({
            "fixture": name,
            "verdict": report["verdict"],
            "applied": report["applied"],
            "worst_segment_id": report["worst_segment_id"],
            "violation_codes": [v["code"] for v in report["violations"]],
            "warning_codes": [w["code"] for w in report["warnings"]],
        }, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
