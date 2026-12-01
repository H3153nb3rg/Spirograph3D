"""Morphen: eine Figur geht in eine andere über.

Beide Kurven werden mit derselben Punktzahl gleichmäßig nach Bogenlänge abgetastet.
Punkt i der einen Kurve gehört dann zu Punkt i der anderen. Damit der Übergang ruhig
aussieht, werden Startpunkt und Laufrichtung der Zielkurve so gewählt, dass die
Punkte im Mittel möglichst kurze Wege haben. Jedes Zwischenbild ist die gewichtete
Mitte ``(1 - w) * A + w * B``; da beide Kurven geschlossen sind, ist es jede
Zwischenkurve auch. Röhre, Rahmen und Dicke entstehen für jedes Bild neu
(``pipeline.geometry_from_curve``), so bleibt der Querschnitt rund.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .animation import ease, frame_time
from .params import AnimationParams, SpiroDocument
from .pipeline import Geometry, geometry_from_curve
from .sampling import adaptive_parameters

ALIGN_SAMPLES = 512  # Punkte für die Suche nach Startpunkt und Richtung


def resample_closed(points: np.ndarray, n: int) -> np.ndarray:
    """``n`` Punkte in gleichen Abständen entlang der geschlossenen Kurve."""
    loop = np.vstack([points, points[:1]])
    seg = np.linalg.norm(np.diff(loop, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    target = np.arange(n) * (s[-1] / n)
    return np.stack([np.interp(target, s, loop[:, k]) for k in range(3)], axis=1)


def align(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """``b`` zyklisch verschoben und ggf. umgedreht, so dass es am besten zu ``a`` passt.

    Gesucht wird auf einer groben Abtastung, angewendet auf die volle.
    """
    n = len(a)
    m = min(ALIGN_SAMPLES, n)
    idx = (np.arange(m) * n) // m
    ca = a[idx]
    best = (np.inf, 0, False)
    for reverse in (False, True):
        bb = b[::-1] if reverse else b
        cb = bb[idx]
        # Abstand für jede grobe Verschiebung k (in Schritten von n/m Punkten)
        for k in range(m):
            d = float(np.sum((ca - np.roll(cb, -k, axis=0)) ** 2))
            if d < best[0]:
                best = (d, k, reverse)
    _, k, reverse = best
    bb = b[::-1] if reverse else b
    return np.roll(bb, -int(idx[k]), axis=0)


@dataclass
class MorphPair:
    start: np.ndarray  # (n, 3)
    end: np.ndarray  # (n, 3), passend zu start ausgerichtet

    def curve(self, w: float) -> np.ndarray:
        return (1.0 - w) * self.start + w * self.end


def _dense(geometry, doc: SpiroDocument, n: int) -> np.ndarray:
    s = doc.sampling
    t = adaptive_parameters(geometry, n, curvature_weight=s.curvature_weight,
                            oversample=s.oversample)
    return geometry.evaluate(t)


def morph_pair(doc: SpiroDocument, points: int | None = None) -> MorphPair:
    """Start- und Zielkurve mit gleicher Punktzahl, zueinander ausgerichtet."""
    target = doc.animation.morph_geometry()
    if target is None:
        raise ValueError("animation.morph_to fehlt")
    n = points or doc.sampling.points
    # Dichter abtasten als nötig, dann gleichmäßig nach Länge verteilen.
    a = resample_closed(_dense(doc.geometry, doc, 2 * n), n)
    b = resample_closed(_dense(target, doc, 2 * n), n)
    return MorphPair(a, align(a, b))


def morph_weight(anim: AnimationParams, frame: int) -> float:
    """Anteil der Zielfigur in Bild ``frame`` (ab 1): 0 = Start, 1 = Ziel."""
    if not anim.morph:
        return 0.0
    x = (frame_time(anim, frame) - anim.morph_start_s) / (anim.morph_end_s - anim.morph_start_s)
    if anim.morph_return:
        x = 1.0 - abs(2.0 * min(max(x, 0.0), 1.0) - 1.0)  # 0 -> 1 -> 0
    return ease(x, anim.morph_easing)


def weight_table(anim: AnimationParams) -> np.ndarray:
    return np.array([morph_weight(anim, f) for f in range(1, anim.frames + 1)])


def morph_geometry(doc: SpiroDocument, pair: MorphPair, w: float) -> Geometry:
    """Kurve, Rahmen und Netz für den Anteil ``w`` der Zielfigur."""
    curve = pair.curve(w)
    t = np.linspace(0.0, 1.0, len(curve))
    return geometry_from_curve(doc, t, curve)
