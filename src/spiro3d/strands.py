"""Stränge: die einzelnen Linienzüge einer Figur.

Modus D und G liefern genau eine geschlossene Kurve. Modus E (Schichten) liefert viele:
je Schicht eine geschlossene Kurve und optional offene senkrechte Linien. Netz,
Vektorausgabe, Zeichnen und Morphen arbeiten deshalb mit einer Liste von Strängen.

Je Punkt trägt ein Strang drei Werte, die Blender als Attribute bekommt:

* ``t``     0..1 für den Farbverlauf entlang der Kurve
* ``pen``   0..1, wann der Punkt beim Zeichnen erscheint (Tempo wie der Stift)
* ``even``  0..1, wann der Punkt erscheint, wenn die Linie gleichmäßig nach Länge wächst

``pen`` und ``even`` sind ``offset + span * lokaler Anteil``: Ein Strang wird in seinem
Zeitfenster [offset, offset + span] gezeichnet. Bei einer einzelnen Kurve ist das [0, 1].
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def arc_fraction(points: np.ndarray) -> np.ndarray:
    """Zurückgelegte Bogenlänge je Punkt als Anteil 0..1 (offener Zug, letzter Punkt = 1)."""
    seg = np.linalg.norm(np.diff(points, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    return s / s[-1] if s[-1] > 0 else s


@dataclass
class Strand:
    points: np.ndarray  # (n, 3)
    t: np.ndarray  # (n,) Farbverlauf 0..1
    pen_local: np.ndarray  # (n,) 0..1 innerhalb des Strangs, Tempo wie der Stift
    closed: bool = True
    offset: float = 0.0
    span: float = 1.0

    @property
    def pen(self) -> np.ndarray:
        return self.offset + self.span * self.pen_local

    @property
    def even(self) -> np.ndarray:
        return self.offset + self.span * arc_fraction(self.points)

    def with_points(self, points: np.ndarray) -> "Strand":
        """Gleicher Strang (Farbe, Zeitfenster), andere Punkte gleicher Anzahl."""
        return Strand(points, self.t, self.pen_local, self.closed, self.offset, self.span)


def single_strand(t: np.ndarray, points: np.ndarray) -> Strand:
    """Eine geschlossene Kurve; ``t`` ist der Kurvenparameter je Punkt."""
    frac = t / t[-1] if len(t) and t[-1] > 0 else np.asarray(t, dtype=float)
    return Strand(points=points, t=frac, pen_local=frac, closed=True)
