"""Garde allowlist YourCut : refus du brut dans tout dispatch MCP.

Côté YourCut de ``docs/securite-command-run.md`` (§2-§3, §7) : le profil
livré a un ``raw_allowed`` **vide**. Aucun nom choisi par l'appelant ne
peut désigner une exécution brute — ``command_run``/``command_batch``/
``execute_command``/``execute``/``batch``, ``run_script``/``script.*``,
``control``/``ui_control`` (any-method), pilotage UI (``ui_*``/``ui.*``,
``click``/``drag``/``key``/``menu_invoke``/``script_ui``) et ``shell``
sous toutes ses formes — quel que soit le dispatch qui le reçoit :
``tools/list`` et ``tools/call`` du serveur local, actions du relais,
``authorize_tool``/``filter_tools_list`` des scopes, ``command_id`` de
l'adaptateur Craft, ``op`` du chemin d'écriture.

Principes :

- **Fail-closed, défense en profondeur** : cette garde ne remplace pas
  les allowlists existantes (table des scopes, ``CAPABILITIES`` du
  relais, registre sémantique Craft, catalogue d'opérations) ; elle
  refuse *en plus*, avant elles, les familles brutes — même si une
  table était corrompue ou un descripteur forgé (doc §3.5/§6.7).
  L'inconnu reste refusé par chaque allowlist ; ici on ne fait que
  fermer explicitement le brut, y compris ses alias et variantes
  (préfixe ``yourcut.``/``filmcraft.``…, casse, séparateurs ``.``/``_``/
  ``-``/``/``, espaces de bord). Plier pour *refuser* est sûr : cela ne
  crée aucun alias autorisé, contrairement au pliage pour autoriser.
- **Paramètres scannés récursivement** : une clé d'exécution brute
  (``command``, ``shell``, ``script``, ``command_run``…) imbriquée dans
  les arguments d'un outil typé est refusée, pas seulement au premier
  niveau (doc §3.3). Seules les clés sont inspectées, jamais les
  valeurs texte (un sous-titre contenant « shell » reste un sous-titre).
- **Aucune politique modifiable par l'appelant** : pas de flag, pas
  d'environnement, pas d'argument MCP pour rouvrir le brut (doc §0).
  Les listes ci-dessous sont compilées dans le code livré.

Ce module est pur : aucun réseau, aucun processus, aucun secret. Les
messages ne renvoient pas le nom refusé (pas d'énumération, doc §3.2).
"""

from __future__ import annotations

import re
from typing import Any, Mapping

__all__ = [
    "RAW_REFUSAL_CODE",
    "RawDispatchRefused",
    "check_dispatch_name",
    "check_no_raw_arguments",
    "is_raw_dispatch_name",
    "raw_argument_key",
]

RAW_REFUSAL_CODE = "raw_command_refused"

# Noms bruts exacts, après pliage (minuscules, séparateurs . _ - / unifiés
# en "_", préfixe de service retiré). Comparés au nom entier plié et à
# chaque segment composé : "yourcut.command_run", "filmcraft/ui_click"
# et "Command-Run" tombent tous ici.
_RAW_EXACT = frozenset({
    "command_run", "command_batch", "execute_command", "execute",
    "batch", "run_script", "script_run", "control", "ui_control",
    "script_ui", "shell", "shell_run", "run_shell", "exec",
    "menu_invoke", "click", "drag", "key",
    # Formes concaténées sans séparateur.
    "commandrun", "commandbatch", "executecommand", "runscript",
    "uicontrol", "scriptui",
})

# Préfixes de familles brutes (nom plié) : pilotage UI, scripts, shell,
# préférences moteur. "ui_" couvre ui_click/drag/key/type/set/inspect…
# (lecture UI incluse : aucun outil YourCut légitime n'en a besoin, et
# doc §2 ne conserve la lecture UI que côté Craft, pas ici).
_RAW_PREFIXES = (
    "ui_", "script_", "scriptui_", "shell_", "prefs_",
)

# Segments dont la présence n'importe où dans le nom plié signe le brut :
# "yourcut.shell_run", "engine.shell.exec", "x.ui.click", "x.script.run".
# Volontairement absent : "command" seul (yourcut.command_catalog est un
# outil typé légitime du registre) et "delete"/"export" (opérations
# typées du catalogue).
_RAW_SEGMENTS = frozenset({"shell", "script", "scriptui", "ui"})

