"""Von der Parameterdatei zum Netz: derselbe Weg für GUI, Kommandozeile und Blender."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .frames import Frames, frenet_frames, parallel_transport_frames
from .mesh import TubeMesh, merge_meshes, tube_mesh
from .params import SpiroDocument
from .sheet import SurfaceParams
from .sampling import adaptive_parameters, periodic_derivatives
from .strands import Strand, arc_fraction, single_strand


@dataclass
class Geometry:
    """Kurvenpunkte aller Stränge hintereinander, dazu Rahmen, Dicke und Netz.

    Werte je Punkt: ``t`` (Farbverlauf entlang der Kurve), ``pen`` und ``even``
    (Zeitpunkt beim Zeichnen), ``height`` (0 unten bis 1 oben, Farbverlauf nach Höhe).
    ``mesh.per_vertex`` macht daraus Werte je Ecke des Netzes.
    """

    t: np.ndarray
    points: np.ndarray
    frames: Frames
    radii: np.ndarray
    mesh: TubeMesh
    pen: np.ndarray | None = None
    even: np.ndarray | None = None
    height: np.ndarray | None = None
    strands: int = 1

    def __post_init__(self) -> None:
        if self.pen is None:
            self.pen = self.t / self.t[-1] if self.t[-1] > 0 else self.t
        if self.even is None:
            self.even = arc_fraction(self.points)
        if self.height is None:
            self.height = height_fraction(self.points)


def height_fraction(points: np.ndarray) -> np.ndarray:
    """z je Punkt als Anteil 0 (unten) bis 1 (oben)."""
    z = points[:, 2]
    lo, hi = float(z.min()), float(z.max())
    return (z - lo) / (hi - lo) if hi > lo else np.zeros(len(z))


def curve_strands(doc: SpiroDocument, points: int) -> list[Strand]:
    """Die Linienzüge der Figur: eine Kurve (Modus D, G) oder viele (Modus E)."""
    s = doc.sampling
    g = doc.geometry
    if hasattr(g, "strands"):
        return g.strands(points, curvature_weight=s.curvature_weight, oversample=s.oversample)
    t = adaptive_parameters(g, points, curvature_weight=s.curvature_weight,
                            oversample=s.oversample)
    return [single_strand(t, g.evaluate(t))]


def _relative_curvature(points: np.ndarray) -> np.ndarray:
    """Krümmung mal Objektgröße je Punkt, robust auf [0, 1] normiert."""
    d1, d2 = periodic_derivatives(points, 1.0)
    speed = np.linalg.norm(d1, axis=1)
    cross = np.linalg.norm(np.cross(d1, d2), axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        kappa = np.where(speed > 1e-15, cross / speed**3, 0.0)
    scale = np.percentile(kappa, 95)
    if scale <= 0:
        return np.zeros(len(points))
    return np.clip(kappa / scale, 0.0, 1.0)


def build_geometry(doc: SpiroDocument, points: int | None = None) -> Geometry:
    """Erzeugt Kurve, Rahmen und Netz aus einem Dokument.

    ``points`` überschreibt ``sampling.points``, z. B. für eine schnelle Vorschau.
    """
    n = points or doc.sampling.points
    g = doc.geometry
    if isinstance(g, SurfaceParams):
        return surface_geometry(doc, n)
    return geometry_from_strands(doc, curve_strands(doc, n))


def surface_geometry(doc: SpiroDocument, points: int) -> Geometry:
    """Modus F: Flächennetz, Gitterröhren oder beides in einem Netz."""
    g, smp = doc.geometry, doc.sampling
    parts: list[Geometry] = []
    if g.display in ("sheet", "both"):
        sh = g.sheet(points, curvature_weight=smp.curvature_weight, oversample=smp.oversample)
        zeros = np.zeros_like(sh.points)
        parts.append(Geometry(
            t=sh.t, points=sh.points, frames=Frames(zeros, sh.normals, zeros),
            radii=np.full(len(sh.points), g.thickness / 2), mesh=sh.mesh,
            pen=sh.s, even=sh.s, strands=1,
        ))
    if g.display in ("grid", "both"):
        # Gitter mit eigenem Punktebudget: so viele Punkte wie eine Röhrenkurve
        strands = g.strands(points, curvature_weight=smp.curvature_weight,
                            oversample=smp.oversample)
        parts.append(geometry_from_strands(doc, strands))
    if len(parts) == 1:
        geo = parts[0]
        geo.height = height_fraction(geo.points)
        return geo
    cat = np.concatenate
    points_all = cat([p.points for p in parts])
    return Geometry(
        t=cat([p.t for p in parts]),
        points=points_all,
        frames=Frames(*(cat([getattr(p.frames, k) for p in parts])
                        for k in ("tangent", "normal", "binormal"))),
        radii=cat([p.radii for p in parts]),
        mesh=merge_meshes([p.mesh for p in parts]),
        pen=cat([p.pen for p in parts]),
        even=cat([p.even for p in parts]),
        height=height_fraction(points_all),
        strands=sum(p.strands for p in parts),
    )


def geometry_from_strands(doc: SpiroDocument, strands: list[Strand]) -> Geometry:
    """Rahmen, Dicke und Netz für jeden Strang, zu einem Netz zusammengefügt."""
    parts = [_strand_parts(doc, st.points, st.closed) for st in strands]
    cat = np.concatenate
    points = cat([st.points for st in strands])
    frames = Frames(*(cat([getattr(f, k) for f, _, _ in parts])
                      for k in ("tangent", "normal", "binormal")))
    return Geometry(
        t=cat([st.t for st in strands]),
        points=points,
        frames=frames,
        radii=cat([r for _, r, _ in parts]),
        mesh=merge_meshes([m for _, _, m in parts]),
        pen=cat([st.pen for st in strands]),
        even=cat([st.even for st in strands]),
        height=height_fraction(points),
        strands=len(strands),
    )


def geometry_from_curve(doc: SpiroDocument, t: np.ndarray, curve: np.ndarray) -> Geometry:
    """Rahmen, Dicke und Netz für eine fertig abgetastete geschlossene Kurve.

    ``t`` ist der Kurvenparameter je Punkt (für Farbverläufe), z. B. beim Morphen der
    Anteil der Bogenlänge.
    """
    frames, radii, mesh = _strand_parts(doc, curve, closed=True)
    return Geometry(t=t, points=curve, frames=frames, radii=radii, mesh=mesh)


def _strand_parts(doc: SpiroDocument, curve: np.ndarray, closed: bool):
    b = doc.body
    if b.frame == "frenet" and closed:
        frames = frenet_frames(curve)
    else:
        frames = parallel_transport_frames(curve, twist=b.twist if closed else 0, closed=closed)

    radii = np.full(len(curve), b.radius)
    if b.radius_mod == "curvature":
        # In engen Schleifen dünner, wie ein Federstrich.
        radii = b.radius * (1.0 - b.radius_mod_amount * _relative_curvature(curve))

    aspect = b.band_aspect if b.profile == "band" else 1.0
    mesh = tube_mesh(curve, frames, radius=radii, segments=b.segments, aspect=aspect,
                     closed=closed)
    return frames, radii, mesh
