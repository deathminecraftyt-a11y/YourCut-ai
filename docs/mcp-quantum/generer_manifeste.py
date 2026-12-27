#!/usr/bin/env python3
"""Génère le manifeste d'intégration YourCut -> MCP Quantum UNIQUE.

YourCut est déployé dans le MCP Quantum unique (au 2026-12-23
19:09 CET, sonde live agent 38 : guide v1.51.0, 199 outils,
92 yourcut.* = 85 dispatch + 7 méta relais côté serveur MCP,
hors manifeste). Ce manifeste décrit 92 dispatch (L15 proxies
asset_proxy_* + L16 multicam_create/multicam_get + L18 Lottie
lottie_import/lottie_export, 85 -> 88 -> 90 -> 92) ; depuis,
117 dispatch (audit MCP 2026-12-26), 127 (10 outils des
7 modes unifiés, 2026-12-26) puis 129 (media_organize +
timeline_analyze, 2026-12-27), puis 167 (intégration vague50
2026-12-27 : workspace/timeline_sync/automation/wave12/
transcript/library/scene3d) en local, à déployer avec bump de
guide, pas avant. Ce script ne déploie rien,
n'ouvre aucun réseau et ne contient aucun secret. Le manifeste est
DÉRIVÉ des sources de vérité locales (registre, table des scopes,
specs du serveur local) — jamais recopié à la main. Toute dérive
entre ces sources fait échouer la génération (fail-closed) plutôt
que de produire un manifeste mensonger. Régénérer uniquement dans
le lot intégrateur : manifeste + bump GUIDE_VERSION + connecteur
dans le même lot (voir ERREURS-PAGINATION.md §5).

Usage :
    python3 docs/mcp-quantum/generer_manifeste.py           # écrit manifeste.json
    python3 docs/mcp-quantum/generer_manifeste.py --check   # vérifie sans écrire
"""
from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE))

from yourcut.core.read_tools import tool_specs  # noqa: E402
from yourcut.mcp import registry, scopes, server  # noqa: E402
from yourcut.mcp.relay import CAPABILITIES  # noqa: E402

SORTIE = Path(__file__).with_name("manifeste.json")
VERSION_MANIFESTE = "1.0.0"


class Derive(Exception):
    """Incohérence entre sources de vérité : génération refusée."""


def _hash_json(obj) -> str:
    brut = json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(brut).hexdigest()


