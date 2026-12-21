"""Démo synthétique : affiche le verdict de revue, n'applique rien."""

import json

from .contract import evaluer_densite_texte
from .fixtures import requete_conforme

if __name__ == "__main__":
    print(json.dumps(evaluer_densite_texte(requete_conforme()),
                     ensure_ascii=False, indent=2, sort_keys=True))
