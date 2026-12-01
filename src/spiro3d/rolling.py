"""Modus G: Rad auf einer Raumkurve.

Statt in einem Ring rollt ein Rad entlang einer geschlossenen Führungskurve c(u).
Die Radscheibe steht quer zur Kurve; ihre Lage bestimmt ein Rahmen (Normale n,
Binormale b). Der Stift sitzt im Abstand ``pen`` vom Radmittelpunkt:

    p(t) = c(u) + pen * (n(u) cos(theta) + b(u) sin(theta))
    theta = 2 pi * turns * s / L + phase

s ist die zurückgelegte Bogenlänge, L die Länge der Führungskurve. ``turns`` ist die
Zahl der Radumdrehungen pro Umlauf (entspricht L / (2 pi r) bei Radradius r). Ist
turns ein Bruch a/b, schließt sich die Kurve nach b Umläufen.

Führungskurven: Torusknoten oder eine beliebige Epizykel-Kette aus Modus D.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from fractions import Fraction

import numpy as np

from .epicycles import EpicycleParams, _as_fraction, _fraction_to_json
from .frames import frenet_frames, parallel_transport_frames

FRAMES = ("parallel", "frenet")

# Zuletzt berechnete Führungstabellen. Beim Schieben von Reglern für Rad, Stift oder
# Phase bleibt die Führungskurve gleich und muss nicht neu berechnet werden.
_TABLE_CACHE: dict[str, "_GuideTable"] = {}
_TABLE_CACHE_SIZE = 8


@dataclass
class TorusKnot:
    """(p, q)-Torusknoten: p Umläufe um die z-Achse, q Umläufe um die Seele des Torus."""

    p: int = 2
    q: int = 3
    major: float = 1.0
    minor: float = 0.4

    def __post_init__(self) -> None:
        if not (isinstance(self.p, int) and isinstance(self.q, int)) or self.p == 0:
            raise ValueError("p und q müssen ganze Zahlen sein, p ungleich 0")
        if self.major <= 0 or self.minor < 0:
            raise ValueError("major muss größer als 0, minor mindestens 0 sein")

    def period(self) -> float:
        return 2 * math.pi

    def evaluate(self, u) -> np.ndarray:
        u = np.asarray(u, dtype=float)
        ring = self.major + self.minor * np.cos(self.q * u)
        return np.stack(
            [ring * np.cos(self.p * u), ring * np.sin(self.p * u), self.minor * np.sin(self.q * u)],
            axis=1,
        )

    def to_dict(self) -> dict:
        return {"type": "torus_knot", "p": self.p, "q": self.q, "major": self.major,
                "minor": self.minor}


def guide_from_dict(data: dict):
    kind = data.get("type")
    rest = {k: v for k, v in data.items() if k != "type"}
    if kind == "torus_knot":
        unknown = sorted(set(rest) - {"p", "q", "major", "minor"})
        if unknown:
            raise ValueError(f"guide: unbekannte Schlüssel {unknown}")
        return TorusKnot(**rest)
    if kind == "epicycles":
        return EpicycleParams.from_dict({"mode": "epicycles", **rest})
    raise ValueError(f"guide: unbekannter Typ {kind!r}, erlaubt sind torus_knot, epicycles")


def guide_to_dict(guide) -> dict:
    if isinstance(guide, EpicycleParams):
        return {"type": "epicycles", "circles": guide.to_dict()["circles"]}
    return guide.to_dict()


@dataclass
class _GuideTable:
    """Dicht abgetastete Führungskurve mit Rahmen und Bogenlänge, gleichmäßig in u."""

    period: float
    tangent: np.ndarray
    normal: np.ndarray
    binormal: np.ndarray
    arc: np.ndarray  # Bogenlänge an jedem Gitterpunkt, arc[0] = 0
    length: float


@dataclass
class RollingParams:
    """Alle Parameter von Modus G."""

    guide: object = field(default_factory=TorusKnot)  # TorusKnot oder EpicycleParams
    turns: Fraction | float | int | str = Fraction(37, 2)
    pen: float = 0.25
    phase: float = 0.0
    frame: str = "parallel"
    twist: int = 0
    guide_samples: int = 20000

    def __post_init__(self) -> None:
        self.turns = _as_fraction(self.turns)
        if self.frame not in FRAMES:
            raise ValueError(f"frame {self.frame!r} ist nicht erlaubt, erlaubt sind {list(FRAMES)}")
        if not isinstance(self.twist, int):
            raise ValueError("twist muss eine ganze Zahl sein")
        if not isinstance(self.guide_samples, int) or self.guide_samples < 100:
            raise ValueError("guide_samples muss mindestens 100 sein")
        if self.pen < 0:
            raise ValueError("pen darf nicht negativ sein")

    # ------------------------------------------------------------------ Format

    def to_dict(self) -> dict:
        return {
            "mode": "rolling",
            "guide": guide_to_dict(self.guide),
            "turns": _fraction_to_json(self.turns),
            "pen": self.pen,
            "phase": self.phase,
            "frame": self.frame,
            "twist": self.twist,
            "guide_samples": self.guide_samples,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RollingParams":
        data = dict(data)
        if data.pop("mode", "rolling") != "rolling":
            raise ValueError("RollingParams erwartet mode = rolling")
        known = {"guide", "turns", "pen", "phase", "frame", "twist", "guide_samples"}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ValueError(f"unbekannte Schlüssel {unknown}")
        guide = guide_from_dict(data.pop("guide", {"type": "torus_knot"}))
        for key in ("pen", "phase"):
            if key in data:
                data[key] = float(data[key])
        return cls(guide=guide, **data)

    # ------------------------------------------------------------------ Kurve

    def loops(self) -> int:
        """Umläufe um die Führungskurve, bis sich die Kurve schließt."""
        return self.turns.denominator

    def period(self) -> float:
        return self.guide.period() * self.loops()

    def wheel_radius(self) -> float:
        """Radradius, der zu ``turns`` passt (nur zur Information)."""
        if self.turns == 0:
            return math.inf
        return self._table().length / (2 * math.pi * abs(float(self.turns)))

    def _table(self) -> _GuideTable:
        key = json.dumps([guide_to_dict(self.guide), self.frame, self.twist, self.guide_samples])
        if key in _TABLE_CACHE:
            return _TABLE_CACHE[key]
        period = self.guide.period()
        m = self.guide_samples
        u = np.arange(m) * (period / m)
        points = self.guide.evaluate(u)
        if self.frame == "frenet":
            frames = frenet_frames(points)
        else:
            frames = parallel_transport_frames(points, twist=self.twist)
        seg = np.linalg.norm(np.roll(points, -1, axis=0) - points, axis=1)
        arc = np.concatenate([[0.0], np.cumsum(seg)])  # Länge m + 1, arc[m] = L
        table = _GuideTable(period, frames.tangent, frames.normal, frames.binormal, arc,
                            float(arc[-1]))
        if len(_TABLE_CACHE) >= _TABLE_CACHE_SIZE:
            _TABLE_CACHE.pop(next(iter(_TABLE_CACHE)))
        _TABLE_CACHE[key] = table
        return table

    def evaluate(self, t) -> np.ndarray:
        t = np.asarray(t, dtype=float)
        tab = self._table()
        m = len(tab.tangent)
        loop = np.floor(t / tab.period)
        u = t - loop * tab.period
        pos = u / tab.period * m
        i0 = np.floor(pos).astype(int) % m
        i1 = (i0 + 1) % m
        f = (pos - np.floor(pos))[:, None]

        def lerp(a):
            return (1 - f) * a[i0] + f * a[i1]

        tangent = lerp(tab.tangent)
        tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
        normal = lerp(tab.normal)
        normal -= np.sum(normal * tangent, axis=1, keepdims=True) * tangent
        normal /= np.linalg.norm(normal, axis=1, keepdims=True)
        binormal = np.cross(tangent, normal)

        arc_at_i0 = tab.arc[i0]
        seg = tab.arc[i0 + 1] - arc_at_i0
        s = loop * tab.length + arc_at_i0 + f[:, 0] * seg
        theta = 2 * math.pi * float(self.turns) * s / tab.length + self.phase

        center = self.guide.evaluate(u)
        return center + self.pen * (normal * np.cos(theta)[:, None]
                                    + binormal * np.sin(theta)[:, None])
