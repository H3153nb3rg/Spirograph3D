"""Modus F: Fläche statt Kurve.

Eine Schar von Kurven wird zu einer Fläche verbunden. Grundlage ist dieselbe Fläche
p(t, s) wie in Modus E (``stacked.LayeredParams.surface``): t läuft entlang der Kurve,
s von 0 bis 1 durch die Schar, und mit s wandern Breite, Drehung und die Werte
einzelner Kreise. Ob die Schar dabei aufsteigt, bestimmt ``height``:

* ``height = 0``: alle Kurven liegen in einer Ebene, die Fläche ist eine **Membran**
  (wirkt nur, wenn sich mit s etwas ändert, z. B. Breite oder ein Radius).
* ``height > 0``: die Kurven steigen auf, die Fläche ist ein **Band** um die Figur.

Wie weit die Fläche reicht:

* ``t_start``, ``t_span``: welcher Teil der Kurve (Anteile der Periode). Bei
  ``t_span = 1`` läuft die Fläche einmal ganz herum; kleiner lässt sie offen, so dass
  man durch die Lücke die gegenüberliegende Seite sieht.
* ``s_closed``: die letzte Kurve wird wieder mit der ersten verbunden (Schlauch).
  Sinnvoll mit ``height = 0`` und Verläufen, die oben wieder beim Startwert ankommen
  (z. B. Welle oder Bauch).

Darstellung (``display``):

* ``sheet``: Fläche mit Dicke ``thickness`` (0 = hauchdünn, nur eine Lage)
* ``grid``: nur Linien, ``grid_curves`` Kurven der Schar und ``grid_lines`` Linien quer
  dazu, als Röhren mit ``body.radius``
* ``both``: Fläche und Gitter
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

import numpy as np

from .mesh import TubeMesh
from .sampling import adaptive_parameters
from .stacked import LayeredParams
from .strands import Strand

DISPLAYS = ("sheet", "grid", "both")


@dataclass
class Sheet:
    """Flächennetz mit Werten je Flächenpunkt (Gitter rows x cols)."""

    points: np.ndarray  # (rows * cols, 3), Mittelfläche
    normals: np.ndarray  # (rows * cols, 3)
    t: np.ndarray  # Farbverlauf entlang der Kurve 0..1
    s: np.ndarray  # Anteil in der Schar 0..1
    mesh: TubeMesh  # vertex_point zeigt auf die Flächenpunkte


@dataclass
class SurfaceParams(LayeredParams):
    """Alle Parameter von Modus F. ``layers`` ist hier die Auflösung in s (``rows``)."""

    KEYS: ClassVar[tuple] = ("base", "rows", "height", "scale", "rotation_deg", "ramps",
                             "s_closed", "t_start", "t_span", "display", "thickness",
                             "grid_curves", "grid_lines")

    height: float = 0.5
    s_closed: bool = False
    t_start: float = 0.0
    t_span: float = 1.0
    display: str = "sheet"
    thickness: float = 0.004
    grid_curves: int = 12
    grid_lines: int = 24

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.verticals:
            raise ValueError("verticals gibt es in Modus F nicht (dafür grid_lines)")
        if not isinstance(self.s_closed, bool):
            raise ValueError("s_closed muss true oder false sein")
        self.t_start, self.t_span = float(self.t_start), float(self.t_span)
        if not 0 < self.t_span <= 1:
            raise ValueError("t_span muss in (0, 1] liegen")
        if self.display not in DISPLAYS:
            raise ValueError(f"display {self.display!r} ist nicht erlaubt, erlaubt sind "
                             f"{list(DISPLAYS)}")
        self.thickness = float(self.thickness)
        if self.thickness < 0:
            raise ValueError("thickness darf nicht negativ sein")
        for name in ("grid_curves", "grid_lines"):
            value = getattr(self, name)
            if not isinstance(value, int) or not 0 <= value <= 1000:
                raise ValueError(f"{name} muss eine ganze Zahl in [0, 1000] sein")
        if self.display != "sheet" and self.grid_curves + self.grid_lines == 0:
            raise ValueError("Gitter ohne Linien: grid_curves oder grid_lines > 0 nötig")

    @property
    def rows(self) -> int:
        return self.layers

    @property
    def t_closed(self) -> bool:
        return self.t_span >= 1.0

    # ------------------------------------------------------------------ Format

    def to_dict(self) -> dict:
        d = super().to_dict()
        return {
            "mode": "surface",
            "base": d["base"],
            "rows": self.layers,
            **{k: d[k] for k in ("height", "scale", "rotation_deg", "ramps")},
            "s_closed": self.s_closed,
            "t_start": self.t_start,
            "t_span": self.t_span,
            "display": self.display,
            "thickness": self.thickness,
            "grid_curves": self.grid_curves,
            "grid_lines": self.grid_lines,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "SurfaceParams":
        data = dict(data)
        if data.pop("mode", "surface") != "surface":
            raise ValueError("SurfaceParams erwartet mode = surface")
        unknown = sorted(set(data) - set(cls.KEYS))
        if unknown:
            raise ValueError(f"unbekannte Schlüssel {unknown}")
        layered = {k: data[k] for k in ("base", "height", "scale", "rotation_deg", "ramps")
                   if k in data}
        layered["layers"] = data.get("rows", 80)
        layered.setdefault("height", 0.5)
        base = LayeredParams.from_dict({"mode": "layers", **layered})
        return cls(
            base=base.base, layers=base.layers, height=base.height, scale=base.scale,
            rotation_deg=base.rotation_deg, ramps=base.ramps,
            s_closed=data.get("s_closed", False), t_start=data.get("t_start", 0.0),
            t_span=data.get("t_span", 1.0), display=data.get("display", "sheet"),
            thickness=data.get("thickness", 0.004), grid_curves=data.get("grid_curves", 12),
            grid_lines=data.get("grid_lines", 24),
        )

    # ------------------------------------------------------------------ Abtastung

    def _s_values(self, n: int) -> np.ndarray:
        return np.arange(n) / n if self.s_closed else np.linspace(0.0, 1.0, n)

    def _t_values(self, n: int, curvature_weight: float, oversample: int) -> np.ndarray:
        """Gleiche t für alle Kurven, verteilt nach der mittleren Kurve der Schar."""
        period = self.period()
        t0 = self.t_start * period
        if self.t_closed:
            curve = self.layer_curve(0.5)
            t = adaptive_parameters(curve, n, period=period, curvature_weight=curvature_weight,
                                    oversample=oversample)
            return t0 + t
        # Offen: Anfang und Ende genau treffen; dichter, wo die Kurve stark gekrümmt ist.
        span = self.t_span * period
        dense = np.linspace(t0, t0 + span, n * oversample)
        pts = self.surface(dense, np.full(len(dense), 0.5))
        step = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        d1 = np.gradient(pts, axis=0)
        d2 = np.gradient(d1, axis=0)
        speed = np.linalg.norm(d1, axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            kappa = np.where(speed > 1e-12, np.linalg.norm(np.cross(d1, d2), axis=1)
                             / speed**3, 0.0)
        rho = np.max(np.linalg.norm(pts - pts.mean(axis=0), axis=1))
        weight = 1.0 + curvature_weight * np.minimum(kappa * rho / oversample, 100.0)
        cum = np.concatenate([[0.0], np.cumsum(step * 0.5 * (weight[1:] + weight[:-1]))])
        if cum[-1] <= 0:
            return np.linspace(t0, t0 + span, n)
        return np.interp(np.linspace(0.0, cum[-1], n), cum, dense)

    # ------------------------------------------------------------------ Fläche

    def sheet(self, points: int, curvature_weight: float = 1.0,
              oversample: int = 8) -> Sheet:
        """Flächennetz; ``points`` Flächenpunkte insgesamt (rows x Punkte je Kurve)."""
        rows = self.rows
        cols = max(16, points // rows)
        tt = self._t_values(cols, curvature_weight, oversample)
        ss = self._s_values(rows)
        T, S = np.meshgrid(tt, ss)  # (rows, cols)
        grid = self.surface(T.ravel(), S.ravel()).reshape(rows, cols, 3)

        # Normalen aus den Ableitungen in beide Richtungen.
        dt = (np.roll(grid, -1, axis=1) - np.roll(grid, 1, axis=1)) if self.t_closed \
            else np.gradient(grid, axis=1)
        ds = (np.roll(grid, -1, axis=0) - np.roll(grid, 1, axis=0)) if self.s_closed \
            else np.gradient(grid, axis=0)
        n = np.cross(dt, ds)
        length = np.linalg.norm(n, axis=-1, keepdims=True)
        fallback = np.array([0.0, 0.0, 1.0])
        n = np.where(length > 1e-12, n / np.where(length > 1e-12, length, 1.0), fallback)

        points_flat = grid.reshape(-1, 3)
        normals = n.reshape(-1, 3)
        idx = np.arange(rows * cols).reshape(rows, cols)
        quads = _grid_quads(idx, self.t_closed, self.s_closed)

        half = self.thickness / 2
        if half <= 0:
            mesh = TubeMesh(points_flat.copy(), quads, 1, vertex_point=np.arange(len(idx.ravel())))
        else:
            top = points_flat + half * normals
            bottom = points_flat - half * normals
            m = rows * cols
            faces = [quads, quads[:, ::-1] + m]
            for a, b in _boundary_edges(idx, self.t_closed, self.s_closed):
                # Wand zwischen Ober- und Unterseite entlang des offenen Randes
                faces.append(np.stack([b, a, a + m, b + m], axis=1))
            mesh = TubeMesh(np.vstack([top, bottom]), np.vstack(faces), 1,
                            vertex_point=np.concatenate([np.arange(m), np.arange(m)]))
        period = self.period()
        t_frac = ((T - self.t_start * period) / (self.t_span * period)).ravel()
        return Sheet(points_flat, normals, np.clip(t_frac, 0.0, 1.0), S.ravel(), mesh)

    # ------------------------------------------------------------------ Gitter

    def strands(self, points: int, curvature_weight: float = 1.0,
                oversample: int = 8) -> list[Strand]:
        """Gitterlinien: Kurven der Schar und Linien quer dazu.

        Für ``display = sheet`` (ohne Gitter) liefert das die Kurven der Schar, damit die
        Vektorausgabe eine Linienzeichnung der Fläche hat.
        """
        n_curves = self.grid_curves or (0 if self.grid_lines else 12)
        n_lines = self.grid_lines
        per_curve = max(32, points // max(1, n_curves + n_lines))
        tt = self._t_values(per_curve, curvature_weight, oversample)
        period = self.period()
        t_frac = (tt - self.t_start * period) / (self.t_span * period)
        out: list[Strand] = []
        for k, s in enumerate(self._s_values(n_curves) if n_curves else []):
            pts = self.surface(tt, np.full(len(tt), s))
            out.append(Strand(pts, t_frac, t_frac, closed=self.t_closed,
                              offset=float(s), span=0.0))
        if n_lines:
            m = max(32, 8 * self.rows)
            ss = self._s_values(m)
            if self.t_closed:
                t_lines = self.t_start * period + np.arange(n_lines) * period / n_lines
            else:
                t_lines = np.linspace(self.t_start * period,
                                      (self.t_start + self.t_span) * period, n_lines)
            for t0 in t_lines:
                pts = self.surface(np.full(m, t0), ss)
                frac = (t0 - self.t_start * period) / (self.t_span * period)
                out.append(Strand(pts, np.full(m, frac), ss, closed=self.s_closed,
                                  offset=0.0, span=1.0))
        return out


def _grid_quads(idx: np.ndarray, t_closed: bool, s_closed: bool) -> np.ndarray:
    rows, cols = idx.shape
    r = np.arange(rows if s_closed else rows - 1)
    c = np.arange(cols if t_closed else cols - 1)
    R, C = np.meshgrid(r, c, indexing="ij")
    R1, C1 = (R + 1) % rows, (C + 1) % cols
    return np.stack([idx[R, C], idx[R, C1], idx[R1, C1], idx[R1, C]], axis=-1).reshape(-1, 4)


def _boundary_edges(idx: np.ndarray, t_closed: bool, s_closed: bool):
    """Kanten des offenen Randes, je als (a, b) Felder von Punktnummern, gleich umlaufend."""
    rows, cols = idx.shape
    if not s_closed:  # erste und letzte Kurve
        yield idx[0, :-1], idx[0, 1:]
        yield idx[-1, 1:], idx[-1, :-1]
        if t_closed:
            yield idx[0, -1:], idx[0, :1]
            yield idx[-1, :1], idx[-1, -1:]
    if not t_closed:  # Anfang und Ende der Kurven
        yield idx[1:, 0], idx[:-1, 0]
        yield idx[:-1, -1], idx[1:, -1]
        if s_closed:
            yield idx[:1, 0], idx[-1:, 0]
            yield idx[-1:, -1], idx[:1, -1]
