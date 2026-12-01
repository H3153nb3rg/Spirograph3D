"""Aus den Umrissen einer Ebene wird ein Netz: Ober- und Unterseite, Wände.

Die Platte wird ohne Boolesche Operationen zerlegt. Jede Zelle ist entweder

* ganz geschlossen: ein konvexer Fächer, oder
* ein Ring zwischen Zellrand und Lochrand. Beide Ränder sind konvex und enthalten den
  Lochschwerpunkt c. Strahlen von c aus durch jede Ecke beider Ränder teilen den Ring
  in Keile; jeder Keil ist ein konvexes Viereck aus zwei Dreiecken.

Wände entstehen nur an Lochrändern und am Blattrand. Alle Flächen sind Dreiecke mit
Normalen nach außen (Oberseite +z). Zellen teilen keine Punkte: Die Oberseite ist eben,
so stören die Nähte beim Rendern nicht.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .cells import centroid

TWO_PI = 2 * np.pi


@dataclass
class PlateMesh:
    vertices: np.ndarray  # (N, 3) float, mm
    faces: np.ndarray  # (M, 3) int, Dreiecke


def _angles(points: np.ndarray, c: np.ndarray) -> np.ndarray:
    rel = points - c
    return np.mod(np.arctan2(rel[:, 1], rel[:, 0]), TWO_PI)


def ring_at_angles(ring: np.ndarray, c: np.ndarray, theta: np.ndarray) -> np.ndarray:
    """Schnittpunkte der Strahlen von ``c`` (Winkel ``theta``) mit dem konvexen Ring."""
    ang = _angles(ring, c)
    start = int(np.argmin(ang))
    ring, ang = np.roll(ring, -start, axis=0), np.roll(ang, -start)
    n = len(ring)
    k = np.searchsorted(ang, theta, side="right") - 1
    k = np.where(k < 0, n - 1, k)
    a, b = ring[k], ring[(k + 1) % n]
    d = np.c_[np.cos(theta), np.sin(theta)]
    ac, ba = a - c, b - a
    num = ac[:, 0] * d[:, 1] - ac[:, 1] * d[:, 0]
    den = ba[:, 0] * d[:, 1] - ba[:, 1] * d[:, 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(np.abs(den) > 1e-15, -num / den, 0.0)
    return a + np.clip(t, 0.0, 1.0)[:, None] * ba


def ring_triangles(outer: np.ndarray, inner: np.ndarray
                   ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Ring zwischen zwei konvexen Polygonen in Dreiecke zerlegen.

    Gibt die Punkte beider Ränder (gleich viele, nach Winkel geordnet) und die Dreiecke
    als Indizes in ``np.vstack([outer_pts, inner_pts])`` zurück.
    """
    c = centroid(inner)
    theta = np.concatenate([_angles(outer, c), _angles(inner, c)])
    theta = np.unique(np.round(theta, 12))
    o = ring_at_angles(outer, c, theta)
    i = ring_at_angles(inner, c, theta)
    m = len(theta)
    j = np.arange(m)
    j1 = (j + 1) % m
    # Indizes: äußere Punkte 0..m-1, innere m..2m-1
    tris = np.concatenate([
        np.c_[m + j, j, j1],  # (I_j, O_j, O_j+1)
        np.c_[m + j, j1, m + j1],  # (I_j, O_j+1, I_j+1)
    ])
    return o, i, tris


def _on_border(p: np.ndarray, q: np.ndarray, w: float, h: float, eps: float = 1e-6
               ) -> np.ndarray:
    on = np.zeros(len(p), dtype=bool)
    for axis, value in ((0, 0.0), (0, w), (1, 0.0), (1, h)):
        on |= (np.abs(p[:, axis] - value) < eps) & (np.abs(q[:, axis] - value) < eps)
    return on


class _Builder:
    def __init__(self):
        self.vertices: list[np.ndarray] = []
        self.faces: list[np.ndarray] = []
        self.count = 0

    def add(self, vertices: np.ndarray, faces: np.ndarray) -> None:
        self.vertices.append(vertices)
        self.faces.append(faces + self.count)
        self.count += len(vertices)

    def mesh(self) -> PlateMesh:
        if not self.vertices:
            return PlateMesh(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64))
        return PlateMesh(np.vstack(self.vertices), np.vstack(self.faces).astype(np.int64))


def _lift(points: np.ndarray, z: float) -> np.ndarray:
    return np.c_[points, np.full(len(points), z)]


def _wall(ring: np.ndarray, z0: float, z1: float, edges: np.ndarray, inward: bool
          ) -> tuple[np.ndarray, np.ndarray]:
    """Wandvierecke an den Kanten ``edges`` (Index j: Kante j -> j+1) eines Rings."""
    m = len(ring)
    vertices = np.vstack([_lift(ring, z0), _lift(ring, z1)])
    j = edges
    j1 = (j + 1) % m
    b0, b1, t0, t1 = j, j1, m + j, m + j1
    if inward:  # Normale zur Lochmitte
        faces = np.concatenate([np.c_[b0, t0, t1], np.c_[b0, t1, b1]])
    else:  # Normale nach außen (Blattrand)
        faces = np.concatenate([np.c_[b0, b1, t1], np.c_[b0, t1, t0]])
    return vertices, faces


def plate_mesh(cells: list, holes: list, width_mm: float, height_mm: float, z0: float,
               thickness: float) -> PlateMesh:
    """Netz einer Platte von ``z0`` bis ``z0 + thickness``."""
    z1 = z0 + thickness
    out = _Builder()
    for cell, hole in zip(cells, holes):
        if hole is None:
            ring = cell
            m = len(ring)
            k = np.arange(1, m - 1)
            top = np.c_[np.zeros_like(k), k, k + 1]
            vertices = np.vstack([_lift(ring, z1), _lift(ring, z0)])
            faces = np.concatenate([top, (top + m)[:, ::-1]])
            out.add(vertices, faces)
        else:
            o, i, tris = ring_triangles(cell, hole)
            ring = o
            m = len(o)
            vertices = np.vstack([_lift(o, z1), _lift(i, z1), _lift(o, z0), _lift(i, z0)])
            faces = np.concatenate([tris, (tris + 2 * m)[:, ::-1]])
            out.add(vertices, faces)
            out.add(*_wall(i, z0, z1, np.arange(len(i)), inward=True))
        border = np.nonzero(_on_border(ring, np.roll(ring, -1, axis=0), width_mm, height_mm))[0]
        if len(border):
            out.add(*_wall(ring, z0, z1, border, inward=False))
    return out.mesh()
