"""Démo du gate : un plan conforme, un plan refusé. Aucun rendu.

Lancer depuis la racine du dépôt :
    python3 -m yourcut.catalogue.captions_runner_gate_sim.demo
"""
from __future__ import annotations

from .fixtures import NOW, broken_plan, valid_plan
from .gate import evaluate


def main() -> None:
    for label, plan in (("conforme", valid_plan()), ("refusé", broken_plan())):
        report = evaluate(plan, now=NOW)
        print(f"[{label}] job={report.job_id} passed={report.passed} "
              f"render_performed={report.render_performed}")
        print(f"  empreinte plan : {report.plan_fingerprint[:16]}…")
        for violation in report.violations:
            print(f"  - {violation.code} : {violation.detail}")


if __name__ == "__main__":
    main()
