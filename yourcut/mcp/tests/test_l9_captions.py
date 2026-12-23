"""L9 captions : bornes font_size séparées, preset fermé + parité
ASS, durcissements Whisper (provisionnement, local_files_only)."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yourcut.core.operations import Operation
from yourcut.engines.captions import CaptionSpan, build_ass
from yourcut.mcp.jobs_render import RenderEngine, _ass_content, \
    _srt_content, _vtt_content


def _cue(text="Bonjour le monde", **style):
    cue = {"start_s": 0.0, "end_s": 1.0, "text": text}
    if style:
        cue["style"] = style
    return cue


class BornesTest(unittest.TestCase):
    def test_caption_12_200_text_12_160(self):
        cap = {"caption_id": "c1", "start_ms": 0, "end_ms": 1000,
               "text": "BONJOUR"}
        for size in (12, 160, 161, 200):
            Operation("caption.set", {**cap, "font_size_px": size})
        for size in (11, 201, True, 48.5):
            with self.assertRaises(Exception):
                Operation("caption.set", {**cap, "font_size_px": size})
        txt = {"text_id": "t1", "track_id": "V1", "start_ms": 0,
               "end_ms": 1000, "text": "T"}
        Operation("text.set", {**txt, "font_size_px": 160})
        with self.assertRaises(Exception):
            Operation("text.set", {**txt, "font_size_px": 161})

    def test_schema_operations_bornes(self):
        from yourcut.mcp.server import WRITE_TOOL_SPECS, \
            _operation_schema
        variants = {v["properties"]["op"]["enum"][0]:
                    v["properties"]["params"]["properties"]
                    for v in _operation_schema()["oneOf"]}
        self.assertEqual(
            variants["caption.set"]["font_size_px"]["maximum"], 200)
        self.assertEqual(
            variants["text.set"]["font_size_px"]["maximum"], 160)
        spec = next(s for s in WRITE_TOOL_SPECS
                    if s["name"] == "yourcut.captions_update")
        props = spec["inputSchema"]["properties"]
        self.assertEqual(props["style_preset"]["enum"],
                         ["broadcast", "shorts-quantum"])
        self.assertEqual(
            variants["caption.set"]["style_preset"]["enum"],
            ["broadcast", "shorts-quantum"])


class PresetTest(unittest.TestCase):
    def test_preset_invalide_refuse(self):
        with self.assertRaises(Exception):
            Operation("caption.set", {
                "caption_id": "c1", "start_ms": 0, "end_ms": 1000,
                "text": "x", "style_preset": "neon"})

    def test_shorts_quantum_parite_ass(self):
        ass = _ass_content(
            [_cue(style_preset="shorts-quantum")], 1080, 1920)
        self.assertIn("Arial Black,61", ass)
        self.assertIn(r"\pos(540,1373)", ass)
        self.assertIn("BONJOUR LE MONDE", ass)
        self.assertIn(",173,173,0,1", ass)
        # Parité Style: (hors nom) + \pos avec le burn-in moteur.
        ref = build_ass([CaptionSpan(0, 1000, "Bonjour le monde")],
                        1080, 1920)
        style = lambda a: [ln.split(",", 1)[1] for ln in
                           a.splitlines()
                           if ln.startswith("Style:")][0]
        self.assertEqual(style(ass), style(ref))

    def test_broadcast(self):
        ass = _ass_content([_cue(style_preset="broadcast")],
                           1080, 1920)
        self.assertIn("Arial Black,81", ass)
        self.assertIn(",1,6,1,2,173,173,77,1", ass)
        self.assertIn("Bonjour le monde", ass)  # pas de majuscules

    def test_explicite_ecrase_preset_et_deux_styles(self):
        ass = _ass_content([
            _cue(style_preset="shorts-quantum", font_size_px=100),
            _cue(style_preset="broadcast")], 1080, 1920)
        self.assertIn("Arial Black,100", ass)
        self.assertEqual(
            len([ln for ln in ass.splitlines()
                 if ln.startswith("Style:")]), 2)

    def test_sans_preset_historique_et_srt_vtt(self):
        ass = _ass_content([_cue()], 1920, 1080)
        self.assertIn("Style: YC0,DejaVu Sans,48,", ass)
        self.assertIn(",1,2,0,2,40,40,40,1", ass)
        cue = _cue(style_preset="shorts-quantum")
        self.assertIn("Bonjour le monde", _srt_content([cue]))
        self.assertIn("Bonjour le monde", _vtt_content([cue]))

    def test_preset_invalide_bundle_ignore_warning(self):
        doc = {"captions": [{"id": "cap", "cues": [{
            "id": "c1", "start_ticks": 0,
            "end_ticks": 254_016_000_000, "text": "x",
            "style": {"style_preset": "neon"}}]}]}
        cues, warnings = RenderEngine._cues(doc)
        self.assertNotIn("style", cues[0])
        self.assertTrue(any("style_preset" in w for w in warnings))


    def test_aller_retour_bundle_etat(self):
        from yourcut.mcp.agent_loop import (
            _merge_state_into_doc, derive_state)
        ticks = 254_016_000
        doc = {"timelines": [{"id": "tl", "clips": []}],
               "assets": [], "effects": [], "texts": [],
               "captions": [{"id": "cap", "language": "fr",
                             "cues": [{
                                 "id": "c1", "start_ticks": 0,
                                 "end_ticks": ticks, "text": "x",
                                 "style": {
                                     "style_preset":
                                         "shorts-quantum",
                                     "font_size_px": 200}}]}]}
        state = derive_state(doc)
        self.assertEqual(state["captions"]["c1"]["style_preset"],
                         "shorts-quantum")
        out = _merge_state_into_doc(doc, state, 2, "test")
        style = out["captions"][0]["cues"][0]["style"]
        self.assertEqual(style["style_preset"], "shorts-quantum")
        self.assertEqual(style["font_size_px"], 200)


class WhisperTest(unittest.TestCase):
    def _provision(self, tmp, model="small"):
        snap = (Path(tmp) / f"models--Systran--faster-whisper-{model}"
                / "snapshots" / "rev")
        snap.mkdir(parents=True)
        (snap / "model.bin").write_bytes(b"fake")
        return tmp

    def test_provisioning_obligatoire_et_snapshot(self):
        from yourcut.mcp.registry_tools import (
            CanonicalToolError, _captions_provisioning)
        with tempfile.TemporaryDirectory() as tmp:
            worker = Path(tmp) / "py"
            worker.write_text("#!/bin/sh\n")
            # model_dir absent -> refus
            with mock.patch.dict(os.environ, {
                    "YOURCUT_CAPTIONS_PYTHON": str(worker)}):
                os.environ.pop("YOURCUT_CAPTIONS_MODEL_DIR", None)
                with self.assertRaises(CanonicalToolError) as ctx:
                    _captions_provisioning("small")
                self.assertEqual(ctx.exception.code,
                                 "engine_unavailable")
            # snapshot small présent, medium absent -> refus nommé
            self._provision(tmp, "small")
            with mock.patch.dict(os.environ, {
                    "YOURCUT_CAPTIONS_PYTHON": str(worker),
                    "YOURCUT_CAPTIONS_MODEL_DIR": tmp}):
                self.assertEqual(_captions_provisioning("small"),
                                 (str(worker), tmp))
                with self.assertRaises(CanonicalToolError) as ctx:
                    _captions_provisioning("medium")
                self.assertIn("medium", ctx.exception.message_fr)

    def test_local_files_only(self):
        src = (Path(__file__).resolve().parents[2]
               / "captions" / "captions_job.py").read_text(
                   encoding="utf-8")
        self.assertIn("local_files_only=True", src)


class BornesBundlePresetTest(unittest.TestCase):
    """Agent 22 cycle 6 : le bundle borne tout le style connu
    (pas seulement le preset), _ass_content ne s'injecte pas,
    dimensions preset bornées ; presets prêts sans Whisper."""

    def _doc(self, style):
        from yourcut.core.bundle import (TICKS_PER_SECOND,
                                         new_project)
        doc = new_project("t", settings={
            "width": 1080, "height": 1920,
            "fps": {"num": 30, "den": 1}, "language": "fr",
            "export_preset": "shorts-1080x1920-30"})
        doc["captions"] = [{"id": "cap_fr", "language": "fr",
                            "cues": [{
                                "id": "cue_01", "start_ticks": 0,
                                "end_ticks": TICKS_PER_SECOND,
                                "text": "Bonjour",
                                "style": style}]}]
        return doc

    def test_bundle_style_connu_borne(self):
        from yourcut.core.bundle import validate_document
        for style in ({"font_size_px": 99999},
                      {"font_size_px": 11},
                      {"font_size_px": True},
                      {"font_size_px": "61,evil"},
                      {"font_family": "Arial,evil"},
                      {"text_color": "red;evil"},
                      {"background_color": "transparent"},
                      {"position": "partout"},
                      {"max_lines": 99},
                      {"rewrap": "oui"},
                      "shorts-quantum"):
            with self.assertRaises(Exception, msg=repr(style)):
                validate_document(self._doc(style),
                                  allow_orphans=True)
        # Valide aux bornes + clé inconnue préservée (contrat).
        validate_document(self._doc({
            "style_preset": "shorts-quantum", "font_size_px": 200,
            "font_family": "mono", "text_color": "yellow",
            "background_color": "none", "position": "bottom",
            "max_lines": 4, "rewrap": True,
            "champ_futur": 1}), allow_orphans=True)
        validate_document(self._doc({"font_size_px": 12}),
                          allow_orphans=True)

    def test_ass_content_taille_brute_repli(self):
        for size in (99999, 11, True, "61,&H00FF0000"):
            ass = _ass_content([_cue(font_size_px=size)],
                               1080, 1920)
            self.assertIn("DejaVu Sans,48,", ass)
            self.assertNotIn("evil", ass)
        ass = _ass_content(
            [_cue(style_preset="shorts-quantum",
                  font_size_px=99999)], 1080, 1920)
        self.assertIn("Arial Black,61", ass)  # repli preset
        ass = _ass_content([_cue(font_size_px=200)], 1080, 1920)
        self.assertIn(",200,", ass)

    def test_preset_dimensions_bornees_sans_whisper(self):
        from yourcut.engines.captions import CaptionsError
        from yourcut.engines.captions.engine import \
            caption_preset_style
        for width, height in ((0, 1920), (1080, -1), (True, 1920),
                              (1080.5, 1920), (16385, 1920)):
            with self.assertRaises(CaptionsError):
                caption_preset_style("shorts-quantum",
                                     width, height)
        # Preset préparé sans Whisper provisionné : ASS direct.
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("YOURCUT_CAPTIONS_PYTHON", None)
            os.environ.pop("YOURCUT_CAPTIONS_MODEL_DIR", None)
            ass = _ass_content(
                [_cue(style_preset="broadcast")], 1080, 1920)
            self.assertIn("Arial Black,81", ass)


if __name__ == "__main__":
    unittest.main()
