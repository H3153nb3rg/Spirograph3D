"""Voronoi3D für Blender: Voronoi-Schichten mit Live-Vorschau, Licht, Schatten und Druck-Export.

Bedienung: 3D-Viewport, Seitenleiste (Taste N), Reiter „Voronoi3D“.
"""

from __future__ import annotations

import bpy

from . import operators, panels, props
from . import scene as voronoi_scene


def _ensure_scene_initialized():
    """Beim ersten Start das Beispiel laden, wenn noch keine Ebenen da sind."""
    context = bpy.context
    scene = getattr(context, "scene", None)
    if scene is None or not hasattr(scene, "voronoi3d"):
        return None
    if len(scene.voronoi3d.layers) == 0:
        _hide_startup_objects(scene)
        operators.load_into_settings(context, operators.example_document())
    return None


def _hide_startup_objects(scene) -> None:
    """Würfel, Lampe und Kamera der Blender-Startdatei würden das Motiv verdecken.

    Sie werden nur ausgeblendet (nicht gelöscht) und nur, wenn die Szene genau aus
    diesen drei Objekten besteht.
    """
    if sorted(o.name for o in scene.objects) != ["Camera", "Cube", "Light"]:
        return
    for obj in scene.objects:
        obj.hide_render = True
        obj.hide_viewport = True


def register() -> None:
    props.register()
    operators.register()
    panels.register()
    voronoi_scene.register_handlers()  # Animation: Platten je Bild
    # Timer: Szenendaten sind während register() noch nicht zugänglich.
    bpy.app.timers.register(_ensure_scene_initialized, first_interval=0.1)


def unregister() -> None:
    if bpy.app.timers.is_registered(_ensure_scene_initialized):
        bpy.app.timers.unregister(_ensure_scene_initialized)
    voronoi_scene.unregister_handlers()
    panels.unregister()
    operators.unregister()
    props.unregister()
