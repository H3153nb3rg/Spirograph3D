"""Tests des Voronoi-Kerns (ohne Blender)."""

import json
import math

import numpy as np
import pytest

import printcore
import voronoi3d as v
from voronoi3d.__main__ import main
from voronoi3d.cells import area, contains, rectangle

from test_printcore import _tiny_tiff


def small_doc(**kw) -> v.VoronoiDocument:
    """A5 mit großen Zellen: schnell genug für Tests."""
    doc = v.VoronoiDocument(title="Test", seed=7, **kw)
    doc.output = v.OutputParams(paper="A5", dpi=72)
    doc.points.min_distance_mm = 22.0
    doc.layers = doc.layers[:4]
    return doc


# --------------------------------------------------------------------------- Zellen


def test_voronoi_cells_tile_the_sheet_and_belong_to_their_site():
    rng = np.random.default_rng(1)
    sites = rng.uniform((0, 0), (200, 300), size=(150, 2))
    sheet = rectangle(0, 0, 200, 300)
    cells = v.voronoi_cells(sites, sheet)
    assert sum(area(c) for c in cells) == pytest.approx(200 * 300, rel=1e-9)
    for c, s in zip(cells, sites):
        for corner in c:
            d = np.linalg.norm(sites - corner, axis=1)
            assert d.min() >= np.linalg.norm(corner - s) - 1e-6


def test_hole_keeps_web_and_rounds_corners():
    cell = np.array([[0, 0], [40, 0], [50, 30], [10, 40]], dtype=float)
    h = v.hole(cell, web_mm=4.0, radius_mm=3.0, segment_mm=0.25)
    # Das Loch hält überall die halbe Stegbreite Abstand zum Zellrand ...
    inner = v.inset(cell, 2.0 - 1e-9)
    assert contains(inner, h, eps=1e-9).all()
    # ... und berührt diesen Abstand (die geraden Stücke liegen genau dort).
    assert not contains(v.inset(cell, 2.0 + 1e-3), h).all()
    # Rundungen: keine Sehne länger als segment_mm
    steps = np.linalg.norm(h - np.roll(h, -1, axis=0), axis=1)
    arc_steps = steps[steps < 1.0]
    assert arc_steps.max() <= 0.25 + 1e-9


def test_hole_vanishes_in_small_cell():
    cell = rectangle(0, 0, 5, 5)
    assert v.hole(cell, web_mm=3.0, radius_mm=1.0) is None


# --------------------------------------------------------------------------- Parameter


def test_roundtrip_with_every_value():
    doc = small_doc()
    data = json.loads(v.to_json(doc))
    assert data["generator"]["name"] == "voronoi3d"
    assert len(data["layers"]) == 4
    assert set(data["layers"][1]) == set(v.LayerParams().to_dict())
    assert v.from_json(v.to_json(doc)).to_dict() == doc.to_dict()


def test_missing_sections_get_voronoi_defaults():
    d = v.VoronoiDocument.from_dict({"schema_version": 1, "camera": {"margin": 0.0}})
    assert d.camera.elevation_deg == 90.0  # von oben, nicht der Spiro-Standard
    assert d.lighting.shadow_catcher is False
    assert d.output.dpi == 360
    assert len(d.layers) == 7


@pytest.mark.parametrize(
    "patch, message",
    [
        ({"layers": [{}, {"web_mm": -1}]}, "layers[1].web_mm"),
        ({"layers": [{}, {"hole_choice": "x"}]}, "layers[1].hole_choice"),
        ({"layers": [{}, {"shift_mm": [1]}]}, "layers[1].shift_mm"),
        ({"layers": [{}, {"cells": "split", "shift_mm": [1, 0]}]}, "layers[1].shift_mm"),
        ({"layers": [{}, {"farbe": "#fff"}]}, "layers[1]: unbekannte Schlüssel"),
        ({"layers": [{"cells": "split"}]}, "layers[0].cells"),
        ({"layers": [{}, {"hole_share": 0.5, "web_mm": 0}]}, "layers[1].web_mm"),
        ({"layers": []}, "layers"),
        ({"points": {"distribution": "hex"}}, "points.distribution"),
        ({"cells": {"segment_mm": 0}}, "cells.segment_mm"),
        ({"stack": {"thickness_mm": 0}}, "stack.thickness_mm"),
        ({"generator": {"name": "spiro3d"}}, "generator.name"),
        ({"rauschen": 1}, "unbekannte Schlüssel"),
    ],
)
def test_invalid_values_name_their_path(patch, message):
    data = {"schema_version": 1, **patch}
    with pytest.raises(v.ParameterError, match=message.replace("[", r"\[").replace("]", r"\]")):
        v.VoronoiDocument.from_dict(data)


