"""Reframe YourCut 16:9 -> 9:16 : fond flou miroir, outpainting IA local.

Aucun faux succès IA : sans modèle local (MI-GAN ONNX recommandé, ou
diffusers) + runtime, le mode ``ai_outpaint`` refuse proprement et
l'aperçu le dit. Voir ``core.py``.
"""
from .core import (BG_STYLES, DEFAULT_TARGET, MIGAN_MODEL, MODES,
                   DiffusersOutpaintProvider, MiganOnnxProvider,
                   OutpaintUnavailable, ReframePlan, blur_filter_complex,
                   extract_frame, fetch_migan_model, make_outpaint_canvas,
                   make_preview, outpaint_status, plan_reframe,
                   preview_outpaint_frame, probe_media, reframe_video)

__all__ = ["BG_STYLES", "DEFAULT_TARGET", "MIGAN_MODEL", "MODES",
           "DiffusersOutpaintProvider", "MiganOnnxProvider",
           "OutpaintUnavailable", "ReframePlan", "blur_filter_complex",
           "extract_frame", "fetch_migan_model", "make_outpaint_canvas",
           "make_preview", "outpaint_status", "plan_reframe",
           "preview_outpaint_frame", "probe_media", "reframe_video"]
