"""Tests des opérations de montage IA typées (craft_adapter_operations).

Lancer : python3 -m unittest yourcut.mcp.tests.test_craft_adapter_operations -v
Montage complet local : registre livré + faux CLI filmcraft-cli qui
enregistre argv ; on vérifie la traduction moteur réelle des appels
émis, les aperçus, et que les écarts d'allowlist ne sont jamais émis.
Aucun binaire Craft réel n'est exécuté ici (preuve moteur = autre zone).
"""
import json
import stat
import sys
import tempfile
import unittest
from pathlib import Path

from yourcut.core.confinement import Confinement
from yourcut.core.semantic import SemanticError, load_registry
from yourcut.mcp.craft_adapter import (
    TICKS_PER_SECOND, CraftAdapter, CraftAdapterError, translate_engine_call,
)
from yourcut.mcp.craft_adapter_operations import (
    ColorOperation, DuckingOperation, EditPlan, KeyframeCurveOperation,
    KeyframePoint, OperationError, OperationNotAllowlisted, ScopesOperation,
    SidechainOperation, SpeedOperation, TextOperation, TransitionOperation,
    ducking_envelope, execute_plan, interpret_scopes, sample_curve,
)

FAKE_CLI = r'''
import json, sys
RECORD = {record!r}
with open(RECORD, "a", encoding="utf-8") as fh:
    fh.write(json.dumps(sys.argv) + "\n")
print(json.dumps({{"ok": True}}))
'''


class OperationsCase(unittest.TestCase):
    def setUp(self):
        self.registry = load_registry()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.assets, self.exports, self.project_dir, self.bindir = (
            base / "assets", base / "exports", base / "project",
            base / "bin")
        for folder in (self.assets, self.exports, self.project_dir,
                       self.bindir):
            folder.mkdir()
        self.record = base / "record.jsonl"
        self.project = self.project_dir / "film.fcproj"
        self.project.write_text("{}", encoding="utf-8")
        cli = self.bindir / "filmcraft-cli"
        cli.write_text("#!%s\n%s" % (sys.executable,
                                     FAKE_CLI.format(record=str(self.record))),
                       encoding="utf-8")
        cli.chmod(cli.stat().st_mode | stat.S_IXUSR)
        self.adapter = CraftAdapter(
            self.registry,
            Confinement(read_roots={"assets": self.assets,
                                    "project": self.project_dir},
                        write_roots={"exports": self.exports,
                                     "project": self.project_dir}),
            {"filmcraft": str(cli)},
            {"filmcraft": str(self.project)},
            # Gate explicite (vérificateur signé simulé) : sans lui
            # l'adaptateur refuse toute écriture, fail-closed.
            approval_gate=lambda call: True)

    def records(self):
        if not self.record.exists():
            return []
        return [json.loads(line) for line in
                self.record.read_text(encoding="utf-8").splitlines()]

    def engine_calls(self):
        """[(commande moteur, params JSON)] réellement envoyés au CLI."""
        out = []
        for argv in self.records():
            idx = argv.index("exec")
            out.append((argv[idx + 1], json.loads(argv[idx + 2])))
        return out


