"""Modus E: gestapelte Schichten, Verläufe mit Kurvenformen."""

import json
from pathlib import Path

import numpy as np
import pytest

from spiro3d import (
    SHAPES,
    LayeredParams,
    ParameterError,
    Profile,
    SpiroDocument,
    build_drawing,
    build_geometry,
    from_json,
    load_document,
    morph_geometry,
    morph_pair,
    shape_value,
    to_json,
)

ROOT = Path(__file__).resolve().parents[1]


def _geometry(**kw) -> dict:
    data = {
        "mode": "layers",
        "base": {"circles": [{"radius": 0.6, "freq": 1}, {"radius": 0.3, "freq": -4},
                             {"radius": 0.1, "freq": 9}]},
        "layers": 8,
        "height": 1.0,
    }
    data.update(kw)
    return data


def _doc(**kw) -> SpiroDocument:
    return SpiroDocument.from_dict({"schema_version": 1, "geometry": _geometry(**kw)})


# --------------------------------------------------------------------------- Kurvenformen


@pytest.mark.parametrize("shape", [s for s in SHAPES if s != "points"])
def test_shapes_stay_in_unit_range(shape):
    x = np.linspace(0, 1, 501)
    f = shape_value(x, shape, cycles=3, power=2.5, phase=0.1)
    assert f.min() >= -1e-12 and f.max() <= 1 + 1e-12


@pytest.mark.parametrize("shape", ["linear", "smooth", "ease_in", "ease_out", "steps"])
def test_monotone_shapes_go_from_start_to_end(shape):
    p = Profile(start=2.0, end=5.0, shape=shape, cycles=4)
    assert p(0.0) == pytest.approx(2.0)
    assert p(1.0) == pytest.approx(5.0)
    v = p(np.linspace(0, 1, 200))
    assert np.all(np.diff(v) >= -1e-12)


def test_wave_shapes_return_to_start():
    for shape in ("sine", "triangle", "bulge"):
        p = Profile(start=1.0, end=3.0, shape=shape, cycles=1)
        assert p(0.0) == pytest.approx(1.0)
        assert p(1.0) == pytest.approx(1.0, abs=1e-12)
        assert p(0.5) == pytest.approx(3.0)


def test_sine_cycles_count_peaks():
    x = np.linspace(0, 1, 2001)
    f = shape_value(x, "sine", cycles=3)
    peaks = np.sum((f[1:-1] > f[:-2]) & (f[1:-1] > f[2:]))
    assert peaks == 3


def test_steps_have_requested_levels():
    f = shape_value(np.linspace(0, 1, 1000), "steps", cycles=4)
    assert sorted(set(np.round(f, 9))) == pytest.approx([0, 1 / 3, 2 / 3, 1])


def test_points_pass_through_support_values_without_overshoot():
    pts = [0.0, 1.0, 0.3, 0.8]
    x = np.linspace(0, 1, 4)
    assert shape_value(x, "points", points=pts) == pytest.approx(pts)
    dense = shape_value(np.linspace(0, 1, 1000), "points", points=pts)
    assert dense.min() >= -1e-12 and dense.max() <= 1 + 1e-12


def test_profile_rejects_bad_values():
    with pytest.raises(ValueError):
        Profile(shape="zickzack")
    with pytest.raises(ValueError):
        Profile(shape="points", points=[0.5])
    with pytest.raises(ValueError):
        Profile(shape="steps", cycles=1)
    with pytest.raises(ValueError):
        Profile(power=0)


# --------------------------------------------------------------------------- Format


def test_roundtrip_writes_all_values():
    doc = _doc(scale={"start": 1.0, "end": 0.5, "shape": "bulge"},
               ramps=[{"circle": 2, "value": "radius", "start": 0.3, "end": 0.1,
                       "shape": "sine", "cycles": 2}])
    data = json.loads(to_json(doc))
    g = data["geometry"]
    assert g["mode"] == "layers"
    assert g["rotation_deg"] == {"start": 0.0, "end": 0.0, "shape": "linear", "cycles": 1.0,
                                 "power": 2.0, "phase": 0.0, "points": []}
    assert g["ramps"][0]["circle"] == 2 and g["ramps"][0]["cycles"] == 2.0
    again = from_json(to_json(doc))
    assert to_json(again) == to_json(doc)


@pytest.mark.parametrize("change, message", [
    ({"layers": 1}, "layers"),
    ({"height": -1}, "height"),
    ({"ramps": [{"circle": 5, "value": "radius", "start": 1}]}, "Kreis 5"),
    ({"ramps": [{"circle": 1, "value": "freq", "start": 1}]}, "value"),
    ({"ramps": [{"circle": 1, "start": 1}, {"circle": 1, "start": 2}]}, "schon"),
    ({"scale": {"start": 1, "shape": "welle"}}, "scale"),
    ({"tiefe": 3}, "unbekannte"),
])
def test_invalid_values_are_reported(change, message):
    with pytest.raises(ParameterError, match=message):
        _doc(**change)


def test_end_defaults_to_start():
    doc = _doc(scale={"start": 0.7})
    assert doc.geometry.scale.end == 0.7


# --------------------------------------------------------------------------- Geometrie


def test_layers_are_stacked_and_closed():
    doc = _doc(layers=5, height=2.0)
    g = doc.geometry
    strands = g.strands(1000)
    assert len(strands) == 5 and all(s.closed for s in strands)
    width = g.width()
    assert width == pytest.approx(2.0)
    heights = [s.points[:, 2].mean() for s in strands]
    assert heights == pytest.approx(np.linspace(0, 2.0 * width, 5))
    # Zeichnen: Schicht für Schicht
    assert strands[0].pen.max() <= 0.2 + 1e-12
    assert strands[-1].pen.min() == pytest.approx(0.8)


