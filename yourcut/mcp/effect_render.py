"""Rendu des paramètres fins d'effets Short (P0-4, 2026-12-22).

Traduit les paramètres validés par ``core.operations``
(``resolve_effect_params``) en filtres FFmpeg déterministes :
shake (amplitude/fréquence/decay/seed, overscan proportionnel),
punch_zoom (pic %/decay), velocity_curve (graph U/ease par segments
linéaires de vitesse, inverse quadratique exacte par segment, audio
segmenté atempo), reframe_fill fond flou (graphe split/overlay).

Velocity : le profil de vitesse v(u), u=t/D, est échantillonné en
``_SEGMENTS`` segments ; sur chaque segment la vitesse est linéaire
entre les échantillons, donc le temps source s(t) est quadratique et
son inverse (pour ``setpts``) est exacte par segment. La durée source
consommée est l'intégrale trapézoïdale du profil échantillonné —
c'est elle qui borne l'entrée FFmpeg, jamais une autre formule.
Courbes : linear (a→b), u (quadratique par moitié a/mid/b : rapide,
lent au centre, rapide), ease_in/out/in_out (v = a+(b-a)·ease(u)).
"""
from __future__ import annotations

import math
from typing import Mapping

from yourcut.core.operations import resolve_effect_params

__all__ = [
    "shake_filters", "punch_filters", "velocity_profile",
    "velocity_source_duration", "velocity_setpts",
    "velocity_audio_graph", "reframe_blur_graph",
    "velocity_params", "color_filters", "transform_filters",
    "stabilize_filters", "optics_filters", "LENS_PROFILES",
]

_SEGMENTS = 8


