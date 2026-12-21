"""Pure-logic 3D scene plan validation (agent 085, ids 740-748).

No rendering, no shell, no paths: assets are referenced by asset_id only.
The validated plan is what a typed yourcut.scene3d_* AI tool would hand to
EffectCraft's three_d renderer or to the separate Blender (GPL) engine.
"""
import math
import re

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
LIGHT_KINDS = ("point", "spot", "area", "sun")
TEXTURE_SLOTS = ("base_color", "roughness", "metallic", "normal", "emission")


def _id(value, field):
    if not isinstance(value, str) or not _ID.match(value):
        raise ValueError(f"{field} must be a safe id (asset_id/object_id only)")
    return value


def _num(value, field, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a number")
    v = float(value)
    if not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{field} out of range [{lo}, {hi}]")
    return v


def _vec3(value, field, lo=-1e4, hi=1e4):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"{field} must be [x, y, z]")
    return [_num(c, field, lo, hi) for c in value]


def validate_scale(scale, uniform_lock=False):
    """740 - 3D scale: positive factors, optional uniform lock."""
    s = _vec3(scale, "scale", 1e-4, 1e3)
    if uniform_lock and not (s[0] == s[1] == s[2]):
        raise ValueError("uniform_lock requires equal scale factors")
    return {"scale": s, "volume_factor": s[0] * s[1] * s[2]}


def validate_material(material):
    """741 - PBR material (Principled-style), bounded, no free code."""
    if not isinstance(material, dict):
        raise ValueError("material must be an object")
    unknown = set(material) - {"material_id", "base_color_rgb", "metallic",
                               "roughness", "ior", "transmission", "emission_strength"}
    if unknown:
        raise ValueError(f"unknown material fields: {sorted(unknown)}")
    rgb = _vec3(material.get("base_color_rgb", [1, 1, 1]), "base_color_rgb", 0, 1)
    return {
        "material_id": _id(material.get("material_id"), "material_id"),
        "base_color_rgb": rgb,
        "metallic": _num(material.get("metallic", 0.0), "metallic", 0, 1),
        "roughness": _num(material.get("roughness", 0.5), "roughness", 0, 1),
        "ior": _num(material.get("ior", 1.45), "ior", 1.0, 2.5),
        "transmission": _num(material.get("transmission", 0.0), "transmission", 0, 1),
        "emission_strength": _num(material.get("emission_strength", 0.0),
                                  "emission_strength", 0, 100),
    }


def validate_texture(texture):
    """742 - texture bound to a material slot by asset_id only."""
    if not isinstance(texture, dict):
        raise ValueError("texture must be an object")
    slot = texture.get("slot")
    if slot not in TEXTURE_SLOTS:
        raise ValueError(f"slot must be one of {TEXTURE_SLOTS}")
    return {
        "asset_id": _id(texture.get("asset_id"), "asset_id"),
        "material_id": _id(texture.get("material_id"), "material_id"),
        "slot": slot,
        "uv_scale": _vec3(texture.get("uv_scale", [1, 1, 1]), "uv_scale", 1e-3, 1e3),
        "color_space": "srgb" if slot in ("base_color", "emission") else "linear",
    }


def validate_light(light):
    """743 - light with bounded energy; shadows flagged for 745."""
    if not isinstance(light, dict) or light.get("kind") not in LIGHT_KINDS:
        raise ValueError(f"kind must be one of {LIGHT_KINDS}")
    return {
        "light_id": _id(light.get("light_id"), "light_id"),
        "kind": light["kind"],
        "position": _vec3(light.get("position", [0, 0, 0]), "position"),
        "energy": _num(light.get("energy", 100.0), "energy", 0, 1e6),
        "color_rgb": _vec3(light.get("color_rgb", [1, 1, 1]), "color_rgb", 0, 1),
        "cast_shadow": bool(light.get("cast_shadow", True)),
        "shadow_softness": _num(light.get("shadow_softness", 0.5),
                                "shadow_softness", 0, 1),
    }


