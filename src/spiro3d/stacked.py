"""Modus E: gestapelte Schichten (Vase, Turm, Skulptur).

Viele Kurven liegen übereinander. Jede Schicht ist eine Figur aus Modus D (``base``),
deren Werte mit der Höhe wandern. Der Anteil x in [0, 1] läuft von der untersten zur
obersten Schicht. Für jede Schicht gilt:

    Kreis i:  Radius r_i(x), Phase phi_i(x)  (aus ``ramps``, sonst wie in ``base``)
    Kurve:    p(t, x) = Epizykel-Summe wie in Modus D
    Breite:   x- und y-Werte mal ``scale(x)``
    Drehung:  um die senkrechte Achse um ``rotation_deg(x)`` Grad
    Höhe:     z + x * height * Breite

``Breite`` ist der größte Durchmesser der Grundfigur (2 * Summe der Radien), damit
``height`` als Verhältnis Höhe : Breite unabhängig vom Maßstab ist.

Frequenzen und Präzession wandern nicht: Alle Schichten schließen sich nach derselben
Periode, und gleiche t gehören über die Höhe zusammen. Das nutzen die senkrechten
Linien (``verticals``): Sie verbinden die Punkte mit gleichem t durch alle Schichten.

``p(t, x)`` ist eine Fläche; Modus F (Fläche statt Kurve) kann darauf aufbauen.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import ClassVar

import numpy as np

from .epicycles import EpicycleParams, closing_period, plane_basis
from .profiles import Profile
from .sampling import adaptive_parameters
from .strands import Strand

RAMP_VALUES = ("radius", "phase")
MIN_LAYER_POINTS = 32  # weniger Punkte je Schicht machen auch die Vorschau zu eckig


@dataclass
class Ramp(Profile):
    """Ein Wert eines Kreises, der mit der Höhe wandert. ``start``/``end`` sind absolut
    (Radius in Einheiten, Phase im Bogenmaß)."""

    KEYS: ClassVar[tuple] = Profile.KEYS + ("circle", "value")

    circle: int = 1  # Nummer des Kreises, ab 1 wie im Panel
    value: str = "radius"

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.circle, int) or self.circle < 1:
            raise ValueError("circle muss eine ganze Zahl ab 1 sein")
        if self.value not in RAMP_VALUES:
            raise ValueError(f"value {self.value!r} ist nicht erlaubt, erlaubt sind "
                             f"{list(RAMP_VALUES)}")

    def to_dict(self) -> dict:
        return {"circle": self.circle, "value": self.value, **super().to_dict()}

    @classmethod
    def from_dict(cls, data: dict) -> "Ramp":
        kw = cls._kwargs(data)
        kw.setdefault("end", kw.get("start", 0.0))
        return cls(**kw)


def _profile(data, default: float, name: str) -> Profile:
    if data is None:
        return Profile(start=default, end=default)
    try:
        return Profile.from_dict(data, default=default)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name}: {exc}") from exc


@dataclass
class LayeredParams:
    """Alle Parameter von Modus E."""

    base: EpicycleParams = field(default_factory=EpicycleParams)
    layers: int = 40
    height: float = 1.2  # Höhe : Breite
    scale: Profile = field(default_factory=lambda: Profile(start=1.0, end=1.0))
    rotation_deg: Profile = field(default_factory=lambda: Profile(start=0.0, end=0.0))
    ramps: list[Ramp] = field(default_factory=list)
    verticals: int = 0  # senkrechte Linien durch gleiche Kurvenpunkte

    def __post_init__(self) -> None:
        if not isinstance(self.layers, int) or not 2 <= self.layers <= 1000:
            raise ValueError("layers muss eine ganze Zahl in [2, 1000] sein")
        self.height = float(self.height)
        if self.height < 0:
            raise ValueError("height darf nicht negativ sein")
        if not isinstance(self.verticals, int) or not 0 <= self.verticals <= 1000:
            raise ValueError("verticals muss eine ganze Zahl in [0, 1000] sein")
        n = len(self.base.circles)
        seen = set()
        for k, ramp in enumerate(self.ramps, start=1):
            if ramp.circle > n:
                raise ValueError(f"ramps[{k}]: Kreis {ramp.circle} gibt es nicht "
                                 f"(die Figur hat {n} Kreise)")
            key = (ramp.circle, ramp.value)
            if key in seen:
                raise ValueError(f"ramps[{k}]: Kreis {ramp.circle} {ramp.value} hat schon "
                                 "einen Verlauf")
            seen.add(key)

    # ------------------------------------------------------------------ Format

    def to_dict(self) -> dict:
        return {
            "mode": "layers",
            "base": {"circles": self.base.to_dict()["circles"]},
            "layers": self.layers,
            "height": self.height,
            "scale": self.scale.to_dict(),
            "rotation_deg": self.rotation_deg.to_dict(),
            "ramps": [r.to_dict() for r in self.ramps],
            "verticals": self.verticals,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "LayeredParams":
        data = dict(data)
        if data.pop("mode", "layers") != "layers":
            raise ValueError("LayeredParams erwartet mode = layers")
        known = {"base", "layers", "height", "scale", "rotation_deg", "ramps", "verticals"}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ValueError(f"unbekannte Schlüssel {unknown}")
        base = data.get("base")
        if not isinstance(base, dict) or "circles" not in base:
            raise ValueError("base: Grundfigur mit circles fehlt")
        extra = sorted(set(base) - {"circles", "mode"})
        if extra:
            raise ValueError(f"base: unbekannte Schlüssel {extra}")
        ramps = []
        for k, item in enumerate(data.get("ramps", []), start=1):
            try:
                ramps.append(Ramp.from_dict(item))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"ramps[{k}]: {exc}") from exc
        return cls(
            base=EpicycleParams.from_dict({"mode": "epicycles", "circles": base["circles"]}),
            layers=data.get("layers", 40),
            height=data.get("height", 1.2),
            scale=_profile(data.get("scale"), 1.0, "scale"),
            rotation_deg=_profile(data.get("rotation_deg"), 0.0, "rotation_deg"),
            ramps=ramps,
            verticals=data.get("verticals", 0),
        )

    # ------------------------------------------------------------------ Fläche

    def period(self) -> float:
        """Schließperiode jeder Schicht (gleich für alle, Frequenzen wandern nicht)."""
        return closing_period(self.base)

    def width(self) -> float:
        """Größter Durchmesser der Grundfigur."""
        return 2.0 * sum(abs(c.radius) for c in self.base.circles)

    def layer_fractions(self) -> np.ndarray:
        return np.linspace(0.0, 1.0, self.layers)

    def surface(self, t, x) -> np.ndarray:
        """Punkte p(t, x) für gleich lange Felder ``t`` und ``x``; Ergebnis (N, 3)."""
        t = np.asarray(t, dtype=float).ravel()
        x = np.broadcast_to(np.asarray(x, dtype=float), t.shape).ravel()
        ramps = {(r.circle, r.value): r for r in self.ramps}
        points = np.zeros((t.size, 3))
        for i, c in enumerate(self.base.circles, start=1):
            u, v = plane_basis(c.axis)
            radius = ramps[(i, "radius")](x) if (i, "radius") in ramps else c.radius
            phase = ramps[(i, "phase")](x) if (i, "phase") in ramps else c.phase
            angle = float(c.freq) * t + phase
            radius = np.broadcast_to(radius, t.shape)[:, None]
            contribution = radius * (np.cos(angle)[:, None] * u + np.sin(angle)[:, None] * v)
            if c.precession != 0:
                psi = float(c.precession) * t
                cos_p, sin_p = np.cos(psi), np.sin(psi)
                px, py = contribution[:, 0].copy(), contribution[:, 1].copy()
                contribution[:, 0] = px * cos_p - py * sin_p
                contribution[:, 1] = px * sin_p + py * cos_p
            points += contribution

        scale = self.scale(x)
        rot = np.radians(self.rotation_deg(x))
        cos_r, sin_r = np.cos(rot), np.sin(rot)
        px, py = points[:, 0] * scale, points[:, 1] * scale
        points[:, 0] = px * cos_r - py * sin_r
        points[:, 1] = px * sin_r + py * cos_r
        points[:, 2] += x * self.height * self.width()
        return points

    def layer_curve(self, x: float):
        """Kurvenfunktion t -> Punkte der Schicht bei Anteil ``x``."""
        return lambda t: self.surface(t, np.full(np.shape(t), x))

    # ------------------------------------------------------------------ Stränge

    def strands(self, points: int, curvature_weight: float = 1.0,
                oversample: int = 8) -> list[Strand]:
        """Alle Schichten (geschlossen) und senkrechten Linien (offen).

        ``points`` gilt für die ganze Figur und wird auf die Schichten verteilt.
        Gezeichnet wird Schicht für Schicht von unten nach oben; die senkrechten Linien
        wachsen mit.
        """
        period = self.period()
        n_layers = self.layers
        per_layer = max(MIN_LAYER_POINTS, points // n_layers)
        out: list[Strand] = []
        for k, x in enumerate(self.layer_fractions()):
            curve = self.layer_curve(float(x))
            t = adaptive_parameters(curve, per_layer, period=period,
                                    curvature_weight=curvature_weight, oversample=oversample)
            frac = t / period
            out.append(Strand(points=curve(t), t=frac, pen_local=frac, closed=True,
                              offset=k / n_layers, span=1.0 / n_layers))
        if self.verticals:
            # Punktzahl so, dass jede Schichthöhe genau getroffen wird.
            per_gap = max(8, -(-MIN_LAYER_POINTS // (n_layers - 1)))
            m = (n_layers - 1) * per_gap + 1
            x = np.linspace(0.0, 1.0, m)
            for j in range(self.verticals):
                t0 = j * period / self.verticals
                pts = self.surface(np.full(m, t0), x)
                out.append(Strand(points=pts, t=np.full(m, t0 / period), pen_local=x,
                                  closed=False, offset=0.0, span=(n_layers - 1) / n_layers))
        return out