def construire() -> dict:
    specs = (list(tool_specs()) + server.JOB_READ_SPECS
             + server.CANONICAL_TOOL_SPECS + server.WRITE_TOOL_SPECS
             + server.EXTRA_TOOL_SPECS
             + server.MODES_TOOL_SPECS
             + server.MEDIA_ORGANIZE_TOOL_SPECS
             + server.WORKSPACE_TOOL_SPECS
             + server.TIMELINE_SYNC_TOOL_SPECS
             + server.TRANSCRIPT_TOOL_SPECS
             + server.SCENE3D_TOOL_SPECS
             + server.INTERPOLATION_TOOL_SPECS)
    par_nom = {}
    for spec in specs:
        if spec["name"] in par_nom:
            raise Derive(f"spec dupliquée : {spec['name']}")
        par_nom[spec["name"]] = spec

    # 1. specs serveur == table des scopes, exactement.
    if set(par_nom) != set(scopes.TOOL_SCOPES):
        raise Derive(
            "specs/scopes divergent : "
            f"specs-seules={sorted(set(par_nom) - set(scopes.TOOL_SCOPES))} "
            f"scopes-seuls={sorted(set(scopes.TOOL_SCOPES) - set(par_nom))}")
    # 2. scope de chaque spec == scope de la table.
    for nom, spec in par_nom.items():
        if spec.get("scope") != scopes.TOOL_SCOPES[nom]:
            raise Derive(f"scope incohérent pour {nom}")
    # 3. approbation connue pour chaque outil exposé.
    if set(scopes.TOOL_APPROVAL) != set(scopes.TOOL_SCOPES):
        raise Derive("TOOL_APPROVAL ne couvre pas exactement TOOL_SCOPES")
    # 4. capacités du relais local == outils exposés (préfixe retiré).
    if sorted(CAPABILITIES) != sorted(
            n.removeprefix("yourcut.") for n in scopes.TOOL_SCOPES):
        raise Derive("capacités relais != outils exposés")
    # 5. aucun outil hors registre gelé ; les non-branchés sont exclus.
    entrees = {e.nom_complet: e for e in registry.ENTREES}
    for nom in par_nom:
        if nom not in entrees:
            raise Derive(f"outil hors registre gelé : {nom}")
        if entrees[nom].scope != scopes.TOOL_SCOPES[nom]:
            raise Derive(f"scope registre != scopes pour {nom}")
    exclus = [e for e in registry.ENTREES
              if e.nom_complet not in par_nom]
    for e in exclus:
        if e.statut == "branche":
            raise Derive(f"outil branché absent des specs : {e.nom_complet}")

    outils = []
    for nom in sorted(par_nom):
        spec, entree = par_nom[nom], entrees[nom]
        outils.append({
            "name": nom,
            "description_fr": spec["description"],
            "scope": scopes.TOOL_SCOPES[nom],
            "approval": scopes.TOOL_APPROVAL[nom],
            "annotations": spec["annotations"],
            "input_schema_sha256": _hash_json(spec["inputSchema"]),
            "output_schema_sha256": _hash_json(spec["outputSchema"]),
            "registry": {"zone": entree.zone, "statut": entree.statut,
                         "vague": entree.vague},
        })

    compteurs_scope = Counter(o["scope"] for o in outils)
    compteurs_approbation = Counter(o["approval"] for o in outils)
    manifeste = {
        "manifest_version": VERSION_MANIFESTE,
        "service": "yourcut",
        "display_name_fr": "YourCut AI by Quantum",
        # Déployé via le MCP Quantum unique (guide v1.51.0 live
        # au 2026-12-23 19:09 CET, sonde agent 38 : 199 outils,
        # 92 yourcut.* = 85 dispatch + 7 méta) ; ce manifeste décrit
        # 92 dispatch (L15 proxies + L16 multicam + L18 Lottie) :
        # 99 yourcut.* / 206 total après
        # prochain déploiement + bump de guide, pas avant. Le
        # manifeste local peut diverger du live
        # entre deux déploiements : ne jamais annoncer un outil
        # comme utilisable sans preuve tools/list distante.
        "deployment": {
            "status": "deployed",
            "feature_flag_default": True,
            "endpoint_unique": "https://quantum-mcp-nlox.vercel.app/mcp",
            "second_mcp_forbidden": True,
            "auth": "page d'auth Quantum unique (un compte, un consentement)",
            "backend": "local lié au compte Quantum (relais), médias "
                       "sur l'appareil par défaut",
            "guide_chapter": "06-yourcut-montage.md (à régénérer depuis "
                             "ce manifeste avant tout déploiement)",
        },
        "scopes": {
            scopes.SCOPE_READ: {
                "label_fr": scopes.CONSENT_LABELS_FR["yourcut"]["read"],
                "includes": [],
            },
            scopes.SCOPE_WRITE: {
                "label_fr": scopes.CONSENT_LABELS_FR["yourcut"]["write"],
                "includes": [scopes.SCOPE_READ],
            },
            scopes.SCOPE_FULL: {
                "label_fr": "Tout l'écosystème Quantum (inclut YourCut)",
                "includes": [scopes.SCOPE_READ, scopes.SCOPE_WRITE],
            },
        },
        "consent": {
            "options": ["tout_accepter", "choisir", "tout_refuser"],
            "never_beyond_requested_scopes": True,
            "scope_is_not_approval": True,
            "approval_levels": {
                "none": "lecture (et plan_preview, dry-run sans mutation)",
                "plan": "plan exact approuvé par l'humain, hash, usage unique",
                "enhanced": "approbation renforcée distincte et nommée "
                            "(rendu, import, génération)",
            },
        },
        # Exceptions write+approval=none, explicites pour l'intégrateur
        # MCP : ne jamais en déduire qu'une écriture est libre.
        "approval_exceptions": {
            "yourcut.plan_preview": "dry-run, zéro mutation",
            "yourcut.job_start": "kinds sensibles (rendu/voix) refusés "
                                 "sans plan approuvé par le gestionnaire "
                                 "de jobs (fail-closed en aval)",
            "yourcut.job_cancel": "arrête du travail, n'en crée pas",
            "yourcut.job_priority_set": "réordonne la file de jobs "
                                        "seulement, aucune mutation de "
                                        "projet ni rendu (comme job_cancel)",
        },
        "counts": {
            "tools_exposed": len(outils),
            "by_scope": dict(sorted(compteurs_scope.items())),
            "by_approval": dict(sorted(compteurs_approbation.items())),
            "registry": registry.compteur(),
        },
        "tools": outils,
        # Jamais listés dans tools/list tant qu'ils sont ici.
        "excluded_not_exposed": [
            {"name": e.nom_complet, "zone": e.zone, "statut": e.statut,
             "scope_cible": e.scope, "vague": e.vague}
            for e in sorted(exclus, key=lambda x: x.nom_complet)
        ],
        # Codes réellement émis (grep yourcut/mcp + yourcut/core,
        # 2026-12-23) ; conduite IA détaillée : ERREURS-PAGINATION.md
        # §2. Forme : couche YourCut {code, message, ...} sans
        # retryable ; couche Quantum ajoute retryable/details.
        "errors_contract": {
            "insufficient_scope": "nommer le scope manquant, proposer la "
                                  "reconnexion via l'auth unique, ne pas "
                                  "réessayer en boucle",
            "yourcut_not_linked": "aucun backend local lié : le dire, "
                                  "proposer l'appairage, rien inventer",
            "tool_not_available": "outil non branché : refus typé, "
                                  "jamais de faux succès",
            "approval_required": "émettre la demande, attendre "
                                 "l'approbation humaine hors MCP",
            "enhanced_approval_required": "approbation renforcée "
                                          "distincte requise, attendre "
                                          "l'humain hors MCP",
            "plan_approval_required": "plan exact approuvé requis : "
                                      "plan_preview puis approbation "
                                      "humaine, jamais forcer",
            "approval_refused": "approbation refusée ou expirée : "
                                "refaire un aperçu, ne pas réessayer "
                                "à l'identique",
            "invalid_argument": "corriger l'argument nommé dans le "
                                "message, ne pas réessayer à "
                                "l'identique",
            "plan_not_found": "plan introuvable/consommé/expiré ou hash "
                              "invalide : relire l'état, refaire "
                              "plan_preview",
            "revision_conflict": "la révision a bougé : relire "
                                 "project_get/timeline_get, refaire "
                                 "le plan sur la révision courante",
            "job_not_found": "job inconnu : relire job_list, ne pas "
                             "inventer d'état",
            "job_not_queued": "priorité/cancel seulement sur un job "
                              "queued ; relire job_status",
            "job_interrupted": "job arrêté par l'arrêt de l'appareil, "
                               "jamais relancé seul : relancer "
                               "seulement sur demande",
            "render_failed": "rendu échoué, raison dans le message : "
                             "corriger puis relancer sur demande",
            "engine_unavailable": "moteur non provisionné/indisponible : "
                                  "le dire, ne pas promettre le "
                                  "résultat",
            "engine_refusal": "refus typé du moteur : raison dans le "
                              "message, corriger l'appel",
            "connector_unavailable": "aucun connecteur (publish_*) : "
                                     "paquet local + envoi manuel, "
                                     "pas de publication promise",
        },
    }
    manifeste["manifest_sha256"] = _hash_json(
        {k: v for k, v in manifeste.items() if k != "manifest_sha256"})
    return manifeste


def main(argv: list[str]) -> int:
    manifeste = construire()
    texte = json.dumps(manifeste, ensure_ascii=False, indent=2,
                       sort_keys=True) + "\n"
    if "--check" in argv:
        actuel = SORTIE.read_text(encoding="utf-8") if SORTIE.exists() else ""
        if actuel != texte:
            print("DÉRIVE : manifeste.json != sources de vérité. "
                  "Régénérer : python3 docs/mcp-quantum/generer_manifeste.py")
            return 1
        print(f"OK manifeste à jour : {manifeste['counts']['tools_exposed']} "
              f"outils, {manifeste['manifest_sha256']}")
        return 0
    SORTIE.write_text(texte, encoding="utf-8")
    print(f"écrit {SORTIE} : {manifeste['counts']['tools_exposed']} outils, "
          f"{manifeste['manifest_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
