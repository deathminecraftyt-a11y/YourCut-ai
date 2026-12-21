#!/usr/bin/env python3
"""QA contraste du fond royal YourCut — voile 0,45, pires fonds.

Recalcule les ratios WCAG 2.x (luminance relative, composition alpha en
sRGB comme egui/CSS) sur les deux piles qui comptent :

1. Pile réelle actuelle (`background_render.rs`) : fond -> voile couleur
   `surface.background` du thème à l'opacité `veil` (photo seulement ;
   `color`/`royal` sans voile, `video`/`trend` en repli royal) ->
   panneaux opaques aux tokens `yourcut/theme/quantum.royal.json`.
   Tout texte posé directement sur le fond voilé (hors panneau) est
   mesuré à part : c'est là que le voile 0,45 ne suffit pas.
2. Pile cible verre translucide (skill `quantum-royal-glass-style`) :
   fond -> voile -> verre (subtle 0,76 / balanced 0,52 clair, 0,48
   sombre / crystal 0,35 / elevated 0,72).

Pires fonds : photo blanche en thème sombre, photo noire en thème
clair. Seuils AA : texte normal >= 4,5 ; texte large, icônes porteuses
de sens, focus et bordures >= 3.

Le script est vert si les verdicts attendus tiennent — y compris les
échecs connus, encodés comme règles bloquantes (voir
docs/qa-fond-royal.md) : un échec qui disparaît ou un succès qui
régresse fait échouer le script, pour forcer la mise à jour du doc.
Stdlib uniquement. Usage : python3 scripts/qa-fond.py [--json]
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
THEME = ROOT / "yourcut" / "theme" / "quantum.royal.json"
VEIL = 0.45  # défaut et minimum imposés (prefs.rs : clamp 0,45..=0,85)
AA_TEXT = 4.5
AA_LARGE = 3.0

# Verre du skill quantum-royal-glass-style : (couleur, alpha) par thème.
GLASS = {
    "light": {"color": "#FFFFFF", "subtle": 0.76, "balanced": 0.52,
              "crystal": 0.35, "elevated": 0.72},
    "dark": {"color": "#0F172A", "subtle": 0.76, "balanced": 0.48,
             "crystal": 0.35, "elevated": 0.72},
}
WORST_BG = {"light": "#000000", "dark": "#FFFFFF"}  # photo noire / blanche
NUANCES = ["#1D4ED8", "#3730A3", "#0F4C81", "#0369A1"]  # royal/saphir/ardoise/océan
MONITOR = ["#1A1A1A", "#101418"]  # fond neutre opaque moniteur/scopes


def hx(s):
    return tuple(int(s[i:i + 2], 16) for i in (1, 3, 5))


def comp(fg, alpha, bg):
    """Composition alpha « over » en sRGB (egui/CSS), canaux 0..255."""
    return tuple(alpha * f + (1 - alpha) * b for f, b in zip(fg, bg))


def luminance(rgb):
    def lin(c):
        c /= 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(fg, bg):
    la, lb = luminance(fg), luminance(bg)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def min_veil(text, theme, glass_alpha):
    """Plus petit voile (pas 0,001) atteignant AA texte, ou None."""
    for v in range(1001):
        bg = comp(hx(theme["veil"]), v / 1000, hx(theme["worst"]))
        if glass_alpha is not None:
            bg = comp(hx(theme["glass"]["color"]), glass_alpha, bg)
        if ratio(hx(text), bg) >= AA_TEXT:
            return v / 1000
    return None


def main():
    theme = json.loads(THEME.read_text(encoding="utf-8"))
    checks = []  # (nom, ratio, verdict attendu "pass"/"fail", seuil)

    def check(name, value, expected, threshold=AA_TEXT):
        checks.append((name, round(value, 2), expected, threshold))

    report = {}
    for mode in ("light", "dark"):
        tok = theme[mode]
        veil_color = tok["surface.background"]  # couleur du voile réel
        worst = WORST_BG[mode]
        glass = GLASS[mode]
        veiled = comp(hx(veil_color), VEIL, hx(worst))
        texts = {
            "normal": tok["text.normal"],
            "muted": tok["text.muted"],
            "faint": tok["text.faint"],
            "accent.text": tok["accent.text"],
            "focus": tok["line.focus"],
            "accent.indicator": tok["accent.indicator"],
        }
        entry = {"veil_color": veil_color, "worst_bg": worst, "stacks": {}}

        # Pile 1a : texte direct sur fond voilé 0,45 (hors panneau).
        direct = {n: round(ratio(hx(c), veiled), 2) for n, c in texts.items()}
        entry["stacks"]["direct_sur_voile_0.45"] = direct
        # Échec connu : aucun texte essentiel hors panneau à 0,45.
        check(f"{mode} direct normal", direct["normal"], "fail")
        check(f"{mode} direct muted", direct["muted"], "fail")

        # Pile 1b : panneaux opaques (indépendants du fond).
        for panel in ("surface.panel", "surface.chrome", "surface.lane",
                      "surface.sunken", "state.selected", "state.hover"):
            vals = {n: round(ratio(hx(c), hx(tok[panel])), 2)
                    for n, c in texts.items()}
            entry["stacks"][f"panneau_opaque:{panel}"] = vals
            check(f"{mode} {panel} normal", vals["normal"], "pass")
            check(f"{mode} {panel} muted", vals["muted"], "pass")
            check(f"{mode} {panel} focus", vals["focus"], "pass", AA_LARGE)
        # faint clair échoue AA texte sur tous les panneaux opaques :
        # décoratif / désactivé / grand libellé seulement.
        if mode == "light":
            check("light panneau faint (décoratif)",
                  entry["stacks"]["panneau_opaque:surface.panel"]["faint"],
                  "fail")

        # Pile 2 : verre translucide sur fond voilé 0,45.
        for level in ("subtle", "balanced", "crystal", "elevated"):
            panel = comp(hx(glass["color"]), glass[level], veiled)
            vals = {n: round(ratio(hx(c), panel), 2) for n, c in texts.items()}
            entry["stacks"][f"verre_{level}_{glass[level]}"] = vals
            check(f"{mode} verre {level} normal", vals["normal"], "pass")
        bal = entry["stacks"][f"verre_balanced_{glass['balanced']}"]
        ele = entry["stacks"]["verre_elevated_0.72"]
        cry = entry["stacks"]["verre_crystal_0.35"]
        # muted : passe en sombre balanced, échoue en clair balanced et
        # en crystal des deux côtés ; elevated/subtle le sauvent partout.
        check(f"{mode} verre balanced muted", bal["muted"],
              "pass" if mode == "dark" else "fail")
        check(f"{mode} verre crystal muted", cry["muted"], "fail")
        check(f"{mode} verre elevated muted", ele["muted"], "pass")
        check(f"{mode} verre subtle muted",
              entry["stacks"]["verre_subtle_0.76"]["muted"], "pass")
        # faint : jamais AA texte en balanced ; elevated limite en
        # sombre, grand libellé seulement en clair.
        check(f"{mode} verre balanced faint", bal["faint"], "fail")
        check(f"{mode} verre elevated faint grand", ele["faint"],
              "pass", AA_LARGE)
        # focus >= 3 : clair balanced oui, sombre balanced non (2,88),
        # sombre elevated oui. accent.indicator sombre : décoratif.
        check(f"{mode} verre balanced focus", bal["focus"],
              "pass" if mode == "light" else "fail", AA_LARGE)
        check(f"{mode} verre elevated focus", ele["focus"], "pass", AA_LARGE)
        if mode == "dark":
            check("dark verre balanced accent.indicator",
                  bal["accent.indicator"], "fail", AA_LARGE)
            check("dark verre balanced accent.text",
                  bal["accent.text"], "fail")
        else:
            check("light verre balanced accent.text",
                  bal["accent.text"], "fail")  # 4,40 : limite, pas AA

        # Fonds couleur nuances, sans voile (kind=color actuel) puis
        # voilés : le texte normal sur verre balanced doit passer.
        for nuance in NUANCES:
            panel = comp(hx(glass["color"]), glass["balanced"],
                         comp(hx(veil_color), VEIL, hx(nuance)))
            check(f"{mode} nuance {nuance} voilée normal",
                  ratio(hx(texts["normal"]), panel), "pass")
            check(f"{mode} nuance {nuance} voilée muted",
                  ratio(hx(texts["muted"]), panel), "pass")

        # Voiles minimaux AA (informatif, bornes vérifiées).
        t = {"veil": veil_color, "worst": worst, "glass": glass}
        entry["voile_min_aa"] = {
            "direct_normal": min_veil(texts["normal"], t, None),
            "direct_muted": min_veil(texts["muted"], t, None),
            "balanced_normal": min_veil(texts["normal"], t, glass["balanced"]),
            "balanced_muted": min_veil(texts["muted"], t, glass["balanced"]),
            "crystal_muted": min_veil(texts["muted"], t, glass["crystal"]),
        }
        # Le minimum 0,45 couvre normal+muted en sombre balanced, mais
        # pas muted clair (0,584) ni le direct : règles du doc.
        if mode == "dark":
            assert entry["voile_min_aa"]["balanced_muted"] <= VEIL
        else:
            assert entry["voile_min_aa"]["balanced_muted"] > VEIL
        assert entry["voile_min_aa"]["direct_normal"] > VEIL
        assert entry["voile_min_aa"]["crystal_muted"] > VEIL
        report[mode] = entry

    # Blanc sur accent plein (bouton primaire) et moniteur neutre.
    for mode in ("light", "dark"):
        fill = theme[mode]["accent.fill"]
        check(f"{mode} blanc sur accent.fill {fill}",
              ratio(hx("#FFFFFF"), hx(fill)), "pass")
    for bg in MONITOR:
        for c in ("#F8FAFC", "#CBD5E1", "#94A3B8"):
            check(f"moniteur {bg} texte {c}", ratio(hx(c), hx(bg)), "pass")

    failures = []
    for name, value, expected, threshold in checks:
        ok = value >= threshold
        if ok != (expected == "pass"):
            failures.append(
                f"{name}: ratio {value} (seuil {threshold}), "
                f"attendu {'≥' if expected == 'pass' else '<'} seuil")

    if "--json" in sys.argv:
        print(json.dumps({"report": report, "checks": len(checks),
                          "failures": failures}, indent=2, ensure_ascii=False))
    else:
        for mode in ("light", "dark"):
            e = report[mode]
            print(f"== {mode} : pire fond {e['worst_bg']}, "
                  f"voile {e['veil_color']} à {VEIL}")
            for stack, vals in e["stacks"].items():
                print(f"   {stack:38} " +
                      "  ".join(f"{n}={v:.2f}" for n, v in vals.items()))
            print(f"   voile min AA : {e['voile_min_aa']}")
        print(f"\n{len(checks)} contrôles, {len(failures)} écart(s) "
              f"aux verdicts attendus")
        for f in failures:
            print(f"  ÉCART {f}")
        if not failures:
            print("OK — verdicts du doc qa-fond-royal.md confirmés "
                  "(échecs connus inclus, encodés en règles).")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
