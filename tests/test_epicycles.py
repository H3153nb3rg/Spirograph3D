import math
from fractions import Fraction

import numpy as np
import pytest

from spiro3d import Circle, EpicycleParams, closing_period, epitrochoid, evaluate, hypotrochoid


def test_hypotrochoid_matches_classic_formula():
    R, r, d = 5.0, 3.0, 2.0
    t = np.linspace(0, 6 * math.pi, 500)
    p = evaluate(hypotrochoid(R, r, d), t)
    k = (R - r) / r
    np.testing.assert_allclose(p[:, 0], (R - r) * np.cos(t) + d * np.cos(k * t), atol=1e-12)
    np.testing.assert_allclose(p[:, 1], (R - r) * np.sin(t) - d * np.sin(k * t), atol=1e-12)
    np.testing.assert_allclose(p[:, 2], 0.0, atol=1e-12)


def test_epitrochoid_matches_classic_formula():
    R, r, d = 3.0, 1.0, 0.5
    t = np.linspace(0, 2 * math.pi, 300)
    p = evaluate(epitrochoid(R, r, d), t)
    k = (R + r) / r
    np.testing.assert_allclose(p[:, 0], (R + r) * np.cos(t) - d * np.cos(k * t), atol=1e-12)
    np.testing.assert_allclose(p[:, 1], (R + r) * np.sin(t) - d * np.sin(k * t), atol=1e-12)


@pytest.mark.parametrize(
    "R, r, expected_turns",
    [(5, 3, 3), (10, 4, 2), (96, 36, 3), (7, 1, 1)],
)
def test_closing_period_matches_spirograph_rule(R, r, expected_turns):
    # Klassische Regel: T = 2 pi * r / ggT(R, r)
    assert expected_turns == r // math.gcd(R, r)
    assert closing_period(hypotrochoid(R, r, 1.0)) == pytest.approx(2 * math.pi * expected_turns)


def test_curve_closes_after_period_but_not_before():
    params = EpicycleParams(
        circles=[
            Circle(1.0, 1),
            Circle(0.4, "-7/3", 0.3, (0.2, 0.0, 1.0)),
            Circle(0.15, "19/2", 1.1, (1.0, 0.0, 0.3), precession="1/5"),
        ]
    )
    T = closing_period(params)
    assert T == pytest.approx(2 * math.pi * 30)
    p0, pT = evaluate(params, [0.0, T])
    np.testing.assert_allclose(p0, pT, atol=1e-9)
    p_half = evaluate(params, [T / 2])[0]
    assert np.linalg.norm(p_half - p0) > 1e-3


def test_integer_frequencies_close_after_two_pi():
    params = EpicycleParams(circles=[Circle(1, 1), Circle(0.5, -4), Circle(0.2, 9, axis=(1, 0, 0))])
    assert closing_period(params) == pytest.approx(2 * math.pi)


def test_common_factor_shortens_period():
    # Frequenzen 2 und 4: die Kurve schließt sich schon nach pi.
    params = EpicycleParams(circles=[Circle(1, 2), Circle(0.3, 4)])
    assert closing_period(params) == pytest.approx(math.pi)


def test_tilted_circle_leaves_the_plane():
    params = EpicycleParams(circles=[Circle(1.0, 1, axis=(1.0, 0.0, 0.0))])
    p = evaluate(params, np.linspace(0, 2 * math.pi, 100))
    np.testing.assert_allclose(p[:, 0], 0.0, atol=1e-12)
    np.testing.assert_allclose(np.linalg.norm(p, axis=1), 1.0)
    assert np.ptp(p[:, 2]) > 1.9


def test_params_roundtrip_through_dict():
    params = EpicycleParams(
        circles=[Circle(1.0, 1), Circle(0.42, "-7/3", 0.3, (0.2, 0, 1), precession=Fraction(1, 5))]
    )
    data = params.to_dict()
    assert data["circles"][1]["freq"] == "-7/3"
    restored = EpicycleParams.from_dict(data)
    t = np.linspace(0, 10, 50)
    np.testing.assert_array_equal(evaluate(params, t), evaluate(restored, t))


def test_float_frequency_is_rounded_to_fraction():
    assert Circle(1.0, 0.75).freq == Fraction(3, 4)


def test_unknown_mode_is_rejected():
    with pytest.raises(ValueError):
        EpicycleParams.from_dict({"mode": "sphere", "circles": []})
