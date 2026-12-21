import unittest
from .scene3d import (validate_scale, validate_material, validate_texture,
                     validate_light, validate_camera, validate_render_features,
                     validate_scene_plan)


class TestScene3d(unittest.TestCase):
    def test_scale_and_uniform_lock(self):
        self.assertEqual(validate_scale([2, 2, 2], True)["volume_factor"], 8.0)
        with self.assertRaises(ValueError):
            validate_scale([2, 1, 1], True)
        with self.assertRaises(ValueError):
            validate_scale([0, 1, 1])

    def test_material_bounds_and_unknown(self):
        m = validate_material({"material_id": "royal", "metallic": 0.35,
                               "roughness": 0.3, "ior": 1.5})
        self.assertEqual(m["ior"], 1.5)
        with self.assertRaises(ValueError):
            validate_material({"material_id": "x", "roughness": 2})
        with self.assertRaises(ValueError):
            validate_material({"material_id": "x", "script": "evil"})

    def test_texture_asset_id_only_and_colorspace(self):
        t = validate_texture({"asset_id": "tex1", "material_id": "royal",
                              "slot": "normal"})
        self.assertEqual(t["color_space"], "linear")
        with self.assertRaises(ValueError):
            validate_texture({"asset_id": "../etc/passwd", "material_id": "m",
                              "slot": "base_color"})

    def test_light_camera_dof(self):
        self.assertTrue(validate_light({"light_id": "key", "kind": "area"})["cast_shadow"])
        cam = validate_camera({"camera_id": "cam1", "dof_enabled": True, "f_stop": 1.8})
        self.assertGreater(cam["coc_estimate_mm_at_2x_focus"], 0)
        with self.assertRaises(ValueError):
            validate_light({"light_id": "k", "kind": "laser"})

    def test_render_features(self):
        f = validate_render_features({"refraction": True, "shadow_map_size": 4096})
        self.assertTrue(f["refraction"])
        with self.assertRaises(ValueError):
            validate_render_features({"shadow_map_size": 1234})

    def test_full_plan(self):
        plan = validate_scene_plan({
            "objects": [{"object_id": "title", "asset_id": "mesh1",
                         "scale": [1.5, 1.5, 1.5], "uniform_lock": True,
                         "material_id": "royal"}],
            "materials": [{"material_id": "royal"}],
            "textures": [{"asset_id": "tex1", "material_id": "royal",
                          "slot": "base_color"}],
            "lights": [{"light_id": "key", "kind": "spot"}],
            "cameras": [{"camera_id": "cam1", "dof_enabled": True}],
            "render_features": {"dynamic_shadows": True, "reflections": True},
        })
        self.assertEqual(plan["textures"][0]["color_space"], "srgb")
        self.assertEqual(plan["objects"][0]["volume_factor"], 3.375)


if __name__ == "__main__":
    unittest.main()
