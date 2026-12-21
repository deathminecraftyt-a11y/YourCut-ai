"""Politique cible P0 « deux chemins MCP » — logique pure, oracle de test.

Spec exécutable de ``docs/catalogue/p0-deux-chemins-mcp.md``. Aucun I/O,
aucun processus, aucun secret, aucune importation de ``yourcut.mcp`` ni de
``craft/`` : ce module ne protège rien à lui seul, il fige la décision
attendue pour que les zones propriétaires (MCP Craft, CLI Craft, packaging,
MCP YourCut) puissent être testées contre la même table.

Règle centrale : **une seule surface IA publique** (``yourcut.*`` via le MCP
unique, scope + approbation du plan exact). Toute autre porte livrée —
MCP interne Craft, sous-commandes CLI ``exec``/``run``/``script``/``mcp``,
canal de contrôle GUI — est soit retirée du binaire livré, soit restreinte
au même profil compilé (allowlist sémantique, jamais de brut), soit
réservée à un build de développement non livré. Un interrupteur
« agents » ou une variable d'environnement posée par le lanceur ne vaut
jamais approbation : celui qui lance le binaire peut la poser lui-même.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "ACTION_CLASSES",
    "ENTRYPOINTS",
    "RAW_FAMILIES",
    "Decision",
    "audit_shipped_manifest",
    "decide",
    "guarantees",
]

# --- Surfaces d'entrée -------------------------------------------------------
# yourcut_mcp            : MCP unique, outils yourcut.* typés (surface IA publique)
# craft_adapter_internal : adaptateur interne YourCut -> CLI Craft (transport, pas une API)
# craft_mcp_*            : MCP internes Film/Effect/Sound (live/headless/bridge)
# craft_cli_*            : sous-commandes des CLI Craft livrées
# gui_control_channel    : canal de contrôle de la fenêtre GUI (--control/agents)
# gui_human              : l'utilisateur humain dans l'interface (pas une surface IA)
ENTRYPOINTS = (
    "yourcut_mcp",
    "craft_adapter_internal",
    "craft_mcp_live",
    "craft_mcp_headless",
    "craft_mcp_bridge",
    "craft_cli_exec",
    "craft_cli_run",
    "craft_cli_script",
    "craft_cli_mcp",
    "craft_cli_typed",
    "gui_control_channel",
    "gui_human",
)

# Classes d'action. ``write_enhanced`` = import/rendu/export/voix/suppression :
# approbation renforcée distincte, en plus du plan exact.
ACTION_CLASSES = (
    "read",
    "write_plan",
    "write_enhanced",
    "raw_command",   # command_run / execute_command / execute / batch / exec <id libre>
    "script",        # run_script / script.* / fichier de commandes libre
    "ui_control",    # ui_* / control / menu_invoke (any-method inclus)
    "prefs",         # prefs.* / réglages moteur persistants
    "shell",         # exécution de processus arbitraire
)

RAW_FAMILIES = ("raw_command", "script", "ui_control", "prefs", "shell")

_PUBLIC_AI = "yourcut_mcp"
_CRAFT_SURFACES = frozenset(e for e in ENTRYPOINTS if e.startswith("craft_")
                            and e != "craft_adapter_internal")


@dataclass(frozen=True)
class Decision:
    allowed: bool
    code: str          # stable, sans écho du nom refusé
    reason_fr: str


def _deny(code: str, reason: str) -> Decision:
    return Decision(False, code, reason)


def _allow(code: str, reason: str) -> Decision:
    return Decision(True, code, reason)


def guarantees(entrypoint: str) -> dict:
    """Garanties *cibles* par surface (après fermeture P0), pour le doc/audit."""
    if entrypoint not in ENTRYPOINTS:
        raise ValueError("entrypoint inconnu")
    table = {
        "yourcut_mcp": dict(surface_ia_publique=True, scope_requis=True,
                            approbation_plan_exact=True, allowlist_semantique=True,
                            brut=False, livre=True),
        "craft_adapter_internal": dict(surface_ia_publique=False, scope_requis=False,
                                       approbation_plan_exact=True,
                                       allowlist_semantique=True, brut=False,
                                       livre=True),
        "gui_human": dict(surface_ia_publique=False, scope_requis=False,
                          approbation_plan_exact=False, allowlist_semantique=False,
                          brut=False, livre=True),
    }
    if entrypoint in table:
        return dict(table[entrypoint])
    # Toute surface Craft/GUI-control : fermée ou restreinte au profil compilé
    # dans le binaire livré ; jamais une surface IA publique.
    return dict(surface_ia_publique=False, scope_requis=False,
                approbation_plan_exact=False, allowlist_semantique=True,
                brut=False, livre=False)


def decide(entrypoint: str, action: str, *,
           actor: str = "ai",                 # "ai" | "human" | "internal"
           scope: str | None = None,          # quantum:yourcut:read|write, quantum:full
           plan_approved_exact: bool = False,  # hash exact, non expiré, non consommé,
                                               # révision de base inchangée
           enhanced_approved: bool = False,    # approbation renforcée distincte
           approver_differs_from_actor: bool = False,
           command_allowlisted: bool = False,  # id+clés de params dans semantic/rules
           confinement_roots: bool = False,    # racines lecture/écriture appliquées
           agents_switch_on: bool = False,     # interrupteur Settings > AI agents
           raw_opt_in_env: bool = False,       # YOURCUT_CRAFT_RAW_COMMANDS=1
           shipped: bool = True,               # binaire livré (False = build dev/test)
           ) -> Decision:
    """Décision cible, fail-closed. L'inconnu est refusé, jamais deviné."""
    if entrypoint not in ENTRYPOINTS or action not in ACTION_CLASSES:
        return _deny("unknown_surface_or_action",
                     "surface ou action inconnue : refus par défaut")
    if actor not in ("ai", "human", "internal"):
        return _deny("unknown_actor", "acteur inconnu : refus par défaut")

    # L'humain dans sa propre interface n'est pas le chemin IA : hors P0.
    # Mais une IA qui pilote la GUI (ui_*/canal de contrôle) reste une IA.
    if entrypoint == "gui_human":
        if actor == "human":
            return _allow("human_gui", "action humaine directe dans l'interface")
        return _deny("ai_via_gui", "une IA ne pilote pas la GUI hors MCP unique")

    # Brut : refusé sur toute surface livrée, quels que soient scope,
    # approbation, interrupteur agents ou opt-in env. Un plan approuvé ne
    # couvre pas des paramètres bruts que son hash ne contient pas.
    if action in RAW_FAMILIES:
        if not shipped:
            return _allow("dev_build_only",
                          "brut réservé aux builds dev/test non livrés")
        return _deny("raw_command_refused",
                     "exécution brute interdite dans le profil livré "
                     "(allowlist sémantique uniquement)")

    if entrypoint == _PUBLIC_AI:
        if actor != "ai":
            return _deny("actor_mismatch", "le MCP public sert l'acteur IA")
        read_scopes = {"quantum:yourcut:read", "quantum:yourcut:write",
                        "quantum:full"}
        write_scopes = {"quantum:yourcut:write", "quantum:full"}
        if action == "read":
            if scope in read_scopes:
                return _allow("scope_read", "lecture typée avec scope lecture")
            return _deny("insufficient_scope", "scope lecture requis")
        # Écriture : scope != approbation. Plan exact + approbateur distinct.
        if scope not in write_scopes:
            return _deny("insufficient_scope", "scope écriture requis")
        if not plan_approved_exact:
            return _deny("approval_required",
                         "approbation du plan exact (hash) requise")
        if not approver_differs_from_actor:
            return _deny("self_approval_refused",
                         "l'approbateur doit différer de l'acteur IA")
        if action == "write_enhanced" and not enhanced_approved:
            return _deny("enhanced_approval_required",
                         "approbation renforcée distincte requise")
        return _allow("approved_plan", "plan exact approuvé, scope écriture")

    if entrypoint == "craft_adapter_internal":
        # Transport interne : jamais appelé par une IA. Il ne fait qu'exécuter
        # ce que la couche plan a déjà approuvé, dans l'allowlist, confiné.
        if actor != "internal":
            return _deny("internal_only",
                         "adaptateur Craft interne, pas une surface IA")
        if not command_allowlisted:
            return _deny("not_allowlisted",
                         "commande hors allowlist sémantique")
        if not confinement_roots:
            return _deny("confinement_required",
                         "racines de confinement requises, sans repli")
        if action in ("write_plan", "write_enhanced") and not plan_approved_exact:
            return _deny("approval_required",
                         "écriture moteur sans plan exact approuvé")
        if action == "write_enhanced" and not enhanced_approved:
            return _deny("enhanced_approval_required",
                         "approbation renforcée distincte requise")
        return _allow("internal_allowlisted",
                      "appel interne allowlisté, confiné, approuvé")

    # Surfaces Craft (MCP internes, CLI, canal GUI) : dans le binaire livré,
    # elles ne constituent pas un second chemin IA. Lecture/écriture typées
    # n'y sont tolérées que si le profil compilé les restreint à l'allowlist
    # ET que l'approbation du plan exact a déjà eu lieu en amont — sinon
    # c'est exactement le contournement P0. L'interrupteur agents et
    # l'opt-in env, posables par le lanceur, ne changent rien.
    if entrypoint in _CRAFT_SURFACES or entrypoint == "gui_control_channel":
        if not shipped:
            return _allow("dev_build_only",
                          "surface Craft libre réservée au dev non livré")
        if actor == "human" and entrypoint == "craft_cli_typed":
            return _allow("human_cli_typed",
                          "CLI typée utilisée directement par l'humain")
        if not command_allowlisted:
            return _deny("not_allowlisted",
                         "surface Craft livrée restreinte à l'allowlist")
        if action in ("write_plan", "write_enhanced"):
            if not plan_approved_exact or not approver_differs_from_actor:
                return _deny("approval_required",
                             "écriture Craft sans approbation du plan exact : "
                             "contournement du MCP unique")
            if action == "write_enhanced" and not enhanced_approved:
                return _deny("enhanced_approval_required",
                             "approbation renforcée distincte requise")
        if action == "read" and actor == "ai" and scope is None:
            return _deny("insufficient_scope",
                         "lecture IA hors MCP unique sans scope")
        return _allow("restricted_profile",
                      "profil Craft restreint : allowlist + approbation amont")

    return _deny("unknown_surface_or_action", "refus par défaut")


