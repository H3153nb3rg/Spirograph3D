"""Von der Parameterdatei zu den Netzen: derselbe Weg für Kommandozeile und Blender."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .layers import LayerOutline, Sheet, build_outlines
from .params import VoronoiDocument
from .plate import PlateMesh, plate_mesh


@dataclass
class LayerGeometry:
    outline: LayerOutline
    z_bottom: float  # mm
    mesh: PlateMesh

    @property
    def hole_count(self) -> int:
        return sum(h is not None for h in self.outline.holes)


@dataclass
class Geometry:
    sheet: Sheet
    layers: list  # LayerGeometry, von unten nach oben


def build_geometry(doc: VoronoiDocument, meshes: bool = True,
                   base_dir: str | Path | None = None) -> Geometry:
    """Umrisse und (mit ``meshes``) Netze aller Ebenen.

    Ohne Netze reicht es für SVG/PDF und für schnelle Prüfungen. ``base_dir`` ist der
    Ordner, gegen den relative Pfade (Dichtebild) aufgelöst werden.
    """
    sheet, outlines = build_outlines(doc, base_dir)
    layers = []
    for o in outlines:
        z = doc.stack.z_bottom(o.index)
        mesh = (plate_mesh(o.cells, o.holes, sheet.width_mm, sheet.height_mm, z,
                           doc.stack.thickness_mm) if meshes else None)
        layers.append(LayerGeometry(outline=o, z_bottom=z, mesh=mesh))
    return Geometry(sheet=sheet, layers=layers)


def shadow_offset_mm(doc: VoronoiDocument) -> float:
    """Wie weit der Schatten einer Kante auf die nächste Ebene fällt (Abstand / tan Höhe)."""
    import math

    el = math.radians(doc.lighting.key_elevation_deg)
    if el <= 0:
        return math.inf
    return (doc.stack.spacing_mm + doc.stack.thickness_mm) / math.tan(el)
