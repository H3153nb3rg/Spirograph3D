"""Verläufe: ein Wert wandert zwischen Start und Ende, mit wählbarer Kurvenform.

Ein ``Profile`` bildet einen Anteil x in [0, 1] (in Modus E die Höhe im Stapel) auf
einen Wert ab:

    wert(x) = start + (end - start) * form(x)

``form`` liefert meist Werte in [0, 1]. Formen:

* ``linear``     gleichmäßig
* ``smooth``     sanft an und aus (Smootherstep)
* ``ease_in``    langsam beginnen, ``power`` bestimmt wie stark (x^power)
* ``ease_out``   langsam enden (1 - (1 - x)^power)
* ``sine``       Welle: start -> end -> start, ``cycles`` Wellen über die ganze Höhe
* ``triangle``   Zickzack wie ``sine``, aber mit geraden Flanken
* ``bulge``      Bauch: start unten und oben, end in der Mitte (sin(pi x)^power)
* ``steps``      Treppe mit ``cycles`` Stufen (mindestens 2)
* ``points``     frei: ``points`` sind Stützwerte von form in gleichen Abständen
                 (z. B. [0, 1, 0.3, 0.8]), dazwischen weich ohne Überschwingen

``phase`` verschiebt ``sine`` und ``triangle`` (Anteil einer Welle, 0.5 = halbe Welle).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import ClassVar

import numpy as np

SHAPES = ("linear", "smooth", "ease_in", "ease_out", "sine", "triangle", "bulge", "steps",
          "points")


def _monotone_cubic(values: np.ndarray, x: np.ndarray) -> np.ndarray:
    """Weiche Kurve durch gleichabständige Stützwerte ohne Überschwingen (Fritsch-Carlson)."""
    n = len(values)
    if n == 1:
        return np.full_like(x, values[0])
    h = 1.0 / (n - 1)
    delta = np.diff(values) / h
    m = np.zeros(n)
    m[0], m[-1] = delta[0], delta[-1]
    for k in range(1, n - 1):
        if delta[k - 1] * delta[k] > 0:
            m[k] = 2.0 / (1.0 / delta[k - 1] + 1.0 / delta[k])  # harmonisches Mittel
    pos = np.clip(x, 0.0, 1.0) / h
    i = np.minimum(np.floor(pos).astype(int), n - 2)
    u = pos - i
    h00 = (1 + 2 * u) * (1 - u) ** 2
    h10 = u * (1 - u) ** 2
    h01 = u * u * (3 - 2 * u)
    h11 = u * u * (u - 1)
    return h00 * values[i] + h10 * h * m[i] + h01 * values[i + 1] + h11 * h * m[i + 1]


def shape_value(x, shape: str, cycles: float = 1.0, power: float = 2.0, phase: float = 0.0,
                points=()) -> np.ndarray:
    """Form an den Stellen ``x`` (Zahl oder Feld), meist in [0, 1]."""
    x = np.clip(np.asarray(x, dtype=float), 0.0, 1.0)
    if shape == "linear":
        return x
    if shape == "smooth":
        return x * x * x * (x * (6 * x - 15) + 10)
    if shape == "ease_in":
        return x ** power
    if shape == "ease_out":
        return 1.0 - (1.0 - x) ** power
    if shape == "sine":
        return 0.5 - 0.5 * np.cos(2 * math.pi * (cycles * x + phase))
    if shape == "triangle":
        w = np.mod(cycles * x + phase, 1.0)
        return 1.0 - np.abs(1.0 - 2.0 * w)
    if shape == "bulge":
        return np.sin(math.pi * x) ** power
    if shape == "steps":
        n = max(2, int(round(cycles)))
        return np.minimum(np.floor(x * n), n - 1) / (n - 1)
    if shape == "points":
        return _monotone_cubic(np.asarray(points, dtype=float), x)
    raise ValueError(f"unbekannte Kurvenform {shape!r}")


@dataclass
class Profile:
    """Ein Wert, der mit dem Anteil x von ``start`` nach ``end`` wandert."""

    KEYS: ClassVar[tuple] = ("start", "end", "shape", "cycles", "power", "phase", "points")

    start: float = 0.0
    end: float = 0.0
    shape: str = "linear"
    cycles: float = 1.0  # sine, triangle: Anzahl Wellen; steps: Anzahl Stufen
    power: float = 2.0  # ease_in, ease_out, bulge: Stärke
    phase: float = 0.0  # sine, triangle: Verschiebung in Wellen
    points: list[float] = field(default_factory=list)  # nur bei shape = points

    def __post_init__(self) -> None:
        self.start, self.end = float(self.start), float(self.end)
        self.cycles, self.power, self.phase = float(self.cycles), float(self.power), float(self.phase)
        self.points = [float(v) for v in self.points]
        if self.shape not in SHAPES:
            raise ValueError(f"shape {self.shape!r} ist nicht erlaubt, erlaubt sind {list(SHAPES)}")
        if self.cycles <= 0:
            raise ValueError("cycles muss größer als 0 sein")
        if self.power <= 0:
            raise ValueError("power muss größer als 0 sein")
        if self.shape == "steps" and round(self.cycles) < 2:
            raise ValueError("steps braucht cycles >= 2 (Anzahl Stufen)")
        if self.shape == "points" and len(self.points) < 2:
            raise ValueError("points braucht mindestens zwei Stützwerte")

    @property
    def constant(self) -> bool:
        return self.start == self.end

    def __call__(self, x) -> np.ndarray:
        if self.constant:
            return np.full(np.shape(x), self.start)
        f = shape_value(x, self.shape, self.cycles, self.power, self.phase, self.points)
        return self.start + (self.end - self.start) * f

    def to_dict(self) -> dict:
        return {"start": self.start, "end": self.end, "shape": self.shape, "cycles": self.cycles,
                "power": self.power, "phase": self.phase, "points": list(self.points)}

    @classmethod
    def _kwargs(cls, data: dict, extra: tuple = ()) -> dict:
        if not isinstance(data, dict):
            raise ValueError("Verlauf muss ein Objekt sein")
        unknown = sorted(set(data) - set(cls.KEYS) - set(extra))
        if unknown:
            raise ValueError(f"unbekannte Schlüssel {unknown}")
        return dict(data)

    @classmethod
    def from_dict(cls, data: dict, default: float = 0.0) -> "Profile":
        kw = cls._kwargs(data)
        kw.setdefault("start", default)
        kw.setdefault("end", kw["start"])
        return cls(**kw)
