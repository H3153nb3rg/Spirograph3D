"""Vektorausgabe: die Kurve als Linie in SVG oder PDF.

Die Kurve wird so projiziert, wie die Kamera im Parameterformat sie sieht (gleiche
Blickrichtung, Rolle, orthografisch oder perspektivisch), und mit dem Rand aus
``camera.margin`` auf die Seite aus ``output`` gesetzt. Ergebnis ist eine reine Linie
ohne Licht und Schatten, z. B. für einen Plotter oder als scharfe Kontur.

Tiefe lässt sich auf zwei Arten andeuten:

* ``vector.depth_width``: nahe Linien dicker, ferne dünner.
* ``vector.order = depth`` mit ``vector.halo_mm``: Abschnitte von hinten nach vorn,
  jeder mit einem Rand in Hintergrundfarbe, so dass vordere Linien hintere verdecken.

Die Parameter werden in die Datei eingebettet (SVG: ``<metadata id="spiro3d">``,
PDF: Info-Eintrag ``/Spiro3D``); ``load_document`` liest sie wieder aus.
"""

from __future__ import annotations

import math
import zlib
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np

from ._printcore import printcore
from .params import ParameterError, SpiroDocument
from .pipeline import curve_strands, height_fraction

MM_TO_PT = 72.0 / 25.4
SVG_NS = "http://www.w3.org/2000/svg"
SENSOR_MM = 36.0  # wie die Blender-Kamera (Sensorbreite für die längere Bildseite)


# --------------------------------------------------------------------------- Projektion


