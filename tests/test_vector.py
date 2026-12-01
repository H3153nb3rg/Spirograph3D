import math
import xml.etree.ElementTree as ET
import zlib

import numpy as np
import pytest

from spiro3d import (
    Circle,
    EpicycleParams,
    ParameterError,
    SpiroDocument,
    build_drawing,
    camera_axes,
    load_document,
    project,
    simplify,
    to_json,
    write_vector,
)


def _doc(**vector):
    doc = SpiroDocument(
        title="Prüfung ü",
        geometry=EpicycleParams(circles=[Circle(1.0, 1), Circle(0.3, -4, axis=(0.3, 0, 1))]),
    )
    doc.output.paper = "A4"
    doc.vector.points = 4000
    for key, value in vector.items():
        setattr(doc.vector, key, value)
    return doc


def test_camera_axes_are_orthonormal_and_up_points_to_z():
    right, up, forward = camera_axes(30, 25)
    m = np.stack([right, up, forward])
    np.testing.assert_allclose(m @ m.T, np.eye(3), atol=1e-12)
    assert up[2] > 0 and abs(right[2]) < 1e-12
    # von oben: kein Absturz, Blick nach unten
    _, _, f = camera_axes(0, 90)
    np.testing.assert_allclose(f, [0, 0, -1], atol=1e-12)


def test_roll_rotates_image():
    r0, u0, _ = camera_axes(0, 0, 0)
    r1, u1, _ = camera_axes(0, 0, 90)
    np.testing.assert_allclose(r1, u0, atol=1e-12)
    np.testing.assert_allclose(u1, -r0, atol=1e-12)


@pytest.mark.parametrize("camera", ["orthographic", "perspective"])
def test_projection_fits_page_with_margin(camera):
    doc = _doc()
    doc.camera.type = camera
    pts = doc.geometry.evaluate(np.linspace(0, doc.geometry.period(), 3000, endpoint=False))
    proj = project(doc, pts)
    w, h = proj.page_mm
    m = doc.camera.margin
    x, y = proj.xy[:, 0], proj.xy[:, 1]
    assert x.min() >= m * w - 1e-6 and x.max() <= (1 - m) * w + 1e-6
    assert y.min() >= m * h - 1e-6 and y.max() <= (1 - m) * h + 1e-6
    if camera == "orthographic":
        # Ausgefüllt in mindestens einer Richtung, mittig.
        fill = max((x.max() - x.min()) / w, (y.max() - y.min()) / h)
        assert fill == pytest.approx(1 - 2 * m)
        assert (x.min() + x.max()) / 2 == pytest.approx(w / 2)


def test_top_view_of_flat_circle_is_round():
    doc = _doc()
    doc.geometry = EpicycleParams(circles=[Circle(1.0, 1)])
    doc.camera.elevation_deg = 90
    pts = doc.geometry.evaluate(np.linspace(0, 2 * math.pi, 500, endpoint=False))
    xy = project(doc, pts).xy
    r = np.linalg.norm(xy - xy.mean(axis=0), axis=1)
    assert r.std() / r.mean() < 1e-6


def test_simplify_keeps_shape_within_tolerance():
    t = np.linspace(0, 2 * math.pi, 5000)
    xy = np.stack([np.cos(t), np.sin(3 * t)], axis=1) * 50
    keep = simplify(xy, 0.05)
    assert keep[0] == 0 and keep[-1] == len(xy) - 1
    assert len(keep) < len(xy) / 5
    # jeder weggelassene Punkt liegt nahe am vereinfachten Linienzug
    poly = xy[keep]
    a, b = poly[:-1], poly[1:]
    for p in xy[::37]:
        ab = b - a
        u = np.clip(np.sum((p - a) * ab, axis=1) / np.sum(ab * ab, axis=1), 0, 1)
        assert np.min(np.linalg.norm(a + u[:, None] * ab - p, axis=1)) <= 0.05 + 1e-9


def test_simplify_keeps_hairpin_loop():
    # Linie hin und zurück: Abstand zur Geraden wäre 0, zur Strecke nicht.
    xy = np.array([[0, 0], [10, 0], [20, 0], [5, 0]], dtype=float)
    assert list(simplify(xy, 0.1)) == [0, 2, 3]


