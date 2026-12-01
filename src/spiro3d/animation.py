"""Zeitplan der Animation, unabhängig von Blender.

Drehung: ``orbit_angle`` liefert für jedes Bild den Drehwinkel in Grad, für die Figur
oder die Kamera (``animation.orbit``).

Zeichnen (optional): Für jedes Bild des Videos liefert ``draw_progress`` den
gezeichneten Anteil 0..1. Blender blendet alles aus, was über
diesem Anteil liegt; welcher Wert verglichen wird, bestimmt ``draw_speed``:

* ``pen``: Kurvenparameter t, also das Tempo des Stifts im Spirographen. In engen
  Schleifen ist der Stift langsam, auf langen Bögen schnell.
* ``even``: Bogenlänge, die Linie wächst überall gleich schnell.

``video_document`` macht aus dem Druck-Dokument eines für das Video (Bildgröße,
Renderer, Samples), damit Kamera und Szene denselben Weg wie das Druckbild nehmen.
"""

from __future__ import annotations

import copy

import numpy as np

from .params import AnimationParams, SpiroDocument


def ease(x: float, kind: str) -> float:
    """Zeitverlauf 0..1 -> 0..1."""
    x = min(1.0, max(0.0, x))
    if kind == "linear":
        return x
    if kind == "smooth":  # Smootherstep: Tempo und Beschleunigung an beiden Enden 0
        return x * x * x * (x * (6 * x - 15) + 10)
    if kind == "ease_out":
        return 1 - (1 - x) ** 3
    raise ValueError(f"unbekannter Zeitverlauf {kind!r}")


def frame_time(anim: AnimationParams, frame: int) -> float:
    """Zeit in Sekunden von Bild ``frame`` (ab 1, wie in Blender)."""
    return (frame - 1) / anim.fps


def orbit_angle(anim: AnimationParams, frame: int) -> float:
    """Drehwinkel in Grad in Bild ``frame`` (ab 1).

    ``linear`` teilt durch die Bildzahl: Bei 360 Grad folgt auf das letzte Bild wieder
    das erste, ohne dass ein Winkel doppelt vorkommt (nahtlose Schleife). Die anderen
    Verläufe erreichen den vollen Winkel im letzten Bild.
    """
    if anim.orbit == "none":
        return 0.0
    n = anim.frames
    if anim.orbit_easing == "linear":
        x = (frame - 1) / n
    else:
        x = (frame - 1) / (n - 1) if n > 1 else 1.0
    return anim.orbit_deg * ease(x, anim.orbit_easing)


def draw_progress(anim: AnimationParams, frame: int) -> float:
    """Gezeichneter Anteil der Kurve in Bild ``frame`` (ab 1)."""
    if not anim.draw:
        return 1.0
    t = frame_time(anim, frame)
    x = (t - anim.draw_start_s) / (anim.draw_end_s - anim.draw_start_s)
    return ease(x, anim.draw_easing)


def progress_table(anim: AnimationParams) -> np.ndarray:
    """Gezeichneter Anteil für alle Bilder 1..frames."""
    return np.array([draw_progress(anim, f) for f in range(1, anim.frames + 1)])


def angle_table(anim: AnimationParams) -> np.ndarray:
    """Drehwinkel (Grad) für alle Bilder 1..frames."""
    return np.array([orbit_angle(anim, f) for f in range(1, anim.frames + 1)])


def arc_fraction(points: np.ndarray) -> np.ndarray:
    """Zurückgelegte Bogenlänge je Punkt als Anteil 0..1 (offener Zug, letzter Punkt = 1)."""
    seg = np.linalg.norm(np.diff(points, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    return s / s[-1] if s[-1] > 0 else s


# Ausgabe-Abschnitt mit genau width_px x height_px Pixeln: dpi 100, Maße in mm passend.
_VIDEO_DPI = 100


def video_document(doc: SpiroDocument) -> SpiroDocument:
    """Kopie, deren ``output`` dem Video entspricht (Pixel, Renderer, Samples).

    Ein Video hat keinen transparenten Hintergrund; ``transparent`` wird zur Farbe.
    """
    a = doc.animation
    video = copy.deepcopy(doc)
    o = video.output
    o.paper = "custom"
    o.width_mm = a.width_px * 25.4 / _VIDEO_DPI
    o.height_mm = a.height_px * 25.4 / _VIDEO_DPI
    o.orientation = "landscape" if a.width_px >= a.height_px else "portrait"
    o.dpi = _VIDEO_DPI
    o.engine = a.engine
    o.render_samples = a.render_samples
    o.file = "png8"
    o.validate()
    assert o.pixels == (a.width_px, a.height_px), (o.pixels, a.width_px, a.height_px)
    if video.background.mode == "transparent":
        video.background.mode = "color"
    return video


def video_paths(doc: SpiroDocument, directory) -> dict:
    """Pfade eines Video-Exports: Video oder Bilderordner und Parameterdatei."""
    from pathlib import Path

    from .storage import export_basename

    directory = Path(directory)
    base = export_basename(doc)
    return {
        "video": directory / f"{base}.mp4",
        "frames": directory / f"{base}_bilder",
        "params": directory / f"{base}.json",
    }