# Clés d'arguments d'exécution brute, à toute profondeur. Comparées
# pliées (minuscules, "-"→"_"). "path"/"url"/"force" ne sont pas ici :
# ils relèvent des politiques de paramètres de chaque dispatch (déjà
# refusés au premier niveau côté écriture, confinés côté Craft), et un
# "path" serveur légitime existe dans l'adaptateur.
_RAW_ARG_KEYS = frozenset({
    "command", "command_run", "command_batch", "execute_command",
    "run_script", "shell", "script", "ui_control",
})
# Segments d'exécution brute dans une clé composée (shell_command,
# exec_command…) : aucun paramètre typé légitime ne les porte.
# "command" seul en segment reste hors liste (command_id), et
# "script" n'est brut qu'en paire d'exécution (script_path…) :
# script_asset_id est un paramètre typé légitime (captions).
_RAW_ARG_SEGMENTS = frozenset({"shell", "scriptui"})
_RAW_ARG_PAIRS = frozenset({
    ("exec", "command"), ("execute", "command"), ("run", "command"),
    ("system", "command"), ("os", "command"), ("command", "run"),
    ("command", "batch"), ("ui", "control"),
    ("script", "path"), ("script", "file"), ("script", "run"),
    ("script", "exec"), ("script", "code"), ("run", "script"),
})

_SEPARATORS = re.compile(r"[.\-/\s]+")
_MAX_SCAN_DEPTH = 32
_MAX_SCAN_NODES = 200000


class RawDispatchRefused(Exception):
    """Refus typé d'un dispatch brut. ``code`` stable, sans écho du nom."""

    def __init__(self, message: str = "commande brute refusée "
                 "(profil YourCut : allowlist typée uniquement)") -> None:
        super().__init__(message)
        self.code = RAW_REFUSAL_CODE
        self.message = message


_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def _fold(name: str) -> str:
    """Plie un nom pour le *refus* : casse/camelCase/séparateurs unifiés.

    ``commandRun``/``uiClick`` tombent comme ``command_run``/``ui_click`` ;
    les ids typés camelCase (``file.exportMedia``) restent légitimes.
    """
    folded = _SEPARATORS.sub(
        "_", _CAMEL.sub("_", name.strip()).lower()).strip("_")
    return re.sub(r"_+", "_", folded)


def is_raw_dispatch_name(name: Any) -> bool:
    """Vrai si ``name`` désigne une exécution brute, sous toute variante.

    Non-chaîne ou vide : faux (l'allowlist du dispatch refuse déjà ces
    cas ; cette garde ne juge que les noms bruts reconnaissables).
    """
    if not isinstance(name, str) or not name.strip():
        return False
    folded = _fold(name)
    if not folded:
        return False
    segments = [seg for seg in folded.split("_") if seg]
    if folded in _RAW_EXACT:
        return True
    # Suffixe composé : "yourcut_command_run", "filmcraft_ui_click".
    for size in (1, 2, 3):
        if len(segments) >= size and \
                "_".join(segments[-size:]) in _RAW_EXACT:
            return True
    if any(folded.startswith(prefix) for prefix in _RAW_PREFIXES):
        return True
    # Famille après préfixe de service : "yourcut_ui_click".
    if len(segments) > 1 and \
            "_".join(segments[1:]).startswith(_RAW_PREFIXES):
        return True
    return any(seg in _RAW_SEGMENTS for seg in segments)


def check_dispatch_name(name: Any) -> None:
    """Lève :class:`RawDispatchRefused` si ``name`` est un dispatch brut."""
    if is_raw_dispatch_name(name):
        raise RawDispatchRefused()


def raw_argument_key(arguments: Any) -> str | None:
    """Première clé d'exécution brute trouvée récursivement, ou ``None``.

    Parcourt dicts/listes/tuples bornés (profondeur et nombre de nœuds :
    un argument pathologique ne doit pas faire boucler le scan ; au-delà
    des bornes, on refuse — fail-closed — plutôt que conclure « propre »).
    """
    stack: list[tuple[Any, int]] = [(arguments, 0)]
    seen = 0
    while stack:
        node, depth = stack.pop()
        seen += 1
        if seen > _MAX_SCAN_NODES or depth > _MAX_SCAN_DEPTH:
            return "<trop_profond>"
        if isinstance(node, Mapping):
            for key, value in node.items():
                if isinstance(key, str):
                    folded = _fold(key)
                    segments = [seg for seg in folded.split("_") if seg]
                    if folded in _RAW_ARG_KEYS \
                            or any(seg in _RAW_ARG_SEGMENTS
                                   for seg in segments) \
                            or any(pair in _RAW_ARG_PAIRS for pair in
                                   zip(segments, segments[1:])):
                        return key
                stack.append((value, depth + 1))
        elif isinstance(node, (list, tuple)):
            stack.extend((item, depth + 1) for item in node)
    return None


def check_no_raw_arguments(arguments: Any) -> None:
    """Lève :class:`RawDispatchRefused` si un argument brut est imbriqué."""
    if raw_argument_key(arguments) is not None:
        raise RawDispatchRefused(
            "argument d'exécution brute refusé "
            "(profil YourCut : paramètres typés uniquement)")
