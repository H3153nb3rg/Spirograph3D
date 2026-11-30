"""Bindet den Geometrie-Kern ein.

Im fertigen Add-on (Zip aus scripts/build_addon.py) liegt der Kern als Unterpaket
``spiro3d_blender/spiro3d``. In der Entwicklung wird stattdessen das im virtuellen
Environment installierte Paket ``spiro3d`` benutzt.
"""

try:
    from . import spiro3d  # type: ignore[attr-defined]  # im Zip mitgeliefert
except ImportError:  # Entwicklung: pip install -e .
    import spiro3d  # noqa: F401

__all__ = ["spiro3d"]
