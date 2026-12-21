"""Pure-logic compositing plan validation (stdlib only, no rendering).

Covers alpha premultiply math, the Porter-Duff "over" operator, layer-stack
ordering and node-graph DAG validation proposed for ids 326-334. Rendering,
inpainting, 3D and camera tracking stay in their engines; this module only
validates/transforms typed plans an AI tool would submit. asset_id only.
"""
from __future__ import annotations

BLEND_MODES = ("normal", "add", "multiply", "screen")
ALPHA_MODES = ("straight", "premultiplied", "none")

def _unit(v, name):
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0.0 <= v <= 1.0:
        raise ValueError(f"{name} must be a number in [0,1]")
    return float(v)

def premultiply(rgba):
    r, g, b, a = (_unit(v, "channel") for v in rgba)
    return (r * a, g * a, b * a, a)

def unpremultiply(rgba):
    r, g, b, a = (_unit(v, "channel") for v in rgba)
    if a == 0.0:
        return (0.0, 0.0, 0.0, 0.0)
    return tuple(min(1.0, c / a) for c in (r, g, b)) + (a,)

def over(fg_straight, bg_straight, opacity=1.0):
    """Porter-Duff over for straight-alpha RGBA tuples in [0,1]."""
    opacity = _unit(opacity, "opacity")
    fr, fg_, fb, fa = premultiply(fg_straight)
    fa *= opacity; fr *= opacity; fg_ *= opacity; fb *= opacity
    br, bg_, bb, ba = premultiply(bg_straight)
    out_a = fa + ba * (1.0 - fa)
    if out_a == 0.0:
        return (0.0, 0.0, 0.0, 0.0)
    return tuple((f + b * (1.0 - fa)) / out_a
                 for f, b in ((fr, br), (fg_, bg_), (fb, bb))) + (out_a,)

def validate_layer_stack(layers):
    """layers: bottom->top list of dicts asset_id/opacity/blend/alpha_mode."""
    if not isinstance(layers, list) or not layers:
        raise ValueError("layers must be a non-empty list")
    seen = set()
    for i, layer in enumerate(layers):
        aid = layer.get("asset_id")
        if not isinstance(aid, str) or not aid or "/" in aid or "\\" in aid:
            raise ValueError(f"layer {i}: asset_id required (no path)")
        if aid in seen:
            raise ValueError(f"duplicate asset_id {aid}")
        seen.add(aid)
        _unit(layer.get("opacity", 1.0), "opacity")
        if layer.get("blend", "normal") not in BLEND_MODES:
            raise ValueError(f"layer {i}: unknown blend")
        if layer.get("alpha_mode", "straight") not in ALPHA_MODES:
            raise ValueError(f"layer {i}: unknown alpha_mode")
    return [l["asset_id"] for l in layers]  # render order bottom->top

def validate_node_graph(nodes, edges):
    """Return topological order; reject cycles/unknown endpoints."""
    ids = [n.get("node_id") for n in nodes]
    if len(ids) != len(set(ids)) or any(not i for i in ids):
        raise ValueError("node_id values must be unique and non-empty")
    known = set(ids); deps = {i: set() for i in ids}
    for e in edges:
        src, dst = e.get("from_node"), e.get("to_node")
        if src not in known or dst not in known or src == dst:
            raise ValueError("edge endpoints must be known distinct nodes")
        deps[dst].add(src)
    order, ready = [], sorted(i for i in ids if not deps[i])
    while ready:
        n = ready.pop(0); order.append(n)
        for m in sorted(deps):
            if n in deps[m]:
                deps[m].discard(n)
                if not deps[m] and m not in order and m not in ready:
                    ready.append(m)
        ready.sort()
    if len(order) != len(ids):
        raise ValueError("node graph contains a cycle")
    return order
