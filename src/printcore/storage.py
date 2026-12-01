"""Speichern und Laden, Programmstand und Dateinamen, gemeinsam für alle Generatoren.

Ein Dokument ist jedes Objekt mit ``to_dict()``, ``title``, ``created``,
``generator`` und ``output`` (für die Endung des Bildes).
"""

from __future__ import annotations

import copy
import json
import re
import subprocess
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Callable

from .params import GeneratorInfo, ParameterError

# --------------------------------------------------------------------------- Programmstand


def current_generator(name: str, version: str, package_dir: str | Path) -> GeneratorInfo:
    """Programmname, Version und (falls verfügbar) Git-Commit des Quellcodes in ``package_dir``."""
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
    return GeneratorInfo(name=name, version=version, git_commit=commit, git_dirty=dirty)


def stamp(doc, generator: GeneratorInfo, now: datetime | None = None):
    """Kopie mit aktuellem Zeitstempel und Programmstand, wie beim Export."""
    stamped = copy.deepcopy(doc)
    stamped.created = (now or datetime.now().astimezone()).isoformat(timespec="seconds")
    stamped.generator = generator
    return stamped


# --------------------------------------------------------------------------- JSON


_NUMBER_LIST = re.compile(r"\[\s+((?:-?[\d.eE+-]+,\s+)*-?[\d.eE+-]+)\s+\]")


def to_json(doc) -> str:
    """Eingerücktes JSON; kurze Zahlenlisten wie Achsen stehen auf einer Zeile."""
    text = json.dumps(doc.to_dict(), indent=2, ensure_ascii=False)
    text = _NUMBER_LIST.sub(lambda m: "[" + ", ".join(re.split(r",\s+", m.group(1))) + "]", text)
    return text + "\n"


def parse_json(text: str, from_dict: Callable[[dict], object]):
    """JSON-Text -> Dokument über ``from_dict`` (z. B. ``SpiroDocument.from_dict``)."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ParameterError(f"Kein gültiges JSON: {exc}") from exc
    return from_dict(data)


def save_document(doc, path: str | Path) -> Path:
    """Schreibt die Parameterdatei (UTF-8, eingerückt)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(to_json(doc), encoding="utf-8")
    return path


# --------------------------------------------------------------------------- Dateinamen


def slugify(text: str) -> str:
    """'Rosette 07 – Glas' -> 'rosette-07-glas'."""
    text = unicodedata.normalize("NFKD", text)
    text = text.replace("ß", "ss")
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text or "ohne-titel"


def export_basename(doc) -> str:
    """Gemeinsamer Dateiname für Bild, Parameter und Vorschau: 2026-11-30_1432_rosette-07."""
    when = datetime.fromisoformat(doc.created) if doc.created else datetime.now().astimezone()
    return f"{when:%Y-%m-%d_%H%M}_{slugify(doc.title)}"


def export_paths(doc, directory: str | Path) -> dict[str, Path]:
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
