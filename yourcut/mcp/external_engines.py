"""Lot wave41 : moteurs séparés (MATRICE 290,291,327,330,331,332,
335,341,343,421) branchés sur les outils MCP EXISTANTS (plafond 130,
aucun nouvel outil).

Règle honnête : un moteur local réellement présent et dont le code
d'exécution est branché ici s'exécute (Blender 343 via
template_render_create, faster-whisper 421 via captions_generate
script_asset_id) ; sinon refus typé ``engine_unavailable`` AVANT toute
approbation, marqué non promouvable : la fonctionnalité n'est pas
déclarée faite, rien n'est rendu, aucun fichier n'est produit, rien
n'est téléchargé/installé, aucun code tiers n'est chargé en processus
(.aex/.vst binaires refusés, 290/291).

La présence est mesurée sur la machine (binaire exécutable, venv +
poids locaux), jamais déduite du code source présent dans le dépôt :
les crates EffectCraft plugin/helper-host/sam2 et les templates
Blender existent en source, ce n'est pas un moteur utilisable.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any, Mapping, Optional

__all__ = [
    "EXTERNAL_ACTIONS", "MATRIX_IDS", "capabilities",
    "detect", "refusal_message", "validate_action",
]

# action -> (matrix_id, libellé FR, outil hôte existant)
EXTERNAL_ACTIONS: dict[str, tuple[int, str, str]] = {
    "model3d_import": (65, "Importer des fichiers 3D",
                       "yourcut.asset_import"),
    "media_convert": (76, "Conversion automatique des médias "
                      "incompatibles",
                      "yourcut.template_render_create"),
    "plugin_list": (290, "Plugins tiers",
                    "yourcut.plugin_list"),
    "plugins_list_compatible": (
        291, "Plugins VST vidéo et extensions compatibles",
        "yourcut.plugin_list"),
    "composite_node_graph_apply": (
        327, "Compositing par nœuds",
        "yourcut.template_render_create"),
    "scene_element_replace": (
        330, "Remplacement d'éléments dans une scène",
        "yourcut.template_render_create"),
    "object_remove": (331, "Suppression d'objets",
                      "yourcut.template_render_create"),
    "object_insert": (332, "Ajout d'objets dans une scène",
                      "yourcut.template_render_create"),
    "depth_reconstruct": (335, "Reconstruction de profondeur",
                          "yourcut.template_render_create"),
    "animation_character": (341, "Animation de personnages",
                            "yourcut.template_render_create"),
    "animation_3d": (343, "Animation 3D",
                     "yourcut.template_render_create"),
    "text_sync_voice": (421, "Synchronisation du texte avec la voix",
                        "yourcut.captions_generate"),
}
MATRIX_IDS = tuple(sorted(v[0] for v in EXTERNAL_ACTIONS.values()))
_BY_ID = {v[0]: (k, v[1], v[2]) for k, v in EXTERNAL_ACTIONS.items()}

_PROVISIONING: dict[int, str] = {
    65: "rendu 3D complet Blender séparé (GPL, processus "
        "helper) ; fallback local wave2-z06 : import "
        "obj/gltf/glb/stl parsé + aperçu wireframe, "
        "fallback=local",
    76: "transcode vidéo ffmpeg en job approuvé ; fallback "
        "local wave2-z06 : conversion WAV/image pur stdlib, "
        "fallback=local",
    290: "hôte plugin séparé sandboxé (effectcraft-cli avec "
         "helper-host, YOURCUT_EFFECTCRAFT_CLI ou PATH) ; jamais "
         "de code tiers en processus",
    291: "hôte OpenFX/WASM en processus séparé sandboxé avec un "
         "plugin libre réel (effectcraft-cli, "
         "YOURCUT_EFFECTCRAFT_CLI ou PATH) ; .aex/.vst binaires "
         "jamais chargés en processus",
    327: "moteur nodal séparé (type Natron, processus helper-host, "
         "YOURCUT_NODAL_ENGINE_BIN) derrière le plan DAG validé ; "
         "fallback local wave2-z06 : DAG évalué en pixels, "
         "fallback=local",
    330: "moteur séparé inpainting/génératif (GPU, "
         "YOURCUT_GENERATIVE_ENGINE_BIN) + masque en entrée",
    331: "moteur séparé object-removal/inpainting (GPU, "
         "YOURCUT_GENERATIVE_ENGINE_BIN) + masque en entrée",
    332: "moteur séparé génératif (GPU, "
         "YOURCUT_GENERATIVE_ENGINE_BIN) + composite calques",
    335: "modèle de profondeur à licence compatible en moteur "
         "séparé ONNX (YOURCUT_DEPTH_ENGINE_BIN + poids locaux) ; "
         "fallback local wave2-z06 : profondeur heuristique "
         "mesurée, fallback=local",
    341: "runtime rig personnage séparé (YOURCUT_CHARACTER_"
         "ENGINE_BIN, ex. Blender riggé ou 2D) ; fallback local "
         "wave2-z06 : personnage 2D squelette FK, fallback=local",
    343: "Blender 3.6-4.5 en processus séparé "
         "(YOURCUT_BLENDER_BIN ou PATH) ; templates allowlistés "
         "title-3d-alpha / lower-third-alpha déjà branchés",
    421: "venv faster-whisper de l'hôte (YOURCUT_CAPTIONS_PYTHON) "
         "+ poids locaux (YOURCUT_CAPTIONS_MODEL_DIR) ; fallback "
         "local wave2-z06 : captions_generate "
         "mode=text_sync_voice (enveloppe d'énergie WAV)",
}

# Code d'exécution réellement branché dans ce serveur (si le moteur
# est présent, l'appel rend un fichier). Les autres actions n'ont
# aucun protocole moteur branché : même un binaire présent ne les
# rend pas promouvables sans branchement + preuve sur média réel.
_CODE_WIRED = {65, 76, 327, 335, 341, 343, 421}
# Fallback local pur stdlib réellement branché (wave2-z06) :
# promouvable via fallback=local / mode=text_sync_voice, limites
# déclarées dans les mesures ; le moteur séparé reste absent.
_FALLBACK_LOCAL = {65, 76, 327, 335, 341, 421}
# Lecture réelle déjà branchée (liste/compatibilité), exécution non.
_READ_WIRED = {290, 291}


def _exe(env_name: str, *path_names: str) -> Optional[str]:
    raw = os.environ.get(env_name, "").strip()
    if raw:
        path = Path(raw)
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
        return None
    for name in path_names:
        found = shutil.which(name)
        if found:
            return found
    return None


def _present(matrix_id: int) -> tuple[bool, dict[str, Any]]:
    """Présence mesurée du moteur local (jamais le code source)."""
    if matrix_id in (65, 76):
        return False, {"fallback_local_wired": True,
                       "external_engine_present": False}
    if matrix_id in (290, 291):
        binary = _exe("YOURCUT_EFFECTCRAFT_CLI", "effectcraft-cli")
        return binary is not None, {
            "effectcraft_cli_present": binary is not None,
            "plugin_listing_wired": True,
            "plugin_execution_wired": False,
            # Lot wave2-z14 : hôte déclaratif local sûr branché
            # (manifeste fermé importé + effet fermé mesuré via
            # plugin_list declarative_run) ; le natif reste non
            # promouvable sans hôte séparé sandboxé prouvé.
            "declarative_host_wired": True,
            "declarative_promotable": True,
            "refused_in_process": [".aex", ".aax", ".vst",
                                   ".vst3", ".plugin"],
            "declared_formats": ["wasm_abi1", "wasm_abi2",
                                 "declarative_json"],
        }
    if matrix_id == 327:
        binary = _exe("YOURCUT_NODAL_ENGINE_BIN", "natron")
        return binary is not None, {
            "nodal_engine_present": binary is not None,
            "dag_validation_wired": True}
    if matrix_id in (330, 331, 332):
        binary = _exe("YOURCUT_GENERATIVE_ENGINE_BIN")
        return binary is not None, {
            "generative_engine_present": binary is not None}
    if matrix_id == 335:
        binary = _exe("YOURCUT_DEPTH_ENGINE_BIN")
        return binary is not None, {
            "depth_engine_present": binary is not None}
    if matrix_id == 341:
        binary = _exe("YOURCUT_CHARACTER_ENGINE_BIN")
        return binary is not None, {
            "character_rig_engine_present": binary is not None}
    if matrix_id == 343:
        from yourcut.engines.blender.engine import find_blender
        from yourcut.engines.blender.templates import (
            TEMPLATES, verify_template)
        binary = find_blender()
        templates_ok = True
        for template in TEMPLATES.values():
            try:
                verify_template(template)
            except Exception:
                templates_ok = False
        return binary is not None, {
            "blender_present": binary is not None,
            "templates_allowlisted": sorted(TEMPLATES),
            "templates_verified": templates_ok}
    if matrix_id == 421:
        python_bin = os.environ.get("YOURCUT_CAPTIONS_PYTHON", "")
        model_dir = os.environ.get("YOURCUT_CAPTIONS_MODEL_DIR", "")
        snapshot = False
        if model_dir and Path(model_dir).is_dir():
            from yourcut.engines.captions.engine import (
                whisper_snapshot_present)
            snapshot = whisper_snapshot_present(model_dir, "small")
        present = bool(python_bin and Path(python_bin).is_file()
                       and snapshot)
        return present, {
            "captions_venv_present": bool(
                python_bin and Path(python_bin).is_file()),
            "whisper_snapshot_small_present": snapshot,
            "script_alignment_wired": True}
    raise ValueError(f"matrix_id hors lot wave41 : {matrix_id}")


def detect(matrix_id: int) -> dict[str, Any]:
    """État honnête d'un ID du lot : présent ? promouvable ?"""
    action, label, host = _BY_ID[matrix_id]
    present, evidence = _present(matrix_id)
    # Intégration wave2 : deux fallbacks distincts. z06
    # fallback=local (65,76,327,335,341,421) rend l'ID
    # promouvable ; z07 procédural (330,331,332,343) est branché
    # mais ne rend pas l'ID promouvable en parité complète.
    fallback_local = matrix_id in _FALLBACK_LOCAL
    from yourcut.mcp.procedural_fallback_z07 import (
        FALLBACK_IDS, LIMITS_FR)
    fallback_procedural = matrix_id in FALLBACK_IDS
    promotable = bool((present and matrix_id in _CODE_WIRED)
                      or fallback_local)
    return {
        "matrix_id": matrix_id,
        "action": action,
        "label_fr": label,
        "host_tool": host,
        "engine_kind": "moteur_separe",
        "engine_present": present,
        "code_wired": matrix_id in _CODE_WIRED,
        "fallback_local_wired": fallback_local,
        "read_wired": matrix_id in _READ_WIRED,
        # Lot wave2-z07 : fallback local procédural réel branché
        # (opt-in procedural_fallback=true), dit honnêtement :
        # pas de l'IA générative, ne rend pas l'ID promouvable
        # en parité complète moteur séparé.
        "procedural_fallback_wired": fallback_procedural,
        "procedural_fallback_limits_fr":
            LIMITS_FR if fallback_procedural else None,
        # Non promouvable = ne pas compter en parité : refus typé
        # tant que le moteur n'a pas rendu un fichier réel ici.
        "promotable": promotable,
        "provisioning_fr": _PROVISIONING[matrix_id],
        "evidence": evidence,
    }


