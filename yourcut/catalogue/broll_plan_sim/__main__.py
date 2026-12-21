"""Démo rejouable : python3 -m yourcut.catalogue.broll_plan_sim"""
import json

from .contract import plan_broll
from .fixtures import fresh

if __name__ == "__main__":
    host, request = fresh()
    print(json.dumps(plan_broll(host, request), indent=2, ensure_ascii=False))
