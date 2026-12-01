"""Rendert eine Parameterdatei mit Blender ohne Oberfläche, z. B. auf dem Zweitrechner.

Für Spiro3D- und Voronoi3D-Dateien; welcher Generator gilt, steht in der Datei
(``generator.name``).

    blender -b -P scripts/render.py -- motiv.json --out export
    blender -b -P scripts/render.py -- motiv.json --out probe --percent 25 --samples 64
    blender -b -P scripts/render.py -- motiv.json --out video --video          # Animation (Spiro3D)
    blender -b -P scripts/render.py -- motiv.json --out probe --video --percent 25 --samples 16 --frames 48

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


GENERATORS = {"spiro3d": "spiro3d_blender", "voronoi3d": "voronoi3d_blender"}


def _import_addon(generator: str):
    """Add-on aus dem Repository, sonst die in Blender installierte Erweiterung."""
    import importlib

    for path in (ROOT / "src", ROOT / "blender"):
        if path.is_dir() and str(path) not in sys.path:
            sys.path.insert(0, str(path))
    package = GENERATORS[generator]
    try:
        importlib.import_module(package)
        scene = importlib.import_module(f"{package}.scene")
        core = getattr(importlib.import_module(f"{package}.core"), generator)
    except ImportError:
        base = f"bl_ext.user_default.{generator}"
        scene = importlib.import_module(f"{base}.scene")
        core = getattr(importlib.import_module(f"{base}.core"), generator)
    return scene, core


def _load(path: Path):
    """Dokument und Generatorname; probiert die Generatoren der Reihe nach."""
    errors = []
    for generator in GENERATORS:
        scene, core = _import_addon(generator)
        try:
            return generator, scene, core.load_document(path)
        except core.ParameterError as exc:
            errors.append(f"{generator}: {exc}")
    raise SystemExit("Keine passende Parameterdatei:\n  " + "\n  ".join(errors))


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="render.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("params", type=Path, help="Parameterdatei (.json oder PNG mit Parametern)")
    parser.add_argument("--out", type=Path, default=Path("export"), help="Zielordner")
    parser.add_argument("--percent", type=int, default=100, help="Auflösung in Prozent (Probe)")
    parser.add_argument("--samples", type=int, help="Render-Samples überschreiben (Probe)")
    parser.add_argument("--points", type=int, help="Kurvenpunkte überschreiben (Probe, nur Spiro3D)")
    parser.add_argument("--cpu", action="store_true", help="Grafikkarte nicht benutzen")
    parser.add_argument("--video", action="store_true",
                        help="Video nach Abschnitt animation statt Druckbild (nur Spiro3D)")
    parser.add_argument("--frames", type=int, help="nur die ersten N Bilder des Videos (Probe)")
    args = parser.parse_args(argv)

    import bpy

    generator, scene, doc = _load(args.params)
    # Leere Szene: Startdatei-Objekte (Würfel, Lampe, Kamera) würden sonst mitgerendert.
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    # Relative Pfade in der Datei (Dichtebild) gelten vom Ordner der Parameterdatei aus.
    options = ({"points": args.points} if generator == "spiro3d"
               else {"base_dir": args.params.resolve().parent})
    if args.video:
        if generator != "spiro3d":
            raise SystemExit("--video gibt es bisher nur für Spiro3D")
        paths = scene.export_video(doc, args.out, bpy.context.scene, percentage=args.percent,
                                   samples=args.samples, use_gpu=not args.cpu,
                                   frame_end=args.frames, **options)
    else:
        paths = scene.export_document(doc, args.out, bpy.context.scene,
                                      percentage=args.percent, samples=args.samples,
                                      use_gpu=not args.cpu, **options)
    for kind, path in paths.items():
        print(f"{kind}: {path}")
    return 0


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    sys.exit(main(argv))
