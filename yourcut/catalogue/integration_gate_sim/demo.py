"""Démo rejouable de la porte d'intégration (scénarios 100 % fictifs).

Usage : python3 -m yourcut.catalogue.integration_gate_sim.demo

Chaque scénario est un état *déclaré* inventé pour la démonstration ;
aucune valeur ne décrit l'état réel du dépôt et rien n'est vérifié.
"""

from __future__ import annotations

import json

from .gate import evaluer_etat


def _prouve(ref):
    return {"statut": "prouve", "preuve": ref}


def _tout_prouve():
    return {
        "decisions_p0_immediates": {
            "statut": "prouve",
            "preuve": "fictif:decisions",
            "decisions": {"P0-1": "prise", "P0-7": "prise", "P0-9": "prise"},
        },
        "sauvegarde_hors_vm": {
            "statut": "prouve",
            "preuve": "fictif:sauvegarde",
            "hors_vm": True,
        },
        "gel_registre_noms": _prouve("fictif:gel"),
        "branchement_integration": _prouve("fictif:branchement"),
        "tests_complets": _prouve("fictif:tests"),
        "notices_licences": _prouve("fictif:notices"),
        "agent_loop_approbation": _prouve("fictif:agent_loop"),
        "preuves_release": _prouve("fictif:release_candidate"),
    }


SCENARIOS = {
    "1_etat_vide": {},
    "2_decisions_et_sauvegarde_seulement": {
        "decisions_p0_immediates": _tout_prouve()["decisions_p0_immediates"],
        "sauvegarde_hors_vm": _tout_prouve()["sauvegarde_hors_vm"],
    },
    "3_tout_sauf_agent_loop": {
        **_tout_prouve(),
        "agent_loop_approbation": {"statut": "declare", "preuve": "fictif:affirme"},
    },
    "4_tout_prouve_release_autorisee": _tout_prouve(),
    "5_release_faite_mcp_autorise": {
        **_tout_prouve(),
        "release_publique": _prouve("fictif:release"),
    },
    "6_incoherent_mcp_sans_tests": {
        **_tout_prouve(),
        "tests_complets": {"statut": "echoue"},
        "mcp_quantum_unique": _prouve("fictif:mcp_premature"),
    },
}


def main():
    for nom, etat in SCENARIOS.items():
        print("== scénario fictif :", nom)
        print(json.dumps(evaluer_etat(etat), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
