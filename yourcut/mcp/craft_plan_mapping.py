"""Mapping opérations de plan approuvé → ``CraftCall`` (tâche 3c).

Le gate Craft ne lie plus seulement le *niveau* d'approbation : il lie
le **contenu exact**. Les opérations figées du plan (forme encodée du
hash de plan, flottants en milli-entiers) sont hashées
(:func:`operations_hash`) et ce hash entre dans la ``target`` signée
par l'assertion Ed25519 (voir ``write_path``/``agent_loop``) : altérer
les opérations ou la cible après approbation casse soit le hash
recalculé, soit la signature. À l'exécution, les appels attendus sont
**dérivés déterministiquement** des opérations approuvées
(:func:`expected_craft_calls`) et tout appel qui n'est pas exactement
l'un d'eux — outil, moteur, commande, accès, niveau, paramètres
appelant et serveur — est hors plan et refusé avant tout processus.

Mapping **exact, sans perte** uniquement (chaque paramètre de
l'opération est représenté dans l'appel, aucune valeur inventée) :

===================  ===========================================opération plan       appel(s) Craft (allowlist registre livré)
===================  ===========================================``clip.move``        ``yourcut.clip_move`` / ``timeline.move``
``caption.set``      ``yourcut.captions_update`` / ``captions.setText``
                     + ``captions.setTimes`` (dans cet ordre)
``clip.remove``      ``yourcut.clip_delete`` / ``timeline.delete``
                     (enhanced)
``caption.remove``   ``yourcut.captions_delete`` / ``captions.delete``
                     (enhanced)
===================  ===========================================
Toute autre opération du catalogue est **non mappable exactement**
avec l'allowlist actuelle et refuse le lot entier
(``craft_mapping_unavailable``, fail-closed, jamais de traduction
partielle/perteuse) :

- ``clip.add`` : ``timeline.place`` perd ``clip_id``/``duration_ms`` ;
- ``clip.split`` : ``timeline.razor`` perd ``new_clip_id`` (l'id créé
  par le moteur divergerait de l'état approuvé) ;
- ``clip.trim`` : ``timeline.trim`` exige un delta relatif à l'état
  de base, absent des opérations figées ;
- ``audio.set_gain`` : aucune commande gain-par-clip allowlistée
  (``mixer.setValue`` est par piste, lane non établie) ;
- ``effect.add`` : ``effects.apply`` perd ``effect_kind``/``intensity``
  (paramètre d'intensité moteur non établi) ;
- ``effect.remove`` : aucune commande de retrait d'effet allowlistée ;
- ``clip.set_speed`` : ``clip.speedDuration`` prend un pourcentage
  flottant et recalcule la durée timeline, là où l'opération porte
  un rationnel exact à durée timeline inchangée — traduction
  perteuse, refusée (le rendu local, lui, applique la vitesse).

Étendre ce tableau exige l'allowlist (registre tâche 6) et/ou l'état
de base lié au hash — hors zone ici. ``caption.set`` sur un cue absent
de l'état moteur échoue côté moteur (``setText`` sans cible) plutôt
que de créer autre chose : refus, jamais faux succès.

Ce module n'exécute rien et ne touche ni au registre (``rules.toml``/
``semantic.toml``, lus via ``Registry.build_call``), ni au relais.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
from typing import Any, Mapping, Optional, Sequence

from yourcut.core.operations import (
    Operation, OperationsError, mask_value_from_milli,
    mask_value_to_milli)
from yourcut.core.semantic import CraftCall, Registry, SemanticError

__all__ = [
    "MAPPED_OPERATIONS",
    "UNMAPPED_OPERATIONS",
    "CraftPlanMappingError",
    "call_fingerprint",
    "call_in_expected",
    "expected_craft_calls",
    "lot_matches_expected",
    "operations_hash",
    "operations_hash_matches",
    "validate_encoded_operations",
]

# Version du schéma de hash/mapping : entre dans le hash des
# opérations, un changement de mapping invalide les anciennes cibles
# signées au lieu de les réinterpréter en silence.
MAPPING_VERSION = 1

MAPPED_OPERATIONS = frozenset({
    "clip.move", "caption.set", "clip.remove", "caption.remove",
})
UNMAPPED_OPERATIONS = frozenset({
    "clip.add", "clip.split", "clip.trim", "clip.set_speed",
    "audio.set_gain", "effect.add", "effect.remove",
    # Transitions/titres/keyframes (2026-12-22) : état documentaire
    # branché MCP local, aucune traduction Craft exacte déclarée.
    "transition.set", "transition.remove", "text.set", "text.remove",
    "keyframe.set", "keyframe.remove",
    # Vague 36 : ordre/activation/préréglages, aucune commande
    # Craft exacte allowlistée.
    "effect.reorder", "effect.set_enabled",
    "effect.preset_save", "effect.preset_apply",
})

# Table unique des paramètres flottants encodés en milli-entiers
# dans la forme de plan figée (hash/journal). write_path importe
# cette table : les deux encodeurs ne peuvent plus diverger.
# Vague 6 : les paramètres fins couleur/effets/texte manquaient,
# tout plan color_update à paramètres fins échouait
# (invalid_plan puis internal_error, prouvé par harnais).
FLOAT_PARAMS = {
    "gain_db": "gain_db_milli", "intensity": "intensity_milli",
    "strength": "strength_milli", "opacity": "opacity_milli",
    "value": "value_milli",  # value : keyframe.set seul
    "amplitude_px": "amplitude_px_milli",
    "frequency_hz": "frequency_hz_milli", "decay": "decay_milli",
    "peak_pct": "peak_pct_milli", "speed_from": "speed_from_milli",
    "speed_to": "speed_to_milli", "speed_mid": "speed_mid_milli",
    "blur_sigma": "blur_sigma_milli", "focal_x": "focal_x_milli",
    "focal_y": "focal_y_milli", "temperature": "temperature_milli",
    "tint": "tint_milli", "gamma": "gamma_milli",
    "radius": "radius_milli", "angle_deg": "angle_deg_milli",
    "seed_x": "seed_x_milli", "seed_y": "seed_y_milli",
    "seed_w": "seed_w_milli", "seed_h": "seed_h_milli",
    "brightness": "brightness_milli", "contrast": "contrast_milli",
    "saturation_amount": "saturation_amount_milli",
    "crop_left": "crop_left_milli", "crop_top": "crop_top_milli",
    "crop_right": "crop_right_milli",
    "crop_bottom": "crop_bottom_milli",
    "scale_factor": "scale_factor_milli", "pos_x": "pos_x_milli",
    "pos_y": "pos_y_milli", "opacity_amount": "opacity_amount_milli",
    "similarity": "similarity_milli", "blend": "blend_milli",
    "target_lufs": "target_lufs_milli", "opacity": "opacity_milli",
    "pop_scale": "pop_scale_milli",
    "glow_strength": "glow_strength_milli",
    "pop_overshoot": "pop_overshoot_milli",
    # Vague 12 : netteté/vignettage.
    "sharpen_amount": "sharpen_amount_milli",
    "vignette_strength": "vignette_strength_milli",
    # Lot Caméra 680-690.
    "camera_pan_strength": "camera_pan_strength_milli",
    "camera_tilt_strength": "camera_tilt_strength_milli",
    "dolly_zoom_strength": "dolly_zoom_strength_milli",
    "hyperlapse_strength": "hyperlapse_strength_milli",
    "motion_deblur_strength": "motion_deblur_strength_milli",
    "lens_simulation_strength": "lens_simulation_strength_milli",
    # Vague 15 : vibrance + tons foncés/moyens/clairs.
    "vibrance": "vibrance_milli", "shadows": "shadows_milli",
    "midtones": "midtones_milli", "highlights": "highlights_milli",
    # Vague 18 : roues chromatiques + correction secondaire.
    "wheel_shadows_red": "wheel_shadows_red_milli",
    "wheel_shadows_green": "wheel_shadows_green_milli",
    "wheel_shadows_blue": "wheel_shadows_blue_milli",
    "wheel_midtones_red": "wheel_midtones_red_milli",
    "wheel_midtones_green": "wheel_midtones_green_milli",
    "wheel_midtones_blue": "wheel_midtones_blue_milli",
    "wheel_highlights_red": "wheel_highlights_red_milli",
    "wheel_highlights_green": "wheel_highlights_green_milli",
    "wheel_highlights_blue": "wheel_highlights_blue_milli",
    "selective_cyan": "selective_cyan_milli",
    "selective_magenta": "selective_magenta_milli",
    "selective_yellow": "selective_yellow_milli",
    "selective_black": "selective_black_milli",
    # Vague 19 : sélection HSL, isolation, plage de luminance.
    "hsl_hue_shift": "hsl_hue_shift_milli",
    "hsl_saturation_shift": "hsl_saturation_shift_milli",
    "hsl_intensity_shift": "hsl_intensity_shift_milli",
    "luma_min": "luma_min_milli", "luma_max": "luma_max_milli",
    "luma_shift": "luma_shift_milli",
    # Vague 20 : peau + bruit chromatique.
    "skin_strength": "skin_strength_milli",
    "skin_warmth": "skin_warmth_milli",
    "chroma_denoise": "chroma_denoise_milli",
    # Vague 22 : bruit temporel + netteté sélective.
    "temporal_denoise": "temporal_denoise_milli",
    "selective_sharpen": "selective_sharpen_milli",
    # Vague 23 : tone mapping + masque colorimétrique.
    "tone_map_strength": "tone_map_strength_milli",
    # Vague 25 : pellicule (grain/scintillement/fuite).
    "film_grain_strength": "film_grain_strength_milli",
    "film_flicker_strength": "film_flicker_strength_milli",
    "light_leak_strength": "light_leak_strength_milli",
    # Vague 28 : halation/bloom + reflet texte.
    "halation_strength": "halation_strength_milli",
    "bloom_strength": "bloom_strength_milli",
    # Vague 29 : distorsion/aberration/glow/pixelisation.
    "distortion_strength": "distortion_strength_milli",
    "chromatic_aberration_strength":
        "chromatic_aberration_strength_milli",
    "effect_glow_strength": "effect_glow_strength_milli",
    "pixelate_strength": "pixelate_strength_milli",
    # Vague 30 : mosaïque/flous/débruitage/bruit numérique.
    "mosaic_strength": "mosaic_strength_milli",
    "directional_blur_strength":
        "directional_blur_strength_milli",
    "directional_blur_angle_deg":
        "directional_blur_angle_deg_milli",
    "radial_blur_strength": "radial_blur_strength_milli",
    "video_denoise_strength": "video_denoise_strength_milli",
    "digital_noise_strength": "digital_noise_strength_milli",
    # Vague 31 : mouvement/flare/glitch/VHS/écho.
    "motion_blur_strength": "motion_blur_strength_milli",
    "lens_flare_strength": "lens_flare_strength_milli",
    "glitch_strength": "glitch_strength_milli",
    "vhs_strength": "vhs_strength_milli",
    "visual_echo_strength": "visual_echo_strength_milli",
    # Vague 33 : lumière/particules/étincelles/pluie/neige.
    "light_effects_strength": "light_effects_strength_milli",
    "particles_strength": "particles_strength_milli",
    "sparks_strength": "sparks_strength_milli",
    "rain_strength": "rain_strength_milli",
    "snow_strength": "snow_strength_milli",
    # Vague 34 : fumée/feu/brouillard/éclairs/ondulations/liquide.
    "smoke_strength": "smoke_strength_milli",
    "fire_strength": "fire_strength_milli",
    "fog_strength": "fog_strength_milli",
    "lightning_strength": "lightning_strength_milli",
    "ripples_strength": "ripples_strength_milli",
    "liquid_strength": "liquid_strength_milli",
    # Vague 35 : rétro/visage/réflexion/profondeur/caméra/mouvement.
    "retro_strength": "retro_strength_milli",
    "face_warp_strength": "face_warp_strength_milli",
    "mirror_reflection_strength": "mirror_reflection_strength_milli",
    "depth_strength": "depth_strength_milli",
    "camera_strength": "camera_strength_milli",
    "motion_effect_strength": "motion_effect_strength_milli",
    "mask_circle_radius": "mask_circle_radius_milli",
    "mask_ellipse_rx": "mask_ellipse_rx_milli",
    "mask_ellipse_ry": "mask_ellipse_ry_milli",
    "mask_polygon_radius": "mask_polygon_radius_milli",
    "mask_polygon_sides": "mask_polygon_sides_milli",
    "mask_bezier_strength": "mask_bezier_strength_milli",
    "mask_animated_strength": "mask_animated_strength_milli",
    "mask_multi_radius": "mask_multi_radius_milli",
    "mask_feather_strength": "mask_feather_strength_milli",
    "mask_invert_strength": "mask_invert_strength_milli",
    "effect_pack_strength": "effect_pack_strength_milli",
    "mask_freehand_strength": "mask_freehand_strength_milli",
    "mask_track_strength": "mask_track_strength_milli",
    "mask_roto_strength": "mask_roto_strength_milli",
    "luma_key_strength": "luma_key_strength_milli",
    "alpha_channel_strength": "alpha_channel_strength_milli",
    "composite_multilayer_strength": "composite_multilayer_strength_milli",
    "precompose_strength": "precompose_strength_milli",
    "nested_composition_strength": "nested_composition_strength_milli",
    "layer_composite_strength": "layer_composite_strength_milli",
    "video_merge_strength": "video_merge_strength_milli",
    "image_animation_strength": "image_animation_strength_milli",
    "reflection_strength": "reflection_strength_milli",
    # 339 shape_morph : opacité en milli-entier comme les autres
    # paramètres fins (paths/fill/easing sont des chaînes bornées,
    # déjà canoniques).
    "shape_opacity": "shape_opacity_milli",
    # Lot wave32 : ACES + pitch/musique en milli-entiers.
    "aces_strength": "aces_strength_milli",
    "pitch_detected_hz": "pitch_detected_hz_milli",
    "pitch_target_hz": "pitch_target_hz_milli",
    "pitch_strength": "pitch_strength_milli",
    "music_bpm": "music_bpm_milli",
    "music_target_bpm": "music_target_bpm_milli",
    # Lot wave07 : transformation scale_position 209-221 (enums
    # warp/blend/pip_corner/split déjà canoniques en chaînes).
    "anchor_x": "anchor_x_milli", "anchor_y": "anchor_y_milli",
    "pivot_x": "pivot_x_milli", "pivot_y": "pivot_y_milli",
    "transform_rotation_deg": "transform_rotation_deg_milli",
    "warp_strength": "warp_strength_milli",
    "perspective_h": "perspective_h_milli",
    "perspective_v": "perspective_v_milli",
    "perspective_correct_h": "perspective_correct_h_milli",
    "perspective_correct_v": "perspective_correct_v_milli",
    "rotate_3d_x_deg": "rotate_3d_x_deg_milli",
    "rotate_3d_y_deg": "rotate_3d_y_deg_milli",
    "blend_opacity": "blend_opacity_milli",
    "pip_scale": "pip_scale_milli",
    "pip_margin": "pip_margin_milli",
    "split_ratio": "split_ratio_milli",
    # 686 lot wave44 (crop_mode enum déjà canonique en chaîne).
    "stabilize_smoothing": "stabilize_smoothing_milli",
    "stabilize_shakiness": "stabilize_shakiness_milli",
    "stabilize_accuracy": "stabilize_accuracy_milli",
    "stabilize_zoom_pct": "stabilize_zoom_pct_milli",
    # Lot wave09 compositing : flottants des nouveaux kinds.
    "matte_similarity": "matte_similarity_milli",
    "matte_blend": "matte_blend_milli",
    "matte_feather": "matte_feather_milli",
    "element_size": "element_size_milli",
    "element_turns": "element_turns_milli",
    "element_x": "element_x_milli",
    "element_y": "element_y_milli",
    "group_opacity": "group_opacity_milli",
    # Lot wave2 x04 optique/sujet (lens_profile enum canonique).
    "rs_skew_px": "rs_skew_px_milli",
    "lens_k1": "lens_k1_milli", "lens_k2": "lens_k2_milli",
    "lens_cx": "lens_cx_milli", "lens_cy": "lens_cy_milli",
    "lens_profile_strength": "lens_profile_strength_milli",
    "fisheye_strength": "fisheye_strength_milli",
    "reposition_zoom": "reposition_zoom_milli",
    # Lot wave2 z12 (depth_asset_id/booléens auto canoniques).
    "depth_focus": "depth_focus_milli",
    "depth_range": "depth_range_milli",
    "depth_max_sigma": "depth_max_sigma_milli",
}
_MILLI_PARAMS = {v: k for k, v in FLOAT_PARAMS.items()}
_MAX_OPERATIONS = 1000


class CraftPlanMappingError(ValueError):
    """Refus typé du mapping plan → Craft. ``code`` est stable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _fail(code: str, message: str) -> CraftPlanMappingError:
    return CraftPlanMappingError(code, message)


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def validate_encoded_operations(encoded: Any) -> list[dict]:
    """Valide la forme encodée figée et retourne sa forme normalisée.

    Même contrat que ``write_path.encode_operations`` : liste non vide
    d'objets ``{"op", "params"}`` exactement, flottants en
    milli-entiers, chaque opération validée contre le catalogue fermé
    ``core.operations``. Toute autre forme = refus typé (jamais
    d'interprétation libre d'un enregistrement altéré).
    """
    if not isinstance(encoded, list) or not encoded \
            or len(encoded) > _MAX_OPERATIONS:
        raise _fail("craft_plan_invalid",
                    "opérations du plan : liste de 1 à %d requise"
                    % _MAX_OPERATIONS)
    normalized: list[dict] = []
    for index, item in enumerate(encoded):
        if not isinstance(item, Mapping) \
                or set(item) != {"op", "params"} \
                or not isinstance(item.get("params"), Mapping):
            raise _fail("craft_plan_invalid",
                        "opération %d : forme {op, params} exacte requise"
                        % index)
        params: dict[str, Any] = {}
        for name, value in item["params"].items():
            if not isinstance(name, str):
                raise _fail("craft_plan_invalid",
                            "opération %d : nom de paramètre invalide"
                            % index)
            if name == "value_mask_milli":
                try:
                    params["value"] = mask_value_from_milli(value)
                except ValueError:
                    raise _fail(
                        "craft_plan_invalid",
                        "opération %d : value_mask_milli illisible"
                        % index) from None
            elif name in FLOAT_PARAMS and not (
                    name == "value" and isinstance(value, str)):
                # Forme encodée figée : milli-entiers uniquement,
                # jamais le flottant brut (hash non canonique).
                # Candidate 356 : value couleur "#RRGGBB" (chaîne
                # canonique, validée par le catalogue ci-dessous).
                raise _fail(
                    "craft_plan_invalid",
                    "opération %d : %s doit être en milli-entier "
                    "dans la forme encodée" % (index, name))
            elif name in _MILLI_PARAMS:
                if isinstance(value, bool) \
                        or not isinstance(value, int):
                    raise _fail(
                        "craft_plan_invalid",
                        "opération %d : %s milli-entier requis"
                        % (index, name))
                params[_MILLI_PARAMS[name]] = value / 1000
            else:
                params[name] = value
        try:
            op = Operation(item.get("op"), params)
        except OperationsError as exc:
            raise _fail("craft_plan_invalid",
                        "opération %d refusée par le catalogue : %s"
                        % (index, exc.message)) from exc
        # Re-encodage canonique : la forme validée, rien d'autre, est
        # ce qui est hashé et mappé (milli-entiers exacts, clés triées
        # par le hash canonique).
        encoded_params: dict[str, Any] = {}
        for name, value in sorted(op.params.items()):
            if name == "value" and isinstance(value, dict):
                encoded_params["value_mask_milli"] = \
                    mask_value_to_milli(value)
            elif name in FLOAT_PARAMS and isinstance(
                    value, (int, float)):
                milli = round(value * 1000)
                if abs(value * 1000 - milli) > 1e-9:
                    raise _fail(
                        "craft_plan_invalid",
                        "opération %d : %s non exact au milli"
                        % (index, name))
                encoded_params[name + "_milli"] = milli
            else:
                encoded_params[name] = value
        normalized.append({"op": op.kind, "params": encoded_params})
    return normalized


