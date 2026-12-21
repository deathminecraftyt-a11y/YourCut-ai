"""Pure-logic 3D animation/simulation plan validation (agent 086, ids 749-756).

No rendering, no shell, no paths: assets by asset_id only. Validated plans are
what typed yourcut.scene3d_* AI tools would hand to EffectCraft (three_d /
model / effects sim) or to the separate Blender (GPL) engine for rigging and
fluid/smoke/fire (Mantaflow), which do not exist in-tree yet.
Timeline-first (video-creator-ai): every plan carries fps + duration.
"""
import math
import random
import re

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
EASINGS = ("hold", "linear", "smoothstep")
MAX_PARTICLES = 200_000
MAX_VOXELS = 256 ** 3


def _id(v, f):
    if not isinstance(v, str) or not _ID.match(v):
        raise ValueError(f"{f} must be a safe id (asset_id only, no paths)")
    return v


def _num(v, f, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{f} must be a number")
    v = float(v)
    if not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{f} out of range [{lo}, {hi}]")
    return v


def _vec3(v, f, lo=-1e4, hi=1e4):
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        raise ValueError(f"{f} must be [x, y, z]")
    return [_num(c, f, lo, hi) for c in v]


def _timeline(plan):
    fps = _num(plan.get("fps", 30), "fps", 1, 240)
    dur = _num(plan.get("duration_s"), "duration_s", 0.04, 3600)
    return fps, dur, int(round(fps * dur))


def _track(keys, duration, fields):
    """Validate keyframes: sorted, unique, inside timeline; returns normalized."""
    if not isinstance(keys, list) or not 1 <= len(keys) <= 4096:
        raise ValueError("keyframes must be a list of 1..4096")
    out, prev = [], -1.0
    for k in keys:
        if not isinstance(k, dict):
            raise ValueError("keyframe must be an object")
        unknown = set(k) - {"time_s", "easing"} - set(fields)
        if unknown:
            raise ValueError(f"unknown keyframe fields: {sorted(unknown)}")
        t = _num(k.get("time_s"), "time_s", 0, duration)
        if t <= prev:
            raise ValueError("keyframe times must be strictly increasing")
        prev = t
        easing = k.get("easing", "linear")
        if easing not in EASINGS:
            raise ValueError(f"easing must be one of {EASINGS}")
        row = {"time_s": t, "easing": easing}
        for name, (lo, hi, default) in fields.items():
            row[name] = (_vec3(k.get(name, default), name, lo, hi)
                         if isinstance(default, list)
                         else _num(k.get(name, default), name, lo, hi))
        out.append(row)
    return out


def _sample(track, t, fields):
    """Interpolate a validated track at t (clamped to ends)."""
    if t <= track[0]["time_s"]:
        return {f: track[0][f] for f in fields}
    if t >= track[-1]["time_s"]:
        return {f: track[-1][f] for f in fields}
    for a, b in zip(track, track[1:]):
        if a["time_s"] <= t <= b["time_s"]:
            u = (t - a["time_s"]) / (b["time_s"] - a["time_s"])
            if a["easing"] == "hold":
                u = 0.0
            elif a["easing"] == "smoothstep":
                u = u * u * (3 - 2 * u)
            return {f: ([x + (y - x) * u for x, y in zip(a[f], b[f])]
                        if isinstance(a[f], list) else a[f] + (b[f] - a[f]) * u)
                    for f in fields}
    raise AssertionError("unreachable")


def validate_camera_animation(plan):
    """749 - camera keyframes: position / look_at / focal, sampled mid-shot."""
    fps, dur, frames = _timeline(plan)
    fields = {"position": (-1e4, 1e4, [0, 0, 11]),
              "look_at": (-1e4, 1e4, [0, 0, 0]),
              "focal_mm": (8, 300, 42.0)}
    track = _track(plan.get("keyframes"), dur, fields)
    for k in track:
        if math.dist(k["position"], k["look_at"]) < 1e-6:
            raise ValueError("camera position must differ from look_at")
    return {"camera_id": _id(plan.get("camera_id"), "camera_id"), "fps": fps,
            "duration_s": dur, "frames": frames, "keyframes": track,
            "sample_mid": _sample(track, dur / 2, fields)}


def validate_object_animation(plan):
    """750 - object TRS keyframes (position / rotation_deg / scale>0)."""
    fps, dur, frames = _timeline(plan)
    fields = {"position": (-1e4, 1e4, [0, 0, 0]),
              "rotation_deg": (-3600, 3600, [0, 0, 0]),
              "scale": (1e-4, 1e3, [1, 1, 1])}
    track = _track(plan.get("keyframes"), dur, fields)
    return {"object_id": _id(plan.get("object_id"), "object_id"), "fps": fps,
            "duration_s": dur, "frames": frames, "keyframes": track,
            "sample_mid": _sample(track, dur / 2, fields)}


def validate_character_animation(plan):
    """751 - play an imported clip (glTF/FBX skin anim): loop/clamp mapping."""
    fps, dur, frames = _timeline(plan)
    clip_dur = _num(plan.get("clip_duration_s"), "clip_duration_s", 0.04, 3600)
    mode = plan.get("loop_mode", "clamp")
    if mode not in ("clamp", "loop", "ping_pong"):
        raise ValueError("loop_mode must be clamp|loop|ping_pong")
    speed = _num(plan.get("speed", 1.0), "speed", 0.01, 100)
    joints = plan.get("joint_count")
    if isinstance(joints, bool) or not isinstance(joints, int) or not 1 <= joints <= 1024:
        raise ValueError("joint_count must be an integer 1..1024")
    t = dur * speed
    if mode == "clamp":
        mapped = min(t, clip_dur)
    elif mode == "loop":
        mapped = t % clip_dur
    else:
        m = t % (2 * clip_dur)
        mapped = m if m <= clip_dur else 2 * clip_dur - m
    return {"asset_id": _id(plan.get("asset_id"), "asset_id"),
            "clip_id": _id(plan.get("clip_id"), "clip_id"), "fps": fps,
            "duration_s": dur, "frames": frames, "loop_mode": mode,
            "speed": speed, "joint_count": joints,
            "clip_time_at_end_s": round(mapped, 6)}


def validate_rig(plan):
    """752 - rig spec to create: bone tree (acyclic) + skin weights summing to 1."""
    bones = plan.get("bones")
    if not isinstance(bones, list) or not 1 <= len(bones) <= 1024:
        raise ValueError("bones must be a list of 1..1024")
    names, parents = set(), {}
    for b in bones:
        if not isinstance(b, dict) or set(b) - {"name", "parent", "head", "tail"}:
            raise ValueError("bone fields: name, parent, head, tail")
        name = _id(b.get("name"), "bone name")
        if name in names:
            raise ValueError(f"duplicate bone {name}")
        names.add(name)
        parents[name] = b.get("parent")
        head, tail = _vec3(b.get("head"), "head"), _vec3(b.get("tail"), "tail")
        if math.dist(head, tail) < 1e-6:
            raise ValueError(f"bone {name} has zero length")
    roots = 0
    for name, parent in parents.items():
        if parent is None:
            roots += 1
            continue
        _id(parent, "parent")
        if parent not in names or parent == name:
            raise ValueError(f"bone {name}: unknown/self parent")
        seen, cur = set(), name
        while parents[cur] is not None:
            cur = parents[cur]
            if cur in seen:
                raise ValueError("bone hierarchy has a cycle")
            seen.add(cur)
    if roots != 1:
        raise ValueError("rig must have exactly one root bone")
    weights = plan.get("vertex_weights", [])
    if not isinstance(weights, list) or len(weights) > 100000:
        raise ValueError("vertex_weights must be a list")
    for w in weights:
        if not isinstance(w, dict) or not 1 <= len(w) <= 4:
            raise ValueError("each vertex: 1..4 bone weights")
        total = 0.0
        for bone, value in w.items():
            if bone not in names:
                raise ValueError(f"weight on unknown bone {bone}")
            total += _num(value, "weight", 0, 1)
        if abs(total - 1.0) > 1e-4:
            raise ValueError("vertex weights must sum to 1")
    return {"asset_id": _id(plan.get("asset_id"), "asset_id"),
            "bone_count": len(bones), "root": [n for n, p in parents.items() if p is None][0],
            "weighted_vertices": len(weights)}


def validate_particles(plan):
    """753 - 3D particle emitter plan + deterministic seeded preview step."""
    fps, dur, frames = _timeline(plan)
    rate = _num(plan.get("birth_rate_per_s"), "birth_rate_per_s", 0, 100000)
    life = _num(plan.get("lifetime_s", 2.0), "lifetime_s", 0.04, 600)
    alive_est = int(rate * min(life, dur))
    if alive_est > MAX_PARTICLES:
        raise ValueError(f"estimated alive particles {alive_est} > cap {MAX_PARTICLES}")
    seed = plan.get("seed", 0)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2**31:
        raise ValueError("seed must be an integer in [0, 2^31)")
    gravity = _vec3(plan.get("gravity", [0, -9.81, 0]), "gravity", -100, 100)
    origin = _vec3(plan.get("origin", [0, 0, 0]), "origin")
    vel = _vec3(plan.get("initial_velocity", [0, 1, 0]), "initial_velocity", -1000, 1000)
    spread = _num(plan.get("velocity_spread", 0.0), "velocity_spread", 0, 1000)
    rng = random.Random(seed)
    preview = []
    for _ in range(min(8, alive_est)):
        v = [vel[i] + rng.uniform(-spread, spread) for i in range(3)]
        preview.append([round(origin[i] + v[i] * life + 0.5 * gravity[i] * life ** 2, 6)
                        for i in range(3)])
    return {"emitter_id": _id(plan.get("emitter_id"), "emitter_id"), "fps": fps,
            "duration_s": dur, "frames": frames, "birth_rate_per_s": rate,
            "lifetime_s": life, "alive_estimate": alive_est,
            "total_born_estimate": int(rate * dur), "seed": seed,
            "preview_end_positions": preview}


_SIM = {  # 754 fluid / 755 smoke / 756 fire: bounded voxel sim plans (to create)
    "fluid": {"extra": ("viscosity", 0.0, 10.0, 0.001)},
    "smoke": {"extra": ("buoyancy", -10.0, 10.0, 1.0)},
    "fire": {"extra": ("temperature_k", 300.0, 3000.0, 1200.0)},
}


def validate_simulation(plan, kind):
    """754/755/756 - voxel sim plan: resolution/memory caps, no free code."""
    if kind not in _SIM:
        raise ValueError(f"kind must be one of {tuple(_SIM)}")
    fps, dur, frames = _timeline(plan)
    res = plan.get("resolution")
    if (not isinstance(res, (list, tuple)) or len(res) != 3 or
            any(isinstance(r, bool) or not isinstance(r, int) or not 8 <= r <= 256
                for r in res)):
        raise ValueError("resolution must be [x,y,z] integers 8..256")
    voxels = res[0] * res[1] * res[2]
    if voxels > MAX_VOXELS:
        raise ValueError("voxel count over cap")
    substeps = plan.get("substeps", 1)
    if isinstance(substeps, bool) or not isinstance(substeps, int) or not 1 <= substeps <= 64:
        raise ValueError("substeps must be an integer 1..64")
    name, lo, hi, default = _SIM[kind]["extra"]
    return {"kind": kind, "domain_id": _id(plan.get("domain_id"), "domain_id"),
            "fps": fps, "duration_s": dur, "frames": frames,
            "resolution": list(res), "voxels": voxels,
            "memory_estimate_mb": round(voxels * 32 / 1e6, 3),
            "substeps": substeps, "total_steps": frames * substeps,
            "density": _num(plan.get("density", 1.0), "density", 0, 100),
            name: _num(plan.get(name, default), name, lo, hi),
            "cache_asset_id": _id(plan["cache_asset_id"], "cache_asset_id")
            if plan.get("cache_asset_id") else None}
