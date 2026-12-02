"""Tests des Blender-Add-ons. Laufen nur, wenn das Modul ``bpy`` verfügbar ist.

Ausführen mit dem bpy-Paket von PyPI (passende Python-Version nötig):

    pip install bpy
    pytest tests/blender

Ohne ``bpy`` werden die Tests übersprungen.
"""

import math
import sys
from pathlib import Path

import numpy as np
import pytest

bpy = pytest.importorskip("bpy")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "blender"))

import printcore  # noqa: E402
import spiro3d  # noqa: E402
import spiro3d_blender  # noqa: E402
from spiro3d_blender import live, operators  # noqa: E402
from spiro3d_blender import scene as spiro_scene  # noqa: E402
from spiro3d_blender.convert import document_to_settings, settings_to_document  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def addon():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    spiro3d_blender.register()
    yield
    spiro3d_blender.unregister()


@pytest.fixture
def settings():
    s = bpy.context.scene.spiro3d
    operators.load_into_settings(bpy.context, operators.example_document())
    return s


def _vertex_count():
    return len(bpy.data.objects[spiro_scene.OBJECT_NAME].data.vertices)


def test_example_builds_preview_scene(settings):
    obj = bpy.data.objects.get(spiro_scene.OBJECT_NAME)
    assert obj is not None
    assert _vertex_count() == settings.preview_points * settings.segments
    assert "spiro_t" in obj.data.attributes
    assert bpy.context.scene.camera.name == spiro_scene.CAMERA_NAME
    for name in (spiro_scene.KEY_NAME, spiro_scene.FILL_NAME, spiro_scene.FLOOR_NAME):
        assert name in bpy.data.objects
    assert bpy.data.objects[spiro_scene.FLOOR_NAME].is_shadow_catcher
    r = bpy.context.scene.render
    assert (r.resolution_x, r.resolution_y) == (5953, 8419)
    assert r.resolution_percentage == settings.preview_percent


def test_slider_change_rebuilds_mesh(settings):
    settings.segments = 6
    assert _vertex_count() == settings.preview_points * 6
    settings.preview_points = 500
    assert _vertex_count() == 500 * 6


def test_invalid_fraction_shows_error_and_keeps_mesh(settings):
    before = _vertex_count()
    settings.circles[1].freq = "7/0"
    assert settings.last_error
    assert _vertex_count() == before
    settings.circles[1].freq = "-7/3"
    assert settings.last_error == ""


def test_settings_roundtrip_matches_file_format(settings):
    doc = settings_to_document(settings)
    reference = operators.example_document()
    assert doc.to_dict() == reference.to_dict()

    changed = spiro3d.from_json(spiro3d.to_json(doc))
    changed.body.profile = "band"
    changed.material.color = "#336699"
    changed.output.paper = "custom"
    changed.output.width_mm, changed.output.height_mm = 300.0, 400.0
    with live.suspended():
        document_to_settings(changed, settings)
    assert settings_to_document(settings).to_dict() == changed.to_dict()


