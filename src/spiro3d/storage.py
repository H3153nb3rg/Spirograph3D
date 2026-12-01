"""Speichern und Laden von Parameterdateien, Dateinamen und PNG-Metadaten."""

from __future__ import annotations

import copy
import json
import re
import struct
import subprocess
import unicodedata
import zlib
from datetime import datetime
from pathlib import Path

from ._version import __version__
from .params import GeneratorInfo, ParameterError, SpiroDocument

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_KEYWORD = "spiro3d"


# --------------------------------------------------------------------------- Programmstand


def current_generator() -> GeneratorInfo:
    """Programmname, Version und (falls verfügbar) Git-Commit des Quellcodes."""
    package_dir = Path(__file__).resolve().parent
    commit = dirty = None
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=package_dir, capture_output=True, text=True,
            timeout=5, check=True,
        ).stdout.strip() or None
        status = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"], cwd=package_dir,
            capture_output=True, text=True, timeout=5, check=True,
        ).stdout
        dirty = bool(status.strip())
    except (OSError, subprocess.SubprocessError):
        pass  # kein Git vorhanden, z. B. als Blender-Add-on installiert
    return GeneratorInfo(name="spiro3d", version=__version__, git_commit=commit, git_dirty=dirty)


def stamp(doc: SpiroDocument, now: datetime | None = None) -> SpiroDocument:
    """Kopie mit aktuellem Zeitstempel und Programmstand, wie beim Export."""
    stamped = copy.deepcopy(doc)
    stamped.created = (now or datetime.now().astimezone()).isoformat(timespec="seconds")
    stamped.generator = current_generator()
    return stamped


# --------------------------------------------------------------------------- JSON


_NUMBER_LIST = re.compile(r"\[\s+((?:-?[\d.eE+-]+,\s+)*-?[\d.eE+-]+)\s+\]")


def to_json(doc: SpiroDocument) -> str:
    """Eingerücktes JSON; kurze Zahlenlisten wie Achsen stehen auf einer Zeile."""
    text = json.dumps(doc.to_dict(), indent=2, ensure_ascii=False)
    text = _NUMBER_LIST.sub(lambda m: "[" + ", ".join(re.split(r",\s+", m.group(1))) + "]", text)
    return text + "\n"


def from_json(text: str) -> SpiroDocument:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ParameterError(f"Kein gültiges JSON: {exc}") from exc
    return SpiroDocument.from_dict(data)


def save_document(doc: SpiroDocument, path: str | Path) -> Path:
    """Schreibt die Parameterdatei (UTF-8, eingerückt)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(to_json(doc), encoding="utf-8")
    return path


def load_document(path: str | Path) -> SpiroDocument:
    """Liest eine Parameterdatei (.json) oder die eingebetteten Parameter aus PNG, SVG, PDF."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in (".png", ".svg", ".pdf"):
        from .vector import read_pdf_parameters, read_svg_parameters

        reader = {".png": read_png_parameters, ".svg": read_svg_parameters,
                  ".pdf": read_pdf_parameters}[suffix]
        text = reader(path)
        if text is None:
            raise ParameterError(f"{path.name}: enthält keine spiro3d-Parameter")
        return from_json(text)
    return from_json(path.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- Dateinamen


def slugify(text: str) -> str:
    """'Rosette 07 – Glas' -> 'rosette-07-glas'."""
    text = unicodedata.normalize("NFKD", text)
    text = text.replace("ß", "ss")
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text or "ohne-titel"


def export_basename(doc: SpiroDocument) -> str:
    """Gemeinsamer Dateiname für Bild, Parameter und Vorschau: 2026-11-30_1432_rosette-07."""
    when = datetime.fromisoformat(doc.created) if doc.created else datetime.now().astimezone()
    return f"{when:%Y-%m-%d_%H%M}_{slugify(doc.title)}"


def export_paths(doc: SpiroDocument, directory: str | Path) -> dict[str, Path]:
    """Pfade aller Dateien eines Exports; Endung des Bildes nach ``output.file``."""
    directory = Path(directory)
    base = export_basename(doc)
    image_ext = ".tif" if doc.output.file == "tiff16" else ".png"
    return {
        "image": directory / f"{base}{image_ext}",
        "params": directory / f"{base}.json",
        "preview": directory / f"{base}_preview.jpg",
        "svg": directory / f"{base}.svg",
        "pdf": directory / f"{base}.pdf",
    }


# --------------------------------------------------------------------------- PNG-Metadaten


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


def embed_png_parameters(path: str | Path, doc: SpiroDocument) -> None:
    """Schreibt die Parameter als iTXt-Block ins PNG; ein vorhandener spiro3d-Block wird ersetzt."""
    path = Path(path)
    data = path.read_bytes()
    out = bytearray(PNG_SIGNATURE)
    for start, ctype, body, end in _chunks(data):
        if ctype == b"iTXt" and body.split(b"\x00", 1)[0] == PNG_KEYWORD.encode():
            continue
        if ctype == b"IEND":
            out += _itxt_chunk(PNG_KEYWORD, to_json(doc))
        out += data[start:end]
    path.write_bytes(bytes(out))


def read_png_parameters(path: str | Path) -> str | None:
    """JSON-Text der eingebetteten Parameter oder None."""
    for _, ctype, body, _ in _chunks(Path(path).read_bytes()):
        if ctype != b"iTXt":
            continue
        keyword, rest = body.split(b"\x00", 1)
        if keyword != PNG_KEYWORD.encode():
            continue
        compressed, _method = rest[0], rest[1]
        rest = rest[2:]
        _lang, rest = rest.split(b"\x00", 1)
        _translated, text = rest.split(b"\x00", 1)
        return (zlib.decompress(text) if compressed else text).decode("utf-8")
    return None