def camera_axes(azimuth_deg: float, elevation_deg: float, roll_deg: float = 0.0):
    """Rechts-, Oben- und Blickrichtung der Kamera, wie im Blender-Add-on.

    Die Kamera steht in Richtung (Azimut, Elevation) vom Objekt aus und blickt zum
    Objekt; „oben“ zeigt so weit wie möglich nach +z.
    """
    az, el = math.radians(azimuth_deg), math.radians(elevation_deg)
    to_camera = np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)])
    forward = -to_camera
    right = np.cross(forward, [0.0, 0.0, 1.0])
    if np.linalg.norm(right) < 1e-9:  # senkrecht von oben oder unten
        right = np.array([-math.sin(az), math.cos(az), 0.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, forward)
    r = math.radians(roll_deg)
    right, up = math.cos(r) * right + math.sin(r) * up, -math.sin(r) * right + math.cos(r) * up
    return right, up, forward


@dataclass
class Projection:
    """Projizierte Kurve in mm auf der Seite (y nach unten) und Tiefe je Punkt."""

    xy: np.ndarray  # (n, 2) in mm, Ursprung oben links
    depth: np.ndarray  # (n,) Abstand entlang der Blickrichtung, klein = nah
    page_mm: tuple[float, float]


def project(doc: SpiroDocument, points: np.ndarray, pad: float = 0.0) -> Projection:
    """Projiziert 3D-Punkte auf die Seite aus ``doc.output``.

    ``pad`` vergrößert das Objekt beim Einpassen (z. B. um den Röhrenradius), damit der
    Ausschnitt dem gerenderten Bild entspricht.
    """
    c = doc.camera
    page_w, page_h = doc.output.size_mm
    usable = 1.0 - 2.0 * c.margin
    right, up, forward = camera_axes(c.azimuth_deg, c.elevation_deg, c.roll_deg)
    lo, hi = points.min(axis=0), points.max(axis=0)
    center = (lo + hi) / 2

    if c.type == "orthographic":
        rel = points - center
        x, y = rel @ right, rel @ up
        depth = rel @ forward
        x0, x1 = x.min() - pad, x.max() + pad
        y0, y1 = y.min() - pad, y.max() + pad
        w, h = max(x1 - x0, 1e-12), max(y1 - y0, 1e-12)
        scale = min(usable * page_w / w, usable * page_h / h)
        px = page_w / 2 + (x - (x0 + x1) / 2) * scale
        py = page_h / 2 - (y - (y0 + y1) / 2) * scale
    else:
        # Wie die Blender-Kamera: Abstand so, dass die Hüllkugel in die kurze Seite passt.
        radius = float(np.max(np.linalg.norm(points - center, axis=1))) + pad
        radius = max(radius, 1e-9)
        aspect_long = max(page_w, page_h) / min(page_w, page_h)
        half_long = math.atan(SENSOR_MM / 2 / c.focal_length_mm)
        half_short = math.atan(math.tan(half_long) / aspect_long)
        distance = (radius / usable) / math.sin(half_short)
        eye = center - forward * distance
        rel = points - eye
        depth = rel @ forward
        depth_safe = np.maximum(depth, 1e-9)
        # Normierte Bildkoordinate: 1 = Rand der längeren Bildseite.
        k = 1.0 / math.tan(half_long)
        nx = (rel @ right) / depth_safe * k
        ny = (rel @ up) / depth_safe * k
        half_page_long = max(page_w, page_h) / 2
        px = page_w / 2 + nx * half_page_long
        py = page_h / 2 - ny * half_page_long
    return Projection(np.stack([px, py], axis=1), depth, (page_w, page_h))


# --------------------------------------------------------------------------- Vereinfachen


def simplify(xy: np.ndarray, tolerance: float) -> np.ndarray:
    """Ramer-Douglas-Peucker: Indizes der Punkte, die bei ``tolerance`` nötig sind."""
    n = len(xy)
    if n <= 2 or tolerance <= 0:
        return np.arange(n)
    keep = np.zeros(n, dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        seg = xy[b] - xy[a]
        rel = xy[a + 1:b] - xy[a]
        length2 = float(seg @ seg)
        # Abstand zur Strecke (nicht zur Geraden), sonst gehen Schleifen verloren,
        # die über das Ende der Strecke hinaus zurücklaufen.
        u = np.clip(rel @ seg / length2, 0.0, 1.0) if length2 > 1e-24 else np.zeros(len(rel))
        diff = rel - u[:, None] * seg
        dist = np.hypot(diff[:, 0], diff[:, 1])
        i = int(np.argmax(dist))
        if dist[i] > tolerance:
            m = a + 1 + i
            keep[m] = True
            stack.append((a, m))
            stack.append((m, b))
    return np.flatnonzero(keep)


# --------------------------------------------------------------------------- Zeichnung


@dataclass
class Stroke:
    """Ein Linienzug mit einer Farbe und Breite (mm)."""

    xy: np.ndarray
    color: tuple[float, float, float]  # 0..1
    width: float
    halo: bool = False  # Rand in Hintergrundfarbe


@dataclass
class Drawing:
    page_mm: tuple[float, float]
    strokes: list[Stroke]
    background: tuple[float, float, float] | None


def _rgb(hex_color: str) -> tuple[float, float, float]:
    return tuple(int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))


def _hex(rgb) -> str:
    return "#" + "".join(f"{round(max(0.0, min(1.0, v)) * 255):02x}" for v in rgb)


def build_drawing(doc: SpiroDocument, points: int | None = None) -> Drawing:
    """Projiziert, teilt in Abschnitte, vergibt Farbe und Breite, vereinfacht.

    ``points`` überschreibt ``vector.points`` (in Modus E für alle Schichten zusammen).
    Die Kurve wird dicht abgetastet und danach auf die nötigen Punkte ausgedünnt; ein
    Netz wird nicht gebaut. Jede Schicht und jede senkrechte Linie ist ein eigener Zug.
    """
    v = doc.vector
    strands = curve_strands(doc, points or v.points)
    all_points = np.vstack([st.points for st in strands])
    # Röhrenradius als Rand, damit der Ausschnitt dem gerenderten Bild entspricht.
    proj = project(doc, all_points, pad=doc.body.radius)
    height = height_fraction(all_points)

    m = doc.material
    start = (0.0, 0.0, 0.0) if v.color_mode == "black" else _rgb(m.color)
    graded = v.color_mode == "material" and m.color_mode in ("gradient", "height")
    end = _rgb(m.color_end) if graded else start

    d_lo, d_hi = float(proj.depth.min()), float(proj.depth.max())
    d_span = d_hi - d_lo if d_hi > d_lo else 1.0
    total = len(all_points)

    strokes = []
    first = 0
    for st in strands:
        n0 = len(st.points)
        sl = slice(first, first + n0)
        first += n0
        xy, depth = proj.xy[sl], proj.depth[sl]
        # Farbwert wie in Blender: entlang der Kurve oder nach Höhe.
        tone = height[sl] if m.color_mode == "height" else st.t
        if st.closed:  # ersten Punkt hinten anhängen
            xy = np.vstack([xy, xy[:1]])
            depth = np.concatenate([depth, depth[:1]])
            tone = np.concatenate([tone, [1.0 if m.color_mode != "height" else tone[0]]])
        n = len(xy)
        pieces = max(1, min(round(v.pieces * n0 / total) or 1, n - 1))
        bounds = np.linspace(0, n - 1, pieces + 1).round().astype(int)
        for a, b in zip(bounds[:-1], bounds[1:]):
            if b <= a:
                continue
            seg = xy[a:b + 1]
            keep = simplify(seg, v.simplify_mm)
            mid = float(tone[(a + b) // 2])
            color = tuple(s0 + (e - s0) * mid for s0, e in zip(start, end))
            near = 1.0 - (float(depth[a:b + 1].mean()) - d_lo) / d_span  # 1 = vorn
            width = v.stroke_mm * (1.0 + v.depth_width * (near - 0.5))
            strokes.append((float(depth[a:b + 1].mean()), Stroke(seg[keep], color, width)))

    if v.order == "depth":
        strokes.sort(key=lambda item: -item[0])  # hinten zuerst
    ordered = [s for _, s in strokes]

    bg_color = _rgb(doc.background.color)
    if v.halo_mm > 0:
        with_halo = []
        for s in ordered:
            with_halo.append(Stroke(s.xy, bg_color, s.width + 2 * v.halo_mm, halo=True))
            with_halo.append(s)
        ordered = with_halo
    background = bg_color if (v.background and doc.background.mode == "color") else None
    return Drawing(proj.page_mm, ordered, background)


def _merge_runs(strokes: list[Stroke]) -> list[Stroke]:
    """Fasst aufeinanderfolgende Abschnitte gleicher Farbe und Breite zu einem Zug zusammen."""
    merged: list[Stroke] = []
    for s in strokes:
        last = merged[-1] if merged else None
        if (last is not None and not s.halo and not last.halo and last.color == s.color
                and abs(last.width - s.width) < 1e-12 and np.allclose(last.xy[-1], s.xy[0])):
            merged[-1] = Stroke(np.vstack([last.xy, s.xy[1:]]), s.color, s.width)
        else:
            merged.append(s)
    return merged


# --------------------------------------------------------------------------- SVG


def _fmt(value: float) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def svg_text(doc: SpiroDocument, drawing: Drawing, params_json: str) -> str:
    w, h = drawing.page_mm
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="{SVG_NS}" version="1.1" width="{_fmt(w)}mm" height="{_fmt(h)}mm" '
        f'viewBox="0 0 {_fmt(w)} {_fmt(h)}">',
        f"  <title>{escape(doc.title)}</title>",
        f'  <metadata id="spiro3d">{escape(params_json)}</metadata>',
    ]
    if drawing.background is not None:
        lines.append(f'  <rect width="{_fmt(w)}" height="{_fmt(h)}" '
                     f'fill="{_hex(drawing.background)}"/>')
    lines.append('  <g fill="none" stroke-linecap="round" stroke-linejoin="round">')
    for s in _merge_runs(drawing.strokes):
        d = "M" + " L".join(f"{_fmt(x)} {_fmt(y)}" for x, y in s.xy)
        # Freistell-Rand mit flachen Enden, sonst schneidet er die Nachbarabschnitte derselben Linie.
        cap = ' stroke-linecap="butt"' if s.halo else ""
        lines.append(f'    <path stroke="{_hex(s.color)}" stroke-width="{_fmt(s.width)}"{cap} d="{d}"/>')
    lines += ["  </g>", "</svg>", ""]
    return "\n".join(lines)


def read_svg_parameters(path: str | Path) -> str | None:
    return printcore.read_svg_text(path, "spiro3d")


# --------------------------------------------------------------------------- PDF


def _pdf_string(text: str) -> str:
    """Text als PDF-Hex-String (UTF-16 mit BOM, damit Umlaute erhalten bleiben)."""
    return "<FEFF" + text.encode("utf-16-be").hex().upper() + ">"


def pdf_bytes(doc: SpiroDocument, drawing: Drawing, params_json: str) -> bytes:
    w, h = drawing.page_mm
    k = MM_TO_PT

    def pt(x, y):
        return f"{x * k:.3f} {(h - y) * k:.3f}"

    ops = ["1 J 1 j"]  # runde Enden und Ecken
    if drawing.background is not None:
        r, g, b = drawing.background
        ops.append(f"{r:.4f} {g:.4f} {b:.4f} rg 0 0 {w * k:.3f} {h * k:.3f} re f")
    for s in _merge_runs(drawing.strokes):
        r, g, b = s.color
        path = [f"{pt(*s.xy[0])} m"] + [f"{pt(x, y)} l" for x, y in s.xy[1:]]
        cap = "0 J" if s.halo else "1 J"
        ops.append(f"{cap} {r:.4f} {g:.4f} {b:.4f} RG {s.width * k:.4f} w\n" + "\n".join(path)
                   + "\nS")
    content = zlib.compress("\n".join(ops).encode("ascii"), 9)

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w * k:.3f} {h * k:.3f}] "
        f"/Contents 4 0 R /Resources << >> >>".encode("ascii"),
        f"<< /Length {len(content)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
        + content + b"\nendstream",
        (f"<< /Title {_pdf_string(doc.title)} /Producer (spiro3d) "
         f"/Spiro3D <{params_json.encode('utf-8').hex().upper()}> >>").encode("ascii"),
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


def read_pdf_parameters(path: str | Path) -> str | None:
    return printcore.read_pdf_text(path, "Spiro3D")


# --------------------------------------------------------------------------- Schreiben


def write_vector(doc: SpiroDocument, path: str | Path, points: int | None = None,
                 drawing: Drawing | None = None) -> Path:
    """Schreibt SVG oder PDF (nach Dateiendung) mit eingebetteten Parametern."""
    from .storage import to_json  # storage importiert dieses Modul beim Laden

    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in (".svg", ".pdf"):
        raise ParameterError(f"{path.name}: Endung muss .svg oder .pdf sein")
    drawing = drawing or build_drawing(doc, points=points)
    params_json = to_json(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    if suffix == ".svg":
        path.write_text(svg_text(doc, drawing, params_json), encoding="utf-8")
    else:
        path.write_bytes(pdf_bytes(doc, drawing, params_json))
    return path