def _even(value: float) -> int:
    return max(2, int(round(value)) // 2 * 2)


def shake_filters(params: Mapping, width: int, height: int) -> list[str]:
    """Overscan proportionnel : marge ≥ amplitude de chaque côté."""
    amp = float(params["amplitude_px"])
    freq = float(params["frequency_hz"])
    decay = float(params["decay"])
    seed = int(params.get("seed", 0))
    over = 1 + 2 * amp / min(width, height) + 0.02
    if over > 1.60:
        raise ValueError(
            f"shake amplitude_px={amp:g} trop grande pour "
            f"{width}x{height} (overscan {over:.2f}× > 1,60×) ; "
            "réduire amplitude_px, refus plutôt que bord révélé")
    # Seed = phases déterministes (angle d'or), jamais de hasard :
    # même seed + mêmes paramètres = même rendu, frame pour frame.
    phase_x = (seed * 2.399963) % (2 * math.pi)
    phase_y = (seed * 1.700000 + 0.9) % (2 * math.pi)
    env = f"exp(-{decay:.4f}*t)" if decay else "1"
    return [
        f"scale={_even(width * over)}:{_even(height * over)}",
        f"crop={width}:{height}"
        f":x='(iw-ow)/2+{amp:.2f}*{env}"
        f"*sin(2*PI*{freq:.3f}*t+{phase_x:.4f})'"
        f":y='(ih-oh)/2+{amp * 0.7:.2f}*{env}"
        f"*cos(2*PI*{freq * 1.31:.3f}*t+{phase_y:.4f})'",
    ]


def punch_filters(params: Mapping, width: int, height: int) -> list[str]:
    peak = float(params["peak_pct"]) / 100.0
    decay = float(params["decay"])
    zoom = f"(1+{peak:.4f}*exp(-{decay:.4f}*t))"
    return [
        f"scale=w='trunc({width}*{zoom}/2)*2'"
        f":h='trunc({height}*{zoom}/2)*2':eval=frame",
        f"crop={width}:{height}", "setsar=1",
    ]


def velocity_params(intensity: float, params: Mapping) -> dict:
    return resolve_effect_params("velocity_curve", intensity, params)


def _speed_at(p: Mapping, u: float) -> float:
    a, b, curve = p["speed_from"], p["speed_to"], p["curve"]
    if curve == "u":
        # Graph U : v(0)=a, v(0,5)=mid (lent au centre), v(1)=b.
        m = p["speed_mid"]
        if u < 0.5:
            return m + (a - m) * (1 - 2 * u) ** 2
        return m + (b - m) * (2 * u - 1) ** 2
    if curve == "ease_in":
        e = u * u
    elif curve == "ease_out":
        e = 1 - (1 - u) ** 2
    elif curve == "ease_in_out":
        e = u * u * (3 - 2 * u)
    else:
        e = u
    return a + (b - a) * e


def velocity_profile(p: Mapping, duration_s: float):
    """Segments [(t0, t1, v0, v1, s0, s1)] sortie→source échantillonnés."""
    segments = []
    s = 0.0
    for i in range(_SEGMENTS):
        u0, u1 = i / _SEGMENTS, (i + 1) / _SEGMENTS
        t0, t1 = duration_s * u0, duration_s * u1
        v0, v1 = _speed_at(p, u0), _speed_at(p, u1)
        s1 = s + (v0 + v1) / 2 * (t1 - t0)
        segments.append((t0, t1, v0, v1, s, s1))
        s = s1
    return segments


def velocity_source_duration(p: Mapping, duration_s: float) -> float:
    return velocity_profile(p, duration_s)[-1][5]


def velocity_setpts(p: Mapping, duration_s: float) -> str:
    """Expression setpts : temps source (s) -> temps sortie /TB.

    Inverse quadratique exacte par segment de vitesse linéaire ;
    ``((PTS-STARTPTS)*TB)`` = secondes source (TB jamais inversé,
    régression « suite de photos » du 2026-12-22).
    """
    segments = velocity_profile(p, duration_s)
    src = "((PTS-STARTPTS)*TB)"
    expr = f"{duration_s:.6f}"
    for t0, t1, v0, v1, s0, s1 in reversed(segments):
        dt = t1 - t0
        if abs(v1 - v0) < 1e-9:
            seg = f"({t0:.6f}+({src}-{s0:.6f})/{v0:.6f})"
        else:
            # s-s0 = v0·τ + (v1-v0)·τ²/(2·dt) ; τ = inverse quadratique.
            seg = (f"({t0:.6f}+{dt:.6f}/({v1 - v0:.6f})"
                   f"*(-{v0:.6f}+sqrt(max(0\\,{v0 * v0:.6f}"
                   f"+2*({v1 - v0:.6f})*({src}-{s0:.6f})"
                   f"/{dt:.6f}))))")
        expr = f"if(lt({src},{s1:.6f}),{seg},{expr})"
    return f"setpts='{expr}/TB'"


def _atempo_chain(tempo: float) -> list[str]:
    chain = []
    while tempo > 2.0:
        chain.append("atempo=2.0")
        tempo /= 2.0
    while tempo < 0.5:
        chain.append("atempo=0.5")
        tempo /= 0.5
    chain.append(f"atempo={tempo:.6f}")
    return chain


def velocity_audio_graph(p: Mapping, duration_s: float,
                         label_in: str, label_out: str,
                         tail: list[str]) -> list[str]:
    """Audio segmenté : asplit→atrim/atempo (vitesse moyenne exacte
    par segment, durée totale conservée)→concat→queue (gain/fades)."""
    segments = velocity_profile(p, duration_s)
    n = len(segments)
    parts = [f"[{label_in}]asplit={n}"
             + "".join(f"[{label_out}s{i}]" for i in range(n))]
    for i, (t0, t1, _v0, _v1, s0, s1) in enumerate(segments):
        tempo = (s1 - s0) / (t1 - t0)
        chain = [f"atrim={s0:.6f}:{s1:.6f}", "asetpts=PTS-STARTPTS",
                 *_atempo_chain(tempo)]
        parts.append(f"[{label_out}s{i}]" + ",".join(chain)
                     + f"[{label_out}o{i}]")
    joined = "".join(f"[{label_out}o{i}]" for i in range(n))
    tail_chain = ",".join(tail) if tail else "anull"
    parts.append(f"{joined}concat=n={n}:v=0:a=1,{tail_chain}[{label_out}]")
    return parts


def color_filters(params: Mapping) -> list[str]:
    """Étalonnage timeline étendu (vague2 agent-09).

    ``params`` résolus par core.operations.resolve_effect_params
    ("color", ...) : brightness/contrast/saturation_amount/gamma
    via ``eq`` (contrast stocké en écart, rendu 1+contrast),
    temperature (+1 chaud : R monte, B descend) et tint
    (+1 magenta : G descend ; -1 vert) via ``colorbalance``
    ombres/médiums/hautes lumières décroissants. Sans paramètre
    fin, resolve rend les défauts legacy intensity : le filtre
    produit est alors identique à l'ancien eq couplé.
    """
    brightness = float(params.get("brightness", 0.0))
    contrast = 1.0 + float(params.get("contrast", 0.0))
    saturation = float(params.get("saturation_amount", 1.0))
    gamma = float(params.get("gamma", 1.0))
    chain = [f"eq=brightness={brightness:.4f}"
             f":contrast={contrast:.4f}"
             f":saturation={saturation:.4f}:gamma={gamma:.4f}"]
    vibrance = float(params.get("vibrance", 0.0))
    if vibrance:
        # Filtre ffmpeg vibrance : saturation sélective (protège
        # les tons déjà saturés), intensity bornée -2..2 par ffmpeg,
        # notre paramètre signé -1..1 passe tel quel.
        chain.append(f"vibrance=intensity={vibrance:.4f}")
    shadows = float(params.get("shadows", 0.0))
    midtones = float(params.get("midtones", 0.0))
    highlights = float(params.get("highlights", 0.0))
    if shadows or midtones or highlights:
        # Courbe de luminance par zone : points d'ancrage 0,25
        # (tons foncés), 0,5 (moyens), 0,75 (clairs) déplacés de
        # 0,2 x paramètre signé, extrémités fixes, borné 0..1.
        def _y(x, v):
            return min(1.0, max(0.0, x + 0.2 * v))
        chain.append(
            "curves=all='0/0 "
            f"0.25/{_y(0.25, shadows):.4f} "
            f"0.5/{_y(0.5, midtones):.4f} "
            f"0.75/{_y(0.75, highlights):.4f} 1/1'")
    # Vague 18 : roues chromatiques lift/gamma/gain par canal
    # (colorbalance rs/gs/bs, rm/gm/bm, rh/gh/bh, -1..1 chacun).
    _w = {k: float(params.get(k, 0.0)) for k in (
        "wheel_shadows_red", "wheel_shadows_green",
        "wheel_shadows_blue", "wheel_midtones_red",
        "wheel_midtones_green", "wheel_midtones_blue",
        "wheel_highlights_red", "wheel_highlights_green",
        "wheel_highlights_blue")}
    if any(_w.values()):
        chain.append(
            "colorbalance="
            f"rs={_w['wheel_shadows_red']:.4f}"
            f":gs={_w['wheel_shadows_green']:.4f}"
            f":bs={_w['wheel_shadows_blue']:.4f}"
            f":rm={_w['wheel_midtones_red']:.4f}"
            f":gm={_w['wheel_midtones_green']:.4f}"
            f":bm={_w['wheel_midtones_blue']:.4f}"
            f":rh={_w['wheel_highlights_red']:.4f}"
            f":gh={_w['wheel_highlights_green']:.4f}"
            f":bh={_w['wheel_highlights_blue']:.4f}")
    # Vague 18 : correction secondaire sélective (selectivecolor,
    # famille en enum fermé validée par le core, CMYK -1..1 ;
    # aucun psfile libre n'est jamais construit).
    _sel = {k: float(params.get(k, 0.0)) for k in (
        "selective_cyan", "selective_magenta", "selective_yellow",
        "selective_black")}
    if any(_sel.values()):
        _range = str(params.get("selective_range", "reds"))
        if _range not in ("reds", "yellows", "greens", "cyans",
                          "blues", "magentas", "whites", "neutrals",
                          "blacks"):
            raise ValueError(f"selective_range refusé : {_range!r}")
        chain.append(
            f"selectivecolor={_range}='{_sel['selective_cyan']:.4f} "
            f"{_sel['selective_magenta']:.4f} "
            f"{_sel['selective_yellow']:.4f} "
            f"{_sel['selective_black']:.4f}'")
    # Vague 19 : sélection par couleur HSL (huesaturation, famille
    # en enum fermé validée par le core ; strength interne fixe 2,
    # teinte divisée d'autant pour garder ±180° à shift ±1),
    # isolation d'une couleur (complément désaturé), plage de
    # luminance (geq à expression construite par le moteur depuis
    # des nombres bornés, jamais d'expression libre).
    _HSL = {"reds": "r", "yellows": "y", "greens": "g",
            "cyans": "c", "blues": "b", "magentas": "m"}
    _hsl = {k: float(params.get(k, 0.0)) for k in (
        "hsl_hue_shift", "hsl_saturation_shift",
        "hsl_intensity_shift")}
    if any(_hsl.values()):
        _range = str(params.get("hsl_range", "reds"))
        if _range not in _HSL:
            raise ValueError(f"hsl_range refusé : {_range!r}")
        chain.append(
            f"huesaturation=colors={_HSL[_range]}"
            f":hue={90.0 * _hsl['hsl_hue_shift']:.4f}"
            f":saturation={_hsl['hsl_saturation_shift']:.4f}"
            f":intensity={_hsl['hsl_intensity_shift']:.4f}"
            ":strength=2")
    _isolate = params.get("isolate_range")
    if _isolate is not None:
        if str(_isolate) not in _HSL:
            raise ValueError(
                f"isolate_range refusé : {_isolate!r}")
        _others = "+".join(v for k, v in _HSL.items()
                            if k != str(_isolate))
        chain.append(
            f"huesaturation=colors={_others}"
            ":saturation=-1:strength=2")
    _luma_shift = float(params.get("luma_shift", 0.0))
    if _luma_shift:
        _lo = float(params.get("luma_min", 0.0))
        _hi = float(params.get("luma_max", 1.0))
        if not 0.0 <= _lo <= _hi <= 1.0:
            raise ValueError(
                f"plage de luminance refusée : {_lo}..{_hi}")
        chain.append(
            "geq=lum='if(between(lum(X,Y),"
            f"{255.0 * _lo:.2f},{255.0 * _hi:.2f}),"
            "clip(lum(X,Y)+"
            f"{255.0 * _luma_shift:.2f},0,255),lum(X,Y))'"
            ":cb='cb(X,Y)':cr='cr(X,Y)'")
    # Vague 20 : correction de peau — masque tons chair
    # heuristique Cb/Cr (cr 138..178, cb 82..132, BT.601) ; dans
    # le masque seul : luma relevée, chroma ramenée vers le neutre
    # peau (cb 108, cr 148), warmth déplace cr/cb. Expression geq
    # construite par le moteur depuis des nombres bornés, jamais
    # d'expression libre. Heuristique couleur, pas détection de
    # visage (limite déclarée).
    _skin = float(params.get("skin_strength", 0.0))
    _warmth = float(params.get("skin_warmth", 0.0))
    if _skin or _warmth:
        if not 0.0 <= _skin <= 1.0 or not -1.0 <= _warmth <= 1.0:
            raise ValueError(
                f"peau refusée : strength={_skin} warmth={_warmth}")
        _s = _skin if _skin else 0.5
        _m = ("between(cr(X,Y),138,178)"
              "*between(cb(X,Y),82,132)")
        chain.append(
            f"geq=lum='if({_m},clip(lum(X,Y)+{8.0 * _s:.2f},0,255)"
            ",lum(X,Y))'"
            f":cb='if({_m},clip(cb(X,Y)"
            f"-{0.25 * _s:.4f}*(cb(X,Y)-108)"
            f"-{8.0 * _warmth * _s:.2f},0,255),cb(X,Y))'"
            f":cr='if({_m},clip(cr(X,Y)"
            f"-{0.35 * _s:.4f}*(cr(X,Y)-148)"
            f"+{12.0 * _warmth * _s:.2f},0,255),cr(X,Y))'")
    # Vague 20 : bruit chromatique (chromanr, seuil borné dérivé
    # de chroma_denoise 0..1 ; luma non touchée par le filtre).
    _denoise = float(params.get("chroma_denoise", 0.0))
    if _denoise:
        if not 0.0 <= _denoise <= 1.0:
            raise ValueError(f"chroma_denoise refusé : {_denoise}")
        chain.append(
            f"chromanr=thres={20.0 + 180.0 * _denoise:.1f}")
    # Vague 22 : bruit temporel (moyenne temporelle tmix 2..5
    # images dérivée de temporal_denoise 0..1 ; hqdn3d temporel
    # mesuré trop faible sur bruit fort, rémanence possible sur
    # mouvement rapide, limite déclarée) et netteté
    # sélective (masque famille Cb/Cr + laplacien 4 voisins geq,
    # expression construite par le moteur depuis des nombres
    # bornés et un enum fermé, jamais d'expression libre).
    _temporal = float(params.get("temporal_denoise", 0.0))
    if _temporal:
        if not 0.0 <= _temporal <= 1.0:
            raise ValueError(
                f"temporal_denoise refusé : {_temporal}")
        _frames = 2 + round(3.0 * _temporal)
        chain.append(f"tmix=frames={_frames}")
    _sharpen = float(params.get("selective_sharpen", 0.0))
    if _sharpen:
        if not 0.0 <= _sharpen <= 1.0:
            raise ValueError(
                f"selective_sharpen refusé : {_sharpen}")
        _masks = {
            "reds": "gt(cr(X,Y),160)",
            "blues": "gt(cb(X,Y),160)",
            "greens": "lt(cb(X,Y),100)*lt(cr(X,Y),110)",
            "yellows": "gt(cr(X,Y),140)*lt(cb(X,Y),100)",
            "cyans": "gt(cb(X,Y),140)*lt(cr(X,Y),110)",
            "magentas": "gt(cb(X,Y),140)*gt(cr(X,Y),140)"}
        _range = str(params.get("sharpen_range", "reds"))
        if _range not in _masks:
            raise ValueError(f"sharpen_range refusé : {_range!r}")
        _k = 1.5 * _sharpen
        chain.append(
            "geq=lum='if(" + _masks[_range] + ",clip(lum(X,Y)+"
            f"{_k:.4f}*(lum(X,Y)-(lum(X-1,Y)+lum(X+1,Y)"
            "+lum(X,Y-1)+lum(X,Y+1))/4),0,255),lum(X,Y))'"
            ":cb='cb(X,Y)':cr='cr(X,Y)'")
    # Vague 23 : tone mapping (filtre ffmpeg tonemap en linéaire
    # float gbrpf32le, algorithme en enum fermé, peak borné dérivé
    # de tone_map_strength 0..1, desat=0 pour ne pas désaturer ;
    # compression des hautes lumières, pas un pipeline HDR
    # complet) et masque colorimétrique (masque famille Cb/Cr geq
    # construit par le moteur depuis un enum fermé, jamais
    # d'expression libre ; white_black = masque blanc/noir,
    # color_gray = sélection en couleur, reste en gris).
    _tm_strength = float(params.get("tone_map_strength", 0.0))
    if _tm_strength:
        if not 0.0 <= _tm_strength <= 1.0:
            raise ValueError(
                f"tone_map_strength refusé : {_tm_strength}")
        _algo = str(params.get("tone_map", "reinhard"))
        if _algo not in ("reinhard", "hable", "mobius"):
            raise ValueError(f"tone_map refusé : {_algo!r}")
        _peak = 1.0 + 9.0 * _tm_strength
        chain.append(
            "format=gbrpf32le,"
            f"tonemap=tonemap={_algo}:desat=0:peak={_peak:.4f},"
            "format=yuv420p")
    _mask_mode = str(params.get("color_mask_mode", "off"))
    if _mask_mode != "off":
        if _mask_mode not in ("white_black", "color_gray"):
            raise ValueError(
                f"color_mask_mode refusé : {_mask_mode!r}")
        _masks = {
            "reds": "gt(cr(X,Y),160)",
            "blues": "gt(cb(X,Y),160)",
            "greens": "lt(cb(X,Y),100)*lt(cr(X,Y),110)",
            "yellows": "gt(cr(X,Y),140)*lt(cb(X,Y),100)",
            "cyans": "gt(cb(X,Y),140)*lt(cr(X,Y),110)",
            "magentas": "gt(cb(X,Y),140)*gt(cr(X,Y),140)"}
        _range = str(params.get("color_mask_range", "reds"))
        if _range not in _masks:
            raise ValueError(
                f"color_mask_range refusé : {_range!r}")
        _m = _masks[_range]
        if _mask_mode == "white_black":
            chain.append(
                f"geq=lum='if({_m},255,0)':cb='128':cr='128'")
        else:
            chain.append(
                f"geq=lum='lum(X,Y)'"
                f":cb='if({_m},cb(X,Y),128)'"
                f":cr='if({_m},cr(X,Y),128)'")
    # Vague 24 : conversion d'espace colorimétrique (filtre
    # ffmpeg colorspace, primaires+matrice, enum fermé), livraison
    # HDR (zscale BT.709 SDR -> BT.2020 PQ ST2084 / HLG ARIB
    # STD-B67 ; rendu timeline 8 bits déclaré, pas un master HDR
    # 10 bits certifié ni métadonnées MaxCLL) et livraison SDR
    # (source déclarée PQ/HLG BT.2020 -> linéaire -> tonemap hable
    # -> BT.709). Enums fermés construits par le moteur, jamais de
    # primaires/transferts libres ; HDR et SDR simultanés refusés.
    _hdr = str(params.get("hdr_delivery", "off"))
    _sdr = str(params.get("sdr_delivery", "off"))
    if _hdr not in ("off", "pq", "hlg"):
        raise ValueError(f"hdr_delivery refusé : {_hdr!r}")
    if _sdr not in ("off", "from_pq", "from_hlg"):
        raise ValueError(f"sdr_delivery refusé : {_sdr!r}")
    if _hdr != "off" and _sdr != "off":
        raise ValueError(
            "hdr_delivery et sdr_delivery simultanés refusés")
    _space = str(params.get("color_space_convert", "off"))
    if _space != "off":
        _spaces = {
            "bt601_to_bt709":
                "colorspace=all=bt709:iall=bt601-6-625",
            "bt709_to_bt2020":
                "colorspace=all=bt2020:iall=bt709",
            "bt2020_to_bt709":
                "colorspace=all=bt709:iall=bt2020"}
        if _space not in _spaces:
            raise ValueError(
                f"color_space_convert refusé : {_space!r}")
        chain.append(_spaces[_space])
    if _hdr != "off":
        _transfer = ("smpte2084" if _hdr == "pq"
                     else "arib-std-b67")
        chain.append(
            "zscale=primariesin=709:transferin=709:matrixin=709"
            ":rangein=limited:primaries=2020"
            f":transfer={_transfer}:matrix=2020_ncl"
            ":range=limited,format=yuv420p")
    if _sdr != "off":
        _transfer_in = ("smpte2084" if _sdr == "from_pq"
                        else "arib-std-b67")
        _peak = "10" if _sdr == "from_pq" else "4"
        chain.append(
            "zscale=primariesin=2020"
            f":transferin={_transfer_in}:matrixin=2020_ncl"
            ":rangein=limited:primaries=709:transfer=linear"
            ":matrix=709:range=limited,format=gbrpf32le,"
            f"tonemap=tonemap=hable:desat=0:peak={_peak},"
            "format=yuv420p")
    # Vague 25 : simulation pellicule (film_look enum fermé,
    # courbes/eq construits par le moteur, simulation déclarée),
    # grain personnalisable (noise, mono = luma seule, color =
    # trois canaux), scintillement (eq brightness sinusoïdal
    # d'amplitude bornée, fréquence fixe moteur) et fuite de
    # lumière (gradient chaud geq borné depuis un bord en enum
    # fermé). Aucune expression libre.
    _look = str(params.get("film_look", "off"))
    if _look != "off":
        _looks = {
            "warm_stock":
                "curves=r='0/0.03 0.5/0.55 1/1':"
                "b='0/0 0.5/0.45 1/0.92',eq=saturation=1.15",
            "cool_stock":
                "curves=b='0/0.03 0.5/0.55 1/1':"
                "r='0/0 0.5/0.45 1/0.92',eq=saturation=0.9",
            "noir_stock":
                "hue=s=0,curves=all='0/0 0.25/0.18 0.75/0.82 1/1'"}
        if _look not in _looks:
            raise ValueError(f"film_look refusé : {_look!r}")
        chain.append(_looks[_look])
    _grain = float(params.get("film_grain_strength", 0.0))
    if _grain:
        if not 0.0 < _grain <= 1.0:
            raise ValueError(
                f"film_grain_strength refusé : {_grain}")
        _gmode = str(params.get("film_grain_mode", "mono"))
        if _gmode not in ("mono", "color"):
            raise ValueError(f"film_grain_mode refusé : {_gmode!r}")
        _alls = int(round(60 * _grain))
        if _gmode == "mono":
            chain.append(f"noise=c0s={_alls}:c0f=t+u")
        else:
            chain.append(f"noise=alls={_alls}:allf=t+u")
    _flicker = float(params.get("film_flicker_strength", 0.0))
    if _flicker:
        if not 0.0 < _flicker <= 1.0:
            raise ValueError(
                f"film_flicker_strength refusé : {_flicker}")
        _amp = 0.12 * _flicker
        chain.append(
            f"eq=brightness='{_amp:.4f}*sin(2*PI*t*8)':eval=frame")
    _leak = float(params.get("light_leak_strength", 0.0))
    if _leak:
        if not 0.0 < _leak <= 1.0:
            raise ValueError(
                f"light_leak_strength refusé : {_leak}")
        _side = str(params.get("light_leak_side", "left"))
        _grad = {"left": "(1-X/W)", "right": "(X/W)",
                 "top": "(1-Y/H)"}.get(_side)
        if _grad is None:
            raise ValueError(f"light_leak_side refusé : {_side!r}")
        _k = int(round(120 * _leak))
        chain.append(
            f"geq=lum='lum(X,Y)+{_k}*{_grad}*{_grad}'"
            f":cb='cb(X,Y)-{int(round(30 * _leak))}*{_grad}'"
            f":cr='cr(X,Y)+{int(round(45 * _leak))}*{_grad}'")
    # Vague 28 : halation (halo chaud autour des hautes
    # lumières : échantillonnage voisin geq en anneau 10/18 px,
    # seuil luma 170, teinte chaude cr+/cb- en yuv444p pour des
    # coordonnées chroma exactes) et bloom cinématographique
    # (halo neutre, seuil 150, luma seule). Expressions
    # construites par le moteur depuis des nombres bornés,
    # jamais d'expression libre ; rayon fixe moteur déclaré.
    def _glow_expr(threshold: int, strength: float) -> str:
        offsets = ((10, 0), (-10, 0), (0, 10), (0, -10),
                   (7, 7), (-7, 7), (7, -7), (-7, -7),
                   (18, 0), (-18, 0), (0, 18), (0, -18))
        samples = "+".join(
            f"max(0,lum(X{dx:+d},Y{dy:+d})-{threshold})"
            for dx, dy in offsets)
        return f"min(90,({samples})*{0.35 * strength:.4f})"
    _halation = float(params.get("halation_strength", 0.0))
    if _halation:
        if not 0.0 < _halation <= 1.0:
            raise ValueError(
                f"halation_strength refusé : {_halation}")
        _glow = _glow_expr(170, _halation)
        chain.append(
            "format=yuv444p,"
            f"geq=lum='clip(lum(X,Y)+{_glow},0,255)'"
            f":cb='clip(cb(X,Y)-0.30*{_glow},0,255)'"
            f":cr='clip(cr(X,Y)+0.55*{_glow},0,255)',"
            "format=yuv420p")
    # Lot A : vignettage dédié color_update (250), filtre
    # vignette FFmpeg angle borné, neutre 0.
    _vig = float(params.get("vignette_strength", 0.0))
    if _vig:
        if not 0.0 < _vig <= 1.0:
            raise ValueError(f"vignette_strength refusé : {_vig}")
        chain.append(f"vignette=angle={1.2 * _vig:.4f}")
    _bloom = float(params.get("bloom_strength", 0.0))
    if _bloom:
        if not 0.0 < _bloom <= 1.0:
            raise ValueError(f"bloom_strength refusé : {_bloom}")
        _glow = _glow_expr(150, _bloom)
        chain.append(
            f"geq=lum='clip(lum(X,Y)+{_glow},0,255)'"
            ":cb='cb(X,Y)':cr='cr(X,Y)'")
    # Vague 29 : glow EffectCraft (halo doux seuil luma 80,
    # distinct du bloom cinématographique seuil 150), distorsion
    # optique (lenscorrection k1 borné ±0,20, centre fixe
    # 0,5/0,5 ; 0,35 mesuré expulsant le sujet du cadre),
    # aberration chromatique (rgbashift symétrique 1..12 px) et
    # pixelisation (échantillonnage geq au centre de bloc
    # 4..24 px en yuv444p, dimensions exactes conservées).
    # Expressions construites par le moteur depuis des nombres
    # bornés, jamais d'expression/chemin libre.
    _eglow = float(params.get("effect_glow_strength", 0.0))
    if _eglow:
        if not 0.0 < _eglow <= 1.0:
            raise ValueError(
                f"effect_glow_strength refusé : {_eglow}")
        _glow = _glow_expr(80, _eglow)
        chain.append(
            f"geq=lum='clip(lum(X,Y)+{_glow},0,255)'"
            ":cb='cb(X,Y)':cr='cr(X,Y)'")
    _dist = float(params.get("distortion_strength", 0.0))
    if _dist:
        if not -1.0 <= _dist <= 1.0:
            raise ValueError(
                f"distortion_strength refusé : {_dist}")
        chain.append(
            "lenscorrection=cx=0.5:cy=0.5:"
            f"k1={-0.20 * _dist:.4f}:k2=0")
    _aber = float(
        params.get("chromatic_aberration_strength", 0.0))
    if _aber:
        if not 0.0 < _aber <= 1.0:
            raise ValueError(
                "chromatic_aberration_strength refusé : "
                f"{_aber}")
        _shift = max(1, int(round(12 * _aber)))
        chain.append(
            f"rgbashift=rh={-_shift}:bh={_shift}:rv=0:bv=0")
    _pix = float(params.get("pixelate_strength", 0.0))
    if _pix:
        if not 0.0 < _pix <= 1.0:
            raise ValueError(
                f"pixelate_strength refusé : {_pix}")
        _block = 4 + int(round(20 * _pix))
        _half = _block // 2
        chain.append(
            "format=yuv444p,"
            f"geq=lum='lum(X-mod(X,{_block})+{_half},"
            f"Y-mod(Y,{_block})+{_half})'"
            f":cb='cb(X-mod(X,{_block})+{_half},"
            f"Y-mod(Y,{_block})+{_half})'"
            f":cr='cr(X-mod(X,{_block})+{_half},"
            f"Y-mod(Y,{_block})+{_half})',"
            "format=yuv420p")
    # Vague 30 : mosaïque (tuiles geq 6..24 px échantillonnées
    # au centre + joints sombres 2 px entre tuiles, distincte
    # de la pixelisation sans joints), flou directionnel
    # (avgblur anisotrope : longueur 2..30 px répartie selon
    # l'angle 0..90 deg), flou radial (moyenne geq de 7
    # échantillons le long du rayon, centre fixe, écart
    # proportionnel à la force), réduction du bruit vidéo
    # (hqdn3d spatial+temporel borné) et bruit numérique
    # (noise RGB temporel seul, distinct du grain pellicule
    # mono t+u). Expressions construites par le moteur depuis
    # des nombres bornés, jamais d'expression/chemin libre.
    _mos = float(params.get("mosaic_strength", 0.0))
    if _mos:
        if not 0.0 < _mos <= 1.0:
            raise ValueError(
                f"mosaic_strength refusé : {_mos}")
        _tile = 6 + int(round(18 * _mos))
        _half = _tile // 2
        _cx = f"X-mod(X,{_tile})+{_half}"
        _cy = f"Y-mod(Y,{_tile})+{_half}"
        _joint = (f"if(lt(mod(X,{_tile}),2)"
                  f"+lt(mod(Y,{_tile}),2),0.30,1)")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='lum({_cx},{_cy})*{_joint}'"
            f":cb='128+(cb({_cx},{_cy})-128)*{_joint}'"
            f":cr='128+(cr({_cx},{_cy})-128)*{_joint}',"
            "format=yuv420p")
    _dir = float(params.get("directional_blur_strength", 0.0))
    if _dir:
        if not 0.0 < _dir <= 1.0:
            raise ValueError(
                f"directional_blur_strength refusé : {_dir}")
        _ang = float(
            params.get("directional_blur_angle_deg", 0.0))
        if not 0.0 <= _ang <= 90.0:
            raise ValueError(
                "directional_blur_angle_deg refusé : "
                f"{_ang}")
        _len = 2.0 + 28.0 * _dir
        _rad = math.radians(_ang)
        _sx = max(1, int(round(_len * math.cos(_rad))))
        _sy = int(round(_len * math.sin(_rad)))
        chain.append(f"avgblur=sizeX={_sx}:sizeY={_sy}")
    _radial = float(params.get("radial_blur_strength", 0.0))
    if _radial:
        if not 0.0 < _radial <= 1.0:
            raise ValueError(
                f"radial_blur_strength refusé : {_radial}")
        def _taps(fn):
            parts = []
            for _k in (0.88, 0.92, 0.96, 1.0, 1.04, 1.08, 1.12):
                _f = 1.0 + (_k - 1.0) * _radial
                parts.append(
                    f"{fn}(W/2+(X-W/2)*{_f:.4f},"
                    f"H/2+(Y-H/2)*{_f:.4f})")
            return "(" + "+".join(parts) + ")/7"
        chain.append(
            "format=yuv444p,"
            f"geq=lum='{_taps('lum')}'"
            f":cb='{_taps('cb')}'"
            f":cr='{_taps('cr')}',"
            "format=yuv420p")
    _vden = float(params.get("video_denoise_strength", 0.0))
    if _vden:
        if not 0.0 < _vden <= 1.0:
            raise ValueError(
                f"video_denoise_strength refusé : {_vden}")
        chain.append(
            f"hqdn3d={60.0 * _vden:.2f}:{45.0 * _vden:.2f}:"
            f"{40.0 * _vden:.2f}:{30.0 * _vden:.2f}")
    _dnoise = float(params.get("digital_noise_strength", 0.0))
    if _dnoise:
        if not 0.0 < _dnoise <= 1.0:
            raise ValueError(
                f"digital_noise_strength refusé : {_dnoise}")
        _alls = max(1, int(round(50 * _dnoise)))
        chain.append(f"noise=alls={_alls}:allf=t")
    # Vague 31 : flou de mouvement (tblend moyenne des images
    # successives, opacité bornée), lens flare (halos geq
    # chauds sur axe diagonal fixe, additifs), glitch
    # (tranches horizontales geq décalées selon la bande et
    # l'image + rgbashift), VHS (rgbashift + noise temporel
    # + lignes de balayage geq) et écho visuel (lagfun,
    # traînée des pixels clairs). Nombres bornés construits
    # par le moteur, jamais d'expression/chemin libre.
    _mblur = float(params.get("motion_blur_strength", 0.0))
    if _mblur:
        if not 0.0 < _mblur <= 1.0:
            raise ValueError(
                f"motion_blur_strength refusé : {_mblur}")
        # tblend chaîné 1..4 fois : traînée proportionnelle
        # à la force (une passe = 1 image de retard).
        _passes = 1 + int(round(3 * _mblur))
        chain.extend(
            ["tblend=all_mode=average:all_opacity="
             f"{0.30 + 0.55 * _mblur:.3f}"] * _passes)
    _flare = float(params.get("lens_flare_strength", 0.0))
    if _flare:
        if not 0.0 < _flare <= 1.0:
            raise ValueError(
                f"lens_flare_strength refusé : {_flare}")
        _amp = 110.0 * _flare
        _discs = []
        for _fx, _fy, _fr, _fa in (
                (0.30, 0.35, 0.16, 1.0), (0.45, 0.45, 0.09, 0.7),
                (0.62, 0.58, 0.22, 0.55), (0.78, 0.70, 0.07, 0.8)):
            _discs.append(
                f"{_fa:.2f}*exp(-((X-W*{_fx:.2f})"
                f"*(X-W*{_fx:.2f})+(Y-H*{_fy:.2f})"
                f"*(Y-H*{_fy:.2f}))/"
                f"((W*{_fr:.2f})*(W*{_fr:.2f})))")
        _glowf = f"{_amp:.1f}*(" + "+".join(_discs) + ")"
        chain.append(
            "format=yuv444p,"
            f"geq=lum='clip(lum(X,Y)+{_glowf},0,255)'"
            f":cb='clip(cb(X,Y)-0.30*({_glowf}),0,255)'"
            f":cr='clip(cr(X,Y)+0.55*({_glowf}),0,255)',"
            "format=yuv420p")
    _glitch = float(params.get("glitch_strength", 0.0))
    if _glitch:
        if not 0.0 < _glitch <= 1.0:
            raise ValueError(
                f"glitch_strength refusé : {_glitch}")
        _shift = int(round(28 * _glitch))
        _dx = (f"if(eq(mod(floor(Y/36)+N,5),0),{_shift},"
               f"if(eq(mod(floor(Y/36)+N,5),2),{-_shift // 2},0))")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='lum(X+{_dx},Y)'"
            f":cb='cb(X+{_dx},Y)':cr='cr(X+{_dx},Y)',"
            "format=yuv420p,"
            f"rgbashift=rh={max(1, int(round(8 * _glitch)))}"
            f":bh={-max(1, int(round(8 * _glitch)))}:rv=0:bv=0")
    _vhs = float(params.get("vhs_strength", 0.0))
    if _vhs:
        if not 0.0 < _vhs <= 1.0:
            raise ValueError(f"vhs_strength refusé : {_vhs}")
        _vshift = max(1, int(round(6 * _vhs)))
        chain.append(
            f"rgbashift=rh={_vshift}:bh={-_vshift}:rv=0:bv=0,"
            f"noise=alls={max(1, int(round(18 * _vhs)))}:allf=t,"
            "format=yuv444p,"
            "geq=lum='lum(X,Y)*"
            f"if(eq(mod(Y,3),0),{1.0 - 0.40 * _vhs:.3f},1)'"
            ":cb='cb(X,Y)':cr='cr(X,Y)',"
            "format=yuv420p")
    _echo = float(params.get("visual_echo_strength", 0.0))
    if _echo:
        if not 0.0 < _echo <= 1.0:
            raise ValueError(
                f"visual_echo_strength refusé : {_echo}")
        chain.append(
            f"lagfun=decay={0.88 + 0.11 * _echo:.3f}")
    # Vague 33 : effets de lumière (rayons geq verticaux
    # chauds tombant du haut, distincts des halos lens flare),
    # particules (poussière geq lente), étincelles (points
    # orangés geq montants), pluie (stries diagonales geq
    # segmentées), neige (flocons blancs geq larges
    # tombants). Motifs déterministes construits par le
    # moteur depuis des nombres bornés, jamais d'expression
    # ou de chemin libre.
    _light = float(params.get("light_effects_strength", 0.0))
    if _light:
        if not 0.0 < _light <= 1.0:
            raise ValueError(
                f"light_effects_strength refusé : {_light}")
        _amp = 120.0 * _light
        _rays = (f"{_amp:.1f}*(0.5+0.5*sin(X*0.055+Y*0.008))"
                 f"*(0.5+0.5*sin(X*0.055+Y*0.008))"
                 f"*max(0,1-Y/H)")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='clip(lum(X,Y)+{_rays},0,255)'"
            f":cb='clip(cb(X,Y)-0.25*({_rays}),0,255)'"
            f":cr='clip(cr(X,Y)+0.35*({_rays}),0,255)',"
            "format=yuv420p")
    _part = float(params.get("particles_strength", 0.0))
    if _part:
        if not 0.0 < _part <= 1.0:
            raise ValueError(
                f"particles_strength refusé : {_part}")
        _amp = 150.0 * _part
        _dot = ("lt(mod(X+37*floor(Y/56)+2*N,72),4)"
                "*lt(mod(Y+23*floor(X/72)+N,56),4)")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='clip(lum(X,Y)+{_amp:.1f}*({_dot}),0,255)'"
            f":cb='cb(X,Y)':cr='cr(X,Y)',"
            "format=yuv420p")
    _spark = float(params.get("sparks_strength", 0.0))
    if _spark:
        if not 0.0 < _spark <= 1.0:
            raise ValueError(
                f"sparks_strength refusé : {_spark}")
        _amp = 210.0 * _spark
        _dot = ("lt(mod(X+29*floor(Y/64),48),3)"
                "*lt(mod(Y+6*N+41*floor(X/48),64),3)")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='clip(lum(X,Y)+{_amp:.1f}*({_dot}),0,255)'"
            f":cb='clip(cb(X,Y)-0.55*{_amp:.1f}*({_dot}),0,255)'"
            f":cr='clip(cr(X,Y)+0.45*{_amp:.1f}*({_dot}),0,255)',"
            "format=yuv420p")
    _rain = float(params.get("rain_strength", 0.0))
    if _rain:
        if not 0.0 < _rain <= 1.0:
            raise ValueError(
                f"rain_strength refusé : {_rain}")
        _amp = 170.0 * _rain
        _streak = ("lt(mod(X+2*Y+9*N,48),3)"
                   "*lt(mod(Y+9*N,72),40)")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='clip(lum(X,Y)+{_amp:.1f}*({_streak}),0,255)'"
            f":cb='clip(cb(X,Y)+0.30*{_amp:.1f}*({_streak}),0,255)'"
            f":cr='clip(cr(X,Y)-0.30*{_amp:.1f}*({_streak}),0,255)',"
            "format=yuv420p")
    _snow = float(params.get("snow_strength", 0.0))
    if _snow:
        if not 0.0 < _snow <= 1.0:
            raise ValueError(
                f"snow_strength refusé : {_snow}")
        _amp = 200.0 * _snow
        _flake = ("lt(mod(X+31*floor(Y/64)+N,64),7)"
                  "*lt(mod(Y-4*N+17*floor(X/64),64),7)")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='clip(lum(X,Y)+{_amp:.1f}*({_flake}),0,255)'"
            f":cb='cb(X,Y)':cr='cr(X,Y)',"
            "format=yuv420p")
    # Vague 34 : fumée (volutes grises geq lentes), feu
    # (flammes geq orangées bas vacillantes), brouillard
    # (voile pâle geq dense en bas), éclairs (bolt geq
    # dentelé clignotant), ondulations (déplacement radial
    # geq), liquide (déplacement geq bi-axial). Motifs
    # déterministes bornés construits par le moteur depuis
    # des nombres bornés, aucune simulation physique
    # prétendue, jamais d'expression ou de chemin libre.
    _smoke = float(params.get("smoke_strength", 0.0))
    if _smoke:
        if not 0.0 < _smoke <= 1.0:
            raise ValueError(
                f"smoke_strength refusé : {_smoke}")
        _amp = 180.0 * _smoke
        _cloud = ("(0.5+0.5*sin(X*0.021+1.7*sin(Y*0.017+N*0.05)))"
                  "*(0.5+0.5*sin(Y*0.013+N*0.07+X*0.004))")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='clip(lum(X,Y)+{_amp:.1f}*({_cloud}),0,255)'"
            f":cb='cb(X,Y)':cr='cr(X,Y)',"
            "format=yuv420p")
    _fire = float(params.get("fire_strength", 0.0))
    if _fire:
        if not 0.0 < _fire <= 1.0:
            raise ValueError(
                f"fire_strength refusé : {_fire}")
        _amp = 230.0 * _fire
        _flame = ("max(0,(Y/H-0.45)/0.55)"
                  "*(0.45+0.55*(0.5+0.5*sin(X*0.09"
                  "+2.2*sin(Y*0.05-N*0.9))))")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='clip(lum(X,Y)+{_amp:.1f}*({_flame}),0,255)'"
            f":cb='clip(cb(X,Y)-0.60*{_amp:.1f}*({_flame}),0,255)'"
            f":cr='clip(cr(X,Y)+0.50*{_amp:.1f}*({_flame}),0,255)',"
            "format=yuv420p")
    _fog = float(params.get("fog_strength", 0.0))
    if _fog:
        if not 0.0 < _fog <= 1.0:
            raise ValueError(
                f"fog_strength refusé : {_fog}")
        _k = 0.75 * _fog
        _veil = f"({_k:.3f}*(0.35+0.65*Y/H))"
        chain.append(
            "format=yuv444p,"
            f"geq=lum='clip(lum(X,Y)+(185-lum(X,Y))*{_veil},0,255)'"
            f":cb='clip(cb(X,Y)+(128-cb(X,Y))*{_veil},0,255)'"
            f":cr='clip(cr(X,Y)+(128-cr(X,Y))*{_veil},0,255)',"
            "format=yuv420p")
    _bolt = float(params.get("lightning_strength", 0.0))
    if _bolt:
        if not 0.0 < _bolt <= 1.0:
            raise ValueError(
                f"lightning_strength refusé : {_bolt}")
        _amp = 235.0 * _bolt
        _arc = ("lt(abs(X-(W/2+46*sin(Y*0.045)"
                "+18*sin(Y*0.13))),3)"
                "*lt(mod(N,15),5)")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='clip(lum(X,Y)+{_amp:.1f}*({_arc}),0,255)'"
            f":cb='clip(cb(X,Y)+0.25*{_amp:.1f}*({_arc}),0,255)'"
            f":cr='clip(cr(X,Y)-0.10*{_amp:.1f}*({_arc}),0,255)',"
            "format=yuv420p")
    _rip = float(params.get("ripples_strength", 0.0))
    if _rip:
        if not 0.0 < _rip <= 1.0:
            raise ValueError(
                f"ripples_strength refusé : {_rip}")
        _a = 14.0 * _rip
        _dist = "sqrt((X-W/2)*(X-W/2)+(Y-H/2)*(Y-H/2))+1"
        _dx = (f"{_a:.1f}*sin(({_dist})*0.07-N*0.21)"
               f"*(X-W/2)/({_dist})")
        _dy = (f"{_a:.1f}*sin(({_dist})*0.07-N*0.21)"
               f"*(Y-H/2)/({_dist})")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='lum(clip(X+({_dx}),0,W-1),"
            f"clip(Y+({_dy}),0,H-1))'"
            f":cb='cb(clip(X+({_dx}),0,W-1),"
            f"clip(Y+({_dy}),0,H-1))'"
            f":cr='cr(clip(X+({_dx}),0,W-1),"
            f"clip(Y+({_dy}),0,H-1))',"
            "format=yuv420p")
    _liq = float(params.get("liquid_strength", 0.0))
    if _liq:
        if not 0.0 < _liq <= 1.0:
            raise ValueError(
                f"liquid_strength refusé : {_liq}")
        _a = 22.0 * _liq
        _dx = (f"{_a:.1f}*sin(Y*0.028+N*0.18)"
               f"+{_a * 0.6:.1f}*sin((X+Y)*0.011-N*0.11)")
        _dy = (f"{_a:.1f}*cos(X*0.024-N*0.15)"
               f"+{_a * 0.6:.1f}*cos((X-Y)*0.013+N*0.09)")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='lum(clip(X+({_dx}),0,W-1),"
            f"clip(Y+({_dy}),0,H-1))'"
            f":cb='cb(clip(X+({_dx}),0,W-1),"
            f"clip(Y+({_dy}),0,H-1))'"
            f":cr='cr(clip(X+({_dx}),0,W-1),"
            f"clip(Y+({_dy}),0,H-1))',"
            "format=yuv420p")
    # Vague 35 : rétro (postérisation geq + palette chaude
    # + grain + vignette), déformation de visage
    # (renflement central geq, aucune détection de visage
    # prétendue), réflexion (miroir geq du haut dans le
    # bas), profondeur (flou geq hors bande centrale,
    # profondeur de champ simulée déclarée), caméra
    # (panoramique/tremblement geq déterministe), mouvement
    # (traînées horizontales geq). Nombres bornés seulement,
    # jamais d'expression ou de chemin libre.
    _retro = float(params.get("retro_strength", 0.0))
    if _retro:
        if not 0.0 < _retro <= 1.0:
            raise ValueError(
                f"retro_strength refusé : {_retro}")
        _steps = max(3.0, 24.0 - 18.0 * _retro)
        _grain = 26.0 * _retro
        _vig = 0.45 * _retro
        _post = (f"(floor(lum(X,Y)/255*{_steps:.1f})"
                 f"/{_steps:.1f}*255)")
        _hash = "sin(X*12.9898+Y*78.233+N*37.719)*43758.5453"
        _noise = f"(({_hash})-floor({_hash})-0.5)"
        _rad = ("(((X-W/2)/W)*((X-W/2)/W)"
                "+((Y-H/2)/H)*((Y-H/2)/H))")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='clip(({_post}+{_grain:.1f}*({_noise}))"
            f"*(1-{_vig:.3f}*4*({_rad})),0,255)'"
            f":cb='clip(cb(X,Y)-{14.0 * _retro:.1f},0,255)'"
            f":cr='clip(cr(X,Y)+{16.0 * _retro:.1f},0,255)',"
            "format=yuv420p")
    _face = float(params.get("face_warp_strength", 0.0))
    if _face:
        if not 0.0 < _face <= 1.0:
            raise ValueError(
                f"face_warp_strength refusé : {_face}")
        _k = 0.38 * _face
        _r2 = ("((X-W/2)*(X-W/2)+(Y-H/2)*(Y-H/2))"
               "/(0.045*W*W+1)")
        _g = f"exp(-({_r2}))"
        _dx = f"{_k:.3f}*(X-W/2)*({_g})"
        _dy = f"{_k:.3f}*(Y-H/2)*({_g})"
        chain.append(
            "format=yuv444p,"
            f"geq=lum='lum(clip(X-({_dx}),0,W-1),"
            f"clip(Y-({_dy}),0,H-1))'"
            f":cb='cb(clip(X-({_dx}),0,W-1),"
            f"clip(Y-({_dy}),0,H-1))'"
            f":cr='cr(clip(X-({_dx}),0,W-1),"
            f"clip(Y-({_dy}),0,H-1))',"
            "format=yuv420p")
    _mir = float(params.get(
        "mirror_reflection_strength", 0.0))
    if _mir:
        if not 0.0 < _mir <= 1.0:
            raise ValueError(
                "mirror_reflection_strength refusé : "
                f"{_mir}")
        _k = f"({_mir:.3f}*max(0,(Y/H-0.5)*2))"
        chain.append(
            "format=yuv444p,"
            f"geq=lum='clip(lum(X,Y)*(1-{_k})"
            f"+lum(X,H-1-Y)*{_k},0,255)'"
            f":cb='clip(cb(X,Y)*(1-{_k})"
            f"+cb(X,H-1-Y)*{_k},0,255)'"
            f":cr='clip(cr(X,Y)*(1-{_k})"
            f"+cr(X,H-1-Y)*{_k},0,255)',"
            "format=yuv420p")
    _dep = float(params.get("depth_strength", 0.0))
    if _dep:
        if not 0.0 < _dep <= 1.0:
            raise ValueError(
                f"depth_strength refusé : {_dep}")
        _a = 30.0 * _dep
        _d = f"({_a:.1f}*abs(Y/H-0.5)*2)"
        chain.append(
            "format=yuv444p,"
            f"geq=lum='clip((lum(X,Y)"
            f"+lum(clip(X-{_d}/2,0,W-1),Y)"
            f"+lum(clip(X+{_d}/2,0,W-1),Y)"
            f"+lum(clip(X-{_d},0,W-1),Y)"
            f"+lum(clip(X+{_d},0,W-1),Y)"
            f"+lum(X,clip(Y-{_d}/2,0,H-1))"
            f"+lum(X,clip(Y+{_d}/2,0,H-1))"
            f"+lum(X,clip(Y-{_d},0,H-1))"
            f"+lum(X,clip(Y+{_d},0,H-1)))/9,0,255)'"
            ":cb='cb(X,Y)':cr='cr(X,Y)',"
            "format=yuv420p")
    _cam = float(params.get("camera_strength", 0.0))
    if _cam:
        if not 0.0 < _cam <= 1.0:
            raise ValueError(
                f"camera_strength refusé : {_cam}")
        _a = 26.0 * _cam
        _dx = (f"{_a:.1f}*sin(N*0.11)"
               f"+{_a * 0.35:.1f}*sin(N*0.83)")
        _dy = (f"{_a * 0.6:.1f}*cos(N*0.09)"
               f"+{_a * 0.25:.1f}*cos(N*1.07)")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='lum(clip(X+({_dx}),0,W-1),"
            f"clip(Y+({_dy}),0,H-1))'"
            f":cb='cb(clip(X+({_dx}),0,W-1),"
            f"clip(Y+({_dy}),0,H-1))'"
            f":cr='cr(clip(X+({_dx}),0,W-1),"
            f"clip(Y+({_dy}),0,H-1))',"
            "format=yuv420p")
    _mov = float(params.get("motion_effect_strength", 0.0))
    if _mov:
        if not 0.0 < _mov <= 1.0:
            raise ValueError(
                "motion_effect_strength refusé : "
                f"{_mov}")
        _d = 8.0 * _mov
        chain.append(
            "format=yuv444p,"
            "geq=lum='clip((lum(X,Y)"
            f"+lum(clip(X-{_d:.1f},0,W-1),Y)"
            f"+lum(clip(X-{2 * _d:.1f},0,W-1),Y)"
            f"+lum(clip(X-{3 * _d:.1f},0,W-1),Y)"
            f"+lum(clip(X-{4 * _d:.1f},0,W-1),Y))/5,0,255)'"
            ":cb='cb(X,Y)':cr='cr(X,Y)',"
            "format=yuv420p")
    # Vague 36 : masques circulaire/elliptique de visibilité
    # centrés (extérieur noir, bord franc geq, aucun feather
    # prétendu). Cercle : rayon = valeur x min(W,H)/2.
    _mc = float(params.get("mask_circle_radius", 0.0))
    if _mc:
        if not 0.0 < _mc <= 1.0:
            raise ValueError(f"mask_circle_radius refusé : {_mc}")
        _r = _mc / 2.0
        # geq : lte() requis, l'opérateur <= est refusé (234).
        _inside = (f"lte((X-W/2)*(X-W/2)+(Y-H/2)*(Y-H/2),"
                   f"({_r:.4f}*if(lt(W,H),W,H))"
                   f"*({_r:.4f}*if(lt(W,H),W,H)))")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='if({_inside},lum(X,Y),16)'"
            f":cb='if({_inside},128+(cb(X,Y)-128),128)'"
            f":cr='if({_inside},128+(cr(X,Y)-128),128)',"
            "format=yuv420p")
    _erx = float(params.get("mask_ellipse_rx", 0.0))
    _ery = float(params.get("mask_ellipse_ry", 0.0))
    if _erx or _ery:
        if not (0.0 < _erx <= 1.0 and 0.0 < _ery <= 1.0):
            raise ValueError(
                f"mask_ellipse refusé : rx={_erx} ry={_ery}")
        _inside = (f"lte(((X-W/2)/({_erx / 2:.4f}*W))"
                   f"*((X-W/2)/({_erx / 2:.4f}*W))"
                   f"+((Y-H/2)/({_ery / 2:.4f}*H))"
                   f"*((Y-H/2)/({_ery / 2:.4f}*H)),1)")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='if({_inside},lum(X,Y),16)'"
            f":cb='if({_inside},128+(cb(X,Y)-128),128)'"
            f":cr='if({_inside},128+(cr(X,Y)-128),128)',"
            "format=yuv420p")
    # Vague 37 : masques polygonal/Bézier approché/animé/
    # multiples/feather/inversion, extérieur noir geq déclaré.
    def _mask_chain(inside: str) -> str:
        return ("format=yuv444p,"
                f"geq=lum='if({inside},lum(X,Y),16)'"
                f":cb='if({inside},128+(cb(X,Y)-128),128)'"
                f":cr='if({inside},128+(cr(X,Y)-128),128)',"
                "format=yuv420p")
    _mpr = float(params.get("mask_polygon_radius", 0.0))
    _mps = float(params.get("mask_polygon_sides", 0.0))
    if _mpr or _mps:
        if not (0.0 < _mpr <= 1.0 and 0.0 <= _mps <= 1.0):
            raise ValueError(
                f"mask_polygon refusé : r={_mpr} sides={_mps}")
        _n = 3 + round(9 * _mps)
        _r = _mpr / 2.0
        import math as _math
        _apo = _r * _math.cos(_math.pi / _n)
        _sec = 2 * _math.pi / _n
        _inside = (
            f"lte(sqrt((X-W/2)*(X-W/2)+(Y-H/2)*(Y-H/2))*"
            f"cos(mod(atan2(Y-H/2,X-W/2),{_sec:.6f})"
            f"-{_sec / 2:.6f}),{_apo:.4f}*if(lt(W,H),W,H))")
        chain.append(_mask_chain(_inside))
    _mbz = float(params.get("mask_bezier_strength", 0.0))
    if _mbz:
        if not 0.0 < _mbz <= 1.0:
            raise ValueError(
                f"mask_bezier_strength refusé : {_mbz}")
        _r = 0.45 * _mbz
        _inside = (
            f"lte(sqrt((X-W/2)*(X-W/2)+(Y-H/2)*(Y-H/2)),"
            f"{_r:.4f}*if(lt(W,H),W,H)*"
            f"(0.78+0.22*sin(3*atan2(Y-H/2,X-W/2))))")
        chain.append(_mask_chain(_inside))
    _man = float(params.get("mask_animated_strength", 0.0))
    if _man:
        if not 0.0 < _man <= 1.0:
            raise ValueError(
                f"mask_animated_strength refusé : {_man}")
        _inside = (
            f"lte((X-W/2)*(X-W/2)+(Y-H/2)*(Y-H/2),"
            f"pow((0.20+0.25*{_man:.4f}*"
            f"(0.5+0.5*sin(T*3.14159)))*if(lt(W,H),W,H),2))")
        chain.append(_mask_chain(_inside))
    _mmu = float(params.get("mask_multi_radius", 0.0))
    if _mmu:
        if not 0.0 < _mmu <= 1.0:
            raise ValueError(
                f"mask_multi_radius refusé : {_mmu}")
        _r = _mmu / 2.0
        _rr = f"({_r:.4f}*if(lt(W,H),W,H))*({_r:.4f}*if(lt(W,H),W,H))"
        _inside = (
            f"if(lte((X-W/4)*(X-W/4)+(Y-H/2)*(Y-H/2),{_rr}),1,"
            f"lte((X-3*W/4)*(X-3*W/4)+(Y-H/2)*(Y-H/2),{_rr}))")
        chain.append(_mask_chain(_inside))
    _mfe = float(params.get("mask_feather_strength", 0.0))
    if _mfe:
        if not 0.0 < _mfe <= 1.0:
            raise ValueError(
                f"mask_feather_strength refusé : {_mfe}")
        _a = (f"clip((0.42*if(lt(W,H),W,H)"
              f"-sqrt((X-W/2)*(X-W/2)+(Y-H/2)*(Y-H/2)))"
              f"/({0.30 * _mfe:.4f}*if(lt(W,H),W,H)+1)+0.5,0,1)")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='16+({_a})*(lum(X,Y)-16)'"
            f":cb='128+({_a})*(cb(X,Y)-128)'"
            f":cr='128+({_a})*(cr(X,Y)-128)',"
            "format=yuv420p")
    _minv = float(params.get("mask_invert_strength", 0.0))
    if _minv:
        if not 0.0 < _minv <= 1.0:
            raise ValueError(
                f"mask_invert_strength refusé : {_minv}")
        _inside = ("lte((X-W/2)*(X-W/2)+(Y-H/2)*(Y-H/2),"
                   "pow(0.30*if(lt(W,H),W,H),2))")
        _a = f"if({_inside},{1 - _minv:.4f},1)"
        chain.append(
            "format=yuv444p,"
            f"geq=lum='16+({_a})*(lum(X,Y)-16)'"
            f":cb='128+({_a})*(cb(X,Y)-128)'"
            f":cr='128+({_a})*(cr(X,Y)-128)',"
            "format=yuv420p")
    # Vague 38 : pack pro, main levée, suivi, roto, luma, alpha.
    _pack = float(params.get("effect_pack_strength", 0.0))
    if _pack:
        if not 0.0 < _pack <= 1.0:
            raise ValueError(f"effect_pack_strength refusé : {_pack}")
        chain.append(
            f"eq=contrast={1 + 0.25 * _pack:.4f}:"
            f"saturation={1 + 0.3 * _pack:.4f}:"
            f"brightness={0.04 * _pack:.4f},"
            f"vignette=angle={0.9 * _pack:.4f},"
            f"colorbalance=rs={0.25 * _pack:.4f}:"
            f"bs={-0.25 * _pack:.4f}")
    _fh = float(params.get("mask_freehand_strength", 0.0))
    if _fh:
        if not 0.0 < _fh <= 1.0:
            raise ValueError(f"mask_freehand_strength refusé : {_fh}")
        _r = 0.42 * _fh
        _inside = (
            f"lte(sqrt((X-W/2)*(X-W/2)+(Y-H/2)*(Y-H/2)),"
            f"{_r:.4f}*if(lt(W,H),W,H)*"
            f"(0.72+0.18*sin(5*atan2(Y-H/2,X-W/2)+1.3)"
            f"+0.10*sin(9*atan2(Y-H/2,X-W/2))))")
        chain.append(_mask_chain(_inside))
    _trk = float(params.get("mask_track_strength", 0.0))
    if _trk:
        if not 0.0 < _trk <= 1.0:
            raise ValueError(f"mask_track_strength refusé : {_trk}")
        _cx = f"W*(0.30+0.40*{_trk:.4f}*mod(T,2)/2)"
        _inside = (
            f"lte((X-({_cx}))*(X-({_cx}))+(Y-H/2)*(Y-H/2),"
            f"pow(0.28*if(lt(W,H),W,H),2))")
        chain.append(_mask_chain(_inside))
    # Lot 12 (479) : correction suivie — power-window circulaire,
    # centre interpolé linéairement (T en secondes, borné début/fin),
    # intérieur éclairci + saturation relevée, extérieur intact.
    _tcs = float(params.get("track_correction_strength", 0.0))
    if _tcs:
        if not 0.0 < _tcs <= 1.0:
            raise ValueError(
                f"track_correction_strength refusé : {_tcs}")
        _r = float(params.get("track_correction_radius", 0.25))
        _x0 = float(params.get("track_correction_x_start", 0.5))
        _y0 = float(params.get("track_correction_y_start", 0.5))
        _x1 = float(params.get("track_correction_x_end", 0.5))
        _y1 = float(params.get("track_correction_y_end", 0.5))
        _t0 = float(params.get(
            "track_correction_start_ms", 0)) / 1000.0
        _t1 = float(params.get(
            "track_correction_end_ms", 1000)) / 1000.0
        if not (0.01 <= _r <= 1.0 and _t1 > _t0 >= 0
                and all(0.0 <= v <= 1.0
                        for v in (_x0, _y0, _x1, _y1))):
            raise ValueError("track_correction bornes refusées")
        _u = f"clip((T-{_t0:.3f})/{_t1 - _t0:.3f},0,1)"
        _cx = f"W*({_x0:.4f}+({_x1 - _x0:.4f})*({_u}))"
        _cy = f"H*({_y0:.4f}+({_y1 - _y0:.4f})*({_u}))"
        _inside = (f"lte((X-({_cx}))*(X-({_cx}))"
                   f"+(Y-({_cy}))*(Y-({_cy})),"
                   f"pow({_r:.4f}*if(lt(W,H),W,H),2))")
        _boost = 90.0 * _tcs
        _sat = 1.0 + 0.8 * _tcs
        chain.append(
            "format=yuv444p,"
            f"geq=lum='if({_inside},clip(lum(X,Y)+{_boost:.1f},0,255),lum(X,Y))'"
            f":cb='if({_inside},clip(128+(cb(X,Y)-128)*{_sat:.3f},0,255),cb(X,Y))'"
            f":cr='if({_inside},clip(128+(cr(X,Y)-128)*{_sat:.3f},0,255),cr(X,Y))',"
            "format=yuv420p")
    _roto = float(params.get("mask_roto_strength", 0.0))
    if _roto:
        if not 0.0 < _roto <= 1.0:
            raise ValueError(f"mask_roto_strength refusé : {_roto}")
        _inside = (
            f"lte((X-W/2)*(X-W/2)+(Y-H/2)*(Y-H/2),"
            f"pow({_roto:.4f}*(0.16+0.16*floor(mod(T,2)))"
            f"*if(lt(W,H),W,H),2))")
        chain.append(_mask_chain(_inside))
    _luma = float(params.get("luma_key_strength", 0.0))
    if _luma:
        if not 0.0 < _luma <= 1.0:
            raise ValueError(f"luma_key_strength refusé : {_luma}")
        _thr = 16 + 200 * _luma
        chain.append(
            "format=yuv444p,"
            f"geq=lum='if(lt(lum(X,Y),{_thr:.1f}),16,lum(X,Y))'"
            f":cb='if(lt(lum(X,Y),{_thr:.1f}),128,cb(X,Y))'"
            f":cr='if(lt(lum(X,Y),{_thr:.1f}),128,cr(X,Y))',"
            "format=yuv420p")
    _alpha = float(params.get("alpha_channel_strength", 0.0))
    if _alpha:
        if not 0.0 < _alpha <= 1.0:
            raise ValueError(f"alpha_channel_strength refusé : {_alpha}")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='lum(X,Y)*(1-{_alpha:.4f})+235*{_alpha:.4f}'"
            f":cb='128+(cb(X,Y)-128)*(1-{_alpha:.4f})'"
            f":cr='128+(cr(X,Y)-128)*(1-{_alpha:.4f})',"
            "format=yuv420p")
    # Vague 39 : compositing/précomp/imbriqué/calques/fusion/
    # animation d'images — motifs geq déterministes déclarés,
    # aucun vrai graphe de calques ni multi-pistes prétendu.
    def _v39(name):
        v = float(params.get(name, 0.0))
        if v and not 0.0 < v <= 1.0:
            raise ValueError(f"{name} refusé : {v}")
        return v
    def _geq39(a):
        return ("format=yuv444p,"
                f"geq=lum='16+({a})*(lum(X,Y)-16)'"
                f":cb='128+({a})*(cb(X,Y)-128)'"
                f":cr='128+({a})*(cr(X,Y)-128)',"
                "format=yuv420p")
    _v = _v39("composite_multilayer_strength")
    if _v:
        # 3 bandes horizontales = 3 calques empilés déclarés.
        _a = (f"if(lt(Y,H/3),{1 - 0.7 * _v:.4f},"
              f"if(lt(Y,2*H/3),1,{1 - 0.45 * _v:.4f}))")
        chain.append(_geq39(_a))
    _v = _v39("precompose_strength")
    if _v:
        _in = "between(X,W*0.25,W*0.75)*between(Y,H*0.25,H*0.75)"
        chain.append(_geq39(f"if({_in},1,{1 - _v:.4f})"))
    _v = _v39("nested_composition_strength")
    if _v:
        _in1 = "between(X,W*0.15,W*0.85)*between(Y,H*0.15,H*0.85)"
        _in2 = "between(X,W*0.35,W*0.65)*between(Y,H*0.35,H*0.65)"
        _a = f"if({_in2},1,if({_in1},{1 - 0.75 * _v:.4f},{1 - _v:.4f}))"
        chain.append(_geq39(_a))
    _v = _v39("layer_composite_strength")
    if _v:
        _a = (f"if(lt(X,W/3),{1 - 0.7 * _v:.4f},"
              f"if(lt(X,2*W/3),1,{1 - 0.45 * _v:.4f}))")
        chain.append(_geq39(_a))
    _v = _v39("video_merge_strength")
    if _v:
        # Moitié droite inversée = seconde vidéo fusionnée déclarée.
        chain.append(
            "format=yuv444p,"
            f"geq=lum='if(lt(X,W/2),lum(X,Y),"
            f"lum(X,Y)*(1-{_v:.4f})+(251-lum(X,Y))*{_v:.4f})'"
            ":cb='cb(X,Y)':cr='cr(X,Y)',"
            "format=yuv420p")
    _v = _v39("image_animation_strength")
    if _v:
        _cx = f"W*(0.25+0.5*{_v:.4f}*mod(T,2)/2)"
        _in = (f"lte((X-({_cx}))*(X-({_cx}))+(Y-H/2)*(Y-H/2),"
               "pow(0.26*if(lt(W,H),W,H),2))")
        chain.append(_geq39(f"if({_in},1,{1 - _v:.4f})"))
    temp = float(params.get("temperature", 0.0))
    tint = float(params.get("tint", 0.0))
    if temp or tint:
        chain.append(
            "colorbalance="
            f"rs={0.30 * temp:.4f}:gs={-0.30 * tint:.4f}"
            f":bs={-0.30 * temp:.4f}"
            f":rm={0.20 * temp:.4f}:gm={-0.20 * tint:.4f}"
            f":bm={-0.20 * temp:.4f}"
            f":rh={0.12 * temp:.4f}:gh={-0.12 * tint:.4f}"
            f":bh={-0.12 * temp:.4f}")
    # Lot wave32 (450) : graphe de nœuds de grading, ordre
    # topologique validé par le core ; entrées multiples =
    # fusion par moyenne déclarée (le nœud s'applique une fois,
    # après ses entrées, dans l'ordre du DAG).
    nodes_spec = params.get("color_nodes")
    if nodes_spec:
        from yourcut.core.wave32 import parse_color_nodes
        for node in parse_color_nodes(str(nodes_spec)):
            kind, value = node["kind"], float(node["value"])
            if kind == "brightness":
                chain.append(f"eq=brightness={value:.4f}")
            elif kind == "contrast":
                chain.append(f"eq=contrast={1.0 + value:.4f}")
            elif kind == "saturation":
                chain.append(f"eq=saturation={value:.4f}")
            elif kind == "gamma":
                chain.append(f"eq=gamma={value:.4f}")
            elif kind == "vibrance":
                chain.append(f"vibrance=intensity={value:.4f}")
            elif kind in ("temperature", "tint"):
                t = value if kind == "temperature" else 0.0
                g = value if kind == "tint" else 0.0
                chain.append(
                    "colorbalance="
                    f"rs={0.30 * t:.4f}:gs={-0.30 * g:.4f}"
                    f":bs={-0.30 * t:.4f}:rm={0.20 * t:.4f}"
                    f":gm={-0.20 * g:.4f}:bm={-0.20 * t:.4f}")
    # Lot wave32 (462) : espace personnalisé -> matrice RP177
    # vers sRGB (colorchannelmixer borné -2..2) + gamma déclaré.
    custom = params.get("custom_space")
    if custom:
        from yourcut.core.wave32 import (
            custom_space_to_srgb_matrix, parse_custom_space)
        matrix = custom_space_to_srgb_matrix(str(custom))
        coeffs = []
        for row in matrix:
            for coeff in row:
                if not -2.0 <= coeff <= 2.0:
                    raise ValueError(
                        "custom_space : coefficient matrice hors "
                        "[-2, 2], rendu refusé")
                coeffs.append(f"{coeff:.4f}")
        chain.append(
            "colorchannelmixer=" + ":".join(coeffs))
        gamma = float(parse_custom_space(str(custom))["gamma"])
        if abs(gamma - 2.2) > 1e-9:
            chain.append(f"eq=gamma={2.2 / gamma:.4f}")
    # Lot wave32 (460) : pipeline ACES approché — courbe
    # filmique ACES (Narkowicz) par canal en geq RGB, mélangée
    # par aces_strength ; aces_cg ajoute la matrice AP1->sRGB
    # approchée avant la courbe. Pas un OCIO certifié, déclaré.
    aces = str(params.get("aces_pipeline", "off"))
    if aces != "off":
        if aces not in ("aces_filmic", "aces_cg"):
            raise ValueError(f"aces_pipeline refusé : {aces!r}")
        strength = float(params.get("aces_strength", 1.0))
        if not 0.0 <= strength <= 1.0:
            raise ValueError("aces_strength hors [0, 1]")
        if strength > 0:
            if aces == "aces_cg":
                chain.append(
                    "colorchannelmixer="
                    "1.6410:-0.3248:-0.2364:"
                    "-0.6636:1.6158:0.0168:"
                    "0.0117:-0.0083:0.9966")
            def _aces_expr(channel: str) -> str:
                x = f"({channel}(X,Y)/255)"
                filmic = (f"clip({x}*(2.51*{x}+0.03)/"
                          f"({x}*(2.43*{x}+0.59)+0.14),0,1)")
                return (f"clip(255*({channel}(X,Y)/255*"
                        f"{1.0 - strength:.4f}+{filmic}*"
                        f"{strength:.4f}),0,255)")
            chain.append(
                "format=gbrp,geq="
                f"r='{_aces_expr('r')}':g='{_aces_expr('g')}'"
                f":b='{_aces_expr('b')}',format=yuv420p")
    # Lot Caméra 680-690 (2026-12-27) : simulations caméra
    # déclarées, expressions construites par le moteur depuis des
    # nombres bornés, jamais d'expression libre.
    _pan = float(params.get("camera_pan_strength", 0.0))
    _tilt = float(params.get("camera_tilt_strength", 0.0))
    if not (-1.0 <= _pan <= 1.0 and -1.0 <= _tilt <= 1.0):
        raise ValueError(
            f"camera_pan/tilt refusés : {_pan} {_tilt}")
    if _pan or _tilt:
        # 680/681 : fenêtre glissante geq, déplacement linéaire
        # 0,15 x dimension par seconde, plafonné à 0,3 x dimension
        # (min(T,2)), échantillonnage clampé aux bords.
        _sx = f"clip(X+{_pan * 0.15:.4f}*W*min(T,2),0,W-1)"
        _sy = f"clip(Y+{_tilt * 0.15:.4f}*H*min(T,2),0,H-1)"
        chain.append(
            f"geq=lum='lum({_sx},{_sy})'"
            f":cb='cb({_sx},{_sy})':cr='cr({_sx},{_sy})'")
    _dolly = float(params.get("dolly_zoom_strength", 0.0))
    if not 0.0 <= _dolly <= 1.0:
        raise ValueError(f"dolly_zoom_strength refusé : {_dolly}")
    if _dolly:
        # 682 : approximation 2D déclarée du dolly zoom — centre
        # fixe, facteur d'échantillonnage croissant avec le rayon
        # et le temps (périphérie zoomée), aucune profondeur ni
        # segmentation prétendues.
        _k = f"{0.9 * _dolly:.4f}*min(T,1)"
        _r2 = "((X-W/2)*(X-W/2)+(Y-H/2)*(Y-H/2))/((W/2)*(W/2))"
        _sx = f"clip(W/2+(X-W/2)*(1+{_k}*{_r2}),0,W-1)"
        _sy = f"clip(H/2+(Y-H/2)*(1+{_k}*{_r2}),0,H-1)"
        chain.append(
            f"geq=lum='lum({_sx},{_sy})'"
            f":cb='cb({_sx},{_sy})':cr='cr({_sx},{_sy})'")
    _hyper = float(params.get("hyperlapse_strength", 0.0))
    if not 0.0 <= _hyper <= 1.0:
        raise ValueError(f"hyperlapse_strength refusé : {_hyper}")
    if _hyper:
        # 685 : hyperlapse = saut de frames (pas 2..8 selon la
        # force) + compression temporelle proportionnelle ; la
        # durée rendue raccourcit, distinct du ralenti/timelapse
        # par vitesse de clip (683/684). Stabilisation avancée
        # séparée : effect_add stabilize_advanced (686).
        _step = 2 + round(6 * _hyper)
        chain.append(f"framestep={_step},setpts=PTS/{_step}")
    _deblur = float(params.get("motion_deblur_strength", 0.0))
    if not 0.0 <= _deblur <= 1.0:
        raise ValueError(
            f"motion_deblur_strength refusé : {_deblur}")
    if _deblur:
        # 687 : correction du flou de mouvement approchée par
        # unsharp anisotrope horizontal, déclarée — pas une
        # déconvolution ni le camera_shake_deblur EffectCraft.
        chain.append(
            f"unsharp=13:3:{2.5 * _deblur:.4f}:13:3:0")
    _lens = float(params.get("lens_simulation_strength", 0.0))
    if not 0.0 <= _lens <= 1.0:
        raise ValueError(
            f"lens_simulation_strength refusé : {_lens}")
    if _lens:
        # 690 : simulation objectif composée par profil fermé —
        # distorsion lenscorrection + vignette optique +
        # aberration rgbashift, dosées par la force. Profils
        # originaux déclarés, aucun objectif réel émulé.
        _profile = str(params.get(
            "camera_lens_profile", "standard_50"))
        _profiles = {
            "wide_24": (-0.25, 0.06, 0.55, 3),
            "standard_50": (-0.06, 0.01, 0.35, 1),
            "tele_135": (0.08, 0.0, 0.45, 1),
            "anamorphic": (-0.12, 0.03, 0.65, 4)}
        if _profile not in _profiles:
            raise ValueError(
                f"camera_lens_profile refusé : {_profile!r}")
        _k1, _k2, _vig, _shift = _profiles[_profile]
        chain.append(
            "lenscorrection=cx=0.5:cy=0.5"
            f":k1={_k1 * _lens:.4f}:k2={_k2 * _lens:.4f}")
        chain.append(
            f"vignette=angle={_vig * _lens:.4f}")
        _px = max(1, round(_shift * _lens))
        chain.append(f"rgbashift=rh={_px}:bh=-{_px}")
    return chain


