"""Tests des Voronoi3D-Add-ons. Laufen nur, wenn das Modul ``bpy`` verfügbar ist.

    pip install bpy
    pytest tests/blender
"""

import sys
from pathlib import Path

import numpy as np
import pytest

bpy = pytest.importorskip("bpy")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "blender"))

import printcore  # noqa: E402
import voronoi3d  # noqa: E402
import voronoi3d_blender  # noqa: E402
from voronoi3d_blender import live, operators  # noqa: E402
from voronoi3d_blender import scene as vscene  # noqa: E402
from voronoi3d_blender.convert import document_to_settings, settings_to_document  # noqa: E402


def small_document() -> voronoi3d.VoronoiDocument:
    """A5 mit großen Zellen und vier Ebenen: schnell genug für Tests."""
    doc = voronoi3d.VoronoiDocument(title="Test", seed=7)
    doc.output = voronoi3d.OutputParams(paper="A5", dpi=72, render_samples=4)
    doc.points.min_distance_mm = 25.0
    doc.layers = doc.layers[:4]
    return doc


@pytest.fixture(scope="module", autouse=True)
def addon():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    voronoi3d_blender.register()
    yield
    voronoi3d_blender.unregister()


@pytest.fixture
def settings():
    s = bpy.context.scene.voronoi3d
    operators.load_into_settings(bpy.context, small_document())
    return s


def _plates():
    return [o for o in bpy.data.objects if o.name.startswith(vscene.LAYER_PREFIX)]


def test_scene_has_one_plate_per_layer_and_shared_parts(settings):
    assert settings.last_error == ""
    assert "Zellen" in settings.info and "Löcher" in settings.info
    assert [o.name for o in sorted(_plates(), key=lambda o: o.name)] == [
        vscene.layer_name(i) for i in range(4)]
    assert bpy.context.scene.camera.name == vscene.CAMERA_NAME
    for name in (vscene.KEY_NAME, vscene.FILL_NAME):
        light = bpy.data.objects[name]
        assert light.data.type == "SUN" and light.visible_camera is False
    assert bpy.data.objects[vscene.FRAME_NAME].hide_render
    r = bpy.context.scene.render
    assert (r.resolution_x, r.resolution_y) == small_document().output.pixels
    assert r.resolution_percentage == settings.preview_percent


def test_plates_have_core_geometry_in_metres(settings):
    doc = settings_to_document(settings)
    geo = voronoi3d.build_geometry(doc)
    for layer, obj in zip(geo.layers, sorted(_plates(), key=lambda o: o.name)):
        assert len(obj.data.vertices) == len(layer.mesh.vertices)
        assert len(obj.data.polygons) == len(layer.mesh.faces)
        co = np.empty(len(obj.data.vertices) * 3, dtype=np.float32)
        obj.data.vertices.foreach_get("co", co)
        np.testing.assert_allclose(co.reshape(-1, 3), layer.mesh.vertices * vscene.MM,
                                   atol=1e-6)


def test_color_change_keeps_mesh_shape_change_rebuilds(settings):
    obj = bpy.data.objects[vscene.layer_name(2)]
    key = obj.data["voronoi3d_geometry"]
    settings.layers[2].color = (1.0, 0.0, 0.0)
    assert obj.data["voronoi3d_geometry"] == key
    bsdf = obj.material_slots[0].material.node_tree.nodes["Principled BSDF"]
    assert tuple(bsdf.inputs["Base Color"].default_value)[:3] == pytest.approx((1, 0, 0))

    before = len(obj.data.vertices)
    settings.layers[2].web_mm = 1.5
    assert obj.data["voronoi3d_geometry"] != key
    assert len(obj.data.vertices) != before


def test_invalid_value_shows_error_and_keeps_scene(settings):
    before = len(bpy.data.objects[vscene.layer_name(1)].data.vertices)
    settings.layers[1].web_mm = 0.0  # Löcher würden sich berühren
    assert "layers[1].web_mm" in settings.last_error
    assert len(bpy.data.objects[vscene.layer_name(1)].data.vertices) == before
    settings.layers[1].web_mm = 4.0
    assert settings.last_error == ""


def test_settings_roundtrip_matches_file_format(settings):
    assert settings_to_document(settings).to_dict() == small_document().to_dict()

    changed = voronoi3d.from_json(voronoi3d.to_json(small_document()))
    changed.layers[2].material = "felt"
    changed.layers[2].roughness = 0.7  # nicht der Standard des Materials
    changed.layers[3].cells = "split"
    changed.layers[1].hole_choice = "own"
    changed.layers[2].shift_mm = [6.5, -3.0]
    changed.stack.bevel_mm = 0.0
    changed.vector.style = "cut"
    changed.output.paper = "custom"
    changed.output.width_mm, changed.output.height_mm = 300.0, 400.0
    with live.suspended():
        document_to_settings(changed, settings)
    assert settings_to_document(settings).to_dict() == changed.to_dict()


