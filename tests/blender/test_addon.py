"""Tests des Blender-Add-ons. Laufen nur, wenn das Modul ``bpy`` verfügbar ist.

Ausführen mit dem bpy-Paket von PyPI (passende Python-Version nötig):

    pip install bpy
    pytest tests/blender

Ohne ``bpy`` werden die Tests übersprungen.
"""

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
