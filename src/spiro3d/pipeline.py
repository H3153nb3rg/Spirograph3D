"""Von der Parameterdatei zum Netz: derselbe Weg für GUI, Kommandozeile und Blender."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .frames import Frames, frenet_frames, parallel_transport_frames
from .mesh import TubeMesh, tube_mesh
from .params import SpiroDocument
from .sampling import adaptive_parameters, periodic_derivatives


@dataclass
class Geometry:
    t: np.ndarray
    points: np.ndarray
    frames: Frames
    radii: np.ndarray
    mesh: TubeMesh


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
    s = doc.sampling
    t = adaptive_parameters(
        doc.geometry, points or s.points, curvature_weight=s.curvature_weight,
        oversample=s.oversample,
    )
    curve = doc.geometry.evaluate(t)
    return geometry_from_curve(doc, t, curve)


def geometry_from_curve(doc: SpiroDocument, t: np.ndarray, curve: np.ndarray) -> Geometry:
    """Rahmen, Dicke und Netz für eine fertig abgetastete geschlossene Kurve.

    ``t`` ist der Kurvenparameter je Punkt (für Farbverläufe), z. B. beim Morphen der
    Anteil der Bogenlänge.
    """
    b = doc.body
    if b.frame == "frenet":
        frames = frenet_frames(curve)
    else:
        frames = parallel_transport_frames(curve, twist=b.twist)

    radii = np.full(len(curve), b.radius)
    if b.radius_mod == "curvature":
        # In engen Schleifen dünner, wie ein Federstrich.
        radii = b.radius * (1.0 - b.radius_mod_amount * _relative_curvature(curve))

    aspect = b.band_aspect if b.profile == "band" else 1.0
    mesh = tube_mesh(curve, frames, radius=radii, segments=b.segments, aspect=aspect)
    return Geometry(t=t, points=curve, frames=frames, radii=radii, mesh=mesh)
