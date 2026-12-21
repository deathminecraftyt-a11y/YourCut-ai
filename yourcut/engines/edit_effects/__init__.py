"""Effets d'edit Shorts typés (shakes, zooms, rotations, vélocité,
transitions whip/slide/flash, reframe, captions centrées translucides).

Constructeurs de filtres/graphes FFmpeg déterministes et validés ;
l'exécution reste à l'hôte (confinement, approbation, journal).
"""
from .captions_center import (CaptionCue, CenterCaptionStyle,
                              build_center_ass)
from .effects import (AnimatedZoom, Flash, PunchZoom, Reframe, Rotation,
                      Shake, VelocityCurve, build_video_chain)
from .transitions import Transition

__all__ = ["AnimatedZoom", "CaptionCue", "CenterCaptionStyle", "Flash",
           "PunchZoom", "Reframe", "Rotation", "Shake", "Transition",
           "VelocityCurve", "build_center_ass", "build_video_chain"]