def capabilities() -> list[dict[str, Any]]:
    return [detect(matrix_id) for matrix_id in MATRIX_IDS]


def refusal_message(matrix_id: int) -> str:
    state = detect(matrix_id)
    return (
        f"{state['label_fr']} (MATRICE {matrix_id}, "
        f"{state['action']}) : moteur séparé absent ou non "
        f"branché sur cette machine — refus typé "
        f"engine_unavailable, non promouvable en parité. "
        f"Requis : {state['provisioning_fr']}. Rien n'est "
        f"exécuté, rendu, téléchargé ni installé, aucune "
        f"approbation n'est demandée pour une action impossible. "
        f"État mesuré : voir yourcut.system_capability_list "
        f"(external_engines).")


def _dag_order(nodes: list, edges: list) -> list[str]:
    """Valide le plan DAG (327) : ids uniques, arêtes connues,
    acyclique. Retourne l'ordre topologique."""
    ids = [n.get("node_id") for n in nodes
           if isinstance(n, Mapping)]
    if len(ids) != len(nodes) or len(ids) != len(set(ids)) \
            or any(not isinstance(i, str) or not i for i in ids):
        raise ValueError(
            "composite_node_graph_apply : node_id uniques non "
            "vides requis")
    known = set(ids)
    deps: dict[str, set] = {i: set() for i in ids}
    for edge in edges:
        if not isinstance(edge, Mapping):
            raise ValueError(
                "composite_node_graph_apply : arête objet requise")
        src, dst = edge.get("from_node"), edge.get("to_node")
        if src not in known or dst not in known or src == dst:
            raise ValueError(
                "composite_node_graph_apply : arête vers un nœud "
                "inconnu ou boucle sur soi-même")
        deps[dst].add(src)
    order: list[str] = []
    ready = sorted(i for i in ids if not deps[i])
    while ready:
        node = ready.pop(0)
        order.append(node)
        for other in sorted(deps):
            if node in deps[other]:
                deps[other].discard(node)
                if not deps[other] and other not in order \
                        and other not in ready:
                    ready.append(other)
        ready.sort()
    if len(order) != len(ids):
        raise ValueError(
            "composite_node_graph_apply : graphe cyclique refusé")
    return order