def test_drawing_colors_and_depth_width():
    doc = _doc(depth_width=1.0, pieces=50)
    doc.material.color_mode = "gradient"
    d = build_drawing(doc)
    assert len(d.strokes) == 50
    assert d.strokes[0].color == pytest.approx((0x1d / 255, 0x3b / 255, 0x5a / 255), abs=0.02)
    assert d.strokes[-1].color == pytest.approx((0xc8 / 255, 0x55 / 255, 0x3d / 255), abs=0.02)
    widths = [s.width for s in d.strokes]
    assert min(widths) < 0.3 < max(widths) <= 0.45 + 1e-9
    # Abschnitte schließen aneinander an, die Kurve ist geschlossen
    for s0, s1 in zip(d.strokes, d.strokes[1:]):
        np.testing.assert_allclose(s0.xy[-1], s1.xy[0])
    np.testing.assert_allclose(d.strokes[-1].xy[-1], d.strokes[0].xy[0])


def test_depth_order_and_halo():
    doc = _doc(order="depth", halo_mm=0.4, color_mode="black", pieces=20)
    d = build_drawing(doc)
    assert len(d.strokes) == 40
    halos, lines = d.strokes[0::2], d.strokes[1::2]
    assert all(h.halo and h.color == (1.0, 1.0, 1.0) for h in halos)
    assert all(not s.halo and s.color == (0.0, 0.0, 0.0) for s in lines)
    assert halos[0].width == pytest.approx(lines[0].width + 0.8)


def test_svg_roundtrip_and_structure(tmp_path):
    doc = _doc(background=True)
    path = write_vector(doc, tmp_path / "a.svg")
    root = ET.parse(path).getroot()
    assert root.get("width") == "210mm" and root.get("height") == "297mm"
    assert root.get("viewBox") == "0 0 210 297"
    ns = {"s": "http://www.w3.org/2000/svg"}
    assert root.find("s:rect", ns).get("fill") == "#ffffff"
    paths = root.findall(".//s:path", ns)
    assert len(paths) == 1  # eine Farbe, eine Breite: ein einziger Linienzug
    assert load_document(path).to_dict() == doc.to_dict()


def test_pdf_roundtrip_and_structure(tmp_path):
    doc = _doc(pieces=10, depth_width=0.5)
    path = write_vector(doc, tmp_path / "a.pdf")
    data = path.read_bytes()
    assert data.startswith(b"%PDF-1.4") and data.rstrip().endswith(b"%%EOF")
    assert b"/MediaBox [0 0 595.276 841.890]" in data
    # xref-Einträge zeigen auf die Objekte
    xref = int(data.rsplit(b"startxref", 1)[1].split()[0])
    entries = data[xref:].split(b"\n")[3:8]
    for i, line in enumerate(entries, start=1):
        off = int(line.split()[0])
        assert data[off:].startswith(f"{i} 0 obj".encode())
    stream = data.split(b"stream\n", 1)[1].split(b"\nendstream", 1)[0]
    content = zlib.decompress(stream).decode()
    assert content.count("\nS") == 10 and "1 J 1 j" in content
    assert load_document(path).to_dict() == doc.to_dict()


def test_vector_section_in_document():
    doc = _doc()
    data = doc.to_dict()
    assert set(data["vector"]) == {"points", "stroke_mm", "depth_width", "simplify_mm", "pieces",
                                   "color_mode", "order", "halo_mm", "background"}
    old = dict(data)
    del old["vector"]  # Dateien von vor der Vektorausgabe laden weiter
    assert SpiroDocument.from_dict(old).vector.stroke_mm == 0.3
    with pytest.raises(ParameterError, match="vector.order"):
        SpiroDocument.from_dict({**data, "vector": {"order": "zufall"}})
    with pytest.raises(ParameterError, match="vector: unbekannte"):
        SpiroDocument.from_dict({**data, "vector": {"farbe": 1}})


def test_wrong_suffix(tmp_path):
    with pytest.raises(ParameterError, match=".svg oder .pdf"):
        write_vector(_doc(), tmp_path / "a.png")


def test_title_with_markup_is_escaped(tmp_path):
    doc = _doc()
    doc.title = "A <b> & ]]> C"
    path = write_vector(doc, tmp_path / "a.svg")
    assert load_document(path).title == doc.title
    assert to_json(load_document(path)) == to_json(doc)
