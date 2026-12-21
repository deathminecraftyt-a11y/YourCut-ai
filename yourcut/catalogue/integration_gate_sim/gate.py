"""Porte d'intégration réelle YourCut — prototype en logique pure, fail-closed.

À partir d'un état *déclaré* par l'appelant (décisions prises ou non,
sauvegarde hors VM prouvée ou non, gel, branchement, tests, notices,
agent_loop, preuves release, puis étapes finales déclarées), calcule la
prochaine étape autorisée et refuse explicitement la release publique, le
MCP Quantum unique et le Short officiel tant qu'un prérequis manque.

Garanties du prototype :
- aucune lecture du dépôt, du disque, du réseau ou de l'horloge ;
- aucune donnée réelle n'est inventée comme prouvée : chaque entrée est
  étiquetée « déclarée, non vérifiée par le prototype » dans la sortie ;
- fail-closed : absent, inconnu, mal typé, « déclaré » sans preuve ou
  incohérent = bloquant. Seul ``statut == "prouve"`` accompagné d'une
  référence de preuve non vide franchit un prérequis ;
- l'ordre final est release publique → MCP Quantum unique → Short
  officiel (le MCP est la dernière étape d'intégration, le Short vient
  après, conformément à ``docs/catalogue/sequence-cloture-sim.md``) ;
- aucune valeur d'entrée n'est recopiée dans la sortie (seuls des noms
  de prérequis et des codes de motif y figurent), et une clé évoquant un
  secret fait refuser tout l'état sans que son nom soit journalisé.

Ce prototype ne branche rien au produit ni au MCP : il conseille et
refuse, il n'exécute aucune étape.
"""

from __future__ import annotations

ETIQUETTE = "etat_declare_non_verifie_par_le_prototype"

# (nom du prérequis, prochaine action autorisée si c'est le premier manquant)
PREREQUIS = (
    ("decisions_p0_immediates", "obtenir_decisions_p0_immediates"),
    ("sauvegarde_hors_vm", "prouver_sauvegarde_hors_vm"),
    ("gel_registre_noms", "geler_registre_et_noms"),
    ("branchement_integration", "brancher_integration_hors_mcp"),
    ("tests_complets", "prouver_tests_complets"),
    ("notices_licences", "prouver_notices_licences"),
    ("agent_loop_approbation", "prouver_agent_loop_approbation"),
    ("preuves_release", "prouver_release_candidate"),
)

# Étapes finales, dans l'ordre obligatoire.
ETAPES_FINALES = ("release_publique", "mcp_quantum_unique", "short_officiel")

DECISIONS_REQUISES = ("P0-1", "P0-7", "P0-9")

STATUTS_CONNUS = frozenset({"prouve", "declare", "en_attente", "absent", "echoue"})
_LONGUEUR_MAX_PREUVE = 200
_MARQUEURS_SECRET = ("secret", "token", "password", "mot_de_passe", "api_key", "apikey", "private_key")


def _cle_sensible(cle):
    return isinstance(cle, str) and any(m in cle.lower() for m in _MARQUEURS_SECRET)


def _evaluer_entree(nom, entree):
    """Retourne (franchi: bool, motifs: list[str]) pour une entrée déclarée."""
    if entree is None:
        return False, ["absent"]
    if not isinstance(entree, dict):
        return False, ["format_invalide"]
    if any(_cle_sensible(c) for c in entree):
        return False, ["cle_sensible_interdite"]
    cles_permises = {"statut", "preuve"}
    if nom == "decisions_p0_immediates":
        cles_permises.add("decisions")
    if nom == "sauvegarde_hors_vm":
        cles_permises.add("hors_vm")
    if set(entree) - cles_permises:
        return False, ["format_invalide"]
    statut = entree.get("statut")
    if not isinstance(statut, str) or statut not in STATUTS_CONNUS:
        return False, ["format_invalide"]
    if statut != "prouve":
        # « declare » (affirmé sans preuve), « en_attente », « absent »,
        # « echoue » : aucun ne franchit la porte.
        return False, ["statut_" + statut]
    preuve = entree.get("preuve")
    if (
        not isinstance(preuve, str)
        or not preuve.strip()
        or len(preuve) > _LONGUEUR_MAX_PREUVE
        or any(ord(c) < 32 or ord(c) == 127 for c in preuve)
    ):
        return False, ["preuve_manquante"]
    motifs = []
    if nom == "decisions_p0_immediates":
        decisions = entree.get("decisions")
        if not isinstance(decisions, dict) or set(decisions) != set(DECISIONS_REQUISES):
            motifs.append("decisions_incompletes")
        elif any(decisions[d] != "prise" for d in DECISIONS_REQUISES):
            motifs.append("decision_en_attente")
    if nom == "sauvegarde_hors_vm" and entree.get("hors_vm") is not True:
        # Une sauvegarde qui reste dans la VM n'est pas une sauvegarde.
        motifs.append("sauvegarde_pas_hors_vm")
    return (not motifs), motifs


