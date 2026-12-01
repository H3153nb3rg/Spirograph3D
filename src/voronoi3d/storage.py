"""Speichern und Laden der Parameterdateien, Parameter in Bilddateien.

Die Logik liegt im gemeinsamen Kern ``printcore``; hier steht, was für voronoi3d gilt
(Programmname, Dokumentklasse, Schlüssel ``voronoi3d`` in PNG und SVG, ``/Voronoi3D`` in PDF).
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from ._printcore import printcore
from ._version import __version__
from .params import GENERATOR_NAME, GeneratorInfo, ParameterError, VoronoiDocument

PNG_KEYWORD = GENERATOR_NAME
SVG_METADATA_ID = GENERATOR_NAME
PDF_INFO_KEY = "Voronoi3D"

slugify = printcore.slugify
export_basename = printcore.export_basename
export_paths = printcore.export_paths
to_json = printcore.to_json
save_document = printcore.save_document


def current_generator() -> GeneratorInfo:
    """Programmname, Version und (falls verfügbar) Git-Commit des Quellcodes."""
    return printcore.current_generator(GENERATOR_NAME, __version__,
                                       Path(__file__).resolve().parent)


def stamp(doc: VoronoiDocument, now: datetime | None = None) -> VoronoiDocument:
    """Kopie mit aktuellem Zeitstempel und Programmstand, wie beim Export."""
    return printcore.stamp(doc, current_generator(), now)


def from_json(text: str) -> VoronoiDocument:
    return printcore.parse_json(text, VoronoiDocument.from_dict)


def load_document(path: str | Path) -> VoronoiDocument:
    """Liest eine Parameterdatei (.json) oder die eingebetteten Parameter aus PNG, TIFF, SVG, PDF."""
    path = Path(path)
    suffix = path.suffix.lower()
    readers = {
        ".png": read_png_parameters,
        ".tif": read_tiff_parameters,
        ".tiff": read_tiff_parameters,
        ".svg": lambda p: printcore.read_svg_text(p, SVG_METADATA_ID),
        ".pdf": lambda p: printcore.read_pdf_text(p, PDF_INFO_KEY),
    }
    if suffix in readers:
        text = readers[suffix](path)
        if text is None:
            raise ParameterError(f"{path.name}: enthält keine voronoi3d-Parameter")
        return from_json(text)
    return from_json(path.read_text(encoding="utf-8"))


def embed_png_parameters(path: str | Path, doc: VoronoiDocument) -> None:
    printcore.embed_png_text(path, PNG_KEYWORD, to_json(doc))


def read_png_parameters(path: str | Path) -> str | None:
    return printcore.read_png_text(path, PNG_KEYWORD)


def embed_tiff_parameters(path: str | Path, doc: VoronoiDocument, dpi: float | None = None
                          ) -> None:
    """Parameter ins TIFF (ImageDescription), dazu die dpi (Standard ``output.dpi``)."""
    dpi = doc.output.dpi if dpi is None else dpi
    printcore.embed_tiff_text(path, printcore.ascii_json(to_json(doc)), dpi=dpi)


def read_tiff_parameters(path: str | Path) -> str | None:
    """JSON-Text der eingebetteten Parameter oder None (auch bei fremdem ImageDescription)."""
    text = printcore.read_tiff_text(path)
    if not text or not text.lstrip().startswith("{"):
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    generator = data.get("generator") if isinstance(data, dict) else None
    if not isinstance(generator, dict) or generator.get("name") != GENERATOR_NAME:
        return None
    return text