def audit_shipped_manifest(entries) -> list[dict]:
    """Audit packaging (pur) d'un manifeste de binaires livrés.

    Chaque entrée : dict avec ``name``, ``on_path`` (bool), ``subcommands``
    (itérable), ``raw_opt_in_env_set`` (bool, packaging pose la variable),
    ``private_helper`` (bool, hors PATH, invoqué par l'adaptateur seul).
    Retourne les violations P0 ; liste vide = conforme à la cible.
    L'isolation packaging seule (helper privé) n'est pas une violation mais
    produit un avertissement : un processus local du même utilisateur peut
    toujours l'exécuter — la frontière réelle est le profil compilé.
    """
    raw_subcommands = {"exec", "run", "script", "mcp", "command_run",
                       "execute_command", "execute"}
    violations: list[dict] = []
    for entry in entries:
        name = str(entry.get("name", "<sans nom>"))
        subs = {str(s).strip().lower() for s in entry.get("subcommands", ())}
        raw = subs & raw_subcommands
        if entry.get("raw_opt_in_env_set"):
            violations.append(dict(binary=name, code="raw_opt_in_in_packaging",
                                   severity="P0",
                                   detail="le packaging pose l'opt-in brut"))
        if raw and entry.get("on_path"):
            violations.append(dict(binary=name, code="raw_cli_on_path",
                                   severity="P0",
                                   detail="sous-commandes brutes livrées sur le "
                                          "PATH : " + ",".join(sorted(raw))))
        elif raw and entry.get("private_helper"):
            violations.append(dict(binary=name, code="private_helper_residual",
                                   severity="warning",
                                   detail="helper privé avec brut : isolation "
                                          "packaging != frontière ; profil "
                                          "compilé restreint requis"))
        elif raw:
            violations.append(dict(binary=name, code="raw_cli_shipped",
                                   severity="P0",
                                   detail="sous-commandes brutes livrées : "
                                          + ",".join(sorted(raw))))
    return violations
