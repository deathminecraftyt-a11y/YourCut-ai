# YourCut template: title-3d-alpha v1 (original code, no Blender source).
# Executed ONLY by Blender as a separate process:
#   blender --background --factory-startup --disable-autoexec \
#           --python title_3d_alpha_v1.py -- <params.json> <output_dir>
# It reads bounded JSON parameters, builds an extruded 3D title and renders
# a transparent (alpha) PNG sequence with Cycles CPU. It never opens a
# .blend file and never executes parameter content as code.
import json
import math
import sys
from pathlib import Path

import bpy

EXPECTED_KEYS = {"title", "subtitle", "face_rgb", "accent_rgb",
                 "on_face_rgb", "width", "height", "frames", "fps"}


def fail(message):
    raise SystemExit(f"yourcut template error: {message}")


def load_params():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(argv) != 2:
        fail("expected <params.json> <output_dir>")
    params_path, output_dir = Path(argv[0]), Path(argv[1])
    if params_path.name != "params.json" or not params_path.is_file():
        fail("params file not found")
    if not output_dir.is_dir():
        fail("output directory not found")
    with params_path.open("rb") as handle:
        raw = handle.read(64 * 1024 + 1)
    if len(raw) > 64 * 1024:
        fail("params file oversized")
    params = json.loads(raw.decode("utf-8"))
    if not isinstance(params, dict) or set(params) != EXPECTED_KEYS:
        fail("unexpected parameter keys")
    if not isinstance(params["title"], str) or not 1 <= len(params["title"]) <= 60:
        fail("invalid title")
    if not isinstance(params["subtitle"], str) or len(params["subtitle"]) > 80:
        fail("invalid subtitle")
    for key in ("face_rgb", "accent_rgb", "on_face_rgb"):
        rgb = params[key]
        if (not isinstance(rgb, list) or len(rgb) != 3 or any(
                not isinstance(v, (int, float)) or isinstance(v, bool)
                or not 0.0 <= v <= 1.0 for v in rgb)):
            fail(f"invalid {key}")
    if params["width"] not in (320, 640, 1080, 1280, 1920):
        fail("invalid width")
    if params["height"] not in (180, 360, 720, 1080, 1920):
        fail("invalid height")
    if not isinstance(params["frames"], int) or not 1 <= params["frames"] <= 240:
        fail("invalid frames")
    if params["fps"] not in (24, 25, 30, 60):
        fail("invalid fps")
    return params, output_dir


def make_material(name, rgb, metallic, roughness):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    bsdf = material.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    return material


def make_text(name, body, size, extrude, material, location):
    curve = bpy.data.curves.new(name, "FONT")
    curve.body = body
    curve.align_x = "CENTER"
    curve.align_y = "CENTER"
    curve.size = size
    curve.extrude = extrude
    curve.bevel_depth = min(0.02, extrude * 0.4)
    curve.bevel_resolution = 2
    obj = bpy.data.objects.new(name, curve)
    obj.location = location
    bpy.context.collection.objects.link(obj)
    curve.materials.append(material)
    return obj


def fit_width(obj, target_width):
    bpy.context.view_layer.update()
    width = obj.dimensions.x
    if width > 0:
        factor = min(1.0, target_width / width)
        obj.scale = (factor, factor, factor)


def main():
    params, output_dir = load_params()

    # Empty factory scene: drop the default cube/camera/light.
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    scene = bpy.context.scene
    world = bpy.data.worlds.new("YourCutWorld")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.35
    scene.world = world

    face = make_material("Face", params["face_rgb"], 0.35, 0.30)
    accent = make_material("Accent", params["accent_rgb"], 0.10, 0.45)

    group = bpy.data.objects.new("TitleGroup", None)
    bpy.context.collection.objects.link(group)

    aspect = params["width"] / params["height"]
    title = make_text("Title", params["title"], 1.15, 0.09, face, (0, 0.25, 0))
    fit_width(title, 6.4 * min(1.0, aspect / 1.7))
    title.parent = group
    if params["subtitle"]:
        subtitle = make_text("Subtitle", params["subtitle"], 0.42, 0.03,
                             accent, (0, -0.95, 0))
        fit_width(subtitle, 5.6 * min(1.0, aspect / 1.7))
        subtitle.parent = group

    camera_data = bpy.data.cameras.new("Camera")
    camera_data.lens = 42
    camera = bpy.data.objects.new("Camera", camera_data)
    camera.location = (0, 0, 11)
    bpy.context.collection.objects.link(camera)
    scene.camera = camera

    for name, location, energy, size in (
            ("Key", (-4, 3, 6), 900, 5), ("Fill", (4, -2, 5), 350, 6)):
        light_data = bpy.data.lights.new(name, "AREA")
        light_data.energy = energy
        light_data.shape = "DISK"
        light_data.size = size
        light = bpy.data.objects.new(name, light_data)
        light.location = location
        light.rotation_euler = (math.radians(65), 0, math.radians(-25))
        bpy.context.collection.objects.link(light)

    frames = params["frames"]
    # Swing in from a three-quarter view, settle facing camera, gentle hold.
    poses = [(1, -0.55, 0.78, -0.25),
             (max(1, frames * 2 // 3), 0.0, 1.0, 0.0),
             (frames, 0.06, 1.02, 0.0)]
    seen = set()
    for frame, rot_y, scale, y in poses:
        if frame in seen:
            continue
        seen.add(frame)
        group.rotation_euler = (0, rot_y, 0)
        group.scale = (scale, scale, scale)
        group.location = (0, y, 0)
        group.keyframe_insert(data_path="rotation_euler", frame=frame)
        group.keyframe_insert(data_path="scale", frame=frame)
        group.keyframe_insert(data_path="location", frame=frame)

    scene.frame_start = 1
    scene.frame_end = frames
    scene.render.fps = params["fps"]
    scene.render.engine = "CYCLES"          # CPU: EEVEE needs a GPU/GL
    scene.cycles.device = "CPU"
    scene.cycles.samples = 64
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.05
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 3
    scene.render.resolution_x = params["width"]
    scene.render.resolution_y = params["height"]
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True    # alpha overlay, no background
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.view_settings.view_transform = "Standard"
    scene.render.filepath = str(output_dir / "frame_####.png")
    scene.render.use_file_extension = True

    bpy.ops.render.render(animation=True)
    print(f"YOURCUT_RENDER_OK template=title-3d-alpha frames={frames}")


main()
