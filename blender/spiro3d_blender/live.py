"""Live-Vorschau: baut nach jeder Änderung Netz und Szene neu auf."""

from __future__ import annotations

from contextlib import contextmanager

from . import scene as spiro_scene
from .convert import settings_to_document
from .core import spiro3d

_suspended = 0


@contextmanager
def suspended():
    """Unterdrückt Updates, z. B. während eine Datei in die Regler geladen wird."""
    global _suspended
    _suspended += 1
    try:
        yield
    finally:
        _suspended -= 1


def refresh(context, force: bool = False) -> bool:
    """Baut die Vorschau-Szene; gibt False zurück, wenn die Parameter ungültig sind."""
    s = context.scene.spiro3d
    try:
        doc = settings_to_document(s)
    except (spiro3d.ParameterError, ValueError, ZeroDivisionError) as exc:
        s.last_error = str(exc)
        return False
    s.last_error = ""
    if not (s.live_preview or force):
        return True
    spiro_scene.setup_scene(doc, context.scene, points=min(s.preview_points, doc.sampling.points),
                            percentage=s.preview_percent, use_gpu=None)
    s.info = describe(doc.geometry)
    return True


def describe(geometry) -> str:
    """Kurze Info für das Panel, z. B. Umläufe und Radradius in Modus G."""
    if isinstance(geometry, spiro3d.RollingParams):
        return (f"{geometry.loops()} Umläufe, Radradius {geometry.wheel_radius():.4f}")
    if isinstance(geometry, spiro3d.LayeredParams):
        return (f"Breite {geometry.width():.3f}, Höhe {geometry.height * geometry.width():.3f}")
    return ""


def request_update(context) -> None:
    if _suspended or context is None or context.scene is None:
        return
    refresh(context)
