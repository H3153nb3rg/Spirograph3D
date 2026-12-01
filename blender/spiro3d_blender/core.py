"""Bindet den Geometrie-Kern und die gemeinsamen Blender-Teile ein.

Im fertigen Add-on (Zip aus scripts/build_addon.py) liegen ``spiro3d``, ``printcore``
und ``printcore_blender`` als Unterpakete in ``spiro3d_blender``. In der Entwicklung
werden stattdessen das installierte Paket ``spiro3d`` (pip install -e .) und
``blender/printcore_blender`` aus dem Repository benutzt.
"""

try:
    from . import spiro3d  # type: ignore[attr-defined]  # im Zip mitgeliefert
except ImportError:  # Entwicklung: pip install -e .
    import spiro3d  # noqa: F401

try:
    from . import printcore_blender  # type: ignore[attr-defined]  # im Zip mitgeliefert
except ImportError:  # Entwicklung: blender/ liegt im Suchpfad
    import printcore_blender  # noqa: F401

__all__ = ["printcore_blender", "spiro3d"]
