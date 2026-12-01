"""Speichern und Laden von Parameterdateien, Dateinamen und Parameter in Bilddateien.

Die Logik liegt im gemeinsamen Kern ``printcore``; hier steht, was für spiro3d gilt
(Programmname, Dokumentklasse, Schlüssel ``spiro3d`` in PNG, SVG und PDF).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from ._printcore import printcore
from ._version import __version__
from .params import GeneratorInfo, ParameterError, SpiroDocument

PNG_SIGNATURE = printcore.metadata.PNG_SIGNATURE
PNG_KEYWORD = "spiro3d"

slugify = printcore.slugify
export_basename = printcore.export_basename
export_paths = printcore.export_paths
to_json = printcore.to_json
save_document = printcore.save_document


def current_generator() -> GeneratorInfo:
    """Programmname, Version und (falls verfügbar) Git-Commit des Quellcodes."""
    return printcore.current_generator("spiro3d", __version__, Path(__file__).resolve().parent)


def stamp(doc: SpiroDocument, now: datetime | None = None) -> SpiroDocument:
    """Kopie mit aktuellem Zeitstempel und Programmstand, wie beim Export."""
    return printcore.stamp(doc, current_generator(), now)


def from_json(text: str) -> SpiroDocument:
    return printcore.parse_json(text, SpiroDocument.from_dict)


def load_document(path: str | Path) -> SpiroDocument:
    """Liest eine Parameterdatei (.json) oder die eingebetteten Parameter aus PNG, TIFF, SVG, PDF."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in (".png", ".tif", ".tiff", ".svg", ".pdf"):
        from .vector import read_pdf_parameters, read_svg_parameters

        reader = {".png": read_png_parameters, ".tif": read_tiff_parameters,
                  ".tiff": read_tiff_parameters, ".svg": read_svg_parameters,
                  ".pdf": read_pdf_parameters}[suffix]
        text = reader(path)
        if text is None:
            raise ParameterError(f"{path.name}: enthält keine spiro3d-Parameter")
        return from_json(text)
    return from_json(path.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- Bilddateien


def embed_png_parameters(path: str | Path, doc: SpiroDocument) -> None:
    """Schreibt die Parameter als iTXt-Block ins PNG; ein vorhandener spiro3d-Block wird ersetzt."""
    printcore.embed_png_text(path, PNG_KEYWORD, to_json(doc))


def read_png_parameters(path: str | Path) -> str | None:
    """JSON-Text der eingebetteten Parameter oder None."""
    return printcore.read_png_text(path, PNG_KEYWORD)


def embed_tiff_parameters(path: str | Path, doc: SpiroDocument, dpi: float | None = None) -> None:
    """Schreibt die Parameter ins TIFF (ImageDescription) und setzt die dpi.

    ``dpi`` ist standardmäßig ``output.dpi``; ein verkleinertes Probebild übergibt den
    passenden Wert, damit es in Originalmaßen (Papierformat) angezeigt wird.
    """
    dpi = doc.output.dpi if dpi is None else dpi
    printcore.embed_tiff_text(path, printcore.ascii_json(to_json(doc)), dpi=dpi)


def read_tiff_parameters(path: str | Path) -> str | None:
    """JSON-Text der eingebetteten Parameter oder None (auch bei fremdem ImageDescription)."""
    text = printcore.read_tiff_text(path)
    if not text or not text.lstrip().startswith("{"):
        return None
    import json

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    generator = data.get("generator") if isinstance(data, dict) else None
    if not isinstance(generator, dict) or generator.get("name", "spiro3d") != "spiro3d":
        return None
    return text
