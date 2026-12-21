import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.blender import (TEMPLATES, BlenderEngine, BlenderJob,
                                     TemplateError, find_blender, get_template)
from yourcut.engines.blender.templates import (TEMPLATES_DIR,
                                               audit_template_source,
                                               verify_template)

BLENDER_BIN = find_blender()


class ValidationTests(unittest.TestCase):
    def test_unknown_template_refused(self):
        for bad in ("rm-rf", "../../etc/passwd", "/tmp/evil.py",
                    "title_3d_alpha_v1.py", "scene.blend", ""):
            with self.assertRaises(TemplateError):
                get_template(bad)

    def test_job_bounds(self):
        base = dict(template_id="title-3d-alpha", title="YourCut",
                    output_name="titre")
        for override in ({"title": ""}, {"title": "x" * 61},
                         {"title": "a\nb"}, {"title": "a\u202eb"},
                         {"subtitle": "x" * 81},
                         {"palette_id": "#ff0000"},
                         {"resolution_id": "9999p"},
                         {"frames": 0}, {"frames": 241}, {"frames": True},
                         {"fps": 12}, {"output_name": "../evil"},
                         {"output_name": "a/b"}, {"output_name": "CON"}):
            with self.assertRaises(ValueError, msg=str(override)):
                BlenderJob(**{**base, **override})

    def test_params_are_resolved_values_not_ids(self):
        params = BlenderJob("title-3d-alpha", "Titre", "out").params()
        self.assertEqual((params["width"], params["height"]), (1280, 720))
        self.assertEqual(len(params["face_rgb"]), 3)
        self.assertNotIn("palette_id", params)
        self.assertNotIn("template_id", params)


class TemplateIntegrityTests(unittest.TestCase):
    def test_every_template_hash_and_audit(self):
        self.assertGreaterEqual(len(TEMPLATES), 2)
        for template in TEMPLATES.values():
            path = verify_template(template)  # hash + AST audit + confinement
            self.assertTrue(path.is_relative_to(TEMPLATES_DIR.resolve()))
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(digest, template.sha256)
            self.assertGreaterEqual(template.version, 1)

    def test_audit_rejects_free_code_escape_hatches(self):
        for source in ("import os\nos.system('id')\n",
                       "import subprocess\n",
                       "eval('1+1')\n",
                       "import bpy\nbpy.ops.wm.open_mainfile(filepath='x')\n",
                       "import bpy\nbpy.app.handlers.load_post.append(f)\n",
                       "x = 'scene.blend'\n",
                       "import socket\n"):
            with self.assertRaises(TemplateError, msg=source):
                audit_template_source(source)

    def test_audit_accepts_minimal_template_shape(self):
        audit_template_source(
            "import bpy, json, sys\nbpy.ops.render.render(animation=True)\n")


class LaunchShapeTests(unittest.TestCase):
    def test_build_args_is_template_only_autorun_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = BlenderEngine(tmp, blender_bin=BLENDER_BIN or "/bin/true")
            template = verify_template(get_template("title-3d-alpha"))
            args = engine.build_args(template, Path(tmp) / "params.json",
                                     Path(tmp) / "out")
            self.assertIn("--background", args)
            self.assertIn("--factory-startup", args)
            self.assertIn("--disable-autoexec", args)
            self.assertNotIn("--enable-autoexec", args)
            self.assertNotIn("--python-expr", args)
            self.assertNotIn("--python-text", args)
            self.assertNotIn("--python-console", args)
            self.assertFalse(any(a.endswith(".blend") for a in args))
            py_index = args.index("--python")
            self.assertEqual(args[py_index + 1], str(template))
            self.assertTrue(Path(args[py_index + 1]).is_relative_to(
                TEMPLATES_DIR.resolve()))
            # Only params + output dir travel after the separator.
            self.assertEqual(args[args.index("--") + 1:],
                             [str(Path(tmp) / "params.json"),
                              str(Path(tmp) / "out")])


@unittest.skipUnless(BLENDER_BIN, "Blender absent")
class RealRenderTests(unittest.TestCase):
    def test_version_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            version = BlenderEngine(tmp).version()
            print(f"\n[real] Blender {version} at {BLENDER_BIN}")
            self.assertRegex(version, r"^\d+\.\d+\.\d+$")

    def test_title_3d_alpha_light_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = BlenderEngine(Path(tmp) / "jobs", timeout_s=240)
            job = BlenderJob("title-3d-alpha", "YourCut", "titre",
                             subtitle="by Quantum",
                             resolution_id="preview-320x180", frames=2, fps=30)
            result = engine.run(job)
            print(f"\n[real] {result.template_id} v{result.template_version} "
                  f"Blender {result.blender_version}: {result.frames} frames "
                  f"{result.width}x{result.height} alpha "
                  f"{result.alpha_min}..{result.alpha_max} "
                  f"{result.size_bytes} o en {result.duration_ms} ms")
            self.assertEqual(result.frames, 2)
            self.assertEqual(len(result.frame_files), 2)
            self.assertLessEqual(result.alpha_min, 10)
            self.assertGreaterEqual(result.alpha_max, 200)
            for frame in result.frame_files:
                self.assertTrue(Path(frame).is_file())

    def test_lower_third_alpha_light_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = BlenderEngine(Path(tmp) / "jobs", timeout_s=240)
            job = BlenderJob("lower-third-alpha", "Nlox", "bandeau",
                             subtitle="Créateur de Quantum",
                             resolution_id="preview-320x180", frames=2, fps=30)
            result = engine.run(job)
            print(f"\n[real] {result.template_id} v{result.template_version}: "
                  f"{result.frames} frames alpha "
                  f"{result.alpha_min}..{result.alpha_max} "
                  f"en {result.duration_ms} ms")
            self.assertEqual(result.frames, 2)
            self.assertLessEqual(result.alpha_min, 10)
            self.assertGreaterEqual(result.alpha_max, 200)


if __name__ == "__main__":
    unittest.main()
