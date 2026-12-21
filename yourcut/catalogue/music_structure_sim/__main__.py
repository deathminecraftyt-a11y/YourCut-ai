"""Démo rejouable : structure déclarée fictive, proposition seulement.

Usage : python3 -m yourcut.catalogue.music_structure_sim
"""

import json

from .contract import HOST_SCHEMA, REQUEST_SCHEMA, propose_music_structure

HOST = {
    "schema": HOST_SCHEMA,
    "asset_id": "asset-demo-001",
    "duration": 180,
    "licence": "sous_licence",
    "tempo_bpm": 120,
    "key": "do_majeur",
    "sections": [
        {"section_id": "s1", "type": "intro", "start": 0, "end": 12,
         "energy": {"num": 1, "den": 5}, "confidence": {"num": 9, "den": 10}},
        {"section_id": "s2", "type": "couplet", "start": 12, "end": 48,
         "energy": {"num": 1, "den": 2}, "confidence": {"num": 4, "den": 5}},
        {"section_id": "s3", "type": "refrain", "start": 48, "end": 84,
         "energy": {"num": 9, "den": 10}, "confidence": {"num": 9, "den": 10}},
        {"section_id": "s4", "type": "pont", "start": 84, "end": 108,
         "energy": {"num": 2, "den": 5}, "confidence": {"num": 3, "den": 5}},
        {"section_id": "s5", "type": "refrain", "start": 108, "end": 156,
         "energy": {"num": 9, "den": 10}, "confidence": {"num": 9, "den": 10}},
        {"section_id": "s6", "type": "outro", "start": 156, "end": 180,
         "energy": {"num": 1, "den": 4}, "confidence": {"num": 4, "den": 5}},
    ],
}

REQUEST = {
    "schema": REQUEST_SCHEMA,
    "usage": "montage_court",
    "target_duration": 60,
    "preferred_types": ["refrain"],
    "edge_margin": 2,
    "max_candidates": 8,
}


def main() -> None:
    proposal = propose_music_structure(HOST, REQUEST)
    print(json.dumps(proposal, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