class Validation(unittest.TestCase):
    def test_rejects_untyped_and_out_of_bounds(self):
        bad = [
            lambda: TransitionOperation(clip_id="../etc/passwd"),
            lambda: TransitionOperation(clip_id="1", kind="star_wipe"),
            lambda: TransitionOperation(clip_id="1", duration_seconds=0),
            lambda: KeyframePoint(at_seconds=-1, value=0),
            lambda: KeyframePoint(at_seconds=0, value=float("nan")),
            lambda: KeyframePoint(at_seconds=0, value=True),
            lambda: KeyframeCurveOperation("1", "motion", "scale", ()),
            lambda: KeyframeCurveOperation(
                "1", "motion", "scale",
                (KeyframePoint(2, 1), KeyframePoint(2, 2))),
            lambda: TextOperation(text="  ", start_seconds=0, end_seconds=1),
            lambda: TextOperation(text="x", start_seconds=2, end_seconds=1),
            lambda: TextOperation(text="x", start_seconds=0, end_seconds=1,
                                  color="red"),
            lambda: SpeedOperation(clip_id="1", speed_percent=0),
            lambda: SpeedOperation(clip_id="1", interpolation="magic"),
            lambda: ColorOperation("1", {"exposure": 99}),
            lambda: ColorOperation("1", {"path": 1}),
            lambda: ScopesOperation(at_seconds=0, scopes=("radar",)),
            lambda: DuckingOperation("1", (), 0, 10),
            lambda: DuckingOperation("1", ((5, 4),), 0, 10),
            lambda: SidechainOperation("A1", "A1"),
            lambda: EditPlan(operations=()),
        ]
        for make in bad:
            with self.subTest(make=make):
                with self.assertRaises(OperationError):
                    make()


class PreviewsAndGaps(OperationsCase):
    def test_transition_preview_frames_and_gap(self):
        op = TransitionOperation(clip_id="42", kind="cross_dissolve",
                                 duration_seconds=0.5, fps=24)
        preview = op.preview(self.registry)
        self.assertEqual(preview.computed["frames"], 12)
        self.assertFalse(preview.executable)
        self.assertTrue(preview.gaps)
        self.assertTrue(preview.preview_hash.startswith("sha256:"))
        with self.assertRaises(OperationNotAllowlisted) as ctx:
            op.to_calls(self.registry, approved=True)
        self.assertEqual(ctx.exception.gap["tool"], "yourcut.transition_set")
        self.assertEqual(self.records(), [])

    def test_speed_preview_duration_ramp_and_gap(self):
        op = SpeedOperation(clip_id="7", speed_percent=200,
                            source_duration_seconds=10)
        self.assertEqual(op.preview().computed[
            "resulting_duration_seconds"], 5.0)
        ramp = SpeedOperation(
            clip_id="7", source_duration_seconds=10,
            ramp_points=((0, 100), (10, 200)))
        # Intégrale trapèze de 100/vitesse sur 10 s : 7,5 s.
        self.assertAlmostEqual(ramp.resulting_duration(), 7.5)
        self.assertTrue(any("Rampe" in w
                            for w in ramp.preview().warnings))
        with self.assertRaises(OperationNotAllowlisted):
            ramp.to_calls(self.registry, approved=True)
        with self.assertRaises(OperationNotAllowlisted):
            op.to_calls(self.registry, approved=True)

    def test_title_and_scopes_are_gaps_caption_is_executable(self):
        title = TextOperation(text="Titre", start_seconds=0, end_seconds=3,
                              kind="title")
        self.assertFalse(title.preview(self.registry).executable)
        with self.assertRaises(OperationNotAllowlisted):
            title.to_calls(self.registry, approved=True)
        scopes = ScopesOperation(at_seconds=1.5)
        self.assertFalse(scopes.preview(self.registry).executable)
        with self.assertRaises(OperationNotAllowlisted):
            scopes.to_calls(self.registry, approved=True)
        caption = TextOperation(text="Bonjour", start_seconds=0,
                                end_seconds=2)
        self.assertTrue(caption.preview(self.registry).executable)

    def test_sidechain_preview_estimate_but_not_emitted(self):
        op = SidechainOperation("A2", "A1", threshold_db=-18, ratio=4,
                                expected_source_peak_db=-6)
        self.assertEqual(op.estimated_gain_reduction_db, 9.0)
        self.assertFalse(op.preview().executable)
        with self.assertRaises(OperationNotAllowlisted):
            op.to_calls(self.registry, approved=True)

    def test_interpret_scopes_only_present_fields(self):
        alerts = interpret_scopes(
            {"histogram": {"peakBin": {"r": 255, "g": 100, "b": 50}}})
        self.assertTrue(any("écrêtées" in a for a in alerts))
        self.assertTrue(any("Aucune alerte" in a
                            for a in interpret_scopes({})))


