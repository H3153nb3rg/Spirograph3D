"""Aus einer Kurve wird ein Körper: Röhre oder flaches Band.

Eine Kurve hat keine Dicke und wirft keinen Schatten. ``tube_mesh`` legt um jeden
Kurvenpunkt einen Querschnitt (Kreis oder Ellipse) in der Ebene von Normale und
Binormale und verbindet benachbarte Querschnitte zu Vierecken. Die Kurve gilt als
geschlossen, das Netz hat also keine offenen Enden.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .frames import Frames


@dataclass
class TubeMesh:
    vertices: np.ndarray  # (N * segments, 3) float
    faces: np.ndarray  # (N * segments, 4) int, Vierecke, Normalen nach außen
    segments: int


def tube_mesh(
    points: np.ndarray,
    frames: Frames,
    radius: float | np.ndarray = 0.01,
    segments: int = 16,
    aspect: float = 1.0,
) -> TubeMesh:
    """Röhren-Netz um eine geschlossene Kurve.

    radius   Radius (Halbachse in Normalenrichtung); Zahl oder ein Wert pro Punkt,
             z. B. abhängig von der Krümmung.
    segments Anzahl Ecken des Querschnitts.
    aspect   Verhältnis der Halbachse in Binormalenrichtung zur Halbachse in
             Normalenrichtung: 1 = runde Röhre, < 1 = flaches Band.
    """
    points = np.asarray(points, dtype=float)
    n = len(points)
    if segments < 3:
        raise ValueError("segments muss mindestens 3 sein")
    radii = np.broadcast_to(np.asarray(radius, dtype=float), (n,))

    theta = np.arange(segments) * (2 * np.pi / segments)
    cos_t = np.cos(theta)[None, :, None]
    sin_t = np.sin(theta)[None, :, None]
    normal = frames.normal[:, None, :]
    binormal = frames.binormal[:, None, :]
    offsets = radii[:, None, None] * (cos_t * normal + aspect * sin_t * binormal)
    vertices = (points[:, None, :] + offsets).reshape(-1, 3)

    i = np.arange(n)[:, None]
    j = np.arange(segments)[None, :]
    i_next = (i + 1) % n
    j_next = (j + 1) % segments
    # Reihenfolge so gewählt, dass die Flächennormalen nach außen zeigen.
    faces = np.stack(
        [
            i * segments + j,
            i * segments + j_next,
            i_next * segments + j_next,
            i_next * segments + j,
        ],
        axis=-1,
    ).reshape(-1, 4)
    return TubeMesh(vertices=vertices, faces=faces, segments=segments)
