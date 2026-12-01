"""Live-Vorschau: baut nach jeder Änderung Szene (und, wenn nötig, die Platten) neu auf."""

from __future__ import annotations

from contextlib import contextmanager

from . import scene as voronoi_scene
from .convert import settings_to_document
from .core import voronoi3d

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


def is_suspended() -> bool:
    return _suspended > 0


def refresh(context, force: bool = False) -> bool:
    """Baut die Vorschau-Szene; gibt False zurück, wenn die Parameter ungültig sind."""
    s = context.scene.voronoi3d
    try:
        doc = settings_to_document(s)
        if s.live_preview or force:
            # Dichtebild fehlt o. ä.: erst beim Berechnen der Zellen erkennbar
            geo = voronoi_scene.setup_scene(doc, context.scene, percentage=s.preview_percent,
                                            use_gpu=None)
    except (voronoi3d.ParameterError, ValueError) as exc:
        s.last_error = str(exc)
        return False
    s.last_error = ""
    if not (s.live_preview or force):
        return True
    s.info = voronoi_scene.describe(doc, geo)
    return True


def request_update(context) -> None:
    if _suspended or context is None or context.scene is None:
        return
    refresh(context)