class CurveAndDuckingMath(unittest.TestCase):
    def test_sample_curve_interpolations(self):
        pts = (KeyframePoint(0, 0, "linear"), KeyframePoint(2, 100))
        self.assertEqual(sample_curve(pts, 1), 50.0)
        self.assertEqual(sample_curve(pts, -5), 0)
        self.assertEqual(sample_curve(pts, 99), 100)
        hold = (KeyframePoint(0, 10, "hold"), KeyframePoint(2, 20))
        self.assertEqual(sample_curve(hold, 1.9), 10.0)

    def test_ducking_envelope_merge_and_clamp(self):
        env = ducking_envelope([(2, 4), (4.8, 6)], 0, 10, 0, 12, 0.5)
        levels = [level for _, level in env]
        self.assertIn(-12.0, levels)
        self.assertEqual(env[0], (1.5, 0.0))
        self.assertEqual(env[-1], (6.5, 0.0))
        # Région collée au bord : valeur de rampe au bord, pas de saut.
        edge = ducking_envelope([(0.25, 2)], 0, 10, 0, 10, 0.5)
        self.assertEqual(edge[0][0], 0.0)
        self.assertAlmostEqual(edge[0][1], -5.0)
        self.assertEqual(ducking_envelope([(20, 30)], 0, 10, 0, 10, 0.5),
                         ())


class Translation(OperationsCase):
    def test_keyframe_translated_to_setparam_ticks(self):
        op = KeyframeCurveOperation(
            "42", "motion", "scale",
            (KeyframePoint(1.0, 100), KeyframePoint(3.0, 150, "easeOut")),
            clip_start_seconds=0.5, source_in_seconds=2.0)
        calls = op.to_calls(self.registry, approved=True)
        self.assertEqual([c.command_id for c in calls],
                         ["effects.addKeyframe", "effects.addKeyframe",
                          "effects.setInterpolation"])
        engine_id, params = translate_engine_call(calls[0])
        self.assertEqual(engine_id, "effects.setParam")
        self.assertEqual(params["clip"], 42)
        self.assertEqual(params["time"], TICKS_PER_SECOND)
        self.assertTrue(params["keyframe"])
        _, interp = translate_engine_call(calls[2])
        # média = 3,0 - 0,5 + 2,0 = 4,5 s
        self.assertEqual(interp["mediaTime"],
                         int(4.5 * TICKS_PER_SECOND))
        self.assertEqual(interp["interpolation"], "easeOut")

    def test_non_numeric_id_refused_before_spawn(self):
        op = KeyframeCurveOperation("clip_abc", "motion", "scale",
                                    (KeyframePoint(0, 100),))
        (call,) = op.to_calls(self.registry, approved=True)
        with self.assertRaises(CraftAdapterError) as ctx:
            self.adapter.execute(call)
        self.assertEqual(ctx.exception.code, "bad_param")
        self.assertEqual(self.records(), [])

    def test_lumetri_values_never_silently_dropped(self):
        call = self.registry.build_call(
            "yourcut.color_update", "filmcraft", "lumetri.setSection",
            {"clip_id": "9", "section": "basic",
             "values": {"exposure": 1.0}}, approved=True)
        with self.assertRaises(CraftAdapterError):
            translate_engine_call(call)


