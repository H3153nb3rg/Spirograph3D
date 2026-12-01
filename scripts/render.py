"""Rendert eine Parameterdatei mit Blender ohne Oberfläche, z. B. auf dem Zweitrechner.

    blender -b -P scripts/render.py -- motiv.json --out export
    blender -b -P scripts/render.py -- motiv.json --out probe --percent 25 --samples 64

Unter Windows heißt Blender meist
"C:\\Program Files\\Blender Foundation\\Blender 4.2\\blender.exe".

Schreibt wie der Export-Button: Bild in Druckgröße, Parameterdatei (mit neuem
Zeitstempel) und JPEG-Vorschau. Cycles nutzt die Grafikkarte, falls vorhanden.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _import_addon():
    """Add-on aus dem Repository, sonst die in Blender installierte Erweiterung."""
    for path in (ROOT / "src", ROOT / "blender"):
        if path.is_dir() and str(path) not in sys.path:
            sys.path.insert(0, str(path))
    try:
        import spiro3d_blender  # noqa: F401
        from spiro3d_blender import scene
        from spiro3d_blender.core import spiro3d
    except ImportError:
        import importlib

        scene = importlib.import_module("bl_ext.user_default.spiro3d.scene")
        spiro3d = importlib.import_module("bl_ext.user_default.spiro3d.core").spiro3d
    return scene, spiro3d


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="render.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("params", type=Path, help="Parameterdatei (.json oder PNG mit Parametern)")
    parser.add_argument("--out", type=Path, default=Path("export"), help="Zielordner")
    parser.add_argument("--percent", type=int, default=100, help="Auflösung in Prozent (Probe)")
    parser.add_argument("--samples", type=int, help="Render-Samples überschreiben (Probe)")
    parser.add_argument("--points", type=int, help="Kurvenpunkte überschreiben (Probe)")
    parser.add_argument("--cpu", action="store_true", help="Grafikkarte nicht benutzen")
    args = parser.parse_args(argv)

    import bpy

    scene, spiro3d = _import_addon()
    doc = spiro3d.load_document(args.params)
    # Leere Szene: Startdatei-Objekte (Würfel, Lampe, Kamera) würden sonst mitgerendert.
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    paths = scene.export_document(doc, args.out, bpy.context.scene, percentage=args.percent,
                                  samples=args.samples, points=args.points,
                                  use_gpu=not args.cpu)
    for kind, path in paths.items():
        print(f"{kind}: {path}")
    return 0


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    sys.exit(main(argv))