def reframe_blur_graph(params: Mapping, width: int, height: int,
                       label_in: str, label_out: str,
                       src_width: int | None = None,
                       src_height: int | None = None) -> list[str]:
    """Fond flou plein cadre + sujet fit centré, jamais zoomé/coupé.

    ``bg_style="cover"`` (défaut historique) : fond = source zoomée
    plein cadre, crop au focal, flou. ``bg_style="mirror"``
    (vague2 agent-09, repris de yourcut.reframe) : les bandes
    haut/bas sont le reflet vertical de l'avant-plan, raccord
    continu aux coutures — exige les dimensions source et un
    avant-plan pleine largeur avec bandes ; sinon repli cover
    (géométrie où le miroir vertical n'a pas de bande à remplir).
    Dans les deux cas le fond est réduit au quart avant ``gblur``
    puis ré-agrandi : flou doux et rapide (le plein cadre 1080x1920
    d'avant coûtait cher pour le même rendu).
    """
    sigma = float(params.get("blur_sigma", 24.0))
    focal_x = float(params.get("focal_x", 0.5))
    focal_y = float(params.get("focal_y", 0.5))
    qw, qh = max(16, _even(width / 4)), max(16, _even(height / 4))
    sigma_q = max(2.0, sigma / 4)
    blur_tail = (f"scale={qw}:{qh}:flags=bilinear,"
                 f"gblur=sigma={sigma_q:.2f},"
                 f"scale={width}:{height}:flags=lanczos,"
                 f"eq=brightness=-0.08[{label_out}blur]")
    fg = (f"[{label_out}fg]scale={width}:{height}"
          f":force_original_aspect_ratio=decrease[{label_out}fit]")
    overlay = (f"[{label_out}blur][{label_out}fit]"
               f"overlay=(W-w)/2:(H-h)/2[{label_out}]")
    if params.get("bg_style") == "mirror" and src_width \
            and src_height:
        scale = min(width / src_width, height / src_height)
        fg_w = min(_even(src_width * scale), width)
        fg_h = min(_even(src_height * scale), height)
        # Bandes paires obligatoires (vstack yuv420), même règle
        # que yourcut.reframe.plan_reframe.
        if (height - fg_h) % 4 and fg_h + 2 <= height:
            fg_h += 2
        band_top = (height - fg_h) // 2
        band_bot = height - band_top - fg_h
        if fg_w >= width - 2 and band_top > 0 and band_bot > 0:
            return [
                f"[{label_in}]split=2[{label_out}bg][{label_out}fg]",
                f"[{label_out}bg]scale={width}:{fg_h}:flags=lanczos,"
                f"split=3[{label_out}mt][{label_out}mm]"
                f"[{label_out}mb]",
                f"[{label_out}mt]vflip,scale={width}:{band_top}"
                f":flags=lanczos[{label_out}top]",
                f"[{label_out}mb]vflip,scale={width}:{band_bot}"
                f":flags=lanczos[{label_out}bot]",
                f"[{label_out}top][{label_out}mm][{label_out}bot]"
                f"vstack=inputs=3," + blur_tail,
                # Avant-plan aux dimensions exactes des bandes
                # (fit decrease arrondirait à 1 px de la couture).
                f"[{label_out}fg]scale={width}:{fg_h}:flags=lanczos"
                f"[{label_out}fit]",
                overlay,
            ]
    return [
        f"[{label_in}]split=2[{label_out}bg][{label_out}fg]",
        f"[{label_out}bg]scale={width}:{height}"
        ":force_original_aspect_ratio=increase,"
        f"crop={width}:{height}"
        f":x='(iw-ow)*{focal_x:.4f}':y='(ih-oh)*{focal_y:.4f}',"
        + blur_tail,
        fg, overlay,
    ]


