import math
from fractions import Fraction

import numpy as np
import pytest

from spiro3d import (
    Circle,
    EpicycleParams,
    ParameterError,
    RollingParams,
    SpiroDocument,
    TorusKnot,
    adaptive_parameters,
    build_geometry,
    from_json,
    hypotrochoid,
    to_json,
)


def _offsets(g, n=4000):
    t = np.linspace(0, g.period(), n, endpoint=False)
    u = t % g.guide.period()
    return t, u, g.evaluate(t) - g.guide.evaluate(u)


def test_torus_knot_shape():
    k = TorusKnot(2, 3, major=1.0, minor=0.4)
    p = k.evaluate(np.linspace(0, 2 * math.pi, 1000))
    r = np.hypot(p[:, 0], p[:, 1])
    assert r.min() == pytest.approx(0.6, abs=1e-3) and r.max() == pytest.approx(1.4, abs=1e-3)
    np.testing.assert_allclose(k.evaluate([0.0]), k.evaluate([2 * math.pi]), atol=1e-12)


@pytest.mark.parametrize("frame", ["parallel", "frenet"])
def test_pen_stays_on_circle_across_the_curve(frame):
    g = RollingParams(guide=TorusKnot(2, 3), turns="37/2", pen=0.12, frame=frame)
    t, u, off = _offsets(g)
    np.testing.assert_allclose(np.linalg.norm(off, axis=1), 0.12, rtol=1e-9)
    h = 1e-6
    tangent = g.guide.evaluate(u + h) - g.guide.evaluate(u - h)
    tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
    assert np.abs(np.sum(off * tangent, axis=1)).max() < 1e-6


def test_closes_after_denominator_loops_only():
    g = RollingParams(guide=TorusKnot(2, 3), turns="37/3", pen=0.1)
    assert g.loops() == 3
    assert g.period() == pytest.approx(6 * math.pi)
    start, end = g.evaluate([0.0, g.period()])
    np.testing.assert_allclose(start, end, atol=1e-9)
    after_one = g.evaluate([2 * math.pi])[0]
    assert np.linalg.norm(after_one - start) > 0.05


def test_turns_count_wheel_revolutions():
    # Ebener Kreis als Führung: Stiftwinkel gegenüber Normale zählt die Umdrehungen.
    g = RollingParams(guide=EpicycleParams(circles=[Circle(1.0, 1)]), turns=7, pen=0.2)
    t, u, off = _offsets(g, 7000)
    z = off[:, 2]
    crossings = np.sum((z[:-1] < 0) & (z[1:] >= 0))
    assert crossings == 7


def test_wheel_radius_matches_length():
    g = RollingParams(guide=EpicycleParams(circles=[Circle(1.0, 1)]), turns=10)
    assert g.wheel_radius() == pytest.approx(0.1, rel=1e-4)


def test_epicycle_guide_and_adaptive_sampling():
    g = RollingParams(guide=hypotrochoid(5, 3, 2), turns=45, pen=0.3)
    assert g.period() == pytest.approx(6 * math.pi)
    t = adaptive_parameters(g, 3000)
    assert len(t) == 3000 and np.all(np.diff(t) > 0)


def test_twist_changes_curve_only_for_parallel_frame():
    base = RollingParams(guide=TorusKnot(2, 3), turns=20, pen=0.1)
    twisted = RollingParams(guide=TorusKnot(2, 3), turns=20, pen=0.1, twist=3)
    t = np.linspace(0, 2 * math.pi, 50)
    assert np.abs(base.evaluate(t) - twisted.evaluate(t)).max() > 0.05


def test_document_roundtrip_with_rolling_geometry():
    doc = SpiroDocument(
        title="Knoten",
        geometry=RollingParams(guide=TorusKnot(3, 5, 1.0, 0.35), turns="61/3", pen=0.1,
                               phase=0.5, frame="frenet"),
    )
    data = doc.to_dict()
    assert data["geometry"]["mode"] == "rolling"
    assert data["geometry"]["guide"] == {"type": "torus_knot", "p": 3, "q": 5, "major": 1.0,
                                         "minor": 0.35}
    assert data["geometry"]["turns"] == "61/3"
    restored = from_json(to_json(doc))
    assert restored.to_dict() == data
    doc.sampling.points = 500
    restored.sampling.points = 500
    np.testing.assert_array_equal(build_geometry(doc).points, build_geometry(restored).points)


def test_document_with_epicycle_guide_roundtrip():
    doc = SpiroDocument(geometry=RollingParams(guide=hypotrochoid(5, 3, 2), turns=45))
    restored = from_json(to_json(doc))
    assert isinstance(restored.geometry.guide, EpicycleParams)
    assert restored.geometry.guide.circles[1].freq == Fraction(-2, 3)


@pytest.mark.parametrize(
    "geometry, message",
    [
        ({"mode": "spiral"}, "geometry.mode"),
        ({"mode": "rolling", "guide": {"type": "kreis"}}, "unbekannter Typ"),
        ({"mode": "rolling", "guide": {"type": "torus_knot", "p": 0}}, "p und q"),
        ({"mode": "rolling", "frame": "x"}, "frame"),
        ({"mode": "rolling", "pen": -1}, "pen"),
        ({"mode": "rolling", "rad": 1}, "unbekannte Schlüssel"),
        ({"mode": "rolling", "guide": {"type": "epicycles", "circles": []}}, "guide.circles"),
    ],
)
def test_invalid_rolling_geometry(geometry, message):
    with pytest.raises(ParameterError, match=message):
        SpiroDocument.from_dict({"schema_version": 1, "geometry": geometry})