def test_scale_and_rotation_act_per_layer():
    plain = _doc(layers=3)
    turned = _doc(layers=3, scale={"start": 1.0, "end": 0.5},
                  rotation_deg={"start": 0.0, "end": 90.0})
    t = np.linspace(0, 2 * np.pi, 50, endpoint=False)
    top_plain = plain.geometry.surface(t, np.ones_like(t))
    top = turned.geometry.surface(t, np.ones_like(t))
    expected = 0.5 * np.stack([-top_plain[:, 1], top_plain[:, 0]], axis=1)
    assert top[:, :2] == pytest.approx(expected)
    bottom = turned.geometry.surface(t, np.zeros_like(t))
    assert bottom == pytest.approx(plain.geometry.surface(t, np.zeros_like(t)))


def test_ramp_changes_radius_with_height():
    doc = _doc(layers=3, ramps=[{"circle": 1, "value": "radius", "start": 0.6, "end": 1.2}])
    g = doc.geometry
    t = np.zeros(1)
    # bei t = 0 liegen alle Kreise auf der x-Achse: x = Summe der Radien
    assert g.surface(t, [0.0])[0, 0] == pytest.approx(1.0)
    assert g.surface(t, [1.0])[0, 0] == pytest.approx(1.6)


def test_verticals_connect_layers_at_same_t():
    doc = _doc(layers=6, verticals=4)
    g = doc.geometry
    strands = g.strands(2000)
    layers, verticals = strands[:6], strands[6:]
    assert len(verticals) == 4 and not any(v.closed for v in verticals)
    period = g.period()
    for j, v in enumerate(verticals):
        t0 = j * period / 4
        for k, x in enumerate(g.layer_fractions()):
            p = g.surface([t0], [x])[0]
            assert np.min(np.linalg.norm(v.points - p, axis=1)) < 1e-9
        assert v.points[0, 2] == pytest.approx(0.0)
        assert v.points[-1, 2] == pytest.approx(layers[-1].points[:, 2].mean())


def test_mesh_has_one_tube_per_strand_and_closed_caps():
    doc = _doc(layers=4, verticals=3)
    geo = build_geometry(doc, points=800)
    assert geo.strands == 7
    seg = doc.body.segments
    assert len(geo.mesh.point_of_vertex()) == len(geo.mesh.vertices)
    # Jede Kante gehört zu genau zwei Flächen: das Netz ist dicht (Halbkugeln an den Enden).
    f = geo.mesh.faces
    edges = np.sort(np.stack([f, np.roll(f, -1, axis=1)], axis=-1).reshape(-1, 2), axis=1)
    unique, counts = np.unique(edges, axis=0, return_counts=True)
    v = geo.mesh.vertices
    open_edges = unique[counts != 2]
    # Offen sind nur die Kanten im Pol (Länge 0).
    assert np.all(np.linalg.norm(v[open_edges[:, 0]] - v[open_edges[:, 1]], axis=1) < 1e-9)
    for name in ("t", "pen", "even", "height"):
        values = getattr(geo, name)
        assert len(values) == len(geo.points)
        assert len(geo.mesh.per_vertex(values)) == len(geo.mesh.vertices)
    assert geo.height.min() == 0 and geo.height.max() == 1


def test_point_budget_is_shared_by_layers():
    doc = _doc(layers=10)
    geo = build_geometry(doc, points=5000)
    assert len(geo.points) == 5000


def test_single_curve_geometry_is_unchanged():
    doc = load_document(ROOT / "examples" / "rosette.json")
    geo = build_geometry(doc, points=1000)
    assert geo.strands == 1 and len(geo.points) == 1000
    assert len(geo.mesh.vertices) == 1000 * doc.body.segments
    assert geo.pen == pytest.approx(geo.t / geo.t[-1])


# --------------------------------------------------------------------------- Vektor, Morphen


def test_vector_has_strokes_for_every_layer():
    doc = _doc(layers=6, verticals=2)
    doc.material.color_mode = "height"
    drawing = build_drawing(doc, points=3000)
    colors = {s.color for s in drawing.strokes}
    assert len(colors) > 3  # Verlauf von unten nach oben
    assert len(drawing.strokes) >= 8


def test_morph_between_layered_figures():
    start = _doc(layers=4, verticals=2)
    start.animation.morph = True
    start.animation.morph_to = _geometry(layers=4, verticals=2,
                                         scale={"start": 0.5, "end": 1.5})
    start.animation.validate()
    pair = morph_pair(start, 800)
    assert len(pair.starts) == 6
    g0 = morph_geometry(start, pair, 0.0)
    g1 = morph_geometry(start, pair, 1.0)
    assert g0.strands == g1.strands == 6
    assert np.ptp(g1.points[:, 0]) != pytest.approx(np.ptp(g0.points[:, 0]))


def test_morph_needs_same_layer_count():
    data = json.loads(to_json(_doc(layers=4)))
    data["animation"]["morph"] = True
    data["animation"]["morph_to"] = _geometry(layers=5)
    with pytest.raises(ParameterError, match="gleich viele Schichten"):
        SpiroDocument.from_dict(data)
    data["animation"]["morph_to"] = {"mode": "epicycles", "circles": [{"radius": 1}]}
    with pytest.raises(ParameterError, match="Modus E"):
        SpiroDocument.from_dict(data)


@pytest.mark.parametrize("name", ["vase-schichten.json", "turm-streben.json"])
def test_examples_load_and_build(name):
    doc = load_document(ROOT / "examples" / name)
    assert isinstance(doc.geometry, LayeredParams)
    geo = build_geometry(doc, points=3000)
    assert geo.strands == doc.geometry.layers + doc.geometry.verticals