def _geq_sample(sx: str, sy: str) -> str:
    """Filtre geq yuv444p échantillonnant la source en (sx, sy)."""
    cx = f"clip({sx},0,W-1)"
    cy = f"clip({sy},0,H-1)"
    return ("format=yuv444p,"
            f"geq=lum='lum({cx},{cy})'"
            f":cb='cb({cx},{cy})':cr='cr({cx},{cy})',"
            "format=yuv420p")


def _perspective(corners, width: int, height: int) -> str:
    """Homographie exacte coins source -> coins destination, en geq.

    Le filtre FFmpeg perspective ne remplit pas en noir hors du
    quad et son sens destination échantillonne en extension de
    bord (mesuré wave07) : ici l'inverse de l'homographie est
    calculé en Python (système 8x8) et chaque pixel destination
    échantillonne la source, noir hors cadre. Coins destination
    hors cadre acceptés (correction 215, 3D 217).
    """
    src = [(0.0, 0.0), (float(width), 0.0),
           (0.0, float(height)), (float(width), float(height))]
    # H (3x3, h22=1) : source -> destination, 8 inconnues.
    rows, rhs = [], []
    for (x, y), (u, v) in zip(src, corners):
        rows.append([x, y, 1.0, 0.0, 0.0, 0.0, -u * x, -u * y])
        rhs.append(u)
        rows.append([0.0, 0.0, 0.0, x, y, 1.0, -v * x, -v * y])
        rhs.append(v)
    # Élimination de Gauss avec pivot partiel.
    n = 8
    aug = [row[:] + [rhs[i]] for i, row in enumerate(rows)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) < 1e-12:
            raise ValueError("perspective dégénérée, refus")
        aug[col], aug[piv] = aug[piv], aug[col]
        div = aug[col][col]
        aug[col] = [v / div for v in aug[col]]
        for r in range(n):
            if r != col and aug[r][col]:
                factor = aug[r][col]
                aug[r] = [a - factor * b
                          for a, b in zip(aug[r], aug[col])]
    h = [aug[i][n] for i in range(n)]
    # Inverse de [[h0,h1,h2],[h3,h4,h5],[h6,h7,1]] (cofacteurs).
    a, b, c, d, e, f, g, i_ = h
    det = (a * (e - f * i_) - b * (d - f * g)
           + c * (d * i_ - e * g))
    if abs(det) < 1e-12:
        raise ValueError("perspective dégénérée, refus")
    inv = [(e - f * i_) / det, (c * i_ - b) / det,
           (b * f - c * e) / det, (f * g - d) / det,
           (a - c * g) / det, (c * d - a * f) / det,
           (d * i_ - e * g) / det, (b * g - a * i_) / det,
           (a * e - b * d) / det]
    den = (f"({inv[6]:.8f}*X+{inv[7]:.8f}*Y+{inv[8]:.8f})")
    sx = (f"(({inv[0]:.8f}*X+{inv[1]:.8f}*Y+{inv[2]:.8f})"
          f"/{den})")
    sy = (f"(({inv[3]:.8f}*X+{inv[4]:.8f}*Y+{inv[5]:.8f})"
          f"/{den})")
    inside = (f"between({sx},0,W-1)*between({sy},0,H-1)"
              f"*gt({den},0)")
    return ("format=yuv444p,"
            f"geq=lum='if({inside},lum({sx},{sy}),16)'"
            f":cb='if({inside},cb({sx},{sy}),128)'"
            f":cr='if({inside},cr({sx},{sy}),128)',"
            "format=yuv420p")


