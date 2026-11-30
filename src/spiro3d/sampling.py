"""Abtastung geschlossener Kurven.

Für den Druck braucht eine Kurve viele Stützpunkte, aber nicht überall gleich viele:
In engen Schleifen müssen sie dichter liegen als auf langen, flachen Bögen.
``adaptive_parameters`` verteilt die Punkte nach Bogenlänge und Krümmung.

Alle Funktionen arbeiten mit beliebigen Kurven ``curve(t) -> (N, 3)``, damit spätere
Modi (z. B. Rad auf Raumkurve) dieselbe Abtastung nutzen.
"""

from __future__ import annotations

from typing import Callable, Union

import numpy as np

from .epicycles import EpicycleParams, closing_period, evaluate

Curve = Callable[[np.ndarray], np.ndarray]
CurveLike = Union[EpicycleParams, Curve]

# Obergrenze für Krümmung * Größe, damit Spitzen (Geschwindigkeit 0) nicht alle Punkte schlucken.
MAX_RELATIVE_CURVATURE = 100.0


def _resolve(curve: CurveLike, period: float | None) -> tuple[Curve, float]:
    if isinstance(curve, EpicycleParams):
        params = curve
        return (lambda t: evaluate(params, t)), (period or closing_period(params))
    if period is None:
        raise ValueError("Für eine Kurvenfunktion muss die Periode angegeben werden")
    return curve, period


def uniform_parameters(curve: CurveLike, n: int, period: float | None = None) -> np.ndarray:
    """n gleichmäßig verteilte Parameterwerte in [0, T), ohne doppelten Endpunkt."""
    _, period = _resolve(curve, period)
    return np.arange(n) * (period / n)


def periodic_derivatives(points: np.ndarray, h: float) -> tuple[np.ndarray, np.ndarray]:
    """Erste und zweite Ableitung einer geschlossenen, gleichmäßig abgetasteten Kurve."""
    forward = np.roll(points, -1, axis=0)
    backward = np.roll(points, 1, axis=0)
    d1 = (forward - backward) / (2 * h)
    d2 = (forward - 2 * points + backward) / (h * h)
    return d1, d2


def adaptive_parameters(
    curve: CurveLike,
    n: int,
    period: float | None = None,
    curvature_weight: float = 1.0,
    oversample: int = 8,
) -> np.ndarray:
    """n Parameterwerte in [0, T), verteilt nach Bogenlänge und Krümmung.

    Die Dichte pro Bogenlänge ist proportional zu ``1 + curvature_weight * kappa * rho``.
    rho ist die Größe der Kurve (größter Abstand vom Schwerpunkt), damit das Gewicht
    nicht vom Maßstab abhängt. ``curvature_weight = 0`` ergibt reine Bogenlängen-Abtastung.
    """
    if n < 3:
        raise ValueError("n muss mindestens 3 sein")
    func, period = _resolve(curve, period)

    m = n * oversample
    h = period / m
    t_dense = np.arange(m) * h
    points = func(t_dense)
    d1, d2 = periodic_derivatives(points, h)

    speed = np.linalg.norm(d1, axis=1)
    cross = np.linalg.norm(np.cross(d1, d2), axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        kappa = np.where(speed > 1e-12, cross / speed**3, 0.0)
    rho = np.max(np.linalg.norm(points - points.mean(axis=0), axis=1))
    relative = np.minimum(kappa * rho, MAX_RELATIVE_CURVATURE)

    density = speed * (1.0 + curvature_weight * relative)
    if not np.any(density > 0):
        return t_dense[::oversample][:n]

    # Kumulierte Dichte über [0, T]; Zielpunkte gleichmäßig in dieser Größe verteilen.
    cumulative = np.concatenate([[0.0], np.cumsum(density)])
    cumulative /= cumulative[-1]
    t_grid = np.append(t_dense, period)
    targets = np.arange(n) / n
    return np.interp(targets, cumulative, t_grid)
