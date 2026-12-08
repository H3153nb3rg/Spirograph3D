"""Voronoi-Zellen und abgerundete Löcher, nur mit numpy.

Voronoi-Zellen sind konvex. Deshalb genügt eine einzige Grundoperation: ein konvexes
Polygon an einer Halbebene beschneiden (``clip``). Daraus entstehen

* die Zellen selbst: Startfläche (Blatt oder Elternzelle) an den Mittelsenkrechten zu
  den Nachbarpunkten beschnitten (``voronoi_cells``),
* das Einrücken um die halbe Stegbreite (``inset``),
* der Schnitt mit dem inneren Rand (``clip_to_rect``).

Polygone sind (k, 2)-Arrays, gegen den Uhrzeigersinn, ohne doppelten Endpunkt.
"""

from __future__ import annotations

import numpy as np


def clip(poly: np.ndarray, n: np.ndarray, c: float) -> np.ndarray:
    """Konvexes Polygon auf die Halbebene ``n · x <= c`` beschneiden."""
    if len(poly) == 0:
        return poly
    d = poly @ n - c
    if np.all(d <= 0):
        return poly
    if np.all(d >= 0):
        return poly[:0]
    out = []
    k = len(poly)
    for i in range(k):
        j = (i + 1) % k
        if d[i] <= 0:
            out.append(poly[i])
        if d[i] * d[j] < 0:
            out.append(poly[i] + (poly[j] - poly[i]) * (d[i] / (d[i] - d[j])))
    return np.array(out, dtype=float).reshape(-1, 2)


def rectangle(x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    return np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=float)


def area(poly: np.ndarray) -> float:
    if len(poly) < 3:
        return 0.0
    x, y = poly[:, 0], poly[:, 1]
    return 0.5 * float(x @ np.roll(y, -1) - y @ np.roll(x, -1))


def centroid(poly: np.ndarray) -> np.ndarray:
    """Flächenschwerpunkt (für Lloyd und als Mittelpunkt der Löcher)."""
    x, y = poly[:, 0], poly[:, 1]
    xn, yn = np.roll(x, -1), np.roll(y, -1)
    cross = x * yn - xn * y
    a = cross.sum() / 2
    if abs(a) < 1e-12:
        return poly.mean(axis=0)
    return np.array([((x + xn) * cross).sum(), ((y + yn) * cross).sum()]) / (6 * a)


def contains(poly: np.ndarray, points: np.ndarray, eps: float = 0.0) -> np.ndarray:
    """Welche Punkte liegen im konvexen Polygon (gegen den Uhrzeigersinn)?"""
    points = np.atleast_2d(points)
    inside = np.ones(len(points), dtype=bool)
    for p, q in zip(poly, np.roll(poly, -1, axis=0)):
        e = q - p
        inside &= (e[0] * (points[:, 1] - p[1]) - e[1] * (points[:, 0] - p[0])) >= -eps
    return inside


def voronoi_cells(sites: np.ndarray, region: np.ndarray) -> list[np.ndarray]:
    """Zelle je Punkt: ``region`` (konvex) an den Mittelsenkrechten beschnitten.

    Nachbarn werden nach Abstand abgearbeitet. Sobald der nächste Punkt weiter weg ist
    als der doppelte größte Eckabstand der Zelle, kann er sie nicht mehr schneiden.
    """
    sites = np.asarray(sites, dtype=float)
    cells = []
    for i, s in enumerate(sites):
        dist = np.linalg.norm(sites - s, axis=1)
        poly = region
        for j in np.argsort(dist):
            if j == i:
                continue
            if len(poly) == 0:
                break
            reach = float(np.linalg.norm(poly - s, axis=1).max())
            if dist[j] > 2 * reach:
                break
            n = sites[j] - s
            if not n.any():
                continue  # doppelter Punkt
            poly = clip(poly, n, float(n @ (s + sites[j])) / 2)
        cells.append(poly)
    return cells