def transform_filters(params: Mapping, width: int,
                      height: int) -> list[str]:
    """Lot wave07 : transformation du kind scale_position, après
    échelle/position/ancrage (jobs_render). Paramètres résolus par
    core.operations.resolve_effect_params ; neutres = aucun filtre.

    213 déformation geq (twirl/wave/lens/bulge), 214 perspective et
    215 correction (homographies geq exactes, correction
    manuelle inverse, aucune détection auto), 217 rotation 3D du
    plan (coins projetés, focale 2), 210 rotation affine autour du
    pivot (geq), 219 fusion avec copie miroir horizontale comme
    calque supérieur (pas de compositing multi-pistes local), 220
    PIP du même clip (geq, bordure blanche 2 px), 221 écran partagé
    même clip des deux côtés (geq). Aucune expression libre : tout
    est construit depuis les paramètres bornés validés.
    """
    chain: list[str] = []
    w, h = float(width), float(height)
    # 213 Déformation.
    warp_mode = params.get("warp_mode", "off")
    warp = float(params.get("warp_strength", 0.0))
    if warp_mode != "off" and warp > 0:
        if warp_mode == "wave":
            amp = 0.08 * warp
            sx = f"X+{amp:.4f}*W*sin(2*PI*3*Y/H)"
            sy = f"Y+{amp:.4f}*H*sin(2*PI*3*X/W)"
        elif warp_mode in ("lens", "bulge"):
            # lens : barillet (échantillon tiré vers le centre aux
            # bords) ; bulge : renflement central inverse.
            k = (0.45 if warp_mode == "lens" else -0.45) * warp
            r2 = ("(((X-W/2)/W)*((X-W/2)/W)"
                  "+((Y-H/2)/H)*((Y-H/2)/H))*4")
            sx = f"W/2+(X-W/2)*(1+{k:.4f}*({r2}))"
            sy = f"H/2+(Y-H/2)*(1+{k:.4f}*({r2}))"
        else:  # twirl : rotation proportionnelle à la proximité
            ang = 2.2 * warp
            r = ("sqrt((X-W/2)*(X-W/2)+(Y-H/2)*(Y-H/2))"
                 "/(0.5*min(W,H)+1)")
            a = f"({ang:.4f}*exp(-2.5*({r})*({r})))"
            sx = (f"W/2+(X-W/2)*cos({a})-(Y-H/2)*sin({a})")
            sy = (f"H/2+(X-W/2)*sin({a})+(Y-H/2)*cos({a})")
        chain.append(_geq_sample(sx, sy))
    # 214 Perspective / 215 correction : coins destination.
    ph = float(params.get("perspective_h", 0.0))
    pv = float(params.get("perspective_v", 0.0))
    if ph or pv:
        ix = 0.4 * abs(ph) * w
        iy = 0.4 * abs(pv) * h
        tl = [ix if ph > 0 else 0.0, iy if pv < 0 else 0.0]
        tr = [w - ix if ph > 0 else w, iy if pv > 0 else 0.0]
        bl = [ix if ph < 0 else 0.0, h - iy if pv < 0 else h]
        br = [w - ix if ph < 0 else w, h - iy if pv > 0 else h]
        chain.append(_perspective([tl, tr, bl, br],
                                  width, height))
    ch = float(params.get("perspective_correct_h", 0.0))
    cv = float(params.get("perspective_correct_v", 0.0))
    if ch or cv:
        # Correction = homographie inverse : les coins du bord
        # resserré sont repoussés hors cadre (recadrage implicite),
        # ce qui redresse les verticales/horizontales convergentes.
        ix = 0.4 * abs(ch) * w
        iy = 0.4 * abs(cv) * h
        tl = [-ix if ch > 0 else 0.0, -iy if cv < 0 else 0.0]
        tr = [w + ix if ch > 0 else w, -iy if cv > 0 else 0.0]
        bl = [-ix if ch < 0 else 0.0, h + iy if cv < 0 else h]
        br = [w + ix if ch < 0 else w, h + iy if cv > 0 else h]
        chain.append(_perspective([tl, tr, bl, br],
                                  width, height))
    # 217 Transformation 3D : plan tourné X/Y, projection focale 2.
    ax = math.radians(float(params.get("rotate_3d_x_deg", 0.0)))
    ay = math.radians(float(params.get("rotate_3d_y_deg", 0.0)))
    if ax or ay:
        corners = []
        for px, py in ((-0.5, -0.5), (0.5, -0.5),
                       (-0.5, 0.5), (0.5, 0.5)):
            x1 = px * math.cos(ay)
            z1 = -px * math.sin(ay)
            y2 = py * math.cos(ax) - z1 * math.sin(ax)
            z2 = py * math.sin(ax) + z1 * math.cos(ax)
            s = 2.0 / (2.0 + z2)
            corners.append((w / 2 + x1 * s * w,
                            h / 2 + y2 * s * h))
        chain.append(_perspective(corners, width, height))
    # 210 Pivot : rotation affine autour de (pivot_x, pivot_y).
    rot = float(params.get("transform_rotation_deg", 0.0))
    if rot:
        a = math.radians(rot)
        px = float(params.get("pivot_x", 0.5)) * w
        py = float(params.get("pivot_y", 0.5)) * h
        cos_a, sin_a = math.cos(a), math.sin(a)
        # Échantillonnage inverse : rotation de -a autour du pivot.
        sx = (f"{px:.2f}+(X-{px:.2f})*{cos_a:.6f}"
              f"+(Y-{py:.2f})*{sin_a:.6f}")
        sy = (f"{py:.2f}-(X-{px:.2f})*{sin_a:.6f}"
              f"+(Y-{py:.2f})*{cos_a:.6f}")
        chain.append(
            "format=yuv444p,"
            f"geq=lum='if(between({sx},0,W-1)*between({sy},0,H-1),"
            f"lum({sx},{sy}),16)'"
            f":cb='if(between({sx},0,W-1)*between({sy},0,H-1),"
            f"cb({sx},{sy}),128)'"
            f":cr='if(between({sx},0,W-1)*between({sy},0,H-1),"
            f"cr({sx},{sy}),128)',"
            "format=yuv420p")
    # 219 Modes de fusion : base = clip, calque = copie miroir.
    blend_mode = params.get("blend_mode", "off")
    blend_opacity = float(params.get("blend_opacity", 1.0))
    if blend_mode != "off" and blend_opacity > 0:
        formulas = {
            "multiply": "A*B/255",
            "screen": "255-(255-A)*(255-B)/255",
            "overlay": ("if(lt(A,128),2*A*B/255,"
                        "255-2*(255-A)*(255-B)/255)"),
            "softlight": ("if(lt(B,128),"
                          "A-(255-2*B)*A*(255-A)/65025,"
                          "A+(2*B-255)*(sqrt(A/255)*255-A)/255)"),
            "darken": "min(A,B)",
            "lighten": "max(A,B)",
            "difference": "abs(A-B)",
            "exclusion": "A+B-2*A*B/255",
            "add": "min(255,A+B)",
            "subtract": "max(0,A+B-255)",
        }
        exprs = []
        for plane in ("lum", "cb", "cr"):
            base = f"{plane}(X,Y)"
            top = f"{plane}(W-1-X,Y)"
            fused = (formulas[blend_mode]
                     .replace("A", f"({base})")
                     .replace("B", f"({top})"))
            exprs.append(
                f"{plane}='clip({base}*(1-{blend_opacity:.4f})"
                f"+({fused})*{blend_opacity:.4f},0,255)'")
        chain.append("format=yuv444p,geq=" + ":".join(exprs)
                     + ",format=yuv420p")
    # 220 PIP : même clip incrusté dans un coin, bordure blanche.
    pip = float(params.get("pip_scale", 0.0))
    if pip > 0:
        margin = float(params.get("pip_margin", 0.03))
        corner = params.get("pip_corner", "bottom_right")
        pw, ph_px = pip * w, pip * h
        x0 = margin * w if "left" in corner else w - margin * w - pw
        y0 = margin * h if "top" in corner else h - margin * h - ph_px
        inside = (f"between(X,{x0:.2f},{x0 + pw:.2f})"
                  f"*between(Y,{y0:.2f},{y0 + ph_px:.2f})")
        border = (f"between(X,{x0 - 2:.2f},{x0 + pw + 2:.2f})"
                  f"*between(Y,{y0 - 2:.2f},{y0 + ph_px + 2:.2f})"
                  f"*(1-({inside}))")
        sx = f"(X-{x0:.2f})/{pip:.4f}"
        sy = f"(Y-{y0:.2f})/{pip:.4f}"
        exprs = []
        for plane, white in (("lum", 235), ("cb", 128),
                             ("cr", 128)):
            exprs.append(
                f"{plane}='if({border},{white},"
                f"if({inside},{plane}(clip({sx},0,W-1),"
                f"clip({sy},0,H-1)),{plane}(X,Y)))'")
        chain.append("format=yuv444p,geq=" + ":".join(exprs)
                     + ",format=yuv420p")
    # 221 Écran partagé : même clip plein cadre des deux côtés.
    split_mode = params.get("split_mode", "off")
    if split_mode != "off":
        ratio = float(params.get("split_ratio", 0.5))
        if split_mode == "vertical":
            sx = (f"if(lt(X,{ratio:.4f}*W),X/{ratio:.4f},"
                  f"(X-{ratio:.4f}*W)/{1 - ratio:.4f})")
            chain.append(_geq_sample(sx, "Y"))
        else:
            sy = (f"if(lt(Y,{ratio:.4f}*H),Y/{ratio:.4f},"
                  f"(Y-{ratio:.4f}*H)/{1 - ratio:.4f})")
            chain.append(_geq_sample("X", sy))
    return chain


