"""OBJ-Export, um die Platten ohne Blender anzusehen (z. B. in einem 3D-Viewer)."""

from __future__ import annotations

from pathlib import Path

import numpy as np


def write_obj(path: str | Path, layers: list) -> None:
    """Schreibt alle Ebenen als Objekte (``o ebene-01`` …) in eine OBJ-Datei, Einheit mm."""
    offset = 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("# voronoi3d, Einheit mm\n")
        for layer in layers:
            mesh = layer.mesh
            fh.write(f"o ebene-{layer.outline.index + 1:02d}\n")
            np.savetxt(fh, mesh.vertices, fmt="v %.4f %.4f %.4f")
            np.savetxt(fh, mesh.faces + offset, fmt="f %d %d %d")
            offset += len(mesh.vertices)
