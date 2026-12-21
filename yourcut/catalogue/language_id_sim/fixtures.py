"""Fixture déclarative rejouable — aucun média, aucun texte réel."""

from __future__ import annotations

import copy


def demande_exemple() -> dict:
    """Demande fraîche à chaque appel (mutation sans effet de bord)."""
    return copy.deepcopy({
        "asset_id": "asset_demo_001",
        "duree_ms": 12_000,
        "longueur_texte_caracteres": 400,
        "modele": {
            "nom": "lid-declare-demo",
            "version": "1.2.3",
            "sha256": "a" * 64,
            "licence_code": "Apache-2.0",
            "licence_poids": "CC-BY-4.0",
        },
        "type_scores": "probabilites",
        "candidats_exhaustifs": False,
        "seuil_confiance": {"numerateur": 3, "denominateur": 5},
        "marge_minimale": {"numerateur": 1, "denominateur": 5},
        "politique_mixte": "signaler_sans_forcer",
        "politique_agregat": "proportions_par_segment",
        "langue_attendue": "fr-BE",
        "langue_cible": "fr-BE",
        "segments": [
            {
                "segment_id": "seg_audio_1",
                "type_segment": "audio",
                "debut": 0,
                "fin": 5_000,
                "script_declare": None,
                "candidats": [
                    {"langue": "fr-BE",
                     "score": {"numerateur": 4, "denominateur": 5}},
                    {"langue": "nl-BE",
                     "score": {"numerateur": 1, "denominateur": 10}},
                ],
            },
            {
                "segment_id": "seg_texte_1",
                "type_segment": "texte",
                "debut": 0,
                "fin": 120,
                "script_declare": "Latn",
                "candidats": [
                    {"langue": "en",
                     "score": {"numerateur": 7, "denominateur": 10}},
                    {"langue": "fr",
                     "score": {"numerateur": 1, "denominateur": 5}},
                ],
            },
            {
                "segment_id": "seg_audio_2",
                "type_segment": "audio",
                "debut": 5_000,
                "fin": 9_000,
                "script_declare": None,
                "candidats": [
                    {"langue": "fr",
                     "score": {"numerateur": 9, "denominateur": 20}},
                    {"langue": "en",
                     "score": {"numerateur": 2, "denominateur": 5}},
                ],
            },
        ],
    })