def test_orthographic_camera_frames_object_with_margin(settings):
    settings.margin = 0.1
    cam = bpy.context.scene.camera
    obj = bpy.data.objects[spiro_scene.OBJECT_NAME]
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector

    step = max(1, _vertex_count() // 2000)
    co = [obj.matrix_world @ obj.data.vertices[i].co for i in range(0, _vertex_count(), step)]
    view = np.array([world_to_camera_view(bpy.context.scene, cam, p)[:2] for p in co])
    assert view.min() >= 0.09 and view.max() <= 0.91
    # Mindestens eine Seite nutzt den Platz bis zum Rand aus.
    extent = view.max(axis=0) - view.min(axis=0)
    assert extent.max() > 0.78


def test_load_and_save_operators(settings, tmp_path):
    path = tmp_path / "motiv.json"
    assert bpy.ops.spiro3d.save(filepath=str(path)) == {"FINISHED"}
    saved = spiro3d.load_document(path)
    assert saved.created and saved.generator.name == "spiro3d"

    saved.title = "Geladen"
    spiro3d.save_document(saved, path)
    assert bpy.ops.spiro3d.load(filepath=str(path)) == {"FINISHED"}
    assert settings.title == "Geladen"


@pytest.mark.parametrize("file_kind", ["png8", "tiff16"])
def test_export_writes_image_params_and_preview(settings, tmp_path, file_kind):
    doc = settings_to_document(settings)
    doc.output.file = file_kind
    doc.output.dpi = 30  # kleines Probebild
    doc.output.render_samples = 4
    doc.material.color_mode = "gradient"
    paths = spiro_scene.export_document(doc, tmp_path, bpy.context.scene, points=1500,
                                        use_gpu=False)
    for path in paths.values():
        assert path.exists() and path.stat().st_size > 0
    restored = spiro3d.load_document(paths["params"])
    assert restored.to_dict()["geometry"] == doc.to_dict()["geometry"]
    # Die Parameter stehen auch im Bild selbst (PNG: iTXt, TIFF: ImageDescription).
    assert spiro3d.load_document(paths["image"]).to_dict()["geometry"] == \
        doc.to_dict()["geometry"]
    if file_kind == "tiff16":
        assert printcore.read_tiff_dpi(paths["image"]) == (30, 30)
    img = bpy.data.images.load(str(paths["image"]))
    assert tuple(img.size) == doc.output.pixels
    bpy.data.images.remove(img)


def test_lights_are_invisible_to_camera(settings):
    for name in (spiro_scene.KEY_NAME, spiro_scene.FILL_NAME):
        assert bpy.data.objects[name].visible_camera is False


def test_rolling_mode_from_panel_and_file(settings, tmp_path):
    settings.geometry_mode = "rolling"
    assert settings.last_error == ""
    assert "Umläufe" in settings.info
    doc = settings_to_document(settings)
    assert isinstance(doc.geometry, spiro3d.RollingParams)
    assert doc.geometry.to_dict()["turns"] == "37/2"
    assert _vertex_count() == settings.preview_points * settings.segments

    settings.turns = "abc"
    assert settings.last_error
    settings.turns = "61/3"
    assert settings.info.startswith("3 Umläufe")

    settings.guide_type = "epicycles"
    doc = settings_to_document(settings)
    assert isinstance(doc.geometry.guide, spiro3d.EpicycleParams)

    knot = spiro3d.SpiroDocument(
        title="Knoten",
        geometry=spiro3d.RollingParams(guide=spiro3d.TorusKnot(3, 5, 1.0, 0.35), turns="61/3",
                                       pen=0.1, frame="frenet"),
    )
    path = spiro3d.save_document(knot, tmp_path / "knoten.json")
    assert bpy.ops.spiro3d.load(filepath=str(path)) == {"FINISHED"}
    assert settings.geometry_mode == "rolling" and settings.knot_q == 5
    assert settings_to_document(settings).geometry.to_dict() == knot.geometry.to_dict()
    # Zurück zu Modus D: die Kreisliste ist noch da.
    settings.geometry_mode = "epicycles"
    assert settings.last_error == ""


@pytest.mark.parametrize("camera_type", ["orthographic", "perspective"])
def test_vector_projection_matches_blender_camera(settings, camera_type):
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector
    from mathutils import Vector

    settings.camera_type = camera_type
    settings.azimuth_deg, settings.elevation_deg, settings.roll_deg = 40.0, 25.0, 12.0
    live.refresh(bpy.context, force=True)
    doc = settings_to_document(settings)
    geo = spiro3d.build_geometry(doc, points=settings.preview_points)
    proj = spiro3d.project(doc, geo.points, pad=doc.body.radius)
    w, h = proj.page_mm
    scene = bpy.context.scene
    cam = scene.camera
    idx = np.arange(0, len(geo.points), 97)
    blender = np.array([world_to_camera_view(scene, cam, Vector(geo.points[i].tolist()))[:2]
                        for i in idx])
    ours = np.stack([proj.xy[idx, 0] / w, 1.0 - proj.xy[idx, 1] / h], axis=1)
    # Blender passt am Netz ein, wir an Kurve plus Radius: kleine Abweichung erlaubt.
    assert np.abs(blender - ours).max() < 0.01


def test_vector_settings_roundtrip_and_export(settings, tmp_path):
    settings.vector_stroke_mm = 0.5
    settings.vector_order = "depth"
    settings.vector_points = 3000
    doc = settings_to_document(settings)
    assert doc.vector.stroke_mm == 0.5 and doc.vector.order == "depth"
    written = operators.export_vector_files(doc, tmp_path, "both")
    assert sorted(p.suffix for p in written) == [".json", ".pdf", ".svg"]
    for p in written:
        assert spiro3d.load_document(p).vector.order == "depth"
    settings.export_dir = str(tmp_path / "op")
    assert bpy.ops.spiro3d.export_vector() == {"FINISHED"}
    assert len(list((tmp_path / "op").glob("*.svg"))) == 1
    document_to_settings(spiro3d.load_document(written[0]), settings)
    assert settings.vector_stroke_mm == pytest.approx(0.5)


def _projected_inside(scene, obj, margin=0.0):
    """Alle Ecken (mit Modifiern und Drehung) im Kamerabild?"""
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector

    depsgraph = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(depsgraph)
    mesh = ev.to_mesh()
    try:
        mw = ev.matrix_world
        cam = scene.camera.evaluated_get(depsgraph)
        n = len(mesh.vertices)
        co = np.empty(n * 3, dtype=np.float32)
        mesh.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)[::50]
        pts = [world_to_camera_view(scene, cam, mw @ Vector(c.tolist())) for c in co]
    finally:
        ev.to_mesh_clear()
    if not pts:
        return 0, 0.5, 0.5, 0.5, 0.5
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    return n, min(xs), max(xs), min(ys), max(ys)