def operations_hash(encoded: Any) -> str:
    """Hash canonique des opérations figées (lié à la cible signée)."""
    normalized = validate_encoded_operations(encoded)
    payload = {"schema": "yourcut.craft-plan-operations",
               "mapping_version": MAPPING_VERSION,
               "operations": normalized}
    return "sha256:" + hashlib.sha256(_canonical(payload)).hexdigest()


def operations_hash_matches(encoded: Any, expected: Any) -> bool:
    """Comparaison constante, fail-closed sur toute forme invalide."""
    if not isinstance(expected, str) \
            or not expected.startswith("sha256:") \
            or len(expected) != len("sha256:") + 64:
        return False
    try:
        actual = operations_hash(encoded)
    except CraftPlanMappingError:
        return False
    return hmac.compare_digest(actual, expected)


def _seconds(ms: int) -> float:
    return ms / 1000


def _calls_for_operation(
        op: Operation, registry: Registry, *,
        enhanced_approval: bool) -> tuple[CraftCall, ...]:
    """Appels exacts d'une opération, ou refus typé sans perte."""
    p = op.params

    def build(tool: str, command_id: str,
              params: Mapping[str, Any]) -> CraftCall:
        # approved/enhanced attestés par l'appelant APRÈS vérification
        # de l'assertion signée (gate) ; ici on ne fait que construire
        # le descripteur attendu via l'allowlist fermée.
        try:
            return registry.build_call(
                tool, "filmcraft", command_id, dict(params),
                approved=True,
                enhanced_approval=enhanced_approval)
        except SemanticError as exc:
            raise _fail(
                "craft_mapping_unavailable",
                "%s → %s/%s refusé par l'allowlist (%s) : aucun appel "
                "émis" % (op.kind, tool, command_id, exc.code)) from exc

    if op.kind == "clip.move":
        return (build("yourcut.clip_move", "timeline.move", {
            "clip_id": p["clip_id"], "track_id": p["track_id"],
            "at_seconds": _seconds(p["start_ms"])}),)
    if op.kind == "caption.set":
        return (
            build("yourcut.captions_update", "captions.setText", {
                "caption_id": p["caption_id"], "text": p["text"]}),
            build("yourcut.captions_update", "captions.setTimes", {
                "caption_id": p["caption_id"],
                "start_seconds": _seconds(p["start_ms"]),
                "end_seconds": _seconds(p["end_ms"])}),
        )
    if op.kind == "clip.remove":
        return (build("yourcut.clip_delete", "timeline.delete", {
            "clip_id": p["clip_id"]}),)
    if op.kind == "caption.remove":
        return (build("yourcut.captions_delete", "captions.delete", {
            "caption_id": p["caption_id"]}),)
    raise _fail(
        "craft_mapping_unavailable",
        "opération %s non mappable exactement en appel Craft avec "
        "l'allowlist actuelle : lot refusé, aucune traduction "
        "partielle" % op.kind)


