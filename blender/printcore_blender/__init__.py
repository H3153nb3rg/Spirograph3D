"""Gemeinsame Blender-Teile aller Generatoren: Licht, Boden, Welt, Kamera, Render, Vorschau.

Kein eigenes Add-on: Spiro3D und Voronoi3D bringen dieses Paket im Zip mit.
"""

from . import animation, scene

__all__ = ["animation", "scene"]
