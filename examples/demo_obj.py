"""Erzeugt eine räumliche Rosette als Röhre und speichert sie als OBJ.

Aufruf (im aktivierten virtuellen Environment):

    python examples/demo_obj.py            # schreibt out/rosette.obj
    python examples/demo_obj.py --points 200000

Die OBJ-Datei lässt sich in Blender (Datei > Importieren > Wavefront) oder in jedem
3D-Viewer öffnen.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from spiro3d import (
    Circle,
    EpicycleParams,
    adaptive_parameters,
    closing_period,
    evaluate,
    parallel_transport_frames,
    tube_mesh,
    write_obj,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--points", type=int, default=20000)
    parser.add_argument("--segments", type=int, default=12)
    parser.add_argument("--radius", type=float, default=0.012)
    parser.add_argument("--out", type=Path, default=Path("out/rosette.obj"))
    args = parser.parse_args()

    params = EpicycleParams(
        circles=[
            Circle(1.0, 1),
            Circle(0.42, "-7/3", 0.3, (0.2, 0.0, 1.0)),
            Circle(0.15, 19, 1.1, (1.0, 0.0, 0.3), precession="1/5"),
        ]
    )

    start = time.perf_counter()
    t = adaptive_parameters(params, args.points)
    points = evaluate(params, t)
    frames = parallel_transport_frames(points)
    mesh = tube_mesh(points, frames, radius=args.radius, segments=args.segments)
    elapsed = time.perf_counter() - start

    args.out.parent.mkdir(parents=True, exist_ok=True)
    write_obj(args.out, mesh.vertices, mesh.faces)
    args.out.with_suffix(".json").write_text(
        json.dumps(params.to_dict(), indent=2), encoding="utf-8"
    )
    print(
        f"Periode {closing_period(params):.3f}, {len(points)} Punkte, "
        f"{len(mesh.faces)} Flächen, {elapsed:.2f} s -> {args.out}"
    )


if __name__ == "__main__":
    main()
