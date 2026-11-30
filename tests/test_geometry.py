import math

import numpy as np
import pytest

from spiro3d import (
    Circle,
    EpicycleParams,
    adaptive_parameters,
    closing_period,
    evaluate,
    frenet_frames,
    hypotrochoid,
    parallel_transport_frames,
    tube_mesh,
    uniform_parameters,
    write_obj,
)


@pytest.fixture
def knot():
    """Räumliche Rosette mit geneigten Kreisen und Präzession."""
    return EpicycleParams(
        circles=[
            Circle(1.0, 1),
            Circle(0.42, -7, 0.3, (0.2, 0.0, 1.0)),
            Circle(0.15, 19, 1.1, (1.0, 0.0, 0.3), precession=1),
        ]
    )


def test_uniform_parameters_cover_one_period_without_duplicate(knot):
    t = uniform_parameters(knot, 100)
    assert len(t) == 100
    assert t[0] == 0
    assert t[-1] < closing_period(knot)


def test_adaptive_parameters_are_sorted_and_within_period(knot):
    t = adaptive_parameters(knot, 2000)
    assert len(t) == 2000
    assert np.all(np.diff(t) > 0)
    assert 0 <= t[0] and t[-1] < closing_period(knot)


def test_adaptive_sampling_without_curvature_gives_even_arc_length():
    params = hypotrochoid(5, 3, 2)
    t = adaptive_parameters(params, 600, curvature_weight=0.0)
    p = evaluate(params, t)
    seg = np.linalg.norm(np.roll(p, -1, axis=0) - p, axis=1)
    assert seg.std() / seg.mean() < 0.02


def test_curvature_weight_puts_more_points_into_tight_loops():
    params = hypotrochoid(5, 3, 2.8)

    def curvature_at(t):
        # Exakte Krümmung der ebenen Kurve aus den analytischen Ableitungen.
        k = 2 / 3
        dx = -2 * np.sin(t) - 2.8 * k * np.sin(k * t)
        dy = 2 * np.cos(t) - 2.8 * k * np.cos(k * t)
        ddx = -2 * np.cos(t) - 2.8 * k * k * np.cos(k * t)
        ddy = -2 * np.sin(t) + 2.8 * k * k * np.sin(k * t)
        return np.abs(dx * ddy - dy * ddx) / (dx * dx + dy * dy) ** 1.5

    t_flat = adaptive_parameters(params, 600, curvature_weight=0.0)
    t_curv = adaptive_parameters(params, 600, curvature_weight=4.0)
    # Mit Krümmungsgewicht liegen die Punkte im Mittel an stärker gekrümmten Stellen.
    assert np.mean(curvature_at(t_curv)) > 1.2 * np.mean(curvature_at(t_flat))


def test_adaptive_parameters_accepts_plain_function():
    circle = lambda t: np.stack([np.cos(t), np.sin(t), np.zeros_like(t)], axis=1)  # noqa: E731
    t = adaptive_parameters(circle, 50, period=2 * math.pi)
    np.testing.assert_allclose(np.diff(t), 2 * math.pi / 50, rtol=1e-3)
    with pytest.raises(ValueError):
        adaptive_parameters(circle, 50)


def _assert_orthonormal(frames):
    for a in (frames.tangent, frames.normal, frames.binormal):
        np.testing.assert_allclose(np.linalg.norm(a, axis=1), 1.0, atol=1e-9)
    np.testing.assert_allclose(np.sum(frames.tangent * frames.normal, axis=1), 0.0, atol=1e-9)
    np.testing.assert_allclose(np.sum(frames.tangent * frames.binormal, axis=1), 0.0, atol=1e-9)
    np.testing.assert_allclose(np.sum(frames.normal * frames.binormal, axis=1), 0.0, atol=1e-9)


def test_parallel_transport_is_orthonormal_and_closes_smoothly(knot):
    p = evaluate(knot, adaptive_parameters(knot, 3000))
    frames = parallel_transport_frames(p)
    _assert_orthonormal(frames)
    # Nahtstelle (letzter -> erster Punkt) darf nicht stärker springen als die übrigen Schritte.
    step = np.linalg.norm(np.roll(frames.normal, -1, axis=0) - frames.normal, axis=1)
    assert step[-1] < 3 * np.median(step) + 1e-6