def test_bevel_limited_by_thickness():
    data = {"schema_version": 1, "stack": {"thickness_mm": 1.0, "bevel_mm": 0.6}}
    with pytest.raises(v.ParameterError, match="stack.bevel_mm"):
        v.VoronoiDocument.from_dict(data)


def test_material_presets_are_valid():
    for name, (roughness, metallic, subsurface) in v.MATERIAL_PRESETS.items():
        v.LayerParams(material=name, roughness=roughness, metallic=metallic,
                      subsurface=subsurface).validate()
    assert set(v.MATERIAL_PRESETS) == set(v.LayerParams.MATERIALS)


def test_spiro_file_is_rejected():
    import spiro3d
    from spiro3d.__main__ import example_document

    with pytest.raises(v.ParameterError, match="generator.name"):
        v.from_json(spiro3d.to_json(example_document()))


# --------------------------------------------------------------------------- Ebenen


def test_same_seed_same_picture_other_seed_other_picture():
    a = v.build_outlines(small_doc())[1]
    b = v.build_outlines(small_doc())[1]
    assert all(np.array_equal(x, y) for x, y in zip(a[0].cells, b[0].cells))
    other = small_doc()
    other.seed = 8
    c = v.build_outlines(other)[1]
    assert len(c[0].cells) != len(a[0].cells) or not np.allclose(c[0].cells[0], a[0].cells[0])


def test_base_layers_share_cells_and_hole_choice_grows_with_share():
    doc = small_doc()
    doc.layers[2].hole_share = 0.3
    doc.layers[3].hole_share = 0.9
    doc.layers[2].web_mm = doc.layers[3].web_mm = 2.0
    _, outlines = v.build_outlines(doc)
    low, high = outlines[2], outlines[3]
    assert low.cells is high.cells
    chosen_low = {k for k, h in enumerate(low.holes) if h is not None}
    chosen_high = {k for k, h in enumerate(high.holes) if h is not None}
    assert chosen_low <= chosen_high and len(chosen_high) > len(chosen_low)


def test_own_hole_choice_picks_other_cells():
    doc = small_doc()
    for lp in doc.layers[1:3]:
        lp.hole_share, lp.web_mm = 0.5, 2.0
    doc.layers[2].hole_choice = "own"
    _, outlines = v.build_outlines(doc)
    a, b = outlines[1], outlines[2]
    assert a.cells is b.cells  # gleiche Zellen, ...
    chosen_a = {k for k, h in enumerate(a.holes) if h is not None}
    chosen_b = {k for k, h in enumerate(b.holes) if h is not None}
    assert chosen_a != chosen_b  # ... aber andere Löcher


def test_shifted_layer_moves_the_same_holes():
    doc = small_doc()
    doc.cells.margin_mm = 0.0
    for lp in doc.layers[1:3]:
        lp.hole_share, lp.web_mm = 1.0, 2.0
    doc.layers[2].shift_mm = [7.0, -5.0]
    sheet, outlines = v.build_outlines(doc)
    a, b = outlines[1], outlines[2]
    assert sum(area(c) for c in b.cells) == pytest.approx(148 * 210, rel=1e-9)
    # Löcher weit weg vom Rand: im verschobenen Muster gibt es dasselbe Loch, verschoben
    centers_b = np.array([h.mean(axis=0) for h in b.holes if h is not None])
    found = 0
    for h in a.holes:
        if h is None:
            continue
        c = h.mean(axis=0) + (7.0, -5.0)
        if 30 < c[0] < sheet.width_mm - 30 and 30 < c[1] < sheet.height_mm - 30:
            assert np.linalg.norm(centers_b - c, axis=1).min() < 1e-6
            found += 1
    assert found > 5


def test_shifted_pattern_wraps_around():
    doc = small_doc()
    doc.layers[1].shift_mm = [148.0, 0.0]  # eine volle Blattbreite: wieder dasselbe Muster
    _, outlines = v.build_outlines(doc)
    base = outlines[2].cells
    assert len(outlines[1].cells) == len(base)
    for c, d in zip(outlines[1].cells, base):
        assert np.allclose(c, d)


def test_solid_layer_has_no_holes():
    _, outlines = v.build_outlines(small_doc())
    assert outlines[0].params.solid and all(h is None for h in outlines[0].holes)


def test_split_layer_divides_cells_below():
    doc = small_doc()
    doc.layers[2].cells = "split"
    doc.layers[2].point_scale = 0.5
    _, outlines = v.build_outlines(doc)
    assert len(outlines[2].cells) > len(outlines[1].cells)
    assert sum(area(c) for c in outlines[2].cells) == pytest.approx(148 * 210, rel=1e-9)


def test_own_layer_has_its_own_cells():
    doc = small_doc()
    doc.layers[3].cells = "own"
    doc.layers[3].point_scale = 0.7
    _, outlines = v.build_outlines(doc)
    assert outlines[3].cells is not outlines[1].cells
    assert sum(area(c) for c in outlines[3].cells) == pytest.approx(148 * 210, rel=1e-9)