@pytest.mark.parametrize("orbit", ["object", "camera"])
def test_orbit_keeps_figure_in_frame(settings, orbit):
    doc = settings_to_document(settings)
    a = doc.animation
    a.orbit, a.duration_s, a.fps = orbit, 2.0, 12
    scene = bpy.context.scene
    obj = spiro_scene.setup_animation(doc, scene, points=1500, use_gpu=None)
    assert (scene.frame_start, scene.frame_end, scene.render.fps) == (1, 24, 12)
    assert (scene.render.resolution_x, scene.render.resolution_y) == (3840, 2160)
    lows, highs = [], []
    for frame in (1, 7, 13, 19, 24):
        scene.frame_set(frame)
        expected = math.radians(spiro3d.orbit_angle(a, frame))
        if orbit == "object":
            z = obj.matrix_world.to_euler().z
            assert math.cos(z - expected) == pytest.approx(1.0, abs=1e-6)
        _, x0, x1, y0, y1 = _projected_inside(scene, obj)
        lows.append(min(x0, y0))
        highs.append(max(x1, y1))
        assert 0.0 <= x0 and x1 <= 1.0 and 0.0 <= y0 and y1 <= 1.0
    # Ausschnitt nicht viel zu groß: in mindestens einer Lage nahe am Rand
    m = doc.camera.margin
    assert min(lows) < m + 0.05 or max(highs) > 1 - m - 0.05
    # Zurück zum Standbild: keine Schlüsselbilder mehr
    live.refresh(bpy.context, force=True)
    assert obj.animation_data is None or obj.animation_data.action is None
    assert scene.camera.animation_data is None or scene.camera.animation_data.action is None
    assert tuple(obj.rotation_euler) == (0.0, 0.0, 0.0)


def test_draw_modifier_grows_curve(settings):
    doc = settings_to_document(settings)
    a = doc.animation
    a.orbit, a.draw, a.duration_s, a.fps = "none", True, 2.0, 10
    a.draw_start_s, a.draw_end_s, a.draw_easing = 0.0, 1.9, "linear"
    scene = bpy.context.scene
    obj = spiro_scene.setup_animation(doc, scene, points=1500, use_gpu=None)
    counts = []
    for frame in (1, 6, 11, 20):
        scene.frame_set(frame)
        counts.append(_projected_inside(scene, obj)[0])
    assert counts[0] < counts[1] < counts[2] < counts[3]
    assert counts[3] == len(obj.data.vertices)
    live.refresh(bpy.context, force=True)
    assert spiro_scene.DRAW_MODIFIER not in obj.modifiers


def test_animation_settings_roundtrip(settings):
    settings.anim_orbit = "camera"
    settings.anim_orbit_deg = 90.0
    settings.anim_draw = True
    settings.anim_file = "png"
    doc = settings_to_document(settings)
    assert (doc.animation.orbit, doc.animation.orbit_deg, doc.animation.draw) == ("camera", 90.0, True)
    settings.anim_orbit = "object"
    document_to_settings(doc, settings)
    assert settings.anim_orbit == "camera" and settings.anim_file == "png"


