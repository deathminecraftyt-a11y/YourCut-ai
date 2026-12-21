"""Demonstration rejouable, donnees simulees uniquement.

Usage : python3 -m yourcut.catalogue.audio_event_sim
"""

import json

from .contrat import proposer_evenements_audio


def _r(num, den=1):
    return {"num": num, "den": den}


def main() -> None:
    hote = {
        "asset_id": "asset-demo-1",
        "duree": _r(60),
        "modele": None,
        "candidats": [
            {"id": "ev-1", "type": "applaudissements", "debut": _r(2),
             "fin": _r(5), "confiance": _r(9, 10), "origine": "simulee"},
            {"id": "ev-2", "type": "applaudissements", "debut": _r(11, 2),
             "fin": _r(8), "confiance": _r(4, 5), "origine": "simulee"},
            {"id": "ev-3", "type": "parole", "debut": _r(10),
             "fin": _r(20), "confiance": _r(3, 4), "origine": "simulee"},
            {"id": "ev-4", "type": "silence", "debut": _r(20),
             "fin": _r(22), "confiance": _r(1), "origine": "simulee"},
        ],
    }
    demande = {
        "types_inclus": ["applaudissements", "parole", "silence"],
        "confiance_minimale": _r(1, 2),
        "duree_min_par_evenement": _r(1, 2),
        "duree_max_par_evenement": _r(30),
        "politique_chevauchements": "signaler",
        "fusion": {"ecart_max": _r(1)},
        "limite_resultats": 50,
    }
    print(json.dumps(
        proposer_evenements_audio(hote, demande),
        ensure_ascii=False, indent=2, sort_keys=True,
    ))


if __name__ == "__main__":
    main()
