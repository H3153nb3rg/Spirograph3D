"""Von den Parametern zu den Umrissen jeder Ebene: Zellen und Löcher in 2D.

Jede Ebene ist das Blatt minus eine Menge abgerundeter Löcher. Die Zellen einer Ebene
kommen aus

* ``base``: der Grundverteilung (gleich für alle base-Ebenen),
* ``split``: den Zellen der Ebene darunter, jede für sich feiner geteilt,
* ``own``: einer eigenen Verteilung dieser Ebene.

Ob eine Zelle ein Loch wird, entscheidet ein fester Zufallswert je Zelle: ``hole_share``
0.5 nimmt die Zellen mit Wert unter 0.5. Bei base-Ebenen ist das dieselbe Auswahl auf
jeder Ebene, ein höherer Anteil nimmt nur Zellen hinzu.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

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


def _cells_from_points(region: np.ndarray, min_distance: float, kind: str, relax: int,
                       rng: np.random.Generator) -> list[np.ndarray]:
    sites = distribute(kind, region, min_distance, rng)
    if len(sites) > 1:
        sites = lloyd(sites, region, relax)
        return [dedupe(c) for c in voronoi_cells(sites, region) if len(c) >= 3]
    return [region]


def _layer_rng(doc: VoronoiDocument, index: int) -> np.random.Generator:
    return np.random.default_rng([doc.seed, index + 1])


def build_outlines(doc: VoronoiDocument) -> tuple[Sheet, list[LayerOutline]]:
    w, h = doc.output.size_mm
    sheet = Sheet(w, h)
    region = sheet.polygon
    p, c = doc.points, doc.cells
    m = c.margin_mm
    inner = (m, m, w - m, h - m)

    base_rng = np.random.default_rng(doc.seed)
    base_cells = _cells_from_points(region, p.min_distance_mm, p.distribution, p.relax, base_rng)
    base_u = base_rng.random(len(base_cells))

    outlines: list[LayerOutline] = []
    for i, lp in enumerate(doc.layers):
        if lp.cells == "base":
            cells, u = base_cells, base_u
        else:
            rng = _layer_rng(doc, i)
            dist = p.min_distance_mm * lp.point_scale
            if lp.cells == "own":
                cells = _cells_from_points(region, dist, p.distribution, p.relax, rng)
            else:  # split: Zellen der Ebene darunter feiner teilen
                cells = []
                for parent in outlines[-1].cells:
                    cells += _cells_from_points(parent, dist, p.distribution, p.relax, rng)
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