def validate_action(action: Mapping[str, Any]) -> int:
    """Valide une external_engine_action typée ; retourne l'ID
    MATRICE. Lève ValueError (message FR) si la forme est fausse.
    La disponibilité moteur est vérifiée par l'appelant (refus
    typé), après cette validation de forme."""
    name = action.get("action")
    if name not in EXTERNAL_ACTIONS:
        raise ValueError(
            f"external_engine_action.action hors catalogue fermé "
            f"du lot wave41 : {name!r}")
    matrix_id = EXTERNAL_ACTIONS[name][0]
    if action.get("procedural_fallback"):
        # Lot wave2-z07 : validation de forme du fallback local
        # procédural (330/331/332/343 seulement, prompt seul
        # refusé). L'appelant exécute après approbation humaine.
        from yourcut.mcp.procedural_fallback_z07 import (
            validate_fallback)
        validate_fallback(action, matrix_id)
        return matrix_id
    if matrix_id in (330, 331):
        if not action.get("asset_id") \
                or not action.get("mask_asset_id"):
            raise ValueError(
                f"{name} : asset_id et mask_asset_id requis "
                f"(masque en entrée du moteur séparé)")
    elif matrix_id == 332:
        if not action.get("asset_id") \
                or not str(action.get("prompt") or "").strip():
            raise ValueError(
                "object_insert : asset_id et prompt requis")
    elif matrix_id in (65, 76):
        if not action.get("asset_id"):
            raise ValueError(f"{name} : asset_id requis")
        if matrix_id == 76 and action.get("target") is not None \
                and not isinstance(action["target"], Mapping):
            raise ValueError("media_convert : target objet requis")
    elif matrix_id == 335:
        if not action.get("asset_id"):
            raise ValueError("depth_reconstruct : asset_id requis")
    elif matrix_id == 341:
        if action.get("fallback") == "local":
            if not isinstance(action.get("character"), Mapping):
                raise ValueError(
                    "animation_character fallback local : "
                    "character {frames, fps, keyframes} requis")
        elif not action.get("asset_id") \
                and not str(action.get("prompt") or "").strip():
            raise ValueError(
                "animation_character : asset_id ou prompt requis")
    elif matrix_id == 327:
        nodes = action.get("nodes") or []
        edges = action.get("edges") or []
        if not nodes:
            raise ValueError(
                "composite_node_graph_apply : nodes requis "
                "(plan DAG à valider avant le moteur nodal)")
        _dag_order(list(nodes), list(edges))
    return matrix_id
