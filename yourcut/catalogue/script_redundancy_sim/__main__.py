"""Démo rejouable : python3 -m yourcut.catalogue.script_redundancy_sim"""
import json

from .redundancy import analyze

DEMO = {
    "segments": [
        {"id": "seg-intro", "order": 0, "word_count": 40, "role": "intro",
         "longest_sentence_words": 18, "information_units": 12,
         "fingerprint": "a" * 32},
        {"id": "seg-corps", "order": 1, "word_count": 90, "role": "body",
         "longest_sentence_words": 30, "information_units": 60,
         "fingerprint": "b" * 32},
        {"id": "seg-repete", "order": 2, "word_count": 40, "role": "body",
         "longest_sentence_words": 18, "information_units": 12,
         "fingerprint": "a" * 32},
        {"id": "seg-recap", "order": 3, "word_count": 40, "role": "recap",
         "longest_sentence_words": 18, "information_units": 12,
         "fingerprint": "a" * 32},
    ],
    "similarities": [
        {"a": "seg-intro", "b": "seg-corps", "similarity_permille": 860},
    ],
    "policy": {
        "similarity_threshold_permille": 850,
        "comparison_window": 3,
        "max_segment_words": 80,
        "max_sentence_words": 25,
        "max_information_density_permille": 600,
        "exempt_roles": ["recap"],
    },
}

if __name__ == "__main__":
    print(json.dumps(analyze(DEMO), ensure_ascii=False, indent=2,
                     sort_keys=True))
