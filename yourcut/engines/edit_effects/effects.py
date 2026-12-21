"""Effets d'edit Shorts — constructeurs de filtres FFmpeg typés et fermés.

Aucune chaîne libre ne vient de l'appelant : chaque effet est un dataclass
gelé, validé (bornes, finitude, booléens refusés), qui produit une liste de
filtres déterministe. L'exécution (processus, confinement, approbation)
reste la responsabilité de l'hôte qui compose le graphe complet.

Effets couverts : shake amorti, punch zoom, zoom animé (easing), rotation
animée, courbe de vélocité (vidéo exacte + audio segmenté), flash,
reframe (fill / fit / blur-fill avec point focal).
Les transitions (whip / slide / flash) vivent dans ``transitions.py`` et
les captions centrées translucides dans ``captions_center.py``.
"""
import math
import re
from dataclasses import dataclass


def _num(name, value, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f"{name} hors bornes [{lo}, {hi}]")
    return float(value)


def _canvas(width, height):
    for name, value in (("width", width), ("height", height)):
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 16 <= value <= 7680 or value % 2:
            raise ValueError(f"{name} doit être un entier pair [16, 7680]")
    return width, height


_LABEL = re.compile(r"^[A-Za-z0-9_]+(:[a-z])?$")


def _check_label(label):
    if not isinstance(label, str) or not _LABEL.match(label):
        raise ValueError("label de graphe invalide")
    return label


