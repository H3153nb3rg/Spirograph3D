"""Tests des gemeinsamen Kerns printcore (ohne Blender)."""

import struct

import pytest

import printcore
import spiro3d
from spiro3d.__main__ import example_document


def _tiny_tiff(path, byteorder: str, description: bytes | None = None) -> bytes:
    """1 x 1 Pixel, 8 bit grau, unkomprimiert; gibt die Bilddaten zurück."""
    bo = "<" if byteorder == "II" else ">"
    pixel = b"\x7f"
    entries = [
        (256, 3, 1, 1),  # ImageWidth
        (257, 3, 1, 1),  # ImageLength
        (258, 3, 1, 8),  # BitsPerSample
        (259, 3, 1, 1),  # Compression: keine
        (262, 3, 1, 1),  # Photometric: schwarz = 0
        (273, 4, 1, 8),  # StripOffsets: direkt nach dem Kopf
        (277, 3, 1, 1),  # SamplesPerPixel
        (278, 3, 1, 1),  # RowsPerStrip
        (279, 4, 1, 1),  # StripByteCounts
    ]
    extra = b""
    ifd_offset = 10  # Kopf (8) + Pixel (1) + Füllbyte (1)
    if description is not None:
        desc = description + b"\x00"
        desc_offset = ifd_offset + 2 + 12 * (len(entries) + 1) + 4
        entries.append((270, 2, len(desc), desc_offset))
        extra = desc
    entries.sort()

    def entry(tag, typ, count, value):
        if typ == 3 and count == 1:
            return struct.pack(bo + "HHIHH", tag, typ, count, value, 0)
        return struct.pack(bo + "HHII", tag, typ, count, value)

    data = byteorder.encode() + struct.pack(bo + "HI", 42, ifd_offset) + pixel + b"\x00"
    data += struct.pack(bo + "H", len(entries)) + b"".join(entry(*e) for e in entries)
    data += struct.pack(bo + "I", 0) + extra
    path.write_bytes(data)
    return pixel


@pytest.mark.parametrize("byteorder", ["II", "MM"])
def test_tiff_text_and_dpi_roundtrip(tmp_path, byteorder):
    path = tmp_path / "bild.tif"
    pixel = _tiny_tiff(path, byteorder, description=b"alter Text")
    assert printcore.read_tiff_text(path) == "alter Text"

    printcore.embed_tiff_text(path, '{"a": 1}', dpi=300)
    printcore.embed_tiff_text(path, '{"a": 2}', dpi=360)  # zweites Mal ersetzt
    assert printcore.read_tiff_text(path) == '{"a": 2}'
    assert printcore.read_tiff_dpi(path) == (360, 360)
    assert path.read_bytes()[8:9] == pixel  # Bilddaten unberührt

    printcore.embed_tiff_text(path, '{"a": 3}', dpi=30.5)
    assert printcore.read_tiff_dpi(path) == (30.5, 30.5)


def test_tiff_text_without_dpi_keeps_resolution(tmp_path):
    path = tmp_path / "bild.tif"
    _tiny_tiff(path, "II")
    assert printcore.read_tiff_dpi(path) is None
    printcore.embed_tiff_text(path, "x", dpi=300)
    printcore.embed_tiff_text(path, "y")
    assert printcore.read_tiff_text(path) == "y"
    assert printcore.read_tiff_dpi(path) == (300, 300)


def test_tiff_text_must_be_ascii(tmp_path):
    path = tmp_path / "bild.tif"
    _tiny_tiff(path, "II")
    with pytest.raises(UnicodeEncodeError):
        printcore.embed_tiff_text(path, "Größe")


def test_not_a_tiff(tmp_path):
    path = tmp_path / "bild.tif"
    path.write_bytes(b"\x89PNG\r\n\x1a\n")
    with pytest.raises(printcore.ParameterError):
        printcore.read_tiff_text(path)


def test_spiro_document_roundtrip_through_tiff(tmp_path):
    doc = example_document()
    doc.title = "Rosette – Größe A2"  # Umlaute und Gedankenstrich überstehen ASCII-JSON
    path = tmp_path / "bild.tif"
    _tiny_tiff(path, "II")
    spiro3d.embed_tiff_parameters(path, doc)
    restored = spiro3d.load_document(path)
    assert restored.to_dict() == doc.to_dict()
    assert printcore.read_tiff_dpi(path) == (doc.output.dpi, doc.output.dpi)


def test_foreign_tiff_description_is_not_taken_as_parameters(tmp_path):
    path = tmp_path / "fremd.tif"
    _tiny_tiff(path, "II", description=b"Scanned by Foo")
    assert spiro3d.read_tiff_parameters(path) is None
    with pytest.raises(spiro3d.ParameterError):
        spiro3d.load_document(path)


def test_generator_default_name():
    assert printcore.GeneratorInfo.from_dict(None).name == ""
    assert printcore.GeneratorInfo.from_dict({}, default_name="spiro3d").name == "spiro3d"
    assert spiro3d.SpiroDocument.from_dict(
        {"schema_version": 1, "geometry": {"mode": "epicycles",
                                          "circles": [{"radius": 1, "freq": 1}]}}
    ).generator.name == "spiro3d"


def test_shared_sections_are_the_same_classes():
    # spiro3d nutzt die gemeinsamen Abschnitte, keine Kopien.
    assert spiro3d.OutputParams is printcore.OutputParams
    assert spiro3d.LightingParams is printcore.LightingParams
    assert spiro3d.ParameterError is printcore.ParameterError