def stabilize_filters(params: Mapping, transforms_name: str) -> list[str]:
    """686 lot wave44 : passe 2 vidstabtransform.

    ``transforms_name`` est un nom de fichier simple confiné au
    dossier de travail du rendu (cwd ffmpeg), produit par la
    passe 1 vidstabdetect de jobs_render sur exactement les
    mêmes frames (échelle/pad/fps du canvas). Aucun chemin libre
    n'entre dans le graphe de filtres.
    """
    if (not transforms_name or "/" in transforms_name
            or "\\" in transforms_name or ":" in transforms_name
            or "'" in transforms_name):
        raise ValueError(
            f"transforms vidstab refusé : {transforms_name!r}")
    smoothing = float(params.get("stabilize_smoothing", 10.0))
    zoom = float(params.get("stabilize_zoom_pct", 0.0))
    crop = params.get("stabilize_crop_mode", "black")
    if not 0.0 <= smoothing <= 100.0:
        raise ValueError(f"stabilize_smoothing refusé : {smoothing}")
    if not -10.0 <= zoom <= 20.0:
        raise ValueError(f"stabilize_zoom_pct refusé : {zoom}")
    if crop not in ("black", "keep"):
        raise ValueError(f"stabilize_crop_mode refusé : {crop!r}")
    # optzoom=1 : zoom dynamique minimal pour masquer les bords
    # révélés quand zoom statique nul ; interpol=bicubic.
    return [
        f"vidstabtransform=input={transforms_name}"
        f":smoothing={smoothing:.3f}:zoom={zoom:.3f}"
        f":optzoom=1:crop={crop}:interpol=bicubic"]