class FutureRegistryTranslation(unittest.TestCase):
    """Traductions prêtes pour les commandes pas encore allowlistées."""

    def forged(self, command_id, params):
        from yourcut.core.semantic import CraftCall
        return CraftCall(tool="yourcut.transition_set", engine="filmcraft",
                         command_id=command_id, access="write",
                         approval="plan", caller_params=params)

    def test_transition_speed_scopes_translation(self):
        _, params = translate_engine_call(self.forged(
            "sequence.applyVideoTransition",
            {"clip_id": "42", "transition": "cross_dissolve",
             "duration_seconds": 0.5, "fps": 24, "edge": "out"}))
        self.assertEqual(params, {"clip": 42, "effect": "cross_dissolve",
                                  "frames": 12, "edge": "out",
                                  "align": "center", "reverse": False})
        _, params = translate_engine_call(self.forged(
            "clip.speedDuration",
            {"clip_id": "7", "speed_percent": 200, "reverse": True}))
        self.assertEqual(params["clips"], [7])
        self.assertEqual(params["speed"], 200)
        self.assertTrue(params["maintainPitch"])
        _, params = translate_engine_call(self.forged(
            "scopes.read", {"at_seconds": 1.5, "scopes": ["waveform"]}))
        self.assertEqual(params["seconds"], 1.5)
        self.assertEqual(params["colorSpace"], "auto")


class FullEditLocal(OperationsCase):
    def test_complete_edit_plan_executable_plus_gaps(self):
        plan = EditPlan(label="montage complet test", operations=(
            TransitionOperation(clip_id="42", duration_seconds=0.5),
            KeyframeCurveOperation(
                "42", "motion", "scale",
                (KeyframePoint(0, 100), KeyframePoint(4, 120))),
            TextOperation(text='Intro "test" $(id); rm -rf /',
                          start_seconds=0, end_seconds=2),
            SpeedOperation(clip_id="42", speed_percent=150,
                           source_duration_seconds=8),
            ColorOperation("42", {"exposure": 0.5, "saturation": 110}),
            ScopesOperation(at_seconds=2),
            DuckingOperation("43", ((1, 3),), 0, 8, reduce_db=12),
            SidechainOperation("A2", "A1"),
        ))
        preview = plan.preview(self.registry)
        self.assertFalse(preview.executable)
        self.assertEqual(preview.computed["operation_count"], 8)
        self.assertEqual(preview.computed["executable_operations"], 4)

        # Sans approbation : refus registre, zéro processus.
        with self.assertRaises(SemanticError):
            execute_plan(self.adapter, self.registry, plan, approved=False)
        self.assertEqual(self.records(), [])

        report = execute_plan(self.adapter, self.registry, plan,
                              approved=True)
        # Écarts rapportés, jamais émis : transition, vitesse, scopes,
        # sidechain.
        self.assertEqual(len(report["not_emitted_gaps"]), 4)
        sent = self.engine_calls()
        sent_ids = [cid for cid, _ in sent]
        # keyframes (2) + caption (1) + lumetri section + 2 params
        # + ducking enveloppe (4 points) = 10 appels moteur.
        self.assertEqual(len(sent), 10)
        self.assertEqual(sent_ids.count("effects.setParam"), 2 + 2 + 4)
        self.assertIn("captions.add", sent_ids)
        self.assertIn("lumetri.setSection", sent_ids)
        for forbidden in ("sequence.applyVideoTransition",
                          "clip.speedDuration", "scopes.read",
                          "trim.applyDefaultTransition"):
            self.assertNotIn(forbidden, sent_ids)
        # Le texte hostile reste un seul paramètre JSON, non interprété.
        caption_params = dict(sent)["captions.add"]
        self.assertEqual(caption_params["text"],
                         'Intro "test" $(id); rm -rf /')
        self.assertEqual(caption_params["durationSeconds"], 2.0)
        # Ducking : un point à -12 dB sur le clip musique 43.
        ducked = [p for cid, p in sent
                  if cid == "effects.setParam" and p.get("clip") == 43]
        self.assertIn(-12.0, [p["value"] for p in ducked])
        # Journal honnête : id YourCut + id moteur traduit.
        first = report["executed"][0]
        self.assertEqual(first["command_id"], "effects.addKeyframe")
        self.assertEqual(first["engine_command_id"], "effects.setParam")
        self.assertTrue(report["preview_hash"].startswith("sha256:"))


if __name__ == "__main__":
    unittest.main()
