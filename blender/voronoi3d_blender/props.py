"""Blender-Eigenschaften: die Parameter als Regler und Felder in der Oberfläche.

Standardwerte und erlaubte Werte kommen aus dem Kern (voronoi3d.params), damit es nur
eine Quelle gibt. Jede Änderung ruft ``on_change`` auf, das die Vorschau neu baut.
"""

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)

from .core import voronoi3d

P = voronoi3d
_pts, _cells, _stack, _layer = P.PointsParams(), P.CellsParams(), P.StackParams(), P.LayerParams()
_light, _cam = P.params.default_lighting(), P.params.default_camera()
_bg, _out, _vec = P.BackgroundParams(), P.OutputParams(), P.VectorParams()
_den, _anim = P.DensityParams(), P.AnimationParams()

DENSITY_LABELS = {"none": "Gleichmäßig", "image": "Bild", "radial": "Kreis", "linear": "Verlauf",
                  "noise": "Rauschen (organisch)", "spots": "Flecken", "waves": "Wellen"}

MATERIAL_LABELS = {"paper": "Papier", "felt": "Filz", "matte_plastic": "Kunststoff matt",
                   "wood": "Holz", "metal": "Metall"}


def hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    return tuple(int(hex_color[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def rgb_to_hex(rgb) -> str:
    return "#" + "".join(f"{round(max(0.0, min(1.0, c)) * 255):02x}" for c in rgb[:3])


def _items(values, labels: dict | None = None):
    labels = labels or {}
    return [(v, labels.get(v, v), "") for v in values]


def on_change(self, context):
    from . import live  # spät importieren, vermeidet Zyklus

    live.request_update(context)


def on_material_change(self, context):
    """Beim Wechsel des Materials typische Rauheit, Metall und Streuung übernehmen."""
    from . import live

    if not live.is_suspended():
        with live.suspended():
            self.roughness, self.metallic, self.subsurface = P.MATERIAL_PRESETS[self.material]
    live.request_update(context)


def _float(name, default, **kw):
    return FloatProperty(name=name, default=default, update=on_change, **kw)


def _int(name, default, **kw):
    return IntProperty(name=name, default=default, update=on_change, **kw)


def _mm(name, default, **kw):
    kw.setdefault("min", 0.0)
    return FloatProperty(name=name, default=default, update=on_change, step=10, precision=2,
                         **kw)


def _color(name, hex_default):
    return FloatVectorProperty(name=name, subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0,
                               default=hex_to_rgb(hex_default), update=on_change)


class VoronoiLayer(bpy.types.PropertyGroup):
    # ``name`` ist bei PropertyGroups eingebaut; hier mit Update für die Vorschau.
    name: StringProperty(name="Name", default=_layer.name, update=on_change)
    solid: BoolProperty(name="Geschlossen", default=_layer.solid, update=on_change,
                        description="Platte ohne Löcher, z. B. als Grund")
    cells: EnumProperty(name="Zellen", items=[
        ("base", "Grundzellen", "Dieselben Zellen wie alle anderen Grundzellen-Ebenen"),
        ("split", "Darunter geteilt", "Jede Zelle der Ebene darunter feiner geteilt"),
        ("own", "Eigene", "Eigene Punktverteilung nur für diese Ebene"),
    ], default=_layer.cells, update=on_change)
    point_scale: _float("Punktabstand ×", _layer.point_scale, min=0.05, max=10.0,
                        description="Punktabstand relativ zum Grundabstand (geteilt/eigene)")
    web_mm: _mm("Steg mm", _layer.web_mm, soft_max=30.0,
                description="Breite des Stegs zwischen zwei Löchern")
    corner_radius_mm: _mm("Rundung mm", _layer.corner_radius_mm, soft_max=30.0,
                          description="Radius der abgerundeten Lochecken")
    hole_share: _float("Lochanteil", _layer.hole_share, min=0.0, max=1.0, subtype="FACTOR",
                       description="Anteil der Zellen, die ein Loch werden")
    hole_choice: EnumProperty(name="Lochauswahl", items=[
        ("shared", "Wie die anderen", "Dieselben Zellen wie die anderen Grundzellen-Ebenen"),
        ("own", "Eigene", "Diese Ebene wählt ihre Löcher unabhängig"),
    ], default=_layer.hole_choice, update=on_change)
    shift_mm: FloatVectorProperty(name="Versatz mm", size=2, default=tuple(_layer.shift_mm),
                                  subtype="XYZ", step=100, precision=1, update=on_change,
                                  description="Verschiebt das Zellmuster dieser Ebene; was über "
                                              "den Rand geht, kommt gegenüber wieder herein")
    color: _color("Farbe", _layer.color)
    material: EnumProperty(name="Material", items=_items(P.LayerParams.MATERIALS,
                           MATERIAL_LABELS), default=_layer.material,
                           update=on_material_change)
    roughness: _float("Rauheit", _layer.roughness, min=0.0, max=1.0, subtype="FACTOR")
    metallic: _float("Metall", _layer.metallic, min=0.0, max=1.0, subtype="FACTOR")
    subsurface: _float("Streuung", _layer.subsurface, min=0.0, max=1.0, subtype="FACTOR",
                       description="Licht dringt etwas ein (Papier, Filz)")


class VoronoiSettings(bpy.types.PropertyGroup):
    # Allgemein
    title: StringProperty(name="Titel", default="Ozean", update=on_change)
    seed: _int("Seed", 0, min=0)
    live_preview: BoolProperty(name="Live-Vorschau", default=True, update=on_change)
    preview_percent: IntProperty(name="Vorschau-Render %", default=20, min=1, max=100,
                                 subtype="PERCENTAGE", update=on_change,
                                 description="Auflösung für F12-Probebilder")
    last_error: StringProperty(name="Fehler", default="")
    info: StringProperty(name="Info", default="")
    export_dir: StringProperty(name="Exportordner", subtype="DIR_PATH",
                               default="//voronoi3d_export")

    # Punkte
    distribution: EnumProperty(name="Verteilung", items=_items(P.PointsParams.DISTRIBUTIONS, {
        "poisson": "Poisson (organisch)", "random": "Zufällig",
        "jitter_grid": "Raster mit Versatz"}), default=_pts.distribution, update=on_change)
    min_distance_mm: _mm("Punktabstand mm", _pts.min_distance_mm, min=1.0, soft_max=100.0,
                         description="Abstand der Punkte, bestimmt die Zellgröße")
    relax: _int("Glätten", _pts.relax, min=0, max=20,
                description="Lloyd-Schritte, gleichen die Zellgrößen an")

    # Dichte
    density_mode: EnumProperty(name="Dichte", items=_items(P.DensityParams.MODES, DENSITY_LABELS),
                               default=_den.mode, update=on_change,
                               description="Wo die Zellen klein (dicht) und wo groß (weit) sind")
    density_range: _float("Spreizung", _den.range, min=1.0, max=20.0,
                          description="Punktabstand an der weitesten Stelle relativ zur dichtesten")
    density_invert: BoolProperty(name="Umkehren", default=_den.invert, update=on_change,
                                 description="Dicht und weit tauschen")
    density_gamma: _float("Gamma", _den.gamma, min=0.1, max=10.0,
                          description="< 1: mehr weite Bereiche, > 1: mehr dichte")
    density_image: StringProperty(name="Dichtebild", subtype="FILE_PATH", default=_den.image,
                                  update=on_change,
                                  description="Graustufen-PNG: dunkel = kleine Zellen, hell = große")
    density_center: FloatVectorProperty(name="Mitte", size=2, default=tuple(_den.center),
                                         min=-1.0, max=2.0, subtype="XYZ", step=1,
                                         update=on_change,
                                         description="Relativ zum Blatt: 0 0 links unten, 1 1 rechts oben")
    density_radius: _float("Radius", _den.radius, min=0.01, max=2.0,
                           description="Anteil der Blattdiagonale, ab dem es weit ist")
    density_angle_deg: _float("Richtung", _den.angle_deg, soft_min=-180, soft_max=360,
                              description="0 = links dicht, rechts weit")
    density_scale_mm: _mm("Strukturgröße mm", _den.scale_mm, min=5.0, soft_max=1000.0,
                          description="Rauschen: Größe der Strukturen, Wellen: Abstand")
    density_octaves: _int("Feinheit", _den.octaves, min=1, max=6,
                          description="Lagen des Rauschens: mehr = feinere Ränder")
    density_spots: _int("Flecken", _den.spots, min=1, max=64)
    density_spot_size_mm: _mm("Fleckgröße mm", _den.spot_size_mm, min=5.0, soft_max=500.0)

    # Zellen
    margin_mm: _mm("Rand mm", _cells.margin_mm, soft_max=100.0)
    edge_holes: EnumProperty(name="Randlöcher", items=_items(P.CellsParams.EDGE_HOLES, {
        "clip": "Am Rand abschneiden", "drop": "Weglassen"}), default=_cells.edge_holes,
        update=on_change)
    min_hole_area_mm2: _float("Kleinstes Loch mm²", _cells.min_hole_area_mm2, min=0.0,
                              soft_max=500.0)
    segment_mm: _float("Rundungsschritt mm", _cells.segment_mm, min=0.01, max=10.0,
                       precision=3, step=1,
                       description="Längste Sehne der Rundungen im Druck")

    # Stapel
    spacing_mm: _mm("Abstand mm", _stack.spacing_mm, soft_max=30.0,
                    description="Luft zwischen zwei Platten; bestimmt die Schattenlänge")
    thickness_mm: _mm("Dicke mm", _stack.thickness_mm, min=0.01, soft_max=10.0)
    bevel_mm: _mm("Kantenfase mm", _stack.bevel_mm, soft_max=1.0,
                  description="Abgeschrägte Kanten fangen Licht (nur im Render)")

    # Ebenen
    layers: CollectionProperty(type=VoronoiLayer)
    active_layer: IntProperty(name="Aktive Ebene", default=0)

    # Licht
    key_azimuth_deg: _float("Richtung", _light.key_azimuth_deg, soft_min=-180, soft_max=360)
    key_elevation_deg: _float("Höhe", _light.key_elevation_deg, min=0, max=90)
    key_size: _float("Größe (Weichheit)", _light.key_size, min=0.01, soft_max=5)
    key_strength: _float("Stärke", _light.key_strength, min=0.0, soft_max=5)
    fill_strength: _float("Fülllicht", _light.fill_strength, min=0.0, soft_max=2)
    ambient_strength: _float("Umgebung", _light.ambient_strength, min=0.0, soft_max=2)
    shadow_catcher: BoolProperty(name="Schattenfänger", default=_light.shadow_catcher,
                                 update=on_change)

    # Kamera
    camera_type: EnumProperty(name="Projektion", items=_items(P.CameraParams.TYPES,
                              {"orthographic": "Orthografisch", "perspective": "Perspektivisch"}),
                              default=_cam.type, update=on_change)
    azimuth_deg: _float("Drehung", _cam.azimuth_deg, soft_min=-180, soft_max=360)
    elevation_deg: _float("Neigung", _cam.elevation_deg, min=-90, max=90)
    roll_deg: _float("Rollen", _cam.roll_deg, soft_min=-180, soft_max=180)
    focal_length_mm: _float("Brennweite", _cam.focal_length_mm, min=1, soft_max=300)
    margin: _float("Rand", _cam.margin, min=0.0, max=0.45)

    # Hintergrund
    background_mode: EnumProperty(name="Hintergrund", items=_items(P.BackgroundParams.MODES,
                                  {"transparent": "Transparent", "color": "Farbe"}),
                                  default=_bg.mode, update=on_change)
    background_color: _color("Hintergrundfarbe", _bg.color)

    # Ausgabe
    paper: EnumProperty(name="Format", items=_items(P.OutputParams.PAPERS,
                        {"custom": "Eigene Maße"}), default=_out.paper, update=on_change)
    orientation: EnumProperty(name="Ausrichtung", items=_items(P.OutputParams.ORIENTATIONS,
                              {"portrait": "Hochformat", "landscape": "Querformat"}),
                              default=_out.orientation, update=on_change)
    width_mm: _float("Breite mm", 420.0, min=1.0)
    height_mm: _float("Höhe mm", 594.0, min=1.0)
    dpi: _int("dpi", _out.dpi, min=10, max=2400)
    file: EnumProperty(name="Datei", items=_items(P.OutputParams.FILES,
                       {"tiff16": "TIFF 16 bit", "png16": "PNG 16 bit", "png8": "PNG 8 bit"}),
                       default=_out.file, update=on_change)
    engine: EnumProperty(name="Renderer", items=_items(P.OutputParams.ENGINES,
                         {"cycles": "Cycles (fotorealistisch)", "eevee": "Eevee (schnell)"}),
                         default=_out.engine, update=on_change)
    render_samples: _int("Samples", _out.render_samples, min=1, soft_max=8192)
    preview_jpeg: BoolProperty(name="JPEG-Vorschau", default=_out.preview_jpeg)

    # Vektor (ändert die 3D-Vorschau nicht, daher ohne on_change)
    vector_style: EnumProperty(name="Stil", items=_items(P.VectorParams.STYLES, {
        "fill": "Flächen in Ebenenfarbe", "cut": "Konturen (Plotter, Laser)"}),
        default=_vec.style)
    vector_stroke_mm: FloatProperty(name="Strichstärke mm", default=_vec.stroke_mm, min=0.001,
                                    soft_max=5.0, step=1, precision=3)
    vector_one_file_per_layer: BoolProperty(name="Eine Datei je Ebene",
                                            default=_vec.one_file_per_layer)
    vector_format: EnumProperty(name="Format", items=[("svg", "SVG", ""), ("pdf", "PDF", ""),
                                                      ("both", "SVG und PDF", "")],
                                default="both")

    # Animation (ändert das Standbild nicht, daher ohne on_change)
    anim_width_px: IntProperty(name="Breite px", default=_anim.width_px, min=16, max=8192, step=2)
    anim_height_px: IntProperty(name="Höhe px", default=_anim.height_px, min=16, max=8192, step=2)
    anim_fps: IntProperty(name="Bilder pro Sekunde", default=_anim.fps, min=1, max=120)
    anim_duration_s: FloatProperty(name="Dauer s", default=_anim.duration_s, min=0.1, soft_max=120)
    anim_drift_mm: FloatProperty(name="Wandern mm", default=_anim.drift_mm, min=0.0, soft_max=50,
                                 description="Wie weit die Punkte im fließenden Feld wandern")
    anim_drift_scale_mm: FloatProperty(name="Strömung mm", default=_anim.drift_scale_mm,
                                       min=5.0, soft_max=1000,
                                       description="Wellenlänge des Felds: groß = ganze Bereiche "
                                                   "bewegen sich gemeinsam")
    anim_drift_cycles: IntProperty(name="Umläufe Wandern", default=_anim.drift_cycles, min=0,
                                   max=100)
    anim_density_move: FloatProperty(name="Dichte wandert", default=_anim.density_move,
                                     min=0.0, max=1.0, subtype="FACTOR",
                                     description="Radius der Kreisbahn des Dichtefelds "
                                                 "(Anteil des Blatts); Zellen entstehen und vergehen")
    anim_density_cycles: IntProperty(name="Umläufe Dichte", default=_anim.density_cycles,
                                     min=0, max=100)
    anim_breathe: FloatProperty(name="Atmen", default=_anim.breathe, min=0.0, max=1.0,
                                subtype="FACTOR",
                                description="Um diesen Anteil werden die Löcher periodisch kleiner")
    anim_breathe_cycles: IntProperty(name="Atemzüge", default=_anim.breathe_cycles, min=0,
                                     max=100)
    anim_fade: FloatProperty(name="Übergang", default=_anim.fade, min=0.01, max=1.0,
                             subtype="FACTOR",
                             description="Wie sanft Löcher entstehen und vergehen")
    anim_engine: EnumProperty(name="Renderer", items=_items(P.OutputParams.ENGINES,
                              {"cycles": "Cycles (fotorealistisch)", "eevee": "Eevee (schnell)"}),
                              default=_anim.engine)
    anim_render_samples: IntProperty(name="Samples", default=_anim.render_samples, min=1,
                                     soft_max=8192)
    anim_file: EnumProperty(name="Datei", items=_items(P.AnimationParams.FILES,
                            {"mp4": "MP4 (H.264)", "png": "PNG-Einzelbilder"}),
                            default=_anim.file)
    anim_quality: EnumProperty(name="Qualität", items=_items(P.AnimationParams.QUALITIES, {
        "high": "Hoch", "perceptually_lossless": "Verlustfrei wirkend", "medium": "Mittel"}),
        default=_anim.quality)


CLASSES = (VoronoiLayer, VoronoiSettings)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.voronoi3d = PointerProperty(type=VoronoiSettings)


def unregister() -> None:
    del bpy.types.Scene.voronoi3d
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