def test_parallel_transport_barely_twists_on_planar_circle():
    t = np.linspace(0, 2 * math.pi, 400, endpoint=False)
    p = np.stack([np.cos(t), np.sin(t), np.zeros_like(t)], axis=1)
    frames = parallel_transport_frames(p)
    # Für einen ebenen Kreis bleibt die Binormale bzw. Normale fest zur Ebene ausgerichtet:
    # die z-Komponente der Normale ist konstant.
    assert np.ptp(frames.normal[:, 2]) < 1e-6


def test_twist_adds_full_turns():
    t = np.linspace(0, 2 * math.pi, 400, endpoint=False)
    p = np.stack([np.cos(t), np.sin(t), np.zeros_like(t)], axis=1)
    frames = parallel_transport_frames(p, twist=2)
    # Mit zwei Umdrehungen wechselt die z-Komponente der Normale viermal das Vorzeichen.
    signs = np.sign(frames.normal[:, 2])
    signs = signs[signs != 0]
    changes = np.sum(signs != np.roll(signs, 1))
    assert changes == 4


def test_frenet_normal_points_to_center_on_circle():
    t = np.linspace(0, 2 * math.pi, 200, endpoint=False)
    p = np.stack([np.cos(t), np.sin(t), np.zeros_like(t)], axis=1)
    frames = frenet_frames(p)
    _assert_orthonormal(frames)
    np.testing.assert_allclose(frames.normal, -p, atol=1e-3)


def test_tube_mesh_shape_radius_and_outward_faces(knot):
    p = evaluate(knot, adaptive_parameters(knot, 500))
    frames = parallel_transport_frames(p)
    mesh = tube_mesh(p, frames, radius=0.02, segments=12)
    assert mesh.vertices.shape == (500 * 12, 3)
    assert mesh.faces.shape == (500 * 12, 4)
    assert mesh.faces.min() == 0 and mesh.faces.max() == 500 * 12 - 1

    ring_centers = np.repeat(p, 12, axis=0)
    np.testing.assert_allclose(np.linalg.norm(mesh.vertices - ring_centers, axis=1), 0.02, rtol=1e-9)

    v = mesh.vertices[mesh.faces]
    face_normals = np.cross(v[:, 1] - v[:, 0], v[:, 3] - v[:, 0])
    outward = v.mean(axis=1) - ring_centers[mesh.faces[:, 0]]
    assert np.mean(np.sum(face_normals * outward, axis=1) > 0) > 0.99


def test_tube_mesh_variable_radius_and_band(knot):
    p = evaluate(knot, adaptive_parameters(knot, 200))
    frames = parallel_transport_frames(p)
    radii = np.linspace(0.01, 0.03, 200)
    mesh = tube_mesh(p, frames, radius=radii, segments=8, aspect=0.2)
    rings = mesh.vertices.reshape(200, 8, 3) - p[:, None, :]
    # Halbachse in Normalenrichtung = radius, in Binormalenrichtung = 0.2 * radius.
    np.testing.assert_allclose(np.linalg.norm(rings[:, 0], axis=1), radii, rtol=1e-9)
    np.testing.assert_allclose(np.linalg.norm(rings[:, 2], axis=1), 0.2 * radii, rtol=1e-9)


def test_write_obj(tmp_path, knot):
    p = evaluate(knot, adaptive_parameters(knot, 50))
    mesh = tube_mesh(p, parallel_transport_frames(p), radius=0.05, segments=6)
    path = tmp_path / "knot.obj"
    write_obj(path, mesh.vertices, mesh.faces)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert sum(line.startswith("v ") for line in lines) == 300
    assert sum(line.startswith("f ") for line in lines) == 300

    curve_path = tmp_path / "curve.obj"
    write_obj(curve_path, p, closed_line=True)
    last = curve_path.read_text(encoding="utf-8").splitlines()[-1]
    assert last.startswith("l 1 ") and last.endswith(" 1")
