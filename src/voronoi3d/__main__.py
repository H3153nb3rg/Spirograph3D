"""Kommandozeile.

    python -m voronoi3d new motiv.json              # Beispieldatei mit allen Standardwerten
    python -m voronoi3d check motiv.json            # Datei prüfen, Zusammenfassung zeigen
    python -m voronoi3d obj motiv.json [-o x.obj]   # Platten als OBJ (Einheit mm)
    python -m voronoi3d svg motiv.json [-o x.svg]   # Ebenen als SVG (Parameter eingebettet)
    python -m voronoi3d pdf motiv.json [-o x.pdf]   # Ebenen als PDF (Parameter eingebettet)
    python -m voronoi3d frames motiv.json [-o ordner] [--every 5] [--format pdf]
                                                    # Animation als Draufsicht je Bild (SVG/PDF),
                                                    # schnelle Vorschau ohne Blender
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .export import write_obj
from .params import ParameterError, VoronoiDocument
from .pipeline import build_geometry, shadow_offset_mm
from .storage import load_document, save_document, stamp
from .vector import write_vector


def example_document() -> VoronoiDocument:
    """Sieben Ebenen auf A2 hochkant: Grundplatte, darüber Löcher nach oben größer."""
    return VoronoiDocument(title="Ozean", seed=4711)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="voronoi3d", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p_new = sub.add_parser("new", help="Beispieldatei anlegen")
    p_new.add_argument("file", type=Path)
    p_check = sub.add_parser("check", help="Parameterdatei prüfen")
    p_check.add_argument("file", type=Path)
    p_check.add_argument("--cells", action="store_true",
                         help="auch Zellen und Löcher berechnen und zählen")
    for fmt, what in (("obj", "Platten als OBJ"), ("svg", "Ebenen als SVG"),
                      ("pdf", "Ebenen als PDF")):
        p = sub.add_parser(fmt, help=f"{what} schreiben")
        p.add_argument("file", type=Path)
        p.add_argument("-o", "--out", type=Path)
    p_frames = sub.add_parser("frames", help="Animation als SVG/PDF je Bild")
    p_frames.add_argument("file", type=Path)
    p_frames.add_argument("-o", "--out", type=Path)
    p_frames.add_argument("--every", type=int, default=1, help="nur jedes n-te Bild")
    p_frames.add_argument("--format", choices=("svg", "pdf"), default="svg")
    args = parser.parse_args(argv)

    try:
        if args.command == "new":
            save_document(stamp(example_document()), args.file)
            print(f"geschrieben: {args.file}")
            return 0

        doc = load_document(args.file)
        if args.command == "check":
            w, h = doc.output.pixels
            print(f"OK: {doc.title!r}, {len(doc.layers)} Ebenen, Schattenversatz je Ebene "
                  f"{shadow_offset_mm(doc):.1f} mm, Ausgabe {doc.output.paper} "
                  f"{doc.output.orientation} {w} x {h} px")
            if args.cells:
                geo = build_geometry(doc, meshes=False, base_dir=args.file.parent)
                for layer in geo.layers:
                    o = layer.outline
                    print(f"  {o.index + 1:2d} {o.params.name:<12} {len(o.cells):5d} Zellen, "
                          f"{sum(x is not None for x in o.holes):5d} Löcher")
            return 0

        if args.command in ("svg", "pdf"):
            out = args.out or args.file.with_suffix("." + args.command)
            for path in write_vector(stamp(doc), out, base_dir=args.file.parent):
                print(f"-> {path}")
            return 0

        if args.command == "frames":
            from .animate import Animator

            animator = Animator(doc, base_dir=args.file.parent)
            out = args.out or args.file.with_name(args.file.stem + "_bilder")
            frames = range(1, doc.animation.frames + 1, max(1, args.every))
            for frame in frames:
                geo = animator.geometry(frame, meshes=False)
                write_vector(doc, out / f"bild_{frame:04d}.{args.format}", geo)
            print(f"{len(frames)} Bilder -> {out}")
            return 0

        geo = build_geometry(doc, base_dir=args.file.parent)
        out = args.out or args.file.with_suffix(".obj")
        write_obj(out, geo.layers)
        n_faces = sum(len(layer.mesh.faces) for layer in geo.layers)
        print(f"{len(geo.layers)} Ebenen, {n_faces} Dreiecke -> {out}")
        return 0
    except (ParameterError, OSError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
