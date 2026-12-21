"""Démo locale : affiche une proposition de manifeste (aucun fichier écrit)."""

import json

from .contract import SCHEMA, build_provenance_manifest

SAMPLE = {
    "schema": SCHEMA,
    "export_id": "export_demo_1",
    "export_asset_id": "asset_final",
    "assets": [
        {"asset_id": "asset_camera", "kind": "video",
         "origin": "human_capture", "licence": "user_owned",
         "contains_ai": False},
        {"asset_id": "asset_voice_ai", "kind": "audio",
         "origin": "ai_generated", "licence": "commercial",
         "contains_ai": True},
        {"asset_id": "asset_final", "kind": "video",
         "origin": "user_import", "licence": "user_owned",
         "contains_ai": True},
    ],
    "operations": [
        {"operation_id": "op_voice_gen", "type": "ai_generation",
         "input_asset_ids": [], "output_asset_id": "asset_voice_ai"},
        {"operation_id": "op_export", "type": "export",
         "input_asset_ids": ["asset_camera", "asset_voice_ai"],
         "output_asset_id": "asset_final"},
    ],
    "disclosures": [
        {"disclosure_id": "disc_voice", "kind": "ai_voice",
         "wording_code": "synthetic_voice",
         "asset_ids": ["asset_voice_ai", "asset_final"]},
    ],
}

if __name__ == "__main__":
    print(json.dumps(build_provenance_manifest(SAMPLE),
                     indent=2, sort_keys=True, ensure_ascii=False))
