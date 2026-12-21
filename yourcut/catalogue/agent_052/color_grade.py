"""Agent 052 — logique pure étalonnage (stdlib, aucun shell, asset_id seulement en amont).

Couvre en logique testable : LUT 3D .cube (parse/write/apply trilinéaire),
création de LUT depuis une transformée, comparaison de LUT, remplacement
d'une couleur (teinte cible ± tolérance), correspondance entre plans
(gain/offset par canal depuis moyennes/écarts), validation d'un graphe de
nœuds d'étalonnage (DAG) et d'une pile de calques. Le rendu pixel réel
reste au moteur FilmCraft (crates/color), non prouvé ici bout en bout.
"""
import colorsys
import math

RGB = tuple  # (r,g,b) floats 0..1


def _clamp(x):
    return max(0.0, min(1.0, float(x)))


class Lut3D:
    def __init__(self, size, data, title=""):
        if size < 2 or len(data) != size ** 3:
            raise ValueError("taille LUT incohérente")
        self.size, self.data, self.title = size, [tuple(map(_clamp, c)) for c in data], title

    @classmethod
    def identity(cls, size=17):
        n = size - 1
        return cls(size, [(r / n, g / n, b / n)
                          for b in range(size) for g in range(size) for r in range(size)],
                   "identity")

    @classmethod
    def from_transform(cls, fn, size=17, title="custom"):
        base = cls.identity(size)
        return cls(size, [fn(c) for c in base.data], title)

    def to_cube(self):
        lines = [f'TITLE "{self.title}"', f"LUT_3D_SIZE {self.size}",
                 "DOMAIN_MIN 0.0 0.0 0.0", "DOMAIN_MAX 1.0 1.0 1.0"]
        lines += [f"{r:.6f} {g:.6f} {b:.6f}" for r, g, b in self.data]
        return "\n".join(lines) + "\n"

    @classmethod
    def from_cube(cls, text):
        size, title, data = None, "", []
        for line in text.splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            up = s.upper()
            if up.startswith("TITLE"):
                title = s.split('"')[1] if '"' in s else ""
            elif up.startswith("LUT_3D_SIZE"):
                size = int(s.split()[-1])
            elif up.startswith(("LUT_1D_SIZE", "DOMAIN_")):
                continue
            else:
                p = s.split()
                if len(p) != 3:
                    raise ValueError(f"ligne LUT invalide: {s!r}")
                data.append(tuple(float(x) for x in p))
        if size is None:
            raise ValueError("LUT_3D_SIZE manquant")
        return cls(size, data, title)

    def apply(self, rgb):
        n = self.size - 1
        pos = [_clamp(c) * n for c in rgb]
        lo = [min(int(p), n - 1) for p in pos]
        frac = [pos[i] - lo[i] for i in range(3)]
        out = [0.0, 0.0, 0.0]
        for db in (0, 1):
            for dg in (0, 1):
                for dr in (0, 1):
                    w = ((frac[0] if dr else 1 - frac[0]) *
                         (frac[1] if dg else 1 - frac[1]) *
                         (frac[2] if db else 1 - frac[2]))
                    idx = ((lo[2] + db) * self.size + (lo[1] + dg)) * self.size + (lo[0] + dr)
                    for ch in range(3):
                        out[ch] += w * self.data[idx][ch]
        return tuple(_clamp(c) for c in out)


def compare_luts(a, b, samples=None):
    """Delta moyen/max entre deux LUT sur grille d'échantillons (comparaison de LUT)."""
    samples = samples or Lut3D.identity(9).data
    deltas = []
    for c in samples:
        x, y = a.apply(c), b.apply(c)
        deltas.append(math.sqrt(sum((x[i] - y[i]) ** 2 for i in range(3))))
    return {"mean_delta": sum(deltas) / len(deltas), "max_delta": max(deltas),
            "samples": len(deltas), "identical": max(deltas) < 1e-9}


def replace_color(rgb, source_hue_deg, target_hue_deg, tolerance_deg=30.0, feather_deg=15.0):
    """Remplace une teinte par une autre, fondu aux bords (HSL Secondary simplifié)."""
    if tolerance_deg < 0 or feather_deg < 0:
        raise ValueError("tolérance négative")
    h, s, v = colorsys.rgb_to_hsv(*[_clamp(c) for c in rgb])
    if s < 1e-6:
        return tuple(rgb)
    d = abs((h * 360 - source_hue_deg + 180) % 360 - 180)
    if d <= tolerance_deg:
        w = 1.0
    elif feather_deg and d < tolerance_deg + feather_deg:
        w = 1.0 - (d - tolerance_deg) / feather_deg
    else:
        return tuple(rgb)
    shift = ((target_hue_deg - source_hue_deg + 180) % 360 - 180) / 360.0
    return colorsys.hsv_to_rgb((h + shift * w) % 1.0, s, v)


def shot_match(source_stats, reference_stats):
    """Correspondance entre plans : gain/offset par canal (moyenne, écart-type)."""
    gains, offsets = [], []
    for (sm, ss), (rm, rs) in zip(source_stats, reference_stats):
        gain = (rs / ss) if ss > 1e-9 else 1.0
        gains.append(gain)
        offsets.append(rm - gain * sm)
    return {"gain": gains, "offset": offsets}


def apply_gain_offset(rgb, match):
    return tuple(_clamp(match["gain"][i] * rgb[i] + match["offset"][i]) for i in range(3))


def validate_node_graph(nodes):
    """Nœuds d'étalonnage : [{id, inputs:[id]}] -> ordre topologique ou ValueError (cycle)."""
    ids = [n["id"] for n in nodes]
    if len(set(ids)) != len(ids):
        raise ValueError("ids de nœuds dupliqués")
    known = set(ids)
    for n in nodes:
        unknown = set(n.get("inputs", [])) - known
        if unknown:
            raise ValueError(f"entrées inconnues: {sorted(unknown)}")
    order, done, pending = [], set(), list(nodes)
    while pending:
        ready = [n for n in pending if set(n.get("inputs", [])) <= done]
        if not ready:
            raise ValueError("cycle dans le graphe de nœuds")
        for n in ready:
            order.append(n["id"]); done.add(n["id"]); pending.remove(n)
    return order


def validate_layer_stack(layers):
    """Calques d'étalonnage : opacité 0..1, mode connu, ids uniques -> ordre bas->haut."""
    modes = {"normal", "multiply", "screen", "overlay", "soft_light", "luminosity", "color"}
    seen = set()
    for layer in layers:
        if layer["id"] in seen:
            raise ValueError("ids de calques dupliqués")
        seen.add(layer["id"])
        if layer.get("mode", "normal") not in modes:
            raise ValueError(f"mode inconnu: {layer.get('mode')}")
        if not 0.0 <= layer.get("opacity", 1.0) <= 1.0:
            raise ValueError("opacité hors 0..1")
    return [l["id"] for l in layers if l.get("enabled", True)]