@pytest.mark.parametrize("file_kind", ["png", "mp4"])
def test_export_video_small(settings, tmp_path, file_kind):
    doc = settings_to_document(settings)
    a = doc.animation
    a.width_px, a.height_px, a.fps, a.duration_s, a.file = 64, 36, 10, 1.0, file_kind
    a.draw = True
    paths = spiro_scene.export_video(doc, tmp_path, bpy.context.scene, samples=1, points=800,
                                     use_gpu=False, frame_end=3)
    assert spiro3d.load_document(paths["params"]).animation.file == file_kind
    if file_kind == "png":
        assert sorted(p.name for p in paths["frames"].iterdir()) == [
            "bild_0001.png", "bild_0002.png", "bild_0003.png"]
    else:
        data = paths["video"].read_bytes()
        assert len(data) > 500 and b"ftyp" in data[:64]


def _morph_settings(settings):
    target = spiro3d.load_document(ROOT / "examples" / "kleeblatt-spule.json").geometry
    settings.anim_morph_to = __import__("json").dumps(target.to_dict())
    settings.anim_morph = True
    return target


@pytest.mark.parametrize("orbit", ["object", "none"])
def test_morph_rebuilds_mesh_per_frame_and_stays_in_frame(settings, orbit):
    _morph_settings(settings)
    doc = settings_to_document(settings)
    a = doc.animation
    a.orbit, a.duration_s, a.fps = orbit, 2.0, 10
    a.morph_start_s, a.morph_end_s, a.morph_easing = 0.0, 1.9, "linear"
    scene = bpy.context.scene
    obj = spiro_scene.setup_animation(doc, scene, points=1200, use_gpu=None)
    assert scene.render.use_lock_interface
    shapes = []
    for frame in (1, 10, 20):
        scene.frame_set(frame)
        co = np.empty(len(obj.data.vertices) * 3, dtype=np.float32)
        obj.data.vertices.foreach_get("co", co)
        shapes.append(co.reshape(-1, 3))
        _, x0, x1, y0, y1 = _projected_inside(scene, obj)
        assert 0.0 <= x0 and x1 <= 1.0 and 0.0 <= y0 and y1 <= 1.0
    assert all(len(s) == len(shapes[0]) for s in shapes)
    pair = spiro3d.morph_pair(spiro3d.video_document(doc), 1200)
    end = spiro3d.morph_geometry(doc, pair, 1.0).mesh.vertices
    np.testing.assert_allclose(shapes[2], end, atol=1e-4)
    mid = spiro3d.morph_geometry(doc, pair, spiro3d.morph_weight(a, 10)).mesh.vertices
    np.testing.assert_allclose(shapes[1], mid, atol=1e-4)
    # Standbild beendet das Morphen
    live.refresh(bpy.context, force=True)
    assert spiro_scene.MORPH_KEY not in scene
    n = len(obj.data.vertices)
    scene.frame_set(10)
    assert len(obj.data.vertices) == n


def test_morph_operators(settings):
    start = settings_to_document(settings).geometry.to_dict()
    assert bpy.ops.spiro3d.morph_target_current() == {"FINISHED"}
    assert settings.anim_morph and settings_to_document(settings).animation.morph_to == start
    target = _morph_settings(settings)
    assert bpy.ops.spiro3d.morph_swap() == {"FINISHED"}
    doc = settings_to_document(settings)
    assert doc.geometry.to_dict() == target.to_dict()
    assert doc.animation.morph_to == start


def test_export_video_with_morph(settings, tmp_path):
    _morph_settings(settings)
    doc = settings_to_document(settings)
    a = doc.animation
    a.width_px, a.height_px, a.fps, a.duration_s, a.file = 64, 36, 10, 1.0, "png"
    a.morph_start_s, a.morph_end_s = 0.0, 0.2
    a.orbit = "none"  # nur das Morphen verändert das Bild
    paths = spiro_scene.export_video(doc, tmp_path, bpy.context.scene, samples=1, points=600,
                                     use_gpu=False, frame_end=3)
    frames = sorted(paths["frames"].iterdir())
    assert len(frames) == 3
    # Bild 1 (Start) und Bild 3 (Ziel) unterscheiden sich
    assert frames[0].read_bytes() != frames[2].read_bytes()
    assert spiro3d.load_document(paths["params"]).animation.morph


# --------------------------------------------------------------------------- Modus E


def _layered_doc():
    return spiro3d.load_document(ROOT / "examples" / "turm-streben.json")


