"""Morphen: eine Figur geht in eine andere über.

Beide Kurven werden mit derselben Punktzahl gleichmäßig nach Bogenlänge abgetastet.
Punkt i der einen Kurve gehört dann zu Punkt i der anderen. Damit der Übergang ruhig
aussieht, werden Startpunkt und Laufrichtung der Zielkurve so gewählt, dass die
Punkte im Mittel möglichst kurze Wege haben. Jedes Zwischenbild ist die gewichtete
Mitte ``(1 - w) * A + w * B``; da beide Kurven geschlossen sind, ist es jede
Zwischenkurve auch. Röhre, Rahmen und Dicke entstehen für jedes Bild neu
(``pipeline.geometry_from_strands``), so bleibt der Querschnitt rund.

Modus E (Schichten): Jede Schicht geht in die gleiche Schicht der Zielfigur über, jede
senkrechte Linie in die gleiche Linie. Alle Schichten bekommen dieselbe Ausrichtung
(gesucht auf der mittleren Schicht), damit sich der Stapel nicht gegeneinander verdreht.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .animation import ease, frame_time
from .params import AnimationParams, SpiroDocument
from .pipeline import Geometry, curve_strands, geometry_from_strands
from .strands import Strand

ALIGN_SAMPLES = 512  # Punkte für die Suche nach Startpunkt und Richtung


def resample_closed(points: np.ndarray, n: int) -> np.ndarray:
    """``n`` Punkte in gleichen Abständen entlang der geschlossenen Kurve."""
    loop = np.vstack([points, points[:1]])
    seg = np.linalg.norm(np.diff(loop, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    target = np.arange(n) * (s[-1] / n)
    return np.stack([np.interp(target, s, loop[:, k]) for k in range(3)], axis=1)


def resample_open(points: np.ndarray, n: int) -> np.ndarray:
    """``n`` Punkte in gleichen Abständen entlang eines offenen Zugs, Enden bleiben."""
    seg = np.linalg.norm(np.diff(points, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    target = np.linspace(0.0, s[-1], n)
    return np.stack([np.interp(target, s, points[:, k]) for k in range(3)], axis=1)


def align(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """``b`` zyklisch verschoben und ggf. umgedreht, so dass es am besten zu ``a`` passt.

    Gesucht wird auf einer groben Abtastung, angewendet auf die volle.
    """
    shift, reverse = best_alignment(a, b)
    return apply_alignment(b, shift, reverse)


def apply_alignment(b: np.ndarray, shift: int, reverse: bool) -> np.ndarray:
    bb = b[::-1] if reverse else b
    return np.roll(bb, -shift, axis=0)


def best_alignment(a: np.ndarray, b: np.ndarray) -> tuple[int, bool]:
    """Verschiebung (in Punkten) und Umkehr, mit denen ``b`` am besten zu ``a`` passt."""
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
    return int(idx[k]), reverse


@dataclass
class MorphPair:
    """Start- und Zielstränge, Punkt für Punkt einander zugeordnet."""

    starts: list[Strand]
    ends: list[np.ndarray]  # je Strang (n, 3), passend zu starts ausgerichtet

    @property
    def start(self) -> np.ndarray:
        """Alle Startpunkte hintereinander (bei einer Kurve: die Kurve)."""
        return np.vstack([s.points for s in self.starts])

    @property
    def end(self) -> np.ndarray:
        return np.vstack(self.ends)

    def strands(self, w: float) -> list[Strand]:
        return [s.with_points((1.0 - w) * s.points + w * e) for s, e in zip(self.starts, self.ends)]

    def curve(self, w: float) -> np.ndarray:
        return (1.0 - w) * self.start + w * self.end


def _even(strand: Strand, n: int) -> Strand:
    """Strang mit ``n`` Punkten gleichmäßig nach Länge; Farbe und Stift laufen gleichmäßig."""
    if strand.closed:
        pts = resample_closed(strand.points, n)
        local = np.arange(n) / n
        t = np.linspace(0.0, 1.0, n)
    else:
        pts = resample_open(strand.points, n)
        local = np.linspace(0.0, 1.0, n)
        t = np.full(n, float(strand.t[0]))
    return Strand(pts, t, local, strand.closed, strand.offset, strand.span)


def morph_pair(doc: SpiroDocument, points: int | None = None) -> MorphPair:
    """Start- und Zielstränge mit gleicher Punktzahl, zueinander ausgerichtet."""
    target = doc.animation.morph_geometry()
    if target is None:
        raise ValueError("animation.morph_to fehlt")
    n = points or doc.sampling.points
    target_doc = SpiroDocument(geometry=target, sampling=doc.sampling)
    # Dichter abtasten als nötig, dann gleichmäßig nach Länge verteilen.
    a_strands = curve_strands(doc, 2 * n)
    b_strands = curve_strands(target_doc, 2 * n)
    if len(a_strands) != len(b_strands):
        raise ValueError("Start und Ziel brauchen gleich viele Schichten und Linien")
    per = max(3, len(a_strands[0].points) // 2)
    starts, ends = [], []
    for sa, sb in zip(a_strands, b_strands):
        k = max(3, len(sa.points) // 2) if not sa.closed else per
        starts.append(_even(sa, k))
        ends.append(_even(sb, k).points)
    closed = [i for i, s in enumerate(starts) if s.closed]
    if closed:
        ref = closed[len(closed) // 2]
        shift, reverse = best_alignment(starts[ref].points, ends[ref])
        for i in closed:
            ends[i] = apply_alignment(ends[i], shift, reverse)
    return MorphPair(starts, ends)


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
    return geometry_from_strands(doc, pair.strands(w))
