"""Transitions whip / slide / flash entre deux clips (xfade + acrossfade).

``whip`` est un slide très rapide (durée plafonnée) : c'est l'approximation
honnête d'un whip pan en xfade, sans flou directionnel synthétisé.
``flash`` passe par le blanc (``fadewhite``). Les deux clips doivent déjà
être au même canvas/fps/format quand l'hôte applique le graphe.
"""
from dataclasses import dataclass

from .effects import _check_label, _num

_DIRECTIONS = ("left", "right", "up", "down")


@dataclass(frozen=True)
class Transition:
    kind: str = "slide"         # whip | slide | flash
    duration_s: float = 0.3
    offset_s: float = 0.0       # début dans le premier clip (temps sortie)
    direction: str = "left"     # sens du slide/whip, ignoré pour flash

    def __post_init__(self):
        if self.kind not in ("whip", "slide", "flash"):
            raise ValueError("kind doit être whip|slide|flash")
        cap = 0.6 if self.kind == "whip" else 2.0
        object.__setattr__(self, "duration_s",
                           _num("duration_s", self.duration_s, 0.05, cap))
        object.__setattr__(self, "offset_s",
                           _num("offset_s", self.offset_s, 0, 86400))
        if self.direction not in _DIRECTIONS:
            raise ValueError(f"direction hors catalogue {_DIRECTIONS}")

    @property
    def xfade_name(self):
        if self.kind == "flash":
            return "fadewhite"
        return f"slide{self.direction}"

    def validate_against(self, first_duration_s, second_duration_s):
        """xfade exige offset+durée <= clip 1 et durée <= clip 2."""
        first = _num("first_duration_s", first_duration_s, 0.01, 86400)
        second = _num("second_duration_s", second_duration_s, 0.01, 86400)
        if self.offset_s + self.duration_s > first + 1e-9:
            raise ValueError("offset+durée dépasse le premier clip")
        if self.duration_s > second + 1e-9:
            raise ValueError("durée dépasse le second clip")
        # Durée totale de sortie : offset + second clip entier.
        return self.offset_s + second

    def video_filter(self):
        """Fragment xfade à placer entre [clip1][clip2] et le label sortie."""
        return (f"xfade=transition={self.xfade_name}"
                f":duration={self.duration_s:.4f}"
                f":offset={self.offset_s:.4f}")

    def audio_filter(self):
        return f"acrossfade=d={self.duration_s:.4f}:c1=tri:c2=tri"

    def filter_complex(self, v1, v2, v_out, a1=None, a2=None, a_out=None):
        for label in [v1, v2, v_out] + [x for x in (a1, a2, a_out) if x]:
            _check_label(label)
        if bool(a1) != bool(a2) or bool(a1) != bool(a_out):
            raise ValueError("labels audio: a1, a2 et a_out ensemble ou rien")
        graph = f"[{v1}][{v2}]{self.video_filter()}[{v_out}]"
        if a1:
            graph += f";[{a1}][{a2}]{self.audio_filter()}[{a_out}]"
        return graph
