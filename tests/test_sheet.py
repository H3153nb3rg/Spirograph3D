"""Modus F: Fläche aus einer Kurvenschar."""

import json
from pathlib import Path

import numpy as np
import pytest

from spiro3d import (
    ParameterError,
    SpiroDocument,
    SurfaceParams,
    build_drawing,
    build_geometry,
    from_json,
    load_document,
    to_json,
)

ROOT = Path(__file__).resolve().parents[1]


def _geometry(**kw) -> dict:
    data = {
        "mode": "surface",
        "base": {"circles": [{"radius": 0.6, "freq": 1}, {"radius": 0.3, "freq": -4}]},
        "rows": 10,
        "height": 0.5,
        "scale": {"start": 0.5, "end": 1.0},
    }
    data.update(kw)
    return data


def _doc(**kw) -> SpiroDocument:
    return SpiroDocument.from_dict({"schema_version": 1, "geometry": _geometry(**kw)})


def _open_edges(mesh) -> np.ndarray:
    f = mesh.faces
    edges = np.sort(np.stack([f, np.roll(f, -1, axis=1)], axis=-1).reshape(-1, 2), axis=1)
    unique, counts = np.unique(edges, axis=0, return_counts=True)
    return unique[counts != 2]


def test_roundtrip_and_defaults():
    doc = _doc()
    g = doc.geometry
    assert isinstance(g, SurfaceParams)
    assert (g.display, g.s_closed, g.t_span) == ("sheet", False, 1.0)
    data = json.loads(to_json(doc))["geometry"]
    assert data["mode"] == "surface" and data["rows"] == 10
    assert "layers" not in data and "verticals" not in data
    assert to_json(from_json(to_json(doc))) == to_json(doc)


@pytest.mark.parametrize("change, message", [
    ({"t_span": 0}, "t_span"),
    ({"t_span": 1.5}, "t_span"),
    ({"display": "wolke"}, "display"),
    ({"thickness": -1}, "thickness"),
    ({"display": "grid", "grid_curves": 0, "grid_lines": 0}, "Gitter"),
    ({"layers": 5}, "unbekannte"),
    ({"verticals": 3}, "unbekannte"),
])
def test_invalid_values(change, message):
    with pytest.raises(ParameterError, match=message):
        _doc(**change)


@pytest.mark.parametrize("t_span", [1.0, 0.6])
@pytest.mark.parametrize("s_closed", [False, True])
@pytest.mark.parametrize("thickness", [0.0, 0.01])
def test_sheet_mesh_is_watertight_when_thick(t_span, s_closed, thickness):
    doc = _doc(t_span=t_span, s_closed=s_closed, thickness=thickness)
    geo = build_geometry(doc, points=2000)
    mesh = geo.mesh
    assert len(mesh.per_vertex(geo.pen)) == len(mesh.vertices)
    open_edges = _open_edges(mesh)
    if thickness > 0 or (t_span == 1.0 and s_closed):
        assert len(open_edges) == 0
    else:
        assert len(open_edges) > 0  # dünne offene Fläche hat einen Rand


def test_thickness_separates_the_two_sides():
    doc = _doc(thickness=0.02)
    sheet = doc.geometry.sheet(1000)
    m = len(sheet.points)
    top, bottom = sheet.mesh.vertices[:m], sheet.mesh.vertices[m:]
    assert np.linalg.norm(top - bottom, axis=1) == pytest.approx(0.02)


def test_t_span_leaves_a_gap():
    full = _doc(t_span=1.0, height=0.0).geometry
    part = _doc(t_span=0.5, t_start=0.25, height=0.0).geometry
    p = part.period()
    tt = part._t_values(200, 1.0, 8)
    assert tt[0] == pytest.approx(0.25 * p) and tt[-1] == pytest.approx(0.75 * p)
    assert len(_grid_cols(full)) == len(_grid_cols(part))


def _grid_cols(g):
    return g._t_values(100, 1.0, 8)


def test_membrane_lies_flat_and_band_rises():
    flat = build_geometry(_doc(height=0.0), points=2000)
    assert np.ptp(flat.points[:, 2]) == pytest.approx(0.0, abs=1e-12)
    band = build_geometry(_doc(height=0.5), points=2000)
    assert np.ptp(band.points[:, 2]) == pytest.approx(0.5 * 1.8)


@pytest.mark.parametrize("display, sheet, tubes", [
    ("sheet", True, False), ("grid", False, True), ("both", True, True)])
def test_display_modes(display, sheet, tubes):
    doc = _doc(display=display, grid_curves=3, grid_lines=5)
    geo = build_geometry(doc, points=2000)
    has_quads_of_sheet = geo.mesh.segments == 1
    if display == "grid":
        assert geo.strands == 8 and geo.mesh.segments == doc.body.segments
    else:
        assert has_quads_of_sheet
    assert (geo.strands > 1) == tubes


def test_grid_lines_lie_on_the_sheet():
    doc = _doc(display="grid", grid_curves=2, grid_lines=3, t_span=0.5)
    g = doc.geometry
    strands = g.strands(1000)
    assert len(strands) == 5
    assert not strands[0].closed  # Kurven offen, weil t_span < 1
    p = g.period()
    for line, t0 in zip(strands[2:], np.linspace(0, 0.5 * p, 3)):
        assert line.points[0] == pytest.approx(g.surface([t0], [0.0])[0])
        assert line.points[-1] == pytest.approx(g.surface([t0], [1.0])[0])


def test_vector_draws_the_curve_family():
    doc = _doc()
    drawing = build_drawing(doc, points=3000)
    assert len(drawing.strokes) >= 12


def test_morph_is_refused():
    data = json.loads(to_json(_doc()))
    data["animation"]["morph"] = True
    data["animation"]["morph_to"] = _geometry(height=1.0)
    with pytest.raises(ParameterError, match="Modus F"):
        SpiroDocument.from_dict(data)


@pytest.mark.parametrize("name", ["band-offen.json", "membran.json"])
def test_examples_load_and_build(name):
    doc = load_document(ROOT / "examples" / name)
    assert isinstance(doc.geometry, SurfaceParams)
    geo = build_geometry(doc, points=4000)
    if doc.geometry.display == "sheet":
        assert len(_open_edges(geo.mesh)) == 0
    assert geo.strands >= 1