@pytest.mark.parametrize("edge_holes", ["clip", "drop"])
def test_holes_stay_inside_the_margin(edge_holes):
    doc = small_doc()
    doc.cells.edge_holes = edge_holes
    doc.cells.margin_mm = 12.0
    sheet, outlines = v.build_outlines(doc)
    inner = rectangle(12, 12, sheet.width_mm - 12, sheet.height_mm - 12)
    for o in outlines:
        for h in o.holes:
            if h is not None:
                assert contains(inner, h, eps=1e-6).all()
                assert area(h) >= doc.cells.min_hole_area_mm2


def test_distributions_run():
    for kind in ("poisson", "random", "jitter_grid"):
        doc = small_doc()
        doc.points.distribution = kind
        _, outlines = v.build_outlines(doc)
        assert len(outlines[0].cells) > 10


# --------------------------------------------------------------------------- Netz


def test_plate_mesh_is_closed_and_has_the_right_area():
    doc = small_doc()
    geo = v.build_geometry(doc)
    for layer in geo.layers:
        verts, faces = layer.mesh.vertices, layer.mesh.faces
        a, b, c = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
        normals = np.cross(b - a, c - a)
        holes = sum(area(h) for h in layer.outline.holes if h is not None)
        expected = 148 * 210 - holes
        z_top = layer.z_bottom + doc.stack.thickness_mm
        top = np.all(np.abs(np.stack([a[:, 2], b[:, 2], c[:, 2]]) - z_top) < 1e-9, axis=0)
        assert np.all(normals[top, 2] > 0)
        assert normals[top, 2].sum() / 2 == pytest.approx(expected, rel=1e-9)
        # Geschlossen und nach außen orientiert: Volumen = Fläche x Dicke
        volume = np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6
        assert volume == pytest.approx(expected * doc.stack.thickness_mm, rel=1e-6)


def test_layers_stack_with_spacing():
    doc = small_doc()
    geo = v.build_geometry(doc)
    step = doc.stack.thickness_mm + doc.stack.spacing_mm
    for i, layer in enumerate(geo.layers):
        assert layer.mesh.vertices[:, 2].min() == pytest.approx(i * step)
        assert layer.mesh.vertices[:, 2].max() == pytest.approx(i * step + doc.stack.thickness_mm)


def test_shadow_offset():
    doc = small_doc()
    doc.stack.spacing_mm = 4.0
    doc.lighting.key_elevation_deg = 45.0
    assert v.shadow_offset_mm(doc) == pytest.approx(5.0)
    doc.lighting.key_elevation_deg = 0.0
    assert math.isinf(v.shadow_offset_mm(doc))


# --------------------------------------------------------------------------- Dateien


@pytest.mark.parametrize("suffix", [".svg", ".pdf"])
def test_vector_files_carry_parameters(tmp_path, suffix):
    doc = small_doc()
    [path] = v.write_vector(doc, tmp_path / f"bild{suffix}")
    assert v.load_document(path).to_dict() == doc.to_dict()


def test_vector_one_file_per_layer(tmp_path):
    doc = small_doc()
    doc.vector.one_file_per_layer = True
    doc.vector.style = "cut"
    paths = v.write_vector(doc, tmp_path / "bild.svg")
    assert len(paths) == len(doc.layers)
    assert paths[0].name == "bild_ebene-01-grund.svg"
    assert 'stroke-width="0.1"' in paths[1].read_text(encoding="utf-8")


def test_tiff_parameters(tmp_path):
    doc = small_doc()
    doc.title = "Wellen – Größe A5"
    path = tmp_path / "bild.tif"
    _tiny_tiff(path, "II")
    v.embed_tiff_parameters(path, doc)
    assert v.load_document(path).to_dict() == doc.to_dict()
    assert printcore.read_tiff_dpi(path) == (72, 72)


def test_cli(tmp_path, capsys):
    path = tmp_path / "motiv.json"
    assert main(["new", str(path)]) == 0
    data = json.loads(path.read_text(encoding="utf-8"))
    data["output"]["paper"] = "A5"
    del data["output"]["pixels"], data["output"]["width_mm"], data["output"]["height_mm"]
    data["points"]["min_distance_mm"] = 25.0
    path.write_text(json.dumps(data), encoding="utf-8")
    assert main(["check", str(path), "--cells"]) == 0
    out = capsys.readouterr().out
    assert "7 Ebenen" in out and "Zellen" in out
    assert main(["obj", str(path)]) == 0
    text = path.with_suffix(".obj").read_text(encoding="utf-8")
    assert text.count("\no ebene-") == 7
    assert main(["svg", str(path)]) == 0
    assert v.load_document(path.with_suffix(".svg")).title == "Ozean"
    assert main(["check", str(tmp_path / "fehlt.json")]) == 1


