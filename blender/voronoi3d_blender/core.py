"""Bindet den Geometrie-Kern und die gemeinsamen Blender-Teile ein.

Im fertigen Add-on (Zip aus scripts/build_addon.py) liegen ``voronoi3d``, ``printcore``
und ``printcore_blender`` als Unterpakete in ``voronoi3d_blender``. In der Entwicklung
werden stattdessen das installierte Paket ``voronoi3d`` (pip install -e .) und
``blender/printcore_blender`` aus dem Repository benutzt.
"""

try:
    from . import voronoi3d  # type: ignore[attr-defined]  # im Zip mitgeliefert
except ImportError:  # Entwicklung: pip install -e .
    import voronoi3d  # noqa: F401

try:
    from . import printcore_blender  # type: ignore[attr-defined]  # im Zip mitgeliefert
except ImportError:  # Entwicklung: blender/ liegt im Suchpfad
    import printcore_blender  # noqa: F401

__all__ = ["printcore_blender", "voronoi3d"]