def expected_craft_calls(
        encoded: Any, registry: Registry, *,
        enhanced_approval: bool = False) -> tuple[CraftCall, ...]:
    """Séquence exacte d'appels dérivée des opérations approuvées.

    Ordre et multiplicité des opérations préservés. Une seule
    opération non mappable refuse toute la séquence (le plan approuvé
    s'exécute en entier ou pas du tout par ce chemin).
    ``enhanced_approval`` ne doit valoir ``True`` qu'après
    vérification d'une assertion signée au niveau enhanced.
    """
    if not isinstance(registry, Registry):
        raise _fail("craft_mapping_unavailable",
                    "registre sémantique requis pour dériver les appels")
    normalized = validate_encoded_operations(encoded)
    calls: list[CraftCall] = []
    for item in normalized:
        params = {
            _MILLI_PARAMS.get(name, name): (value / 1000
                                           if name in _MILLI_PARAMS
                                           else value)
            for name, value in item["params"].items()}
        op = Operation(item["op"], params)
        calls.extend(_calls_for_operation(
            op, registry, enhanced_approval=enhanced_approval))
    return tuple(calls)


def _normalize_value(value: Any) -> Any:
    """Forme canonique comparable : 2 == 2.0, tuples == listes."""
    if isinstance(value, bool) or value is None \
            or isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        number = float(value)
        if not math.isfinite(number):
            raise _fail("craft_call_out_of_plan",
                        "paramètre numérique non fini : hors plan")
        return number + 0.0  # -0.0 -> 0.0
    if isinstance(value, Mapping):
        return {str(key): _normalize_value(item)
                for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize_value(item) for item in value]
    raise _fail("craft_call_out_of_plan",
                "paramètre de type %s : hors plan"
                % type(value).__name__)