def validate_camera(camera):
    """744+748 - 3D camera and depth of field (focus/aperture)."""
    if not isinstance(camera, dict):
        raise ValueError("camera must be an object")
    focal = _num(camera.get("focal_mm", 42.0), "focal_mm", 8, 300)
    focus = _num(camera.get("focus_distance_m", 5.0), "focus_distance_m", 0.05, 1e4)
    fstop = _num(camera.get("f_stop", 2.8), "f_stop", 0.7, 64)
    # Thin-lens circle-of-confusion estimate for an object at 2x focus
    # distance, sensor width 36mm: purely indicative plan metadata.
    aperture_mm = focal / fstop
    coc_mm = aperture_mm * abs(2 * focus - focus) / (2 * focus) * (focal / 1000.0) / focus
    return {
        "camera_id": _id(camera.get("camera_id"), "camera_id"),
        "position": _vec3(camera.get("position", [0, 0, 11]), "position"),
        "focal_mm": focal,
        "focus_distance_m": focus,
        "f_stop": fstop,
        "dof_enabled": bool(camera.get("dof_enabled", False)),
        "coc_estimate_mm_at_2x_focus": round(coc_mm, 6),
    }


def validate_render_features(features):
    """745-747 - dynamic shadows / reflections / refraction toggles.

    These need a path-tracing or shadow-mapped renderer: the plan only
    records bounded intent; execution belongs to EffectCraft three_d or
    the separate Blender/Cycles engine, never to this module.
    """
    if not isinstance(features, dict):
        raise ValueError("features must be an object")
    unknown = set(features) - {"dynamic_shadows", "shadow_map_size",
                               "reflections", "reflection_bounces",
                               "refraction", "refraction_bounces"}
    if unknown:
        raise ValueError(f"unknown render feature fields: {sorted(unknown)}")
    size = features.get("shadow_map_size", 2048)
    if size not in (512, 1024, 2048, 4096):
        raise ValueError("shadow_map_size must be 512/1024/2048/4096")
    return {
        "dynamic_shadows": bool(features.get("dynamic_shadows", True)),
        "shadow_map_size": size,
        "reflections": bool(features.get("reflections", True)),
        "reflection_bounces": int(_num(features.get("reflection_bounces", 4),
                                       "reflection_bounces", 0, 32)),
        "refraction": bool(features.get("refraction", False)),
        "refraction_bounces": int(_num(features.get("refraction_bounces", 4),
                                       "refraction_bounces", 0, 32)),
    }


def validate_scene_plan(plan):
    """Validate a whole typed scene3d plan; returns normalized plan."""
    if not isinstance(plan, dict):
        raise ValueError("plan must be an object")
    objects = plan.get("objects", [])
    if not isinstance(objects, list) or len(objects) > 256:
        raise ValueError("objects must be a list of at most 256")
    norm_objects = []
    for obj in objects:
        if not isinstance(obj, dict):
            raise ValueError("object must be an object")
        norm_objects.append({
            "object_id": _id(obj.get("object_id"), "object_id"),
            "asset_id": _id(obj["asset_id"], "asset_id") if obj.get("asset_id") else None,
            **validate_scale(obj.get("scale", [1, 1, 1]),
                             bool(obj.get("uniform_lock", False))),
            "material_id": _id(obj["material_id"], "material_id")
                           if obj.get("material_id") else None,
        })
    return {
        "objects": norm_objects,
        "materials": [validate_material(m) for m in plan.get("materials", [])],
        "textures": [validate_texture(t) for t in plan.get("textures", [])],
        "lights": [validate_light(l) for l in plan.get("lights", [])],
        "cameras": [validate_camera(c) for c in plan.get("cameras", [])],
        "render_features": validate_render_features(plan.get("render_features", {})),
    }
