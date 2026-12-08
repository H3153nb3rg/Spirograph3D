"""Parameterformat der Voronoi-Schichten: alles, was ein Bild bestimmt.

Aufbau und Regeln wie in spiro3d (siehe ``printcore.params``): Beim Speichern stehen
alle Werte in der Datei, beim Laden dürfen Werte fehlen, unbekannte Schlüssel sind ein
Fehler, Zufall läuft nur über ``seed``. Licht, Kamera, Hintergrund und Ausgabe sind die
gemeinsamen Abschnitte aus ``printcore``.

Längen stehen in Millimetern auf dem gedruckten Blatt.

Die Liste ``layers`` ist die einzige Wahrheit über die Ebenen, von unten nach oben.
Jede Ebene steht mit allen Werten in der Datei; es gibt keine globalen Werte, die
einzelne Ebenen überschreiben.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, ClassVar

from ._printcore import printcore

ParameterError = printcore.ParameterError
GeneratorInfo = printcore.GeneratorInfo
LightingParams = printcore.LightingParams
CameraParams = printcore.CameraParams
BackgroundParams = printcore.BackgroundParams
OutputParams = printcore.OutputParams
Section = printcore.Section
check = printcore.check
check_choice = printcore.check_choice
check_color = printcore.check_color

SCHEMA_VERSION = 2  # 2: Dichte im eigenen Abschnitt density, Abschnitt animation
GENERATOR_NAME = "voronoi3d"
MAX_LAYERS = 32


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


@dataclass
class PointsParams(Section):
    """Verteilung der Punkte, aus denen die Voronoi-Zellen entstehen."""

    section: ClassVar[str] = "points"
    DISTRIBUTIONS: ClassVar[tuple] = ("poisson", "random", "jitter_grid")

    distribution: str = "poisson"  # poisson: gleichmäßig organisch
    min_distance_mm: float = 14.0  # Abstand der Punkte, bestimmt die Zellgröße
    relax: int = 2  # Lloyd-Schritte, glätten ungleiche Zellen

    def validate(self) -> None:
        check_choice(self.distribution, self.DISTRIBUTIONS, "points.distribution")
        check(_number(self.min_distance_mm) and self.min_distance_mm >= 1.0,
              "points.min_distance_mm", "mindestens 1 mm")
        check(isinstance(self.relax, int) and 0 <= self.relax <= 20, "points.relax",
              "ganze Zahl in [0, 20]")


def _pair(value, path: str, lo: float, hi: float) -> list:
    check(isinstance(value, (list, tuple)) and len(value) == 2
          and all(_number(v) and lo <= v <= hi for v in value), path,
          f"zwei Zahlen [x, y] in [{lo:g}, {hi:g}]")
    return [float(v) for v in value]


@dataclass
class DensityParams(Section):
    """Dichtefeld: wo die Zellen klein (dicht) und wo sie groß (weit) sind.

    Jede Quelle liefert einen Wert 0 bis 1 je Stelle des Blatts: 0 ergibt den
    Punktabstand ``points.min_distance_mm``, 1 den ``range``-fachen Abstand, dazwischen
    nach ``gamma`` gekrümmt. ``invert`` tauscht dicht und weit.

    * ``none``: überall gleich dicht
    * ``image``: Graustufen-PNG (dunkel = dicht), auf das Blatt gestreckt
    * ``radial``: dicht in ``center``, weit ab ``radius`` (Anteil der Blattdiagonale)
    * ``linear``: Verlauf in Richtung ``angle_deg`` (0 = von links dicht nach rechts weit)
    * ``noise``: organisches Rauschen mit Strukturgröße ``scale_mm`` und ``octaves`` Lagen
    * ``spots``: ``spots`` dichte Flecken der Größe ``spot_size_mm``, Lage aus dem Seed
    * ``waves``: Wellenbänder mit Abstand ``scale_mm`` in Richtung ``angle_deg``

    ``center`` ist relativ zum Blatt: [0, 0] links unten, [1, 1] rechts oben.
    """

    section: ClassVar[str] = "density"
    MODES: ClassVar[tuple] = ("none", "image", "radial", "linear", "noise", "spots", "waves")

    mode: str = "none"
    range: float = 3.0  # Punktabstand bei Wert 1 relativ zu Wert 0
    invert: bool = False
    gamma: float = 1.0  # < 1: mehr weite Bereiche, > 1: mehr dichte
    image: str = ""  # nur image: PNG-Pfad, relativ zur Parameterdatei
    center: list = field(default_factory=lambda: [0.5, 0.5])  # radial
    radius: float = 0.5  # radial, Anteil der Blattdiagonale
    angle_deg: float = 0.0  # linear, waves
    scale_mm: float = 120.0  # noise: Strukturgröße, waves: Wellenabstand
    octaves: int = 3  # noise
    spots: int = 5  # spots
    spot_size_mm: float = 80.0  # spots

    def validate(self) -> None:
        check_choice(self.mode, self.MODES, "density.mode")
        check(_number(self.range) and 1.0 <= self.range <= 20.0, "density.range",
              "muss in [1, 20] liegen")
        check(isinstance(self.invert, bool), "density.invert", "true oder false")
        check(_number(self.gamma) and 0.1 <= self.gamma <= 10.0, "density.gamma",
              "muss in [0.1, 10] liegen")
        check(isinstance(self.image, str), "density.image", "Dateipfad als Text")
        check(self.mode != "image" or self.image, "density.image",
              "bei mode image ist ein Bild nötig")
        self.center = _pair(self.center, "density.center", -1.0, 2.0)
        check(_number(self.radius) and 0.01 <= self.radius <= 2.0, "density.radius",
              "muss in [0.01, 2] liegen")
        check(_number(self.angle_deg), "density.angle_deg", "muss eine Zahl sein")
        check(_number(self.scale_mm) and self.scale_mm >= 5.0, "density.scale_mm",
              "mindestens 5 mm")
        check(isinstance(self.octaves, int) and 1 <= self.octaves <= 6, "density.octaves",
              "ganze Zahl in [1, 6]")
        check(isinstance(self.spots, int) and 1 <= self.spots <= 64, "density.spots",
              "ganze Zahl in [1, 64]")
        check(_number(self.spot_size_mm) and self.spot_size_mm >= 5.0,
              "density.spot_size_mm", "mindestens 5 mm")


@dataclass
class CellsParams(Section):
    """Was für alle Ebenen gleich gilt: Rand, Randlöcher, Auflösung der Rundungen."""

    section: ClassVar[str] = "cells"
    EDGE_HOLES: ClassVar[tuple] = ("clip", "drop")

    margin_mm: float = 10.0  # Rand ohne Löcher
    edge_holes: str = "clip"  # clip: am Rand abschneiden, drop: weglassen
    min_hole_area_mm2: float = 20.0  # kleinere Löcher entfallen
    segment_mm: float = 0.25  # maximale Segmentlänge der Rundungen im Druck

    def validate(self) -> None:
        check(_number(self.margin_mm) and self.margin_mm >= 0, "cells.margin_mm",
              "darf nicht negativ sein")
        check_choice(self.edge_holes, self.EDGE_HOLES, "cells.edge_holes")
        check(_number(self.min_hole_area_mm2) and self.min_hole_area_mm2 >= 0,
              "cells.min_hole_area_mm2", "darf nicht negativ sein")
        check(_number(self.segment_mm) and 0.01 <= self.segment_mm <= 10, "cells.segment_mm",
              "muss in [0.01, 10] liegen")


@dataclass
class StackParams(Section):
    """Wie die Ebenen übereinander liegen."""

    section: ClassVar[str] = "stack"

    spacing_mm: float = 2.0  # Luft zwischen zwei Platten; bestimmt die Schattenlänge
    thickness_mm: float = 1.0  # Dicke jeder Platte
    bevel_mm: float = 0.15  # Kantenfase (nur im Render), fängt Licht an den Lochrändern

    def validate(self) -> None:
        check(_number(self.spacing_mm) and self.spacing_mm >= 0, "stack.spacing_mm",
              "darf nicht negativ sein")
        check(_number(self.thickness_mm) and self.thickness_mm > 0, "stack.thickness_mm",
              "muss größer als 0 sein")
        check(_number(self.bevel_mm) and 0 <= self.bevel_mm <= self.thickness_mm / 2,
              "stack.bevel_mm", "muss zwischen 0 und der halben Plattendicke liegen")

    def z_bottom(self, index: int) -> float:
        """Unterkante der Ebene ``index`` (0 = unten)."""
        return index * (self.thickness_mm + self.spacing_mm)


@dataclass
class LayerParams(Section):
    """Eine Ebene. Fehlermeldungen nennen den Pfad ``layers[i].…``."""

    section: ClassVar[str] = "layer"
    CELL_SOURCES: ClassVar[tuple] = ("base", "split", "own")
    HOLE_CHOICES: ClassVar[tuple] = ("shared", "own")
    MATERIALS: ClassVar[tuple] = ("paper", "felt", "matte_plastic", "wood", "metal")

    name: str = "Ebene"
    solid: bool = False  # True: geschlossene Platte ohne Löcher (z. B. Grund)
    cells: str = "base"  # base: Grundzellen, split: Zellen darunter feiner, own: eigene
    point_scale: float = 0.5  # nur split/own: Punktabstand relativ zu points.min_distance_mm
    web_mm: float = 3.0  # Stegbreite zwischen zwei Löchern
    corner_radius_mm: float = 3.0  # Abrundung der Löcher
    hole_share: float = 0.8  # Anteil der Zellen, die ein Loch werden
    hole_choice: str = "shared"  # shared: dieselben Zellen wie andere base-Ebenen, own: eigene
    shift_mm: list = field(default_factory=lambda: [0.0, 0.0])  # Versatz des Zellmusters x, y
    color: str = "#13315c"
    material: str = "paper"
    roughness: float = 0.85
    metallic: float = 0.0
    subsurface: float = 0.05

    def validate(self) -> None:
        check(isinstance(self.name, str), "layer.name", "muss ein Text sein")
        check(isinstance(self.solid, bool), "layer.solid", "true oder false")
        check_choice(self.cells, self.CELL_SOURCES, "layer.cells")
        check(_number(self.point_scale) and 0.05 <= self.point_scale <= 10,
              "layer.point_scale", "muss in [0.05, 10] liegen")
        check(_number(self.web_mm) and self.web_mm >= 0, "layer.web_mm",
              "darf nicht negativ sein")
        check(_number(self.corner_radius_mm) and self.corner_radius_mm >= 0,
              "layer.corner_radius_mm", "darf nicht negativ sein")
        check(_number(self.hole_share) and 0 <= self.hole_share <= 1, "layer.hole_share",
              "muss in [0, 1] liegen")
        check_choice(self.hole_choice, self.HOLE_CHOICES, "layer.hole_choice")
        check(isinstance(self.shift_mm, (list, tuple)) and len(self.shift_mm) == 2
              and all(_number(v) for v in self.shift_mm), "layer.shift_mm",
              "zwei Zahlen [x, y] in mm")
        self.shift_mm = [float(v) for v in self.shift_mm]
        check(self.cells != "split" or not any(self.shift_mm), "layer.shift_mm",
              "geht nicht bei cells split (folgt den Zellen der Ebene darunter)")
        if not self.solid and self.hole_share > 0:
            check(self.web_mm > 0, "layer.web_mm",
                  "muss größer als 0 sein, sonst berühren sich die Löcher")
        check_color(self.color, "layer.color")
        check_choice(self.material, self.MATERIALS, "layer.material")
        for name in ("roughness", "metallic", "subsurface"):
            check(_number(getattr(self, name)) and 0 <= getattr(self, name) <= 1,
                  f"layer.{name}", "muss in [0, 1] liegen")

    @property
    def has_holes(self) -> bool:
        return not self.solid and self.hole_share > 0


# Typische Werte je Material: (roughness, metallic, subsurface). Die Oberfläche setzt sie,
# wenn man das Material einer Ebene wechselt; in der Datei stehen immer die Einzelwerte.
MATERIAL_PRESETS = {
    "paper": (0.85, 0.0, 0.05),
    "felt": (1.0, 0.0, 0.0),
    "matte_plastic": (0.5, 0.0, 0.0),
    "wood": (0.6, 0.0, 0.0),
    "metal": (0.3, 1.0, 0.0),
}


def _layer_from_dict(data: Any, index: int) -> LayerParams:
    """Wie ``LayerParams.from_dict``, Fehler aber mit Pfad ``layers[i]``."""
    if not isinstance(data, dict):
        raise ParameterError(f"layers[{index}]: muss ein Objekt sein")
    try:
        return LayerParams.from_dict(data)
    except ParameterError as exc:
        message = str(exc)
        if message.startswith("layer"):
            message = f"layers[{index}]" + message[len("layer"):]
        raise ParameterError(message) from exc


@dataclass
class VectorParams(Section):
    """Ebenen als SVG/PDF: gefüllte Flächen oder Schnittkonturen. Seite aus ``output``."""

    section: ClassVar[str] = "vector"
    STYLES: ClassVar[tuple] = ("fill", "cut")

    style: str = "fill"  # fill: Flächen in Ebenenfarbe, cut: nur Konturen (Plotter, Laser)
    stroke_mm: float = 0.1  # Strichstärke bei cut
    one_file_per_layer: bool = False  # True: eine Datei je Ebene (_ebene-01 …)

    def validate(self) -> None:
        check_choice(self.style, self.STYLES, "vector.style")
        check(_number(self.stroke_mm) and self.stroke_mm > 0, "vector.stroke_mm",
              "muss größer als 0 sein")
        check(isinstance(self.one_file_per_layer, bool), "vector.one_file_per_layer",
              "true oder false")


@dataclass
class AnimationParams(Section):
    """Video: Die Schichten verändern sich in der Ebene, Kamera und Licht stehen still.

    * Position: Die Punkte wandern um bis zu ``drift_mm`` in einem fließenden Feld mit
      Wellenlänge ``drift_scale_mm``; benachbarte Zellen bewegen sich gemeinsam.
    * Anzahl: Das Dichtefeld wandert auf einem Kreis mit Radius ``density_move``
      (Anteil des Blatts); ``noise`` verändert sich zusätzlich selbst. Wo es dichter
      wird, entstehen Zellen, wo es lichter wird, verschwinden sie.
    * Größe: Neue Löcher wachsen aus dem Nichts, verschwindende schrumpfen weg
      (Übergangsbreite ``fade``). ``breathe`` lässt alle Löcher zusätzlich pulsieren
      (Anteil, um den sie kleiner werden; jedes Loch mit eigener Phase).

    Alle Bewegungen laufen ganzzahlig oft durch (``*_cycles``), das letzte Bild geht
    nahtlos in das erste über: Das Video ist eine Schleife.

    Die Blattgröße im Video: Die lange Seite ist die lange Seite des Druckformats, die
    kurze folgt dem Seitenverhältnis des Videos. Die Zellen sind also so groß wie im Druck.
    """

    section: ClassVar[str] = "animation"
    FILES: ClassVar[tuple] = ("mp4", "png")
    QUALITIES: ClassVar[tuple] = ("high", "perceptually_lossless", "medium")

    width_px: int = 3840  # 4K UHD
    height_px: int = 2160
    fps: int = 30
    duration_s: float = 12.0
    drift_mm: float = 6.0
    drift_scale_mm: float = 150.0
    drift_cycles: int = 1
    density_move: float = 0.06
    density_cycles: int = 1
    breathe: float = 0.0
    breathe_cycles: int = 2
    fade: float = 0.5
    engine: str = "cycles"
    render_samples: int = 64
    file: str = "mp4"
    quality: str = "high"

    def validate(self) -> None:
        for name in ("width_px", "height_px"):
            value = getattr(self, name)
            check(isinstance(value, int) and 16 <= value <= 8192 and value % 2 == 0,
                  f"animation.{name}", "gerade ganze Zahl in [16, 8192]")
        check(isinstance(self.fps, int) and 1 <= self.fps <= 120, "animation.fps",
              "ganze Zahl in [1, 120]")
        check(_number(self.duration_s) and self.duration_s > 0, "animation.duration_s",
              "muss größer als 0 sein")
        check(_number(self.drift_mm) and self.drift_mm >= 0, "animation.drift_mm",
              "darf nicht negativ sein")
        check(_number(self.drift_scale_mm) and self.drift_scale_mm >= 5,
              "animation.drift_scale_mm", "mindestens 5 mm")
        check(_number(self.density_move) and 0 <= self.density_move <= 1,
              "animation.density_move", "muss in [0, 1] liegen")
        check(_number(self.breathe) and 0 <= self.breathe <= 1, "animation.breathe",
              "muss in [0, 1] liegen")
        check(_number(self.fade) and 0.01 <= self.fade <= 1, "animation.fade",
              "muss in [0.01, 1] liegen")
        for name in ("drift_cycles", "density_cycles", "breathe_cycles"):
            value = getattr(self, name)
            check(isinstance(value, int) and 0 <= value <= 100, f"animation.{name}",
                  "ganze Zahl in [0, 100]")
        check_choice(self.engine, OutputParams.ENGINES, "animation.engine")
        check(isinstance(self.render_samples, int) and self.render_samples >= 1,
              "animation.render_samples", "mindestens 1")
        check_choice(self.file, self.FILES, "animation.file")
        check_choice(self.quality, self.QUALITIES, "animation.quality")

    @property
    def frames(self) -> int:
        return max(1, round(self.duration_s * self.fps))


def default_layers() -> list[LayerParams]:
    """Grundplatte und sechs Ebenen, dunkel unten, hell oben.

    Die Stege werden nach oben schmaler, die Löcher also größer: Von oben sieht man
    durch jedes Loch die Ränder aller tieferen Ebenen wie Terrassen.
    """
    colors = ["#0b2545", "#13315c", "#1d4e89", "#3e7cb1", "#7aa5cf", "#b4cde6", "#eef4ed"]
    layers = [LayerParams(name="Grund", solid=True, color=colors[0], hole_share=0.0,
                          web_mm=0.0, corner_radius_mm=0.0)]
    for i in range(1, 7):
        layers.append(LayerParams(name=f"Ebene {i}", color=colors[i],
                                  web_mm=round(10.2 - 1.2 * i, 2), corner_radius_mm=3.0,
                                  hole_share=0.8))
    return layers


def default_lighting() -> LightingParams:
    # Licht von oben links, flach genug für deutliche Schatten; kein Schattenfänger,
    # die Grundplatte ist der Boden.
    return LightingParams(key_azimuth_deg=135.0, key_elevation_deg=45.0, key_size=0.3,
                          key_strength=1.0, fill_strength=0.15, ambient_strength=0.15,
                          shadow_catcher=False)


def default_camera() -> CameraParams:
    # Senkrecht von oben, orthografisch, Ausschnitt genau das Blatt.
    return CameraParams(type="orthographic", azimuth_deg=0.0, elevation_deg=90.0, margin=0.0)


@dataclass
class VoronoiDocument:
    """Vollständige Beschreibung eines Voronoi-Schichtbildes."""

    title: str = "Ohne Titel"
    seed: int = 0
    created: str | None = None  # ISO 8601 mit Zeitzone, wird beim Speichern gesetzt
    generator: GeneratorInfo = field(default_factory=lambda: GeneratorInfo(name=GENERATOR_NAME))
    points: PointsParams = field(default_factory=PointsParams)
    density: DensityParams = field(default_factory=DensityParams)
    cells: CellsParams = field(default_factory=CellsParams)
    stack: StackParams = field(default_factory=StackParams)
    layers: list = field(default_factory=default_layers)
    lighting: LightingParams = field(default_factory=default_lighting)
    camera: CameraParams = field(default_factory=default_camera)
    background: BackgroundParams = field(default_factory=BackgroundParams)
    output: OutputParams = field(default_factory=OutputParams)
    vector: VectorParams = field(default_factory=VectorParams)
    animation: AnimationParams = field(default_factory=AnimationParams)

    SECTIONS: ClassVar[dict] = {
        "points": PointsParams,
        "density": DensityParams,
        "cells": CellsParams,
        "stack": StackParams,
        "lighting": LightingParams,
        "camera": CameraParams,
        "background": BackgroundParams,
        "output": OutputParams,
        "vector": VectorParams,
        "animation": AnimationParams,
    }
    # Abschnitte, deren Standard sich vom gemeinsamen Standard unterscheidet.
    SECTION_DEFAULTS: ClassVar[dict] = {"lighting": default_lighting, "camera": default_camera}

    def __post_init__(self) -> None:
        check(isinstance(self.seed, int) and not isinstance(self.seed, bool) and self.seed >= 0,
              "seed", "muss eine ganze Zahl ab 0 sein")
        check(isinstance(self.title, str), "title", "muss ein Text sein")
        check(isinstance(self.layers, list) and 1 <= len(self.layers) <= MAX_LAYERS, "layers",
              f"1 bis {MAX_LAYERS} Ebenen nötig")
        for i, layer in enumerate(self.layers):
            check(isinstance(layer, LayerParams), f"layers[{i}]", "muss eine Ebene sein")
        check(self.layers[0].cells != "split", "layers[0].cells",
              "split braucht eine Ebene darunter")

    def to_dict(self) -> dict:
        data: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "generator": self.generator.to_dict(),
            "created": self.created,
            "title": self.title,
            "seed": self.seed,
        }
        for name in ("points", "density", "cells", "stack"):
            data[name] = getattr(self, name).to_dict()
        data["layers"] = [layer.to_dict() for layer in self.layers]
        for name in ("lighting", "camera", "background", "output", "vector", "animation"):
            data[name] = getattr(self, name).to_dict()
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "VoronoiDocument":
        if not isinstance(data, dict):
            raise ParameterError("Die Datei muss ein JSON-Objekt enthalten")
        data = dict(data)
        version = data.pop("schema_version", None)
        check(version is not None, "schema_version", "fehlt")
        check(isinstance(version, int) and 1 <= version <= SCHEMA_VERSION, "schema_version",
              f"{version!r} wird nicht unterstützt (dieses Programm kennt bis {SCHEMA_VERSION})")
        generator = GeneratorInfo.from_dict(data.get("generator"), default_name=GENERATOR_NAME)
        check(generator.name == GENERATOR_NAME, "generator.name",
              f"{generator.name!r} ist keine voronoi3d-Datei")
        if version == 1:
            data = _upgrade_v1(data)

        known = {"generator", "created", "title", "seed", "layers", *cls.SECTIONS}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ParameterError(f"unbekannte Schlüssel {unknown}")

        kwargs: dict[str, Any] = {
            "generator": generator,
            "created": data.get("created"),
            "title": data.get("title", "Ohne Titel"),
            "seed": data.get("seed", 0),
        }
        if "layers" in data:
            layers = data["layers"]
            check(isinstance(layers, list), "layers", "muss eine Liste sein")
            kwargs["layers"] = [_layer_from_dict(item, i) for i, item in enumerate(layers)]
        for name, section_cls in cls.SECTIONS.items():
            if name in data:
                kwargs[name] = _section_with_defaults(section_cls, data[name],
                                                      cls.SECTION_DEFAULTS.get(name))
        return cls(**kwargs)


def _upgrade_v1(data: dict) -> dict:
    """Version 1: Dichtebild stand in points (density_image, density_range)."""
    points = data.get("points")
    if not isinstance(points, dict):
        return data
    points = dict(points)
    image = points.pop("density_image", "")
    spread = points.pop("density_range", None)
    data["points"] = points
    if image or spread is not None:
        density = {"mode": "image" if image else "none", "image": image or ""}
        if spread is not None:
            density["range"] = spread
        data["density"] = density
    return data


def _section_with_defaults(section_cls, data, default_factory):
    """Fehlende Werte bekommen den Standard dieses Generators (z. B. Kamera von oben)."""
    if default_factory is None or not isinstance(data, dict):
        return section_cls.from_dict(data)
    merged = default_factory().to_dict()
    merged.update(data)
    return section_cls.from_dict(merged)
