"""Punktverteilungen für die Voronoi-Zellen.

* ``poisson``: Poisson-Disk nach Bridson, kein Punktepaar näher als ``min_distance``;
  ergibt gleichmäßige, organische Zellen
* ``random``: gleichverteilt, so viele Punkte wie bei Poisson ungefähr entstehen
* ``jitter_grid``: Raster mit zufälligem Versatz, wirkt geordneter

Alle Verteilungen arbeiten in einem konvexen Gebiet (Blatt oder Elternzelle) und
nutzen nur den übergebenen Zufallsgenerator, damit ein Seed immer dasselbe Bild ergibt.
"""

from __future__ import annotations

import math

import numpy as np

from .cells import centroid, contains, voronoi_cells

# Anteil der Fläche je Punkt bei Poisson-Disk, gemessen in Einheiten von min_distance².
# Dient für ``random`` und ``jitter_grid``, damit alle Verteilungen ähnlich dicht sind.
POISSON_AREA_PER_POINT = 1.5


def _bounds(region: np.ndarray) -> tuple[float, float, float, float]:
    (x0, y0), (x1, y1) = region.min(axis=0), region.max(axis=0)
    return float(x0), float(y0), float(x1), float(y1)


def poisson_disk(region: np.ndarray, min_distance: float, rng: np.random.Generator,
                 attempts: int = 30) -> np.ndarray:
    """Poisson-Disk-Punkte im konvexen Gebiet (Bridson, mit Raster zur Nachbarsuche)."""
    x0, y0, x1, y1 = _bounds(region)
    r = float(min_distance)
    cell = r / math.sqrt(2)
    nx, ny = max(1, int(math.ceil((x1 - x0) / cell))), max(1, int(math.ceil((y1 - y0) / cell)))
    grid = -np.ones((nx, ny), dtype=np.int64)
    points: list[np.ndarray] = []

    def grid_index(p):
        return (min(nx - 1, int((p[0] - x0) / cell)), min(ny - 1, int((p[1] - y0) / cell)))

    def fits(p) -> bool:
        gx, gy = grid_index(p)
        for i in range(max(0, gx - 2), min(nx, gx + 3)):
            for j in range(max(0, gy - 2), min(ny, gy + 3)):
                k = grid[i, j]
                if k >= 0 and (points[k][0] - p[0]) ** 2 + (points[k][1] - p[1]) ** 2 < r * r:
                    return False
        return True

    def add(p) -> None:
        grid[grid_index(p)] = len(points)
        points.append(p)
        active.append(len(points) - 1)

    active: list[int] = []
    for _ in range(100):  # Startpunkt im Gebiet
        p = rng.uniform((x0, y0), (x1, y1))
        if contains(region, p[None])[0]:
            add(p)
            break
    else:
        return centroid(region)[None]

    while active:
        k = int(rng.integers(len(active)))
        base = points[active[k]]
        rad = rng.uniform(r, 2 * r, attempts)
        ang = rng.uniform(0, 2 * math.pi, attempts)
        cand = base + np.c_[rad * np.cos(ang), rad * np.sin(ang)]
        inside = contains(region, cand)
        placed = False
        for p, ok in zip(cand, inside):
            if ok and fits(p):
                add(p)
                placed = True
                break
        if not placed:
            active[k] = active[-1]
            active.pop()
    return np.array(points)


def random_points(region: np.ndarray, min_distance: float, rng: np.random.Generator
                  ) -> np.ndarray:
    a = _polygon_area(region)
    n = max(1, int(round(a / (POISSON_AREA_PER_POINT * min_distance**2))))
    x0, y0, x1, y1 = _bounds(region)
    out = np.empty((0, 2))
    while len(out) < n:  # Rechteck um das Gebiet füllen, Punkte außerhalb verwerfen
        cand = rng.uniform((x0, y0), (x1, y1), size=(2 * n, 2))
        out = np.vstack([out, cand[contains(region, cand)]])
    return out[:n]


def jitter_grid(region: np.ndarray, min_distance: float, rng: np.random.Generator
                ) -> np.ndarray:
    step = math.sqrt(POISSON_AREA_PER_POINT) * min_distance
    x0, y0, x1, y1 = _bounds(region)
    xs = np.arange(x0 + step / 2, x1, step)
    ys = np.arange(y0 + step / 2, y1, step)
    gx, gy = np.meshgrid(xs, ys)
    pts = np.c_[gx.ravel(), gy.ravel()]
    pts = pts + rng.uniform(-0.35 * step, 0.35 * step, size=pts.shape)
    pts = pts[contains(region, pts)]
    return pts if len(pts) else centroid(region)[None]


def _polygon_area(poly: np.ndarray) -> float:
    x, y = poly[:, 0], poly[:, 1]
    return 0.5 * float(x @ np.roll(y, -1) - y @ np.roll(x, -1))


def lloyd(sites: np.ndarray, region: np.ndarray, iterations: int) -> np.ndarray:
    """Jeden Punkt in den Schwerpunkt seiner Zelle schieben; glättet die Zellgrößen."""
    for _ in range(iterations):
        cells = voronoi_cells(sites, region)
        sites = np.array([centroid(c) if len(c) >= 3 else s for c, s in zip(cells, sites)])
    return sites


def distribute(kind: str, region: np.ndarray, min_distance: float, rng: np.random.Generator
               ) -> np.ndarray:
    if kind == "poisson":
        return poisson_disk(region, min_distance, rng)
    if kind == "random":
        return random_points(region, min_distance, rng)
    if kind == "jitter_grid":
        return jitter_grid(region, min_distance, rng)
    raise ValueError(f"unbekannte Verteilung {kind!r}")

