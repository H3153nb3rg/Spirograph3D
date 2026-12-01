"""Gemeinsame Bausteine des Parameterformats für alle Generatoren (spiro3d, voronoi3d).

Regeln, die für jedes Bild gelten:

* Beim Speichern stehen alle Werte explizit in der Datei, auch Standardwerte.
* Beim Laden dürfen Werte fehlen (Standardwert); unbekannte Schlüssel sind ein Fehler.
* Fehlermeldungen nennen den Pfad, z. B. ``output.dpi: …``.

Hier liegen die Prüfhilfen, die Basisklasse für flache Abschnitte und die Abschnitte,
die alle Generatoren gleich benutzen: Licht, Kamera, Hintergrund, Ausgabe und der
Programmstand (``generator``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, fields
from typing import Any, ClassVar

# Papierformate in mm (Breite x Höhe im Hochformat).
PAPER_SIZES_MM = {
    "A2": (420.0, 594.0),
    "A3": (297.0, 420.0),
    "A4": (210.0, 297.0),
    "A5": (148.0, 210.0),
}

_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


class ParameterError(ValueError):
    """Ungültige oder unbekannte Parameter; die Meldung nennt den Pfad, z. B. ``body.radius``."""


def check(condition: bool, path: str, message: str) -> None:
    if not condition:
        raise ParameterError(f"{path}: {message}")


def check_choice(value: Any, choices: tuple, path: str) -> None:
    check(value in choices, path, f"{value!r} ist nicht erlaubt, erlaubt sind {list(choices)}")


def check_color(value: Any, path: str) -> None:
    check(isinstance(value, str) and bool(_HEX_COLOR.match(value)), path,
           f"{value!r} ist keine Farbe im Format #rrggbb")


class Section:
    """Gemeinsame Lese- und Schreiblogik für flache Parametergruppen."""

    section: ClassVar[str] = ""

    def validate(self) -> None:  # pragma: no cover - wird überschrieben
        pass

    def __post_init__(self) -> None:
        self.validate()

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def from_dict(cls, data: dict | None):
        data = dict(data or {})
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ParameterError(f"{cls.section}: unbekannte Schlüssel {unknown}")
        try:
            return cls(**data)
        except TypeError as exc:  # falscher Typ, z. B. Liste statt Zahl
            raise ParameterError(f"{cls.section}: {exc}") from exc


@dataclass
class LightingParams(Section):
    section: ClassVar[str] = "lighting"

    preset: str = "softbox_left"
    key_azimuth_deg: float = 135.0
    key_elevation_deg: float = 40.0
    key_size: float = 2.0  # Größe der Flächenleuchte relativ zum Objekt; groß = weiche Schatten
    key_strength: float = 1.0
    fill_strength: float = 0.3  # relativ zum Hauptlicht
    ambient_strength: float = 0.2
    shadow_catcher: bool = True  # unsichtbarer Boden, der nur Schatten zeigt

    def validate(self) -> None:
        check(-90 <= self.key_elevation_deg <= 90, "lighting.key_elevation_deg",
               "muss in [-90, 90] liegen")
        check(self.key_size > 0, "lighting.key_size", "muss größer als 0 sein")
        for name in ("key_strength", "fill_strength", "ambient_strength"):
            check(getattr(self, name) >= 0, f"lighting.{name}", "darf nicht negativ sein")
        check(isinstance(self.shadow_catcher, bool), "lighting.shadow_catcher", "true oder false")


@dataclass
class CameraParams(Section):
    section: ClassVar[str] = "camera"
    TYPES: ClassVar[tuple] = ("orthographic", "perspective")

    type: str = "orthographic"
    azimuth_deg: float = 15.0
    elevation_deg: float = 30.0
    roll_deg: float = 0.0
    focal_length_mm: float = 85.0  # nur bei "perspective"
    margin: float = 0.08  # freier Rand um das Objekt, Anteil der Bildgröße

    def validate(self) -> None:
        check_choice(self.type, self.TYPES, "camera.type")
        check(-90 <= self.elevation_deg <= 90, "camera.elevation_deg", "muss in [-90, 90] liegen")
        check(self.focal_length_mm > 0, "camera.focal_length_mm", "muss größer als 0 sein")
        check(0 <= self.margin < 0.5, "camera.margin", "muss in [0, 0.5) liegen")


@dataclass
class BackgroundParams(Section):
    section: ClassVar[str] = "background"
    MODES: ClassVar[tuple] = ("transparent", "color")

    mode: str = "color"
    color: str = "#ffffff"

    def validate(self) -> None:
        check_choice(self.mode, self.MODES, "background.mode")
        check_color(self.color, "background.color")


@dataclass
class OutputParams(Section):
    """Ausgabeformat. ``pixels`` wird beim Speichern mitgeschrieben, aber immer berechnet."""

    section: ClassVar[str] = "output"
    PAPERS: ClassVar[tuple] = (*PAPER_SIZES_MM, "custom")
    ORIENTATIONS: ClassVar[tuple] = ("portrait", "landscape")
    FILES: ClassVar[tuple] = ("tiff16", "png16", "png8")
    ENGINES: ClassVar[tuple] = ("cycles", "eevee")

    paper: str = "A2"
    orientation: str = "portrait"
    width_mm: float | None = None  # nur bei "custom"
    height_mm: float | None = None  # nur bei "custom"
    dpi: int = 360  # Epson-Drucker rechnen intern mit 360 ppi
    file: str = "tiff16"
    engine: str = "cycles"
    render_samples: int = 1024
    preview_jpeg: bool = True

    def validate(self) -> None:
        check_choice(self.paper, self.PAPERS, "output.paper")
        check_choice(self.orientation, self.ORIENTATIONS, "output.orientation")
        if self.paper == "custom":
            check(self.width_mm is not None and self.width_mm > 0, "output.width_mm",
                   "bei paper = custom nötig und größer als 0")
            check(self.height_mm is not None and self.height_mm > 0, "output.height_mm",
                   "bei paper = custom nötig und größer als 0")
        check(isinstance(self.dpi, int) and 10 <= self.dpi <= 2400, "output.dpi",
               "muss eine ganze Zahl in [10, 2400] sein")
        check_choice(self.file, self.FILES, "output.file")
        check_choice(self.engine, self.ENGINES, "output.engine")
        check(isinstance(self.render_samples, int) and self.render_samples >= 1,
               "output.render_samples", "mindestens 1")

    @property
    def size_mm(self) -> tuple[float, float]:
        """(Breite, Höhe) in mm unter Berücksichtigung der Ausrichtung."""
        if self.paper == "custom":
            w, h = float(self.width_mm), float(self.height_mm)
        else:
            w, h = PAPER_SIZES_MM[self.paper]
        short, long_ = min(w, h), max(w, h)
        return (short, long_) if self.orientation == "portrait" else (long_, short)

    @property
    def pixels(self) -> tuple[int, int]:
        w, h = self.size_mm
        return round(w / 25.4 * self.dpi), round(h / 25.4 * self.dpi)

    def to_dict(self) -> dict:
        data = super().to_dict()
        if self.paper != "custom":
            data["width_mm"], data["height_mm"] = self.size_mm
        data["pixels"] = list(self.pixels)
        return data

    @classmethod
    def from_dict(cls, data: dict | None):
        data = dict(data or {})
        stored_pixels = data.pop("pixels", None)
        if data.get("paper", "A2") != "custom":
            # Bei Normformaten ergeben sich die Maße aus dem Format; gespeicherte Werte sind nur Info.
            data.pop("width_mm", None)
            data.pop("height_mm", None)
        out = super().from_dict(data)
        if stored_pixels is not None:
            check(list(stored_pixels) == list(out.pixels), "output.pixels",
                   f"{stored_pixels} passt nicht zu Format und dpi ({list(out.pixels)})")
        return out


@dataclass
class GeneratorInfo:
    """Welches Programm in welchem Stand die Datei geschrieben hat."""

    name: str = ""
    version: str = ""
    git_commit: str | None = None
    git_dirty: bool | None = None

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def from_dict(cls, data: dict | None, default_name: str = "") -> "GeneratorInfo":
        data = dict(data or {})
        data.setdefault("name", default_name)
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ParameterError(f"generator: unbekannte Schlüssel {unknown}")
        return cls(**data)
