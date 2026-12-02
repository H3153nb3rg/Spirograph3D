"""Aus einer Kurve wird ein Körper: Röhre oder flaches Band.

Eine Kurve hat keine Dicke und wirft keinen Schatten. ``tube_mesh`` legt um jeden
Kurvenpunkt einen Querschnitt (Kreis oder Ellipse) in der Ebene von Normale und
Binormale und verbindet benachbarte Querschnitte zu Vierecken. Eine geschlossene
Kurve ergibt ein Netz ohne offene Enden. Eine offene Kurve (z. B. die senkrechten
Linien in Modus E) bekommt an beiden Enden eine Halbkugel als Abschluss.

``merge_meshes`` fügt mehrere Netze (Stränge) zu einem zusammen.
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
    rings: np.ndarray | None = None  # Kurvenpunkt je Querschnitt (für Werte je Ecke)

    def per_vertex(self, values: np.ndarray) -> np.ndarray:
        """Wert je Kurvenpunkt -> Wert je Ecke des Netzes."""
        values = np.asarray(values)
        rings = self.rings if self.rings is not None else np.arange(len(values))
        return np.repeat(values[rings], self.segments)


CAP_RINGS = 4  # Querschnitte je Halbkugel an offenen Enden


def merge_meshes(meshes: list[TubeMesh]) -> TubeMesh:
    """Ein Netz aus mehreren; ``rings`` zählt die Kurvenpunkte fortlaufend weiter."""
    if len(meshes) == 1:
        return meshes[0]
    segments = meshes[0].segments
    vertices, faces, rings = [], [], []
    v_off = p_off = 0
    for m in meshes:
        if m.segments != segments:
            raise ValueError("alle Netze brauchen dieselbe Segmentzahl")
        r = m.rings if m.rings is not None else np.arange(len(m.vertices) // segments)
        vertices.append(m.vertices)
        faces.append(m.faces + v_off)
        rings.append(r + p_off)
        v_off += len(m.vertices)
        p_off += int(r.max()) + 1
    return TubeMesh(np.vstack(vertices), np.vstack(faces), segments, np.concatenate(rings))


def tube_mesh(
    points: np.ndarray,
    frames: Frames,
    radius: float | np.ndarray = 0.01,
    segments: int = 16,
    aspect: float = 1.0,
    closed: bool = True,
) -> TubeMesh:
    """Röhren-Netz um eine geschlossene Kurve.

    radius   Radius (Halbachse in Normalenrichtung); Zahl oder ein Wert pro Punkt,
             z. B. abhängig von der Krümmung.
    segments Anzahl Ecken des Querschnitts.
    aspect   Verhältnis der Halbachse in Binormalenrichtung zur Halbachse in
             Normalenrichtung: 1 = runde Röhre, < 1 = flaches Band.
    closed   False: offene Kurve, Enden mit Halbkugeln geschlossen.
    """
    points = np.asarray(points, dtype=float)
    n = len(points)
    if segments < 3:
        raise ValueError("segments muss mindestens 3 sein")
    radii = np.broadcast_to(np.asarray(radius, dtype=float), (n,))

    theta = np.arange(segments) * (2 * np.pi / segments)
    cos_t = np.cos(theta)[None, :, None]
    sin_t = np.sin(theta)[None, :, None]
    rings = np.arange(n)
    centers, normal, binormal, tangent = points, frames.normal, frames.binormal, frames.tangent
    if not closed:
        # Halbkugeln: weitere Querschnitte über die Enden hinaus, der letzte mit Radius 0.
        a = np.arange(1, CAP_RINGS + 1) * (np.pi / 2 / CAP_RINGS)
        start = CAP_RINGS - 1 - np.arange(CAP_RINGS)  # vom Pol zur Röhre
        ext_r = np.concatenate([radii[0] * np.cos(a)[::-1], radii, radii[-1] * np.cos(a)])
        ext_c = np.concatenate([
            points[0] - np.outer(radii[0] * np.sin(a)[start], tangent[0]),
            points,
            points[-1] + np.outer(radii[-1] * np.sin(a), tangent[-1]),
        ])
        rings = np.concatenate([np.zeros(CAP_RINGS, int), rings, np.full(CAP_RINGS, n - 1)])
        normal, binormal = normal[rings], binormal[rings]
        centers, radii = ext_c, ext_r
    k = len(centers)
    offsets = radii[:, None, None] * (cos_t * normal[:, None, :]
                                      + aspect * sin_t * binormal[:, None, :])
    vertices = (centers[:, None, :] + offsets).reshape(-1, 3)

    i = np.arange(k if closed else k - 1)[:, None]
    j = np.arange(segments)[None, :]
    i_next = (i + 1) % k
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
    return TubeMesh(vertices=vertices, faces=faces, segments=segments, rings=rings)
