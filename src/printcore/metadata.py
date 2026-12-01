"""Parameter in Bilddateien einbetten und wieder auslesen.

Jedes Bild trägt die JSON-Parameter, mit denen es entstanden ist:

* PNG: ``iTXt``-Block mit dem Namen des Generators als Schlüsselwort (z. B. ``spiro3d``)
* TIFF: Tag ImageDescription (270) mit dem JSON; dazu werden X-/Y-Auflösung (282, 283)
  auf die dpi aus ``output`` gesetzt, damit Druckprogramme die richtige Größe anzeigen
* SVG: ``<metadata id="<name>">``, PDF: Info-Eintrag ``/<Name>`` (Hex-String)

Alles ohne Zusatzpakete, damit es auch im Python von Blender läuft.
"""

from __future__ import annotations

import json
import re
import struct
import zlib
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree

from .params import ParameterError

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SVG_NS = "http://www.w3.org/2000/svg"


# --------------------------------------------------------------------------- PNG


def _chunks(data: bytes):
    if not data.startswith(PNG_SIGNATURE):
        raise ParameterError("Keine PNG-Datei")
    pos = len(PNG_SIGNATURE)
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        ctype = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        yield pos, ctype, body, pos + 12 + length
        pos += 12 + length


def _itxt_chunk(keyword: str, text: str) -> bytes:
    # iTXt: Schlüsselwort, Null, nicht komprimiert, Methode 0, leere Sprache, leere Übersetzung, UTF-8-Text
    body = keyword.encode("latin-1") + b"\x00\x00\x00" + b"\x00" + b"\x00" + text.encode("utf-8")
    crc = zlib.crc32(b"iTXt" + body) & 0xFFFFFFFF
    return struct.pack(">I", len(body)) + b"iTXt" + body + struct.pack(">I", crc)


def embed_png_text(path: str | Path, keyword: str, text: str) -> None:
    """Schreibt ``text`` als iTXt-Block ins PNG; ein vorhandener Block gleichen Namens wird ersetzt."""
    path = Path(path)
    data = path.read_bytes()
    out = bytearray(PNG_SIGNATURE)
    for start, ctype, body, end in _chunks(data):
        if ctype == b"iTXt" and body.split(b"\x00", 1)[0] == keyword.encode():
            continue
        if ctype == b"IEND":
            out += _itxt_chunk(keyword, text)
        out += data[start:end]
    path.write_bytes(bytes(out))


def read_png_text(path: str | Path, keyword: str) -> str | None:
    """Text des iTXt-Blocks ``keyword`` oder None."""
    for _, ctype, body, _ in _chunks(Path(path).read_bytes()):
        if ctype != b"iTXt":
            continue
        kw, rest = body.split(b"\x00", 1)
        if kw != keyword.encode():
            continue
        compressed, _method = rest[0], rest[1]
        rest = rest[2:]
        _lang, rest = rest.split(b"\x00", 1)
        _translated, text = rest.split(b"\x00", 1)
        return (zlib.decompress(text) if compressed else text).decode("utf-8")
    return None


# --------------------------------------------------------------------------- TIFF

TAG_IMAGE_DESCRIPTION = 270
TAG_X_RESOLUTION = 282
TAG_Y_RESOLUTION = 283
TAG_RESOLUTION_UNIT = 296
_TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}


def _tiff_header(f) -> tuple[str, int]:
    head = f.read(8)
    if head[:2] == b"II":
        bo = "<"
    elif head[:2] == b"MM":
        bo = ">"
    else:
        raise ParameterError("Keine TIFF-Datei")
    magic, ifd = struct.unpack(bo + "HI", head[2:8])
    if magic != 42:
        raise ParameterError("Nur klassisches TIFF wird unterstützt (kein BigTIFF)")
    return bo, ifd


def _tiff_entries(f, bo: str, ifd: int) -> tuple[list[bytes], int]:
    """Rohe 12-Byte-Einträge des IFD und der Zeiger auf das nächste IFD."""
    f.seek(ifd)
    (count,) = struct.unpack(bo + "H", f.read(2))
    raw = f.read(12 * count)
    entries = [raw[i:i + 12] for i in range(0, len(raw), 12)]
    (next_ifd,) = struct.unpack(bo + "I", f.read(4))
    return entries, next_ifd


def _entry_value(f, bo: str, entry: bytes) -> bytes:
    _tag, typ, count = struct.unpack(bo + "HHI", entry[:8])
    size = _TYPE_SIZES.get(typ, 1) * count
    if size <= 4:
        return entry[8:8 + size]
    (offset,) = struct.unpack(bo + "I", entry[8:12])
    f.seek(offset)
    return f.read(size)


