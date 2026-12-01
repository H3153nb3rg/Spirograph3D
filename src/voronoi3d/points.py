"""Punktverteilungen für die Voronoi-Zellen.

* ``poisson``: Poisson-Disk nach Bridson, kein Punktepaar näher als ``min_distance``;
  ergibt gleichmäßige, organische Zellen
* ``random``: gleichverteilt, so viele Punkte wie bei Poisson ungefähr entstehen
* ``jitter_grid``: Raster mit zufälligem Versatz, wirkt geordneter

Alle Verteilungen arbeiten in einem konvexen Gebiet (Blatt oder Elternzelle) und
nutzen nur den übergebenen Zufallsgenerator, damit ein Seed immer dasselbe Bild ergibt.

Mit einer Dichtekarte (``density``, siehe density.py) ist der Abstand ortsabhängig:
``min_distance`` mal Faktor 1 … ``spread``. Ohne Karte laufen die Verteilungen genau
wie vorher, ein Seed ergibt weiter dasselbe Bild.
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


def poisson_disk_variable(region: np.ndarray, min_distance: float, rng: np.random.Generator,
                          density, attempts: int = 30) -> np.ndarray:
    """Poisson-Disk mit ortsabhängigem Abstand ``min_distance * density(p)``.

    Zwei Punkte p, q dürfen sich nicht näher kommen als der Mittelwert ihrer Abstände.
    Das Raster hat die Zellgröße des kleinsten Abstands; gesucht wird im Fenster des
    größten Abstands (numpy statt Schleife).
    """
    x0, y0, x1, y1 = _bounds(region)
    r_min = float(min_distance)
    r_max = r_min * float(density.spread)
    cell = r_min / math.sqrt(2)
    nx, ny = max(1, int(math.ceil((x1 - x0) / cell))), max(1, int(math.ceil((y1 - y0) / cell)))
    grid = -np.ones((nx, ny), dtype=np.int64)
    pts = np.empty((0, 2))
    radii = np.empty(0)
    active: list[int] = []

    def radius(p) -> float:
        return r_min * float(density(p[None])[0])

    def grid_index(p):
        return (min(nx - 1, int((p[0] - x0) / cell)), min(ny - 1, int((p[1] - y0) / cell)))

    def fits(p, r) -> bool:
        gx, gy = grid_index(p)
        reach = int(math.ceil((r + r_max) / 2 / cell))
        block = grid[max(0, gx - reach):gx + reach + 1, max(0, gy - reach):gy + reach + 1]
        idx = block[block >= 0]
        if not len(idx):
            return True
        d2 = ((pts[idx] - p) ** 2).sum(axis=1)
        return bool(np.all(d2 >= ((radii[idx] + r) / 2) ** 2))

    def add(p, r) -> None:
        nonlocal pts, radii
        grid[grid_index(p)] = len(pts)
        pts = np.vstack([pts, p])
        radii = np.append(radii, r)
        active.append(len(pts) - 1)

    for _ in range(100):
        p = rng.uniform((x0, y0), (x1, y1))
        if contains(region, p[None])[0]:
            add(p, radius(p))
            break
    else:
        return centroid(region)[None]

    while active:
        k = int(rng.integers(len(active)))
        base, r_base = pts[active[k]], radii[active[k]]
        rad = rng.uniform(r_base, 2 * r_base, attempts)
        ang = rng.uniform(0, 2 * math.pi, attempts)
        cand = base + np.c_[rad * np.cos(ang), rad * np.sin(ang)]
        inside = contains(region, cand)
        r_cand = r_min * density(cand)
        placed = False
        for p, r, ok in zip(cand, r_cand, inside):
            if ok and fits(p, r):
                add(p, float(r))
                placed = True
                break
        if not placed:
            active[k] = active[-1]
            active.pop()
    return pts


def _thin(points: np.ndarray, density, rng: np.random.Generator) -> np.ndarray:
    """Punkte mit Wahrscheinlichkeit 1/Faktor² behalten: Fläche je Punkt wächst mit Faktor²."""
    if density is None or not len(points):
        return points
    keep = rng.random(len(points)) < 1.0 / density(points) ** 2
    return points[keep] if keep.any() else points[:1]


def random_points(region: np.ndarray, min_distance: float, rng: np.random.Generator,
                  density=None) -> np.ndarray:
    a = _polygon_area(region)
    n = max(1, int(round(a / (POISSON_AREA_PER_POINT * min_distance**2))))
    x0, y0, x1, y1 = _bounds(region)
    out = np.empty((0, 2))
    while len(out) < n:  # Rechteck um das Gebiet füllen, Punkte außerhalb verwerfen
        cand = rng.uniform((x0, y0), (x1, y1), size=(2 * n, 2))
        out = np.vstack([out, cand[contains(region, cand)]])
    return _thin(out[:n], density, rng)


def jitter_grid(region: np.ndarray, min_distance: float, rng: np.random.Generator,
                density=None) -> np.ndarray:
    step = math.sqrt(POISSON_AREA_PER_POINT) * min_distance
    x0, y0, x1, y1 = _bounds(region)
    xs = np.arange(x0 + step / 2, x1, step)
    ys = np.arange(y0 + step / 2, y1, step)
    gx, gy = np.meshgrid(xs, ys)
    pts = np.c_[gx.ravel(), gy.ravel()]
    pts = pts + rng.uniform(-0.35 * step, 0.35 * step, size=pts.shape)
    pts = _thin(pts[contains(region, pts)], density, rng)
    return pts if len(pts) else centroid(region)[None]


def _polygon_area(poly: np.ndarray) -> float:
    x, y = poly[:, 0], poly[:, 1]
    return 0.5 * float(x @ np.roll(y, -1) - y @ np.roll(x, -1))


def weighted_centroid(cell: np.ndarray, density) -> np.ndarray:
    """Schwerpunkt mit Gewicht 1/Faktor² (Punktdichte), Dreiecksfächer genähert."""
    c0 = cell.mean(axis=0)
    a, b = cell, np.roll(cell, -1, axis=0)
    tri_area = 0.5 * np.abs((a[:, 0] - c0[0]) * (b[:, 1] - c0[1])
                            - (a[:, 1] - c0[1]) * (b[:, 0] - c0[0]))
    tri_center = (a + b + c0) / 3
    weight = tri_area / density(tri_center) ** 2
    total = weight.sum()
    return (tri_center * weight[:, None]).sum(axis=0) / total if total > 0 else c0


def lloyd(sites: np.ndarray, region: np.ndarray, iterations: int, density=None) -> np.ndarray:
    """Jeden Punkt in den Schwerpunkt seiner Zelle schieben; glättet die Zellgrößen.

    Mit Dichtekarte zählt der Schwerpunkt nach Punktdichte, sonst würde das Glätten
    den Dichteverlauf wieder einebnen.
    """
    for _ in range(iterations):
        cells = voronoi_cells(sites, region)
        if density is None:
            sites = np.array([centroid(c) if len(c) >= 3 else s for c, s in zip(cells, sites)])
        else:
            sites = np.array([weighted_centroid(c, density) if len(c) >= 3 else s
                              for c, s in zip(cells, sites)])
    return sites


def distribute(kind: str, region: np.ndarray, min_distance: float, rng: np.random.Generator,
               density=None) -> np.ndarray:
    if kind == "poisson":
        if density is not None:
            return poisson_disk_variable(region, min_distance, rng, density)
        return poisson_disk(region, min_distance, rng)
    if kind == "random":
        return random_points(region, min_distance, rng, density)
    if kind == "jitter_grid":
        return jitter_grid(region, min_distance, rng, density)
    raise ValueError(f"unbekannte Verteilung {kind!r}")