def _even(value):
    return max(2, int(round(value)) // 2 * 2)


@dataclass(frozen=True)
class Shake:
    """Tremblement amorti déterministe (sin/cos, pas de hasard).

    ``amplitude_px`` est en pixels du canvas de sortie ; un overscan est
    calculé pour que le crop mobile ne révèle jamais de bord vide.
    ``decay`` = 0 donne un shake soutenu, sinon l'amplitude décroît en
    ``exp(-decay * t)`` (t en secondes depuis le début du clip).
    """
    amplitude_px: float = 18.0
    frequency_hz: float = 14.0
    decay: float = 5.0
    axis: str = "both"          # both | horizontal | vertical

    def __post_init__(self):
        object.__setattr__(self, "amplitude_px",
                           _num("amplitude_px", self.amplitude_px, 0.5, 120))
        object.__setattr__(self, "frequency_hz",
                           _num("frequency_hz", self.frequency_hz, 1, 30))
        object.__setattr__(self, "decay", _num("decay", self.decay, 0, 30))
        if self.axis not in ("both", "horizontal", "vertical"):
            raise ValueError("axis doit être both|horizontal|vertical")

    def filters(self, width, height, duration_s=None):
        _canvas(width, height)
        # Marge nécessaire de chaque côté >= amplitude sur les deux axes.
        factor = 1 + 2 * self.amplitude_px / min(width, height) + 0.02
        if factor > 1.40:
            raise ValueError(
                "amplitude_px trop grande pour ce canvas (overscan > 40 %)")
        amp_x = self.amplitude_px if self.axis != "vertical" else 0.0
        amp_y = self.amplitude_px * 0.7 if self.axis != "horizontal" else 0.0
        env = f"exp(-{self.decay:.4f}*t)" if self.decay else "1"
        f = self.frequency_hz
        return [
            f"scale={_even(width * factor)}:{_even(height * factor)}",
            # x/y de crop sont évalués par frame (pas d'option eval).
            f"crop={width}:{height}"
            f":x='(iw-ow)/2+{amp_x:.2f}*{env}*sin(2*PI*{f:.3f}*t)'"
            f":y='(ih-oh)/2+{amp_y:.2f}*{env}*cos(2*PI*{f * 1.31:.3f}*t)'",
        ]


@dataclass(frozen=True)
class PunchZoom:
    """Zoom d'accent au cut : pic immédiat puis retour exponentiel à 1."""
    peak: float = 1.35
    decay: float = 7.0

    def __post_init__(self):
        object.__setattr__(self, "peak", _num("peak", self.peak, 1.01, 2.5))
        object.__setattr__(self, "decay", _num("decay", self.decay, 0.5, 30))

    def filters(self, width, height, duration_s=None):
        _canvas(width, height)
        # crop w/h n'a pas accès à t : zoom par scale eval=frame + crop fixe.
        extra = self.peak - 1
        zoom = f"(1+{extra:.4f}*exp(-{self.decay:.4f}*t))"
        return [
            f"scale=w='trunc({width}*{zoom}/2)*2'"
            f":h='trunc({height}*{zoom}/2)*2':eval=frame",
            f"crop={width}:{height}",
        ]


_EASINGS = {
    "linear": "p",
    "ease_out": "(1-(1-p)*(1-p))",
    "ease_in": "(p*p)",
    "ease_in_out": "(p*p*(3-2*p))",
}


@dataclass(frozen=True)
class AnimatedZoom:
    """Zoom animé de ``start_scale`` vers ``end_scale`` sur ``duration_s``.

    Échelles >= 1 (on crop dans un overscan, jamais d'upscale flou au-delà
    du facteur max). ``p`` est la progression clampée [0, 1] injectée dans
    l'expression crop évaluée par frame.
    """
    start_scale: float = 1.0
    end_scale: float = 1.25
    duration_s: float = 2.0
    easing: str = "ease_in_out"

    def __post_init__(self):
        object.__setattr__(self, "start_scale",
                           _num("start_scale", self.start_scale, 1.0, 3.0))
        object.__setattr__(self, "end_scale",
                           _num("end_scale", self.end_scale, 1.0, 3.0))
        if self.start_scale == self.end_scale:
            raise ValueError("start_scale et end_scale identiques")
        object.__setattr__(self, "duration_s",
                           _num("duration_s", self.duration_s, 0.1, 120))
        if self.easing not in _EASINGS:
            raise ValueError(f"easing hors catalogue {sorted(_EASINGS)}")

    def filters(self, width, height, duration_s=None):
        _canvas(width, height)
        ease = _EASINGS[self.easing].replace(
            "p", f"min(t/{self.duration_s:.4f}\\,1)")
        scale_expr = (f"({self.start_scale:.4f}+"
                      f"({self.end_scale - self.start_scale:.4f})*{ease})")
        return [
            f"scale=w='trunc({width}*{scale_expr}/2)*2'"
            f":h='trunc({height}*{scale_expr}/2)*2':eval=frame",
            f"crop={width}:{height}",
        ]


@dataclass(frozen=True)
class Rotation:
    """Rotation animée : angle initial (signé) amorti vers 0, ou soutenu
    si ``decay`` = 0. Un overscan masque les coins noirs quand
    ``hide_corners`` est vrai (défaut)."""
    angle_deg: float = 6.0
    decay: float = 4.0
    hide_corners: bool = True

    def __post_init__(self):
        object.__setattr__(self, "angle_deg",
                           _num("angle_deg", self.angle_deg, -45, 45))
        if self.angle_deg == 0:
            raise ValueError("angle_deg nul")
        object.__setattr__(self, "decay", _num("decay", self.decay, 0, 30))
        if not isinstance(self.hide_corners, bool):
            raise ValueError("hide_corners doit être un booléen")

    def filters(self, width, height, duration_s=None):
        _canvas(width, height)
        chain = []
        if self.hide_corners:
            theta = math.radians(abs(self.angle_deg))
            factor = (math.cos(theta)
                      + max(width / height, height / width)
                      * math.sin(theta))
            chain += [f"scale={_even(width * factor)}"
                      f":{_even(height * factor)}",
                      f"crop={width}:{height}"]
        rad = math.radians(self.angle_deg)
        env = f"*exp(-{self.decay:.4f}*t)" if self.decay else ""
        chain.append(f"rotate=a='{rad:.6f}{env}':ow={width}:oh={height}"
                     ":c=black")
        return chain


@dataclass(frozen=True)
class Flash:
    """Flash blanc d'accent : luminosité qui décroît depuis le cut."""
    strength: float = 0.45
    decay: float = 18.0

    def __post_init__(self):
        object.__setattr__(self, "strength",
                           _num("strength", self.strength, 0.01, 1.0))
        object.__setattr__(self, "decay", _num("decay", self.decay, 1, 60))

    def filters(self, width, height, duration_s=None):
        _canvas(width, height)
        return [f"eq=brightness='{self.strength:.4f}"
                f"*exp(-{self.decay:.4f}*t)':eval=frame"]


@dataclass(frozen=True)
class VelocityCurve:
    """Rampe de vitesse linéaire en temps de sortie.

    Vitesse instantanée ``v(t) = a + (b-a) * t / D`` pour t dans [0, D]
    (temps de sortie). Temps source consommé :
    ``s(t) = a*t + (b-a)*t^2 / (2D)``, total ``D*(a+b)/2``.
    La vidéo utilise l'inverse quadratique exacte dans ``setpts`` ;
    l'audio, qu'``atempo`` ne sait pas faire varier, est approché par
    segments à vitesse moyenne constante (voir ``audio_filter_complex``).
    """
    speed_from: float = 1.5
    speed_to: float = 0.5
    duration_s: float = 3.0

    def __post_init__(self):
        object.__setattr__(self, "speed_from",
                           _num("speed_from", self.speed_from, 0.125, 4.0))
        object.__setattr__(self, "speed_to",
                           _num("speed_to", self.speed_to, 0.125, 4.0))
        object.__setattr__(self, "duration_s",
                           _num("duration_s", self.duration_s, 0.1, 600))

    @property
    def source_duration_s(self):
        return self.duration_s * (self.speed_from + self.speed_to) / 2

    def source_time_at(self, output_t):
        t = _num("output_t", output_t, 0, self.duration_s)
        a, b, d = self.speed_from, self.speed_to, self.duration_s
        return a * t + (b - a) * t * t / (2 * d)

    def output_time_at(self, source_t):
        s = _num("source_t", source_t, 0, self.source_duration_s)
        a, b, d = self.speed_from, self.speed_to, self.duration_s
        if abs(b - a) < 1e-9:
            return s / a
        return d / (b - a) * (-a + math.sqrt(
            max(0.0, a * a + 2 * (b - a) * s / d)))

    def filters(self, width=None, height=None, duration_s=None):
        """Filtre vidéo ``setpts`` (à placer en tête de chaîne, avant fps).

        Unités FFmpeg : ``(PTS-STARTPTS)*TB`` = secondes source ;
        le résultat de setpts est en unités de timebase, donc ``/TB``.
        """
        a, b, d = self.speed_from, self.speed_to, self.duration_s
        if abs(b - a) < 1e-9:
            return [f"setpts=(PTS-STARTPTS)/{a:.6f}"]
        src = "((PTS-STARTPTS)*TB)"
        out = (f"({d:.6f}/({b - a:.6f})*(-{a:.6f}+sqrt(max(0\\,"
               f"{a * a:.6f}+2*({b - a:.6f})*{src}/{d:.6f}))))")
        return [f"setpts='{out}/TB'"]

    def audio_filter_complex(self, label_in, label_out, segments=8):
        """Graphe audio segmenté : asplit -> atrim/atempo par segment ->
        concat. Chaque segment prend la vitesse moyenne exacte sur sa
        fenêtre de sortie, donc la durée totale est conservée."""
        if isinstance(segments, bool) or not isinstance(segments, int) \
                or not 1 <= segments <= 64:
            raise ValueError("segments hors bornes [1, 64]")
        _check_label(label_in)
        _check_label(label_out)
        parts = [f"[{label_in}]asplit={segments}"
                 + "".join(f"[vc{i}]" for i in range(segments))]
        for i in range(segments):
            t0 = self.duration_s * i / segments
            t1 = self.duration_s * (i + 1) / segments
            s0, s1 = self.source_time_at(t0), self.source_time_at(t1)
            tempo = (s1 - s0) / (t1 - t0)
            chain = [f"atrim={s0:.6f}:{s1:.6f}", "asetpts=PTS-STARTPTS"]
            remaining = tempo
            while remaining > 2.0:
                chain.append("atempo=2.0")
                remaining /= 2.0
            while remaining < 0.5:
                chain.append("atempo=0.5")
                remaining /= 0.5
            chain.append(f"atempo={remaining:.6f}")
            parts.append(f"[vc{i}]" + ",".join(chain) + f"[vco{i}]")
        parts.append("".join(f"[vco{i}]" for i in range(segments))
                     + f"concat=n={segments}:v=0:a=1[{label_out}]")
        return ";".join(parts)


@dataclass(frozen=True)
class Reframe:
    """Recadrage vers le canvas cible (ex. 16:9 -> 9:16 Shorts).

    - ``fill`` : scale-to-cover + crop autour du point focal (0..1).
    - ``fit`` : scale-to-fit + pad noir positionné par le point focal.
    - ``blur_fill`` : fond flouté plein cadre + avant-plan fit centré ;
      nécessite un graphe (split/overlay), voir ``filter_complex``.
    """
    mode: str = "fill"
    focal_x: float = 0.5
    focal_y: float = 0.5
    blur_sigma: float = 24.0

    def __post_init__(self):
        if self.mode not in ("fill", "fit", "blur_fill"):
            raise ValueError("mode doit être fill|fit|blur_fill")
        object.__setattr__(self, "focal_x",
                           _num("focal_x", self.focal_x, 0, 1))
        object.__setattr__(self, "focal_y",
                           _num("focal_y", self.focal_y, 0, 1))
        object.__setattr__(self, "blur_sigma",
                           _num("blur_sigma", self.blur_sigma, 1, 100))

    def filters(self, width, height, duration_s=None):
        _canvas(width, height)
        if self.mode == "fill":
            return [
                f"scale={width}:{height}"
                ":force_original_aspect_ratio=increase",
                f"crop={width}:{height}"
                f":x='(iw-ow)*{self.focal_x:.4f}'"
                f":y='(ih-oh)*{self.focal_y:.4f}'",
            ]
        if self.mode == "fit":
            return [
                f"scale={width}:{height}"
                ":force_original_aspect_ratio=decrease",
                f"pad={width}:{height}"
                f":x='(ow-iw)*{self.focal_x:.4f}'"
                f":y='(oh-ih)*{self.focal_y:.4f}':color=black",
            ]
        raise ValueError("blur_fill exige filter_complex() (split/overlay)")

    def filter_complex(self, label_in, label_out, width, height):
        _canvas(width, height)
        _check_label(label_in)
        _check_label(label_out)
        if self.mode != "blur_fill":
            chain = ",".join(self.filters(width, height))
            return f"[{label_in}]{chain}[{label_out}]"
        return (
            f"[{label_in}]split=2[rf_bg][rf_fg];"
            f"[rf_bg]scale={width}:{height}"
            ":force_original_aspect_ratio=increase,"
            f"crop={width}:{height},gblur=sigma={self.blur_sigma:.1f},"
            "eq=brightness=-0.08[rf_blur];"
            f"[rf_fg]scale={width}:{height}"
            ":force_original_aspect_ratio=decrease[rf_fit];"
            f"[rf_blur][rf_fit]overlay=(W-w)/2:(H-h)/2[{label_out}]")


# Ordre de composition déterministe : timing, cadrage, géométrie, lumière.
_ORDER = (VelocityCurve, Reframe, AnimatedZoom, PunchZoom, Shake,
          Rotation, Flash)


def build_video_chain(effects, width, height, duration_s=None):
    """Compose une chaîne vidéo unique depuis des effets typés.

    Refuse les doublons de type (empilement ambigu) et ``blur_fill``
    (graphe séparé). Retourne la liste de filtres à joindre par ``,`` ;
    l'hôte ajoute fps/setsar/format/trim selon son pipeline.
    """
    _canvas(width, height)
    effects = tuple(effects)
    seen = set()
    for effect in effects:
        if type(effect) not in _ORDER:
            raise ValueError(f"effet inconnu: {type(effect).__name__}")
        if type(effect) in seen:
            raise ValueError(f"effet en double: {type(effect).__name__}")
        seen.add(type(effect))
    chain = []
    for kind in _ORDER:
        for effect in effects:
            if isinstance(effect, kind):
                chain += effect.filters(width, height, duration_s)
    return chain
