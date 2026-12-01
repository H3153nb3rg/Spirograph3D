"""Gemeinsamer Kern aller Generatoren (spiro3d, später voronoi3d).

Enthält, was jedes Bild gleich braucht: Prüfhilfen und gemeinsame Abschnitte des
Parameterformats (Licht, Kamera, Hintergrund, Ausgabe, Programmstand), Speichern und
Dateinamen sowie das Einbetten der Parameter in PNG, TIFF, SVG und PDF.

Wie die Generatoren hängt der Kern nur von der Standardbibliothek ab und läuft
unverändert im Python von Blender.
"""

from . import metadata, params, storage
from .metadata import (
    ascii_json,
    embed_png_text,
    embed_tiff_text,
    read_pdf_text,
    read_png_text,
    read_svg_text,
    read_tiff_dpi,
    read_tiff_text,
)
from .params import (
    PAPER_SIZES_MM,
    BackgroundParams,
    CameraParams,
    GeneratorInfo,
    LightingParams,
    OutputParams,
    ParameterError,
    Section,
    check,
    check_choice,
    check_color,
)
from .storage import (
    current_generator,
    export_basename,
    export_paths,
    parse_json,
    save_document,
    slugify,
    stamp,
    to_json,
)

__all__ = [
    "PAPER_SIZES_MM",
    "BackgroundParams",
    "CameraParams",
    "GeneratorInfo",
    "LightingParams",
    "OutputParams",
    "ParameterError",
    "Section",
    "ascii_json",
    "check",
    "check_choice",
    "check_color",
    "current_generator",
    "embed_png_text",
    "embed_tiff_text",
    "export_basename",
    "export_paths",
    "metadata",
    "params",
    "parse_json",
    "read_pdf_text",
    "read_png_text",
    "read_svg_text",
    "read_tiff_dpi",
    "read_tiff_text",
    "save_document",
    "slugify",
    "stamp",
    "storage",
    "to_json",
]