# --------------------------------------------------------------------------- Dichtebild


def _write_gray_png(path, gray):
    """Kleines 8-bit-Graustufen-PNG ohne Zusatzpakete (Filter 0)."""
    import struct
    import zlib

    gray = np.asarray(gray, dtype=np.uint8)
    h, w = gray.shape
    raw = b"".join(b"\x00" + gray[y].tobytes() for y in range(h))

    def chunk(kind, body):
        return (struct.pack(">I", len(body)) + kind + body
                + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF))

    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    return path


@pytest.mark.parametrize("mode", ["L", "LA", "RGB", "RGBA", "P", "I;16", "1"])
def test_png_reader_matches_pillow(tmp_path, mode):
    Image = pytest.importorskip("PIL.Image")
    rng = np.random.default_rng(3)
    # glatter Verlauf plus Rauschen: Pillow wählt dabei verschiedene Zeilenfilter
    x = np.linspace(0, 255, 37)[None, :] + np.linspace(0, 60, 23)[:, None]
    base = np.clip(x + rng.normal(0, 20, x.shape), 0, 255).astype(np.uint8)
    img = Image.fromarray(base, "L")
    if mode == "I;16":
        img = Image.fromarray(base.astype(np.uint16) * 257)
    elif mode != "L":
        img = img.convert(mode)
    path = tmp_path / "d.png"
    img.save(path, optimize=False)
    expected = np.asarray(img.convert("RGBA"), dtype=float) / 255.0
    lum = expected[..., :3] @ np.array([0.2126, 0.7152, 0.0722])
    lum = lum * expected[..., 3] + (1 - expected[..., 3])
    if mode == "I;16":
        lum = base / 255.0
    assert np.allclose(v.read_png_gray(path), lum, atol=2e-3)


def test_density_image_makes_dark_areas_dense(tmp_path):
    gray = np.zeros((10, 20), dtype=np.uint8)
    gray[:, 10:] = 255  # links schwarz, rechts weiß
    _write_gray_png(tmp_path / "dichte.png", gray)
    doc = small_doc()
    doc.points.min_distance_mm = 8.0
    doc.points.density_image = "dichte.png"
    doc.points.density_range = 3.0
    _, outlines = v.build_outlines(doc, base_dir=tmp_path)
    cells = outlines[0].cells
    assert sum(area(c) for c in cells) == pytest.approx(148 * 210, rel=1e-9)
    centers = np.array([c.mean(axis=0) for c in cells])
    left = (centers[:, 0] < 60).sum()
    right = (centers[:, 0] > 88).sum()
    assert left > 4 * right


def test_density_range_one_changes_nothing_but_the_algorithm(tmp_path):
    _write_gray_png(tmp_path / "grau.png", np.full((4, 4), 128))
    doc = small_doc()
    doc.points.density_image = str(tmp_path / "grau.png")  # absoluter Pfad
    doc.points.density_range = 1.0
    _, outlines = v.build_outlines(doc)
    d = np.array([c.mean(axis=0) for c in outlines[0].cells])
    # alle Punkte halten den Mindestabstand ein
    gaps = np.linalg.norm(d[:, None] - d[None], axis=2) + np.eye(len(d)) * 1e9
    assert gaps.min() > 0.5 * doc.points.min_distance_mm


@pytest.mark.parametrize("kind", ["random", "jitter_grid"])
def test_density_thins_other_distributions(tmp_path, kind):
    gray = np.zeros((2, 2), dtype=np.uint8)
    gray[:, 1] = 255
    _write_gray_png(tmp_path / "d.png", gray)
    doc = small_doc()
    doc.points.distribution = kind
    doc.points.min_distance_mm = 8.0
    doc.points.relax = 0
    doc.points.density_image = "//d.png"  # Blender-Schreibweise
    _, outlines = v.build_outlines(doc, base_dir=tmp_path)
    centers = np.array([c.mean(axis=0) for c in outlines[0].cells])
    assert (centers[:, 0] < 50).sum() > 2 * (centers[:, 0] > 98).sum()


def test_missing_density_image_is_a_parameter_error(tmp_path):
    doc = small_doc()
    doc.points.density_image = "fehlt.png"
    with pytest.raises(v.ParameterError, match="points.density_image"):
        v.build_outlines(doc, base_dir=tmp_path)


def test_cli_resolves_density_next_to_the_file(tmp_path, capsys):
    gray = np.zeros((4, 4), dtype=np.uint8)
    _write_gray_png(tmp_path / "d.png", gray)
    doc = small_doc()
    doc.points.density_image = "d.png"
    path = v.save_document(doc, tmp_path / "m.json")
    assert main(["check", str(path), "--cells"]) == 0
