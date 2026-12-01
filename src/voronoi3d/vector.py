"""Ebenen als SVG oder PDF, mit eingebetteten Parametern.

* ``style: fill``: jede Ebene als Fläche in ihrer Farbe (Blatt minus Löcher), von unten
  nach oben übereinander. Ergibt die Draufsicht ohne Schatten.
* ``style: cut``: nur die Konturen (Blattrand und Lochränder) als Linie, z. B. für
  Plotter oder Lasercutter.

Mit ``one_file_per_layer`` entsteht je Ebene eine eigene Datei (``…_ebene-01.svg``),
sonst eine Datei mit einer Gruppe je Ebene. Die Seite hat die Größe aus ``output``,
y zeigt wie im Druck nach unten.
"""

from __future__ import annotations

import zlib
from pathlib import Path
from xml.sax.saxutils import escape

from .params import ParameterError, VoronoiDocument
from .pipeline import Geometry, build_geometry
from .storage import PDF_INFO_KEY, SVG_METADATA_ID, slugify, to_json

SVG_NS = "http://www.w3.org/2000/svg"
INKSCAPE_NS = "http://www.inkscape.org/namespaces/inkscape"  # Gruppen als Ebenen
MM_TO_PT = 72.0 / 25.4


def _fmt(value: float) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _rgb(hex_color: str) -> tuple[float, float, float]:
    return tuple(int(hex_color[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def _rings(layer, sheet) -> list:
    """Blattrand und alle Lochränder einer Ebene (mm, y nach oben)."""
    return [sheet.polygon] + [h for h in layer.outline.holes if h is not None]


# --------------------------------------------------------------------------- SVG


def svg_text(doc: VoronoiDocument, geo: Geometry, layers: list, params_json: str) -> str:
    w, h = geo.sheet.width_mm, geo.sheet.height_mm
    v = doc.vector
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="{SVG_NS}" xmlns:inkscape="{INKSCAPE_NS}" version="1.1" '
        f'width="{_fmt(w)}mm" height="{_fmt(h)}mm" '
        f'viewBox="0 0 {_fmt(w)} {_fmt(h)}">',
        f"  <title>{escape(doc.title)}</title>",
        f'  <metadata id="{SVG_METADATA_ID}">{escape(params_json)}</metadata>',
    ]
    for layer in layers:
        p = layer.outline.params
        d = " ".join(
            "M" + " L".join(f"{_fmt(x)} {_fmt(h - y)}" for x, y in ring) + " Z"
            for ring in _rings(layer, geo.sheet)
        )
        if v.style == "fill":
            paint = f'fill="{p.color}" fill-rule="evenodd" stroke="none"'
        else:
            paint = f'fill="none" stroke="{p.color}" stroke-width="{_fmt(v.stroke_mm)}"'
        lines.append(f'  <g id="ebene-{layer.outline.index + 1:02d}" '
                     f'inkscape:label="{escape(p.name)}" inkscape:groupmode="layer">')
        lines.append(f'    <path {paint} d="{d}"/>')
        lines.append("  </g>")
    lines += ["</svg>", ""]
    return "\n".join(lines)


# --------------------------------------------------------------------------- PDF


def _pdf_string(text: str) -> str:
    return "<FEFF" + text.encode("utf-16-be").hex().upper() + ">"


def pdf_bytes(doc: VoronoiDocument, geo: Geometry, layers: list, params_json: str) -> bytes:
    w, h = geo.sheet.width_mm, geo.sheet.height_mm
    k = MM_TO_PT
    v = doc.vector
    ops = ["1 j"]
    for layer in layers:
        r, g, b = _rgb(layer.outline.params.color)
        path = []
        for ring in _rings(layer, geo.sheet):
            path.append(f"{ring[0][0] * k:.3f} {ring[0][1] * k:.3f} m")
            path += [f"{x * k:.3f} {y * k:.3f} l" for x, y in ring[1:]]
            path.append("h")
        if v.style == "fill":
            ops.append(f"{r:.4f} {g:.4f} {b:.4f} rg\n" + "\n".join(path) + "\nf*")
        else:
            ops.append(f"{r:.4f} {g:.4f} {b:.4f} RG {v.stroke_mm * k:.4f} w\n"
                       + "\n".join(path) + "\nS")
    content = zlib.compress("\n".join(ops).encode("ascii"), 9)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w * k:.3f} {h * k:.3f}] "
        f"/Contents 4 0 R /Resources << >> >>".encode("ascii"),
        f"<< /Length {len(content)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
        + content + b"\nendstream",
        (f"<< /Title {_pdf_string(doc.title)} /Producer (voronoi3d) "
         f"/{PDF_INFO_KEY} <{params_json.encode('utf-8').hex().upper()}> >>").encode("ascii"),
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii")
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode("ascii")
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info {len(objects)} 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode("ascii")
    return bytes(out)


# --------------------------------------------------------------------------- Schreiben


def write_vector(doc: VoronoiDocument, path: str | Path, geo: Geometry | None = None,
                 base_dir: str | Path | None = None) -> list[Path]:
    """Schreibt SVG oder PDF (nach Endung); bei ``one_file_per_layer`` eine Datei je Ebene.

    ``base_dir``: Ordner für relative Pfade (Dichtebild), wenn ``geo`` fehlt.
    """
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in (".svg", ".pdf"):
        raise ParameterError(f"{path.name}: Endung muss .svg oder .pdf sein")
    geo = geo or build_geometry(doc, meshes=False, base_dir=base_dir)
    params_json = to_json(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    if doc.vector.one_file_per_layer:
        jobs = [(path.with_name(f"{path.stem}_ebene-{layer.outline.index + 1:02d}"
                                f"-{slugify(layer.outline.params.name)}{path.suffix}"), [layer])
                for layer in geo.layers]
    else:
        jobs = [(path, geo.layers)]
    written = []
    for target, layers in jobs:
        if suffix == ".svg":
            target.write_text(svg_text(doc, geo, layers, params_json), encoding="utf-8")
        else:
            target.write_bytes(pdf_bytes(doc, geo, layers, params_json))
        written.append(target)
    return written