def power_cells(sites: np.ndarray, weights: np.ndarray, region: np.ndarray) -> list[np.ndarray]:
    """Gewichtete Voronoi-Zellen (Power-Diagramm): Punkt x gehört zu i, wenn
    ``|x - s_i|² - w_i`` am kleinsten ist. Kleineres Gewicht, kleinere Zelle; bei gleichen
    Gewichten genau ``voronoi_cells``. Zellen bleiben konvex, können aber leer sein.
    """
    sites = np.asarray(sites, dtype=float)
    weights = np.asarray(weights, dtype=float)
    w_max = float(weights.max()) if len(weights) else 0.0
    sq = (sites**2).sum(axis=1)
    cells = []
    for i, s in enumerate(sites):
        dist = np.linalg.norm(sites - s, axis=1)
        poly = region
        for j in np.argsort(dist):
            if j == i:
                continue
            if len(poly) == 0:
                break
            reach = float(np.linalg.norm(poly - s, axis=1).max())
            # j erreicht die Zelle nur, wenn (d - reach)² - w_j < reach² - w_i
            if dist[j] > reach + np.sqrt(max(0.0, reach**2 - weights[i] + w_max)):
                break
            n = sites[j] - s
            if not n.any():
                continue
            poly = clip(poly, n, float(sq[j] - sq[i] + weights[i] - weights[j]) / 2)
        cells.append(poly)
    return cells


def intersect(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Schnitt zweier konvexer Polygone (gegen den Uhrzeigersinn)."""
    out = a
    for p, q in zip(b, np.roll(b, -1, axis=0)):
        e = q - p
        if not e.any():
            continue
        n = np.array([e[1], -e[0]])
        out = clip(out, n, float(n @ p))
        if len(out) == 0:
            break
    return out


def _outward_normal(e: np.ndarray) -> np.ndarray:
    return np.array([e[1], -e[0]]) / np.linalg.norm(e)


def inset(poly: np.ndarray, d: float) -> np.ndarray | None:
    """Jede Kante um ``d`` nach innen verschieben; None, wenn nichts übrig bleibt."""
    out = poly
    for p, q in zip(poly, np.roll(poly, -1, axis=0)):
        e = q - p
        if np.hypot(*e) < 1e-12:
            continue
        n = _outward_normal(e)
        out = clip(out, n, float(n @ p) - d)
        if len(out) < 3:
            return None
    return out if area(out) > 1e-9 else None


def round_corners(poly: np.ndarray, r: float, segment_mm: float = 0.25) -> np.ndarray:
    """Konvexes Polygon um ``r`` nach außen wachsen lassen, mit Kreisbogen an jeder Ecke.

    Die Anzahl der Bogenpunkte folgt aus ``segment_mm`` (maximale Sehnenlänge).
    """
    pts = []
    k = len(poly)
    for i in range(k):
        a, p, b = poly[i - 1], poly[i], poly[(i + 1) % k]
        if np.hypot(*(p - a)) < 1e-12 or np.hypot(*(b - p)) < 1e-12:
            continue
        n1, n2 = _outward_normal(p - a), _outward_normal(b - p)
        t1, t2 = np.arctan2(n1[1], n1[0]), np.arctan2(n2[1], n2[0])
        if t2 < t1:
            t2 += 2 * np.pi
        steps = max(2, int(np.ceil(r * (t2 - t1) / segment_mm)) + 1)
        t = np.linspace(t1, t2, steps)
        pts.append(p + r * np.c_[np.cos(t), np.sin(t)])
    return np.vstack(pts)


def clip_to_rect(poly: np.ndarray, rect: tuple[float, float, float, float]) -> np.ndarray:
    x0, y0, x1, y1 = rect
    for n, c in (((-1.0, 0.0), -x0), ((1.0, 0.0), x1), ((0.0, -1.0), -y0), ((0.0, 1.0), y1)):
        poly = clip(poly, np.array(n), c)
        if len(poly) == 0:
            break
    return poly


def dedupe(poly: np.ndarray, eps: float = 1e-9) -> np.ndarray:
    """Aufeinanderfolgende doppelte Punkte entfernen (auch den letzten gegen den ersten)."""
    if len(poly) < 2:
        return poly
    step = np.linalg.norm(poly - np.roll(poly, -1, axis=0), axis=1)
    return poly[step > eps]


def hole(cell: np.ndarray, web_mm: float, radius_mm: float, segment_mm: float = 0.25
         ) -> np.ndarray | None:
    """Abgerundetes Loch in einer Zelle: (Zelle ⊖ (w/2 + r)) ⊕ r.

    Zwischen zwei Löchern benachbarter Zellen bleibt ein Steg der Breite ``web_mm``,
    jede Ecke hat den Radius ``radius_mm``.
    """
    core = inset(cell, web_mm / 2 + radius_mm)
    if core is None:
        return None
    if radius_mm <= 0:
        return dedupe(core)
    return dedupe(round_corners(core, radius_mm, segment_mm))