def test_shift_rebuilds_only_that_layer_shape(settings):
    obj = bpy.data.objects[vscene.layer_name(2)]
    key = obj.data["voronoi3d_geometry"]
    settings.layers[2].shift_mm = (5.0, 0.0)
    assert settings.last_error == ""
    assert obj.data["voronoi3d_geometry"] != key
    doc = settings_to_document(settings)
    assert doc.layers[2].shift_mm == [5.0, 0.0]
    settings.layers[2].cells = "split"
    assert "layers[2].shift_mm" in settings.last_error


def test_material_change_sets_typical_values(settings):
    item = settings.layers[1]
    item.material = "metal"
    assert (item.metallic, item.roughness) == pytest.approx((1.0, 0.3))
    mat = bpy.data.objects[vscene.layer_name(1)].material_slots[0].material
    assert mat.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value == 1.0
    item.material = "wood"
    assert any(n.bl_idname == "ShaderNodeTexWave" for n in mat.node_tree.nodes)


def test_bevel_modifier_follows_parameter(settings):
    obj = bpy.data.objects[vscene.layer_name(1)]
    mod = obj.modifiers[vscene.BEVEL_NAME]
    assert mod.width == pytest.approx(settings.bevel_mm * vscene.MM)
    settings.bevel_mm = 0.0
    assert vscene.BEVEL_NAME not in obj.modifiers
    settings.bevel_mm = 0.3
    assert obj.modifiers[vscene.BEVEL_NAME].width == pytest.approx(0.3 * vscene.MM)


def test_layer_operators(settings):
    settings.active_layer = 1
    assert bpy.ops.voronoi3d.layer_add() == {"FINISHED"}
    assert len(settings.layers) == 5 and settings.active_layer == 2
    assert settings.layers[2].web_mm == settings.layers[1].web_mm  # Kopie der aktiven
    assert len(_plates()) == 5

    name = settings.layers[2].name
    assert bpy.ops.voronoi3d.layer_move(direction="UP") == {"FINISHED"}
    assert settings.layers[3].name == name and settings.active_layer == 3

    assert bpy.ops.voronoi3d.layer_remove() == {"FINISHED"}
    assert bpy.ops.voronoi3d.layer_remove() == {"FINISHED"}
    assert len(settings.layers) == 3
    assert sorted(o.name for o in _plates()) == [vscene.layer_name(i) for i in range(3)]
    assert vscene.layer_name(3) not in bpy.data.meshes


def test_top_view_frames_the_sheet(settings):
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector

    scene = bpy.context.scene
    doc = settings_to_document(settings)
    w, h = (v * vscene.MM for v in doc.output.size_mm)
    top = doc.stack.z_bottom(len(doc.layers) - 1) * vscene.MM
    corners = [(0, 0), (w, 0), (w, h), (0, h)]
    view = np.array([world_to_camera_view(scene, scene.camera, Vector((x, y, top)))[:2]
                     for x, y in corners])
    # Blattecken in den Bildecken (bis auf das Runden auf ganze Pixel),
    # oben im Bild ist oben auf dem Blatt
    one_pixel = 1.0 / min(doc.output.pixels)
    np.testing.assert_allclose(view, [(0, 0), (1, 0), (1, 1), (0, 1)], atol=one_pixel)


def test_load_and_save_operators(settings, tmp_path):
    path = tmp_path / "motiv.json"
    assert bpy.ops.voronoi3d.save(filepath=str(path)) == {"FINISHED"}
    saved = voronoi3d.load_document(path)
    assert saved.created and saved.generator.name == "voronoi3d"

    saved.title = "Geladen"
    saved.layers = saved.layers[:2]
    voronoi3d.save_document(saved, path)
    assert bpy.ops.voronoi3d.load(filepath=str(path)) == {"FINISHED"}
    assert settings.title == "Geladen" and len(settings.layers) == 2
    assert len(_plates()) == 2


@pytest.mark.parametrize("file_kind", ["png8", "tiff16"])
def test_export_writes_image_params_and_preview(settings, tmp_path, file_kind):
    doc = settings_to_document(settings)
    doc.output.file = file_kind
    doc.output.dpi = 20  # kleines Probebild
    doc.layers[-1].color = "#ffffff"
    paths = vscene.export_document(doc, tmp_path, bpy.context.scene, use_gpu=False)
    for path in paths.values():
        assert path.exists() and path.stat().st_size > 0
    restored = voronoi3d.load_document(paths["params"])
    assert restored.to_dict()["layers"] == doc.to_dict()["layers"]
    # Die Parameter stehen auch im Bild selbst (PNG: iTXt, TIFF: ImageDescription).
    assert voronoi3d.load_document(paths["image"]).to_dict()["layers"] == \
        doc.to_dict()["layers"]
    if file_kind == "tiff16":
        assert printcore.read_tiff_dpi(paths["image"]) == (20, 20)
    img = bpy.data.images.load(str(paths["image"]))
    assert tuple(img.size) == doc.output.pixels
    pixels = np.array(img.pixels[:]).reshape(-1, 4)[:, :3]
    bpy.data.images.remove(img)
    # Belichtung: die oberste, weiße Ebene ist hell, aber nicht ausgefressen
    # (Werte linear, wie Blender sie lädt).
    assert 0.5 < np.median(pixels) < 0.98