def evaluer_etat(etat):
    """Évalue un état déclaré et retourne le verdict de la porte (dict JSON).

    L'entrée n'est jamais mutée. Toute anomalie de format global, clé
    inconnue ou clé sensible refuse les trois étapes finales.
    """
    verdict = {
        "etiquette": ETIQUETTE,
        "prochaine_etape_autorisee": "corriger_etat_declare",
        "autorisations": {etape: False for etape in ETAPES_FINALES},
        "refus_explicites": {},
        "bloquants": [],
        "incoherences": [],
        "deja_declare_fait": [],
    }
    noms_connus = {nom for nom, _ in PREREQUIS} | set(ETAPES_FINALES)
    if not isinstance(etat, dict):
        verdict["incoherences"].append("etat_format_invalide")
        verdict["refus_explicites"] = {
            etape: ["etat_format_invalide"] for etape in ETAPES_FINALES
        }
        return verdict
    if any(_cle_sensible(c) for c in etat):
        verdict["incoherences"].append("cle_sensible_interdite")
        verdict["refus_explicites"] = {
            etape: ["cle_sensible_interdite"] for etape in ETAPES_FINALES
        }
        return verdict
    if set(etat) - noms_connus:
        # Clé inconnue = probable faute de frappe sur un prérequis :
        # fail-closed plutôt que d'ignorer silencieusement.
        verdict["incoherences"].append("cle_inconnue")
        verdict["refus_explicites"] = {etape: ["cle_inconnue"] for etape in ETAPES_FINALES}
        return verdict

    franchis = {}
    for nom, _action in PREREQUIS:
        ok, motifs = _evaluer_entree(nom, etat.get(nom))
        franchis[nom] = ok
        if not ok:
            verdict["bloquants"].append({"prerequis": nom, "motifs": motifs})
    for etape in ETAPES_FINALES:
        ok, motifs = _evaluer_entree(etape, etat.get(etape))
        franchis[etape] = ok
        if ok:
            verdict["deja_declare_fait"].append(etape)

    # Incohérence : une étape finale déclarée faite alors qu'un prérequis
    # ou une étape finale antérieure manque. On refuse tout jusqu'à
    # correction de la déclaration (on ne « rattrape » jamais en silence).
    ordre = [nom for nom, _ in PREREQUIS] + list(ETAPES_FINALES)
    for i, etape in enumerate(ETAPES_FINALES):
        if franchis[etape]:
            manquants_avant = [n for n in ordre[: len(PREREQUIS) + i] if not franchis[n]]
            if manquants_avant:
                verdict["incoherences"].append(
                    "etape_finale_sans_prerequis:" + etape
                )

    # Refus explicites par étape finale non encore déclarée faite :
    # la liste exacte de ce qui manque avant elle.
    for i, etape in enumerate(ETAPES_FINALES):
        if franchis[etape]:
            continue
        manquants = [n for n in ordre[: len(PREREQUIS) + i] if not franchis[n]]
        if verdict["incoherences"]:
            manquants = manquants + ["incoherence_a_corriger"]
        if manquants:
            verdict["refus_explicites"][etape] = manquants

    if verdict["incoherences"]:
        verdict["prochaine_etape_autorisee"] = (
            "corriger_incoherence_avant_toute_etape_finale"
        )
        return verdict

    for nom, action in PREREQUIS:
        if not franchis[nom]:
            verdict["prochaine_etape_autorisee"] = action
            return verdict
    for etape in ETAPES_FINALES:
        if not franchis[etape]:
            verdict["prochaine_etape_autorisee"] = etape
            verdict["autorisations"][etape] = True
            return verdict
    verdict["prochaine_etape_autorisee"] = "aucune_etape_restante_declaree"
    return verdict
