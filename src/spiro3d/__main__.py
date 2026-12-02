"""Kommandozeile.

    python -m spiro3d check motiv.json            # Datei prüfen, Zusammenfassung zeigen
    python -m spiro3d obj motiv.json [-o x.obj]   # Netz als OBJ schreiben
    python -m spiro3d svg motiv.json [-o x.svg]   # Linie als SVG (Parameter eingebettet)
    python -m spiro3d pdf motiv.json [-o x.pdf]   # Linie als PDF (Parameter eingebettet)
    python -m spiro3d new motiv.json              # Beispieldatei mit allen Standardwerten anlegen
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .epicycles import Circle, EpicycleParams
from .export import write_obj
from .params import ParameterError, SpiroDocument
from .pipeline import build_geometry
from .sheet import SurfaceParams
from .stacked import LayeredParams
from .storage import load_document, save_document, stamp
from .vector import build_drawing, write_vector


def example_document() -> SpiroDocument:
    return SpiroDocument(
        title="Rosette",
        seed=0,
        geometry=EpicycleParams(
            circles=[
                Circle(1.0, 1),
                Circle(0.42, "-7/3", 0.3, (0.2, 0.0, 1.0)),
                Circle(0.15, 19, 1.1, (1.0, 0.0, 0.3), precession="1/5"),
            ]
        ),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="spiro3d", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p_check = sub.add_parser("check", help="Parameterdatei prüfen")
    p_check.add_argument("file", type=Path)
    p_obj = sub.add_parser("obj", help="Netz als OBJ schreiben")
    p_obj.add_argument("file", type=Path)
    p_obj.add_argument("-o", "--out", type=Path)
    p_obj.add_argument("--points", type=int, help="überschreibt sampling.points")
    for fmt in ("svg", "pdf"):
        p_vec = sub.add_parser(fmt, help=f"Linie als {fmt.upper()} schreiben")
        p_vec.add_argument("file", type=Path)
        p_vec.add_argument("-o", "--out", type=Path)
        p_vec.add_argument("--points", type=int, help="überschreibt sampling.points")
    p_new = sub.add_parser("new", help="Beispieldatei anlegen")
    p_new.add_argument("file", type=Path)
    args = parser.parse_args(argv)

    try:
        if args.command == "new":
            save_document(stamp(example_document()), args.file)
            print(f"geschrieben: {args.file}")
            return 0

        doc = load_document(args.file)
        if args.command == "check":
            w, h = doc.output.pixels
            g = doc.geometry
            if isinstance(g, EpicycleParams):
                what = f"Modus D, {len(g.circles)} Kreise"
            elif isinstance(g, SurfaceParams):
                what = (f"Modus F, Fläche aus {g.rows} Kurven ({g.display}), "
                        f"{len(g.base.circles)} Kreise, {len(g.ramps)} Verläufe")
            elif isinstance(g, LayeredParams):
                what = (f"Modus E, {g.layers} Schichten aus {len(g.base.circles)} Kreisen, "
                        f"{len(g.ramps)} Verläufe, {g.verticals} senkrechte Linien")
            else:
                what = (f"Modus G, {g.turns} Radumdrehungen pro Umlauf, {g.loops()} Umläufe, "
                        f"Radradius {g.wheel_radius():.4f}")
            print(f"OK: {doc.title!r}, {what}, Periode {g.period():.4f}, "
                  f"Ausgabe {doc.output.paper} {doc.output.orientation} {w} x {h} px")
            return 0

        if args.command in ("svg", "pdf"):
            out = args.out or args.file.with_suffix("." + args.command)
            drawing = build_drawing(doc, points=args.points)
            write_vector(stamp(doc), out, drawing=drawing)
            n = sum(len(s.xy) for s in drawing.strokes if not s.halo)
            w, h = drawing.page_mm
            print(f"{n} Linienpunkte, Seite {w:g} x {h:g} mm -> {out}")
            return 0

        geo = build_geometry(doc, points=args.points)
        out = args.out or args.file.with_suffix(".obj")
        write_obj(out, geo.mesh.vertices, geo.mesh.faces)
        print(f"{len(geo.points)} Punkte, {len(geo.mesh.faces)} Flächen -> {out}")
        return 0
    except (ParameterError, OSError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