def call_fingerprint(call: Any) -> bytes:
    """Empreinte canonique du contenu complet d'un ``CraftCall``.

    Outil, moteur, commande, accès, niveau, paramètres appelant et
    paramètres serveur (noms et valeurs) : changer un seul champ,
    ajouter un paramètre serveur ou un paramètre en plus change
    l'empreinte. Les appels attendus n'ont aucun paramètre serveur ;
    tout appel qui en porte un est donc hors plan.
    """
    if not isinstance(call, CraftCall):
        raise _fail("craft_call_out_of_plan",
                    "seul un CraftCall typé peut être dans le plan")
    caller = dict(call.caller_params)
    server = {name: call.params[name]
              for name in call.server_param_names}
    payload = {
        "tool": call.tool, "engine": call.engine,
        "command_id": call.command_id, "access": call.access,
        "approval": call.approval,
        "caller_params": _normalize_value(caller),
        "server_params": _normalize_value(server),
    }
    return _canonical(payload)


def call_in_expected(call: Any,
                     expected: Sequence[CraftCall]) -> bool:
    """``True`` ssi l'appel est exactement l'un des appels dérivés."""
    try:
        fingerprint = call_fingerprint(call)
        return any(hmac.compare_digest(
            fingerprint, call_fingerprint(candidate))
            for candidate in expected)
    except CraftPlanMappingError:
        return False


def lot_matches_expected(calls: Sequence[CraftCall],
                         expected: Sequence[CraftCall]) -> bool:
    """Égalité exacte de séquence (ordre + multiplicité)."""
    if len(calls) != len(expected):
        return False
    try:
        return all(hmac.compare_digest(
            call_fingerprint(call), call_fingerprint(candidate))
            for call, candidate in zip(calls, expected))
    except CraftPlanMappingError:
        return False
