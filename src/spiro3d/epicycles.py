"""Modus D: Epizykel-Kette im Raum.

Die Kurve ist eine Summe rotierender Kreise. Kreis i hat Radius r_i, Frequenz w_i,
Phase phi_i und eine Drehebene, die durch ihre Normale (``axis``) festgelegt ist:

    p(t) = sum_i  r_i * (u_i cos(w_i t + phi_i) + v_i sin(w_i t + phi_i))

Optional dreht sich die Ebene eines Kreises zusätzlich um die globale z-Achse
(Präzession) mit der Frequenz ``precession``.

Frequenzen dürfen rational sein (z. B. "2/3"). Dann schließt sich die Kurve nach
einer endlichen Periode, die ``closing_period`` exakt berechnet.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from fractions import Fraction
from functools import reduce

import numpy as np

# Größter Nenner, auf den Gleitkommafrequenzen gerundet werden.
MAX_DENOMINATOR = 1000


def _as_fraction(value: float | int | str | Fraction) -> Fraction:
    """Wandelt eine Frequenz in einen Bruch um ("2/3", 0.5, 3 ...)."""
    if isinstance(value, Fraction):
        return value
    if isinstance(value, str):
        return Fraction(value.strip())
    return Fraction(value).limit_denominator(MAX_DENOMINATOR)


def _fraction_to_json(value: Fraction) -> int | str:
    return value.numerator if value.denominator == 1 else f"{value.numerator}/{value.denominator}"


def plane_basis(axis) -> tuple[np.ndarray, np.ndarray]:
    """Zwei orthonormale Vektoren (u, v), die die Ebene senkrecht zu ``axis`` aufspannen.

    Deterministisch gewählt: für axis = z ergibt sich u = x, v = y, also die
    klassische 2D-Ebene.
    """
    a = np.asarray(axis, dtype=float)
    norm = np.linalg.norm(a)
    if norm == 0:
        raise ValueError("Achse darf nicht der Nullvektor sein")
    a = a / norm
    ref = np.array([0.0, 1.0, 0.0])
    if abs(a @ ref) > 0.9:
        ref = np.array([0.0, 0.0, 1.0])
    u = np.cross(ref, a)
    u /= np.linalg.norm(u)
    v = np.cross(a, u)
    return u, v


@dataclass
class Circle:
    """Ein Kreis der Epizykel-Kette."""

    radius: float
    freq: Fraction | float | int | str = 1
    phase: float = 0.0
    axis: tuple[float, float, float] = (0.0, 0.0, 1.0)
    precession: Fraction | float | int | str = 0

    def __post_init__(self) -> None:
        self.freq = _as_fraction(self.freq)
        self.precession = _as_fraction(self.precession)
        self.axis = tuple(float(c) for c in self.axis)
        if len(self.axis) != 3:
            raise ValueError("axis braucht drei Komponenten")

    def to_dict(self) -> dict:
        return {
            "radius": self.radius,
            "freq": _fraction_to_json(self.freq),
            "phase": self.phase,
            "axis": list(self.axis),
            "precession": _fraction_to_json(self.precession),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Circle":
        return cls(
            radius=float(data["radius"]),
            freq=data.get("freq", 1),
            phase=float(data.get("phase", 0.0)),
            axis=tuple(data.get("axis", (0.0, 0.0, 1.0))),
            precession=data.get("precession", 0),
        )


@dataclass
class EpicycleParams:
    """Alle Parameter, die eine Epizykel-Kurve bestimmen."""

    circles: list[Circle] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"mode": "epicycles", "circles": [c.to_dict() for c in self.circles]}

    def period(self) -> float:
        return closing_period(self)

    def evaluate(self, t) -> np.ndarray:
        return evaluate(self, t)

    @classmethod
    def from_dict(cls, data: dict) -> "EpicycleParams":
        mode = data.get("mode", "epicycles")
        if mode != "epicycles":
            raise ValueError(f"Unbekannter Modus: {mode!r}")
        return cls(circles=[Circle.from_dict(c) for c in data["circles"]])


def closing_period(params: EpicycleParams) -> float:
    """Kleinste Periode T (in t), nach der sich die Kurve sicher schließt.

    Jede Frequenz w = n/d ist ein gekürzter Bruch. T muss T*w/(2 pi) für alle
    Frequenzen ganzzahlig machen: T = 2 pi * L / g mit L = kgV aller Nenner und
    g = ggT aller Zähler nach Multiplikation mit L.
    """
    freqs = [f for c in params.circles for f in (c.freq, c.precession) if f != 0]
    if not freqs:
        return 2 * math.pi
    lcm_den = reduce(math.lcm, (f.denominator for f in freqs))
    numerators = [abs(int(f * lcm_den)) for f in freqs]
    g = reduce(math.gcd, numerators)
    return 2 * math.pi * lcm_den / g


def evaluate(params: EpicycleParams, t) -> np.ndarray:
    """Punkte der Kurve für die Parameterwerte ``t``; Ergebnis hat die Form (N, 3)."""
    t = np.asarray(t, dtype=float)
    points = np.zeros((t.size, 3))
    for c in params.circles:
        u, v = plane_basis(c.axis)
        angle = float(c.freq) * t + c.phase
        contribution = c.radius * (np.outer(np.cos(angle), u) + np.outer(np.sin(angle), v))
        if c.precession != 0:
            psi = float(c.precession) * t
            cos_p, sin_p = np.cos(psi), np.sin(psi)
            x, y = contribution[:, 0].copy(), contribution[:, 1].copy()
            contribution[:, 0] = x * cos_p - y * sin_p
            contribution[:, 1] = x * sin_p + y * cos_p
        points += contribution
    return points


def hypotrochoid(R: float, r: float, d: float) -> EpicycleParams:
    """Klassischer Spirograph: Rad (Radius r) rollt innen im Ring (Radius R), Stift im Abstand d."""
    ratio = Fraction(R - r).limit_denominator(MAX_DENOMINATOR) / Fraction(r).limit_denominator(
        MAX_DENOMINATOR
    )
    return EpicycleParams(circles=[Circle(radius=R - r, freq=1), Circle(radius=d, freq=-ratio)])


def epitrochoid(R: float, r: float, d: float) -> EpicycleParams:
    """Rad (Radius r) rollt außen um den Ring (Radius R), Stift im Abstand d."""
    ratio = Fraction(R + r).limit_denominator(MAX_DENOMINATOR) / Fraction(r).limit_denominator(
        MAX_DENOMINATOR
    )
    return EpicycleParams(
        circles=[Circle(radius=R + r, freq=1), Circle(radius=d, freq=ratio, phase=math.pi)]
    )
