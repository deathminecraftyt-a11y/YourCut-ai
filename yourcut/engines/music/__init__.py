"""Analyse musicale YourCut pour IA (JSON compact, local, sans cloud)."""

from .analyze import MusicAnalyzeError, analyze_music, analyze_samples
from .cut_recommendations import recommend_cuts
from .sfx import detect_sfx

__all__ = ["MusicAnalyzeError", "analyze_music", "analyze_samples",
           "recommend_cuts", "detect_sfx"]
