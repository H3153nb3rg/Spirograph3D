"""Parameterformat: alles, was ein Bild bestimmt, in einer Struktur.

Ein ``SpiroDocument`` enthält Geometrie, Abtastung, Körper, Material, Licht, Kamera,
Hintergrund und Ausgabe. Es wird als JSON gespeichert und reicht allein aus, um ein
Bild neu zu erzeugen.

Regeln:

* Beim Speichern stehen alle Werte explizit in der Datei, auch Standardwerte.
  Ändert sich später ein Standard, bleibt ein altes Bild trotzdem reproduzierbar.
* Beim Laden dürfen Werte fehlen (z. B. in einem von Hand geschriebenen Preset);
  sie bekommen den Standardwert. Unbekannte Schlüssel sind ein Fehler, damit
  Tippfehler nicht still ignoriert werden.
* ``schema_version`` beschreibt den Aufbau der Datei. Dateien mit einer neueren
  Version als dieses Programm werden abgelehnt.
* Zufall läuft nur über ``seed``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, fields
from typing import Any, ClassVar

from .epicycles import EpicycleParams
from .rolling import RollingParams

SCHEMA_VERSION = 1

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


def _check(condition: bool, path: str, message: str) -> None:
    if not condition:
        raise ParameterError(f"{path}: {message}")


def _check_choice(value: Any, choices: tuple, path: str) -> None:
    _check(value in choices, path, f"{value!r} ist nicht erlaubt, erlaubt sind {list(choices)}")


def _check_color(value: Any, path: str) -> None:
    _check(isinstance(value, str) and bool(_HEX_COLOR.match(value)), path,
           f"{value!r} ist keine Farbe im Format #rrggbb")


class _Section:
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
class SamplingParams(_Section):
    section: ClassVar[str] = "sampling"

    points: int = 20000
    curvature_weight: float = 1.0
    oversample: int = 8

    def validate(self) -> None:
        _check(isinstance(self.points, int) and self.points >= 3, "sampling.points", "mindestens 3")
        _check(self.curvature_weight >= 0, "sampling.curvature_weight", "darf nicht negativ sein")
        _check(isinstance(self.oversample, int) and self.oversample >= 1,
               "sampling.oversample", "mindestens 1")


@dataclass
class BodyParams(_Section):
    """Wie aus der Kurve ein Körper wird."""

    section: ClassVar[str] = "body"
    PROFILES: ClassVar[tuple] = ("tube", "band")
    FRAMES: ClassVar[tuple] = ("parallel", "frenet")
    RADIUS_MODS: ClassVar[tuple] = ("constant", "curvature")

    profile: str = "tube"
    radius: float = 0.012
    radius_mod: str = "constant"
    radius_mod_amount: float = 0.5  # nur bei "curvature": 0 = keine Wirkung, <1
    band_aspect: float = 0.25  # nur bei "band": Dicke / Breite
    segments: int = 16
    frame: str = "parallel"
    twist: int = 0  # ganze Umdrehungen des Querschnitts

    def validate(self) -> None:
        _check_choice(self.profile, self.PROFILES, "body.profile")
        _check(self.radius > 0, "body.radius", "muss größer als 0 sein")
        _check_choice(self.radius_mod, self.RADIUS_MODS, "body.radius_mod")
        _check(0 <= self.radius_mod_amount < 1, "body.radius_mod_amount", "muss in [0, 1) liegen")
        _check(0 < self.band_aspect <= 1, "body.band_aspect", "muss in (0, 1] liegen")
        _check(isinstance(self.segments, int) and self.segments >= 3, "body.segments", "mindestens 3")
        _check_choice(self.frame, self.FRAMES, "body.frame")
        _check(isinstance(self.twist, int), "body.twist", "muss eine ganze Zahl sein")


@dataclass
class MaterialParams(_Section):
    section: ClassVar[str] = "material"
    COLOR_MODES: ClassVar[tuple] = ("solid", "gradient")

    color: str = "#1d3b5a"
    color_mode: str = "solid"
    color_end: str = "#c8553d"  # nur bei "gradient": Farbe am Ende der Kurve
    roughness: float = 0.35
    metallic: float = 0.0
    transmission: float = 0.0  # 1 = Glas

    def validate(self) -> None:
        _check_color(self.color, "material.color")
        _check_choice(self.color_mode, self.COLOR_MODES, "material.color_mode")
        _check_color(self.color_end, "material.color_end")
        for name in ("roughness", "metallic", "transmission"):
            _check(0 <= getattr(self, name) <= 1, f"material.{name}", "muss in [0, 1] liegen")


@dataclass
class LightingParams(_Section):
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
        _check(-90 <= self.key_elevation_deg <= 90, "lighting.key_elevation_deg",
               "muss in [-90, 90] liegen")
        _check(self.key_size > 0, "lighting.key_size", "muss größer als 0 sein")
        for name in ("key_strength", "fill_strength", "ambient_strength"):
            _check(getattr(self, name) >= 0, f"lighting.{name}", "darf nicht negativ sein")
        _check(isinstance(self.shadow_catcher, bool), "lighting.shadow_catcher", "true oder false")


@dataclass
class CameraParams(_Section):
    section: ClassVar[str] = "camera"
    TYPES: ClassVar[tuple] = ("orthographic", "perspective")

    type: str = "orthographic"
    azimuth_deg: float = 15.0
    elevation_deg: float = 30.0
    roll_deg: float = 0.0
    focal_length_mm: float = 85.0  # nur bei "perspective"
    margin: float = 0.08  # freier Rand um das Objekt, Anteil der Bildgröße

    def validate(self) -> None:
        _check_choice(self.type, self.TYPES, "camera.type")
        _check(-90 <= self.elevation_deg <= 90, "camera.elevation_deg", "muss in [-90, 90] liegen")
        _check(self.focal_length_mm > 0, "camera.focal_length_mm", "muss größer als 0 sein")
        _check(0 <= self.margin < 0.5, "camera.margin", "muss in [0, 0.5) liegen")


@dataclass
class BackgroundParams(_Section):
    section: ClassVar[str] = "background"
    MODES: ClassVar[tuple] = ("transparent", "color")

    mode: str = "color"
    color: str = "#ffffff"

    def validate(self) -> None:
        _check_choice(self.mode, self.MODES, "background.mode")
        _check_color(self.color, "background.color")


@dataclass
class VectorParams(_Section):
    """Reine Linie als SVG/PDF, z. B. für einen Plotter. Seitengröße kommt aus ``output``."""

    section: ClassVar[str] = "vector"
    COLOR_MODES: ClassVar[tuple] = ("material", "black")
    ORDERS: ClassVar[tuple] = ("curve", "depth")

    points: int = 100000  # Abtastung vor dem Ausdünnen (dichter als für das Netz)
    stroke_mm: float = 0.3  # Strichstärke
    depth_width: float = 0.0  # 0 = gleichmäßig, bis 1 = nahe Linien dicker, ferne dünner
    simplify_mm: float = 0.02  # erlaubte Abweichung beim Ausdünnen der Punkte
    pieces: int = 200  # Abschnitte für Farbverlauf und Tiefenwirkung
    color_mode: str = "material"  # Farbe aus material oder Schwarz
    order: str = "curve"  # curve: in Zeichenreihenfolge (Plotter), depth: hinten zuerst
    halo_mm: float = 0.0  # Rand in Hintergrundfarbe um jede Linie; mit order=depth wirkt das wie Verdecken
    background: bool = False  # Hintergrundfarbe als Fläche mitschreiben

    def validate(self) -> None:
        _check(isinstance(self.points, int) and self.points >= 3, "vector.points", "mindestens 3")
        _check(self.stroke_mm > 0, "vector.stroke_mm", "muss größer als 0 sein")
        _check(0 <= self.depth_width <= 1, "vector.depth_width", "muss in [0, 1] liegen")
        _check(self.simplify_mm >= 0, "vector.simplify_mm", "darf nicht negativ sein")
        _check(isinstance(self.pieces, int) and self.pieces >= 1, "vector.pieces", "mindestens 1")
        _check_choice(self.color_mode, self.COLOR_MODES, "vector.color_mode")
        _check_choice(self.order, self.ORDERS, "vector.order")
        _check(self.halo_mm >= 0, "vector.halo_mm", "darf nicht negativ sein")
        _check(isinstance(self.background, bool), "vector.background", "true oder false")


@dataclass
class OutputParams(_Section):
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
    dpi: int = 300
    file: str = "tiff16"
    engine: str = "cycles"
    render_samples: int = 1024
    preview_jpeg: bool = True

    def validate(self) -> None:
        _check_choice(self.paper, self.PAPERS, "output.paper")
        _check_choice(self.orientation, self.ORIENTATIONS, "output.orientation")
        if self.paper == "custom":
            _check(self.width_mm is not None and self.width_mm > 0, "output.width_mm",
                   "bei paper = custom nötig und größer als 0")
            _check(self.height_mm is not None and self.height_mm > 0, "output.height_mm",
                   "bei paper = custom nötig und größer als 0")
        _check(isinstance(self.dpi, int) and 10 <= self.dpi <= 2400, "output.dpi",
               "muss eine ganze Zahl in [10, 2400] sein")
        _check_choice(self.file, self.FILES, "output.file")
        _check_choice(self.engine, self.ENGINES, "output.engine")
        _check(isinstance(self.render_samples, int) and self.render_samples >= 1,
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
            _check(list(stored_pixels) == list(out.pixels), "output.pixels",
                   f"{stored_pixels} passt nicht zu Format und dpi ({list(out.pixels)})")
        return out


@dataclass
class GeneratorInfo:
    """Welches Programm in welchem Stand die Datei geschrieben hat."""

    name: str = "spiro3d"
    version: str = ""
    git_commit: str | None = None
    git_dirty: bool | None = None

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def from_dict(cls, data: dict | None) -> "GeneratorInfo":
        data = dict(data or {})
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ParameterError(f"generator: unbekannte Schlüssel {unknown}")
        return cls(**data)


@dataclass
class SpiroDocument:
    """Vollständige Beschreibung eines Bildes."""

    title: str = "Ohne Titel"
    seed: int = 0
    created: str | None = None  # ISO 8601 mit Zeitzone, wird beim Speichern gesetzt
    generator: GeneratorInfo = field(default_factory=GeneratorInfo)
    geometry: EpicycleParams | RollingParams = field(default_factory=EpicycleParams)
    sampling: SamplingParams = field(default_factory=SamplingParams)
    body: BodyParams = field(default_factory=BodyParams)
    material: MaterialParams = field(default_factory=MaterialParams)
    lighting: LightingParams = field(default_factory=LightingParams)
    camera: CameraParams = field(default_factory=CameraParams)
    background: BackgroundParams = field(default_factory=BackgroundParams)
    output: OutputParams = field(default_factory=OutputParams)
    vector: VectorParams = field(default_factory=VectorParams)
    animation: dict | None = None  # Platzhalter für die Animationsstufe

    SECTIONS: ClassVar[dict] = {
        "sampling": SamplingParams,
        "body": BodyParams,
        "material": MaterialParams,
        "lighting": LightingParams,
        "camera": CameraParams,
        "background": BackgroundParams,
        "output": OutputParams,
        "vector": VectorParams,
    }

    def __post_init__(self) -> None:
        _check(isinstance(self.seed, int), "seed", "muss eine ganze Zahl sein")
        _check(isinstance(self.title, str), "title", "muss ein Text sein")
        g = self.geometry
        if isinstance(g, EpicycleParams):
            _check(len(g.circles) > 0, "geometry.circles", "mindestens ein Kreis nötig")
        elif isinstance(g, RollingParams):
            if isinstance(g.guide, EpicycleParams):
                _check(len(g.guide.circles) > 0, "geometry.guide.circles",
                       "mindestens ein Kreis nötig")
        else:
            raise ParameterError(f"geometry: unbekannter Typ {type(g).__name__}")

    def to_dict(self) -> dict:
        data: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "generator": self.generator.to_dict(),
            "created": self.created,
            "title": self.title,
            "seed": self.seed,
            "geometry": self.geometry.to_dict(),
        }
        for name in self.SECTIONS:
            data[name] = getattr(self, name).to_dict()
        data["animation"] = self.animation
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "SpiroDocument":
        if not isinstance(data, dict):
            raise ParameterError("Die Datei muss ein JSON-Objekt enthalten")
        data = dict(data)
        version = data.pop("schema_version", None)
        _check(version is not None, "schema_version", "fehlt")
        _check(isinstance(version, int) and 1 <= version <= SCHEMA_VERSION, "schema_version",
               f"{version!r} wird nicht unterstützt (dieses Programm kennt bis {SCHEMA_VERSION})")
        data = migrate(data, version)

        known = {"generator", "created", "title", "seed", "geometry", "animation", *cls.SECTIONS}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ParameterError(f"unbekannte Schlüssel {unknown}")
        _check("geometry" in data, "geometry", "fehlt")

        try:
            geometry = geometry_from_dict(data["geometry"])
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            raise ParameterError(f"geometry: {exc}") from exc

        kwargs: dict[str, Any] = {
            "generator": GeneratorInfo.from_dict(data.get("generator")),
            "created": data.get("created"),
            "title": data.get("title", "Ohne Titel"),
            "seed": data.get("seed", 0),
            "geometry": geometry,
            "animation": data.get("animation"),
        }
        for name, section_cls in cls.SECTIONS.items():
            kwargs[name] = section_cls.from_dict(data.get(name))
        return cls(**kwargs)


GEOMETRY_MODES = {"epicycles": EpicycleParams, "rolling": RollingParams}


def geometry_from_dict(data: dict):
    """Geometrie nach ``mode``: epicycles (Modus D) oder rolling (Modus G)."""
    if not isinstance(data, dict):
        raise ParameterError("geometry: muss ein Objekt sein")
    mode = data.get("mode", "epicycles")
    if mode not in GEOMETRY_MODES:
        raise ParameterError(f"geometry.mode: {mode!r} ist nicht erlaubt, erlaubt sind "
                             f"{list(GEOMETRY_MODES)}")
    return GEOMETRY_MODES[mode].from_dict(data)


def migrate(data: dict, version: int) -> dict:
    """Hebt ältere Dateien auf den aktuellen Aufbau. Bisher gibt es nur Version 1."""
    return data
