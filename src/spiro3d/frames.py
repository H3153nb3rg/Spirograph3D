"""Bewegte Rahmen entlang geschlossener Kurven.

Ein Rahmen ist pro Punkt ein Dreibein aus Tangente T, Normale N und Binormale B.
Er bestimmt, wie der Querschnitt einer Röhre oder eines Bandes ausgerichtet ist,
und später in Modus G, wie die Radscheibe auf der Führungskurve steht.

* ``parallel_transport_frames``: dreht sich so wenig wie möglich um die Tangente
  (Rotation Minimizing Frame, Doppelreflexion nach Wang et al. 2008). Bei
  geschlossenen Kurven wird der Restwinkel am Ende gleichmäßig verteilt, damit
  sich der Rahmen nahtlos schließt.
* ``frenet_frames``: Normale zeigt zum Krümmungsmittelpunkt. Kann an Wendestellen
  springen; als Stilmittel für Modus G gewünscht.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass
class Frames:
    tangent: np.ndarray  # (N, 3)
    normal: np.ndarray  # (N, 3)
    binormal: np.ndarray  # (N, 3)


def _normalize(vectors: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vectors, axis=-1, keepdims=True)
    return vectors / np.where(norms > 1e-15, norms, 1.0)


def closed_tangents(points: np.ndarray) -> np.ndarray:
    """Einheitstangenten einer geschlossenen Punktfolge (zentrale Differenzen)."""
    return _normalize(np.roll(points, -1, axis=0) - np.roll(points, 1, axis=0))


def _any_perpendicular(t: np.ndarray) -> np.ndarray:
    ref = np.array([0.0, 0.0, 1.0]) if abs(t[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    r = ref - (ref @ t) * t
    return r / np.linalg.norm(r)


def _rotate_about(vectors: np.ndarray, axes: np.ndarray, angles: np.ndarray) -> np.ndarray:
    """Dreht jeden Vektor um seine (Einheits-)Achse um den jeweiligen Winkel (Rodrigues)."""
    cos_a = np.cos(angles)[:, None]
    sin_a = np.sin(angles)[:, None]
    dot = np.sum(axes * vectors, axis=1, keepdims=True)
    return vectors * cos_a + np.cross(axes, vectors) * sin_a + axes * dot * (1 - cos_a)


def _double_reflection(x0, x1, t0, t1, r0) -> np.ndarray:
    v1 = x1 - x0
    c1 = v1 @ v1
    if c1 < 1e-30:
        r_l, t_l = r0, t0
    else:
        r_l = r0 - (2.0 / c1) * (v1 @ r0) * v1
        t_l = t0 - (2.0 / c1) * (v1 @ t0) * v1
    v2 = t1 - t_l
    c2 = v2 @ v2
    if c2 < 1e-30:
        return r_l
    return r_l - (2.0 / c2) * (v2 @ r_l) * v2


def open_tangents(points: np.ndarray) -> np.ndarray:
    """Einheitstangenten einer offenen Punktfolge (einseitige Differenzen an den Enden)."""
    return _normalize(np.gradient(points, axis=0))


def parallel_transport_frames(points: np.ndarray, twist: int = 0, closed: bool = True) -> Frames:
    """Rotationsminimierender Rahmen für eine geschlossene (oder offene) Kurve.

    ``twist`` fügt ganze Umdrehungen des Rahmens um die Tangente hinzu
    (z. B. für ein verdrilltes Band); 0 = so wenig Drehung wie möglich.
    Bei einer offenen Kurve entfällt der Abgleich von Anfang und Ende.
    """
    points = np.asarray(points, dtype=float)
    n = len(points)
    tangents = closed_tangents(points) if closed else open_tangents(points)

    normals = np.empty_like(points)
    normals[0] = _any_perpendicular(tangents[0])
    for i in range(n - 1):
        normals[i + 1] = _double_reflection(
            points[i], points[i + 1], tangents[i], tangents[i + 1], normals[i]
        )
    if closed:
        # Einmal ganz herum transportieren: Abweichung zum Startrahmen messen.
        closing = _double_reflection(points[-1], points[0], tangents[-1], tangents[0],
                                     normals[-1])
        t0 = tangents[0]
        mismatch = math.atan2(np.cross(closing, normals[0]) @ t0, closing @ normals[0])
        total = mismatch + 2 * math.pi * twist
        angles = total * np.arange(n) / n
    else:
        angles = 2 * math.pi * twist * np.arange(n) / max(1, n - 1)
    normals = _normalize(_rotate_about(normals, tangents, angles))
    # Numerische Reste entfernen: N exakt senkrecht zu T.
    normals = _normalize(normals - np.sum(normals * tangents, axis=1, keepdims=True) * tangents)
    binormals = np.cross(tangents, normals)
    return Frames(tangent=tangents, normal=normals, binormal=binormals)


def frenet_frames(points: np.ndarray) -> Frames:
    """Frenet-Rahmen: Normale zeigt zum Krümmungsmittelpunkt.

    Wo die Kurve (fast) gerade ist, wird die vorherige Normale übernommen.
    """
    points = np.asarray(points, dtype=float)
    tangents = closed_tangents(points)
    dt = np.roll(tangents, -1, axis=0) - np.roll(tangents, 1, axis=0)
    dt -= np.sum(dt * tangents, axis=1, keepdims=True) * tangents
    lengths = np.linalg.norm(dt, axis=1)

    normals = np.empty_like(points)
    valid = lengths > 1e-9
    if not np.any(valid):
        return parallel_transport_frames(points)
    first = int(np.argmax(valid))
    previous = dt[first] / lengths[first]
    n = len(points)
    for k in range(n):
        i = (first + k) % n
        if valid[i]:
            previous = dt[i] / lengths[i]
        else:
            previous = _normalize(previous - (previous @ tangents[i]) * tangents[i])
        normals[i] = previous
    binormals = np.cross(tangents, normals)
    return Frames(tangent=tangents, normal=normals, binormal=binormals)
