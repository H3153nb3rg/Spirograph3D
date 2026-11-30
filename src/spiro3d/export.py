"""Einfacher OBJ-Export, um Kurven und Netze ohne Blender anzusehen (z. B. in einem 3D-Viewer)."""

from __future__ import annotations

from pathlib import Path

import numpy as np


def write_obj(
    path: str | Path,
    vertices: np.ndarray,
    faces: np.ndarray | None = None,
    closed_line: bool = False,
) -> None:
    """Schreibt Punkte und Flächen als Wavefront-OBJ.

    Ohne ``faces`` und mit ``closed_line=True`` werden die Punkte als geschlossene
    Linie geschrieben (die reine Kurve).
    """
    vertices = np.asarray(vertices, dtype=float)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("# spiro3d\n")
        for x, y, z in vertices:
            fh.write(f"v {x:.6f} {y:.6f} {z:.6f}\n")
        if faces is not None:
            for face in np.asarray(faces, dtype=int) + 1:
                fh.write("f " + " ".join(str(k) for k in face) + "\n")
        elif closed_line:
            indices = list(range(1, len(vertices) + 1)) + [1]
            fh.write("l " + " ".join(str(k) for k in indices) + "\n")
