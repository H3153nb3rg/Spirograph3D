"""Von den Parametern zu den Umrissen jeder Ebene: Zellen und Löcher in 2D.

Jede Ebene ist das Blatt minus eine Menge abgerundeter Löcher. Die Zellen einer Ebene
kommen aus

* ``base``: der Grundverteilung (gleich für alle base-Ebenen),
* ``split``: den Zellen der Ebene darunter, jede für sich feiner geteilt,
* ``own``: einer eigenen Verteilung dieser Ebene.

Ob eine Zelle ein Loch wird, entscheidet ein fester Zufallswert je Zelle: ``hole_share``
0.5 nimmt die Zellen mit Wert unter 0.5. Bei base-Ebenen mit ``hole_choice: shared`` ist
das dieselbe Auswahl auf jeder Ebene, ein höherer Anteil nimmt nur Zellen hinzu; mit
``hole_choice: own`` wählt die Ebene ihre Löcher unabhängig von den anderen.

``shift_mm`` verschiebt das Zellmuster einer Ebene (base oder own). Punkte, die dabei über
den Blattrand wandern, kommen am gegenüberliegenden Rand wieder herein.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .density import load_density
from .cells import area, clip_to_rect, contains, dedupe, hole, rectangle, voronoi_cells
from .params import LayerParams, VoronoiDocument
from .points import distribute, lloyd


@dataclass
class LayerOutline:
    index: int
    params: LayerParams
    cells: list  # Zellen (konvexe Polygone), die zusammen das Blatt bedecken
    holes: list  # je Zelle ein Loch (konvexes Polygon) oder None


@dataclass
class Sheet:
    width_mm: float
    height_mm: float

    @property
    def polygon(self) -> np.ndarray:
        return rectangle(0.0, 0.0, self.width_mm, self.height_mm)


def _sites(region: np.ndarray, min_distance: float, kind: str, relax: int,
           rng: np.random.Generator, density=None) -> np.ndarray:
    sites = distribute(kind, region, min_distance, rng, density)
    return lloyd(sites, region, relax, density) if len(sites) > 1 else sites


def _cells_of_sites(sites: np.ndarray, region: np.ndarray) -> tuple[list, np.ndarray]:
    """Zellen der Punkte und für jede Zelle der Index ihres Punktes."""
    if len(sites) <= 1:
        return [region], np.zeros(1, dtype=int)
    cells, owner = [], []
    for k, c in enumerate(voronoi_cells(sites, region)):
        if len(c) >= 3:
            cells.append(dedupe(c))
            owner.append(k)
    return cells, np.array(owner, dtype=int)


def _cells_from_points(region: np.ndarray, min_distance: float, kind: str, relax: int,
                       rng: np.random.Generator, density=None) -> list[np.ndarray]:
    return _cells_of_sites(_sites(region, min_distance, kind, relax, rng, density), region)[0]


def shifted(sites: np.ndarray, shift: tuple[float, float], sheet: "Sheet") -> np.ndarray:
    """Punkte um ``shift`` verschoben; was über einen Blattrand hinausgeht, kommt am
    gegenüberliegenden Rand wieder herein. So bleibt das Blatt ganz bedeckt."""
    size = np.array([sheet.width_mm, sheet.height_mm])
    return np.mod(sites + np.asarray(shift, dtype=float), size)


def _layer_rng(doc: VoronoiDocument, index: int) -> np.random.Generator:
    return np.random.default_rng([doc.seed, index + 1])


def build_outlines(doc: VoronoiDocument, base_dir: str | Path | None = None
                   ) -> tuple[Sheet, list[LayerOutline]]:
    """Zellen und Löcher aller Ebenen. ``base_dir``: Ordner für relative Pfade (Dichtebild)."""
    density = load_density(doc, base_dir)
    w, h = doc.output.size_mm
    sheet = Sheet(w, h)
    region = sheet.polygon
    p, c = doc.points, doc.cells
    m = c.margin_mm
    inner = (m, m, w - m, h - m)

    base_rng = np.random.default_rng(doc.seed)
    base_sites = _sites(region, p.min_distance_mm, p.distribution, p.relax, base_rng, density)
    base_cells, base_owner = _cells_of_sites(base_sites, region)
    base_u = base_rng.random(len(base_cells))
    # Zufallswert je Punkt, damit eine verschobene Ebene dieselben Löcher wählen kann
    site_u = np.ones(max(len(base_sites), 1))
    site_u[base_owner] = base_u
    shifted_base: dict = {(0.0, 0.0): (base_cells, base_u)}

    outlines: list[LayerOutline] = []
    for i, lp in enumerate(doc.layers):
        shift = (float(lp.shift_mm[0]), float(lp.shift_mm[1]))
        if lp.cells == "base":
            if shift not in shifted_base:
                cells, owner = _cells_of_sites(shifted(base_sites, shift, sheet), region)
                shifted_base[shift] = (cells, site_u[owner])
            cells, u = shifted_base[shift]
            if lp.hole_choice == "own":
                u = _layer_rng(doc, i).random(len(cells))
        else:
            rng = _layer_rng(doc, i)
            dist = p.min_distance_mm * lp.point_scale
            if lp.cells == "own":
                sites = _sites(region, dist, p.distribution, p.relax, rng, density)
                cells = _cells_of_sites(shifted(sites, shift, sheet), region)[0]
            else:  # split: Zellen der Ebene darunter feiner teilen
                cells = []
                for parent in outlines[-1].cells:
                    cells += _cells_from_points(parent, dist, p.distribution, p.relax, rng,
                                                density)
            u = rng.random(len(cells))

        holes: list = [None] * len(cells)
        if lp.has_holes and inner[2] > inner[0] and inner[3] > inner[1]:
            inner_rect = rectangle(*inner)
            for k, cell in enumerate(cells):
                if u[k] >= lp.hole_share:
                    continue
                hp = hole(cell, lp.web_mm, lp.corner_radius_mm, c.segment_mm)
                if hp is None:
                    continue
                if not contains(inner_rect, hp, eps=1e-9).all():
                    if c.edge_holes == "drop":
                        continue
                    hp = dedupe(clip_to_rect(hp, inner))
                if len(hp) >= 3 and area(hp) >= max(c.min_hole_area_mm2, 1e-6):
                    holes[k] = hp
        outlines.append(LayerOutline(index=i, params=lp, cells=cells, holes=holes))
    return sheet, outlines
