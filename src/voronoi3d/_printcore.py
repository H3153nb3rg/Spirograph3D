"""Bindet den gemeinsamen Kern ``printcore`` ein.

Installiert (``pip install -e .``) liegt ``printcore`` neben ``voronoi3d``. Im
Blender-Add-on (Zip aus scripts/build_addon.py) liegen beide als Unterpakete des
Add-ons nebeneinander, dann greift der relative Import.
"""

try:
    from .. import printcore  # type: ignore[attr-defined]  # im Add-on-Zip
except ImportError:  # installiertes Paket oder Entwicklung
    import printcore  # noqa: F401

__all__ = ["printcore"]
