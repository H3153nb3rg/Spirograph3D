"""Gemeinsame Blender-Teile aller Generatoren: Licht, Boden, Welt, Kamera, Render, Vorschau.

Kein eigenes Add-on: Spiro3D (und später Voronoi3D) bringen dieses Paket im Zip mit.
"""

from . import scene

__all__ = ["scene"]