def test_vector_export(settings, tmp_path):
    settings.vector_style = "cut"
    settings.vector_one_file_per_layer = True
    settings.export_dir = str(tmp_path)
    settings.vector_format = "svg"
    assert bpy.ops.voronoi3d.export_vector() == {"FINISHED"}
    svgs = sorted(tmp_path.glob("*.svg"))
    assert len(svgs) == 4
    doc = voronoi3d.load_document(svgs[0])
    assert doc.vector.style == "cut" and doc.vector.one_file_per_layer
    assert len(list(tmp_path.glob("*.json"))) == 1


def test_render_script_picks_the_generator(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import render

    path = voronoi3d.save_document(small_document(), tmp_path / "v.json")
    generator, _, doc = render._load(path)
    assert generator == "voronoi3d" and doc.title == "Test"


def test_density_image_from_panel(settings, tmp_path):
    import struct
    import zlib

    def png(path, value):
        raw = b"".join(b"\x00" + bytes([0] * 8 + [value] * 8) for _ in range(4))

        def chunk(kind, body):
            return (struct.pack(">I", len(body)) + kind + body
                    + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF))

        path.write_bytes(b"\x89PNG\r\n\x1a\n"
                         + chunk(b"IHDR", struct.pack(">IIBBBBB", 16, 4, 8, 0, 0, 0, 0))
                         + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

    image = tmp_path / "dichte.png"
    png(image, 255)
    cells_before = len(vscene.geometry(settings_to_document(settings)).layers[0].outline.cells)
    settings.min_distance_mm = 12.0
    settings.density_image = str(image)
    settings.density_mode = "image"
    settings.density_range = 3.0
    assert settings.last_error == ""
    doc = settings_to_document(settings)
    assert doc.density.mode == "image" and doc.density.image == str(image)
    assert doc.density.range == 3.0
    geo = vscene.geometry(doc)
    assert len(geo.layers[0].outline.cells) != cells_before

    # Bild ändern (neue Änderungszeit) baut neu, ohne dass sich ein Regler ändert
    import os
    import time

    png(image, 0)
    os.utime(image, ns=(time.time_ns() + 10**9, time.time_ns() + 10**9))
    assert vscene.geometry(doc) is not geo

    settings.density_image = str(tmp_path / "fehlt.png")
    assert "density.image" in settings.last_error


def test_density_modes_roundtrip(settings):
    settings.density_mode = "noise"
    settings.density_scale_mm = 80.0
    settings.density_invert = True
    settings.density_center = (0.25, 0.75)
    assert settings.last_error == ""
    doc = settings_to_document(settings)
    assert (doc.density.mode, doc.density.scale_mm, doc.density.invert) == ("noise", 80.0, True)
    assert doc.density.center == [0.25, 0.75]
    doc.density.mode = "spots"
    doc.animation.breathe = 0.3
    doc.animation.drift_mm = 4.0
    operators.load_into_settings(bpy.context, doc)
    again = settings_to_document(settings)
    assert again.density.to_dict() == doc.density.to_dict()
    assert again.animation.to_dict() == doc.animation.to_dict()


def _animated_document():
    doc = small_document()
    doc.density.mode = "noise"
    doc.density.scale_mm = 60.0
    a = doc.animation
    a.width_px, a.height_px, a.fps, a.duration_s = 64, 48, 4, 2.0
    a.render_samples = 1
    a.density_move, a.breathe = 0.2, 0.4
    return doc


def test_animation_changes_plates_per_frame(settings):
    scene = bpy.context.scene
    vscene.setup_animation(_animated_document(), scene, use_gpu=None)
    assert vscene.ANIM_KEY in scene
    assert (scene.frame_start, scene.frame_end) == (1, 8)
    assert (scene.render.resolution_x, scene.render.resolution_y) == (64, 48)
    plate = bpy.data.objects[vscene.layer_name(1)]
    first = len(plate.data.vertices)
    counts = set()
    for frame in (1, 3, 5, 7):
        scene.frame_set(frame)
        counts.add(len(plate.data.vertices))
    assert len(counts) > 1 or first not in counts

    # ein Regler kehrt zum Standbild zurück
    settings.seed = settings.seed + 1
    assert vscene.ANIM_KEY not in scene
    assert settings.last_error == ""


def test_export_video_png_frames(tmp_path):
    scene = bpy.context.scene
    doc = _animated_document()
    doc.animation.file = "png"
    paths = vscene.export_video(doc, tmp_path, scene, use_gpu=False, frame_end=2)
    frames = sorted(paths["frames"].glob("bild_*.png"))
    assert [f.name for f in frames] == ["bild_0001.png", "bild_0002.png"]
    assert voronoi3d.load_document(paths["params"]).animation.file == "png"