def test_layers_load_into_panel_and_back(settings):
    doc = _layered_doc()
    operators.load_into_settings(bpy.context, doc)
    s = bpy.context.scene.spiro3d
    assert s.last_error == ""
    assert s.geometry_mode == "layers"
    assert s.layers == 14 and s.layers_verticals == 10
    assert s.layers_scale.shape == "points"
    assert len(s.ramps) == 1 and s.ramps[0].circle == 3 and s.ramps[0].shape == "triangle"
    again = settings_to_document(s)
    again.generator, again.created = doc.generator, doc.created
    assert spiro3d.to_json(again) == spiro3d.to_json(doc)
    obj = bpy.data.objects[spiro_scene.OBJECT_NAME]
    for name in ("spiro_t", "spiro_p", "spiro_s", "spiro_h"):
        assert name in obj.data.attributes
    assert "Breite" in s.info


def test_ramp_operators(settings):
    s = bpy.context.scene.spiro3d
    s.geometry_mode = "layers"
    s.ramps.clear()
    s.active_circle = 1
    assert bpy.ops.spiro3d.ramp_add() == {"FINISHED"}
    r = s.ramps[0]
    assert (r.circle, r.value) == (2, "radius")
    assert r.start == pytest.approx(s.circles[1].radius)
    r.shape = "sine"
    r.cycles = 2.0
    doc = settings_to_document(s)
    assert doc.geometry.ramps[0].shape == "sine"
    assert s.last_error == ""
    # Kreis entfernen, auf den der Verlauf zeigt: Fehler im Panel statt Absturz
    r.circle = len(s.circles) + 1
    assert "gibt es nicht" in s.last_error
    assert bpy.ops.spiro3d.ramp_remove() == {"FINISHED"}
    assert len(s.ramps) == 0 and s.last_error == ""


def test_height_gradient_material(settings):
    settings.color_mode = "height"
    mat = bpy.data.materials[spiro_scene.MATERIAL_NAME]
    attrs = [n.attribute_name for n in mat.node_tree.nodes if n.bl_idname == "ShaderNodeAttribute"]
    assert attrs == ["spiro_h"]


def test_layers_draw_grow_layer_by_layer(settings):
    doc = _layered_doc()
    a = doc.animation
    a.orbit, a.draw, a.duration_s, a.fps = "none", True, 2.0, 10
    a.draw_start_s, a.draw_end_s, a.draw_easing = 0.0, 1.9, "linear"
    scene = bpy.context.scene
    obj = spiro_scene.setup_animation(doc, scene, points=3000, use_gpu=None)
    tops = []
    for frame in (5, 10, 20):
        scene.frame_set(frame)
        ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = ev.to_mesh()
        tops.append(max(v.co.z for v in mesh.vertices))
        ev.to_mesh_clear()
    assert tops[0] < tops[1] < tops[2]
    live.refresh(bpy.context, force=True)


# --------------------------------------------------------------------------- Modus F


@pytest.mark.parametrize("name", ["band-offen.json", "membran.json"])
def test_surface_load_into_panel_and_back(settings, name):
    doc = spiro3d.load_document(ROOT / "examples" / name)
    operators.load_into_settings(bpy.context, doc)
    s = bpy.context.scene.spiro3d
    assert s.last_error == ""
    assert s.geometry_mode == "surface"
    again = settings_to_document(s)
    again.generator, again.created = doc.generator, doc.created
    assert spiro3d.to_json(again) == spiro3d.to_json(doc)
    obj = bpy.data.objects[spiro_scene.OBJECT_NAME]
    assert len(obj.data.polygons) > 0
    for name in ("spiro_t", "spiro_p", "spiro_s", "spiro_h"):
        assert name in obj.data.attributes


def test_surface_switch_display_and_open(settings):
    s = bpy.context.scene.spiro3d
    s.layers_scale.start, s.layers_scale.end = 0.5, 1.0
    s.surface_display, s.surface_t_span, s.surface_s_closed = "sheet", 1.0, False
    s.geometry_mode = "surface"
    assert s.last_error == ""
    n_sheet = _vertex_count()
    s.surface_display = "both"
    assert _vertex_count() > n_sheet
    s.surface_t_span = 0.5
    s.surface_s_closed = True
    assert s.last_error == ""
    doc = settings_to_document(s)
    assert doc.geometry.t_span == 0.5 and doc.geometry.s_closed
