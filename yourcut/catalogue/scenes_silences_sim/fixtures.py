"""Fixtures déterministes du contrat scènes/silences (synthétiques).

Aucun média réel : des signaux chiffrés dont le résultat attendu est
calculable à la main. Voir test_contract.py pour les attendus.
"""

from .contract import SCHEMA

# 20 s : coupes de scène franches à 5 s (score 54, seuil 27) et
# 12 s (score 81) ; pic à 5,4 s écarté par min_scene_len_s=1,0 ;
# pic final à 19,6 s écarté (dernière scène < 1,0 s).
# Silences : [2, 4] à -60 dB (seuil -50) et [14, 17] à -55 dB ;
# creux bref [8, 8,4] écarté par min_silence_s=0,5.
FIXTURE_REQUEST = {
    "schema": SCHEMA,
    "asset_id": "asset_fixture_001",
    "duration_s": 20.0,
    "scene": {"method": "content", "threshold": 27.0,
              "min_scene_len_s": 1.0},
    "silence": {"noise_db": -50.0, "min_silence_s": 0.5},
    "confidence_min": 0.0,
    "frame_scores": [
        [0.0, 0.0], [2.5, 3.0], [5.0, 54.0], [5.4, 90.0],
        [8.0, 10.0], [12.0, 81.0], [16.0, 5.0], [19.6, 99.0],
    ],
    "audio_levels_db": [
        [0.0, -20.0], [2.0, -60.0], [4.0, -18.0], [8.0, -70.0],
        [8.4, -15.0], [14.0, -55.0], [17.0, -22.0],
    ],
}

# Attendus calculés à la main :
# - scènes [0,5] conf 1.0 ; [5,12] conf 54/(54+27)=0.666667 ;
#   [12,20] conf 81/(81+27)=0.75.
# - silences [2,4] : marge 10 dB, durée 2 s -> 0.5+0.25+0.2=0.95 ;
#   [14,17] : marge 5 dB, durée 3 s -> 0.5+0.125+0.2=0.825.
FIXTURE_EXPECTED_SEGMENTS = [
    {"kind": "scene", "start_s": 0.0, "end_s": 5.0, "confidence": 1.0},
    {"kind": "scene", "start_s": 5.0, "end_s": 12.0,
     "confidence": 0.666667},
    {"kind": "scene", "start_s": 12.0, "end_s": 20.0,
     "confidence": 0.75},
    {"kind": "silence", "start_s": 2.0, "end_s": 4.0,
     "confidence": 0.95},
    {"kind": "silence", "start_s": 14.0, "end_s": 17.0,
     "confidence": 0.825},
]