# Lot wave2 x04 (224/225/226/227/232) : profils objectif
# génériques intégrés (226) — coefficients radiaux approchés par
# famille d'optique, PAS une base de profils constructeur (aucune
# base libre vérifiée licence dans le repo). k1/k2 au sens du
# filtre FFmpeg lenscorrection, centre 0,5/0,5.
LENS_PROFILES = {
    "wide_action": (0.30, 0.0),
    "smartphone_wide": (0.18, 0.0),
    "standard_zoom_wide": (0.12, 0.0),
    "tele_mild": (-0.05, 0.0),
}


def optics_filters(kind: str, params: Mapping, width: int,
                   height: int) -> list[str]:
    """Filtres des kinds optique/sujet du lot wave2 x04.

    Paramètres résolus et bornés par core.operations ; toute
    valeur hors bornes ici = refus, jamais de clamp silencieux.
    224 : décalage horizontal par ligne, sortie(x, y) échantillonne
    l'entrée en x + skew*(y/H - 0,5), ce qui redresse une
    inclinaison totale de ``rs_skew_px`` de haut en bas.
    225/226/227 : correction radiale lenscorrection (226 profil
    générique x force, 227 k1 = 0,6 x fisheye_strength).
    232 : crop centré sur le centre de la boîte seed, taille
    canvas/zoom bornée au cadre, puis scale plein cadre.
    """
    if kind == "rolling_shutter_repair":
        skew = float(params.get("rs_skew_px", 0.0))
        if not -64.0 <= skew <= 64.0:
            raise ValueError(f"rs_skew_px refusé : {skew}")
        if not skew:
            return []
        return [_geq_sample(f"X+{skew:.4f}*(Y/H-0.5)", "Y")]
    if kind == "lens_distortion_correct":
        k1 = float(params.get("lens_k1", 0.0))
        k2 = float(params.get("lens_k2", 0.0))
        cx = float(params.get("lens_cx", 0.5))
        cy = float(params.get("lens_cy", 0.5))
        if not (-0.5 <= k1 <= 0.5 and -0.5 <= k2 <= 0.5
                and 0.0 <= cx <= 1.0 and 0.0 <= cy <= 1.0):
            raise ValueError(
                f"lens_* refusés : k1={k1} k2={k2} cx={cx} cy={cy}")
        return [f"lenscorrection=cx={cx:.4f}:cy={cy:.4f}"
                f":k1={k1:.4f}:k2={k2:.4f}"]
    if kind == "lens_profile_correct":
        profile = params.get("lens_profile", "smartphone_wide")
        strength = float(params.get("lens_profile_strength", 1.0))
        if profile not in LENS_PROFILES:
            raise ValueError(f"lens_profile refusé : {profile!r}")
        if not 0.0 <= strength <= 1.0:
            raise ValueError(
                f"lens_profile_strength refusé : {strength}")
        k1, k2 = LENS_PROFILES[profile]
        return ["lenscorrection=cx=0.5:cy=0.5"
                f":k1={k1 * strength:.4f}:k2={k2 * strength:.4f}"]
    if kind == "lens_defisheye":
        strength = float(params.get("fisheye_strength", 0.0))
        if not 0.0 <= strength <= 1.0:
            raise ValueError(
                f"fisheye_strength refusé : {strength}")
        return ["lenscorrection=cx=0.5:cy=0.5"
                f":k1={0.6 * strength:.4f}:k2=0"]
    if kind == "subject_reposition":
        seed_x = float(params.get("seed_x", 0.375))
        seed_y = float(params.get("seed_y", 0.375))
        seed_w = float(params.get("seed_w", 0.25))
        seed_h = float(params.get("seed_h", 0.25))
        zoom = float(params.get("reposition_zoom", 1.5))
        if not (0.0 <= seed_x <= 1.0 and 0.0 <= seed_y <= 1.0
                and 0.01 <= seed_w <= 1.0
                and 0.01 <= seed_h <= 1.0
                and 1.0 <= zoom <= 3.0):
            raise ValueError(
                "subject_reposition refusé : "
                f"seed=({seed_x},{seed_y},{seed_w},{seed_h}) "
                f"zoom={zoom}")
        # Scale zoom puis pad noir : le centre du sujet peut être
        # amené exactement au centre du cadre même près d'un bord
        # (le noir révélé est assumé, pas un clamp silencieux qui
        # laisserait le sujet excentré).
        scaled_w = max(2, int(round(width * zoom)) // 2 * 2)
        scaled_h = max(2, int(round(height * zoom)) // 2 * 2)
        centre_x = (seed_x + seed_w / 2) * width * zoom
        centre_y = (seed_y + seed_h / 2) * height * zoom
        left = int(round(centre_x))
        top = int(round(centre_y))
        return [f"scale={scaled_w}:{scaled_h}",
                f"pad={scaled_w + width}:{scaled_h + height}"
                f":{width // 2}:{height // 2}:black",
                f"crop={width}:{height}:{left}:{top}"]
    raise ValueError(f"optics_filters kind inconnu : {kind!r}")
