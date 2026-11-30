"""Geometrie-Kern für 3D-Spirographen.

Der Kern hängt nur von numpy ab, damit er unverändert im Python von Blender läuft.

Ablauf:

    params = EpicycleParams(circles=[...])
    t = adaptive_parameters(params, 20000)       # Abtastung
    points = evaluate(params, t)                  # Kurve
    frames = parallel_transport_frames(points)    # Rahmen
    mesh = tube_mesh(points, frames, radius=0.01) # Röhre
"""

from .epicycles import (
    Circle,
    EpicycleParams,
    closing_period,
    epitrochoid,
    evaluate,
    hypotrochoid,
)
from .export import write_obj
from .frames import Frames, frenet_frames, parallel_transport_frames
from .mesh import TubeMesh, tube_mesh
from .sampling import adaptive_parameters, uniform_parameters

__version__ = "0.1.0"

__all__ = [
    "Circle",
    "EpicycleParams",
    "Frames",
    "TubeMesh",
    "adaptive_parameters",
    "closing_period",
    "epitrochoid",
    "evaluate",
    "frenet_frames",
    "hypotrochoid",
    "parallel_transport_frames",
    "tube_mesh",
    "uniform_parameters",
    "write_obj",
    "__version__",
]