def embed_tiff_text(path: str | Path, text: str, dpi: float | None = None) -> None:
    """Schreibt ``text`` in ImageDescription des ersten Bildes und setzt optional die dpi.

    Die Bilddaten bleiben unberührt: Ein neues IFD mit allen bisherigen Einträgen wird
    ans Dateiende gehängt und der Kopf darauf umgelenkt. TIFF erlaubt in diesem Tag nur
    ASCII; JSON mit Umlauten muss daher vorher als ``\\u``-Escape geschrieben sein.
    """
    data = text.encode("ascii") + b"\x00"
    with open(path, "r+b") as f:
        bo, ifd = _tiff_header(f)
        entries, next_ifd = _tiff_entries(f, bo, ifd)
        replaced = {TAG_IMAGE_DESCRIPTION}
        if dpi is not None:
            replaced |= {TAG_X_RESOLUTION, TAG_Y_RESOLUTION, TAG_RESOLUTION_UNIT}
        keep = [e for e in entries if struct.unpack(bo + "H", e[:2])[0] not in replaced]

        f.seek(0, 2)
        end = f.tell()
        if end % 2:  # Offsets müssen auf Wortgrenzen liegen
            f.write(b"\x00")
            end += 1
        new = []
        if len(data) <= 4:  # kurze Werte stehen direkt im Eintrag
            new.append(struct.pack(bo + "HHI", TAG_IMAGE_DESCRIPTION, 2, len(data))
                       + data.ljust(4, b"\x00"))
        else:
            desc_offset = end
            f.write(data)
            end += len(data)
            if end % 2:
                f.write(b"\x00")
                end += 1
            new.append(struct.pack(bo + "HHII", TAG_IMAGE_DESCRIPTION, 2, len(data), desc_offset))
        if dpi is not None:
            res_offset = end
            ratio = Fraction(dpi).limit_denominator(1000)
            f.write(struct.pack(bo + "II", ratio.numerator, ratio.denominator))
            end += 8
            new.append(struct.pack(bo + "HHII", TAG_X_RESOLUTION, 5, 1, res_offset))
            new.append(struct.pack(bo + "HHII", TAG_Y_RESOLUTION, 5, 1, res_offset))
            new.append(struct.pack(bo + "HHIHH", TAG_RESOLUTION_UNIT, 3, 1, 2, 0))  # 2 = Zoll

        all_entries = sorted(keep + new, key=lambda e: struct.unpack(bo + "H", e[:2])[0])
        new_ifd = end
        f.write(struct.pack(bo + "H", len(all_entries)))
        f.write(b"".join(all_entries))
        f.write(struct.pack(bo + "I", next_ifd))
        f.seek(4)
        f.write(struct.pack(bo + "I", new_ifd))


def read_tiff_text(path: str | Path) -> str | None:
    """ImageDescription des ersten Bildes oder None."""
    with open(path, "rb") as f:
        bo, ifd = _tiff_header(f)
        entries, _ = _tiff_entries(f, bo, ifd)
        for e in entries:
            if struct.unpack(bo + "H", e[:2])[0] == TAG_IMAGE_DESCRIPTION:
                return _entry_value(f, bo, e).rstrip(b"\x00").decode("ascii", "replace")
    return None


def read_tiff_dpi(path: str | Path) -> tuple[float, float] | None:
    """(x, y) in dpi oder None, wenn die Datei keine Auflösung in Zoll angibt."""
    with open(path, "rb") as f:
        bo, ifd = _tiff_header(f)
        entries, _ = _tiff_entries(f, bo, ifd)
        values = {}
        for e in entries:
            tag = struct.unpack(bo + "H", e[:2])[0]
            if tag in (TAG_X_RESOLUTION, TAG_Y_RESOLUTION, TAG_RESOLUTION_UNIT):
                values[tag] = _entry_value(f, bo, e)
    unit = struct.unpack(bo + "H", values[TAG_RESOLUTION_UNIT][:2])[0] \
        if TAG_RESOLUTION_UNIT in values else 2
    if unit != 2 or TAG_X_RESOLUTION not in values or TAG_Y_RESOLUTION not in values:
        return None
    x = struct.unpack(bo + "II", values[TAG_X_RESOLUTION])
    y = struct.unpack(bo + "II", values[TAG_Y_RESOLUTION])
    return x[0] / x[1], y[0] / y[1]


def ascii_json(text: str) -> str:
    """Dasselbe JSON, Nicht-ASCII-Zeichen als ``\\u``-Escape (für TIFF)."""
    return json.dumps(json.loads(text), indent=2, ensure_ascii=True) + "\n"


# --------------------------------------------------------------------------- SVG, PDF


def read_svg_text(path: str | Path, metadata_id: str) -> str | None:
    """Inhalt von ``<metadata id="…">`` oder None."""
    root = ElementTree.parse(path).getroot()
    for elem in root.iter(f"{{{SVG_NS}}}metadata"):
        if elem.get("id") == metadata_id:
            return elem.text or ""
    return None


def read_pdf_text(path: str | Path, info_key: str) -> str | None:
    """Hex-String des Info-Eintrags ``/<info_key>`` als UTF-8-Text oder None."""
    pattern = re.compile(rb"/" + re.escape(info_key.encode("ascii")) + rb"\s*<([0-9A-Fa-f\s]*)>")
    match = pattern.search(Path(path).read_bytes())
    if not match:
        return None
    return bytes.fromhex(match.group(1).decode("ascii")).decode("utf-8")
